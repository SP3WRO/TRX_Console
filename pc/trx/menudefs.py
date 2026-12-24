"""Definicje menu EX dla każdego modelu (z instrukcji CAT Yaesu) i ich zamiana na pola edytora.

Pole ma typ:
  enum   - lista {kod: opis}
  int    - liczba min..max (krok), zapis na N cyfrach, opcjonalna skala wyświetlania
  signed - liczba ze znakiem (+05 / -05), N cyfr łącznie ze znakiem
  text   - tekst (np. MY CALL)
  tz     - strefa czasowa ±hhmm co 30 minut
  ro     - tylko odczyt
"""
import json
import os
import re

DEFS = os.path.join(os.path.dirname(os.path.abspath(__file__)), "defs")
CTCSS = [67.0, 69.3, 71.9, 74.4, 77.0, 79.7, 82.5, 85.4, 88.5, 91.5, 94.8, 97.4, 100.0, 103.5, 107.2, 110.9, 114.8,
         118.8, 123.0, 127.3, 131.8, 136.5, 141.3, 146.2, 151.4, 156.7, 159.8, 162.2, 165.5, 167.9, 171.3, 173.8,
         177.3, 179.9, 183.5, 186.2, 189.9, 192.8, 196.6, 199.5, 203.5, 206.5, 210.7, 218.1, 225.7, 229.1, 233.6,
         241.8, 250.3, 254.1]
DCS = [23, 25, 26, 31, 32, 36, 43, 47, 51, 53, 54, 65, 71, 72, 73, 74, 114, 115, 116, 122, 125, 131, 132, 134, 143,
       145, 152, 155, 156, 162, 165, 172, 174, 205, 212, 223, 225, 226, 243, 244, 245, 246, 251, 252, 255, 261, 263,
       265, 266, 271, 274, 306, 311, 315, 325, 331, 332, 343, 346, 351, 356, 364, 365, 371, 411, 412, 413, 423, 431,
       432, 445, 446, 452, 454, 455, 462, 464, 465, 466, 503, 506, 516, 523, 526, 532, 546, 565, 606, 612, 624, 627,
       631, 632, 654, 662, 664, 703, 712, 723, 731, 732, 734, 743, 754]

GROUPS_991A = [(1, "AGC"), (4, "DISPLAY"), (10, "DVS"), (12, "KEYER"), (23, "GENERAL"), (41, "MODE AM"),
               (50, "MODE CW"), (62, "MODE DATA"), (74, "MODE FM / C4FM"), (92, "MODE RTTY"), (102, "MODE SSB"),
               (111, "RX DSP"), (115, "SCOPE"), (119, "TX AUDIO"), (137, "TX GENERAL"), (150, "WIRES-X")]
GROUPS_991 = [(1, "AGC"), (4, "DISPLAY"), (10, "DVS"), (12, "KEYER"), (23, "GENERAL"), (41, "MODE AM"),
              (50, "MODE CW"), (62, "MODE DATA"), (74, "MODE FM / C4FM"), (94, "MODE RTTY"), (104, "MODE SSB"),
              (113, "RX DSP"), (117, "SCOPE"), (121, "TX AUDIO"), (139, "TX GENERAL")]
GROUPS_891 = {"01": "AGC", "02": "DISPLAY", "03": "DVS", "04": "KEYER", "05": "GENERAL", "06": "MODE AM",
              "07": "MODE CW", "08": "MODE DATA", "09": "MODE FM", "10": "MODE RTTY", "11": "MODE SSB",
              "12": "RX DSP", "13": "SCOPE", "14": "TUNING", "15": "TX AUDIO", "16": "TX GENERAL",
              "17": "RESET", "18": "VERSION"}

# Pozycje menu ważne dla innych części programu (przesunięcie przemienników, znak, strefa)
SPECIAL = {
    "FTDX10": {"my_call": "040101", "rpt_28": "010317", "rpt_50": "010318"},
    "FT-991A": {"tz": "027", "rpt_28": "080", "rpt_50": "081", "rpt_144": "082", "rpt_430": "083"},
    "FT-991": {"tz": "027", "rpt_28": "080", "rpt_50": "081", "rpt_144": "082", "rpt_430": "083"},
    "FT-891": {"rpt_28": "0904", "rpt_50": "0905"},
}


def _num(s):
    return float(s.replace("–", "-").replace("+", ""))


def _expand_range(c1, l1, c2, l2, width):
    """'01: 100 Hz ~ 19: 1000 Hz' -> lista kod/opis co krok."""
    a, b = int(c1), int(c2)
    m1 = re.search(r"-?\d+(?:\.\d+)?", l1)
    m2 = re.search(r"-?\d+(?:\.\d+)?", l2)
    out = []
    for c in range(a, b + 1):
        if m1 and m2 and b > a:
            v = float(m1.group()) + (float(m2.group()) - float(m1.group())) * (c - a) / (b - a)
            txt = ("%g" % round(v, 2))
            lab = l2[:m2.start()] + txt + l2[m2.end():]
        else:
            lab = str(c)
        out.append((str(c).zfill(width), lab.strip()))
    return out


def compile_spec(spec, digits, name=""):
    s = (spec or "").replace("–", "–").strip()
    if digits == 0 or s.startswith("---") or s == "-":
        return {"t": "ro"}
    if s == "TEXT" or s.startswith("Up to"):
        return {"t": "text", "max": digits}
    if s == "TZ":
        return {"t": "tz", "digits": digits}
    if s == "MICGAIN":
        return {"t": "int", "min": 0, "max": 100, "digits": 4, "extra": {"1000": "MCVR"}}
    if s == "TONE2":
        return {"t": "enum", "digits": 2, "opts": [["%02d" % i, "%.1f Hz" % f] for i, f in enumerate(CTCSS)]}
    # ---- lista "kod: opis"
    pairs = re.findall(r"(?:^|\s)([0-9A-F]{1,2}|\d{3,4})\s?:\s?(.*?)(?=\s+(?:[0-9A-F]{1,2}|\d{3,4})\s?:\s|$)", s)
    if pairs and not re.match(r"^([–\-+]?\d+(\.\d+)?\s*(~|-\s)|OFF\s*/)", s):
        opts = []
        i = 0
        while i < len(pairs):
            code, lab = pairs[i]
            lab = re.sub(r"\(\d+ ?Hz steps\)|\(\d+Hz steps\)", "", lab).strip()
            if lab.endswith("~") and i + 1 < len(pairs):
                c2, l2 = pairs[i + 1]
                l2 = re.sub(r"\(.*?steps\)", "", l2).strip()
                opts.extend(_expand_range(code, lab[:-1].strip(), c2, l2, len(code)))
                i += 2
                continue
            opts.append((code, lab))
            i += 1
        w = max(len(c) for c, _ in opts)
        if digits and digits > w:
            opts = [(c.zfill(digits), l) for c, l in opts]
        return {"t": "enum", "digits": digits, "opts": [list(o) for o in opts]}
    # ---- liczba ze znakiem
    if "–" in s or re.search(r"(^|\s)[+\-]\d", s) and "+" in s:
        par = re.search(r"\(P\d\s*=\s*([^)]*)\)", s)
        src = par.group(1) if par else s.split("(")[0]
        nums = [int(_num(x)) for x in re.findall(r"[–\-+]?\d+", src)]
        lo, hi = min(nums), max(nums)
        step = 1
        ms = re.search(r"(\d+)\s*Hz steps", s)
        if ms:
            step = int(ms.group(1))
        return {"t": "signed", "min": lo, "max": hi, "digits": digits, "step": step}
    # ---- zwykła liczba
    m = re.search(r"\(P\d\s*=\s*(\d+)\s*[~-]\s*(\d+)", s)
    if m:
        lo, hi = int(m.group(1)), int(m.group(2))
    else:
        nums = re.findall(r"\d+(?:\.\d+)?", s.split("(")[0])
        if not nums:
            return {"t": "raw", "digits": digits}
        lo, hi = int(float(nums[0])), int(float(nums[-1]))
    f = {"t": "int", "min": lo, "max": hi, "digits": digits}
    ms = re.search(r"(\d+)\s*(msec|kHz|Hz)\s*/\s*step|(\d+)\s*msec/step|(\d+) Hz steps", s)
    if ms:
        f["step"] = int(next(g for g in ms.groups() if g and g.isdigit()))
    mu = re.search(r"\b(msec|sec|min|kHz|Hz|W)\b", s.split("(")[0])
    if mu:
        f["unit"] = mu.group(1)
    if re.match(r"2\.5\s*~\s*4\.5", s):
        f["scale"] = 0.1
    if "OFF" in s and lo == 0:
        f["zero"] = "OFF"
    return f


def group_of(model, key, item):
    if item.get("group"):
        return item["group"]
    if model == "FT-891":
        return GROUPS_891.get(key[:2], "")
    g = GROUPS_991A if model == "FT-991A" else GROUPS_991
    k = int(key)
    name = ""
    for start, n in g:
        if k >= start:
            name = n
    return name


_cache = {}


def load(model):
    if not os.path.exists(os.path.join(DEFS, "menu_%s.json" % model)):
        return []
    return _load(model)


def _load(model):
    if model in _cache:
        return _cache[model]
    with open(os.path.join(DEFS, "menu_%s.json" % model), encoding="utf8") as f:
        raw = json.load(f)
    out = []
    for it in raw:
        fld = {"t": "ro"} if it.get("ro") else compile_spec(it["spec"], it["digits"], it["name"])
        if it.get("action"):
            fld = {"t": "action"}
        out.append({"key": it["key"], "name": it["name"], "group": group_of(model, it["key"], it),
                    "spec": it["spec"], "digits": it["digits"], "field": fld})
    _cache[model] = out
    return out


def by_key(model):
    return {m["key"]: m for m in load(model)}


def encode(item, value):
    """Wartość z edytora -> parametr EX (dokładnie tyle cyfr, ile wymaga radio)."""
    f = item["field"]
    t = f["t"]
    d = item["digits"]
    if t in ("ro", "action"):
        raise ValueError("Pozycja tylko do odczytu")
    if t == "text":
        v = str(value).upper()[:f["max"]]
        if not re.fullmatch(r"[A-Z0-9/ \-.]*", v):
            raise ValueError("Dozwolone znaki: A-Z 0-9 / - . spacja")
        return v.ljust(f["max"])
    if t == "enum":
        codes = [c for c, _ in f["opts"]]
        v = str(value)
        if v not in codes:
            raise ValueError("Wartość spoza listy")
        return v.zfill(d) if d else v
    if t == "tz":
        mins = int(value)
        if mins % 30 or not -720 <= mins <= 840:
            raise ValueError("Strefa co 30 minut, od -12:00 do +14:00")
        sign = "+" if mins >= 0 else "-"
        mins = abs(mins)
        return "%s%02d%02d" % (sign, mins // 60, mins % 60)
    if t == "signed":
        v = int(value)
        if not f["min"] <= v <= f["max"]:
            raise ValueError("Zakres %d..%d" % (f["min"], f["max"]))
        return ("+" if v >= 0 else "-") + str(abs(v)).zfill(d - 1)
    if t == "int":
        v = int(value)
        if f.get("extra") and str(v) in f["extra"]:
            return str(v).zfill(d)
        if not f["min"] <= v <= f["max"]:
            raise ValueError("Zakres %d..%d" % (f["min"], f["max"]))
        return str(v).zfill(d)
    return str(value)


def decode(item, raw):
    """Parametr z odpowiedzi EX -> wartość edytora."""
    f = item["field"]
    t = f["t"]
    r = raw.strip() if t != "text" else raw
    try:
        if t == "text":
            return raw.rstrip()
        if t == "enum":
            d = item["digits"]
            return r.zfill(d) if d else r
        if t == "tz":
            sign = -1 if r.startswith("-") else 1
            r = r.lstrip("+-")
            return sign * (int(r[:2]) * 60 + int(r[2:4]))
        if t in ("signed", "int"):
            return int(r.replace("+", ""))
    except (ValueError, IndexError):
        pass
    return r
