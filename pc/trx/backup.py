"""Kopia ustawień do pliku i jej wczytanie. Bez PIN-u, haseł i ustawień serwera – tych plik nie zawiera i nie zmienia."""
import re
import time

from .settings import DEFAULTS

SKIP = {"remote_pin", "admin_pw", "server_mode", "https_port", "http_port", "last_model", "band_mem"}
TYPE = "trx-console-settings"


def export(s, version):
    return {"type": TYPE, "version": version, "date": time.strftime("%Y-%m-%d %H:%M"),
            "settings": {k: s[k] for k in DEFAULTS if k in s and k not in SKIP}}


def _num(v, lo, hi):
    return isinstance(v, (int, float)) and not isinstance(v, bool) and lo <= v <= hi


def _memories(v):
    out = []
    for x in (v if isinstance(v, list) else [])[:6]:
        ok = isinstance(x, dict) and _num(x.get("f"), 1, 11_000_000_000)
        out.append({"f": int(x["f"]), "m": str(x.get("m") or "")[:10], "n": str(x.get("n") or "")[:24],
                    **{k: x[k] for k in ("sh", "ct", "cn") if _num(x.get(k), 0, 1000)}} if ok else None)
    return (out + [None] * 6)[:6]


def _names(v):
    return {k: str(n)[:24] for k, n in list(v.items())[:5000] if re.fullmatch(r"\d{4,11}", str(k)) and n}


def _servers(v):
    out = []
    for x in v[:10]:
        if isinstance(x, dict) and re.fullmatch(r"[A-Za-z0-9._:\[\]-]{1,253}", str(x.get("host"))) and _num(x.get("port"), 1, 65535) \
                and re.fullmatch(r"[0-9a-f]{64}", str(x.get("fp"))):
            out.append({"host": x["host"], "port": int(x["port"]), "fp": x["fp"], "name": str(x.get("name") or x["host"])[:60], "used": 0})
    return out


def _prep(v):
    return {str(m)[:20]: {str(k)[:8]: str(x)[:40] for k, x in d.items()} for m, d in v.items() if isinstance(d, dict)}


SPECIAL = {"memories": (list, _memories), "freq_names": (dict, _names), "link_servers": (list, _servers), "remote_prep_backup": (dict, _prep)}


def read(d):
    """Sprawdzone ustawienia z pliku; ValueError, gdy to nie jest kopia TRX Console."""
    if not isinstance(d, dict) or d.get("type") != TYPE or not isinstance(d.get("settings"), dict):
        raise ValueError("To nie jest kopia ustawień TRX Console")
    out = {}
    for k, v in d["settings"].items():
        if k in SKIP or k not in DEFAULTS:
            continue
        if k in SPECIAL:
            typ, fn = SPECIAL[k]
            if isinstance(v, typ):
                out[k] = fn(v)
            continue
        want = DEFAULTS[k]
        if isinstance(want, bool):
            ok = isinstance(v, bool)
        elif isinstance(want, (int, float)):
            ok = _num(v, 0, 10_000_000)
        elif isinstance(want, str):
            ok = isinstance(v, str) and len(v) <= 500
        else:
            ok = isinstance(v, type(want)) and len(str(v)) < 20000
        if ok:
            out[k] = v
    if not out:
        raise ValueError("To nie jest kopia ustawień TRX Console")
    return out
