"""Silnik Icom CI-V.

Ramka: FE FE <do> <od> <polecenie> [podpolecenie] [dane] FD; komputer ma adres E0, radio odpowiada FB (przyjęte),
FA (odrzucone) albo danymi. Na jednoprzewodowej szynie CI-V wracają też nasze własne ramki (echo) – są pomijane.
Ramki "transceive" (radio samo zgłasza zmianę gałki) trafiają od razu na ekran.
"""
import time

from . import port as portmod
from . import rigs_ik
from .ikbase import EngineBase, CatError, Rejected, NoReply, near, log
from .menudefs import CTCSS, DCS

ME = 0xE0
# radia z własnym portem USB (bez kabla CI-V zasilanego z linii portu)
USB_CIV = {"IC-7100", "IC-7200", "IC-7410", "IC-7600", "IC-7700", "IC-7800", "IC-7851", "IC-7760", "IC-9100", "IC-705", "ID-52"}
MODES = {0x00: "LSB", 0x01: "USB", 0x02: "AM", 0x03: "CW-U", 0x04: "RTTY-L", 0x05: "FM", 0x06: "WFM", 0x07: "CW-L", 0x08: "RTTY-U",
         0x11: "S-AM", 0x12: "PSK", 0x13: "PSK-R", 0x14: "S-AM-L", 0x15: "S-AM-U", 0x16: "P25", 0x17: "DV", 0x18: "dPMR",
         0x19: "NXDN-VN", 0x20: "NXDN-N", 0x21: "DCR", 0x22: "DD"}
CODE = {v: k for k, v in MODES.items()}
DATA = {"DATA-L": 0x00, "DATA-U": 0x01, "DATA-FM": 0x05, "DATA-AM": 0x02}
DATA_NAME = {v: k for k, v in DATA.items()}
LEVEL = {"af": 0x01, "rf": 0x02, "sql": 0x03, "nr_level": 0x06, "pwr": 0x0A, "mic": 0x0B, "ks": 0x0C}
FUNC = {"nb": 0x22, "nr": 0x40, "dnf": 0x41, "proc": 0x44, "vox": 0x46, "notch": 0x48, "lock": 0x50}
SWR = [(0, 1.0), (48, 1.5), (80, 2.0), (120, 3.0), (240, 6.0)]
PO = [(0, 0), (143, 50), (213, 100), (255, 120)]
IDD = [(0, 0), (97, 10), (146, 15), (241, 25)]
VDD = [(0, 0), (13, 10), (241, 16), (255, 16.4)]
SPANS = [2500, 5000, 10000, 25000, 50000, 100000, 250000, 500000]
PWR_FE = {115200: 150, 57600: 75, 38400: 50, 19200: 25, 9600: 13, 4800: 7}
CIV_MODEL = {}
for _m, _d in rigs_ik.DATA.items():
    if _d["mfg"] == "Icom":
        CIV_MODEL.setdefault(_d["civ"], _m)


def bcd_le(v, n):
    out = bytearray()
    for _ in range(n):
        v, r = divmod(int(v), 100)
        out.append((r // 10) << 4 | r % 10)
    return bytes(out)


def bcd_be(v, n):
    return bcd_le(v, n)[::-1]


def from_le(b):
    v = 0
    for x in reversed(b):
        if x >> 4 > 9 or x & 15 > 9:
            return None
        v = v * 100 + (x >> 4) * 10 + (x & 15)
    return v


def from_be(b):
    return from_le(bytes(reversed(b)))


def hx(b):
    return " ".join("%02X" % x for x in b)


def open_serial(port, baud, model="auto", stopbits=1, plan=(0, 0, False)):
    if port.upper().startswith("SIM"):
        from .iksim import CivSim
        return CivSim(port.split(":", 1)[1] if ":" in port else model)
    return portmod.open_port(port, baud, stopbits, *plan, timeout=0.01)


class CivEngine(EngineBase):
    protocol = "civ"

    def __init__(self, *a, **k):
        super().__init__(*a, **k)
        self.addr = 0
        self._rx = bytearray()
        self.on_scope = None
        self._sc = None
        self._scope_want = False
        self._echo = self._echo_any = False

    # ------------------------------------------------------------ port i ramki
    def bauds(self, model):
        d = rigs_ik.DATA.get(model)
        first = [d["baud"]] if d else [19200]
        lst = [115200, 19200, 9600, 38400, 57600, 4800, 1200]
        if d and d["baud"] <= 19200:
            lst = [b for b in lst if b <= 19200] + [115200, 38400]
        return first + [b for b in lst if b not in first]

    def native_usb(self, model):
        d = rigs_ik.DATA.get(model) or {}
        return d.get("baud", 0) > 19200 or model in USB_CIV

    def _open(self, port, baud, model, stopbits, plan=(0, 0, False)):
        self._tmo = 0.2 + 500.0 / baud
        self._baud = baud
        self._echo = False
        return open_serial(port, baud, model, stopbits, plan)

    def _reset_rx(self):
        self._rx = bytearray()
        try:
            self.ser.reset_input_buffer()
        except Exception:
            pass

    def _no_answer(self, model, bauds):
        a = "" if model == "auto" else " na adres %02Xh" % self._address(model)
        if getattr(self, "_echo_any", False):
            return ("Kabel CI-V działa (wraca echo poleceń), ale radio nie odpowiada%s (%s bd). Sprawdź w menu radia CI-V Address i CI-V "
                    "Baud Rate oraz czy radio jest włączone." % (a, ", ".join(map(str, bauds))))
        return ("Radio Icom nie odpowiada%s (%s bd). Sprawdź w menu radia: CI-V Address, CI-V Baud Rate, a przy USB także "
                "„CI-V USB Port”. Radio musi być włączone." % (a, ", ".join(map(str, bauds))))

    def _address(self, model):
        a = str(self.settings.get("civ_addr") or "").strip().lower().replace("0x", "").rstrip("h")
        try:
            v = int(a, 16) if a else 0
        except ValueError:
            v = 0
        return v if 1 <= v <= 0xDF else rigs_ik.DATA[model]["civ"]

    def _hello(self, model):
        if model == "auto":
            self.addr = 0
            try:
                r = self._xfer(b"\x19\x00")
            except Rejected:
                raise NoReply()
            m = CIV_MODEL.get(r[0] if r else 0) or CIV_MODEL.get(self.addr)
            if not m:
                raise CatError("Odpowiada radio Icom o adresie %02Xh, ale nie rozpoznaję modelu – wybierz go ręcznie w Ustawieniach."
                               % self.addr)
            return m
        self.addr = self._address(model)
        try:
            self._xfer(b"\x03")
        except Rejected:
            pass
        except NoReply:
            if self.settings.get("civ_addr") or not (self._echo or self.native_usb(model)):
                raise
            # adres w radiu mógł zostać zmieniony: zapytanie ogólne (nowsze modele odpowiadają na adres 00)
            self.addr = 0
            try:
                self._xfer(b"\x19\x00", timeout=self._tmo)
            except Rejected:
                pass
            if not self.addr:
                raise
            log.warning("%s odpowiada na adresie %02Xh zamiast %02Xh", model, self.addr, self._address(model))
        return model

    def _id_text(self):
        return "CI-V %02Xh" % self.addr

    def _pull(self):
        n = getattr(self.ser, "in_waiting", 0)
        d = self.ser.read(n or 1)
        if d:
            self._rx += d
            if len(self._rx) > 16384:
                del self._rx[:8192]
        return bool(d)

    def _frame(self):
        """Następna kompletna ramka z bufora: (do, od, dane) albo None."""
        while True:
            i = self._rx.find(b"\xfd")
            if i < 0:
                return None
            f = bytes(self._rx[:i])
            del self._rx[:i + 1]
            j = f.rfind(b"\xfe\xfe")
            if j < 0 or len(f) - j < 5:
                continue
            f = f[j + 2:].lstrip(b"\xfe")
            if len(f) >= 3:
                return f[0], f[1], f[2:]

    def _xfer(self, body, want=None, timeout=None):
        """Wyślij polecenie. want: początek oczekiwanej odpowiedzi (domyślnie samo polecenie, czyli odczyt);
        want=b"" – polecenie ustawiające, czekamy na FB."""
        if want is None:
            want = body
        with self._io:
            tries = 2 if want else 1
            for t in range(tries):
                try:
                    self._drain_rx()
                    self.ser.write(b"\xfe\xfe" + bytes([self.addr, ME]) + body + b"\xfd")
                    self._raw("TX", hx(body))
                    end = time.monotonic() + (timeout or self._tmo)
                    while time.monotonic() < end:
                        f = self._frame()
                        if f is None:
                            self._pull()
                            continue
                        to, frm, d = f
                        if frm == ME:
                            self._echo = self._echo_any = True
                            continue
                        if self.addr == 0 and to == ME:
                            self.addr = frm
                        if frm != self.addr:
                            continue
                        if to == ME and d[:1] == b"\xfa":
                            self._raw("RX", "FA (odrzucone)")
                            raise Rejected("Radio odrzuciło polecenie %s" % hx(body))
                        if to == ME and d[:1] == b"\xfb":
                            self._raw("RX", "FB")
                            if not want:
                                return b""
                            continue
                        if to == ME and want and d.startswith(want):
                            self._raw("RX", hx(d))
                            return d[len(want):]
                        self._unsol(d)
                except CatError:
                    raise
                except Exception as e:
                    self.last_error = str(e)
                    raise CatError(str(e))
            raise NoReply("brak odpowiedzi na %s" % hx(body))

    def rd(self, *b):
        return self._xfer(bytes(b))

    def wr(self, *b):
        return self._xfer(b"".join(x if isinstance(x, (bytes, bytearray)) else bytes([x]) for x in b), want=b"")

    def _drain_rx(self):
        while getattr(self.ser, "in_waiting", 0):
            self._pull()
        f = self._frame()
        while f is not None:
            if f[1] == self.addr:
                self._unsol(f[2])
            f = self._frame()

    def _idle(self, t):
        end = time.monotonic() + t
        while not self._wake.is_set() and not self._stop.is_set() and time.monotonic() < end:
            self._wake.wait(0.004 if self.state.get("rf_scope") else 0.02)
            try:
                with self._io:
                    self._drain_rx()
            except CatError:
                raise
            except Exception as e:
                raise CatError(str(e))
        self._wake.clear()

    def _unsol(self, d):
        """Zmiana z panelu radia (transceive) albo linia widma RF."""
        if d[:2] == b"\x27\x00":
            return self._scope(d[2:])
        if self.paused or not self.profile or not self.state.get("connected"):
            return
        ch = {}
        if d[0] in (0x00, 0x03) and len(d) >= 5:
            f = from_le(d[1:])
            if f:
                self._set(ch, "freq_a", f)
        elif d[0] in (0x01, 0x04) and len(d) >= 2 and self.state.get("mode_a") not in DATA:
            m = self._mode_name(d[1], 0)
            if m:
                self._set(ch, "mode_a", m)
        if ch:
            self._raw("RX", "(z panelu) " + hx(d))
            self._changed(ch)

    # ------------------------------------------------------------ odczyty
    @property
    def D(self):
        return rigs_ik.DATA[self.model]

    def _build(self):
        d, c = self.D, self.profile["caps"]
        self._fil = 1
        self._flen4 = bool(d["m731"])
        self._strtab = d["str"] or [[0, -54], [120, 0], [241, 60]]
        self._agc = {n: v for n, v in d["agcl"]}
        self.fast = [("freq", self.r_freq), ("mode", self.r_mode), ("s", self.r_s)]
        if self._cat_ptt:
            self.fast.insert(0, ("tx", self.r_tx))
        S = self.slow = []
        if d["x25"]:
            S.append(("freq_b", self.r_freq_b))
        for k in LEVEL:
            if c.get(k):
                S.append((k, lambda k=k: self.r_level(k)))
        for k in FUNC:
            if c.get(k):
                S.append((k, lambda k=k: {k: self.rd(0x16, FUNC[k])[-1] != 0}, k in ("dnf", "notch", "vox", "proc")))
        if c.get("agc"):
            S.append(("agc", self.r_agc, True))
        if c.get("ipo"):
            S.append(("ipo", lambda: {"ipo": self._at("ipo", self.rd(0x16, 0x02)[-1])}))
        self._att01 = d.get("attm") == "one"
        if c.get("att"):
            S.append(("att", self.r_att))
        if c.get("width"):
            S.append(("width", self.r_width, True))
        if c.get("atu"):
            S.append(("atu", self.r_atu))
        if c.get("split") or c.get("rpt"):
            S.append(("dup", self.r_dup))
        if c.get("rit"):
            S.append(("rit", lambda: {"rit": self.rd(0x21, 0x01)[-1] == 1}))
            S.append(("clar", self.r_clar))
        if c.get("xit"):
            S.append(("xit", lambda: {"xit": self.rd(0x21, 0x02)[-1] == 1}))
        if c.get("tone") and not d.get("tonew"):
            S.append(("tone_mode", self.r_tone_mode, True))
            S.append(("tone", self.r_tone, True))
        if c.get("meter_vdd"):
            S.append(("vdd", lambda: {"vdd": round(rigs_ik.interp(VDD, self._m(0x15)), 1)}))
        if self._rf_span_ok():
            S.append(("rf_span", self.r_span))
        self.txr = []
        for n, k, fn in (("PO", "po", lambda: round(rigs_ik.interp(PO, self._m(0x11)) * self.max_power() / 100, 1)),
                         ("SWR", "swr", lambda: round(rigs_ik.interp(SWR, self._m(0x12)), 2)),
                         ("ALC", "alc", lambda: min(255, round(self._m(0x13) * 255 / 120))),
                         ("COMP", "comp", lambda: min(255, round(self._m(0x14) * 255 / 130))),
                         ("IDD", "idd", lambda: round(rigs_ik.interp(IDD, self._m(0x16)), 1))):
            if n in c["meters"]:
                self.txr.append((k, lambda k=k, fn=fn: {k: fn()}))

    def _rf_span_ok(self):
        return bool(self.profile["caps"].get("rf_scope"))

    def _at(self, cap, i):
        lst = self.profile["caps"][cap]
        return lst[i] if i < len(lst) else str(i)

    def _m(self, sub):
        return from_be(self.rd(0x15, sub)[-2:]) or 0

    def _lv(self, sub):
        return from_be(self.rd(0x14, sub)[-2:]) or 0

    def r_freq(self):
        r = self.rd(0x25, 0x00) if self.D["x25"] else self.rd(0x03)
        f = from_le(r)
        if f:
            self._flen4 = len(r) == 4        # tryb zgodności „CI-V 731”: częstotliwość ma 4 bajty, bez setek MHz
            if self._flen4:
                f = next((f + h for h in (0, 100_000_000, 400_000_000, 1_200_000_000)
                          if any(b[1] <= f + h <= b[2] for b in self.profile["bands"])), f)
        return {"freq_a": f} if f else {}

    def r_freq_b(self):
        f = from_le(self.rd(0x25, 0x01))
        return {"freq_b": f} if f else {}

    def _mode_name(self, m, data):
        if m == self.D.get("fm"):                # IC-910H: FM ma kod 04, który w innych radiach oznacza RTTY
            return "FM"
        return DATA_NAME.get(m) if data and m in DATA_NAME and DATA_NAME[m] in self.profile["modes"] else MODES.get(m)

    def _data_sub(self):
        return 0x04 if self.model in ("IC-7200", "IC-703") else 0x06

    def r_mode(self):
        if self.D["x25"]:
            r = self.rd(0x26, 0x00)
            m, data, fil = r[0], r[1] if len(r) > 1 else 0, r[2] if len(r) > 2 else 1
        else:
            r = self.rd(0x04)
            m, data, fil = r[0], 0, r[1] if len(r) > 1 else 1
            if self.D["data"] and m in DATA_NAME and "data" not in self.profile["unsupported"]:
                try:
                    data = self.rd(0x1A, self._data_sub())[0]
                except Rejected:
                    pass
        self._fil = fil or 1
        n = self._mode_name(m, data)
        if n and self._fil == 2 and n + "-N" in self.profile["modes"]:
            n += "-N"
        return {"mode_a": n, "fil": self._fil} if n else {}

    def r_tx(self):
        return {"tx": self.rd(0x1C, 0x00)[-1] != 0}

    def r_s(self):
        if self.state.get("tx"):
            return {}
        raw = rigs_ik.s_from_db(rigs_ik.interp(self._strtab, self._m(0x02)))
        from .rigs import s_text
        return {"s_raw": raw, "s_text": s_text(raw)}

    def r_level(self, k):
        v = self._lv(LEVEL[k])
        if k in ("af", "rf"):
            return {k: v}
        if k == "ks":
            lo, hi, _ = self.profile["caps"]["lvl"]["ks"]
            return {k: round(lo + v * (hi - lo) / 255)}
        return {k: round(v * (15 if k == "nr_level" else 100) / 255)}

    def r_agc(self):
        v = self.rd(0x16, 0x12)[-1]
        return {"agc": next((n for n, c in self._agc.items() if c == v), None)}

    def r_att(self):
        v = from_be(self.rd(0x11)[-1:]) or 0
        how, lst = self.D.get("attm"), self.profile["caps"]["att"]
        if how == "idx":                         # IC-7800: numer pozycji, nie wartość w dB
            return {"att": lst[v] if v < len(lst) else "OFF"}
        if how == "one" and v == 1:
            self._att01 = True
            return {"att": lst[-1]}
        return {"att": "%ddB" % v if v else "OFF"}

    def r_width(self):
        i = from_be(self.rd(0x1A, 0x03)[-1:]) or 0
        m = self.state.get("mode_a") or ""
        hz = (i + 1) * 200 if m.endswith("AM") else (i + 1) * 50 if i < 10 else 600 + (i - 10) * 100
        return {"width": i, "width_txt": ("%.1fk" % (hz / 1000)).replace(".0k", "k") if hz >= 1000 else str(hz)}

    def r_atu(self):
        v = self.rd(0x1C, 0x01)[-1]
        return {"atu": v != 0, "atu_tuning": v == 2}

    def r_dup(self):
        v = self.rd(0x0F)[-1]
        out = {}
        if v < 0x10:
            out["split"] = v == 1
            if self.cap("rpt"):
                out["rpt_shift"] = 0
        else:
            out["split"] = False
            out["rpt_shift"] = {0x10: 0, 0x11: 2, 0x12: 1}.get(v, 0)
        return out

    def r_clar(self):
        r = self.rd(0x21, 0x00)
        v = from_le(r[:2]) or 0
        return {"clar": -v if len(r) > 2 and r[2] else v}

    def r_tone_mode(self):
        if self.cap("dcs_ok") and self.rd(0x16, 0x4B)[-1]:
            return {"tone_mode": 3}
        if "TSQL" in self.D["sf"] and self.rd(0x16, 0x43)[-1]:
            return {"tone_mode": 1}
        return {"tone_mode": 2 if "TONE" in self.D["sf"] and self.rd(0x16, 0x42)[-1] else 0}

    def r_tone(self):
        v = from_be(self.rd(0x1B, 0x01 if self.state.get("tone_mode") == 1 else 0x00)[-2:])
        return {"tone": near(CTCSS, v / 10)} if v else {}

    def r_span(self):
        v = from_le(self.rd(0x27, 0x15, 0x00)[:5]) or 0
        return {"rf_span": self.profile["caps"]["rf_span"][near(SPANS, v)]}

    # ------------------------------------------------------------ zapisy
    def enc_freq(self, hz):
        if self._flen4:
            return bcd_le(hz % 100_000_000, 4)
        return bcd_le(hz, 6 if hz >= 10_000_000_000 or (self.model == "IC-905" and hz > 5_850_000_000) else 5)

    def w_freq(self, vfo, hz):
        f = self.enc_freq(hz)
        if vfo == "A":
            if self.D["x25"]:
                try:
                    return self.wr(0x25, 0x00, f)
                except Rejected:            # zmiana pasma w radiach V/UHF: 25h działa tylko w obrębie pasma
                    pass
            return self.wr(0x05, f)
        if self.D["x25"]:
            return self.wr(0x25, 0x01, f)
        if self.cap("swap"):
            self.wr(0x07, 0xB0)
            try:
                self.wr(0x05, f)
            finally:
                self.wr(0x07, 0xB0)
            return
        a, b = (0xD0, 0xD1) if self.D.get("side") else (0x00, 0x01)
        self.wr(0x07, b)
        try:
            self.wr(0x05, f)
        finally:
            self.wr(0x07, a)

    def can_mode_b(self):
        return self.cap("swap")

    def w_mode_b(self, name):
        self.wr(0x07, 0xB0)
        try:
            self.w_mode(name)
        finally:
            self.wr(0x07, 0xB0)

    def w_mode(self, name, fil=None):
        data = name in DATA
        nar = name.endswith("-N") and name not in CODE and not data
        code = DATA[name] if data else CODE[name[:-2] if nar else name]
        if code == 0x05 and self.D.get("fm"):
            code = self.D["fm"]
        if name + "-N" in self.profile["modes"] or nar:          # FM/FM-N i AM/AM-N rozróżnia numer filtra
            return self.wr(0x06, code, 2 if nar else 1)
        fil = fil or getattr(self, "_fil", 1) or 1
        if self.D["x25"]:
            return self.wr(0x26, 0x00, code, 1 if data else 0, fil)
        self.wr(0x06, code)
        if self.D["data"]:
            try:
                self.wr(0x1A, self._data_sub(), 1 if data else 0, *([fil] if data else [0] if self.model != "IC-7200" else []))
            except Rejected:
                if data:
                    self.wr(0x1A, self._data_sub(), 1)

    def w_ptt(self, on):
        if self.ptt_line != "cat":
            return self._line(on)
        self.wr(0x1C, 0x00, 1 if on else 0)

    def _release_tx(self):
        self.w_ptt(False)

    def w_level(self, k, v):
        if k == "width":
            return self.wr(0x1A, 0x03, bcd_be(v, 1))
        if k == "ks":
            lo, hi, _ = self.profile["caps"]["lvl"]["ks"]
            v = (v - lo) * 255 / (hi - lo)
        elif k == "nr_level":
            v = v * 255 / 15
        elif k not in ("af", "rf"):
            v = v * 255 / 100
        self.wr(0x14, LEVEL[k], bcd_be(round(v), 2))

    def w_toggle(self, k, on):
        if k in FUNC:
            return self.wr(0x16, FUNC[k], 1 if on else 0)
        if k == "split":
            return self.wr(0x0F, 1 if on else 0)
        if k == "atu":
            return self.wr(0x1C, 0x01, 1 if on else 0)
        if k == "rit":
            return self.wr(0x21, 0x01, 1 if on else 0)
        if k == "xit":
            return self.wr(0x21, 0x02, 1 if on else 0)
        if k == "rf_scope":
            return self.set_scope(on)

    def w_select(self, k, v):
        lst = self.profile["caps"][k]
        if k == "agc":
            self.wr(0x16, 0x12, self._agc[v])
        elif k == "ipo":
            self.wr(0x16, 0x02, lst.index(v))
        elif k == "att":
            self.w_att(v, lst)
        elif k == "rf_span":
            self.wr(0x27, 0x15, 0x00, bcd_le(SPANS[lst.index(v)], 5))

    def w_att(self, v, lst):
        how = self.D.get("attm")
        if how == "idx" or how == "one" and self._att01:
            return self.wr(0x11, bcd_be(lst.index(v), 1))
        try:
            self.wr(0x11, bcd_be(0 if v == "OFF" else int(v[:-2]), 1))
        except Rejected:
            if how != "one" or v == "OFF":
                raise
            self._att01 = True                   # starszy program radia: 01 = tłumik włączony
            self.wr(0x11, 0x01)

    def w_action(self, a):
        if a == "swap":
            self.wr(0x07, 0xB0)
            if not self.D["x25"]:
                fa, fb = self.state.get("freq_a"), self.state.get("freq_b")
                if fb:
                    self.put_state(freq_b=fa)
        elif a == "a_to_b":
            self.wr(0x07, self.D.get("eq") or 0xA0)
            if not self.D["x25"]:
                self.put_state(freq_b=self.state.get("freq_a"))
        elif a == "atu_tune":
            self.wr(0x1C, 0x01, 0x02)
        elif a == "clar_clear":
            self.w_clar(0)
            self.put_state(clar=0)

    def w_clar(self, v):
        self.wr(0x21, 0x00, bcd_le(abs(v), 2), 1 if v < 0 else 0)

    def _try(self, *b):
        try:
            self.wr(*b)
            return True
        except Rejected:
            return False

    def tone_bytes(self, hz):
        return b"\x00" + bcd_be(round(float(hz) * 10), 2)

    def w_repeater(self, shift=None, offset_hz=None, tone_mode=None, ctcss=None, dcs=None):
        c = self.profile["caps"]
        if offset_hz and c.get("offset") and c.get("rpt"):
            self._try(0x0D, bcd_le(round(offset_hz / 100), 3))
        if shift is not None:
            if c.get("rpt"):
                self._try(0x0F, {0: 0x10, 1: 0x12, 2: 0x11}[int(shift)])
            else:
                self._split_shift(shift, offset_hz)
        if not c.get("tone"):
            return
        if ctcss:
            t = self.tone_bytes(ctcss)
            self._try(0x1B, 0x00, t)
            self._try(0x1B, 0x01, t)
        if dcs:
            self._try(0x1B, 0x02, 0x00, bcd_be(int(dcs), 2))
        if tone_mode is not None:
            want = {1: 0x43, 2: 0x42, 3: 0x4B}.get(int(tone_mode))
            for f in (0x42, 0x43) + ((0x4B,) if c.get("dcs_ok") else ()):
                if f != want:
                    self._try(0x16, f, 0)
            if want:
                self._try(0x16, want, 1)

    # ------------------------------------------------------------ zasilanie
    def w_power_on(self):
        self.ser.write(b"\xfe" * PWR_FE.get(self._baud, 25) + b"\xfe\xfe" + bytes([self.addr, ME]) + b"\x18\x01\xfd")
        self._raw("TX", "(budzenie) 18 01")

    def w_power_off(self):
        self.wr(0x18, 0x00)

    # ------------------------------------------------------------ widmo RF
    def set_scope(self, on):
        self._scope_want = bool(on)
        self._sc = None
        try:
            if on:
                self.wr(0x27, 0x10, 0x01)
            self.wr(0x27, 0x11, 1 if on else 0)
        except Rejected:
            self.put_state(rf_scope=False)
            self.on_change({"error": "Radio nie wysyła widma na tym łączu – ustaw w menu CI-V USB Baud Rate 115200 (i CI-V USB Port: Unlink)"})
            self._scope_want = False

    def _after_open(self):
        self.state["rf_scope"] = False
        if self._scope_want and self.cap("rf_scope"):
            try:
                self.set_scope(True)
                self.state["rf_scope"] = True
            except CatError:
                pass

    def _before_close(self):
        if self._scope_want:
            self.wr(0x27, 0x11, 0x00)

    def _scope(self, b):
        if len(b) < 3 or b[0] != 0 or not self.on_scope:
            return
        div, mx = from_be(b[1:2]), from_be(b[2:3])
        line, _, _, top = self.D["scope"]
        if div == 1:
            fl = 5
            if mx == 1:
                n = len(b) - 3 - line
                if n < 12:
                    return
                fl = 5 if n <= 12 else 6
            elif len(b) > 15:
                fl = 6
            mode, x = b[3], b[4:4 + fl]
            y = b[4 + fl:4 + 2 * fl]
            a, z = from_le(x), from_le(y)
            if a is None or z is None:
                return
            lo, hi = (a - z, a + z) if mode == 0 else (a, z)
            self._sc = [lo, hi, bytearray(), mx]
            if mx == 1:
                self._sc[2] += b[4 + 2 * fl + 1:]
        elif self._sc:
            self._sc[2] += b[3:]
        if self._sc and div == mx and len(self._sc[2]) >= line // 2:
            lo, hi, pts, _ = self._sc
            self._sc = None
            self.on_scope(lo, hi, bytes(min(255, p * 255 // top) for p in pts[:line]))

    # ------------------------------------------------------------ terminal
    def query(self, text, timeout=2.0):
        try:
            b = bytes.fromhex(text.replace(";", " ").replace(",", " "))
        except ValueError:
            raise CatError("Podaj bajty hex bez FE FE i FD, np. 03 albo 14 0A")
        if b[:2] == b"\xfe\xfe" and len(b) > 5:
            b = b[4:].rstrip(b"\xfd")

        def go():
            with self._io:
                self._drain_rx()
                self.ser.write(b"\xfe\xfe" + bytes([self.addr, ME]) + b + b"\xfd")
                self._raw("TX", hx(b))
                end = time.monotonic() + 0.6
                while time.monotonic() < end:
                    f = self._frame()
                    if f is None:
                        self._pull()
                    elif f[1] == self.addr and f[0] == ME and f[2][:2] != b"\x27\x00":
                        self._raw("RX", hx(f[2]))
                        return {0xFB: "FB – przyjęte", 0xFA: "FA – odrzucone"}.get(f[2][0], hx(f[2]))
            return None
        return self.call(go, timeout)

    # ------------------------------------------------------------ pamięci
    def _pre(self, ch):
        """Początek polecenia 1A 00: bank/pasmo/grupa + kanał."""
        m = self.model
        if m in ("IC-9700", "IC-9100"):
            b, n = ch.split("-")
            return bytes([{"HF": 0, "144": 1, "430": 2, "1200": 3}[b]]) + bcd_be(int(n), 2)
        if m == "IC-7100":
            return bytes([ord(ch[0]) - 64]) + bcd_be(int(ch[1:]), 2)
        if m in ("IC-705", "IC-905"):
            g, n = ch.split("-")
            return bcd_be(int(g), 2) + bcd_be(int(n), 2)
        return bcd_be(int(ch), 2)

    def _name_len(self):
        return {"IC-9100": 9, "IC-7410": 9, "IC-7300MK2": 16, "IC-9700": 16, "IC-7100": 16, "IC-705": 16, "IC-905": 16}.get(self.model, 10)

    def _flen(self, blk):
        return 5

    def mem_read(self, ch):
        """Surowe dane kanału -> słownik wiersza pamięci (None = pusty)."""
        try:
            r = self._xfer(b"\x1a\x00" + self._pre(ch))
        except Rejected:
            return None
        if len(r) < 12 or r[0] == 0xFF:
            return None
        return self.mem_parse(ch, r)

    def mem_parse(self, ch, r):
        lay = self.profile["mem"]
        b = r[1:]
        f = from_le(b[0:5])
        if not f:
            return None
        d = {"ch": ch, "freq": f, "clar": 0, "shift": 0, "offset_khz": 0, "tone_mode": 0}
        m, data = b[5], 0
        tone = {0: 0, 1: 2, 2: 1, 3: 3}
        if lay == "ds":
            data = b[7]
            d["shift"] = {0: 0, 1: 2, 2: 1}.get(b[8] >> 4, 0)
            tm = tone.get(b[8] & 15, 0)
            t1, t2 = from_be(b[11:13]), from_be(b[14:16])
            if tm == 3:
                d["dcs"] = from_be(b[17:19])
            d["offset_khz"] = round((from_le(b[20:23]) or 0) / 10)
            blk = 47
        elif lay == "s7410":
            data, tm = b[7], tone.get(b[8] & 15, 0)
            t1, t2, blk = from_be(b[10:12]), from_be(b[13:15]), 15
        else:
            data, tm = b[7] >> 4, tone.get(b[7] & 15, 0)
            t1, t2, blk = from_be(b[9:11]), from_be(b[12:14]), 14
        if lay != "ds" and lay != "s7600" and r[0] >> 4 == 1:
            tx = from_le(b[blk:blk + 5])
            if tx:
                d["shift"] = 1 if tx > f else 2 if tx < f else 0
                d["offset_khz"] = round(abs(tx - f) / 1000)
        d["tone_mode"] = tm
        if tm in (1, 2):
            d["ctcss"] = CTCSS[near(CTCSS, ((t2 if tm == 1 else t1) or 885) / 10)]
        d["mode"] = self._mode_name(m, data) or "FM"
        off = 1 + (blk if lay == "s7600" else 2 * blk)
        d["name"] = r[off:off + self._name_len()].decode("ascii", "replace").rstrip(" \x00")
        return d

    def mem_build(self, d, old=None):
        """Wiersz -> dane kanału. Pól, których program nie edytuje (znaki D-STAR, filtr), nie zmienia, jeśli kanał istniał."""
        lay = self.profile["mem"]
        f, name = int(d["freq"]), d["mode"]
        data = name in DATA
        code = DATA[name] if data else CODE[name.replace("-N", "")]
        o = old[1:] if old and len(old) > 20 else None
        fil = o[6] if o and o[5] == code and o[6] in (1, 2, 3) else 1
        shift, offk = int(d.get("shift") or 0), int(d.get("offset_khz") or 0)
        if shift and not offk:
            raise CatError("Kanał %s: podaj przesunięcie w kHz" % d["ch"])
        tm = {0: 0, 1: 2, 2: 1, 3: 3}[min(3, int(d.get("tone_mode") or 0))]
        t = self.tone_bytes(d.get("ctcss") or 88.5)
        dcs = b"\x00" + bcd_be(int(d.get("dcs") or 23), 2)

        def block(hz):
            h = bcd_le(hz, 5) + bytes([code, fil])
            if lay == "ds":
                dup = {0: 0, 1: 2, 2: 1}[shift] << 4
                tail = o[24:47] if o and len(o) >= 47 else None
                calls = tail[-24 + 0:] if tail and len(tail) >= 24 else b"CQCQCQ  " + b" " * 16
                calls = o[23:47] if o and len(o) >= 47 else calls
                return (h + bytes([1 if data else 0, dup | tm, 0]) + t + t + dcs + (o[19:20] if o else b"\x00")
                        + bcd_le(offk * 10, 3) + calls)
            if lay == "s7410":
                return h + bytes([1 if data else 0, tm]) + t + t
            return h + bytes([(0x10 if data else 0) | tm]) + t + t
        nm = "".join(x if 32 <= ord(x) < 127 else "?" for x in (d.get("name") or ""))[:self._name_len()].ljust(self._name_len()).encode()
        sel = (old[0] & 0x0F) if old and old[0] != 0xFF else 0
        if lay == "ds":
            b = block(f)
            return bytes([sel]) + b + b + nm
        if lay == "s7600":
            if shift:
                raise CatError("Kanał %s: %s nie zapisuje przesunięcia ani SPLIT w pamięci" % (d["ch"], self.model))
            return bytes([sel]) + block(f) + nm
        tx = f + (offk * 1000 if shift == 1 else -offk * 1000 if shift == 2 else 0)
        return bytes([sel | (0x10 if shift else 0)]) + block(f) + block(tx) + nm

    def mem_write(self, d):
        ch = d["ch"]
        if not self.cap("mem_read"):
            return self._mem_from_vfo(d)
        pre = b"\x1a\x00" + self._pre(ch)
        try:
            old = self._xfer(pre)
        except Rejected:
            old = None
        self.wr(pre, self.mem_build(d, old))
        time.sleep(0.05)
        return self.mem_read(ch)

    def _mem_from_vfo(self, d):
        """Radia bez znanego układu 1A 00: wybór kanału, ustawienie VFO, zapis VFO -> kanał (09h)."""
        st = dict(self.state)
        n = bcd_be(int(d["ch"]), 2 if int(d["ch"]) > 99 or self.D["chan"][0][1] > 99 else 1)
        self.wr(0x08, n)
        self.wr(0x07)
        try:
            self.wr(0x05, self.enc_freq(int(d["freq"])))
            self.w_mode(d["mode"])
            self.w_repeater(int(d.get("shift") or 0), int(d.get("offset_khz") or 0) * 1000, int(d.get("tone_mode") or 0),
                            d.get("ctcss"), d.get("dcs"))
            self.wr(0x09)
            time.sleep(0.1)
            self.wr(0x08, n)
            f = from_le(self.rd(0x03))
        finally:
            self.wr(0x07)
            if st.get("freq_a"):
                self.wr(0x05, self.enc_freq(st["freq_a"]))
            if st.get("mode_a"):
                self.w_mode(st["mode_a"])
            self.w_repeater(st.get("rpt_shift") or 0, None, st.get("tone_mode") or 0)
        return {"ch": d["ch"], "freq": f, "mode": d["mode"], "name": "", "nocheck": True}

    def mem_recall(self, ch):
        m = self.model
        self.wr(0x08)
        if m == "IC-7100":
            self.wr(0x08, 0xA0, ord(ch[0]) - 64)
            n = ch[1:]
        elif m in ("IC-705", "IC-905"):
            self.wr(0x08, 0xA0, bcd_be(int(ch[:2]), 2))
            n = ch[3:]
        else:
            n = ch.split("-")[-1]
        big = self.profile["mem"] or int(n) > 99 or (self.D["chan"] and self.D["chan"][0][1] > 99)
        self.wr(0x08, bcd_be(int(n), 2 if big else 1))
        self.put_state(vfo_mem="MEM", mem_ch=ch)

    def mem_clear(self, ch):
        self.wr(b"\x1a\x00" + self._pre(ch), 0xFF)

    def vfo_mode(self, mem):
        self.wr(0x08 if mem else 0x07)
        self.put_state(vfo_mem="MEM" if mem else "VFO")

    # ------------------------------------------------------------ zegar (czas lokalny + przesunięcie UTC w menu 1A 05)
    def clock_set(self, tz_min):
        dn, tn, on = [int(x) for x in self.D["clock"]]
        lt = time.localtime()
        if not self._is_date(dn):                # inny numer pozycji menu: nie wolno pisać w ciemno
            raise CatError("Pozycja %04d menu radia nie wygląda na datę – zegara nie ustawiono. Zgłoś to autorowi (wersja programu radia?)." % dn)
        self.wr(0x1A, 0x05, bcd_be(dn, 2), bcd_be(lt.tm_year * 10000 + lt.tm_mon * 100 + lt.tm_mday, 4))
        self.wr(0x1A, 0x05, bcd_be(tn, 2), bcd_be(lt.tm_hour * 100 + lt.tm_min, 2))
        if on:
            a = abs(tz_min)
            self._try(0x1A, 0x05, bcd_be(on, 2), bcd_be(a // 60 * 100 + a % 60, 2), 1 if tz_min < 0 else 0)

    def _is_date(self, n):
        r = self._xfer(b"\x1a\x05" + bcd_be(n, 2))
        v = from_be(r) if len(r) == 4 else None
        return v is not None and 2000 <= v // 10000 <= 2099 and 1 <= v // 100 % 100 <= 12 and 1 <= v % 100 <= 31

    def clock_get(self):
        dn, tn, on = [int(x) for x in self.D["clock"]]
        g = lambda n: self._xfer(b"\x1a\x05" + bcd_be(n, 2))
        d, t = "%08d" % (from_be(g(dn)) or 0), "%04d" % (from_be(g(tn)) or 0)
        out = {"date": d, "time": t + "00"}
        if on:
            o = g(on)
            v = "%04d" % (from_be(o[:2]) or 0)
            out["tz"] = ("-" if o[2:3] == b"\x01" else "+") + v
        return out

    # ------------------------------------------------------------ okno RADIO
    def items(self):
        d, c = self.D, self.profile["caps"]
        sl, sf = set(d["sl"]), set(d["sf"])
        L = []

        def lev(i, g, n, sub, lo, hi, **k):
            L.append(dict(id=i, grp=g, name=n, kind="int", min=lo, max=hi, get=lambda: round(lo + self._lv(sub) * (hi - lo) / 255),
                          set=lambda v: self.wr(0x14, sub, bcd_be(round((v - lo) * 255 / (hi - lo)), 2)), **k))

        def tog(i, g, n, sub, **k):
            L.append(dict(id=i, grp=g, name=n, kind="toggle", get=lambda: self.rd(0x16, sub)[-1] != 0,
                          set=lambda v: self.wr(0x16, sub, 1 if v else 0), **k))

        def en(i, g, n, get, st, opts, **k):
            L.append(dict(id=i, grp=g, name=n, kind="enum", get=get, set=st, opts=[[str(a), b] for a, b in opts], **k))

        def act(i, g, n, fn, **k):
            L.append(dict(id=i, grp=g, name=n, kind="action", get=None, set=lambda v: fn(), **k))
        G = "VFO i strojenie"
        if len({x[1] for x in d["agcl"]}) >= 0 and (d["x25"] or d["data"] or c.get("width")):
            en("fil", G, "Filtr", lambda: str(self.state.get("fil") or 1),
               lambda v: self.w_mode(self.state.get("mode_a"), int(v)), [(1, "FIL1"), (2, "FIL2"), (3, "FIL3")])
        if "DUAL_WATCH" in sf:
            act("dw1", G, "Odbiór podwójny / dualwatch WŁ.", lambda: self.wr(0x07, 0xC1))
            act("dw0", G, "Odbiór podwójny / dualwatch WYŁ.", lambda: self.wr(0x07, 0xC0))
        if self.model in ("IC-9700", "IC-9100", "IC-910H", "IC-7610", "IC-7800", "IC-7851", "IC-7600", "IC-7760", "IC-821H", "IC-820H"):
            act("main", G, "Pasmo MAIN", lambda: self.wr(0x07, 0xD0))
            act("sub", G, "Pasmo SUB", lambda: self.wr(0x07, 0xD1))
        if d.get("side"):
            act("main", G, "Strona A", lambda: self.wr(0x07, 0xD0))
            act("sub", G, "Strona B", lambda: self.wr(0x07, 0xD1))
        if "SATMODE" in sf:
            tog("sat", G, "Tryb satelitarny", 0x5A)
        if "AFC" in sf:
            tog("afc", G, "AFC", 0x4A)
        act("scan1", G, "Skanowanie START", lambda: self.wr(0x0E, 0x01))
        act("scan0", G, "Skanowanie STOP", lambda: self.wr(0x0E, 0x00))
        G = "Odbiornik (DSP, filtry)"
        if "PBT_IN" in sl:
            lev("pbt1", G, "Twin PBT wewnętrzny (128 = środek)", 0x07, 0, 255)
            lev("pbt2", G, "Twin PBT zewnętrzny (128 = środek)", 0x08, 0, 255)
        if "IF" in sl:
            lev("ifs", G, "IF SHIFT (128 = środek)", 0x04, 0, 255)
        if "NOTCHF_RAW" in sl:
            lev("ntf", G, "Pozycja filtra NOTCH (128 = środek)", 0x0D, 0, 255)
        if "NB" in sl:
            lev("nbl", G, "Poziom NB", 0x12, 0, 100, unit="%")
        if "APF" in sf:
            tog("apf", G, "APF (filtr szczytowy CW)", 0x32)
        if "VSC" in sf:
            tog("vsc", G, "VSC (squelch głosowy)", 0x4C)
        if d["tx"]:
            G = "Nadawanie"
            if "COMP" in sl:
                lev("cmp", G, "Poziom kompresora", 0x0E, 0, 100, unit="%")
            if "MON" in sf:
                tog("mon", G, "Monitor TX", 0x45)
            if "MONITOR_GAIN" in sl:
                lev("mng", G, "Poziom monitora", 0x15, 0, 100, unit="%")
            if "VOXGAIN" in sl:
                lev("vxg", G, "Czułość VOX", 0x16, 0, 100, unit="%")
            if "ANTIVOX" in sl:
                lev("avx", G, "ANTI VOX", 0x17, 0, 100, unit="%")
            G = "CW"
            if "CWPITCH" in sl:
                lev("cwp", G, "Ton CW (PITCH)", 0x09, 300, 900, unit="Hz")
            if "FBKIN" in sf:
                en("bk", G, "BREAK-IN", lambda: str(self.rd(0x16, 0x47)[-1]), lambda v: self.wr(0x16, 0x47, int(v)),
                   [(0, "wył."), (1, "SEMI"), (2, "FULL")])
            if "BKINDL" in sl or self.model in ("IC-718", "IC-910H", "IC-703"):
                L.append(dict(id="bkd", grp=G, name="Opóźnienie BREAK-IN (2–13 kropek)", kind="int", min=20, max=130, scale=0.1,
                              get=lambda: round(20 + self._lv(0x0F) * 110 / 255),
                              set=lambda v: self.wr(0x14, 0x0F, bcd_be(round((v - 20) * 255 / 110), 2))))
            if "SEND_MORSE" in sf:
                L.append(dict(id="cwt", grp=G, name="Nadaj tekst CW (do 30 znaków)", kind="text", max=30, get=None,
                              set=lambda v: self.wr(0x17, str(v).upper().encode("ascii", "ignore")[:30]),
                              confirm="Radio nada wpisany tekst telegrafią. Nadać?"))
                act("cws", G, "Zatrzymaj nadawanie CW", lambda: self.wr(0x17, 0xFF))
            if "SEND_VOICE_MEM" in sf:
                G = "Pamięci głosowe radia"
                for i in range(1, 9):
                    act("vm%d" % i, G, "Nadaj T%d" % i, lambda i=i: self.wr(0x28, 0x00, i), confirm="Radio włączy nadajnik. Nadać T%d?" % i)
                act("vm0", G, "Zatrzymaj", lambda: self.wr(0x28, 0x00, 0x00))
        if c.get("fm_panel"):
            G = "FM i przemienniki"
            if c.get("rpt"):
                en("os", G, "Przesunięcie przemiennika", lambda: str(self.state.get("rpt_shift") or 0),
                   lambda v: self.w_repeater(int(v)), [(0, "simpleks"), (1, "+ (w górę)"), (2, "− (w dół)")])
            if c.get("offset"):
                L.append(dict(id="offs", grp=G, name="Wartość przesunięcia", kind="int", min=0, max=99990, unit="kHz", step=5,
                              get=lambda: round((from_le(self.rd(0x0C)[:3]) or 0) / 10),
                              set=lambda v: self.wr(0x0D, bcd_le(int(v) * 10, 3))))
            if c.get("tone"):
                o = [(0, "wył."), (1, "CTCSS ENC/DEC (TSQL)"), (2, "CTCSS ENC (TONE)")] + ([(3, "DTCS")] if c.get("dcs_ok") else [])
                en("ct", G, "Ton (tryb)", lambda: str(self.state.get("tone_mode") or 0) if d.get("tonew") else str(self.r_tone_mode()["tone_mode"]), lambda v: self.w_repeater(tone_mode=int(v)), o)
                L.append(dict(id="cn", grp=G, name="Ton CTCSS", kind="tone",
                              get=lambda: self.state.get("tone") if d.get("tonew") else self.r_tone().get("tone"),
                              set=lambda v: self.w_repeater(ctcss=CTCSS[int(v)])))
                if c.get("dcs_ok"):
                    L.append(dict(id="dcs", grp=G, name="Kod DTCS", kind="dcs",
                                  get=lambda: DCS.index(from_be(self.rd(0x1B, 0x02)[-2:])), set=lambda v: self.w_repeater(dcs=DCS[int(v)])))
        if c.get("mem_ch"):
            G = "Pamięci"
            act("vm", G, "VFO ↔ pamięć", lambda: self.vfo_mode(self.state.get("vfo_mem") != "MEM"))
            act("chu", G, "Kanał pamięci ▲", lambda: self.step_ch(1))
            act("chd", G, "Kanał pamięci ▼", lambda: self.step_ch(-1))
            act("mv", G, "Kanał pamięci → VFO", lambda: self.wr(0x0A))
            act("mw", G, "VFO → bieżący kanał pamięci", lambda: self.wr(0x09), confirm="Nadpisać bieżący kanał pamięci zawartością VFO?")
        if d["data"] and self.MODSRC.get(self.model):
            G = "Dźwięk do nadawania (MOD INPUT)"
            off, dat, src = self.MODSRC[self.model]
            for i, n, nm in (("mod0", off, "Fonia (DATA OFF MOD)"), ("mod1", dat, "Tryby DATA (DATA MOD)")):
                en(i, G, nm, lambda n=n: str(self._xfer(b"\x1a\x05" + bcd_be(n, 2))[-1]),
                   lambda v, n=n: self.wr(0x1A, 0x05, bcd_be(n, 2), int(v)), list(enumerate(src)))
        G = "Inne"
        if "sp" and self.model not in ("IC-R10",):
            act("spk", G, "Zapowiedź głosowa (częstotliwość, tryb, S)", lambda: self.wr(0x13, 0x00))
        if self.D["x25"]:
            lev("lcd", G, "Jasność wyświetlacza", 0x19, 0, 100, unit="%")
        return L

    # numery pozycji 1A 05: DATA OFF MOD, DATA MOD, źródła (wg instrukcji)
    _S = ("MIC", "ACC", "MIC+ACC", "USB", "MIC+USB")
    MODSRC = {"IC-7300": (66, 67, _S), "IC-7300MK2": (84, 85, ("MIC", "USB", "ACC", "MIC+USB", "MIC+ACC", "LAN")), "IC-9700": (115, 116, _S + ("LAN",)),
              "IC-7610": (91, 92, _S + ("LAN",)), "IC-705": (118, 119, ("MIC", "USB", "MIC+USB", "WLAN")), "IC-905": (126, 127, ("MIC", "USB", "MIC+USB", "LAN"))}

    def step_ch(self, n):
        chs = self.profile["channels"]
        cur = self.state.get("mem_ch")
        i = (chs.index(cur) + n) % len(chs) if cur in chs else 0
        self.mem_recall(chs[i])
