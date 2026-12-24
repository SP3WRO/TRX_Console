"""Przemienniki: pobieranie z przemienniki.net, import pliku, filtr pasma/odległości, zamiana na kanały.

Obsługiwane formaty (rozpoznawane automatycznie):
  * RXF (XML) – natywny eksport przemienniki.net (rxf.xml),
  * CHIRP CSV (chirp.csv z przemienniki.net albo z programu CHIRP),
  * GPX i KML (przemienniki.gpx / .kml) – częstotliwości odczytywane z opisu punktu,
  * JSON (rpts.json) – lista obiektów.
Parser jest tolerancyjny na nazwy pól (polskie i angielskie), bo układ eksportu może się zmieniać.

Każdy przemiennik: call, out_hz (na czym słuchamy = nadaje przemiennik), in_hz (na czym nadajemy),
shift (0 simpleks, 1 plus, 2 minus), offset_hz, ctcss (ton dostępu), mode, locator, lat, lon, qth, status.
"""
import csv
import io
import json
import math
import os
import re
import time
import urllib.error
import urllib.request
import xml.etree.ElementTree as ET

from .settings import data_dir
from .menudefs import CTCSS


class RepeaterError(Exception):
    pass


CACHE = lambda: os.path.join(data_dir(), "przemienniki_cache.bin")
CACHE_META = lambda: os.path.join(data_dir(), "przemienniki_cache.json")


# ------------------------------------------------------------------ lokator / odległość
def locator_to_latlon(loc):
    loc = (loc or "").strip().upper()
    if not re.fullmatch(r"[A-R]{2}\d{2}([A-X]{2})?(\d{2})?", loc):
        return None
    lon = (ord(loc[0]) - 65) * 20 - 180
    lat = (ord(loc[1]) - 65) * 10 - 90
    lon += int(loc[2]) * 2
    lat += int(loc[3])
    if len(loc) >= 6:
        lon += (ord(loc[4]) - 65) * (2 / 24)
        lat += (ord(loc[5]) - 65) * (1 / 24)
        if len(loc) >= 8:
            lon += int(loc[6]) * (2 / 240) + 1 / 240
            lat += int(loc[7]) * (1 / 240) + 0.5 / 240
        else:
            lon += 1 / 24
            lat += 0.5 / 24
    else:
        lon += 1
        lat += 0.5
    return lat, lon


def distance_km(a, b):
    (la1, lo1), (la2, lo2) = a, b
    r = 6371.0
    p1, p2 = math.radians(la1), math.radians(la2)
    dp, dl = p2 - p1, math.radians(lo2 - lo1)
    h = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 2 * r * math.asin(min(1.0, math.sqrt(h)))


# ------------------------------------------------------------------ pobieranie
def download(url, timeout=25):
    url = url.replace("https://beta.repeater.info/export/", "https://przemienniki.net/export/")
    req = urllib.request.Request(url, headers={"User-Agent": "TRX-Console/2.0 (+repeater import)"})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            data = r.read()
    except urllib.error.HTTPError as e:
        if e.code in (401, 403):
            raise RepeaterError("Serwer %s odmówił dostępu (HTTP %d – eksport wymaga zalogowania). Pobierz plik "
                                "ręcznie ze strony przemienniki.net → Eksport danych (najlepiej RXF albo CHIRP) i "
                                "wczytaj go przyciskiem „Wczytaj plik”." % (url.split("/")[2], e.code))
        raise RepeaterError("Błąd pobierania (HTTP %d)" % e.code)
    except (urllib.error.URLError, OSError) as e:
        raise RepeaterError("Nie udało się pobrać listy: %s" % getattr(e, "reason", e))
    if data[:15].lstrip().lower().startswith((b"<!doctype html", b"<html")):
        raise RepeaterError("Serwer zwrócił stronę WWW zamiast pliku – sprawdź adres w ustawieniach "
                            "albo wczytaj plik ręcznie.")
    try:
        with open(CACHE(), "wb") as f:
            f.write(data)
        with open(CACHE_META(), "w", encoding="utf8") as f:
            json.dump({"url": url, "time": time.time(), "size": len(data)}, f)
    except OSError:
        pass
    return data


def cached():
    try:
        with open(CACHE(), "rb") as f:
            data = f.read()
        with open(CACHE_META(), encoding="utf8") as f:
            meta = json.load(f)
        return data, meta
    except (OSError, ValueError):
        return None, None


def save_cache(data, name):
    try:
        with open(CACHE(), "wb") as f:
            f.write(data)
        with open(CACHE_META(), "w", encoding="utf8") as f:
            json.dump({"url": "plik: " + name, "time": time.time(), "size": len(data)}, f)
    except OSError:
        pass


# ------------------------------------------------------------------ parsowanie
def _num(s):
    try:
        return float(str(s).replace(",", ".").strip())
    except (TypeError, ValueError):
        return None


def _mhz_to_hz(v):
    f = _num(v)
    if f is None or f <= 0:
        return None
    if f < 3000:          # MHz
        return int(round(f * 1e6))
    if f < 3e6:           # kHz
        return int(round(f * 1e3))
    return int(round(f))  # Hz


def _finish(r):
    """Uzupełnij shift/offset/in/out i znormalizuj pola."""
    out, inn = r.get("out_hz"), r.get("in_hz")
    if out and inn:
        if abs(out - inn) < 1000:
            r["shift"], r["offset_hz"] = 0, 0
        else:
            r["shift"] = 2 if inn < out else 1
            r["offset_hz"] = abs(out - inn)
    elif out:
        r.setdefault("shift", 0)
        r.setdefault("offset_hz", 0)
        off = r.get("offset_hz") or 0
        r["in_hz"] = out - off if r["shift"] == 2 else out + off if r["shift"] == 1 else out
    else:
        return None
    t = r.get("ctcss")
    r["ctcss"] = None
    if t:
        t = _num(t)
        r["ctcss"] = t if t and 60 <= t <= 260 else None
    if r.get("lat") is None and str(r.get("locator") or "").strip():
        ll = locator_to_latlon(r["locator"])
        if ll:
            r["lat"], r["lon"] = ll
    r["call"] = (r.get("call") or "").strip().upper()[:16]
    r["mode"] = (r.get("mode") or "FM").upper()
    return r


TAGS = {
    "call": ("qra", "call", "callsign", "znak", "name", "nazwa"),
    "locator": ("locator", "qth_locator", "lokator", "loc", "qthloc"),
    "qth": ("location", "qth", "miejscowosc", "city", "place", "lokalizacja"),
    "lat": ("latitude", "lat", "szerokosc"),
    "lon": ("longitude", "lon", "lng", "dlugosc"),
    "mode": ("mode", "tryb", "modulation", "emisja"),
    "status": ("status", "stan"),
    "country": ("country", "kraj"),
    "band": ("band", "pasmo"),
}


def _lname(tag):
    return tag.split("}")[-1].lower()


def parse_rxf(root):
    out = []
    for el in root.iter():
        if _lname(el.tag) not in ("repeater", "przemiennik", "rpt", "station"):
            continue
        r = {}
        for k, v in el.attrib.items():
            lk = k.lower()
            for key, names in TAGS.items():
                if lk in names:
                    r[key] = v
        for ch in el.iter():
            if ch is el:
                continue
            t = _lname(ch.tag)
            txt = (ch.text or "").strip()
            typ = (ch.attrib.get("type") or ch.attrib.get("typ") or "").lower()
            if t in ("qrg", "freq", "frequency", "czestotliwosc"):
                hz = _mhz_to_hz(txt)
                if not hz:
                    continue
                # w eksporcie przemienniki.net "tx" = nadawanie przemiennika (tego słuchamy)
                if typ in ("tx", "out", "output", "downlink"):
                    r["out_hz"] = hz
                elif typ in ("rx", "in", "input", "uplink"):
                    r["in_hz"] = hz
                else:
                    r.setdefault("out_hz", hz)
            elif t in ("tx", "output", "qrg_tx", "freq_tx"):
                r["out_hz"] = _mhz_to_hz(txt) or r.get("out_hz")
            elif t in ("rx", "input", "qrg_rx", "freq_rx"):
                r["in_hz"] = _mhz_to_hz(txt) or r.get("in_hz")
            elif t in ("ctcss", "tone", "ton", "pl", "subtone"):
                if txt and (typ in ("", "rx", "in", "input", "tx") and not r.get("ctcss") or typ in ("rx", "in", "input")):
                    r["ctcss"] = txt
            elif t in ("shift", "offset", "przesuniecie"):
                v = _num(txt)
                if v is not None:
                    r["offset_hz"] = abs(_mhz_to_hz(abs(v)) or 0) if abs(v) > 0 else 0
                    r["shift"] = 2 if v < 0 else 1 if v > 0 else 0
            else:
                for key, names in TAGS.items():
                    if t in names and txt and key not in r:
                        r[key] = txt
        if "lat" in r:
            r["lat"] = _num(r["lat"])
        if "lon" in r:
            r["lon"] = _num(r["lon"])
        if not r.get("lat") and not r.get("lon"):      # 0,0 = brak współrzędnych -> z lokatora
            r.pop("lat", None)
            r.pop("lon", None)
        f = _finish(r)
        if f:
            out.append(f)
    return out


LOC_RE = re.compile(r"\b([A-R]{2}\d{2}[A-X]{2})\b", re.I)


def parse_chirp(text):
    out = []
    rd = csv.DictReader(io.StringIO(text))
    for row in rd:
        row = {(k or "").strip(): (v or "").strip() for k, v in row.items()}
        hz = _mhz_to_hz(row.get("Frequency"))
        if not hz:
            continue
        dup = row.get("Duplex", "")
        off = _mhz_to_hz(row.get("Offset")) or 0
        r = {"call": row.get("Name", ""), "out_hz": hz, "mode": row.get("Mode", "FM"),
             "shift": {"+": 1, "-": 2}.get(dup, 0), "offset_hz": off if dup in ("+", "-") else 0,
             "qth": row.get("Comment", "")}
        if dup == "split" and off:
            r["in_hz"] = off
            r.pop("shift")
            r.pop("offset_hz")
        if row.get("Tone") in ("Tone", "TSQL"):
            r["ctcss"] = row.get("rToneFreq") or row.get("cToneFreq")
        m = LOC_RE.search(row.get("Comment", ""))
        if m:
            r["locator"] = m.group(1).upper()
        f = _finish(r)
        if f:
            out.append(f)
    return out


FREQ_RE = re.compile(r"(?<![\d.])(\d{2,3}[.,]\d{3,5})(?![\d])")
TONE_RE = re.compile(r"(?:CTCSS|TONE|T|PL)?\s*(\d{2,3}[.,]\d)\s*Hz", re.I)


def _from_desc(name, desc, lat, lon):
    fr = [_mhz_to_hz(x) for x in FREQ_RE.findall(desc or "")]
    fr = [f for f in fr if f and 25e6 < f < 1.4e9]
    if not fr:
        return None
    r = {"call": name, "out_hz": fr[0], "lat": lat, "lon": lon}
    if len(fr) > 1 and abs(fr[1] - fr[0]) < 20e6:
        r["in_hz"] = fr[1]
    t = TONE_RE.search(desc or "")
    if t:
        r["ctcss"] = t.group(1).replace(",", ".")
    m = LOC_RE.search(desc or "")
    if m:
        r["locator"] = m.group(1).upper()
    return _finish(r)


def parse_gpx_kml(root):
    out = []
    for el in root.iter():
        t = _lname(el.tag)
        if t == "wpt":
            name = desc = ""
            for ch in el:
                n = _lname(ch.tag)
                if n == "name":
                    name = ch.text or ""
                elif n in ("desc", "cmt"):
                    desc += " " + (ch.text or "")
            r = _from_desc(name, desc, _num(el.attrib.get("lat")), _num(el.attrib.get("lon")))
            if r:
                out.append(r)
        elif t == "placemark":
            name = desc = coords = ""
            for ch in el.iter():
                n = _lname(ch.tag)
                if n == "name" and not name:
                    name = ch.text or ""
                elif n == "description":
                    desc += " " + re.sub(r"<[^>]+>", " ", ch.text or "")
                elif n == "coordinates":
                    coords = (ch.text or "").strip()
            lat = lon = None
            if coords:
                parts = coords.split(",")
                if len(parts) >= 2:
                    lon, lat = _num(parts[0]), _num(parts[1])
            r = _from_desc(name, desc, lat, lon)
            if r:
                out.append(r)
    return out


def parse_json(obj):
    items = obj if isinstance(obj, list) else next((v for v in obj.values() if isinstance(v, list)), []) \
        if isinstance(obj, dict) else []
    out = []
    for it in items:
        if not isinstance(it, dict):
            continue
        low = {k.lower(): v for k, v in it.items()}
        r = {}
        for key, names in TAGS.items():
            for n in names:
                if n in low and low[n] not in (None, ""):
                    r[key] = low[n]
                    break
        for n in ("tx", "qrg_tx", "freq_tx", "output", "downlink", "qrg", "freq"):
            if n in low:
                r["out_hz"] = _mhz_to_hz(low[n])
                break
        for n in ("rx", "qrg_rx", "freq_rx", "input", "uplink"):
            if n in low:
                r["in_hz"] = _mhz_to_hz(low[n])
                break
        if low.get("mode_txt"):
            r["mode"] = str(low["mode_txt"]).replace("-", "").replace("DMR", "MOTOTRBO")
        if low.get("lng") and not low.get("longitude"):
            r["lon"] = low["lng"]
        for n in ("ctcss_rx", "ctcss", "ctcss_tx", "tone", "pl"):
            if low.get(n):
                r["ctcss"] = low[n]
                break
        r["lat"], r["lon"] = _num(r.get("lat")), _num(r.get("lon"))
        f = _finish(r)
        if f:
            out.append(f)
    return out


def parse(data, name=""):
    """Rozpoznaj format i zwróć listę przemienników."""
    if isinstance(data, str):
        data = data.encode("utf-8")
    head = data[:400].lstrip().lower()
    text = None
    for enc in ("utf-8-sig", "cp1250", "latin-1"):
        try:
            text = data.decode(enc)
            break
        except UnicodeDecodeError:
            continue
    if head.startswith(b"<"):
        try:
            root = ET.fromstring(data)
        except ET.ParseError as e:
            raise RepeaterError("Uszkodzony plik XML: %s" % e)
        tag = _lname(root.tag)
        res = parse_gpx_kml(root) if tag in ("gpx", "kml") else parse_rxf(root)
        if not res and tag not in ("gpx", "kml"):
            res = parse_gpx_kml(root)
    elif head.startswith((b"[", b"{")):
        try:
            res = parse_json(json.loads(text))
        except ValueError as e:
            raise RepeaterError("Uszkodzony plik JSON: %s" % e)
    elif "Frequency" in (text or "")[:500] and "Location" in (text or "")[:500]:
        res = parse_chirp(text)
    else:
        raise RepeaterError("Nieznany format pliku %s – obsługiwane: RXF (XML), CHIRP CSV, GPX, KML, JSON." % name)
    if not res:
        raise RepeaterError("W pliku nie znaleziono przemienników (format: %s)." % (name or "?"))
    return res


# ------------------------------------------------------------------ filtr i kanały
def filter_list(reps, bands, center=None, max_km=None, only_working=True, modes=("FM",), query=""):
    """bands: lista (nazwa, lo, hi). Zwraca listę z polem dist_km i band, posortowaną po odległości."""
    q = (query or "").strip().upper()
    out = []
    for r in reps:
        b = next((n for n, lo, hi in bands if lo <= r["out_hz"] <= hi), None)
        if not b:
            continue
        m = r.get("mode", "FM")
        if modes and not any(m == x or (x == "FM" and m in ("FM-N", "NFM")) for x in modes):
            continue
        st = str(r.get("status", "")).strip().upper()
        if only_working and st and st not in ("WORKING", "ON", "CZYNNY", "1", "ACTIVE"):
            continue
        d = None
        if center and r.get("lat") is not None and r.get("lon") is not None:
            d = distance_km(center, (r["lat"], r["lon"]))
            if max_km and d > max_km:
                continue
        elif center and max_km:
            continue
        if q and q not in r["call"] and q not in str(r.get("qth", "")).upper():
            continue
        x = dict(r, band=b, dist_km=round(d, 1) if d is not None else None)
        out.append(x)
    out.sort(key=lambda r: (r["dist_km"] if r["dist_km"] is not None else 1e9, r["out_hz"]))
    return out


def to_channels(reps, channels, start, model_modes, narrow=False):
    """Zamień wybrane przemienniki na kanały pamięci od kanału 'start'."""
    if start not in channels:
        raise RepeaterError("Kanał startowy %s nie istnieje w tym radiu" % start)
    i = channels.index(start)
    fm = "FM-N" if narrow and "FM-N" in model_modes else "FM"
    out = []
    for r in reps:
        if i >= len(channels):
            break
        t = r.get("ctcss")
        if t:
            t = min(CTCSS, key=lambda x: abs(x - t))
        out.append({"ch": channels[i], "name": r["call"][:12], "freq": r["out_hz"], "mode": fm,
                    "shift": r.get("shift", 0), "offset_khz": round((r.get("offset_hz") or 0) / 1000),
                    "tone_mode": 2 if t else 0, "ctcss": t, "dcs": None, "clar": 0})
        i += 1
    return out
