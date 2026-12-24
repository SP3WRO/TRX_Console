"""Język komunikatów. Program pisze po polsku; klientom z językiem „en” serwer wysyła tłumaczenie z defs/en.json.

Klucze słownika to polskie teksty z kodu, także szablony z %s, %d, %.1f – dopasowywane do gotowego komunikatu.
Dzięki temu telefon i panel mogą jednocześnie używać różnych języków."""
import functools
import json
import locale
import os
import re

LANGS = ("pl", "en")
_SPEC = re.compile(r"%(?:%|[\d.]*[sdgfX])")
# pola z danymi użytkownika, radia i sieci oraz kody – nigdy nie tłumaczymy
SKIP = {"name_a", "name_b", "memories", "settings", "spots", "spot", "voice", "status", "protocol", "x", "q", "freq_names",
        "remote_list", "ports_raw", "networks", "raw", "call", "qth", "comment", "model", "id"}


def _load():
    base = os.path.join(os.path.dirname(os.path.abspath(__file__)), "defs", "en.json")
    try:
        with open(base, encoding="utf8") as f:
            return json.load(f)
    except OSError:
        return {}


EN = _load()


def _compile():
    out = []
    for k, v in EN.items():
        specs = _SPEC.findall(k)
        if not [s for s in specs if s != "%%"]:
            continue
        rx, pos = "", 0
        for m in _SPEC.finditer(k):
            rx += re.escape(k[pos:m.start()])
            t = m.group()[-1]
            rx += {"%": "%", "s": "(.*?)", "d": r"(-?\d+)", "X": "([0-9A-F]+)"}.get(t, r"(-?[\d.]+(?:e[+-]\d+)?)")
            pos = m.end()
        rx += re.escape(k[pos:])
        out.append((len(_SPEC.sub("", k)), re.compile(rx, re.S), re.sub(r"%[\d.]*[sdgfX]", "\x00", v).replace("%%", "%")))
    out.sort(key=lambda x: -x[0])
    return [(r, v) for _, r, v in out]


_RX = _compile()
_SUF = [k for k in EN if k.startswith(" ") and "%" not in k]
_PRE = [k for k in EN if k.endswith(" ") and "%" not in k]


@functools.lru_cache(maxsize=8192)
def _en(s):
    if s in EN:
        return EN[s]
    if " " not in s and s.isascii():
        return s
    for k in _SUF:
        if s.endswith(k):
            return _en(s[:-len(k)]) + EN[k]
    for k in _PRE:
        if s.startswith(k):
            return EN[k] + _en(s[len(k):])
    for rx, v in _RX:
        m = rx.fullmatch(s)
        if m:
            g = iter(m.groups())
            return re.sub("\x00", lambda _: _en(next(g)), v)
    for sep in ("; ", ", ", "\n"):
        if sep in s:
            return sep.join(_en(p) for p in s.split(sep))
    return s


def tr(s, lang):
    return _en(s) if lang == "en" and isinstance(s, str) else s


def walk(o, lang, key=None):
    """Kopia obiektu z przetłumaczonymi tekstami (z pominięciem danych użytkownika)."""
    if lang != "en" or key in SKIP:
        return o
    if isinstance(o, str):
        return _en(o)
    if isinstance(o, dict):
        return {k: walk(v, lang, k) for k, v in o.items()}
    if isinstance(o, (list, tuple)):
        return [walk(v, lang) for v in o]
    return o


def system_lang():
    """Język systemu: polski Windows/Linux -> pl, każdy inny -> en."""
    try:
        import sys
        if sys.platform == "win32":
            import ctypes
            return "pl" if ctypes.windll.kernel32.GetUserDefaultUILanguage() & 0x3FF == 0x15 else "en"
        name = os.environ.get("LC_ALL") or os.environ.get("LC_MESSAGES") or os.environ.get("LANG") or locale.getlocale()[0] or ""
        return "pl" if name.lower().startswith("pl") else "en"
    except Exception:
        return "en"
