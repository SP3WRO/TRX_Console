"""Serwer zgodny z hamlib rigctld (NET rigctl, model 2) na 127.0.0.1:4532.

WSJT-X / Log4OM / JTDX łączą się tutaj zamiast otwierać port COM -
TRX Console jest jedynym właścicielem portu radia.

Odpowiedzi mają dokładnie tyle linii, ile wysyła prawdziwy rigctld 4.7 (tę bibliotekę ma w sobie WSJT-X):
brakująca linia oznacza u klienta 20 sekund czekania, a nadmiarowa przesuwa wszystkie następne odpowiedzi.
"""
import asyncio
import logging
import time

from . import rigs

log = logging.getLogger("rigctld")

H2Y = {"USB": "USB", "LSB": "LSB", "CW": "CW-U", "CWR": "CW-L", "RTTY": "RTTY-L", "RTTYR": "RTTY-U",
       "AM": "AM", "AMN": "AM-N", "FM": "FM", "FMN": "FM-N", "PKTUSB": "DATA-U", "PKTLSB": "DATA-L",
       "PKTFM": "DATA-FM", "C4FM": "C4FM", "PSK": "PSK", "PKTFMN": "DATA-FM-N", "PKTAM": "DATA-AM", "PSKR": "PSK-R", "WFM": "WFM",
       "D-STAR": "DV", "AMS": "S-AM", "SAL": "S-AM-L", "SAH": "S-AM-U", "P25": "P25", "DPMR": "dPMR", "DCR": "DCR", "DD": "DD"}
Y2H = dict({v: k for k, v in H2Y.items()}, PKT="PKTFM")      # PKT: packet FM w FT-817/857/897

# bity trybów, poziomów i funkcji z hamlib (rig.h) - z nich klient wie, o co może pytać
MODE_BITS = {"AM": 0x1, "CW": 0x2, "USB": 0x4, "LSB": 0x8, "RTTY": 0x10, "FM": 0x20, "WFM": 0x40, "CWR": 0x80, "RTTYR": 0x100,
             "PKTLSB": 0x400, "PKTUSB": 0x800, "PKTFM": 0x1000}
LEVEL_BITS = {"AF": 3, "RF": 4, "SQL": 5, "RFPOWER": 12, "MICGAIN": 13, "KEYSPD": 14, "SWR": 28, "ALC": 29, "STRENGTH": 30,
              "RFPOWER_METER": 32, "RFPOWER_METER_WATTS": 39}
LEVELS = {"AF": "af", "RF": "rf", "SQL": "sql", "RFPOWER": "pwr", "MICGAIN": "mic", "KEYSPD": "ks"}      # te można też ustawić
FUNC_BITS = {"NB": 1, "COMP": 2, "VOX": 3, "ANF": 8, "NR": 9, "MN": 13, "LOCK": 16, "RIT": 24, "TUNER": 30, "XIT": 31}
FUNCS = {"NB": "nb", "COMP": "proc", "VOX": "vox", "ANF": "dnf", "NR": "nr", "MN": "notch", "LOCK": "lock", "RIT": "rit", "TUNER": "atu",
         "XIT": "xit"}
OPS = {"CPY": ("a_to_b", 0x1), "XCHG": ("swap", 0x2), "TUNE": ("atu_tune", 0x800)}
VFOS = {"VFOA": "A", "MAIN": "A", "MAINA": "A", "VFOB": "B", "SUB": "B", "SUBA": "B", "CURRVFO": "", "VFO": ""}

SHORT = {"F": "set_freq", "f": "get_freq", "M": "set_mode", "m": "get_mode", "I": "set_split_freq", "i": "get_split_freq",
         "X": "set_split_mode", "x": "get_split_mode", "K": "set_split_freq_mode", "k": "get_split_freq_mode",
         "S": "set_split_vfo", "s": "get_split_vfo", "N": "set_ts", "n": "get_ts", "L": "set_level", "l": "get_level",
         "U": "set_func", "u": "get_func", "G": "vfo_op", "V": "set_vfo", "v": "get_vfo", "T": "set_ptt", "t": "get_ptt",
         "J": "set_rit", "j": "get_rit", "Z": "set_xit", "z": "get_xit", "_": "get_info", "w": "send_cmd", "q": "quit", "Q": "quit"}
# polecenia bez argumentów: po nich w tej samej linii może stać następne („f m”)
NOARG = {"get_freq", "get_mode", "get_split_freq", "get_split_mode", "get_split_freq_mode", "get_split_vfo", "get_ts", "get_vfo", "get_ptt",
         "get_rit", "get_xit", "get_info"}
CHANGES = {"set_freq", "set_mode", "set_split_vfo", "set_split_freq", "set_split_mode", "set_split_freq_mode", "set_level", "set_func",
           "vfo_op", "send_cmd", "set_rit", "set_xit"}
OK, EINVAL, EIO, ERJCTED, ENAVAIL, EBUSY = 0, -1, -6, -9, -11, -14


def dump_state(profile):
    """Opis możliwości radia, który klient czyta raz, przy łączeniu."""
    p = profile or {}
    caps = p.get("caps", {})
    modes = {Y2H.get(m) for m in p.get("modes", ("USB", "LSB", "CW-U", "AM", "FM", "DATA-U", "DATA-L"))}
    mask = 0
    for m in modes:
        mask |= MODE_BITS.get(m, 0)
    lo, hi = p.get("fmin", 30_000), p.get("fmax", 470_000_000)
    tx = "%f %f 0x%x 5000 %d 0x3 0x0\n" % (lo, hi, mask, 1000 * p.get("max_power", 100)) if caps.get("ptt", True) else ""
    get = {k for k, c in LEVELS.items() if caps.get(c)} | {"STRENGTH"}
    put = get - {"STRENGTH"}
    if caps.get("meter_tx"):
        get |= {"RFPOWER_METER", "RFPOWER_METER_WATTS"} | {"SWR", "ALC"} & set(caps.get("meters", ()))
    bits = lambda names, tab: sum(1 << tab[n] for n in names)
    fn = bits([k for k, c in FUNCS.items() if caps.get(c)], FUNC_BITS)
    ops = sum(b for c, b in OPS.values() if caps.get(c))
    return ("1\n2\n1\n"
            "%f %f 0x%x -1 -1 0x3 0x0\n0 0 0 0 0 0 0\n%s0 0 0 0 0 0 0\n"
            "0x%x 1\n0x%x 10\n0 0\n"
            "0x%x 3000\n0x%x 2400\n0x%x 500\n0x%x 0\n0 0\n"
            "9999\n9999\n0\n0\n0\n0\n"
            "0x%x\n0x%x\n0x%x\n0x%x\n0x0\n0x0\n"
            "vfo_ops=0x%x\nptt_type=0x1\ntargetable_vfo=0x0\nhas_set_vfo=1\nhas_get_vfo=1\nhas_set_freq=1\nhas_get_freq=1\n"
            "has_set_conf=0\nhas_get_conf=0\nhas_power2mW=1\nhas_mW2power=1\nhas_get_ant=0\nhas_set_ant=0\ndone\n"
            % (lo, hi, mask, tx, mask, mask, mask, mask, mask, mask, fn, fn, bits(get, LEVEL_BITS), bits(put, LEVEL_BITS), ops))


class Session:
    """Jeden podłączony program. VFO wybrane poleceniem V dotyczy tylko jego - w radiu nic się nie przełącza."""

    def __init__(self):
        self.vfo = "A"
        self.told = set()


class RigctldServer:
    def __init__(self, core, host="127.0.0.1", port=4532, src="rigctld"):
        self.core = core
        self.src = src              # „rigctld” – programy na tym komputerze, „rignet” – z programu na PC przez sieć
        self.owner = None           # połączenie, które włączyło nadawanie
        self.conns = {}
        self.host, self.port = host, port
        self.server = None
        self.clients = 0
        self.b_mode = None          # (tryb VFO-B, radio, tryb VFO-A w tamtej chwili, czas) - radia nie zgłaszają trybu VFO-B

    async def start(self):
        self.server = await asyncio.start_server(self._client, self.host, self.port)
        log.info("rigctld na %s:%d", self.host, self.port)

    async def stop(self):
        if self.server:
            self.server.close()
            await self.server.wait_closed()
            self.server = None

    def _count(self):
        self.core.notify({"rigctld_clients" if self.src == "rigctld" else "rignet_clients": self.clients})

    def kick(self):
        """Zmiana radia (lokalne <-> na serwerze): programy muszą połączyć się od nowa, żeby nie sterować nie tym radiem."""
        for w in list(self.conns):
            w.close()

    async def _client(self, reader, writer):
        self.conns[writer] = Session()
        self.clients += 1
        self._count()
        try:
            if self.src == "rigctld" and self.core.link.rig_active():
                await self.core.link.rigctl(reader, writer)
                return
            while True:
                line = await reader.readline()
                if not line:
                    break
                line = line.decode("ascii", "replace").strip()
                if not line:
                    continue
                if line.lstrip("+;|,").split(None, 1)[0:1] and line.lstrip("+;|,").startswith(("w", "\\send_cmd")):
                    # czeka na odpowiedź radia - poza pętlą programu
                    resp = await asyncio.get_running_loop().run_in_executor(None, self.handle, line, writer)
                else:
                    resp = self.handle(line, writer)
                if resp is None:          # q
                    return
                writer.write(resp.encode("ascii", "replace"))
                await writer.drain()
        except (ConnectionError, asyncio.IncompleteReadError, ValueError):
            pass
        finally:
            self.clients -= 1
            self.conns.pop(writer, None)
            self._count()
            if self.owner is writer:            # rozłączenie innego programu (np. logu) nie przerywa nadawania WSJT-X
                self.owner = None
                if self.core.ptt_source == self.src:
                    self.core.set_ptt(False, self.src)
            try:
                writer.close()
            except Exception:
                pass

    # ------------------------------------------------------------ linia -> polecenie -> odpowiedź
    def handle(self, line, conn=None):
        ses = self.conns.get(conn) if conn is not None else None
        ses = ses or Session()
        sep = None
        if line[:1] in ("+", ";", "|", ","):          # odpowiedź rozszerzona: nazwy pól i RPRT na końcu
            sep = "\n" if line[0] == "+" else line[0]
            line = line[1:].strip()
        out = ""
        while line:
            if line[0] == "\\":
                name, _, rest = line[1:].partition(" ")
            else:
                name, rest = SHORT.get(line[0]), line[1:]         # także sklejone „T1”, „F14074000”
            rest = rest.strip()
            if not name:
                return out + "RPRT -1\n"
            if name in ("quit", "exit"):
                return None
            args, line = rest.split(), ""
            if name in NOARG and args and args[0].upper() not in VFOS:
                args, line = [], rest
            try:
                r = self._do(name, args, ses, conn)
            except (ValueError, IndexError):          # za mało argumentów albo nie liczba
                r = EINVAL
            except Exception:                         # jedno nieudane polecenie nie może rozłączyć WSJT-X
                log.exception("rigctld: %s %s", name, args)
                r = EIO
            out += self._format(name, " ".join(args), r, sep)
        return out

    @staticmethod
    def _format(name, args, r, sep):
        if isinstance(r, str):                        # gotowy tekst (dump_state, chk_vfo…)
            return r
        code = r if isinstance(r, int) else OK
        vals = [] if isinstance(r, int) else r
        if sep is not None:
            head = "%s:%s" % (name, " " + args if args else "")
            return sep.join([head] + ["%s: %s" % (k, v) if k else str(v) for k, v in vals]) + sep + "RPRT %d\n" % code
        if isinstance(r, int):
            return "RPRT %d\n" % code
        return "".join("%s\n" % v for _, v in vals)

    def _do(self, name, args, ses, conn):
        """Kod błędu hamlib (0 = wykonane) albo lista pól odpowiedzi [(nazwa, wartość)]."""
        core, cat = self.core, self.core.cat
        st = cat.state
        if name == "dump_state":
            return dump_state(cat.profile if cat.connected else None)
        if name == "chk_vfo":
            return "0\n"
        if name == "get_powerstat":
            return [("Power Status", 1)]
        if name == "get_lock_mode":
            return "0\nRPRT 0\n"                      # hamlib 4.7 czeka tu na obie linie
        if name in ("set_lock_mode", "set_vfo_opt", "client_version", "password"):
            return OK
        if name == "get_vfo_list":
            return "VFOA VFOB\n"
        if not cat.connected:
            return EIO
        if name in CHANGES and core.tuning_blocked():
            return EBUSY                              # trwa zapis pamięci radia
        caps = cat.profile["caps"]
        vfo = ses.vfo
        if args and args[0].upper() in VFOS and name not in ("set_vfo",):
            vfo = VFOS[args[0].upper()] or vfo
            args = args[1:]
        fn = getattr(self, "_c_" + name, None)
        if not fn:
            return ENAVAIL
        return fn(args, vfo, ses, conn, cat, st, caps)

    def _mode_arg(self, name, ses, cat):
        """Tryb hamlib -> nasz. Nieznany albo nieobecny w radiu = None (z jednorazową podpowiedzią na ekranie)."""
        y = H2Y.get(name.upper())
        if y in cat.profile["modes"]:
            return y
        if name.upper() == "PKTFM" and "PKT" in cat.profile["modes"]:
            return "PKT"
        if name.upper().startswith("PKT") and name not in ses.told:
            ses.told.add(name)
            self.core.notify({"error": "Program zewnętrzny prosi o tryb %s, którego to radio nie ma. W WSJT-X ustaw Radio → Mode: %s" % (
                y or name, "USB" if "USB" in self.core.cat.profile["modes"] else "None")})
        return None

    def _hz(self, s):
        return int(round(float(s)))

    # ------------------------------------------------------------ częstotliwość i tryb
    def _c_get_freq(self, a, vfo, ses, conn, cat, st, caps):
        return [("Frequency", st.get("freq_b" if vfo == "B" else "freq_a") or 0)]

    def _c_set_freq(self, a, vfo, ses, conn, cat, st, caps):
        if vfo == "B":
            return self._set_b(cat, st, hz=self._hz(a[0]))
        return EINVAL if cat.set_freq(self._hz(a[0]), "A") is False else OK

    def _c_get_mode(self, a, vfo, ses, conn, cat, st, caps):
        m = (vfo == "B" and self._b(cat, st)) or st.get("mode_a")
        return [("Mode", Y2H.get(m, "USB")), ("Passband", 3000)]

    def _c_set_mode(self, a, vfo, ses, conn, cat, st, caps):
        if a[0] == "?":
            return "%s\n" % " ".join(x for x in (Y2H.get(m) for m in cat.profile["modes"]) if x)
        y = self._mode_arg(a[0], ses, cat)
        if not y:
            return EINVAL
        if vfo == "B":
            return self._set_b(cat, st, mode=y)
        if st.get("mode_a") != y:
            cat.set_mode(y)
        return OK

    def _c_get_vfo(self, a, vfo, ses, conn, cat, st, caps):
        return [("VFO", "VFO" + ses.vfo)]

    def _c_set_vfo(self, a, vfo, ses, conn, cat, st, caps):
        v = VFOS.get(a[0].upper())
        if v is None:
            return "VFOA VFOB\n" if a[0] == "?" else EINVAL
        if v == "B" and not caps.get("vfo_b", True):
            return ENAVAIL
        ses.vfo = v or ses.vfo
        return OK

    def _c_get_vfo_info(self, a, vfo, ses, conn, cat, st, caps):
        m = (vfo == "B" and self._b(cat, st)) or st.get("mode_a")
        return [("Freq", st.get("freq_b" if vfo == "B" else "freq_a") or 0), ("Mode", Y2H.get(m, "USB")), ("Width", 3000),
                ("Split", int(bool(st.get("split")))), ("SatMode", 0)]

    # ------------------------------------------------------------ split
    def _b(self, cat, st):
        """Tryb VFO-B: znany, gdy ustawił go ten serwer i od tamtej pory nie zmienił się tryb VFO-A."""
        b = self.b_mode
        return b[0] if b and b[1] is cat.engine and b[2] == st.get("mode_a") else None

    def _set_b(self, cat, st, hz=None, mode=None, split=False):
        if not cat.profile["caps"].get("vfo_b", True):
            return ENAVAIL
        now = self._b(cat, st)
        asked = bool(mode)
        if not mode and not now and split:
            mode = st.get("mode_a")                   # hamlib 4.7 nie wysyła trybu VFO-B: bez tego nadawanie poszłoby w starym trybie
        if mode and (mode == now or st.get("tx")):
            mode = None                               # już tak ustawione (WSJT-X powtarza to co chwilę); w czasie TX tylko częstotliwość
        if mode is None and hz is None:
            return OK
        hz = hz if hz is not None else st.get("freq_b") or st.get("freq_a")
        if cat.set_b(hz, mode) is False:
            if asked or not mode:
                return ENAVAIL if mode else EINVAL
            return OK if cat.set_b(hz) is not False else EINVAL       # radio bez zmiany trybu VFO-B: chociaż częstotliwość
        if mode:
            self.b_mode = (mode, cat.engine, st.get("mode_a"), time.time())
        return OK

    def _c_get_split_vfo(self, a, vfo, ses, conn, cat, st, caps):
        on = bool(st.get("split"))
        return [("Split", int(on)), ("TX VFO", "VFOB" if on else "VFOA")]

    def _c_set_split_vfo(self, a, vfo, ses, conn, cat, st, caps):
        on = int(a[0]) != 0
        if bool(st.get("split")) != on:
            if on:
                if not caps.get("split"):
                    return ENAVAIL
                if self.b_mode and time.time() - self.b_mode[3] > 5:
                    self.b_mode = None                # od ostatniego splitu VFO-B mogło zostać przestawione na radiu
            cat.toggle("split", on)
        return OK

    def _c_get_split_freq(self, a, vfo, ses, conn, cat, st, caps):
        return [("TX Frequency", st.get("freq_b") or 0)]

    def _c_set_split_freq(self, a, vfo, ses, conn, cat, st, caps):
        return self._set_b(cat, st, hz=self._hz(a[0]), split=True)

    def _c_get_split_mode(self, a, vfo, ses, conn, cat, st, caps):
        return [("TX Mode", Y2H.get(self._b(cat, st) or st.get("mode_a"), "USB")), ("TX Passband", 3000)]

    def _c_set_split_mode(self, a, vfo, ses, conn, cat, st, caps):
        y = self._mode_arg(a[0], ses, cat)
        return self._set_b(cat, st, mode=y) if y else EINVAL

    def _c_get_split_freq_mode(self, *x):
        return self._c_get_split_freq(*x) + self._c_get_split_mode(*x)

    def _c_set_split_freq_mode(self, a, vfo, ses, conn, cat, st, caps):
        y = self._mode_arg(a[1], ses, cat)
        return self._set_b(cat, st, hz=self._hz(a[0]), mode=y) if y else EINVAL

    # ------------------------------------------------------------ nadawanie
    def _c_get_ptt(self, a, vfo, ses, conn, cat, st, caps):
        return [("PTT", int(bool(st.get("tx"))))]

    def _c_set_ptt(self, a, vfo, ses, conn, cat, st, caps):
        return self._ptt(int(a[0]) != 0, conn)

    def _ptt(self, on, conn):
        err = self.core.set_ptt(on, self.src)
        if err is None:
            self.owner = conn if on else None
            return OK
        if on:
            self.core.notify({"error": err})          # sam kod błędu w WSJT-X nie mówi, dlaczego
        return ERJCTED

    def _c_vfo_op(self, a, vfo, ses, conn, cat, st, caps):
        act = OPS.get(a[0].upper(), (None,))[0]
        if a[0] == "?":
            return "%s\n" % " ".join(k for k, v in OPS.items() if caps.get(v[0]))
        if not act or not caps.get(act):
            return ENAVAIL
        if act == "atu_tune":                         # strojenie skrzynki też nadaje
            c = self.core
            if c.app.get("swr_trip") or c.tools_busy or c.ptt_source not in ("", self.src):
                return ERJCTED
        else:
            self.b_mode = None
        return ENAVAIL if cat.action(act) is False else OK

    # ------------------------------------------------------------ poziomy, funkcje, odstrojenie
    def _span(self, cat, caps, key):
        """Zakres nastawy w jednostkach programu."""
        if key == "pwr":
            return 0, float(self.core.pwr_top())
        if caps.get("lvl", {}).get(key):
            return tuple(float(x) for x in caps["lvl"][key][:2])
        c = cat.profile.get("cmd") or {}
        return 0, float({"rf": c.get("rf_max"), "sql": c.get("sql_max"), "mic": c.get("mic_max")}.get(key) or 255)

    def _c_get_level(self, a, vfo, ses, conn, cat, st, caps):
        lv = a[0].upper()
        num = lambda x: [("", "%.6f" % x)]
        if lv == "STRENGTH":
            return [("", int((rigs.s_units(st.get("s_raw") or 0) - 9) * 6))]
        if lv in ("SWR", "ALC", "RFPOWER_METER", "RFPOWER_METER_WATTS"):
            if not caps.get("meter_tx") or lv in ("SWR", "ALC") and lv not in caps.get("meters", ()):
                return ENAVAIL
            on = bool(st.get("tx"))
            po = float(st.get("po") or 0) if on else 0.0
            return num({"SWR": (st.get("swr") or 0) if on else 0, "ALC": (st.get("alc") or 0) / 255.0 if on else 0,
                        "RFPOWER_METER": min(1.0, po / self.core.max_power()), "RFPOWER_METER_WATTS": po}[lv])
        key = LEVELS.get(lv)
        if not key or not caps.get(key):
            return ENAVAIL
        v = st.get(key) or 0
        if lv == "KEYSPD":
            return [("", int(v))]
        lo, hi = self._span(cat, caps, key)
        return num(max(0.0, min(1.0, (v - lo) / (hi - lo or 1))))

    def _c_set_level(self, a, vfo, ses, conn, cat, st, caps):
        lv, x = a[0].upper(), float(a[1])
        key = LEVELS.get(lv)
        if not key or not caps.get(key):
            return ENAVAIL
        lo, hi = self._span(cat, caps, key)
        cat.set_level(key, round(x if lv == "KEYSPD" else lo + max(0.0, min(1.0, x)) * (hi - lo)))
        return OK

    def _c_get_func(self, a, vfo, ses, conn, cat, st, caps):
        key = FUNCS.get(a[0].upper())
        return [("", int(bool(st.get(key))))] if key and caps.get(key) else ENAVAIL

    def _c_set_func(self, a, vfo, ses, conn, cat, st, caps):
        key, on = FUNCS.get(a[0].upper()), int(a[1]) != 0
        if not key or not caps.get(key):
            return ENAVAIL
        if bool(st.get(key)) != on:
            cat.toggle(key, on)
        return OK

    def _c_get_rit(self, a, vfo, ses, conn, cat, st, caps):
        return [("RIT", (st.get("clar") or 0) if st.get("rit") else 0)]

    def _c_get_xit(self, a, vfo, ses, conn, cat, st, caps):
        return [("XIT", (st.get("clar") or 0) if st.get("xit") else 0)]

    def _clar(self, hz, key, cat, st, caps):
        if not caps.get("clar") or not caps.get(key, key == "rit"):
            return ENAVAIL if hz else OK
        if hz and hz != (st.get("clar") or 0):
            cat.clar_step(hz - (st.get("clar") or 0))
        if bool(st.get(key)) != bool(hz):
            cat.toggle(key, bool(hz))
        return OK

    def _c_set_rit(self, a, vfo, ses, conn, cat, st, caps):
        return self._clar(self._hz(a[0]), "rit", cat, st, caps)

    def _c_set_xit(self, a, vfo, ses, conn, cat, st, caps):
        return self._clar(self._hz(a[0]), "xit", cat, st, caps)

    # ------------------------------------------------------------ pozostałe
    def _c_power2mW(self, a, vfo, ses, conn, cat, st, caps):
        return [("Power mW", int(round(float(a[0]) * self.core.max_power() * 1000)))]

    def _c_mW2power(self, a, vfo, ses, conn, cat, st, caps):
        return [("Power [0.0..1.0]", "%.6f" % min(1.0, float(a[0]) / 1000.0 / self.core.max_power()))]

    def _c_get_info(self, a, vfo, ses, conn, cat, st, caps):
        return [("Info", "%s, TRX Console" % cat.profile["name"])]

    def _c_get_modes(self, a, vfo, ses, conn, cat, st, caps):
        return self._c_set_mode(["?"], vfo, ses, conn, cat, st, caps)

    def _c_send_cmd(self, a, vfo, ses, conn, cat, st, caps):
        """Surowe polecenia CAT (tylko radia z tekstowym CAT Yaesu); nadawanie idzie przez zwykłe zabezpieczenia programu."""
        if getattr(cat, "protocol", "new") != "new":
            return ENAVAIL
        out = ""
        for c in (x.strip() for x in " ".join(a).split(";")):
            if not c:
                continue
            if c.upper() in ("TX0", "TX1", "TX2"):
                r = self._ptt(c[-1] != "0", conn)
                if r != OK:
                    return r
                continue
            try:
                out += cat.query(c + ";") or ""
            except Exception:
                return EIO
        return [("Reply", out)]
