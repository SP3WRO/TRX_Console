"""Silnik Kenwood HF (polecenia ASCII zakończone ';').

Rodziny: TS-590/480/2000/570/870 (MD + ewentualnie DA), TS-890/990 (OM, TB, MA0…) i starsze radia z interfejsem IF-232C
(TS-50 … TS-950: tylko FA/FB/IF/MD/FR/FT/SP/LK i pamięci MR/MW). '?;' = polecenie odrzucone (nieznane albo niewykonalne teraz).
"""
import time

from . import port as portmod
from . import rigs_ik
from .ikbase import EngineBase, CatError, Rejected, NoReply, near
from .menudefs import CTCSS, DCS
from .rigs_ik import TONES38, TONES42, OLDK, FN_VFO
VV = ("TS-890S", "TS-990S", "TS-480SAT", "TS-480HX", "TS-590S", "TS-590SG")       # polecenie „kopia VFO-A do VFO-B” wg instrukcji

MODES = {"1": "LSB", "2": "USB", "3": "CW-U", "4": "FM", "5": "AM", "6": "RTTY-L", "7": "CW-L", "9": "RTTY-U"}
OM = dict(MODES, A="PSK", B="PSK-R", C="DATA-L", D="DATA-U", E="DATA-FM", F="DATA-AM")
OM_D = {"G": "DATA-L", "H": "DATA-U", "I": "DATA-FM", "J": "DATA-AM", "K": "DATA-L", "L": "DATA-U", "M": "DATA-FM", "N": "DATA-AM"}
BASE = {"DATA-L": "LSB", "DATA-U": "USB", "DATA-FM": "FM", "DATA-AM": "AM", "FM-N": "FM"}
KID = {"001": "TS-940S", "002": "TS-811", "003": "TS-711", "004": "TS-440S", "005": "R-5000", "006": "TS-140S", "007": "TS-790", "008": "TS-950S",
       "009": "TS-850S", "010": "TS-450S", "011": "TS-690S", "012": "TS-950SDX", "013": "TS-50S", "014": "TS-60S", "015": "TS-870S",
       "016": "TRC-80",        "017": "TS-570D", "018": "TS-570S", "019": "TS-2000", "020": "TS-480SAT", "021": "TS-590S", "022": "TS-990S",
       "023": "TS-590SG", "024": "TS-890S"}
FLOW = {"TS-450S", "TS-690S", "TS-850S", "TS-950S", "TS-950SDX", "TS-940S", "TS-440S", "TS-140S", "TS-680S", "TS-711", "TS-811",
        "TS-790", "R-5000", "TS-50S", "TS-60S", "TS-930S"}


def open_serial(port, baud, model="auto", stopbits=1, plan=(1, 0, False)):
    if port.upper().startswith("SIM"):
        from .iksim import KenSim
        return KenSim(port.split(":", 1)[1] if ":" in port else model)
    return portmod.open_port(port, baud, stopbits, *plan)


# strojenie skrzynki: AC z dwiema cyframi (pozostałe modele mają trzy)
AC2 = {"TS-870S", "TS-570D", "TS-570S"}


class LineEngine(EngineBase):
    """Wspólne dla Kenwood HF i TM/TH: wiersze tekstu zakończone znakiem TERM."""
    TERM = b";"
    REJ = ("?",)

    def _reset_rx(self):
        self._rx = b""
        try:
            self.ser.reset_input_buffer()
        except Exception:
            pass

    def _get(self, end):
        while True:
            i = self._rx.find(self.TERM)
            if i >= 0:
                f, self._rx = self._rx[:i], self._rx[i + 1:]
                f = f.decode("ascii", "replace").strip("\r\n")
                if f:
                    return f
                continue
            if time.monotonic() >= end:
                return None
            n = getattr(self.ser, "in_waiting", 0)
            self._rx += self.ser.read(n or 1)

    def _xfer(self, cmd, want=None, tries=2, timeout=None):
        """Zapytanie z odpowiedzią zaczynającą się od want (domyślnie 2 pierwsze litery)."""
        want = want or cmd[:2]
        with self._io:
            for t in range(tries):
                try:
                    self._flush()
                    self.ser.write(cmd.encode("ascii") + self.TERM)
                    self._raw("TX", cmd + ";" * (self.TERM == b";"))
                    end = time.monotonic() + (timeout or self._tmo)
                    while True:
                        r = self._get(end)
                        if r is None:
                            break
                        if r.startswith(want):
                            self._raw("RX", r)
                            return r
                        if r in self.REJ or r[:1] == "?":
                            self._raw("RX", r)
                            raise Rejected("Radio odrzuciło polecenie %s" % cmd)
                        if r in ("E", "O"):
                            break
                        self._unsol(r)
                except CatError:
                    raise
                except Exception as e:
                    self.last_error = str(e)
                    raise CatError(str(e))
            raise NoReply("brak odpowiedzi na %s" % cmd)

    def _flush(self):
        n = getattr(self.ser, "in_waiting", 0)
        while n:
            self._rx += self.ser.read(n)
            n = getattr(self.ser, "in_waiting", 0)
        while self.TERM in self._rx:
            r = self._get(0)
            if r and r[0] not in "?EO":
                self._unsol(r)
        if len(self._rx) > 4096:
            self._rx = b""

    def _unsol(self, r):
        pass

    def query(self, text, timeout=2.0):
        c = text.strip().rstrip(";\r")

        def go():
            try:
                return self._xfer(c, tries=1, timeout=0.5) + (";" if self.TERM == b";" else "")
            except Rejected:
                return "?;" if self.TERM == b";" else "?"
            except NoReply:
                return None
        return self.call(go, timeout)


class KenwoodEngine(LineEngine):
    protocol = "kenwood"

    def bauds(self, model):
        d = rigs_ik.DATA.get(model)
        if model in OLDK:
            return [4800, 9600, 57600] if d["baud"] <= 9600 else [4800, 9600, 38400, 57600]
        return [9600, 115200, 57600, 38400, 19200, 4800]

    def _open(self, port, baud, model, stopbits, plan=(1, 0, False)):
        self._tmo = 0.25 + 500.0 / baud
        self._baud = baud
        self._kid = ""
        # 4800 bd w Kenwoodach to zawsze 2 bity stopu
        return open_serial(port, baud, model, 2 if baud == 4800 and self.settings.get("stopbits") != 1 else stopbits, plan)

    def _hello(self, model):
        self._big = False
        try:
            self._kid = self._xfer("ID", tries=2)[2:5]
        except Rejected:
            self._kid = ""
            if model == "auto":
                raise NoReply()
        if model != "auto":
            return model
        m = KID.get(self._kid)
        if not m:
            raise CatError("Radio Kenwood zgłasza ID %s, którego program nie zna – wybierz model ręcznie w Ustawieniach." % self._kid)
        return m

    def reads_tx(self):
        return self._cat_ptt

    def _id_text(self):
        return self._kid

    def _no_answer(self, model, bauds):
        return ("Radio Kenwood nie odpowiada (%s bd). Sprawdź prędkość COM/USB w menu radia, kabel (pełny, z RTS/CTS) i czy radio "
                "jest włączone." % ", ".join(map(str, bauds)))

    # ------------------------------------------------------------ pomocnicze
    def rd(self, cmd, n=None):
        """Odczyt: zwraca to, co po poleceniu."""
        return self._xfer(cmd, cmd)[len(cmd):]

    def wr(self, cmd):
        """Zapis: Kenwood nie potwierdza, więc krótko patrzymy, czy nie przyszło '?;'."""
        with self._io:
            try:
                self._flush()
                self.ser.write(cmd.encode("ascii") + b";")
                self._raw("TX", cmd + ";")
                r = self._get(time.monotonic() + self.WGAP + 80.0 / self._baud)
                while r is not None:
                    if r[:1] == "?":
                        self._raw("RX", "?;")
                        raise Rejected("Radio odrzuciło polecenie %s" % cmd)
                    if r[0] not in "EO":
                        self._unsol(r)
                    r = self._get(0)
            except CatError:
                raise
            except Exception as e:
                raise CatError(str(e))
    WGAP = 0.03

    def _after_open(self):
        self._rm_on = False
        if self._big:
            self.wr("AI2")

    def _before_close(self):
        if self._big:
            self.wr("AI0")

    def _unsol(self, r):
        """Zmiany zgłaszane przez TS-890/990 (AI2)."""
        if not self._big or self.paused or not self.profile:
            return
        ch = {}
        if r[:2] == "TX":
            self._set(ch, "tx", True)
        elif r == "RX":
            self._set(ch, "tx", False)
        elif r[:2] == "FA" and r[2:].isdigit() and not getattr(self, "_swapped", False):
            self._set(ch, "freq_a", int(r[2:]))
        elif r[:3] == "OM0" and self._om(r):
            self._set(ch, "mode_a", self._om(r))
        if ch:
            self._raw("RX", "(AI) " + r)
            self._changed(ch)

    def _idle(self, t):
        end = time.monotonic() + t
        while not self._wake.is_set() and not self._stop.is_set() and time.monotonic() < end:
            self._wake.wait(0.02 if self._big else t)
            if self._big:
                try:
                    with self._io:
                        self._flush()
                except CatError:
                    raise
                except Exception as e:
                    raise CatError(str(e))
        self._wake.clear()

    def _try(self, cmd):
        try:
            self.wr(cmd)
            return True
        except Rejected:
            return False

    @property
    def tones(self):
        m = self.model
        return CTCSS if m in ("TS-890S", "TS-990S") else TONES42 if m in ("TS-590S", "TS-590SG", "TS-480SAT", "TS-480HX") else TONES38

    @property
    def tbase(self):
        return 0 if self.tones is not TONES38 else 1

    # ------------------------------------------------------------ odczyty
    def _build(self):
        m, c = self.model, self.profile["caps"]
        self._big = m in ("TS-890S", "TS-990S")
        self._sub = "0" if m == "TS-990S" else ""
        self._str = rigs_ik.DATA[m]["str"] or {"TS-890S": [[0, -54], [35, 0], [70, 60]], "TS-990S": [[0, -54], [35, 0], [70, 60]]}.get(
            m, [[0, -54], [15, 0], [30, 60]])
        self.fast = [("freq", self.r_big if self._big else self.r_if)]
        self.fast.append(("s", self.r_s))
        s0 = "0" if m == "TS-990S" else ""
        S = self.slow = [("freq_b", lambda: {"freq_b": int(self.rd("FB"))})]
        if self._big:                    # TS-890/990 nie mają IF; TX zgłaszają same (AI2)
            mv = "MV" + s0
            try:                         # część wersji oprogramowania zna jednak IF – wtedy stan TX czytamy
                if len(self._xfer("IF", tries=1)) >= 33:
                    self.fast.insert(1, ("tx", lambda: {"tx": self._xfer("IF")[28] == "1"}))
            except CatError:
                pass
            S += [("split", lambda: {"split": self.rd("TB") == "1"}), ("rit", lambda: {"rit": self.rd("RT") == "1"}),
                  ("xit", lambda: {"xit": self.rd("XT") == "1"}), ("clar", self.r_rf),
                  ("vfo", lambda: {"vfo_mem": "VFO" if self.rd(mv) == "0" else "MEM"})]
        num = lambda k, cmd: (k, lambda: {k: int(self.rd(cmd)[-3:])})
        s = self._sub
        if m == "TS-990S":
            self._ag = "AG0"
        elif m in ("TS-890S", "TS-570D", "TS-570S", "TS-870S"):
            self._ag = "AG"
        else:
            self._ag = "AG0"
        self._sq = "SQ" if m in ("TS-890S", "TS-570D", "TS-570S", "TS-870S") else "SQ0"
        self._rg = "RG" + s
        for k, cmd in (("af", self._ag), ("rf", self._rg), ("sql", self._sq), ("mic", "MG"), ("pwr", "PC"), ("ks", "KS")):
            if c.get(k):
                S.append(num(k, cmd))
        self._nb, self._pr = ("NB1" + s, "PR0") if self._big else ("NB", "PR")
        self._nr, self._bc = "NR" + s, "BC" + s
        self._rl = "RL1" + s if self._big else "RL"
        flag = lambda k, cmd: (k, lambda: {k: self.rd(cmd)[:1] not in ("0", "")}, True)
        for k, cmd in (("nb", self._nb), ("nr", self._nr), ("dnf", self._bc), ("proc", self._pr), ("vox", "VX"), ("lock", "LK")):
            if c.get(k):
                S.append(flag(k, cmd))
        if c.get("notch"):
            S.append(flag("notch", "NT" + s))
        if c.get("nr_level"):
            S.append(("nr_level", lambda: {"nr_level": int(self.rd(self._rl)[-2:])} if self.state.get("nr") else {}))
        if c.get("agc"):
            S.append(("agc", self.r_agc, True))
        if c.get("ipo"):
            S.append(("ipo", lambda: {"ipo": self.profile["caps"]["ipo"][min(int(self.r_pa()[:1]), len(self.profile["caps"]["ipo"]) - 1)]}))
        if c.get("att"):
            S.append(("att", self.r_att))
        if c.get("atu"):
            S.append(("atu", self.r_atu))
        if c.get("shift"):
            S.append(("shift", lambda: {"shift": int(self.rd("IS").replace(" ", "+"))}, True))
        if c.get("tone") and self._has_tone():
            S.append(("tone_mode", self.r_tone_mode, True))
            S.append(("tone", self.r_tone, True))
        if m == "TS-790":
            S.append(("tsql", lambda: {"tone_mode": 1} if self.rd("CT")[:1] == "1" else {"tone_mode": 0} if self.state.get("tone_mode") == 1 else {}))
        if c.get("rpt") and m != "TS-790":
            S.append(("rpt", lambda: {"rpt_shift": min(2, int(self.rd("OS")))}, True))
        self.txr = []
        if c.get("meter_tx"):
            self.txr = [("po", self.r_po), ("rm", self.r_rm)]

    def _has_tone(self):
        return self.model not in ("TS-870S", "TS-790")

    def r_pa(self, cmd="PA"):
        if self.model != "TS-990S":
            return self.rd(cmd)
        try:                                     # instrukcja TS-990 podaje odczyt „PA;” z odpowiedzią PA<pasmo><stan>
            return self._xfer(cmd, cmd + "0")[3:]
        except (NoReply, Rejected):
            return self.rd(cmd + "0")

    def r_if(self):
        r = self._xfer("IF")[2:]
        if len(r) < 31:
            return {}
        d = {"freq_a": int(r[0:11])}
        d["clar"] = int(r[15:21].replace(" ", "") or 0)      # TS-2000: 6 znaków, pozostałe: spacja + 5
        d["rit"], d["xit"] = r[21] == "1", r[22] == "1"
        mem = r[28] == "2" or (r[28] == "3" and self.model != "TS-2000")
        d["vfo_mem"] = "MEM" if mem else "CALL" if r[28] == "3" else "VFO"
        ch = r[23:26].strip().replace(" ", "0")
        if mem and ch.isdigit():
            d["mem_ch"] = "%03d" % int(ch)
        if self._cat_ptt:
            d["tx"] = r[26] == "1"
        self._rxvfo = r[28]
        d["split"] = r[30] == "1"
        m = MODES.get(r[27])
        if "DATA-U" in self.profile["modes"] and m in ("LSB", "USB", "FM", "AM") and self.rd("DA") == "1":
            m = {"LSB": "DATA-L", "USB": "DATA-U", "FM": "DATA-FM", "AM": "DATA-AM"}[m]
        if m:
            d["mode_a"] = m
        if self.model == "TS-790" and len(r) >= 35:         # ton i przesunięcie da się odczytać tylko stąd
            if self.profile["caps"].get("rpt"):
                d["rpt_shift"] = {"1": 1, "2": 2}.get(r[34], 0)
            if r[31] in "01" and self.state.get("tone_mode") != 1:
                d["tone_mode"] = 2 if r[31] == "1" else 0
            i = int(r[32:34].strip() or 0) - 1
            if 0 <= i < len(TONES38):
                d["tone"] = near(CTCSS, TONES38[i])
        if d["freq_a"] == 0:
            d.pop("freq_a")
        self._swapped = r[28] == "1"             # radio słucha na VFO-B: pokazujemy je jako główne
        return {k: v for k, v in d.items() if v is not None}

    def _om(self, c):
        return OM.get(c[-1:]) or OM_D.get(c[-1:])

    def r_big(self):
        d = {"freq_a": int(self.rd("FA").strip() or 0), "mode_a": self._om(self.rd("OM0"))}
        if self.model == "TS-990S":
            if self.state.get("vfo_mem") == "MEM":
                d["mem_ch"] = self.rd("MN0")
            return {k: v for k, v in d.items() if v}
        fr = self.rd("FR")
        self._swapped = fr == "1"
        if self._swapped:
            d["freq_a"] = int(self.rd("FB"))
        if fr == "3":
            try:
                d["mem_ch"] = self.rd("MN")
            except Rejected:
                pass
        return {k: v for k, v in d.items() if v is not None}

    def r_s(self):
        if self.state.get("tx"):
            return {}
        r = self.rd("SM" if self.model in ("TS-890S",) or self.model in OLDK or self.model in ("TS-570D", "TS-570S", "TS-870S") else "SM0")
        raw = rigs_ik.s_from_db(rigs_ik.interp(self._str, int(r[-4:])))
        from .rigs import s_text
        return {"s_raw": raw, "s_text": s_text(raw)}

    def r_po(self):
        n = int(self.rd("SM" if self.model in ("TS-890S", "TS-570D", "TS-570S", "TS-870S") else "SM0")[-4:])
        full = {"TS-890S": 70, "TS-990S": 70, "TS-480SAT": 20, "TS-480HX": 20, "TS-570D": 15, "TS-570S": 15}.get(self.model, 30)
        # słupek mocy jest nieliniowy: ok. 60 % długości = połowa mocy
        return {"po": round(rigs_ik.interp([(0, 0), (0.35, .2), (0.6, .5), (0.85, 1.0), (1, 1.2)], n / full) * self.max_power(), 1)}

    def r_rm(self):
        full = {"TS-890S": 70, "TS-990S": 70, "TS-480SAT": 10, "TS-480HX": 10, "TS-570D": 8, "TS-570S": 8}.get(self.model, 30)
        out = {}
        swr = [(a / full, b) for a, b in rigs_ik.DATA[self.model]["swr"]] or [(0, 1), (.2, 1.5), (.4, 2), (.6, 3), (1, 10)]
        if self.model in ("TS-480SAT", "TS-480HX"):
            swr = [(0, 1), (.2, 1.5), (.4, 2), (.6, 3), (1, 10)]
        with self._io:
            if self._big:
                sel = {"1": "alc", "2": "swr", "3": "comp", "4": "idd", "5": "vdd"}
                if not getattr(self, "_rm_on", False):
                    for i in "12345":
                        self._try("RM%s1" % i)
                    self._rm_on = True
                r = [self._xfer("RM")]
                end = time.monotonic() + 0.03
                while True:
                    x = self._get(end)
                    if x is None:
                        break
                    r.append(x)
            else:
                sel = {"1": "swr", "2": "comp", "3": "alc"}
                r = [self._xfer("RM")]
                end = time.monotonic() + 0.03
                x = self._get(end)
                while x is not None:
                    r.append(x)
                    x = self._get(end)
        for x in r:
            if not x.startswith("RM") or len(x) < 7:
                continue
            k, v = sel.get(x[2]), int(x[3:7]) / full
            if k == "swr":
                out[k] = round(rigs_ik.interp(swr, v), 2)
            elif k in ("alc", "comp"):
                out[k] = min(255, round(v * 255))
            elif k == "idd":
                out[k] = round(v * 25, 1)
            elif k == "vdd":
                out[k] = round(10 + v * 6, 1)
        return out

    def r_agc(self):
        c = self.profile["caps"]["agc"]
        m = self.model
        if m == "TS-990S":
            return {"agc": {"0": "OFF", "1": "SLOW", "2": "MID", "3": "FAST"}.get(self.rd("GC0")[:1])}
        if m in ("TS-890S", "TS-590S", "TS-590SG"):
            v = int(self.rd("GC")[:1])
            return {"agc": c[v]} if v < len(c) else {}
        r = self.rd("GT").strip()
        if not r:
            return {}
        v = int(r)
        if m.startswith("TS-480"):
            return {"agc": c[v]} if v < len(c) else {}
        if m == "TS-2000":
            return {"agc": "OFF" if v == 0 else "FAST" if v <= 6 else "MID" if v <= 13 else "SLOW"}
        return {"agc": "FAST" if v <= 2 else "SLOW"}

    def r_att(self):
        c = self.profile["caps"]["att"]
        r = self.rd("RA" + self._sub)
        v = int(r[:1] if self._big else r[:2])
        return {"att": c[min(v, len(c) - 1)]}

    def r_atu(self):
        r = self.rd("AC")
        return {"atu": r[1:2] == "1", "atu_tuning": r[2:3] == "1"}

    def r_rf(self):
        r = self.rd("RF")
        v = int(r[1:5])
        return {"clar": -v if r[0] == "1" else v}

    def r_tone_mode(self):
        if self.model == "TS-890S":
            return {"tone_mode": {"0": 0, "1": 2, "2": 1, "3": 1}[self.rd("TO")[:1]]}
        if self.model == "TS-990S":
            return {"tone_mode": {"0": 0, "1": 2, "2": 1, "3": 1}[self.rd("TO0")[:1]]}
        if self.model == "TS-2000" and self.rd("DQ")[:1] == "1":
            return {"tone_mode": 3}
        if self.rd("CT")[:1] != "0":
            return {"tone_mode": 1}
        return {"tone_mode": 2 if self.rd("TO")[:1] == "1" else 0}

    def r_tone(self):
        i = int((self.r_pa("CN") if self.state.get("tone_mode") == 1 else self.rd("TN" + self._sub))[:2]) - self.tbase
        return {"tone": near(CTCSS, self.tones[i])} if 0 <= i < len(self.tones) else {}

    # ------------------------------------------------------------ zapisy
    def w_freq(self, vfo, hz):
        if getattr(self, "_swapped", False):
            vfo = "B" if vfo == "A" else "A"
        self.wr("F%s%011d" % (vfo, hz))

    def can_mode_b(self):
        return not self._big and self.cap("vfo_b")

    def w_mode_b(self, name):
        """Tryb VFO-B w radiach bez kopii A=B: wybierz VFO-B, ustaw tryb i wróć (wybór VFO wyłącza split)."""
        fn = self.model in FN_VFO
        a, b = ("1", "0") if getattr(self, "_swapped", False) else ("0", "1")
        self.wr(("FN" if fn else "FR") + b)
        try:
            self.w_mode(name)
        finally:
            self.wr(("FN" if fn else "FR") + a)
            if not fn and self.state.get("split"):
                self.wr("FT" + b)

    def w_mode(self, name):
        b = BASE.get(name, name)
        if self._big:
            code = {v: k for k, v in OM.items()}[name if name in OM.values() else b]
            self.wr("OM0" + code)
            return
        self.wr("MD" + {v: k for k, v in MODES.items()}[b])
        if "DATA-U" in self.profile["modes"] and b in ("LSB", "USB", "FM", "AM"):
            self._try("DA%d" % (name.startswith("DATA")))

    def w_ptt(self, on):
        if self.ptt_line != "cat":
            return self._line(on)
        if on:
            data = (self.state.get("mode_a") or "").startswith("DATA") or self.settings.get("ken_tx1")
            self.wr("TX1" if data and self.model in ("TS-590S", "TS-590SG", "TS-890S", "TS-990S", "TS-480SAT", "TS-480HX") else "TX")
        else:
            self.wr("RX")
            if self._big:
                self._tx_off = False                 # stanu TX nie da się odczytać; radio zgłasza go samo

    def _release_tx(self):
        self.w_ptt(False)

    def w_level(self, k, v):
        if k == "shift":
            return self.wr("IS%s%04d" % ("-" if v < 0 else "+" if self.model != "TS-2000" else " ", abs(v)))
        cmd = {"af": self._ag, "rf": self._rg, "sql": self._sq, "mic": "MG", "pwr": "PC", "ks": "KS"}.get(k)
        if cmd:
            return self.wr("%s%03d" % (cmd, v))
        if k == "nr_level":
            self.wr("%s%02d" % (self._rl, v))

    def w_toggle(self, k, on):
        if k == "notch":                         # TS-590: drugi znak to szerokość filtra ręcznego
            return self.wr("NT%s%d%s" % (self._sub, on, "0" if self.model.startswith("TS-590") else ""))
        cmd = {"nb": self._nb, "nr": self._nr, "dnf": self._bc, "proc": self._pr, "vox": "VX", "rit": "RT", "xit": "XT"}.get(k)
        if cmd:
            return self.wr("%s%d" % (cmd, on))
        if k == "lock":
            if self.model == "TS-990S":          # osobna blokada pasma głównego i drugiego
                return self.wr("LK%d%s" % (on, (self.rd("LK") + "0")[1]))
            return self.wr("LK%d%s" % (on, "0" if self.model in ("TS-480SAT", "TS-480HX", "TS-2000", "TS-590S", "TS-590SG") else ""))
        if k == "atu":
            return self.wr("AC%s%d0" % ("" if self.model in AC2 else "1", on))
        if k == "split":
            if self._big:
                return self.wr("TB%d" % on)
            if self.model in FN_VFO:
                return self.wr("SP%d" % on)
            rx = "1" if getattr(self, "_swapped", False) else "0"
            self.wr("FR" + rx)
            if on:
                self.wr("FT" + ("0" if rx == "1" else "1"))

    def w_select(self, k, v):
        lst = self.profile["caps"][k]
        i = lst.index(v)
        m = self.model
        if k == "agc":
            if self._big or m.startswith("TS-590"):
                return self.wr("GC%s%d" % (self._sub, i))
            if m.startswith("TS-480"):
                return self.wr("GT%03d" % i)
            return self.wr("GT%03d" % {"OFF": 0, "FAST": 5 if m == "TS-2000" else 2, "MID": 10, "SLOW": 20 if m == "TS-2000" else 4}[v])
        if k == "ipo":
            return self.wr("PA%s%d" % (self._sub, i))
        if k == "att":
            return self.wr(("RA%s%d" % (self._sub, i)) if self._big else "RA%02d" % i)

    def w_action(self, a):
        if a == "swap":
            fa, fb = int(self.rd("FA")), int(self.rd("FB"))
            self.wr("FA%011d" % fb)
            self.wr("FB%011d" % fa)
            self.put_state(freq_a=fb, freq_b=fa)
        elif a == "a_to_b":
            if self.model in VV:
                self.wr("VV")
            else:                                # reszta nie ma takiego polecenia: tryb i częstotliwość przepisuje program
                fa = int(self.state.get("freq_a") or 0)
                if self.state.get("mode_a"):
                    self.w_mode_b(self.state["mode_a"])
                self.w_freq("B", fa)
                self.put_state(freq_b=fa)
        elif a == "atu_tune":
            self.wr("AC11" if self.model in AC2 else "AC111")
        elif a == "clar_clear":
            self.wr("RC")
            self.put_state(clar=0)
        elif a == "qmb_store":
            self.wr("QI")
        elif a == "qmb_recall":
            self.wr("QR%d0" % (self.state.get("vfo_mem") != "QMB"))
        elif a in ("band_up", "band_down"):
            n = 1 if a == "band_up" else -1
            if not self._big and not self.model.startswith("TS-590"):
                return self.wr("BU" if n > 0 else "BD")
            # TS-590/890/990: samo BU/BD to krok mikrofonem; pasmo wybiera numer 00 (1,8 MHz) – 09 (50 MHz)
            f, tops = int(self.state.get("freq_a") or 0), [3, 6, 8, 12, 16, 20, 23, 26, 40, 80]
            i = next((k for k, x in enumerate(tops) if f < x * 1_000_000), 9)
            self.wr("BU%s%02d" % ("0" if self._big else "", (i + n) % 10))

    def w_clar(self, v):
        self.wr("RC")
        if v:
            if self.model in OLDK or self.model in ("TS-870S", "TS-570D", "TS-570S"):
                for _ in range(min(200, abs(v) // 10)):        # te radia mają tylko krok RU/RD
                    self.wr("RU" if v > 0 else "RD")
            else:
                self.wr("%s%05d" % ("RU" if v > 0 else "RD", abs(v)))

    def w_repeater(self, shift=None, offset_hz=None, tone_mode=None, ctcss=None, dcs=None):
        c, m = self.profile["caps"], self.model
        if shift is not None:
            if c.get("rpt"):
                self._try("OS%d" % int(shift))
                if offset_hz and c.get("offset"):
                    self._try("OF%09d" % int(offset_hz))
            else:
                self._split_shift(shift, offset_hz)
        if not c.get("tone"):
            return
        s = self._sub
        if ctcss:
            i = near(self.tones, float(ctcss)) + self.tbase
            self._try("TN%s%02d" % (s, i))
            self._try("CN%s%02d" % (s, i))
        if dcs and m == "TS-2000":
            self._try("QC%03d" % DCS.index(int(dcs)))
        if tone_mode is not None:
            t = int(tone_mode)
            if self._big:
                self._try("TO%s%d" % (s, {0: 0, 1: 2, 2: 1}.get(t, 0)))
            else:
                self._try("TO%d" % (t == 2))
                self._try("CT%d" % (t == 1))
                if m == "TS-2000":
                    self._try("DQ%d" % (t == 3))

    # ------------------------------------------------------------ zasilanie
    def w_power_on(self):
        self.ser.write(b";")
        time.sleep(0.25)
        self.ser.write(b";;;PS1;")
        self._raw("TX", "; (budzenie) PS1;")

    def w_power_off(self):
        self.wr("PS0")

    def _awake(self):
        try:
            return self.rd("PS")[:1] == "1"
        except CatError:
            return False

    # ------------------------------------------------------------ pamięci
    def _mc(self, ch):
        n = int(ch)
        if self._big:
            return "MN%s%03d" % (self._sub, n)
        if self.model in ("TS-2000", "TS-590S", "TS-590SG", "TS-480SAT", "TS-480HX"):
            return "MC%03d" % n
        return "MC %02d" % n

    def mem_recall(self, ch):
        if self._big:
            self.wr("MV%s1" % self._sub)
            self.wr(self._mc(ch))
        else:
            self.wr(("FN2" if self.model in FN_VFO else "FR2"))
            self.wr(self._mc(ch))
        self.put_state(vfo_mem="MEM", mem_ch=ch)

    def vfo_mode(self, mem):
        if self._big:
            self.wr("MV%s%d" % (self._sub, mem))
        else:
            self.wr(("FN" if self.model in FN_VFO else "FR") + ("2" if mem else "0"))
        self.put_state(vfo_mem="MEM" if mem else "VFO")

    def step_ch(self, n):
        chs = self.profile["channels"]
        cur = self.state.get("mem_ch")
        self.mem_recall(chs[(chs.index(cur) + n) % len(chs)] if cur in chs else chs[0])

    def _long(self):
        return self.model in ("TS-2000", "TS-480SAT", "TS-480HX", "TS-590S", "TS-590SG")

    def _tones_of(self, d, ts, tn, cn, dc=None):
        tm = {"0": 0, "1": 2, "2": 1, "3": 3 if self.model == "TS-2000" else 1}.get(ts, 0)
        d["tone_mode"] = tm
        i = int((cn if tm == 1 else tn) or 0) - self.tbase
        if tm in (1, 2) and 0 <= i < len(self.tones):
            d["ctcss"] = self.tones[i]
        if tm == 3 and dc and int(dc) < len(DCS):
            d["dcs"] = DCS[int(dc)]

    def _shift_of(self, d, tx):
        if tx and tx != d["freq"]:
            d["shift"] = 1 if tx > d["freq"] else 2
            d["offset_khz"] = round(abs(tx - d["freq"]) / 1000)

    def mem_read(self, ch):
        d = {"ch": ch, "clar": 0, "shift": 0, "offset_khz": 0, "tone_mode": 0}
        n = int(ch)
        try:
            if self._big:
                r = self._xfer("MA0%03d" % n, "MA0")[6:]
                return self._ma0(d, r)
            if self._long():
                r = self._xfer("MR0%03d" % n)[6:]
                if not r[:11].strip("0 "):
                    return None
                d["freq"], md = int(r[:11]), MODES.get(r[11])
                self._tones_of(d, r[13], r[14:16], r[16:18], r[18:21])
                if self.model.startswith("TS-590"):
                    if r[12] == "1" and md in ("LSB", "USB", "FM", "AM"):
                        md = {"LSB": "DATA-L", "USB": "DATA-U", "FM": "DATA-FM", "AM": "DATA-AM"}[md]
                if self.model == "TS-2000":
                    d["shift"] = int(r[22]) if r[22] in "12" else 0
                    d["offset_khz"] = round(int(r[23:32]) / 1000)
                d["name"] = r[35:43].rstrip()
                if self.model != "TS-2000" or not d["shift"]:
                    t = self._xfer("MR1%03d" % n)[6:]
                    self._shift_of(d, int(t[:11] or 0))
            else:
                r = self._xfer("MR0 %02d" % n)[6:]
                if not r[:11].strip("0 "):
                    return None
                d["freq"], md = int(r[:11]), MODES.get(r[11])
                self._tones_of(d, "1" if r[13:14] == "1" else "0", r[14:16].strip() or "0", None)
                self._shift_of(d, int(self._xfer("MR1 %02d" % n)[6:17].strip() or 0))
        except (Rejected, ValueError, IndexError):
            return None
        d["mode"] = md or "FM"
        return d

    def _ma0(self, d, r):
        if self.model == "TS-990S":
            r = r[1:]
        if not r[:11].strip("0 "):
            return None
        d["freq"], d["mode"] = int(r[:11]), self._om(r[11]) or "FM"
        self._tones_of(d, {"3": "2"}.get(r[13], r[13]), r[14:16], r[16:18])
        if self.model == "TS-890S":
            if r[31:32] == "1":
                self._shift_of(d, int(r[18:29]))
            d["name"] = r[33:43].rstrip()
        else:
            if r[36:37] == "1":
                self._shift_of(d, int(r[18:29].strip() or 0))
            d["name"] = r[39:49].rstrip()
        return d

    def mem_write(self, d):
        n, f = int(d["ch"]), int(d["freq"])
        sh, off = int(d.get("shift") or 0), int(d.get("offset_khz") or 0) * 1000
        if sh and not off:
            raise CatError("Kanał %s: podaj przesunięcie w kHz" % d["ch"])
        tx = f + (off if sh == 1 else -off if sh == 2 else 0)
        tm = int(d.get("tone_mode") or 0)
        if tm == 3 and self.model != "TS-2000":
            raise CatError("Kanał %s: DCS niedostępny w %s" % (d["ch"], self.model))
        i = near(self.tones, float(d.get("ctcss") or 88.5)) + self.tbase
        ts = {0: 0, 1: 2, 2: 1, 3: 3}[tm]
        b = BASE.get(d["mode"], d["mode"])
        md = {v: k for k, v in MODES.items()}.get(b, "4")
        nm = "".join(x if 32 <= ord(x) < 127 and x != ";" else "?" for x in (d.get("name") or ""))
        if self._big:
            om = {v: k for k, v in OM.items()}[d["mode"] if d["mode"] in OM.values() else b]
            half = "%011d%s0" % (f, om)
            self.wr("MA0%03d%s%d%02d%02d%011d%s0%d0%s" % (n, half, ts, i, i, tx, om, sh != 0, nm[:10]))
        elif self._long():
            t2k = self.model == "TS-2000"
            dc = DCS.index(int(d["dcs"])) if tm == 3 and d.get("dcs") in DCS else 0
            data = "1" if d["mode"].startswith("DATA") else "0"

            def rec(p, hz, split_sh):
                return "MW%d%03d%011d%s%s%d%02d%02d%03d0%d%09d%s0%s" % (
                    p, n, hz, md, data if self.model.startswith("TS-590") else "0", ts, i, i, dc,
                    split_sh, off if split_sh else 0, "00", nm[:8])
            self.wr(rec(0, f, sh if t2k else 0))
            if sh and not t2k:
                self.wr(rec(1, tx, 0))
        else:
            tn = "%s%02d " % ("1" if tm == 2 else "0", i if tm == 2 else 0)
            self.wr("MW0 %02d%011d%s0%s" % (n, f, md, tn))
            self.wr("MW1 %02d%011d%s0%s" % (n, tx if sh else 0, md if sh else "0", tn))
        time.sleep(0.08)
        return self.mem_read(d["ch"])

    # ------------------------------------------------------------ zegar (TS-890, TS-990 – bez sekund)
    def clock_set(self, tz_min):
        lt = time.localtime()
        self._try("CK2%03d" % (56 + round(tz_min / 15)))
        self.wr("CK0" + time.strftime("%y%m%d%H%M" if self.model == "TS-990S" else "%y%m%d%H%M%S", lt))

    def clock_get(self):
        r = self.rd("CK0")
        z = (int(self.rd("CK2")) - 56) * 15
        return {"date": "20" + r[:6], "time": r[6:12].ljust(6, "0"), "tz": "%s%02d%02d" % ("-" if z < 0 else "+", abs(z) // 60, abs(z) % 60)}

    # ------------------------------------------------------------ okno RADIO
    def items(self):
        m, c = self.model, self.profile["caps"]
        old = m in OLDK
        L = []

        def num(i, g, n, cmd, w, lo, hi, **k):
            L.append(dict(dict(id=i, grp=g, name=n, kind="int", min=lo, max=hi, get=lambda: int(self.rd(cmd)[-w:]),
                               set=lambda v: self.wr("%s%0*d" % (cmd, w, int(v)))), **k))

        def tog(i, g, n, cmd, **k):
            L.append(dict(id=i, grp=g, name=n, kind="toggle", get=lambda: self.rd(cmd)[:1] not in ("0", ""),
                          set=lambda v: self.wr("%s%d" % (cmd, bool(v))), **k))

        def en(i, g, n, cmd, opts, get=None, st=None, **k):
            L.append(dict(id=i, grp=g, name=n, kind="enum", get=get or (lambda: self.rd(cmd)),
                          set=st or (lambda v: self.wr(cmd + str(v))), opts=[[str(a), b] for a, b in opts], **k))

        def act(i, g, n, cmd, **k):
            L.append(dict(id=i, grp=g, name=n, kind="action", get=None, set=(lambda v: cmd()) if callable(cmd) else (lambda v: self.wr(cmd)), **k))
        G = "VFO i strojenie"
        act("up", G, "Mikrofon UP", "UP")
        act("dn", G, "Mikrofon DOWN", "DN")
        new = not old
        if new:
            if m not in ("TS-570D", "TS-570S", "TS-870S"):
                act("vv", G, "MAIN → SUB" if m == "TS-990S" else "VFO A = B", "VV")
            tog("fs", G, "FINE (dokładne strojenie)", "FS") if not self._big else None
            tog("sc", G, "Skanowanie", "SC") if not self._big and m != "TS-870S" else None
            if self._big:
                en("sc", G, "Skanowanie", "SC0", [(0, "wył."), (1, "wł.")], get=lambda: self.rd("SC0")[-2:-1] if m == "TS-890S" else str(int(self.rd("SC0")[-2:-1] != "0")))
                en("an", G, "Antena", "AN", [(i, "ANT %d" % i) for i in range(1, 3 if m == "TS-890S" else 5)],
                   get=lambda: self.rd("AN" if m == "TS-890S" else "AN0")[0 if m == "TS-890S" else 1],
                   st=lambda v: self.wr(("AN%s999" if m == "TS-890S" else "AN00%s99") % v))
            else:
                en("an", G, "Antena", "AN", [(1, "ANT 1"), (2, "ANT 2")], get=lambda: self.rd("AN")[:1],
                   st=lambda v: self.wr("AN%s%s" % (v, "99" if m.startswith("TS-590") else "")))
        else:
            act("sc1", G, "Skanowanie START", "SC1")
            act("sc0", G, "Skanowanie STOP", "SC0")
        if new:
            G = "Odbiornik (DSP, filtry)"
            r15 = 21 if m.startswith("TS-570") else 12
            if m == "TS-870S":
                num("fw", G, "Szerokość CW/FSK albo dolna granica SSB/AM (×10 Hz)", "FW", 4, 0, 100)
                L.append(dict(id="ish", grp=G, name="IS: górna granica filtra SSB/AM, przesunięcie CW (Hz)", kind="int", min=400, max=7000, step=100, unit="Hz",
                              get=lambda: int(self.rd("IS")[-4:]), set=lambda v: self.wr("IS+%04d" % int(v))))
                num("gt", G, "Stała czasowa AGC (0–5 = wył.)", "GT", 3, 0, 20)
                tog("aip", G, "AIP", "MX")
            elif m.startswith("TS-590") or self._big:
                num("sh", G, "Filtr – górna granica (kod)", "SH0" if self._big else "SH", 3 if m == "TS-890S" else 2, 0, 27 if self._big else 13)
                num("sl", G, "Filtr – dolna granica (kod)", "SL0" if self._big else "SL", 2, 0, 27 if self._big else 11)
            else:
                num("sh", G, "Filtr – górna granica (kod)", "SH", 2, 0, 13 if m.startswith("TS-480") else r15 - 1)
                num("sl", G, "Filtr – dolna granica (kod)", "SL", 2, 0, r15 - 1)
            if self._big:
                num("nl", G, "Poziom NB1", "NL1" + self._sub, 3, 1, 20 if m == "TS-890S" else 32)
                tog("nb2", G, "NB2", "NB2" + self._sub)
                num("nl2", G, "Poziom NB2", "NL2" + self._sub, 3, 1, 10 if m == "TS-890S" else 32)
            else:
                if m != "TS-870S":
                    num("fw", G, "Szerokość filtra CW/FSK", "FW", 4, 0, 2500, unit="Hz")
                if not m.startswith("TS-570"):
                    num("nl", G, "Poziom NB", "NL", 3, 1, 255 if m == "TS-870S" else 10)
            if m == "TS-2000" or m.startswith("TS-590"):
                L.append(dict(id="ish", grp=G, name="IF SHIFT w CW (Hz)", kind="int", min=400 if m == "TS-2000" else 300, max=1000, step=50, unit="Hz",
                              get=lambda: int(self.rd("IS")[-4:]), set=lambda v: self.wr("IS %04d" % int(v))))
            if m != "TS-870S":
                en("nr2", G, "Redukcja szumów", self._nr, [(0, "wył."), (1, "NR1"), (2, "NR2")])
                en("bc2", G, "Beat cancel", self._bc, [(0, "wył."), (1, "auto"), (2, "ręczny")] if m == "TS-2000" else [(0, "wył."), (1, "BC1"), (2, "BC2")])
            if m == "TS-2000":
                num("bp", G, "Beat cancel ręczny – położenie", "BP", 3, 0, 63)
            if m.startswith("TS-590") or m == "TS-990S":
                en("nt", G, "Filtr NOTCH", "NT" + self._sub, [(0, "wył."), (1, "auto"), (2, "ręczny")] + ([(3, "BEF")] if self._sub else []),
                   get=lambda: self.rd("NT" + self._sub)[:1], st=lambda v: self.wr("NT%s%s%s" % (self._sub, v, "" if self._sub else "0")))
            if m.startswith("TS-590") or self._big:
                num("bp", G, "Położenie filtra NOTCH", "BP" + self._sub, 3, 0, 127 if m != "TS-890S" else 255,
                    get=lambda: int(self.r_pa("BP")[-3:]))
            G = "Nadawanie"
            pmax = 255 if m in ("TS-870S", "TS-990S") else 100
            if not m.startswith("TS-570"):
                L.append(dict(id="pl", grp=G, name="Kompresor – poziom wejściowy", kind="int", min=0, max=pmax, get=lambda: int(self.rd("PL")[:3]),
                              set=lambda v: self.wr("PL%03d%s" % (int(v), self.rd("PL")[3:6]))))
                L.append(dict(id="plo", grp=G, name="Kompresor – poziom wyjściowy", kind="int", min=0, max=pmax, get=lambda: int(self.rd("PL")[3:6]),
                              set=lambda v: self.wr("PL%s%03d" % (self.rd("PL")[:3], int(v)))))
            if m != "TS-870S":
                num("vg", G, "Czułość VOX", "VG" if not self._big else "VG00", 3, 0, 9 if not self._big else 255 if m == "TS-990S" else 20)
            if self._big:
                num("vd", G, "Opóźnienie VOX", "VD0", 3, 0, 20, scale=150, unit="ms")
            else:
                num("vd", G, "Opóźnienie VOX", "VD", 4, *((150, 2700) if m == "TS-870S" else (0, 3000)), step=150, unit="ms")
            if m == "TS-870S":
                tog("mon", G, "Monitor TX", "MN")
            if not m.startswith("TS-570"):
                num("ml", G, "Poziom monitora", "ML", 3, 0, {"TS-870S": 255, "TS-990S": 255, "TS-890S": 20, "TS-590SG": 20}.get(m, 9))
            if m.startswith("TS-590"):
                k = "063" if m == "TS-590S" else "069"
                en("ds", G, "Źródło modulacji DATA (menu %s)" % k, "EX%s0000" % k, [(0, "ACC2"), (1, "USB")])
            if m == "TS-890S":
                en("ms", G, "Źródło dźwięku przy PTT DATA (tył)", "MS1", [("00", "wył."), ("01", "ACC2"), ("02", "USB"), ("03", "LAN")])
            G = "CW"
            if self._big or m.startswith("TS-570"):      # pozostałe mają ton CW tylko w menu EX
                lo, st, hi = (300, 5, 1100) if m == "TS-890S" else (300, 10, 1100) if m == "TS-990S" else (400, 50, 1000)
                w = 3 if self._big else 2
                L.append(dict(id="pt", grp=G, name="Ton CW (PITCH)", kind="int", min=lo, max=hi, step=st, unit="Hz",
                              get=lambda: lo + st * int(self.rd("PT")[-w:]), set=lambda v: self.wr("PT%0*d" % (w, round((int(v) - lo) / st)))))
            if m == "TS-870S":
                en("bi", G, "BREAK-IN", "BI", [(1, "SEMI"), (2, "FULL")])
            num("sd", G, "Opóźnienie BREAK-IN" if m == "TS-870S" else "Opóźnienie BREAK-IN (0 = FULL)", "SD", 4, *((50, 800) if m == "TS-870S" else (0, 1000)), step=50, unit="ms")
            if m != "TS-870S":
                tog("ca", G, "CW auto zero-beat", "CA" + self._sub)
            L.append(dict(id="ky", grp=G, name="Nadaj tekst CW (do 24 znaków)", kind="text", max=24, get=None,
                          set=lambda v: self.wr("KY " + str(v).upper()[:24].ljust(0 if m == "TS-890S" else 24)), confirm="Radio nada wpisany tekst telegrafią. Nadać?"))
        if c.get("fm_panel"):
            G = "FM i przemienniki"
            if c.get("rpt"):
                en("os", G, "Przesunięcie przemiennika", "OS", [(0, "simpleks"), (1, "+ (w górę)"), (2, "− (w dół)")],
                   st=lambda v: self.w_repeater(int(v)), get=lambda: str(self.state.get("rpt_shift") or 0))
                if c.get("offset"):
                    L.append(dict(id="offs", grp=G, name="Wartość przesunięcia", kind="int", min=0, max=59950, unit="kHz", step=50,
                                  get=lambda: round(int(self.rd("OF")) / 1000), set=lambda v: self.wr("OF%09d" % (int(v) * 1000))))
            if c.get("tone"):
                en("ct", G, "Ton (tryb)", "", [(0, "wył."), (1, "CTCSS"), (2, "TONE (nadawanie)")] + ([(3, "DCS")] if c.get("dcs_ok") else []),
                   get=lambda: str(self.r_tone_mode()["tone_mode"] if m != "TS-790" else self.state.get("tone_mode") or 0), st=lambda v: self.w_repeater(tone_mode=int(v)))
                L.append(dict(id="cn", grp=G, name="Ton CTCSS", kind="tone",
                              get=lambda: self.r_tone().get("tone") if m != "TS-790" else self.state.get("tone"),
                              set=lambda v: self.w_repeater(ctcss=CTCSS[int(v)])))
        if c.get("mem_ch"):
            G = "Pamięci"
            act("vm", G, "VFO ↔ pamięć", lambda: self.vfo_mode(self.state.get("vfo_mem") != "MEM"))
            act("chu", G, "Kanał pamięci ▲", lambda: self.step_ch(1))
            act("chd", G, "Kanał pamięci ▼", lambda: self.step_ch(-1))
            if m in ("TS-480SAT", "TS-480HX", "TS-590S", "TS-590SG", "TS-2000"):
                act("sv", G, "Kanał pamięci → VFO", "SV")
        G = "Informacje"
        L.append(dict(id="id", grp=G, name="Identyfikator radia (ID)", kind="ro", get=lambda: self.rd("ID"), set=None))
        return [x for x in L if x]
