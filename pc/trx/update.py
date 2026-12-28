"""Informacja o nowej wersji: raz na dobę pyta GitHub o najnowsze wydanie. Niczego nie pobiera i nie instaluje.
Można to wyłączyć w Ustawieniach (update_check)."""
import json
import re
import urllib.request

API = "https://api.github.com/repos/SP3WRO/TRX_Console/releases/latest"
PAGE = "https://github.com/SP3WRO/TRX_Console/releases/latest"


def parse(v):
    m = re.match(r"^v?(\d+)\.(\d+)(?:\.(\d+))?$", str(v or "").strip())
    return tuple(int(x or 0) for x in m.groups()) if m else None


def newer(a, b):
    """Czy wersja a jest nowsza niż b."""
    x, y = parse(a), parse(b)
    return bool(x and y and x > y)


def latest(version, url=API):
    r = urllib.request.Request(url, headers={"User-Agent": "TRX-Console/" + version, "Accept": "application/vnd.github+json"})
    with urllib.request.urlopen(r, timeout=15) as f:
        d = json.loads(f.read(1_000_000).decode("utf8"))
    v = parse(d.get("tag_name"))
    return ".".join(map(str, v)) if v and not d.get("draft") and not d.get("prerelease") else None
