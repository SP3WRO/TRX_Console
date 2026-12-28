"""Symulator radia Yaesu (tryb DEMO i testy) - zachowuje się wg instrukcji CAT danego modelu."""
import random
import re
import threading
import time

from . import rigs, menudefs, catalog

IDS = {"FTDX10": "0761", "FT-991": "0570", "FT-991A": "0670", "FT-891": "0650"}
# modele bez własnej logiki symulatora -> najbliższy model wzorcowy
SIM_BASE = {"FTDX101D": "FTDX10", "FTDX101MP": "FTDX10", "FT-710": "FTDX10", "FTX-1": "FTDX10",
            "FTDX3000": "FT-991A", "FTDX1200": "FT-991A", "FT-950": "FT-991A", "FT-2000": "FT-991A",
            "FTDX5000": "FT-991A", "FTDX9000": "FT-991A", "FT-450": "FT-991A", "FT-450D": "FT-991A"}


def _default_raw(it):
    f = it["field"]
    t = f["t"]
    d = it["digits"]
    if t == "enum":
        return f["opts"][min(1, len(f["opts"]) - 1)][0] if "MOD SOURCE" in it["name"] else f["opts"][0][0]
    if t == "int":
        return str(f["min"]).zfill(d)
    if t == "signed":
        return "+" + "0" * (d - 1)
    if t == "text":
        return "SP3WRO".ljust(f["max"])
    if t == "tz":
        return "+0100"
    if t == "ro":
        return "0123456789" if d == 0 else "0".zfill(d)
    return "0" * max(1, d)


class _SimCore:
    swr_raw = 30
    def __init__(self, model="FTDX10"):
        self.real = model if model in rigs.PROFILES and rigs.PROFILES[model]["protocol"] == "new" else "FTDX10"
        self.model = self.real if self.real in IDS else SIM_BASE.get(self.real, "FTDX10")
        self.p = rigs.PROFILES[self.real]
        self.buf = b""
        self.out = b""
        self.lock = threading.Lock()
        self.timeout = 0.02
        self.ai = False
        self.dtr = False
        self.rts = False
        self.s = {
            "fa": 14_200_000, "fb": 7_100_000, "md": "2", "mdb": "1", "tx": 0, "ag": 100, "rg": self.p["cmd"]["rf_max"], "sq": 0,
            "mg": 50, "pc": 100, "pr": self.p["cmd"]["proc_off"], "pr1": self.p["cmd"]["proc_off"], "ks": 20,
            "nb": 0, "nr": 0, "rl": 8, "bc": 0, "bp": 0, "gt": 4, "pa": 0, "ra": 0, "st": 0, "vx": 0, "lk": 0,
            "fn": 0, "ts": 0, "ac": 0, "sh": 10, "shon": 1, "is": 0, "ison": 0, "co": 0, "rt": 0, "xt": 0,
            "clar": 0, "ps": 1, "os": 0, "ct": 0, "cn": 12, "dcs": 0, "ft": 0,
        }
        self.mem_mode = False
        self.cur_ch = "001"
        self.mem = {}
        self._seed_memories()
        # wartości poleceń "prostych" (katalog)
        self.simple = {}
        self._init_simple()
        # menu
        self.menu = {it["key"]: _default_raw(it) for it in menudefs.load(self.model)} if self.real in IDS else {}
        self.dt = {"0": time.strftime("%Y%m%d"), "1": "120000", "2": "+0100"}
        self.wake = 0.0
        self.band_stack = {b[4]: [b[3], "2" if b[3] >= 10_000_000 else "1"] for b in self.p["bands"] if b[4]}

    def _seed_memories(self):
        if self.p["fmax"] > 144_000_000:
            seed = [("001", 145_500_000, "4", 0, 0, 0, "WYWOLAWCZY"), ("002", 145_725_000, "4", 2, 2, 12, "SR3WR"),
                    ("003", 438_775_000, "4", 2, 1, 8, "SR3PO 70")]
        else:
            seed = [("001", 3_710_000, "1", 0, 0, 0, "SP KLUB"), ("002", 29_620_000, "4", 2, 2, 9, "10M RPT"),
                    ("003", 51_510_000, "4", 0, 0, 0, "6M FM")]
        for ch, f, md, sh, ct, cn, tag in seed:
            self.mem[ch] = {"f": f, "md": md, "sh": sh, "ct": ct, "cn": cn, "dcs": 0, "tag": tag, "clar": 0}

    def _init_simple(self):
        S, self.tails = {}, {}
        for it in catalog.for_model(self.real):
            if it["kind"] in ("action",) or not it.get("read"):
                continue
            tail = (it.get("set") or "").split("{v}")[-1].rstrip(";")
            if tail and it["kind"] == "enum":
                self.tails[it["ans"]] = tail                # pola stałe za wartością, np. SS0n0000
            if it["kind"] == "multi":
                S[it["multi"]["prefix"]] = ("".join(str(f[1]).zfill(f[3]) for f in it["multi"]["fields"]), None)
                continue
            if it["id"] in ("lk", "st", "ft", "ft10", "rt", "xt", "cf891", "sc", "vs", "vs8", "nbw", "dcsx", "fs", "fn", "ks", "os", "ct", "cn",
                            "cn991", "dcs", "id", "is891", "sh891", "pr1", "ms10", "ms991", "bpf", "apf", "cof",
                            "apff"):
                continue
            w = it.get("w", 3)
            if it["kind"] == "text":
                S[it["ans"]] = ("", None)
            elif it["kind"] == "enum":
                S[it["ans"]] = (it["opts"][0][0], w)
            elif it["kind"] in ("int",):
                if it.get("fmt") == "ss_level":
                    S[it["ans"]] = ("+00.0", 5)
                else:
                    S[it["ans"]] = (str(it.get("min", 0)).zfill(w), w)
            elif it["kind"] == "toggle":
                S[it["ans"]] = (it["opts"][0], len(it["opts"][0]))
            elif it["kind"] == "ro":
                S[it["ans"]] = ("0".zfill(w), None)
        self.simple = S

    # interfejs zgodny z pyserial
    def reset_input_buffer(self):
        self.out = b""

    @property
    def in_waiting(self):
        with self.lock:
            return len(self.out)

    def read(self, n=1):
        t0 = time.time()
        while time.time() - t0 < self.timeout:
            with self.lock:
                if self.out:
                    r, self.out = self.out[:n], self.out[n:]
                    return r
            time.sleep(0.001)
        return b""

    def panel(self, cmd):
        """Zmiana zrobiona ręcznie na radiu: ustawia wartość i - gdy AI1 - radio samo ją ogłasza."""
        cmd = cmd.rstrip(";")
        with self.lock:
            self._handle(cmd)
            if self.ai:
                q = next((k for k in ("AG0", "RG0", "SQ0", "RL0", "NB0", "NR0", "BC0", "MD0", "GT0", "PA0", "RA0")
                          if cmd.startswith(k)), cmd[:2])
                r = self._handle(q)
                if r and not r.startswith("?"):
                    self.out += r.encode("ascii")

    def close(self):
        pass

    def write(self, data):
        with self.lock:
            self.buf += data
            while b";" in self.buf:
                cmd, self.buf = self.buf.split(b";", 1)
                r = self._handle(cmd.decode("ascii", "replace"))
                if r:
                    self.out += r.encode("ascii")
        return len(data)

    def read_until(self, term=b";"):
        t0 = time.time()
        while time.time() - t0 < self.timeout:
            with self.lock:
                i = self.out.find(term)
                if i >= 0:
                    r, self.out = self.out[:i + 1], self.out[i + 1:]
                    return r
            time.sleep(0.002)
        with self.lock:
            r, self.out = self.out, b""
        return r

    # ------------------------------------------------------------------ logika
    def _mem_str(self, ch, with_tag):
        m = self.mem.get(ch)
        if not m:
            return None
        s = "%s%09d%+05d00%s0%d00%d" % (ch, m["f"], m["clar"], m["md"], m["ct"], m["sh"])
        if with_tag:
            p11 = ("1" if m["tag"].strip() else "0") if self.model == "FT-891" else "0"
            s += p11 + m["tag"].ljust(12)
        return s

    def _apply_mem(self, ch):
        m = self.mem.get(ch)
        if m:
            self.s.update(fa=m["f"], md=m["md"], os=m["sh"], ct=m["ct"], cn=m["cn"], dcs=m["dcs"])

    def _save_vfo(self):
        self.vfo_saved = {k: self.s[k] for k in ("fa", "md", "os", "ct", "cn", "dcs")}

    def _handle(self, c):
        s = self.s
        time.sleep(0.0008)
        # --- zasilanie: PS1 działa dopiero za drugim razem (1-2 s po pierwszym "budzeniu")
        if c.startswith("PS") and len(c) == 3:
            if c[2] == "0":
                self.ai = False
                s["ps"] = 0
                s["tx"] = 0
            elif c[2] == "1":
                if s["ps"]:
                    return None
                now = time.time()
                if self.wake and 0.9 <= now - self.wake <= 2.5:
                    s["ps"] = 1
                    self.wake = 0
                else:
                    self.wake = now
            return None
        if not s["ps"]:
            return None          # wyłączone radio nic nie odpowiada
        if c == "PS":
            return "PS1;"
        if c == "AI":
            return "AI%d;" % self.ai
        if c in ("AI0", "AI1"):
            self.ai = c == "AI1"
            return None
        if c == "ID":
            return "ID%s;" % IDS[self.model]
        if c == "IF":
            return "IF%s%09d%+05d%d%d%s%d%d00%d;" % (self.cur_ch if self.mem_mode else "0" * self.p["cmd"]["mem_digits"], s["fa"], s["clar"],
                                                     s["rt"], s["xt"], s["md"], 1 if self.mem_mode else 0,
                                                     s["ct"], s["os"])
        if c == "FA":
            return "FA%09d;" % s["fa"]
        if c == "FB":
            return "FB%09d;" % s["fb"]
        m = re.fullmatch(r"F([AB])(\d{9})", c)
        if m:
            if int(m.group(2)) > self.p["fmax"]:
                return "?;"
            s["f" + m.group(1).lower()] = int(m.group(2))
            return None
        if c == "MD0":
            return "MD0%s;" % s["md"]
        if c.startswith("MD0") and len(c) == 4:
            if rigs.mode_name(self.p, c[3]) in self.p["modes"]:
                s["md"] = c[3]
            else:
                return "?;"
            return None
        if c == "SM0":
            if s["tx"]:
                return "SM0000;"
            base = 60 + 40 * abs(((time.time() * 0.3) % 2) - 1) + random.randint(-6, 6)
            base -= 30 * (s["ra"] > 0) + (self.p["cmd"]["rf_max"] - s["rg"]) * 60 // self.p["cmd"]["rf_max"]
            return "SM0%03d;" % max(0, min(255, int(base)))
        if c == "TX":
            return "TX%d;" % s["tx"]
        if c in ("TX0", "TX1", "TX2"):
            s["tx"] = int(c[2])
            return None
        m = re.fullmatch(r"RM(\d)", c)
        if m:
            n = m.group(1)
            if n == "8" and not self.p["cmd"]["has_vdd"]:
                return "?;"
            if s["tx"]:
                v = {"5": 150 + s["pc"] // 3, "6": self.swr_raw, "4": 40, "3": 20, "7": 150, "8": 185}.get(n, 0)
            else:
                v = {"8": 190, "7": 10}.get(n, 0)
            return ("RM%s%03d000;" if self.model == "FTDX10" else "RM%s%03d;") % (n, v)
        simple = {"AG0": ("ag", "AG0%03d;"), "RG0": ("rg", "RG0%03d;"), "SQ0": ("sq", "SQ0%03d;"),
                  "MG": ("mg", "MG%03d;"), "PC": ("pc", "PC%03d;"), "KS": ("ks", "KS%03d;"), "RL0": ("rl", "RL0%02d;")}
        if c in simple:
            k, f = simple[c]
            return f % s[k]
        for pre, (k, f) in simple.items():
            if c.startswith(pre) and c[len(pre):].isdigit() and len(c) == len(f % 0) - 1:
                s[k] = int(c[len(pre):])
                return None
        flags = {"NB0": "nb", "NR0": "nr", "BC0": "bc", "VX": "vx", "LK": "lk", "TS": "ts"}
        if self.model != "FT-891":
            flags.update({"RT": "rt", "XT": "xt"})
        if self.model in ("FTDX10", "FT-891"):
            flags["ST"] = "st"
        if self.model == "FTDX10":
            flags["FN"] = "fn"
        if c in flags:
            return "%s%d;" % (c, s[flags[c]])
        for pre, k in flags.items():
            if c.startswith(pre) and len(c) == len(pre) + 1 and c[-1].isdigit():
                s[k] = int(c[-1])
                return None
        if self.model in ("FT-991A", "FT-991"):
            if c == "FT":
                return "FT%d;" % (1 if s["ft"] else 0)
            if c in ("FT2", "FT3"):
                s["ft"] = 1 if c == "FT3" else 0
                return None
        if self.model == "FTDX10":
            if c == "FT":
                return "FT%d;" % s["ft"]
            if c in ("FT2", "FT3"):
                s["ft"] = 1 if c == "FT3" else 0
                return None
        if c == "DA":
            pre = "DA" if "DA" in self.simple else "DA00"
            if pre not in self.simple:
                return "?;"
            return "%s%s;" % (pre, self.simple[pre][0])
        if self.model == "FT-891":
            if c == "CF0":
                return "CF0%d0;" % s["rt"]
            if re.fullmatch(r"CF0[01]0", c):
                s["rt"] = int(c[3])
                return None
        if c == "PR0":
            return "PR0%s;" % s["pr"]
        if c.startswith("PR0") and len(c) == 4:
            s["pr"] = c[3]
            return None
        if c == "PR1":
            return "PR1%s;" % s["pr1"]
        if c.startswith("PR1") and len(c) == 4:
            s["pr1"] = c[3]
            return None
        if c == "BP00":
            return "BP00%03d;" % s["bp"]
        if c.startswith("BP00") and len(c) == 7:
            s["bp"] = int(c[4:])
            return None
        for one, key in (("GT0", "gt"), ("PA0", "pa"), ("RA0", "ra"), ("OS0", "os"), ("CT0", "ct")):
            if c == one:
                return "%s%d;" % (one, s[key])
            if c.startswith(one) and len(c) == 4 and c[3].isdigit():
                if one == "OS0" and s["md"] not in ("4", "B", "A", "F", "E"):
                    return "?;"
                s[key] = int(c[3])
                return None
        # tony
        tone2 = self.p.get("tone2")
        if tone2:
            if c == "CN0":
                return "CN0%02d;" % s["cn"]
            if re.fullmatch(r"CN0\d\d", c):
                s["cn"] = int(c[3:])
                return None
        else:
            if c == "CN00":
                return "CN00%03d;" % s["cn"]
            if re.fullmatch(r"CN00\d{3}", c):
                s["cn"] = int(c[4:])
                return None
            if self.p.get("dcs"):
                if c == "CN01":
                    return "CN01%03d;" % s["dcs"]
                if re.fullmatch(r"CN01\d{3}", c):
                    s["dcs"] = int(c[4:])
                    return None
        if c == "AC":
            return "AC00%d;" % s["ac"]
        if c.startswith("AC00") and len(c) == 5:
            v = int(c[4])
            if v == 2:
                s["ac"] = 2
                threading.Timer(2.0, lambda: s.__setitem__("ac", 1)).start()
            else:
                s["ac"] = v
            return None
        wp = self.p["cmd"]["width_prefix"]
        sp = self.p["cmd"]["shift_prefix"]
        if c == "SH0":
            if self.model == "FT-891":
                return "SH0%d%02d;" % (s["shon"], s["sh"])
            return "%s%02d;" % (wp, s["sh"])
        if self.model == "FT-891" and re.fullmatch(r"SH0[01]\d\d", c):
            s["shon"], s["sh"] = int(c[3]), int(c[4:])
            return None
        if self.model != "FT-891" and c.startswith(wp) and len(c) == len(wp) + 2 and c[len(wp):].isdigit():
            s["sh"] = int(c[len(wp):])
            return None
        if c == "IS0":
            if self.model == "FT-891":
                return "IS0%d%+05d;" % (s["ison"], s["is"])
            return "%s%+05d;" % (sp, s["is"])
        if self.model == "FT-891" and re.fullmatch(r"IS0[01][+-]\d{4}", c):
            s["ison"], s["is"] = int(c[3]), int(c[4:])
            return None
        if self.model != "FT-891" and c.startswith(sp) and re.fullmatch(r"[+-]\d{4}", c[len(sp):]):
            s["is"] = int(c[len(sp):])
            return None
        if c == "CO00":
            return "CO00%04d;" % s["co"]
        if c.startswith("CO00") and len(c) == 8:
            s["co"] = int(c[4:])
            return None
        # --- pamięci
        if c == "MC":
            return "MC%s;" % self.cur_ch
        m = re.fullmatch(r"MC(\w{3})", c)
        if m:
            if m.group(1) not in self.p["channels"]:
                return "?;"
            self.cur_ch = m.group(1)
            if not self.mem_mode:
                self._save_vfo()
            self.mem_mode = True
            self._apply_mem(self.cur_ch)
            return None
        if c == "VM":
            if not self.mem_mode:
                self._save_vfo()
                self.mem_mode = True
                self._apply_mem(self.cur_ch)
            else:
                self.mem_mode = False
                s.update(getattr(self, "vfo_saved", {}))
            return None
        if c == "AM":
            self.mem[self.cur_ch] = {"f": s["fa"], "md": s["md"], "sh": s["os"], "ct": s["ct"], "cn": s["cn"],
                                     "dcs": s["dcs"], "tag": self.mem.get(self.cur_ch, {}).get("tag", ""),
                                     "clar": 0}
            return None
        if c == "MA":
            self._apply_mem(self.cur_ch)
            self.mem_mode = False
            return None
        m = re.fullmatch(r"M([RT])(\w{3})", c)
        if m:
            if m.group(1) == "T" and not self.p["cmd"]["has_mt"]:
                return "?;"
            r = self._mem_str(m.group(2), m.group(1) == "T")
            return ("M%s%s;" % (m.group(1), r)) if r else "?;"
        m = re.fullmatch(r"M([WT])(\w{3})(\d{9})([+-]\d{4})(\d)(\d)(\w)(\d)(\d)00(\d)(?:(\d)(.{0,12}))?", c)
        if m:
            if m.group(1) == "T" and not self.p["cmd"]["has_mt"]:
                return "?;"
            ch = m.group(2)
            if ch not in self.p["channels"]:
                return "?;"
            old = self.mem.get(ch, {"cn": 0, "dcs": 0, "tag": ""})
            self.mem[ch] = {"f": int(m.group(3)), "clar": int(m.group(4)), "md": m.group(7), "ct": int(m.group(9)),
                            "sh": int(m.group(10)), "cn": old.get("cn", 0), "dcs": old.get("dcs", 0),
                            "tag": (m.group(12) or "").rstrip() if m.group(1) == "T" else old.get("tag", "")}
            return None
        # --- menu
        m = re.fullmatch(r"EX(\d{3,6})(.*)", c)
        if m:
            key = m.group(1)
            # rozdzielenie klucza i wartości wg długości kluczy modelu
            klen = {"FTDX10": 6, "FT-891": 4}.get(self.model, 3)
            key, val = (key + m.group(2))[:klen], (key + m.group(2))[klen:]
            if key not in self.menu:
                return "?;"
            if val == "":
                return "EX%s%s;" % (key, self.menu[key])
            it = menudefs.by_key(self.model)[key]
            if it["field"]["t"] == "text":
                self.menu[key] = val.ljust(it["field"]["max"])[:it["field"]["max"]]
            elif len(val) != len(self.menu[key]) and it["field"]["t"] != "text":
                return "?;"
            else:
                self.menu[key] = val
            return None
        # --- zegar
        if c.startswith("DT"):
            if not self.p["cmd"]["has_dt"]:
                return "?;"
            if c in ("DT0", "DT1", "DT2"):
                if c == "DT2" and self.model != "FT-991A" or c == "DT0" and self.real == "FTDX1200":
                    return "?;"
                if c == "DT1" and hasattr(self, "dt_set"):
                    base, t0 = self.dt_set
                    sec = (int(base[:2]) * 3600 + int(base[2:4]) * 60 + int(base[4:6]) + int(time.time() - t0)) % 86400
                    return "DT1%02d%02d%02d;" % (sec // 3600, sec // 60 % 60, sec % 60)
                return "DT%s%s;" % (c[2], self.dt[c[2]])
            self.dt[c[2]] = c[3:]
            if c[2] == "1":
                self.dt_set = (c[3:], time.time())
            return None
        # --- akcje
        if c in ("SV",):
            s["fa"], s["fb"] = s["fb"], s["fa"]
            s["md"], s["mdb"] = s["mdb"], s["md"]
            return None
        if c in ("AB", "VV"):
            s["fb"], s["mdb"] = s["fa"], s["md"]
            return None
        if c == "BA":
            s["fa"] = s["fb"]
            return None
        if c == "RC":
            s["clar"] = 0
            return None
        m = re.fullmatch(r"R([UD])(\d{4})", c)
        if m:
            s["clar"] = max(-9999, min(9999, s["clar"] + int(m.group(2)) * (1 if m.group(1) == "U" else -1)))
            return None
        m = re.fullmatch(r"BS(\d\d)", c)
        if m:
            cur = None
            for b in self.p["bands"]:
                if b[1] <= s["fa"] <= b[2]:
                    cur = b[4]
            if cur in self.band_stack:
                self.band_stack[cur] = [s["fa"], s["md"]]
            if m.group(1) in self.band_stack:
                s["fa"], s["md"] = self.band_stack[m.group(1)]
                return None
            return "?;"
        if c in ("ZI", "ZI0") or c in ("QI", "QR", "QS", "BU0", "BD0", "UP", "DN", "CH0", "CH1", "EK", "EU001",
                                       "ED001", "MB", "BM") or re.fullmatch(r"(KY[1-9A]|KY[01][0-5]|LM0[0-5]|PB0[0-5]|EN[01][1-5])", c):
            if c + ";" != self.p["cmd"]["zi"] and c[:2] == "ZI":
                return "?;"
            return None
        # --- MS, ST, VS, FS, SC, KM, EM i inne proste
        for pre, w in (("MS", 2 if self.model == "FTDX10" else 1), ("VS", 1), ("FS", 1), ("SC", 1)):
            if pre == "VS" and self.model != "FTDX10" or pre == "FS" and self.model == "FTDX10":
                continue
            if c == pre:
                return "%s%s;" % (pre, getattr(self, "_" + pre, "0" * w))
            if c.startswith(pre) and len(c) == len(pre) + w:
                setattr(self, "_" + pre, c[len(pre):])
                return None
        m = re.fullmatch(r"(KM[1-5]|EM[01][1-5])(.*)", c)
        if m:
            if m.group(1).startswith("EM") and self.model != "FTDX10":
                return "?;"
            if m.group(2) == "":
                return "%s%s};" % (m.group(1), getattr(self, "_" + m.group(1), ""))
            setattr(self, "_" + m.group(1), m.group(2).rstrip("}"))
            return None
        for pre in sorted(self.simple, key=len, reverse=True):
            if c == pre:
                return "%s%s;" % (pre, self.simple[pre][0])
            if c.startswith(pre):
                val = c[len(pre):]
                cur, w = self.simple[pre]
                t = self.tails.get(pre)
                if t and val.endswith(t):
                    val = val[:-len(t)]
                if w is None and pre not in ("DA", "DA00", "GP"):
                    return "?;"
                if w is None and len(val) == len(cur) or w and len(val) == w:
                    self.simple[pre] = (val, w)
                    return None
        for pre in ("BP01", "CO01", "CO02", "CO03"):
            if c == pre:
                return "%s%s;" % (pre, getattr(self, "_" + pre, "0001" if pre != "BP01" else "100"))
            if c.startswith(pre) and c[len(pre):].isdigit():
                setattr(self, "_" + pre, c[len(pre):])
                return None
        return "?;"


class SimSerial(_SimCore):
    """Symulator konkretnego modelu. Pilnuje formatów z instrukcji CAT (defs/formats.json): polecenie, którego model nie ma
    albo które ma inną długość niż w instrukcji, dostaje '?;', tak jak w prawdziwym radiu. Polecenia w złym formacie
    zostają w self.rejected, a odrzucone z innych powodów (tryb, zakres) w self.refused, a odpowiedzi o długości innej niż w instrukcji w self.bad_answers – korzystają z tego testy."""

    # ustawienia portu, których „oczekuje” symulowane radio (testy łączenia): None = każde pasuje
    need = None

    def __init__(self, model="FTDX10"):
        super().__init__(model)
        self.cs = set(self.p.get("cmdset") or [])
        self.fd = self.p["cmd"]["fa_digits"]
        self.md_ = self.p["cmd"]["mem_digits"]
        self.fam = self.p.get("family")
        self.fmt = rigs.FORMATS.get(self.real, {})
        self.rejected, self.refused, self.bad_answers = [], [], []
        self.lk = {"LK": 0, "FS": 0}
        self.mem_mode_tone = {}
        if self.md_ == 5:
            self.mem = {ch.zfill(5): v for ch, v in self.mem.items()}
            self.cur_ch = "00001"
        self.s["nl"] = 0

    def _handle(self, c):
        s = self.s
        if not c:
            return None
        if c.startswith("ZZS") and c[3:].isdigit():       # tylko symulator: SWR do sprawdzenia ochrony nadajnika, np. ZZS150;
            self.swr_raw = min(255, int(c[3:]))
            return None
        on = s["ps"]
        if re.match(r"[A-Z]{2}", c) and self.cs and c[:2] not in self.cs:
            self.rejected.append(c)
            return "?;" if on else None
        if on and self.fmt and not (rigs.format_ok(self.real, c, 0) or rigs.format_ok(self.real, c, 1)):
            self.rejected.append(c)
            return "?;"
        cp, v = self.p["caps"], c[3:]
        if len(c) == 4 and (c[:3] == "PA0" and int(v) >= len(cp["ipo"]) or c[:3] == "RA0" and int(v) >= len(cp["att"]) or
                            c[:3] == "CT0" and int(v) > (5 if self.real == "FTX-1" else 4 if self.real == "FT-991A" else 3 if self.p.get("dcs") else 2)):
            self.refused.append(c)
            return "?;"
        r = self._model(c)
        if r == "?;" and c[:2] not in ("SH", "IS", "CO", "MR", "MT", "MC", "EX") and rigs.format_ok(self.real, c, 1) and self.fmt.get(c[:2]):
            n = max(self.fmt[c[:2]][2] or [0])               # odczyt, którego symulator nie odwzorowuje: same zera
            if n > len(c) and not rigs.format_ok(self.real, c, 0):
                return c + "0" * (n - len(c)) + ";"
        if r == "?;":
            self.refused.append(c)
        elif r and self.fmt:
            r = self._pad(c, r)
            if not rigs.format_ok(self.real, r[:-1], 2):
                self.bad_answers.append((c, r))
        return r

    def _pad(self, c, r):
        """Pola stałe na końcu odpowiedzi (np. BY0 -> BY00)."""
        want = [x for x in self.fmt.get(r[:2], [[], [], []])[2] if x > 0]
        if len(want) == 1 and len(r) - 1 < want[0] and r[:2] in ("BY", "RI", "AN", "MS", "RF", "SS", "RM", "PR"):
            r = r[:-1] + "0" * (want[0] - len(r) + 1) + ";"
        return r

    def _model(self, c):
        s, cm = self.s, self.p["cmd"]
        if c == "ID":
            return ("ID%s;" % self.p["ids"][0]) if s["ps"] else None
        if not s["ps"] or c.startswith("PS"):
            return super()._handle(c)
        if self.fd == 8:
            m = re.fullmatch(r"F([AB])(\d{8})", c)
            if m:
                c = "F%s0%s" % (m.group(1), m.group(2))
            r = self._fam2000(c)
            if r is not False:
                return r
        if self.real == "FTX-1":
            r = self._ftx1(c)
            if r is not False:
                return r
        # FT-991/991A/891 w FM odrzucają szerokość, przesunięcie IF i kontur (także ustawianie)
        if self.model in ("FT-991A", "FT-991", "FT-891") and c[:2] in ("SH", "IS", "CO") and s.get("md") in ("4", "B", "A", "E", "F"):
            return "?;"
        if cm["contour_digits"] == 2:
            if c == "CO00":
                return "CO00%02d;" % s["co"]
            if re.fullmatch(r"CO00[-\d]\d", c):
                s["co"] = int(c[4:])
                return None
        if cm["rit"] == "CF710":
            if c == "CF000":
                return "CF000%d%d000;" % (s["rt"], s["xt"])
            m = re.fullmatch(r"CF000([01])([01])000", c)
            if m:
                s["rt"], s["xt"] = int(m.group(1)), int(m.group(2))
                return None
            if c == "CF001":
                return "CF001%+05d;" % s["clar"]
            if re.fullmatch(r"CF001[+-]\d{4}", c):
                s["clar"] = int(c[5:])
                return None
        if cm["lock47"] and c[:2] in ("LK", "FS"):
            if len(c) == 2:
                return "%s%d;" % (c, 4 + self.lk[c])
            v = int(c[2])
            self.lk[c[:2]] = v - 4 if v >= 4 else (self.lk[c[:2]] & 2 | v) if v < 2 else (self.lk[c[:2]] & 1 | (v - 2) << 1)
            return None
        if c == "NB02" and "2" in "".join(o[0] for o in next((x["opts"] for x in catalog.for_model(self.real) if x["id"] == "nbw"), [])):
            s["nb"] = 2
            return None
        if c[:2] == "FN" and len(c) == 3 and c[2] in "012":
            s["fn"] = int(c[2])
            return None
        if self.p.get("mem") == "mw_tag":
            m = re.fullmatch(r"MT(\w{3})", c)
            if m:
                mm = self.mem.get(m.group(1))
                return ("MT%s%d%s;" % (m.group(1), 1 if mm["tag"].strip() else 0, mm["tag"].ljust(12))) if mm else "?;"
            m = re.fullmatch(r"MT(\w{3})([01])(.{0,12})", c)
            if m:
                if m.group(1) not in self.mem:
                    return "?;"
                self.mem[m.group(1)]["tag"] = m.group(3).rstrip()
                return None
        if self.p.get("mem") == "mw8":
            r = self._mw8(c)
            if r is not False:
                return r
        r = super()._handle(c)
        if r and self.fd == 8:
            m = re.fullmatch(r"(F[AB])(\d{9});", r)
            if m:
                r = "%s%s;" % (m.group(1), m.group(2)[1:])
            elif r.startswith("IF"):
                r = r[:5] + r[6:]
        return r

    def _fam2000(self, c):
        """Formaty FT-2000, FT-950, FTDX1200/3000/5000/9000 i FT-450, gdy różnią się od FT-991A."""
        s, cm = self.s, self.p["cmd"]
        if c[:2] == "PR" and cm["proc_read"] == "PR;":
            if c == "PR":
                return "PR%s;" % s["pr"]
            s["pr"] = c[2]
            return None
        if cm["atu_set"] == "AC%d;" and c[:2] == "AC":
            if c == "AC":
                return "AC%d;" % s["ac"]
            s["ac"] = 1 if c[2] == "2" else int(c[2])
            return None
        if cm["notch_read"] == "BP0;" and c[:2] == "BP":
            if c == "BP0":
                return "BP0%03d;" % s["bp"]
            if int(c[3:]) > 300:
                return "?;"
            s["bp"] = int(c[3:])
            return None
        if c[:2] == "FT":
            if c == "FT":
                return "FT%d;" % s["ft"]
            if cm["split_on"]:                      # FT-450, FTDX9000: FT0/FT1
                if c[2] not in "01":
                    return "?;"
                s["ft"] = int(c[2])
            else:                                   # FT0 i FT1 przełączają naprzemiennie
                s["ft"] = {"0": 1 - s["ft"], "1": 1 - s["ft"], "2": 0, "3": 1}.get(c[2], s["ft"])
            return None
        if c == "VV":
            s["fb"], s["mdb"] = s["fa"], s["md"]
            return None
        if c == "VS":
            return "VS%s;" % getattr(self, "_VS", "0")
        if c[:2] == "VS":
            self._VS = c[2]
            return None
        if c[:3] == "GT0" and len(c) == 4 and c[3] not in cm["agc"].values():
            return "?;"
        if c[:3] in ("KY1", "KY2") and self.real.startswith("FT-450") or re.fullmatch(r"PB\d", c) and self.real[:6] in ("FT-450", "FTDX90"):
            return None if c[:2] == "PB" else "?;"
        if c[:2] == "MX":
            if c == "MX":
                return "MX%d;" % (s["tx"] == 1)
            s["tx"] = int(c[2])
            return None
        return False

    def _ftx1(self, c):
        s = self.s
        two = {"NL0": ("nl", 3, 10), "RL0": ("rl", 2, 10)}.get(c[:3])
        if two:
            k, w, mx = two
            if len(c) == 3:
                return "%s%0*d;" % (c, w, s[k])
            if int(c[3:]) > mx:
                return "?;"
            s[k] = int(c[3:])
            return None
        if c == "PC":
            return "PC2%03d;" % s["pc"]
        if c[:2] == "PC":
            if c[2] != "2" or not 1 <= int(c[3:]) <= 100:
                return "?;"
            s["pc"] = int(c[3:])
            return None
        if re.fullmatch(r"PA[12]\d?", c):
            k = "pa" + c[2]
            if len(c) == 3:
                return "%s%d;" % (c, s.get(k, 0))
            if c[3] not in "01":
                return "?;"
            s[k] = int(c[3])
            return None
        if c == "RA02" or c == "RA03":
            return "?;"
        if c in ("SC", "SC0"):
            return "SC0%s;" % getattr(self, "_SCX", "0")
        if c[:3] == "SC0":
            self._SCX = c[3]
            return None
        if c in ("FT", "FT0", "FT1"):
            if c == "FT":
                return "FT%d;" % s["ft"]
            s["ft"] = int(c[2])
            return None
        if c[:3] == "CT0" and len(c) == 4:
            if c[3] not in "012345":
                return "?;"
            s["ct"] = int(c[3])
            return None
        if c in ("AC001", "AC000", "AC003"):
            s["ac"] = {"1": 1, "0": 0, "3": 3}[c[4]]
            if c[4] == "3":
                threading.Timer(1.0, lambda: s.__setitem__("ac", 0)).start()
            return None
        if c in ("MC", "MC0"):
            return "MC0%s;" % self.cur_ch
        if re.fullmatch(r"MC0\d{5}", c):
            if c[3:] not in self.mem:
                return "?;"
            self.cur_ch = c[3:]
            if not self.mem_mode:
                self._save_vfo()
            self.mem_mode = True
            self._apply_mem(self.cur_ch)
            # CT w radiu ma 1 = ENC, 2 = TSQ, a w pamięci odwrotnie
            s["ct"] = {1: 2, 2: 1}.get(s["ct"], s["ct"])
            return None
        if c == "VM000":
            if self.mem_mode:
                self.mem_mode = False
                s.update(getattr(self, "vfo_saved", {}))
            return None
        if c == "VM0":
            return "VM0%s;" % ("11" if self.mem_mode else "00")
        m = re.fullmatch(r"M([RT])(\d{5})", c)
        if m:
            mm = self.mem.get(m.group(2))
            if not mm:
                return "?;"
            if m.group(1) == "T":
                return "MT%s%s;" % (m.group(2), mm["tag"].ljust(12))
            return "MR%s%09d%+05d00%s1%d00%d;" % (m.group(2), mm["f"], mm["clar"], mm["md"], mm["ct"], mm["sh"])
        if c in ("ZI0", "ZI1") or re.fullmatch(r"KY[01][0-5]", c):
            return None
        return False

    def _mw8(self, c):
        """Pamięci FT-2000/FTDX3000/5000/9000/950/1200/450: MR/MW z częstotliwością 8 cyfr i tonem w poleceniu."""
        cm = self.p["cmd"]
        m = re.fullmatch(r"MR(\d{3})", c)
        if m:
            mm = self.mem.get(m.group(1))
            if not mm:
                return "?;"
            return "MR%s%08d%+05d00%s0%d%02d%d;" % (m.group(1), mm["f"], mm["clar"], mm["md"], mm["ct"],
                                                    mm["cn"] if cm["mem_tone_read"] else 0, mm["sh"])
        m = re.fullmatch(r"MW(\d{3})(\d{8})([+-]\d{4})(\d)(\d)(\w)(\d)(\d)(\d{2})(\d)", c)
        if m:
            ch = m.group(1)
            if ch not in self.p["channels"] or not cm["mem_tone"] and m.group(9) != "00":
                return "?;"
            self.mem[ch] = {"f": int(m.group(2)), "clar": int(m.group(3)), "md": m.group(6), "ct": int(m.group(8)),
                            "cn": int(m.group(9)), "sh": int(m.group(10)), "dcs": 0, "tag": ""}
            return None
        if re.fullmatch(r"M[RW].*", c):
            return "?;"
        return False
