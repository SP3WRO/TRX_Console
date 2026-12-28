"""Silnik Kenwood TM/TH (polecenia ASCII zakończone CR; radio powtarza przyjęte polecenie, '?' / 'N' = odrzucone).

Dwie odmiany: rekord FO (TM-D710, TM-V71, TH-D72, TH-D74, TH-D75) i starsza BUF/FQ (TH-D7, TH-F6/F7, TH-G71, TM-D700, TM-V7).
Program steruje pasmem A.
"""
import time

from . import port as portmod
from . import rigs_ik
from .ikbase import CatError, Rejected, NoReply, near
from .kenwood import LineEngine
from .menudefs import CTCSS, DCS
from .rigs_ik import TONES38, TONES42

# pola rekordu FO: TH-D72 ma dwa dodatkowe (po DCS i po kodzie DCS)
IX = {"tm": dict(freq=1, step=2, shift=3, tone=5, ct=6, dcs=7, tn=8, cn=9, dv=10, off=11, mode=12),
      "d72": dict(freq=1, step=2, shift=3, tone=5, ct=6, dcs=7, tn=9, cn=10, dv=11, off=13, mode=14),
      "d7x": dict(freq=1, off=2, step=3, mode=5, fine=6, fstep=7, tone=8, ct=9, dcs=10, shift=13, tn=14, cn=15, dv=16)}
FO = {"TM-D710", "TM-V71", "TH-D72"}
FO7 = {"TH-D74", "TH-D75"}
MODE_FO = {"0": "FM", "1": "FM-N", "2": "AM"}
MODE_7X = {"0": "FM", "1": "DV", "2": "AM", "3": "LSB", "4": "USB", "5": "CW-U", "6": "FM-N", "7": "DV", "8": "WFM", "9": "CW-L"}
MODE_F6 = {"0": "FM", "1": "WFM", "2": "AM", "3": "LSB", "4": "USB", "5": "CW-U"}
MODE_OLD = {"0": "FM", "1": "AM"}
IDS = {"TM-D710": "TM-D710", "TM-D710G": "TM-D710", "TM-V71": "TM-V71", "TM-D700": "TM-D700", "TM-V7": "TM-V7", "TH-D7": "TH-D7",
       "TH-D72": "TH-D72", "TH-D74": "TH-D74", "TH-D75": "TH-D75", "TH-F6": "TH-F6A", "TH-F7": "TH-F7E", "TH-G71": "TH-G71"}


def open_serial(port, baud, model="auto", stopbits=1, plan=(1, 1, False)):
    if port.upper().startswith("SIM"):
        from .iksim import ThSim
        return ThSim(port.split(":", 1)[1] if ":" in port else model)
    return portmod.open_port(port, baud, stopbits, *plan)


class ThEngine(LineEngine):
    protocol = "kenth"
    TERM = b"\r"
    REJ = ("?", "N", "E")

    def bauds(self, model):
        return [9600, 57600, 38400, 19200] if not model.startswith("TH") else [9600, 57600]

    def _open(self, port, baud, model, stopbits, plan=(1, 1, False)):
        self._tmo = 0.35 + 500.0 / baud
        self._baud, self._kid = baud, ""
        return open_serial(port, baud, model, stopbits, plan)

    def _hello(self, model):
        try:
            self.ser.write(b"\r")
            time.sleep(0.03)
            self._kid = self._xfer("ID")[3:].strip()
        except Rejected:
            if model == "auto":
                raise NoReply()
        if model != "auto":
            return model
        k = self._kid.rstrip("AEG") if self._kid not in IDS else self._kid
        if k not in IDS:
            raise CatError("Radio Kenwood zgłasza ID %s – wybierz model ręcznie w Ustawieniach." % self._kid)
        return IDS[k]

    def _id_text(self):
        return self._kid

    def _no_answer(self, model, bauds):
        return ("Radio Kenwood nie odpowiada (%s bd). Sprawdź prędkość portu PC w menu radia, kabel i czy TNC/APRS nie zajmuje portu."
                % ", ".join(map(str, bauds)))

    def cmd(self, c, want=None):
        return self._xfer(c, want or c.split(" ")[0])

    # ------------------------------------------------------------ odczyty
    @property
    def tones(self):
        return TONES42 if self.model in FO | FO7 | {"TH-F6A", "TH-F7E"} else TONES38

    @property
    def tbase(self):
        return 0 if self.tones is TONES42 else 1

    def _build(self):
        m, c = self.model, self.profile["caps"]
        self._ix = IX["d72" if m == "TH-D72" else "d7x" if m in FO7 else "tm"]
        self.modes = MODE_FO if m in FO else MODE_7X if m in FO7 else MODE_F6 if m.startswith("TH-F") else MODE_OLD
        self.fast = [("freq", self.r_fo if m in FO | FO7 else self.r_buf), ("s", self.r_s)]
        self.slow = [("vfo", self.r_vfo)]
        if c.get("sql"):
            self.slow.append(("sql", lambda: {"sql": int(self.cmd("SQ 0").split(",")[-1], 16 if m not in FO7 else 10)}))
        if c.get("af"):
            self.slow.append(("af", lambda: {"af": int(self.cmd("AG" if m in FO7 else "AG 0").replace(",", " ").split()[-1],
                                                      10 if m in FO7 else 16)}))
        if c.get("att"):
            self.slow.append(("att", self.r_att))
        if c.get("lock"):
            self.slow.append(("lock", lambda: {"lock": self.cmd("LK" if m in FO | FO7 else "ELK").split()[-1][:1] == "1"}))
        self.txr = []
        self._band_a()

    def _band_a(self):
        try:
            self.cmd("BC 0,0" if self.model in ("TM-D710", "TM-V71", "TM-D700", "TM-V7") else "BC 0")
        except CatError:
            pass

    def _f(self, cmd):
        r = self.cmd(cmd)
        return r[len(cmd.split(" ")[0]):].strip().split(",")

    def r_fo(self):
        f = self._fo = self._f("FO 0")
        d = {"freq_a": int(f[1])}
        x = self._ix
        sh, tone, ct, dc, tn, cn, dv, md = (f[x[k]] for k in ("shift", "tone", "ct", "dcs", "tn", "cn", "dv", "mode"))
        d["rpt_shift"] = int(sh) if sh in "012" else 0
        tm = d["tone_mode"] = 3 if dc == "1" else 1 if ct == "1" else 2 if tone == "1" else 0
        i = int(cn if tm == 1 else tn)
        if i < len(self.tones):
            d["tone"] = near(CTCSS, self.tones[i])
        d["mode_a"] = self.modes.get(md, "FM")
        return d

    def r_buf(self):
        """BUF 0,częst,krok,shift,rev,ton,ctcss,(dcs),nr tonu,(…),nr ctcss,offset,tryb"""
        f = self._fo = self._f("BUF 0")
        d = {"freq_a": int(f[1]), "rpt_shift": int(f[3] or 0) if (f[3] or "0") in "012" else 0}
        tm = d["tone_mode"] = 3 if f[7] == "1" and self.cap("dcs_ok") else 1 if f[6] == "1" else 2 if f[5] == "1" else 0
        i = int((f[10] if tm == 1 and not self.cap("dcs_ok") else f[9] if tm == 1 else f[8]) or 1) - self.tbase
        if 0 <= i < len(self.tones):
            d["tone"] = near(CTCSS, self.tones[i])
        try:
            d["mode_a"] = self.modes.get(self.cmd("MD").split()[-1][-1:], "FM")
        except Rejected:
            d["mode_a"] = "FM"
        return d

    def r_s(self):
        m = self.model
        if m in ("TM-D710", "TM-V71", "TH-D72", "TH-D74"):
            b = self.cmd("BY 0").split(",")[-1][:1] == "1"
            raw = 130 if b else 0
            return {"s_raw": raw, "s_text": "BUSY" if b else "—"}
        v = int(self.cmd("SM 0").split(",")[-1], 16)
        top = 5 if m in ("TH-D75", "TH-G71", "TH-D7", "TH-F6A", "TH-F7E") else 7
        raw = min(255, round(v * 200 / top))
        from .rigs import s_text
        return {"s_raw": raw, "s_text": s_text(raw)}

    def r_vfo(self):
        c = "VM 0" if self.model in FO | FO7 else "VMC 0"
        v = self.cmd(c).split(",")[-1][:1]
        out = {"vfo_mem": {"0": "VFO", "1": "MEM", "2": "CALL" if self.model in FO | FO7 else "MEM", "3": "CALL"}.get(v, "VFO")}
        if self.model not in FO | FO7:
            out["vfo_mem"] = {"0": "VFO", "1": "MEM" if self.model.startswith("TH-F") else "VFO", "2": "MEM", "3": "CALL"}.get(v, "VFO")
        if out["vfo_mem"] == "MEM":
            n = self.cmd("MR 0" if self.model in FO | FO7 else "MC 0").split(",")[-1].strip()
            if n.isdigit():
                out["mem_ch"] = "%03d" % int(n)
        return out

    def r_att(self):
        v = self.cmd("RA 0" if self.model in FO7 else "ATT").replace(",", " ").split()[-1]
        return {"att": "ON" if v == "1" else "OFF"}

    # ------------------------------------------------------------ zapisy
    def _push(self, **kw):
        """Zmień pola rekordu VFO i odeślij całość."""
        m = self.model
        self.vfo_only()
        f = self._f("FO 0" if m in FO | FO7 else "BUF 0")
        if m in FO | FO7:
            ix = self._ix
        else:
            ix = dict(freq=1, step=2, shift=3, tone=5, ct=6, dcs=7, tn=8, cn=9 if self.cap("dcs_ok") else 10,
                      dv=10, off=11)
        for k, v in kw.items():
            if k in ix and ix[k] < len(f):
                w = len(f[ix[k]]) or (2 if k in ("tn", "cn") else 1)
                f[ix[k]] = str(v).zfill(w)
        self.cmd(("FO " if m in FO | FO7 else "BUF ") + ",".join(f))

    def vfo_only(self):
        if self.state.get("vfo_mem") != "VFO":
            self.vfo_mode(False)

    def w_freq(self, vfo, hz):
        if vfo != "A":
            return
        # krok strojenia musi pasować do częstotliwości: 5 kHz albo 6,25 kHz (12,5)
        step = "0" if hz % 5000 == 0 else "1"
        if self.model in FO7:                    # SSB/CW: strojenie dokładne co 20 Hz, FM: zwykły krok
            self._push(freq=hz, **({"fine": 1, "fstep": 0} if self._fine() else {"fine": 0, "step": step}))
        elif self.model in FO:
            self._push(freq=hz, step=step)
        else:
            self.vfo_only()
            self.cmd("FQ %011d,%s" % (hz, step))

    def w_mode(self, name):
        c = next(k for k, v in self.modes.items() if v == name)
        if self.model in FO:
            self._push(mode=c)
        elif self.model in FO7:
            self.cmd("MD 0,%s" % c)
        else:
            self.cmd("MD %s" % c)

    def w_ptt(self, on):
        if self.ptt_line != "cat":
            return self._line(on)
        try:
            self.cmd("TX" if on else "RX")
        except NoReply:
            if not on:
                raise
        self._tx_off = False

    def _release_tx(self):
        self.w_ptt(False)

    def w_level(self, k, v):
        if k == "sql":
            self.cmd("SQ 0,%s" % ("%d" % v if self.model in FO7 else "%02X" % v if self.model.startswith("TM") else "%d" % v if self.model == "TH-D72" else "%02x" % v))
        elif k == "af":
            self.cmd("AG %03d" % v if self.model in FO7 else "AG 0,%02x" % min(31, v))

    def w_toggle(self, k, on):
        if k == "lock":
            self.cmd("%s %d" % ("LK" if self.model in FO | FO7 else "ELK", on))

    def w_select(self, k, v):
        if k == "att":
            self.cmd("RA 0,%d" % (v == "ON") if self.model in FO7 else "ATT %d" % (v == "ON"))

    def w_action(self, a):
        pass

    def w_repeater(self, shift=None, offset_hz=None, tone_mode=None, ctcss=None, dcs=None):
        kw = {}
        if shift is not None:
            kw["shift"] = int(shift)
        if offset_hz:
            kw["off"] = int(offset_hz)
        if ctcss:
            i = near(self.tones, float(ctcss)) + self.tbase
            kw["tn"] = kw["cn"] = "%02d" % i
        if dcs and self.model in FO | FO7:
            kw["dv"] = "%03d" % DCS.index(int(dcs))
        if tone_mode is not None:
            t = int(tone_mode)
            kw.update(tone=int(t == 2), ct=int(t == 1))
            if self.cap("dcs_ok"):
                kw["dcs"] = int(t == 3)
        if kw:
            self._push(**kw)

    def _fine(self):
        return self.model in FO7 and (self.state.get("mode_a") or "")[:3] in ("USB", "LSB", "CW-")

    def set_freq(self, hz, vfo="A"):
        if vfo != "A":
            return False
        hz = int(hz)
        if not self.profile.get("fmin", 0) <= hz <= self.profile["fmax"]:
            return False
        if self._fine():
            hz = round(hz / 20) * 20
        elif (self.state.get("mode_a") or "FM")[:2] in ("FM", "DV") and hz % 5000 and hz % 6250:
            hz = min((round(hz / s) * s for s in (5000, 6250)), key=lambda x: abs(x - hz))      # poza krokiem radio odrzuca strojenie
        return super().set_freq(hz, vfo)

    # ------------------------------------------------------------ pamięci
    def vfo_mode(self, mem):
        self.cmd("VM 0,%d" % mem if self.model in FO | FO7 else "VMC 0,%d" % ((1 if self.model.startswith("TH-F") else 2) if mem else 0))
        self.put_state(vfo_mem="MEM" if mem else "VFO")

    def mem_recall(self, ch):
        self.vfo_mode(True)
        self.cmd("MR 0,%03d" % int(ch) if self.model in FO | FO7 else "MC 0,%03d" % int(ch))
        self.put_state(mem_ch=ch)

    def step_ch(self, n):
        chs = self.profile["channels"]
        cur = self.state.get("mem_ch")
        self.mem_recall(chs[(chs.index(cur) + n) % len(chs)] if cur in chs else chs[0])

    def _mrx(self):
        return "0," if self.model.startswith("TH-F") else "0,0,"

    def mem_read(self, ch):
        n = int(ch)
        d = {"ch": ch, "clar": 0, "mode": "FM", "name": ""}
        try:
            if self.model in FO | FO7:
                f = self._f("ME %03d" % n)
                if len(f) < 12:
                    return None
                if self.model in FO:
                    v = {k: f[i] for k, i in self._ix.items()}
                    try:
                        d["name"] = self._f("MN %03d" % n)[1].strip()
                    except (Rejected, IndexError):
                        pass
                else:
                    v = dict(freq=f[1], off=f[2], mode=f[5], tone=f[8], ct=f[9], dcs=f[10], shift=f[14], tn=f[15], cn=f[16], dv=f[17])
            else:
                f = self._f("MR %s%03d" % (self._mrx(), n))[len(self._mrx().split(",")) - 1 + 1:]
                if len(f) < 10:
                    return None
                x = self.cap("dcs_ok")
                v = dict(freq=f[0], shift=f[2], tone=f[4], ct=f[5], dcs=f[6] if x else "0", tn=f[7], cn=f[8] if x else f[9],
                         dv=f[9] if x else "0", off=f[10], mode=f[11] if len(f) > 11 else "0")
                try:
                    d["name"] = self._f("MNA %s%03d" % ("" if self.model.startswith("TH-F") else "0,", n))[-1].strip()
                except (Rejected, NoReply):
                    pass
        except Rejected:
            return None
        if not int(v["freq"] or 0):
            return None
        d.update(freq=int(v["freq"]), shift=int(v["shift"] or 0) if (v["shift"] or "0") in "012" else 0,
                 offset_khz=round(int(v["off"] or 0) / 1000), mode=self.modes.get(v["mode"], "FM"))
        tm = d["tone_mode"] = 3 if v["dcs"] == "1" else 1 if v["ct"] == "1" else 2 if v["tone"] == "1" else 0
        i = int((v["cn"] if tm == 1 else v["tn"]) or 0) - self.tbase
        if tm in (1, 2) and 0 <= i < len(self.tones):
            d["ctcss"] = self.tones[i]
        if tm == 3 and int(v["dv"] or 0) < len(DCS) and self.model in FO | FO7:
            d["dcs"] = DCS[int(v["dv"])]
        return d

    def mem_write(self, d):
        n, f = int(d["ch"]), int(d["freq"])
        tm, sh = int(d.get("tone_mode") or 0), int(d.get("shift") or 0)
        off = int(d.get("offset_khz") or 0) * 1000
        if sh and not off:
            raise CatError("Kanał %s: podaj przesunięcie w kHz" % d["ch"])
        i = near(self.tones, float(d.get("ctcss") or 88.5)) + self.tbase
        dv = DCS.index(int(d["dcs"])) if tm == 3 and int(d.get("dcs") or 0) in DCS else 0
        md = next((k for k, v in self.modes.items() if v == d["mode"]), "0")
        step = "0" if f % 5000 == 0 else "1"
        nm = "".join(x if 32 <= ord(x) < 127 and x != "," else " " for x in (d.get("name") or ""))[:8]
        if self.model in FO:
            r = "ME %03d,%010d,%s,%d,0,%d,%d,%d,%s%02d,%02d,%03d,%s%08d,%s,0000000000,0,0" % (
                n, f, step, sh, tm == 2, tm == 1, tm == 3, "0," if self.model == "TH-D72" else "", i, i, dv,
                "0," if self.model == "TH-D72" else "", off, md)
            self.cmd(r)
            self.cmd("MN %03d,%s" % (n, nm))
        elif self.model == "TH-D75":
            try:
                old = self._f("ME %03d" % n)
            except Rejected:
                old = []
            if len(old) < 23:
                old = ["%03d" % n, "", "", "0", "0", "0", "0", "0", "0", "0", "0", "0", "0", "0", "0", "08", "08", "000", "0", "CQCQCQ", "0",
                       "00", "0"]
            new = {1: "%010d" % f, 2: "%010d" % off, 3: step, 5: md, 8: int(tm == 2), 9: int(tm == 1), 10: int(tm == 3), 11: 0, 13: 0,
                   14: sh, 15: "%02d" % i, 16: "%02d" % i, 17: "%03d" % dv}
            for k, v in new.items():
                old[k] = str(v)
            self.cmd("ME " + ",".join(old))
        else:
            if self.cap("dcs_ok"):
                tail = "%011d,%s,%d,0,%d,%d,%d,%02d,%02d,%03d,%09d,%s,0" % (f, step, sh, tm == 2, tm == 1, tm == 3, i, i, 10, off, md)
            else:
                tail = "%011d,%s,%d,0,%d,%d,,%02d,,%02d,%09d" % (f, step, sh, tm == 2, tm == 1, i, i, off)
            self.cmd("MW %s%03d,%s" % (self._mrx(), n, tail))
            if nm.strip():
                try:
                    self.cmd("MNA %s%03d,%s" % ("" if self.model.startswith("TH-F") else "0,", n, nm))
                except Rejected:
                    pass
        time.sleep(0.05)
        return self.mem_read(d["ch"])

    # ------------------------------------------------------------ zegar
    def clock_set(self, tz_min):
        self.cmd("RT " + time.strftime("%y%m%d%H%M%S", time.localtime()))

    def clock_get(self):
        r = self.cmd("RT").split()[-1].replace(",", "")
        return {"date": "20" + r[:6], "time": r[6:12]}

    # ------------------------------------------------------------ okno RADIO
    def items(self):
        c, m = self.profile["caps"], self.model
        L = []
        en = lambda i, g, n, get, st, o: L.append(dict(id=i, grp=g, name=n, kind="enum", get=get, set=st, opts=[[str(a), b] for a, b in o]))
        act = lambda i, g, n, fn: L.append(dict(id=i, grp=g, name=n, kind="action", get=None, set=lambda v: fn()))
        G = "Radio"
        steps = c["pwr_step"] if m not in FO7 else ["LOW", "MID", "HIGH", "EL"]
        order = {"TH-D74": [("0", "HIGH"), ("1", "MID"), ("2", "LOW"), ("3", "EL")]}
        o = order["TH-D74"] if m in FO7 else [("0", "HIGH"), ("1", steps[1] if "MID" in steps else "LOW"), ("2", "LOW" if "MID" in steps else "EL")]
        en("pwr", G, "Moc nadajnika", lambda: self.cmd("PC 0").split(",")[-1][:1], lambda v: self.cmd("PC 0,%s" % v), o)
        act("up", G, "Mikrofon UP", lambda: self.cmd("UP"))
        act("dn", G, "Mikrofon DOWN", lambda: self.cmd("DW"))
        G = "FM i przemienniki"
        en("os", G, "Przesunięcie przemiennika", lambda: str(self.state.get("rpt_shift") or 0), lambda v: self.w_repeater(int(v)),
           [(0, "simpleks"), (1, "+ (w górę)"), (2, "− (w dół)")])
        ofs = self._ix["off"] if m in FO | FO7 else 11
        L.append(dict(id="offs", grp=G, name="Wartość przesunięcia", kind="int", min=0, max=29950, unit="kHz", step=50,
                      get=lambda: round(int(self._f("FO 0" if m in FO | FO7 else "BUF 0")[ofs] or 0) / 1000),
                      set=lambda v: self._push(off=int(v) * 1000)))
        en("ct", G, "Ton (tryb)", lambda: str(self.state.get("tone_mode") or 0), lambda v: self.w_repeater(tone_mode=int(v)),
           [(0, "wył."), (1, "CTCSS"), (2, "TONE (nadawanie)")] + ([(3, "DCS")] if c.get("dcs_ok") else []))
        L.append(dict(id="cn", grp=G, name="Ton CTCSS", kind="tone", get=lambda: self.state.get("tone"),
                      set=lambda v: self.w_repeater(ctcss=CTCSS[int(v)])))
        G = "Pamięci"
        act("vm", G, "VFO ↔ pamięć", lambda: self.vfo_mode(self.state.get("vfo_mem") != "MEM"))
        act("chu", G, "Kanał pamięci ▲", lambda: self.step_ch(1))
        act("chd", G, "Kanał pamięci ▼", lambda: self.step_ch(-1))
        G = "Informacje"
        L.append(dict(id="id", grp=G, name="Identyfikator radia (ID)", kind="ro", get=lambda: self.cmd("ID")[3:], set=None))
        return L
