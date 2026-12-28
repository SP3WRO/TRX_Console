"""Symulatory Icom (CI-V) i Kenwood (HF oraz TM/TH) – demo bez radia i testy.

Każdy model przyjmuje tylko polecenia, które ma według danych modelu; resztę odrzuca tak jak radio (FA / '?;' / '?')."""
import json
import math
import os
import random
import time

from . import rigs_ik
from .rigs_ik import DATA, OLDK, FN_VFO


class _Port:
    def __init__(self):
        self.out = bytearray()
        self.inb = bytearray()
        self.rts = self.dtr = False
        self.closed = False

    @property
    def in_waiting(self):
        self.tick()
        return len(self.out)

    def tick(self):
        pass

    def read(self, n=1):
        self.tick()
        if not self.out:
            time.sleep(0.002)
            self.tick()
        r = bytes(self.out[:n])
        del self.out[:n]
        return r

    def reset_input_buffer(self):
        self.out.clear()

    def close(self):
        self.closed = True

    @staticmethod
    def s_db():
        """Poziom sygnału w dB względem S9 – powoli faluje."""
        return -18 + 26 * math.sin(time.time() / 3) + random.uniform(-3, 3)


def _bcd_le(v, n):
    out = bytearray()
    for _ in range(n):
        v, r = divmod(int(v), 100)
        out.append((r // 10) << 4 | r % 10)
    return bytes(out)


def _bcd(v, n):
    return _bcd_le(v, n)[::-1]


def _unle(b):
    return sum(((x >> 4) * 10 + (x & 15)) * 100 ** i for i, x in enumerate(b))


def _unbe(b):
    return _unle(b[::-1])


# radia z wyborem MAIN/SUB (07 D0/D1)
MAINSUB = {"IC-9700", "IC-9100", "IC-910H", "IC-7610", "IC-7800", "IC-7851", "IC-7600", "IC-7760", "IC-821H", "IC-820H"}


class CivSim(_Port):
    def __init__(self, model):
        super().__init__()
        self.m = model if model in DATA and DATA[model]["mfg"] == "Icom" else "IC-7300"
        d = self.d = DATA[self.m]
        self.caps = rigs_ik.PROFILES[self.m]["caps"]
        self.addr = d["civ"]
        self.echo = d["baud"] <= 19200 and self.m not in ("IC-705", "IC-7760")
        b = rigs_ik.PROFILES[self.m]["bands"]
        f = next((x[3] for x in b if x[0] in ("20", "2")), b[0][3] if b else 145_500_000)
        self.vfo = [{"f": f, "m": 1 if "USB" in d["modes"] and f < 1e8 else 5, "d": 0, "fil": 1},
                    {"f": f + 50_000, "m": 1 if "USB" in d["modes"] and f < 1e8 else 5, "d": 0, "fil": 1}]
        self.lv = {k: 128 for k in range(1, 0x20)}
        self.fn = {}
        self.split, self.dup, self.off = 0, 0x10, 6000
        self.tone, self.tsql, self.dtcs = 885, 885, 23
        self.att, self.tx, self.tun, self.rit, self.ritv, self.xit = 0, 0, 0, 0, b"\x00\x00\x00", 0
        self.width, self.on, self.scope, self.span = 20, True, False, 50_000
        self.menu, self.mem, self.in_mem, self.memch, self.bank = {}, {}, False, None, b""
        self._t = 0
        self.log = []
        self.off_since = 0

    # układ kanału tak jak w instrukcjach
    def _memlen(self):
        lay = rigs_ik.ICOM_MEM.get(self.m)
        nm = {"IC-9100": 9, "IC-7410": 9, "IC-7300MK2": 16, "IC-9700": 16, "IC-7100": 16, "IC-705": 16, "IC-905": 16}.get(self.m, 10)
        return {"ds": 1 + 94 + nm, "s7300": 1 + 28 + nm, "s7600": 1 + 14 + nm, "s7410": 1 + 30 + nm}.get(lay)

    def write(self, data):
        self.inb += data
        if self.echo:
            self.out += data
        while True:
            i = self.inb.find(b"\xfd")
            if i < 0:
                return len(data)
            f = bytes(self.inb[:i])
            del self.inb[:i + 1]
            j = f.rfind(b"\xfe\xfe")
            if j < 0:
                continue
            nfe = len(f) - len(f.lstrip(b"\xfe"))
            f = f[j + 2:]
            if len(f) < 3 or f[0] not in (self.addr, 0) or f[1] != 0xE0:
                continue
            if not self.on:
                if f[2:4] == b"\x18\x01" and nfe > 10 and self.d["ps"]:
                    self.on = True
                    self._t = time.time() + 1.0
                continue
            if time.time() < self._t - 0.05 and self._t:
                continue
            r = self.do(f[2], f[3:])
            self.log.append((f[2:], r))
            self.out += b"\xfe\xfe\xe0" + bytes([self.addr]) + (b"\xfb" if r is True else b"\xfa" if r in (None, False) else r) + b"\xfd"

    def _fok(self, f):
        return any(lo <= f <= hi for lo, hi in self.d["rx"]) or any(b[1] <= f <= b[2] for b in rigs_ik.PROFILES[self.m]["bands"])

    def _cur(self):
        if self.in_mem and self.memch in self.mem:
            r = self.mem[self.memch]
            return {"f": _unle(r[1:6]), "m": r[6], "d": 0, "fil": r[7]} if isinstance(r, bytes) else r
        return self.vfo[0]

    def do(self, c, a):
        d, v = self.d, self.vfo[0]
        n4 = 4 if d["m731"] else 5
        sf, sl, ops = set(d["sf"]), set(d["sl"]), set(d["ops"])
        if c == 0x03 and not a:
            return b"\x03" + _bcd_le(self._cur()["f"], n4)
        if c == 0x04 and not a:
            x = self._cur()
            return b"\x04" + bytes([d["fm"] if d.get("fm") and x["m"] == 5 else x["m"]]) + (b"" if d["m731"] else bytes([x["fil"]]))
        if c == 0x05 and len(a) in (4, 5, 6):
            f = _unle(a)
            if not self._fok(f):
                return None
            v["f"] = f
            return True
        if c == 0x06 and a:
            from .civ import MODES, DATA as DM
            names = d["modes"]
            if a[0] != d["fm"] if d.get("fm") and a[0] in (4, 5) else MODES.get(a[0]) not in names:
                return None
            v["m"], v["d"] = a[0], 0
            if len(a) > 1:
                v["fil"] = a[1]
            return True
        if c == 0x07:
            if not a:
                self.in_mem = False
            elif a[0] == 0xB0 and "XCHG" in ops:
                self.vfo.reverse()
            elif a[0] == d.get("eq", 0xA0) and "CPY" in ops:
                self.vfo[1] = dict(v)
            elif a[0] in ((0xD0, 0xD1) if d.get("side") else () if d.get("novfob") else (0, 1)):
                if (a[0] & 1 == 1) != getattr(self, "_b", False):
                    self._b = a[0] & 1 == 1
                    self.vfo.reverse()
            elif a[0] in (0xC0, 0xC1) and "DUAL_WATCH" in sf or a[0] in (0xD0, 0xD1) and self.m in MAINSUB:
                return True
            else:
                return None
            return True
        if c == 0x08:
            if not a:
                self.in_mem = True
            elif a[0] == 0xA0:
                self.bank = a[1:]
            else:
                self.memch, self.in_mem = self.bank + a, True
            return True
        if c == 0x09:
            self.mem[self.memch] = dict(v)
            return True
        if c in (0x0A, 0x0B):
            return True
        if c == 0x0C and d["offs"]:
            return b"\x0c" + _bcd_le(self.off, 3)
        if c == 0x0D and d["offs"]:
            self.off = _unle(a)
            return True
        if c == 0x0E or c == 0x13:
            return True
        if c == 0x0F:
            if not a:
                return b"\x0f" + bytes([self.dup if self.dup != 0x10 and self.caps["rpt"] else self.split])
            if a[0] < 2 and d["split"]:
                self.split = a[0]
                return True
            if a[0] in (0x10, 0x11, 0x12) and self.caps["rpt"]:
                self.dup = a[0]
                return True
            return None
        if c == 0x11 and d["att"]:
            if not a:
                return b"\x11" + bytes([self.att])
            if _unbe(a[:1]) not in ([0, 1] if d.get("attm") == "one" else range(len(d["att"]) + 1) if d.get("attm") == "idx" else [0] + d["att"]):
                return None
            self.att = a[0]
            return True
        if c == 0x14 and a:
            k = {1: "AF", 2: "RF", 3: "SQL", 4: "IF", 6: "NR", 7: "PBT_IN", 8: "PBT_OUT", 9: "CWPITCH", 0xA: "RFPOWER", 0xB: "MICGAIN", 0xC: "KEYSPD",
                 0xD: "NOTCHF_RAW", 0xE: "COMP", 0xF: "BKINDL", 0x12: "NB", 0x15: "MONITOR_GAIN", 0x16: "VOXGAIN", 0x17: "ANTIVOX"}.get(a[0])
            if k not in sl and a[0] != 0x19 and not (a[0] == 0x0F and self.m in ("IC-718", "IC-703", "IC-910H")):
                return None
            if len(a) == 1:
                return b"\x14" + a[:1] + _bcd(self.lv.get(a[0], 0), 2)
            if len(a) != 3 or _unbe(a[1:]) > 255:
                return None
            self.lv[a[0]] = _unbe(a[1:])
            return True
        if c == 0x15 and a:
            if a[0] == 2:
                tab = [[y, x] for x, y in (d["str"] or [[0, -54], [120, 0], [241, 60]])]
                return b"\x15\x02" + _bcd(max(0, min(255, round(rigs_ik.interp(tab, self.s_db())))), 2)
            if len(self.caps["meters"]) < 2:
                return None
            val = {0x11: self.lv[0xA] * 213 // 255 if self.tx else 0, 0x12: 25, 0x13: 60, 0x14: 40, 0x15: 180, 0x16: 120 if self.tx else 10}.get(a[0])
            return None if val is None else b"\x15" + a[:1] + _bcd(val, 2)
        if c == 0x16 and a:
            name = {0x02: "PRE", 0x12: "AGC", 0x22: "NB", 0x40: "NR", 0x41: "ANF", 0x42: "TONE", 0x43: "TSQL", 0x44: "COMP", 0x45: "MON", 0x46: "VOX",
                    0x47: "FBKIN", 0x48: "MN", 0x4A: "AFC", 0x4B: "DTCS", 0x4C: "VSC", 0x50: "LOCK", 0x5A: "SATMODE", 0x32: "APF"}.get(a[0])
            ok = name in sf or (name == "PRE" and d["pre"]) or (name == "AGC" and d["agcl"]) or (name == "DTCS" and d["dcs"])
            if not ok:
                return None
            if len(a) == 1 and d.get("tonew") and name in ("TONE", "TSQL"):
                return None
            if len(a) == 1:
                return b"\x16" + a[:1] + bytes([self.fn.get(a[0], d["agcl"][-1][1] if name == "AGC" else 0)])
            if name == "AGC" and a[1] not in [x[1] for x in d["agcl"]] or name == "PRE" and a[1] > d["pre"]:
                return None
            self.fn[a[0]] = a[1]
            return True
        if c == 0x17 or c == 0x28:
            return True if d["tx"] else None
        if c == 0x18 and d["ps"]:
            if not a:
                return b"\x18\x01"
            if a[:1] == b"\x00":
                self.on = False
            return True
        if c == 0x19:
            if d["baud"] < 9600 or d["m731"]:
                return None
            return b"\x19\x00" + bytes([d["civ"]])
        if c == 0x1A and a:
            return self._1a(a, v)
        if c == 0x1B and a and (d["tone"] or d["tsql"]):
            k = {0: "tone", 1: "tsql", 2: "dtcs"}.get(a[0])
            if k == "dtcs" and not d["dcs"]:
                return None
            if len(a) == 1 and d.get("tonew"):
                return None
            if len(a) == 1:
                return b"\x1b" + a[:1] + b"\x00" + _bcd(getattr(self, k), 2)
            setattr(self, k, _unbe(a[2:]))
            return True
        if c == 0x1C and a:
            if a[0] == 0 and self.caps["ptt"]:
                if len(a) == 1:
                    return b"\x1c\x00" + bytes([self.tx])
                if a[1] and not any(b[1] <= v["f"] <= b[2] for b in rigs_ik.PROFILES[self.m]["bands"]):
                    return None
                self.tx = a[1]
                return True
            if a[0] == 1 and "TUNER" in sf:
                if len(a) == 1:
                    r = b"\x1c\x01" + bytes([self.tun])
                    self.tun = 1 if self.tun == 2 else self.tun
                    return r
                self.tun = a[1]
                return True
            return None
        if c == 0x21 and a and (self.caps["rit"] or self.caps["xit"]):
            if a[0] == 0:
                if len(a) == 1:
                    return b"\x21\x00" + self.ritv
                self.ritv = a[1:4]
                return True
            k = {1: "rit", 2: "xit"}.get(a[0])
            if not k or not self.caps[k]:
                return None
            if len(a) == 1:
                return b"\x21" + a[:1] + bytes([getattr(self, k)])
            setattr(self, k, a[1])
            return True
        if c in (0x25, 0x26) and d["x25"] and a and a[0] < 2:
            x = self._cur() if a[0] == 0 else self.vfo[1]
            if len(a) == 1:
                return bytes([c, a[0]]) + (_bcd_le(x["f"], 6 if x["f"] >= 1e10 else 5) if c == 0x25 else bytes([x["m"], x["d"], x["fil"]]))
            x = self.vfo[a[0]]
            if c == 0x25:
                if not self._fok(_unle(a[1:])):
                    return None
                if self.m in ("IC-9700", "IC-9100") and abs(_unle(a[1:]) - x["f"]) > 6e7:
                    return None
                x["f"] = _unle(a[1:])
            else:
                x["m"] = a[1]
                if len(a) > 2:
                    x["d"] = a[2]
                if len(a) > 3:
                    if not 1 <= a[3] <= 3:
                        return None
                    x["fil"] = a[3]
            return True
        if c == 0x27 and d.get("scope") and a:
            if a[0] == 0x11:
                self.scope = bool(a[1])
                return True
            if a[0] == 0x10:
                return True
            if a[0] == 0x15:
                if len(a) == 2:
                    return b"\x27\x15\x00" + _bcd_le(self.span, 5)
                self.span = _unle(a[2:])
                return True
        return None

    def _1a(self, a, v):
        d = self.d
        s = a[0]
        if s == 0x00 and self._memlen():
            n = 4 if self.m in ("IC-705", "IC-905") else 3 if rigs_ik.ICOM_MEM[self.m] == "ds" else 2
            k, x = a[1:1 + n], a[1 + n:]
            if not x:
                return b"\x1a\x00" + k + self.mem.get(k, b"\xff")
            if x == b"\xff":
                self.mem.pop(k, None)
                return True
            if len(x) != self._memlen():
                return None
            self.mem[bytes(k)] = bytes(x)
            return True
        if s == 0x03 and self.caps["width"]:
            if len(a) == 1:
                return b"\x1a\x03" + _bcd(self.width, 1)
            if _unbe(a[1:2]) > (49 if v["m"] == 2 else 31 if v["m"] in (4, 8) else 40):
                return None
            self.width = _unbe(a[1:2])
            return True
        if s == (0x04 if self.m in ("IC-7200", "IC-703") else 0x06) and d["data"]:
            if len(a) == 1:
                return bytes([0x1A, s, v["d"], v["fil"] if v["d"] else 0])
            v["d"] = a[1]
            return True
        if s == 0x05 and len(a) >= 3 and d.get("clock"):
            if len(a) == 3:
                date = _unbe(a[1:3]) == int(d["clock"][0])
                return b"\x1a" + a[:3] + self.menu.get(a[1:3], b"\x20\x20\x01\x01" if date else b"\x00")
            self.menu[a[1:3]] = a[3:]
            return True
        return None

    def tick(self):
        if not self.scope or not self.on:
            return
        now = time.time()
        if now - getattr(self, "_st", 0) < 0.1:
            return
        self._st = now
        n, chunk, _, top = self.d["scope"]
        f = self.vfo[0]["f"]
        pts = bytearray(random.randint(8, 22) for _ in range(n))
        for off, amp, w in ((0, 90, 3), (-0.4, 60, 2), (0.31, 120, 2), (0.72, 45, 6)):
            c = int(n * (0.5 + off / 2))
            for i in range(max(0, c - 4 * w), min(n, c + 4 * w)):
                pts[i] = min(top, int(pts[i] + amp * math.exp(-((i - c) / w) ** 2) * (0.7 + 0.3 * math.sin(now * 3 + off * 9))))
        parts = [pts[i:i + chunk] for i in range(0, n, chunk)]
        mx = len(parts) + 1
        head = b"\xfe\xfe\xe0" + bytes([self.addr]) + b"\x27\x00\x00"
        self.out += head + b"\x01" + _bcd(mx, 1) + b"\x00" + _bcd_le(f, 5) + _bcd_le(self.span, 5) + b"\x00\xfd"
        for i, p in enumerate(parts):
            self.out += head + _bcd(i + 2, 1) + _bcd(mx, 1) + bytes(p) + b"\xfd"


with open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "defs", "formats_ken.json"), encoding="utf-8") as _f:
    KEN_FORMATS = json.load(_f)                  # polecenie -> dozwolone postacie parametrów (z instrukcji Kenwooda)


def ken_format_ok(model, c):
    f = KEN_FORMATS.get(model)
    if not f:
        return True
    a = c[2:]
    return any(len(p) == len(a) and all(x == "." or x == y for x, y in zip(p, a)) for p in f.get(c[:2], []))


class KenSim(_Port):
    """Kenwood HF."""
    @property
    def mode(self):                              # każde VFO ma własny tryb
        return self.md["1" if self.rx == "1" else "0"]

    @mode.setter
    def mode(self, v):
        self.md["1" if self.rx == "1" else "0"] = v

    def __init__(self, model):
        super().__init__()
        self.m = model if model in DATA and DATA[model]["mfg"] == "Kenwood" else "TS-590SG"
        from .kenwood import KID
        self.id = {v: k for k, v in KID.items()}.get(self.m, "021")
        if self.m == "TS-480HX":
            self.id = "020"
        if self.m == "TS-680S":
            self.id = "006"
        b = rigs_ik.PROFILES[self.m]["bands"]
        f = next((x[3] for x in b if x[0] in ("20", "2")), b[0][3])
        self.old = self.m in OLDK
        self.os, self.to, self.tn = 0, 0, 8      # TS-790
        self.big = self.m in ("TS-890S", "TS-990S")
        self.long = self.m in ("TS-2000", "TS-480SAT", "TS-480HX", "TS-590S", "TS-590SG")
        self.f = {"A": f, "B": f + 50_000}
        self.md, self.data = {"0": "2", "1": "1"}, "0"
        self.rx, self.txv, self.tx, self.sp = "0", "0", 0, "0"
        self.rit, self.xit, self.off, self.ch = "0", "0", 0, 0
        self.v = {}
        self.mem = {}
        self.on = True
        self.ai = False
        self.log = []
        self.rejected = []                       # polecenia niezgodne z instrukcją
        p = rigs_ik.PROFILES[self.m]
        self.caps = p["caps"]
        L = {}                                  # polecenie -> szerokość parametru (rejestry proste)
        if not self.old:
            L = {"MG": 3, "PC": 3, "KS": 3, "SD": 4, "PT": 3 if self.big else 2, "ML": 3, "VX": 1, "LK": 1, "PL": 6, "SH": 2, "SL": 2, "FS": 1,
                 "VD": 4, "VG": 3, "NL": 3, "FW": 4, "SC": 1, "CA": 1, "TN": 2, "CN": 2, "CT": 1, "TO": 1, "DA": 1, "AN": 1}
            if not self.big:
                L.update({"NB": 1, "NR": 1, "BC": 1, "PR": 1, "RL": 2, "PA": 1, "RA": 2, "GT": 3, "RG": 3, "NT": 1})
            else:
                L.update({"NB1": 1, "NR": 1, "BC": 1, "PR0": 1, "RL1": 2, "PA": 1, "RA": 1, "GC": 1, "RG": 3, "CK0": 12, "CK2": 3, "TB": 1, "MS1": 2,
                          "SH0": 3 if self.m == "TS-890S" else 2, "SL0": 2, "VG00": 3, "VD0": 3})
                for k in ("DA", "AN", "FS", "SC", "FW", "NL", "NT", "CT"):
                    L.pop(k, None)
            if self.m.startswith("TS-590"):
                L.pop("GT")
                L.update({"GC": 1, "EX0630000": 1, "EX0690000": 1})
            elif not self.big:
                L.pop("DA")
            if self.m == "TS-2000":
                L.update({"OS": 1, "OF": 9, "DQ": 1, "QC": 3})
            if self.m in ("TS-870S",):
                for k in ("CN", "CT", "TN", "TO", "CA", "VG", "PT", "SH", "SL"):
                    L.pop(k, None)
                L.update({"BI": 1, "MN": 1, "MX": 1, "CG": 3, "IS": 5})
            if self.m == "TS-2000" or self.m.startswith("TS-590"):
                L.update({"BP": 3, "IS": 5})
            if self.m.startswith("TS-590"):
                L["NT"] = 2
            if self.big:
                L.update({"NB2": 1, "NL1": 3, "NL2": 3, "SC0": 1, "BP": 3, "AN": 4, "NT": 1})
                if self.m == "TS-990S":
                    L.update({"AN0": 4, "LK": 2, "CA": 1, "CK0": 10})
                    L.pop("AN")
        if self.m == "TS-990S":
            for k in ("NB1", "NR", "BC", "RL1", "RA", "GC", "RG", "TN", "CN", "TO", "SH0", "SL0", "NB2", "NL1", "NL2", "BP", "CA", "NT", "PA"):
                w = L.pop(k)
                L["SH0" if k == "SH0" else "SL0" if k == "SL0" else k + "0"] = w
        self.reg = L
        for k in L:
            self.v[k] = {"PC": "050", "MG": "050", "KS": "020", "RG": "255", "RG0": "255", "TN": "08", "CN": "08", "TN0": "08", "CN0": "08", "RL": "05", "CK2": "060",
                         "RL1": "05", "RL10": "05", "GC": "1", "GC0": "1", "GT": "005" if self.m == "TS-2000" else "002" if not self.m.startswith("TS-480") else "001", "PL": "050050",
                         "AN": "1", "EX0630000": "0", "EX0690000": "0", "OF": "000600000", "CK0": "261224120000"[:L.get("CK0", 12)], "AN": "1000" if L[k] == 4 else "1", "AN0": "0100", "IS": " 0800", "PT": "0" * L[k], "NL": "001"}.get(k, "0" * L[k])
        self.ag = "128"
        self.sq = "000"

    def write(self, data):
        self.inb += data
        while b";" in self.inb:
            c, _, rest = bytes(self.inb).partition(b";")
            self.inb = bytearray(rest)
            c = c.decode("ascii", "replace").lstrip()
            if not c:
                continue
            if not self.on:
                if c == "PS1":
                    self.on = True
                elif c == "PS":
                    self.out += b"PS0;"
                continue
            if not ken_format_ok(self.m, c):     # radio odpowiada ?; na zły zapis – test wypisuje takie polecenia
                self.rejected.append(c)
                r = False
            else:
                r = self.do(c)
            self.log.append((c, r))
            if r is False:
                self.out += b"?;"
            elif isinstance(r, str):
                self.out += r.encode() + b";"
            elif isinstance(r, list):
                self.out += b"".join(x.encode() + b";" for x in r)

    def _fok(self, f):
        return any(lo <= f <= hi for lo, hi in DATA[self.m]["rx"]) or not DATA[self.m]["rx"] or \
            any(b[1] <= f <= b[2] for b in rigs_ik.PROFILES[self.m]["bands"])

    def do(self, c):
        p, a = c[:2], c[2:]
        vis = "B" if self.rx == "1" else "A"
        split = self.sp == "1" if self.m in FN_VFO or self.big else self.txv != self.rx and self.rx in "01"
        if p == "ID" and not a:
            return "ID" + self.id
        if p in ("FA", "FB"):
            if not a:
                return "%s%011d" % (p, self.f[p[1]])
            if len(a) != 11 or not a.isdigit() or not self._fok(int(a)):
                return False
            self.f[p[1]] = int(a)
            return None
        if p == "IF" and not a and not self.big:
            fr = self.f[vis]
            md = self.mode if self.mode in "123456789" else "2"
            if self.rx == "2" and self.ch in self.mem:
                fr = int(self.mem[self.ch][0][:11])
                md = self.mem[self.ch][0][11]
            return "IF%011d%s%s%s0%02d%d%s%s0%s%s" % (
                fr, ("0010%s%05d" if self.m == "TS-2000" else "     %s%04d") % ("-" if self.off < 0 else "+", abs(self.off)), self.rit, self.xit, self.ch % 100, self.tx, md, self.rx, "1" if split else "0", ("1" if self.to else "0") + "%02d%d" % (self.tn, self.os) if self.m == "TS-790" else "0080")
        if p in ("FR", "FT") and self.m == "TS-990S":
            return False
        if p == "FN" and self.m in FN_VFO or p == "FR" and self.m not in FN_VFO:
            if not a:
                return p + ({"2": "3"}.get(self.rx, self.rx) if self.big else self.rx)
            if a not in ("0", "1", "2", "3"):
                return False
            self.rx = self.txv = "2" if a == "3" else a
            return None
        if p == "FT" and self.m not in FN_VFO:
            if not a:
                return "FT" + self.txv
            self.txv = a
            return None
        if p == "SP" and self.old:
            self.sp = a or self.sp
            return None
        if self.big and p == "TB":
            if not a:
                return "TB" + self.sp
            self.sp = a
            return None
        if p == "MD" and not self.big:
            if not a:
                return "MD" + self.mode
            names = DATA[self.m]["modes"]
            from .kenwood import MODES
            if MODES.get(a) not in names:
                return False
            self.mode = a
            return None
        if self.big and p == "OM":
            if len(a) == 1:
                return "OM" + a + self.mode
            self.mode = a[1:]
            return None
        if p == "TX" and self.caps["ptt"]:
            if len(a) > 1:
                return False
            self.tx = 1
            return "TX" + (a or "0") if self.ai else None
        if p == "RX":
            self.tx = 0
            return "RX" if self.ai else None
        if p == "AI" and self.big:
            self.ai = a not in ("", "0")
            return None
        if p in ("RT", "XT") and self.caps["rit"]:
            k = "rit" if p == "RT" else "xit"
            if k == "xit" and not self.caps["xit"]:
                return False
            if not a:
                return p + getattr(self, k)
            setattr(self, k, a[0])
            return None
        if p == "RC" and self.caps["rit"]:
            self.off = 0
            return None
        if p in ("RU", "RD") and self.caps["rit"]:
            self.off += (int(a) if a else 10) * (1 if p == "RU" else -1)
            return None
        if p == "RF" and self.big and not a:
            return "RF%d%04d" % (self.off < 0, abs(self.off))
        if p == "SM":
            full = {"TS-890S": 70, "TS-990S": 70, "TS-480SAT": 20, "TS-480HX": 20, "TS-570D": 15, "TS-570S": 15}.get(self.m, 30)
            z = "" if self.m in ("TS-890S", "TS-570D", "TS-570S", "TS-870S") or self.old else "0"
            if a != z:
                return False
            n = int(full * 0.8) if self.tx else max(0, min(full, round(full / 2 * (1 + self.s_db() / 60))))
            return "SM%s%04d" % (z, n)
        if p == "RM" and self.caps["meter_tx"]:
            if a:
                return None if self.big and len(a) == 2 else False
            full = {"TS-890S": 70, "TS-990S": 70, "TS-480SAT": 10, "TS-480HX": 10, "TS-570D": 8, "TS-570S": 8}.get(self.m, 30)
            return ["RM%d%04d" % (i, v * full // 100) for i, v in (((1, 40), (2, 10), (3, 30), (4, 60), (5, 60)) if self.big else ((1, 12), (2, 30), (3, 40)))]
        if p == "LK" and a and (self.old or not self.big):
            self.v["LK"] = a[0]
            return None
        if p == "LK" and self.m != "TS-990S":
            return "LK" + self.v.get("LK", "0") + ("" if self.old or self.big or self.m in ("TS-870S", "TS-570D", "TS-570S") else "0")
        if p == "MC" and not self.big:
            if not a:
                return p + "%03d" % self.ch
            self.ch = int(a.replace(" ", "0"))
            return None
        if self.m == "TS-990S" and p in ("MV", "MN"):
            if a[:1] != "0":
                return False
            a = a[1:]
            if p == "MN":
                if not a:
                    return "MN0%03d" % self.ch
                self.ch = int(a)
                return None
            if not a:
                return "MV0%d" % (self.rx == "2")
        elif self.big and p == "MN":
            if not a:
                return "MN%03d" % self.ch
            self.ch = int(a)
            return None
        if self.big and p == "MV":
            if not a:
                return "MV%d" % (self.rx == "2")
            self.rx = "2" if a == "1" else "0"
            return None
        if self.big and p == "MA" and a[:1] == "0":
            n = int(a[1:4])
            if len(a) == 4:
                return "MA0%03d" % n + self.mem.get(n, "%011d" % 0 + "0" * 23)
            if len(a) < 4 + 34 or self.m == "TS-990S":
                return False
            self.mem[n] = a[4:]
            return None
        if p in ("MR", "MW") and not self.big:
            try:
                n = int(a[1:4].replace(" ", "0"))
            except ValueError:
                return False
            if p == "MR":
                rec = self.mem.get(n, {}).get(int(a[0]))
                if rec is None:
                    rec = "0" * (11 + 24) if self.long else "%011d0000 " % 0
                return "MR" + a[0] + (("%03d" % n) if self.long else " %02d" % n) + rec
            body = a[4:]
            need = 11 + 24 if self.long else 11 + 6
            if len(body) < need or (not self.long and len(body) != need):
                return False
            r = self.mem.setdefault(n, {})
            r[int(a[0])] = body
            if a[0] == "0":
                r[1] = body if self.long else "%011d0000 " % 0
            return None
        if self.m == "TS-790" and p in ("OS", "TO", "TN", "CN", "CT"):
            if a:
                setattr(self, p.lower(), int(a))
                return None
            return p + ("%02d" if p == "CN" else "%d") % getattr(self, p.lower(), 0)
        if self.old:
            if p in ("UP", "DN", "AI", "SC"):
                return None
            return False
        if p == "AG":
            z = "" if self.m in ("TS-890S", "TS-570D", "TS-570S", "TS-870S") else "0"
            return self._simple("ag", "AG" + z, c, 3)
        if p == "SQ":
            z = "" if self.m in ("TS-890S", "TS-570D", "TS-570S", "TS-870S") else "0"
            return self._simple("sq", "SQ" + z, c, 3)
        if p == "AC":
            if not a:
                return "AC" + self.v.get("AC", "000")
            if len(a) != (2 if self.m in ("TS-870S", "TS-570D", "TS-570S") else 3):
                return False
            a = a if len(a) == 3 else "0" + a
            self.v["AC"] = a[:2] + "0"
            return None
        if p == "PS":
            if not a:
                return "PS1"
            self.on = a != "0"
            return None
        if p in ("VV", "SV", "QI", "UP", "DN", "BU", "BD", "AI", "QR", "KY"):
            if p == "VV":
                self.f["B"] = self.f["A"]
                self.md["1"] = self.md["0"]
            return None
        if self.m == "TS-990S" and c in ("PA", "BP", "CN"):
            return c + "0" + self.v[c + "0"]
        for k in sorted(self.reg, key=len, reverse=True):
            if c.startswith(k):
                a = c[len(k):]
                if not a:
                    return k + self.v[k] + ("00" if k == "RA" and not self.big else "")
                if k == "AN" and len(a) == 3:
                    a = a[:1]
                if len(a) != self.reg[k] or not a.lstrip("+- ").isdigit():
                    return False
                if k == "PC" and not 5 <= int(a) <= 200:
                    return False
                self.v[k] = a
                return None
        if p == "IS" and self.caps["shift"]:
            if not a:
                return "IS" + self.v.get("IS", "+0000")
            self.v["IS"] = a
            return None
        return False

    def _simple(self, attr, pre, c, w):
        if c == pre:
            return pre + getattr(self, attr)
        a = c[len(pre):]
        if not c.startswith(pre) or len(a) != w:
            return False
        setattr(self, attr, a)
        return None


class ThSim(_Port):
    """Kenwood TM/TH (CR)."""
    def __init__(self, model):
        super().__init__()
        from .kenth import FO, FO7, IDS
        self.m = model if model in rigs_ik.KENTH else "TM-D710"
        self.fo = self.m in FO
        self.f7 = self.m in FO7
        self.f6 = self.m.startswith("TH-F")
        self.id = {"TH-F6A": "TH-F6", "TH-F7E": "TH-F7"}.get(self.m, self.m)
        self.caps = rigs_ik.PROFILES[self.m]["caps"]
        if self.m == "TH-D72":
            self.v = "0,0145500000,0,0,0,0,0,0,0,08,08,000,0,00600000,0".split(",")
        elif self.fo:
            self.v = "0,0145500000,0,0,0,0,0,0,08,08,000,00600000,0".split(",")
        elif self.f7:
            self.v = "0,0145500000,0000600000,0,0,0,0,0,0,0,0,0,0,0,08,08,000,0,CQCQCQ,0,00".split(",")
        elif self.caps["dcs_ok"]:
            self.v = "0,00145500000,0,0,0,0,0,0,09,09,010,000600000,0".split(",")
        else:
            self.v = "0,00145500000,0,0,0,0,0,,09,,09,000600000,0".split(",")
        self.mode, self.vm, self.ch, self.tx = "0", "0", 0, False
        self.r = {"SQ": "05" if self.m.startswith("TM") else "2", "AG": "10", "PC": "0", "LK": "0", "ELK": "0", "ATT": "0", "RA": "0", "RT": "261224120000"}
        if self.f7:
            self.r["AG"] = "100"
        self.mem, self.names = {}, {}
        self.log = []

    def write(self, data):
        self.inb += data
        while b"\r" in self.inb:
            c, _, rest = bytes(self.inb).partition(b"\r")
            self.inb = bytearray(rest)
            c = c.decode("ascii", "replace")
            if not c:
                continue
            r = self.do(c)
            self.log.append((c, r))
            self.out += ("?" if r is False else "N" if r is None else r).encode() + b"\r"

    def do(self, c):
        p, _, a = c.partition(" ")
        f = a.split(",") if a else []
        if p == "ID":
            return "ID " + self.id
        if p == "BC":
            return c if a else ("BC 0,0" if self.m.startswith("TM") else "BC 0")
        rec = "FO" if self.fo or self.f7 else "BUF"
        if p == rec:
            if len(f) == 1:
                return "%s %s" % (p, ",".join(self.v))
            if self.vm != "0":
                return None
            if len(f) != len(self.v) or [len(x) for x in f] != [len(x) for x in self.v]:
                return False
            fr = int(f[1])
            fine = self.f7 and f[6] == "1"
            if fine and f[5] not in ("3", "4", "5", "9") or fine and fr % (20, 100, 500, 1000)[int(f[7])]:
                return None                      # strojenie dokładne TH-D74/D75 działa tylko w SSB i CW
            if not (118e6 <= fr <= 1300e6) or not fine and f[2 if self.fo or rec == "BUF" else 3] == "0" and fr % 5000:
                return None
            self.v = f
            return c
        if p == "FQ" and rec == "BUF":
            if not a:
                return "FQ %s,%s" % (self.v[1], self.v[2])
            self.v[1], self.v[2] = f[0], f[1]
            return c
        if p == "MD":
            if self.f7:
                if len(f) == 1:
                    return "MD 0," + self.v[5]
                self.v[5] = f[1]
                return c
            if self.fo or self.m in ("TH-G71",):
                return False
            if a:
                self.mode = a
            return "MD " + self.mode
        if p == ("VM" if self.fo or self.f7 else "VMC"):
            if len(f) == 2:
                self.vm = f[1]
            return "%s 0,%s" % (p, self.vm)
        if p in ("TX", "RX"):
            self.tx = p == "TX"
            return p
        if p == "BY":
            return "BY 0,%d" % (self.s_db() > -10)
        if p == "SM" and not self.fo and self.m != "TH-D74":
            return "SM 0,%0*d" % (2 if not self.f7 else 1, max(0, min(5, round(2.5 + self.s_db() / 20))))
        if p in ("SQ", "PC", "RA") or p == "AG" and not self.f7:
            if p == "AG" and not self.caps["af"] or p == "RA" and not self.f7:
                return False
            if len(f) == 2:
                self.r[p] = f[1]
            return "%s 0,%s" % (p, self.r[p])
        if p == "AG":
            self.r[p] = a or self.r[p]
            return "AG " + self.r[p]
        if p in ("LK", "ELK", "ATT", "RT"):
            if p == "LK" and not (self.fo or self.f7) or p == "ELK" and (self.fo or self.f7) or p == "RT" and not self.caps["dt"]:
                return False
            self.r[p] = a or self.r[p]
            return "%s %s" % (p, self.r[p])
        if p in ("UP", "DW"):
            return p
        if p == "MR" and (self.fo or self.f7):
            if len(f) == 2:
                self.ch = int(f[1])
            return "MR 0,%03d" % self.ch
        if p == "MC" and rec == "BUF":
            if len(f) == 2:
                self.ch = int(f[1])
            return "MC 0,%03d" % self.ch
        if p == "ME" and (self.fo or self.f7):
            n = int(f[0])
            if len(f) == 1:
                return "ME %s" % self.mem[n] if n in self.mem else None
            if len(f) != (18 if self.m == "TH-D72" else 16 if self.fo else 23):
                return False
            self.mem[n] = a
            return c
        if p == "MN" and self.fo:
            n = int(f[0])
            if len(f) > 1:
                self.names[n] = f[1]
            return "MN %03d,%s" % (n, self.names.get(n, ""))
        if p in ("MR", "MW", "MNA") and rec == "BUF":
            k = 1 if self.f6 else 2
            if p == "MNA":
                k -= 1
                n = int(f[k])
                if len(f) > k + 1:
                    self.names[n] = f[k + 1]
                return "MNA %s,%s" % (",".join(f[:k + 1]), self.names.get(n, ""))
            n = int(f[k])
            if p == "MR":
                return "MR %s,%s" % (a, self.mem[n]) if n in self.mem else None
            body = f[k + 1:]
            if len(body) not in ((13,) if self.caps["dcs_ok"] else (11,)):
                return False
            self.mem[n] = ",".join(body)
            return c
        return False
