"""Silnik starego, binarnego CAT Yaesu (bloki 5-bajtowe).

Ma ten sam interfejs co CatEngine (connect, set_freq, set_mode, ptt, toggle, action,
state, public_profile …), więc reszta programu (panel, telefon, rigctld, WSJT-X)
działa bez zmian. Funkcje, których model nie ma, zwracają False – przyciski są ukryte,
bo profil modelu ich nie zgłasza w "caps".
"""
import logging
import threading
import time

from . import port as portmod
from . import rigs
from .menudefs import CTCSS, DCS
from .oldcat_defs import DEFS

log = logging.getLogger("oldcat")


class CatError(Exception):
    pass


def bcd_be(value, ndig=8):
    s = "%0*d" % (ndig, value)
    return bytes(int(s[i]) << 4 | int(s[i + 1]) for i in range(0, ndig, 2))


def bcd_le(value, ndig=8):
    return bcd_be(value, ndig)[::-1]


def from_bcd_be(b):
    v = 0
    for x in b:
        v = v * 100 + (x >> 4) * 10 + (x & 0x0F)
    return v


def decode_freq(data, dec):
    if dec == "bcd_be_10":
        return from_bcd_be(data[:4]) * 10
    if dec == "bcd_be_1":
        return from_bcd_be(data[:5])
    if dec == "bcd_le_10":
        return from_bcd_be(data[:4][::-1]) * 10
    if dec == "bin_be_10":
        return int.from_bytes(data[:3], "big") * 10
    if dec == "bin_be":
        return int.from_bytes(data[:4], "big")
    if dec == "bin_be_mp":
        return int.from_bytes(data[:4], "big") * 10 // 16
    if dec == "bin_be_125":
        return int(int.from_bytes(data[:4], "big") * 1.25)
    raise ValueError(dec)


def encode_freq(hz, enc):
    v = int(round(hz / 10.0))
    if enc == "bcd_be_10":
        return bcd_be(v)
    return bcd_le(v)


def s_raw_from_units(n):
    """S-metr 0-15 (FT-817: 0-9 = S0-S9, 10-15 = +10…+60 dB) -> skala 0-255 programu."""
    if n <= 9:
        return int(round(n * 130 / 9))
    return int(round(130 + (n - 9) * (125 / 6)))


def interp(tab, x):
    if x <= tab[0][0]:
        return tab[0][1]
    for (x0, y0), (x1, y1) in zip(tab, tab[1:]):
        if x <= x1:
            return y0 + (y1 - y0) * (x - x0) / (x1 - x0)
    return tab[-1][1]


def open_serial(port, baud, stopbits=2, plan=(0, 1, False)):
    if port.upper().startswith("SIM"):
        from .oldsim import OldSimSerial
        model = port.split(":", 1)[1] if ":" in port else "FT-817"
        return OldSimSerial(model)
    return portmod.open_port(port, baud, stopbits, *plan, timeout=0.3)


def port_is_sim(ser):
    return type(ser).__name__ == "OldSimSerial"


class OldCatEngine:
    protocol = "old"

    def __init__(self, on_change=None, overrides=None, settings=None):
        self.on_change = on_change or (lambda d: None)
        self.settings = settings if settings is not None else {}
        self.pttl = None
        self._plan = (0, 1, False)
        self.overrides = overrides or {}
        self.ser = None
        self.profile = None
        self.model = None
        self.d = None
        self.state = {"connected": False}
        self._io = threading.Lock()
        self._stop = threading.Event()
        self._wake = threading.Event()
        self._thread = None
        self._hold = {}
        self._pending = {}           # ostatnie polecenia do wysłania (scalane)
        self._plock = threading.Lock()
        self.poll_interval = 0.3
        self.port = None
        self.last_error = ""
        self.raw_listeners = []
        self.paused = 0
        self.sleeping = False
        self._vfo_b = False
        self._tx_off = False
        self._line_want = self._sending = False
        self._full = False           # FT-990 ze starym oprogramowaniem: zawsze cały blok danych
        self._next_read = 0
        self._miss = {}
        self._want_split = None      # FT-890: instrukcja podaje odwrotne znaczenie parametru SPLIT niż w bliźniaczych modelach

    # ------------------------------------------------------------ połączenie
    def connect(self, port, baud=0, model="auto", stopbits=0, quick=False):
        self.disconnect()
        if model not in DEFS:
            raise CatError("Stare radia (protokół binarny) nie odpowiadają na zapytanie ID – wybierz model "
                           "ręcznie w Ustawieniach.")
        self.model = model
        self.d = DEFS[model]
        self.profile = dict(rigs.PROFILES[model], caps=dict(rigs.PROFILES[model]["caps"]))
        rd = self.d.get("read")
        self._full, self._next_read, self._miss, self._vfo_b = False, 0, {}, False
        first = self.profile["baud"]
        bauds = [baud] if baud else [first] + [x for x in self.d.get("bauds", ()) if x != first]
        tries = portmod.attempts(self.settings, port, model, "old", bauds, stopbits, self.d.get("stopbits", 2), quick=quick)
        if not rd:                      # radio nic nie odsyła: nie ma jak sprawdzić, więc typowe ustawienie albo wybór użytkownika
            pl = portmod.line_plans("old", self.settings)
            ok = portmod.recall(self.settings, port, model)
            want = (ok["rts"], ok["dtr"]) if ok else (0, 1)
            tries = [(baud or first, portmod.stop_bits(stopbits, self.d.get("stopbits", 2)), next((p for p in pl if p[:2] == want), pl[0]))]
        if port.upper().startswith("SIM"):
            tries = tries[:1]
        cur = st0 = None
        for b, st, plan in tries:
            if cur != (b, st, plan[2]):
                self._shut()
                try:
                    self.ser = open_serial(port, b, st, plan)
                except Exception as e:
                    raise CatError("Nie można otworzyć %s: %s" % (port, e))
                cur = (b, st, plan[2])
            else:
                portmod.set_lines(self.ser, plan)
            portmod.wait_lines()
            try:
                self.ser.reset_input_buffer()
            except Exception:
                pass
            try:
                if "cat_on" in self.d["cmds"]:
                    self._send(self.d["cmds"]["cat_on"])
                    time.sleep(0.1)
                st0 = self._read_status() if rd else b""
            except CatError as e:
                log.info("%s @ %d: %s", port, b, e)
                st0, cur = None, None
            if st0 is not None and (not rd or self._plausible(st0)):
                break
            st0 = None
        if st0 is None and rd.get("opt"):        # starsza wersja tego radia nie odsyła danych: sterowanie w ciemno
            self.d = dict(self.d, read=None, flags=None, meter=None)
            self.profile["caps"].update(read_back=False, meters=[])
            rd = None
            ok = portmod.recall(self.settings, port, model)
            b, st, plan = baud or first, tries[0][1], next((t[2] for t in tries if t[2][:2] == ((ok or {}).get("rts", 0), (ok or {}).get("dtr", 1))), tries[0][2])
            self._shut()
            try:
                self.ser = open_serial(port, b, st, plan)
            except Exception as e:
                raise CatError("Nie można otworzyć %s: %s" % (port, e))
            st0 = b""
            self.on_change({"info": "%s nie odsyła danych – program steruje w ciemno i pokazuje ostatnie ustawienia. Sprawdź, czy radio reaguje." % model})
        if st0 is None:
            self._shut()
            raise CatError("Radio %s nie odpowiada (%s bd). Sprawdź prędkość CAT (menu radia), kabel i czy radio jest włączone."
                           % (model, ", ".join(map(str, bauds))))
        self._plan = plan
        self.port = port
        try:
            self.pttl = portmod.PttLine(self.settings, self.ser, port) if rigs.can_tx(model) else None
        except Exception as e:
            self._shut()
            raise CatError("Nie można otworzyć portu PTT %s: %s" % (self.settings.get("ptt_port"), e))
        if self.pttl and self.pttl.line:
            self.profile["caps"]["ptt"] = True
        if self._tx_off and "ptt_off" in self.d["cmds"]:     # poprzednie połączenie zerwane przy nadawaniu
            self._send(self.d["cmds"]["ptt_off"])
        self.state = {"connected": True, "model": model, "model_name": self.profile["name"], "radio_id": "",
                      "baud": b, "stop": st, "lines": portmod.plan_text(plan), "port": port, "power_on": True, "tx": False,
                      "freq_a": 0, "freq_b": 0, "mode_a": self.profile["modes"][0], "split": False, "read_back": bool(rd)}
        if rd:
            self._apply_status(self._read_status() or b"")
            self._line_keys_tx()
            portmod.remember(self.settings, port, model, {"baud": b, "stop": st, "rts": self._plan[0], "dtr": self._plan[1]})
        self._stop.clear()
        self._thread = threading.Thread(target=self._run, name="oldcat", daemon=True)
        self.on_change(dict(self.state, profile=self.public_profile()))
        self._thread.start()
        log.info("Połączono (protokół binarny) z %s na %s @ %d 8N%d, %s", model, port, b, st, portmod.plan_text(self._plan))
        return self.state

    def _shut(self):
        if self.pttl:
            self.pttl.close()
            self.pttl = None
        if self.ser:
            try:
                self.ser.close()
            except Exception:
                pass
        self.ser = None

    def _plausible(self, data):
        """Przy złej prędkości mogą przyjść przypadkowe bajty - częstotliwość i tryb muszą mieć sens."""
        rd = self.d["read"]
        try:
            f = decode_freq(data[rd["freq_off"]:], rd["freq_dec"])
            mb = data[rd["mode_off"]]
        except (IndexError, ValueError):
            return False
        if rd["freq_dec"] == "bcd_be_1" and data[rd["freq_off"]]:      # pierwszy bajt bloku częstotliwości jest zawsze zerem
            return False
        if any(b >> 4 > 9 or b & 15 > 9 for b in data[rd["freq_off"]:rd["freq_off"] + 4]) and rd["freq_dec"].startswith("bcd"):
            return False
        return 30_000 <= f <= 1_300_000_000 and (mb & rd.get("mode_mask", 0xFF)) in rd["mode_map"]

    def _line_keys_tx(self):
        """FT-817/857/897/847: jeżeli po podniesieniu linii radio nadaje, interfejs ma w niej PTT - opuść ją."""
        c = self.d["cmds"]
        if "read_tx" not in c or not (self._plan[0] or self._plan[1]):
            return
        r, d, _ = self._plan

        def keyed():
            x = self._send(c["read_tx"], read=1)
            return bool(x) and not x[0] & 0x80
        if not keyed():
            return
        for p in ((0, d, False), (r, 0, False), (0, 0, False)):
            portmod.set_lines(self.ser, p)
            time.sleep(0.15)
            if not keyed():
                log.warning("Linia portu włącza nadawanie - zostaje opuszczona")
                self._plan = p
                self.state["lines"] = portmod.plan_text(p)
                return

    def public_profile(self):
        return rigs.public_profile(self.model, self.profile)

    def disconnect(self):
        self._stop.set()
        self._wake.set()
        if self._thread and self._thread is not threading.current_thread():
            self._thread.join(timeout=2)
        self._thread = None
        if self.ser:
            try:
                if self.state.get("tx") and "ptt_off" in self.d["cmds"]:
                    self._send(self.d["cmds"]["ptt_off"])
                if "cat_off" in self.d["cmds"]:
                    self._send(self.d["cmds"]["cat_off"])
            except Exception:
                pass
        self._shut()
        was = self.state.get("connected")
        self.state = {"connected": False}
        if was:
            self.on_change({"connected": False})

    @property
    def connected(self):
        return bool(self.ser and self.state.get("connected"))

    # ------------------------------------------------------------ I/O
    def _raw(self, d, b):
        t = " ".join("%02X" % x for x in b)
        for f in list(self.raw_listeners):
            try:
                f(d, t)
            except Exception:
                pass

    def _send(self, block, read=0):
        with self._io:
            try:
                gap, post = self.d.get("gap", (0, 0))
                if port_is_sim(self.ser):
                    gap = post = 0
                if gap:
                    for i in range(len(block)):
                        self.ser.write(block[i:i + 1])
                        time.sleep(gap / 1000.0)
                else:
                    self.ser.write(block)
                self._raw("TX", block)
                if self.d["family"] == "767":
                    for _ in range(3):             # instrukcja: gdy echo się nie zgadza, wyślij blok jeszcze raz
                        echo = self.ser.read(5)
                        if echo == block:
                            break
                        log.debug("767: echo %r != %r", echo, block)
                        if not echo:
                            return None
                        self.ser.reset_input_buffer()
                        self.ser.write(block)
                    self.ser.write(self.d["cmds"]["ack"])
                    rs = self.d["resp"]
                    data = self.ser.read(rs.get((block[4], block[3] >> 4)) or rs.get(block[4], 5))
                    if read:
                        self._raw("RX", data)
                    return data if read else None
                time.sleep(max(0.02, post / 1000.0) if not read else 0.005)
                if read:
                    data = self.ser.read(read)
                    if data:
                        self._raw("RX", data)
                    return data
            except Exception as e:
                self.last_error = str(e)
                raise CatError(str(e))
        return None

    def _read_status(self):
        rd = self.d.get("read")
        if not rd:
            return None
        if time.monotonic() < self._next_read:
            return b""
        n, off = rd["full"] if self._full else (rd["len"], 0)
        data = self._send(rd["cmd"], read=n)
        self._next_read = time.monotonic() + (rd.get("every", 0) if not self._full else 5.0)
        if data and "full" in rd and not self._full:
            time.sleep(0.03)
            if getattr(self.ser, "in_waiting", 0) > 8:      # przyszło więcej, niż proszono: stare oprogramowanie radia
                n, off = rd["full"]
                data += self.ser.read(n - len(data))
                self._full = len(data) >= n
                log.info("%s: radio odsyła zawsze pełny blok %d bajtów", self.model, n)
        if not data or len(data) < n:
            return None
        if rd.get("rev"):
            data = data[::-1]
        return data[off:off + rd["len"]]

    # ------------------------------------------------------------ pętla
    def _queue(self, key, block):
        with self._plock:
            self._pending.pop(key, None)
            self._pending[key] = block
        self._wake.set()

    def _drain(self):
        while True:
            with self._plock:
                self._sending = bool(self._pending)
                if not self._pending:
                    return
                key = next(iter(self._pending))
                block = self._pending.pop(key)
            if callable(block):
                block()
            else:
                try:
                    self._send(block)
                except CatError:
                    if key == "TX" and self._tx_off:      # puszczenie nadajnika nie może zginąć
                        with self._plock:
                            self._pending.setdefault("TX", block)
                    raise
                time.sleep(0.03)

    def _run(self):
        fails = 0
        while not self._stop.is_set():
            try:
                self._drain()
                if not self.paused and self.d.get("read"):
                    data = self._read_status()
                    if data == b"":
                        pass                      # jeszcze nie pora na kolejny odczyt
                    elif data is None:
                        fails += 1
                        if fails == 8:
                            self.on_change({"power_on": False, "sleeping": True,
                                            "info": "Radio nie odpowiada (wyłączone?)"})
                    else:
                        if fails >= 8:
                            self.on_change({"power_on": True, "sleeping": False})
                        fails = 0
                        self._apply_status(data)
                    self._meters()
                    self._flags()
            except CatError as e:
                fails += 1
                log.warning("CAT (binarny) błąd: %s", e)
                if fails > 20:
                    self.state["connected"] = False
                    self._tx_off = self._tx_off or bool(self.state.get("tx"))
                    self._shut()
                    self.on_change({"connected": False, "lost": True, "error": "Utracono połączenie z radiem: %s" % e})
                    return
            self._wake.wait(self.poll_interval)
            self._wake.clear()

    def _set(self, ch, k, v):
        h = self._hold.get(k)
        if h and h > time.time():
            return
        if self.state.get(k) != v:
            self.state[k] = v
            ch[k] = v

    def _apply_status(self, data):
        rd = self.d.get("read")
        if not rd or not data:
            return
        ch = {}
        try:
            # "b_off": odpowiedź zawiera oba VFO; bez niego radio podaje to VFO, na którym akurat pracuje (pokazywane jako główne)
            o, b = 0, rd.get("b_off")
            if b:
                g = decode_freq(data[(0 if self._vfo_b else b) + rd["freq_off"]:], rd["freq_dec"])
                if 30_000 <= g <= 1_300_000_000:
                    self._set(ch, "freq_b", g)
                o = b if self._vfo_b else 0
            f = decode_freq(data[o + rd["freq_off"]:], rd["freq_dec"])
            if 30_000 <= f <= 1_300_000_000:
                self._set(ch, "freq_a", f)
                self._set(ch, "band", rigs.band_of(self.profile, f))
            mb = data[o + rd["mode_off"]]
            if "mode_mask" in rd:
                mb &= rd["mode_mask"]
            m = rd["mode_map"].get(mb)
            if m:
                self._set(ch, "mode_a", m)
            self._bits(ch, rd.get("map"), data)
        except (IndexError, ValueError):
            pass
        if ch:
            self.on_change(ch)

    def _bits(self, ch, mp, data):
        for k, (i, m) in (mp or {}).items():
            on = bool(data[i] & m)
            if k == "tx" and self._tx_off:
                if on and "ptt_off" in self.d["cmds"]:
                    with self._plock:
                        self._pending.setdefault("TX", self.d["cmds"]["ptt_off"])
                elif not on:
                    self._tx_off = False
            self._set(ch, k, on)

    def _opt_read(self, k, q):
        """Odczyt dodatkowy (flagi, S-metr): po trzech brakach odpowiedzi przestajemy pytać."""
        if self._miss.get(k, 0) >= 3:
            return None
        d = self._send(q["cmd"], read=q["len"])
        if not d or len(d) < q["len"]:
            self._miss[k] = self._miss.get(k, 0) + 1
            return None
        self._miss[k] = 0
        return d

    def _flags(self):
        q = self.d.get("flags")
        if not q or self._full:
            return
        d = self._opt_read("flags", q)
        if d:
            ch = {}
            self._bits(ch, q["map"], d)
            if ch:
                self.on_change(ch)
            w = self._want_split
            if w and time.monotonic() > w[1]:        # flaga radia pokazuje, czy SPLIT zadziałał; jeżeli odwrotnie – zamień znaczenie
                self._want_split = None
                i, m = q["map"]["split"]
                if bool(d[i] & m) != w[0] and not getattr(self, "_split_inv", False):
                    self._split_inv = True
                    self._queue("split", self.d["cmds"]["split_off" if w[0] else "split_on"])

    def _meters(self):
        q = self.d.get("meter")
        if q and not self.state.get("tx") and not self._full:
            d = self._opt_read("meter", q)
            if d:
                from .rigs_ik import s_from_db
                raw = s_from_db(interp(q["cal"], d[q["off"]]))
                ch = {}
                self._set(ch, "s_raw", raw)
                self._set(ch, "s_text", rigs.s_text(raw))
                if ch:
                    self.on_change(ch)
        if self.d.get("smeter") != "e7":
            return
        c = self.d["cmds"]
        ch = {}
        tx = self._send(c["read_tx"], read=1)
        if tx:
            is_tx = not (tx[0] & 0x80)
            if self._tx_off:
                if is_tx:
                    with self._plock:
                        if self._tx_off:
                            self._pending["TX"] = c["ptt_off"]
                else:
                    self._tx_off = False
            self._set(ch, "tx", is_tx)
            if is_tx:
                self._set(ch, "po", round((tx[0] & 0x0F) / 15.0 * self.profile["max_power"], 1))
        if not self.state.get("tx"):
            rx = self._send(c["read_rx"], read=1)
            if rx:
                raw = s_raw_from_units(rx[0] & 0x0F)
                self._set(ch, "s_raw", raw)
                self._set(ch, "s_text", rigs.s_text(raw))
        if ch:
            self.on_change(ch)

    def hold(self, *fields, t=0.8):
        until = time.time() + t
        for f in fields:
            self._hold[f] = until

    # ------------------------------------------------------------ akcje
    def send(self, cmd, key=None):
        """Zgodność z CatEngine: polecenia tekstowe nie istnieją w protokole binarnym."""
        return False

    def query(self, cmd, timeout=1.0):
        raise CatError("Terminal CAT: %s używa protokołu binarnego – wpisz bajty hex, np. 00 00 00 00 03" % self.model)

    def query_hex(self, text, nread=0):
        """Terminal CAT dla protokołu binarnego: '00 00 00 00 03' [+ liczba bajtów odpowiedzi]."""
        b = bytes(int(x, 16) for x in text.replace(",", " ").split())
        if len(b) != 5:
            raise CatError("Polecenie binarne ma 5 bajtów")
        r = self._send(b, read=nread)
        return " ".join("%02X" % x for x in (r or b""))

    def set_freq(self, hz, vfo="A"):
        hz = int(round(hz / 10.0)) * 10          # te radia przyjmują częstotliwość z dokładnością do 10 Hz
        if hz < 30_000 or hz > self.profile.get("fmax", 470_000_000):
            return False
        if vfo == "B" and self.d.get("freq_b_op") is None:
            return self.set_b(hz)
        k = "freq_a" if vfo == "A" else "freq_b"
        self.state[k] = hz
        self.hold(k, "band")
        if vfo == "A":
            self.state["band"] = rigs.band_of(self.profile, hz)
        self.on_change({k: hz, "band": self.state.get("band")})
        self._queue("F" + vfo, self._freq_block(hz, vfo))
        return True

    def _dup(self, k, op):
        """FT-736R w splicie: inny kod polecenia dla odbioru (a) i nadawania (b)."""
        return self.d["duplex"][k] if "duplex" in self.d and self.state.get("split") else op

    def _freq_block(self, hz, vfo="A"):
        op = self._dup("fa", self.d["freq_op"]) if vfo == "A" else self._dup("fb", self.d.get("freq_b_op"))
        return encode_freq(hz, self.d["freq_enc"]) + bytes([op])

    def _mode_block(self, name, vfo="A"):
        v, op = self.d["mode_set"][name], self._dup("m" + vfo.lower(), self.d["mode_op"])
        return bytes([v, 0, 0, 0, op]) if self.d["family"] == "817" else bytes([0, 0, 0, v, op])

    def set_b(self, hz, mode=None):
        """VFO-B dla pracy split: kopia A=B, a gdy radio jej nie ma - przełączenie na VFO-B, nastawa i powrót."""
        hz = int(round(hz / 10.0)) * 10
        c = self.d["cmds"]
        if hz < 30_000 or hz > self.profile.get("fmax", 470_000_000) or mode and mode not in self.d["mode_set"]:
            return False
        fb = self.d.get("freq_b_op") is not None
        if "duplex" in self.d:
            self._dup_b = (hz, mode or getattr(self, "_dup_b", (0, None))[1] or self.state.get("mode_a"))
            blocks = self._dup_blocks() if self.state.get("split") else []      # bez splitu wyśle je dopiero jego włączenie
        elif fb and not mode:
            return self.set_freq(hz, "B")
        elif fb and "a_to_b" in c and mode == self.state.get("mode_a"):
            blocks = [c["a_to_b"], self._freq_block(hz, "B")]
        elif "vfo_toggle" in c or "vfo_b" in c:
            if self.state.get("tx"):             # w czasie nadawania VFO nie wolno przełączać
                return False
            go, back = (c["vfo_toggle"],) * 2 if "vfo_toggle" in c else (c["vfo_a"], c["vfo_b"]) if self._vfo_b else (c["vfo_b"], c["vfo_a"])
            blocks = [go] + ([self._mode_block(mode)] if mode else []) + [self._freq_block(hz), back]
        else:
            return False
        self.state["freq_b"] = hz
        self.hold("freq_b", t=1.0)
        self.on_change({"freq_b": hz})
        self._job(blocks)
        return True

    def _dup_blocks(self):
        hz, mode = self._dup_b
        return ([self._mode_block(mode, "B")] if mode in self.d["mode_set"] else []) + [self._freq_block(hz, "B")]

    def _job(self, blocks):
        """Kilka poleceń w jednym kawałku: odczyt stanu nie może trafić na chwilowo wybrane VFO-B."""
        def job():
            for b in blocks:
                self._send(b)
                time.sleep(0.05)
        with self._plock:
            self._bseq = getattr(self, "_bseq", 0) + 1
            self._pending["B%d" % self._bseq] = job
        self._wake.set()

    def set_mode(self, name):
        if name not in self.d["mode_set"]:
            return False
        block = self._mode_block(name)
        self.state["mode_a"] = name
        self.hold("mode_a")
        self.on_change({"mode_a": name})
        self._queue("MD", block)
        return True

    def set_band(self, name, ft_mode=None, auto_sideband=True):
        b = rigs.band_entry(self.profile, name)
        if not b:
            return False
        if ft_mode in ("FT8", "FT4"):
            dial = (rigs.FT8_DIAL if ft_mode == "FT8" else rigs.FT4_DIAL).get(name)
            if dial:
                self.set_freq(dial)
                self.set_mode("DATA-U" if "DATA-U" in self.d["mode_set"] else "USB")
                return True
        mem = self.state.get("band_mem", {}).get(name)
        self.set_freq(mem[0] if mem else b[3])
        if mem:
            self.set_mode(mem[1])
        elif auto_sideband and self.state.get("mode_a") in ("LSB", "USB"):
            self.set_mode("LSB" if b[3] < 10_000_000 else "USB")
        return True

    def ptt(self, on):
        c = self.d["cmds"]
        line = self.pttl and self.pttl.line
        if "ptt_on" not in c and not line:
            return False
        self.state["tx"] = bool(on)
        self.hold("tx", t=0.6)
        self.on_change({"tx": bool(on)})
        if line:
            self._line_want = bool(on)
            if on:                               # przez kolejkę: najpierw częstotliwość, potem nadawanie
                with self._plock:
                    self._pending.pop("TX", None)
                    now = not self._pending and not self._sending
                if now:                          # nic nie czeka: od razu (odczyt stanu FT-747GX trwa prawie sekundę)
                    self._line_on()
                else:
                    self._queue("TX", self._line_on)
            else:
                with self._plock:
                    self._pending.pop("TX", None)
                try:
                    self.pttl.set(False)
                except Exception as e:
                    self.last_error = "PTT: %s" % e
            self._tx_off = False
            return True
        self._tx_off = not on
        self._queue("TX", c["ptt_on"] if on else c["ptt_off"])
        return True

    def _line_on(self):
        try:
            self.pttl.on_if(lambda: self._line_want)
        except Exception as e:
            self.last_error = "PTT: %s" % e
            self.state["tx"] = False
            self.on_change({"tx": False, "ptt_fail": True, "error": "Nie udało się włączyć nadawania linią %s: %s" % (self.pttl.line.upper(), e)})

    def reads_tx(self):
        rd = self.d.get("read") or {}
        return self.d.get("smeter") == "e7" or bool(self.d.get("flags")) or "tx" in (rd.get("map") or {})

    def set_level(self, name, v):
        return False

    def toggle(self, name, on=None):
        if on is None:
            on = not self.state.get(name)
        on = bool(on)
        c = self.d["cmds"]
        key = {"split": "split", "lock": "lock", "rit": "clar", "atu": "tuner"}.get(name)
        if name == "power_on":
            return self.power(on)
        if key and key + "_toggle" in c:         # FT-767GX: tylko przełączanie, więc wysyłamy, gdy stan jest inny
            if bool(self.state.get(name)) != on:
                self.state[name] = on
                self.hold(name, t=1.5)
                self.on_change({name: on})
                self._queue(name, c[key + "_toggle"])
            return True
        if not key or (key + "_on") not in c:
            return False
        self.state[name] = on
        self.hold(name)
        self.on_change({name: on})
        if name == "split" and self.model == "FT-890":
            self._want_split = [on, time.monotonic() + 1.5]
            on = on != getattr(self, "_split_inv", False)
        self._queue(name, c[key + ("_on" if on else "_off")])
        if name == "split" and "duplex" in self.d:
            fa, ma = self.state.get("freq_a"), self.state.get("mode_a")
            bl = ([self._freq_block(fa)] if fa else []) + ([self._mode_block(ma)] if ma in self.d["mode_set"] else [])
            self._job(bl + (self._dup_blocks() if on and getattr(self, "_dup_b", None) else []))
        return True

    def select(self, name, value):
        return False

    def action(self, name):
        c = self.d["cmds"]
        if name == "swap":
            if "vfo_toggle" in c:
                self._queue("VFO", c["vfo_toggle"])
            elif "vfo_a" in c:
                self._vfo_b = not self._vfo_b
                self._queue("VFO", c["vfo_b"] if self._vfo_b else c["vfo_a"])
            else:
                return False
            fa, fb = self.state.get("freq_a"), self.state.get("freq_b")
            if fb:
                self.state["freq_a"], self.state["freq_b"] = fb, fa
                self.on_change({"freq_a": fb, "freq_b": fa})
            return True
        if name == "a_to_b" and "a_to_b" in c:
            self._queue("AB", c["a_to_b"])
            return True
        if name == "atu_tune" and "tuner_tune" in c:
            self._queue("TUNE", c["tuner_tune"])
            return True
        return False

    def set_repeater(self, shift=None, offset_hz=None, tone_mode=None, ctcss=None, dcs=None):
        """Przemiennik w VFO (FM): kierunek, offset, ton – tylko modele, które to mają."""
        c = self.d["cmds"]
        st = {}
        if shift is not None:
            st["rpt_shift"] = int(shift)
            k = {0: "rpt_simplex", 1: "rpt_plus", 2: "rpt_minus"}[int(shift)]
            if k in c:
                self._queue("OS", c[k])
        if offset_hz and isinstance(c.get("rpt_offset"), int):
            enc = bcd_be if self.d["family"] == "817" else bcd_le
            self._queue("OF", enc(int(offset_hz) // 10) + bytes([c["rpt_offset"]]))
        if ctcss and isinstance(c.get("ctcss_tone"), int):
            codes = self.d.get("tone_codes")
            if codes:                            # FT-847 i FT-100: numer tonu z tabeli radia
                code = codes[min(codes, key=lambda x: abs(x - float(ctcss)))]
                arg = bytes([code, 0, 0, 0]) if self.d["family"] == "817" else bytes([0, 0, 0, code])
            else:
                arg = bcd_be(int(round(float(ctcss) * 10)), 4) + b"\x00\x00"
            self._queue("CN", arg + bytes([c["ctcss_tone"]]))
        if dcs and isinstance(c.get("dcs_code"), int) and int(dcs) in DCS:
            arg = bytes([0, 0, 0, DCS.index(int(dcs))]) if self.d.get("dcs_index") else bcd_be(int(dcs), 4) + b"\x00\x00"
            self._queue("DC", arg + bytes([c["dcs_code"]]))
        if tone_mode is not None:
            k = {0: "tone_off", 1: "tone_tsql", 2: "tone_enc", 3: "tone_dcs"}.get(int(tone_mode))
            if k in c:
                st["tone_mode"] = int(tone_mode)
                self._queue("CT", c[k])
        if ctcss:
            st["tone"] = min(range(len(CTCSS)), key=lambda i: abs(CTCSS[i] - float(ctcss)))
        self.state.update(st)                    # radio nie odsyła tych ustawień – pokazujemy to, co zostało wysłane
        self.on_change(st)
        return True

    def fm_item(self, item, v):
        """Panel FM (te same identyfikatory co w oknie RADIO nowszych modeli)."""
        v = int(v)
        if item == "os":
            return self.set_repeater(shift=v)
        if item == "ct":
            i = self.state.get("tone")
            return self.set_repeater(tone_mode=v, ctcss=CTCSS[i] if v in (1, 2) and i is not None else None)
        if item == "cn":
            return self.set_repeater(ctcss=CTCSS[v])
        return False

    def clar_step(self, hz):
        return False

    def power(self, on):
        c = self.d["cmds"]
        if "power_on" not in c or not self.ser:
            return False
        if on:
            def seq():
                with self._io:
                    try:
                        if "wake" in self.d:
                            self.ser.write(self.d["wake"])
                            time.sleep(0.1)
                        self.ser.write(c["power_on"])
                        self._raw("TX", c["power_on"])
                    except Exception as e:
                        self.last_error = str(e)
                time.sleep(1.5)
                self.state["power_on"] = True
                self.on_change({"power_on": True, "sleeping": False, "info": "Radio włączone"})
            threading.Thread(target=seq, daemon=True).start()
        else:
            self._queue("PS", c["power_off"])
            self.state["power_on"] = False
            self.on_change({"power_on": False, "sleeping": True})
        return True

    # ------------------------------------------------------------ zgodność z narzędziami
    def pause(self):
        self.paused += 1

    def resume(self):
        self.paused = max(0, self.paused - 1)

    def ask(self, cmd, timeout=1.0):
        raise CatError("%s: funkcja niedostępna w protokole binarnym" % self.model)

    put = ask
    query_set = ask


def power_on_port(port, model, baud=0, settings=None):
    """Włączenie starego radia (FT-817/818/857/897), gdy program nie jest z nim połączony."""
    d = DEFS[model]
    from . import rigs as _r
    ok = portmod.recall(settings, port, model) or {}
    ser = open_serial(port if not port.upper().startswith("SIM") else "SIM:" + model, baud or ok.get("baud") or _r.PROFILES[model]["baud"],
                      d.get("stopbits", 2), (ok.get("rts", 0), ok.get("dtr", 1), False))
    try:
        if "wake" in d:
            ser.write(d["wake"])
            time.sleep(0.1)
        ser.write(d["cmds"]["power_on"])
        time.sleep(0.3)
    finally:
        try:
            ser.close()
        except Exception:
            pass
