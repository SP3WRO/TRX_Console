"""Łączenie programu na PC z serwerem TRX Console na Linuksie.

Panel serwera otwiera się w oknie programu przez lokalny tunel: 127.0.0.1 -> https://serwer:7843. Tunel jest potrzebny,
bo serwer ma własny certyfikat (przeglądarka by ostrzegała), a mikrofon działa tylko na „bezpiecznej” stronie, jaką jest
127.0.0.1. Certyfikat zapamiętujemy przy pierwszym połączeniu; gdy się zmieni, nic nie zostanie wysłane (także hasło).
Logowanie i wszystkie uprawnienia sprawdza serwer – tunel niczego nie omija."""
import asyncio
import hashlib
import json
import logging
import re
import socket
import ssl
import time

from . import i18n

log = logging.getLogger("link")
DISCOVERY_PORT = 7399
HTTPS_PORT = 7843
MAX_HEAD = 65536
_HOST = re.compile(r"^(?:[A-Za-z0-9._-]{1,253}|\[[0-9A-Fa-f:.]+\])$")


class LinkError(Exception):
    pass


def parse_addr(text):
    """„192.168.1.20”, „radio.local:7843”, „https://…/” -> (host, port albo None)"""
    t = re.sub(r"^https?://", "", (text or "").strip(), flags=re.I).split("/")[0]
    m = re.match(r"^(\[[^\]]+\]|[^:]+)(?::(\d{1,5}))?$", t)
    if not m or not _HOST.match(m[1]) or (m[2] and not 0 < int(m[2]) < 65536):
        raise LinkError("Podaj adres serwera, np. 192.168.1.20")
    return m[1], int(m[2]) if m[2] else None


def fmt_fp(hexfp):
    return ":".join(hexfp[i:i + 2] for i in range(0, len(hexfp), 2)).upper()


def _ctx():
    c = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
    c.minimum_version = ssl.TLSVersion.TLSv1_2
    c.check_hostname = False            # certyfikat jest samopodpisany - zamiast urzędu sprawdzamy jego odcisk
    c.verify_mode = ssl.CERT_NONE
    return c


async def open_tls(host, port, want_fp=None, timeout=6):
    r, w = await asyncio.wait_for(asyncio.open_connection(host.strip("[]"), port, ssl=_ctx()), timeout)
    fp = hashlib.sha256(w.get_extra_info("ssl_object").getpeercert(True)).hexdigest()
    if want_fp and fp != want_fp:
        w.close()
        raise LinkError("Certyfikat serwera się zmienił")
    return r, w, fp


async def _get_head(host, port, tls):
    if tls:
        r, w, fp = await open_tls(host, port)
    else:
        r, w = await asyncio.wait_for(asyncio.open_connection(host.strip("[]"), port), 3)
        fp = ""
    try:
        w.write(("GET / HTTP/1.1\r\nHost: %s:%d\r\nConnection: close\r\n\r\n" % (host, port)).encode())
        data = await asyncio.wait_for(r.read(MAX_HEAD), 5)
        while tls and len(data) < MAX_HEAD:
            more = await asyncio.wait_for(r.read(MAX_HEAD), 5)
            if not more:
                break
            data += more
        return data.decode("utf8", "replace"), fp
    finally:
        w.close()


async def https_port_of(host, http_port):
    """Serwer przekierowuje zwykły port na HTTPS; program na Windows tego nie robi. Zwraca port,
    0 (odpowiada, ale to nie serwer) albo None (brak odpowiedzi)."""
    try:
        head, _ = await _get_head(host, http_port, False)
    except (OSError, asyncio.TimeoutError):
        return None
    m = re.search(r"^Location: https://[^\r\n]*:(\d+)/", head, re.M | re.I)
    return int(m[1]) if m else 0 if head.startswith("HTTP/") else None


async def probe(host, port):
    """Sprawdza, że pod adresem jest serwer TRX Console. Zwraca (port, odcisk certyfikatu)."""
    ports = [port] if port else [HTTPS_PORT]
    if port:
        p = await https_port_of(host, port)      # podano port telefonu (7800)
        if p == 0:
            raise LinkError("Pod tym adresem nie ma serwera TRX Console")
        if p:
            ports = [p]
    for p in ports:
        try:
            body, fp = await _get_head(host, p, True)
        except (OSError, asyncio.TimeoutError) as e:            # ssl.SSLError to też OSError
            log.info("probe %s:%s: %s", host, p, e)
            continue
        if "TRX Console" in body:
            return p, fp
        raise LinkError("Pod tym adresem nie ma serwera TRX Console")
    raise LinkError("Serwer nie odpowiada. Sprawdź adres i czy serwer jest włączony (sudo trxconsole status).")


class _Finder(asyncio.DatagramProtocol):
    def __init__(self):
        self.found = {}

    def datagram_received(self, data, addr):
        try:
            d = json.loads(data.decode("utf8"))
            if d.get("app") == "TRXConsole":
                self.found[addr[0]] = d
        except (ValueError, AttributeError):
            pass


async def search(own, seconds=2.0):
    loop = asyncio.get_running_loop()
    sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    sock.setsockopt(socket.SOL_SOCKET, socket.SO_BROADCAST, 1)
    sock.bind(("0.0.0.0", 0))
    t, f = await loop.create_datagram_endpoint(_Finder, sock=sock)
    try:
        targets = {"255.255.255.255"} | {a.rsplit(".", 1)[0] + ".255" for a in own}
        for _ in range(3):
            for a in targets:
                try:
                    t.sendto(b"TRXCONSOLE?", (a, DISCOVERY_PORT))
                except OSError:
                    pass
            await asyncio.sleep(seconds / 3)
    finally:
        t.close()

    async def check(ip, d):
        try:
            port = int(d["https_port"]) if d.get("server") else await https_port_of(ip, int(d.get("port") or 0))
        except (ValueError, TypeError, KeyError, OverflowError):
            port = None
        return port and {"host": ip, "port": port, "name": str(d.get("name") or ip)[:60], "model": str(d.get("model") or "")[:40]}
    res = await asyncio.gather(*(check(ip, d) for ip, d in f.found.items()))
    return sorted((x for x in res if x), key=lambda x: x["name"])


BAR_JS = """(() => {
  const b = document.createElement("div"); b.id = "trxLink";
  b.style.cssText = "position:fixed;left:0;right:0;top:0;height:26px;z-index:9999;display:flex;align-items:center;gap:10px;padding:0 12px;box-sizing:border-box;background:#0d47a1;color:#fff;font:600 12px system-ui,sans-serif";
  const s = document.createElement("span"); s.textContent = %(title)s; b.append(s);
  const a = document.createElement("a"); a.href = %(home)s; a.textContent = %(back)s;
  a.style.cssText = "margin-left:auto;color:#fff;text-decoration:none;border:1px solid rgba(255,255,255,.55);border-radius:4px;padding:2px 9px";
  b.append(a); document.body.append(b);
  document.body.style.cssText += ";box-sizing:border-box;padding-top:26px";
})();
"""

WAIT_HTML = """<!DOCTYPE html><html lang="%(lang)s"><head><meta charset="utf-8">%(refresh)s<title>TRX Console by SP3WRO</title>
<style>body{margin:0;height:100vh;display:flex;align-items:center;justify-content:center;background:#141618;color:#e8eaed;font:15px/1.5 system-ui,sans-serif}
main{max-width:520px;padding:24px}h1{font-size:19px;margin:0 0 8px}p{margin:0 0 16px;color:#aab2bb}a{color:#29b6ff}</style></head>
<body><main><h1>%(h)s</h1><p>%(p)s</p><a href="%(home)s">%(back)s</a></main></body></html>"""


class Link:
    """Lokalny tunel do jednego serwera."""

    def __init__(self, core):
        self.core = core
        self.server = None
        self.port = 0
        self.target = None          # dict: host, port, fp, name

    async def start(self, target):
        self.target = dict(target)
        if self.server:
            return
        base = int(self.core.settings["http_port"]) + 10
        for p in (base, base + 1, base + 2, 0):      # stały port: przeglądarka pamięta logowanie i zgodę na mikrofon
            try:
                self.server = await asyncio.start_server(self._conn, "127.0.0.1", p, limit=MAX_HEAD)
                break
            except OSError:
                continue
        self.port = self.server.sockets[0].getsockname()[1]
        log.info("tunel 127.0.0.1:%d -> %s:%s", self.port, target["host"], target["port"])

    async def stop(self):
        if self.server:
            self.server.close()
            self.server = None

    def url(self, lang):
        return "http://127.0.0.1:%d/?lang=%s" % (self.port, lang)

    def _lang(self):
        return self.core.settings.get("lang") or i18n.system_lang()

    def _home(self):
        return "http://127.0.0.1:%d/#local" % int(self.core.settings["http_port"])

    @staticmethod
    def _reply(w, code, body, ctype="text/html; charset=utf-8"):
        w.write(("HTTP/1.1 %s\r\nContent-Type: %s\r\nContent-Length: %d\r\nCache-Control: no-store\r\nX-Frame-Options: DENY\r\n"
                 "Connection: close\r\n\r\n" % (code, ctype, len(body))).encode() + body)

    def _error(self, w, path, changed):
        T = lambda s: i18n.tr(s, self._lang())
        if path != "/":
            return self._reply(w, "502 Bad Gateway", b"link", "text/plain")
        h, p = (("Certyfikat serwera się zmienił",
                 "To normalne po ponownej instalacji serwera. Jeśli jej nie było, ktoś może podszywać się pod serwer. Wróć i połącz się z nim jeszcze raz w Ustawieniach.")
                if changed else ("Brak połączenia z serwerem", "Program próbuje ponownie co kilka sekund."))
        self._reply(w, "502 Bad Gateway", (WAIT_HTML % {
            "lang": self._lang(), "refresh": "" if changed else '<meta http-equiv="refresh" content="4">', "h": T(h), "p": T(p),
            "home": self._home(), "back": T("Wróć do tego komputera")}).encode("utf8"))

    async def _conn(self, r, w):
        sw = None
        try:
            head = await asyncio.wait_for(r.readuntil(b"\r\n\r\n"), 10)
            lines = head[:-4].decode("latin1").split("\r\n")
            method, target, _ = (lines[0].split(" ") + ["", ""])[:3]
            hd = [(ln.split(":", 1)[0].strip(), ln.split(":", 1)[1].strip()) for ln in lines[1:] if ":" in ln]
            h = {k.lower(): v for k, v in hd}
            own = {"127.0.0.1:%d" % self.port, "localhost:%d" % self.port}
            # inna strona otwarta w przeglądarce nie może korzystać z tunelu ani podstawić własnej nazwy (DNS)
            if h.get("host", "").lower() not in own or h.get("origin", "http://" + h["host"]).lower() not in {"http://" + o for o in own}:
                return self._reply(w, "403 Forbidden", b"origin", "text/plain")
            path = target.split("?")[0]
            if path == "/__link/bar.js":
                T, t = (lambda s: i18n.tr(s, self._lang())), self.target
                title = "%s %s (%s)" % (T("Serwer:"), t.get("name") or t["host"], t["host"])
                js = BAR_JS % {"title": json.dumps(title), "home": json.dumps(self._home()),
                               "back": json.dumps("← " + T("Wróć do tego komputera"))}
                return self._reply(w, "200 OK", js.encode("utf8"), "application/javascript; charset=utf-8")
            t = self.target
            try:
                sr, sw, _ = await open_tls(t["host"], int(t["port"]), t["fp"])
            except LinkError:
                log.warning("certyfikat serwera %s się zmienił", t["host"])
                return self._error(w, path, True)
            except (OSError, asyncio.TimeoutError):
                return self._error(w, path, False)
            upstream = "%s:%d" % (t["host"], int(t["port"]))
            ws = h.get("upgrade", "").lower() == "websocket"
            out = [lines[0], "Host: " + upstream]
            for k, v in hd:
                lk = k.lower()
                if lk in ("host", "referer", "accept-encoding") or (lk in ("connection", "keep-alive") and not ws):
                    continue
                out.append("%s: %s" % (k, "https://" + upstream if lk == "origin" else v))
            if not ws:
                out.append("Connection: close")
            sw.write(("\r\n".join(out) + "\r\n\r\n").encode("latin1"))
            up = asyncio.ensure_future(self._pipe(r, sw))
            try:
                await self._answer(sr, w, path)
                if ws:
                    down = asyncio.ensure_future(self._pipe(sr, w))
                    # koniec jednej strony zamyka drugą: serwer od razu wie, że panel zniknął, i zwalnia PTT
                    await asyncio.wait({up, down}, return_when=asyncio.FIRST_COMPLETED)
                    down.cancel()
                else:
                    await self._pipe(sr, w)
            finally:
                up.cancel()
        except (asyncio.IncompleteReadError, asyncio.LimitOverrunError, asyncio.TimeoutError, OSError, KeyError, IndexError):
            pass
        finally:
            for x in (sw, w):
                if x:
                    try:
                        x.close()
                    except Exception:
                        pass

    async def _answer(self, sr, w, path):
        head = (await asyncio.wait_for(sr.readuntil(b"\r\n\r\n"), 90))[:-4].decode("latin1").split("\r\n")
        length, html = 0, False
        for ln in head[1:]:
            k, _, v = ln.partition(":")
            if k.lower() == "content-length":
                length = int(v)
            if k.lower() == "content-type":
                html = v.strip().lower().startswith("text/html")
        out, body = [], None
        if html and 0 < length < 5_000_000:
            body = await asyncio.wait_for(sr.readexactly(length), 30)
            body = body.replace(b"</body>", b'<script src="/__link/bar.js"></script>\n</body>', 1)
        for ln in head:
            lk = ln.lower()
            if lk.startswith("set-cookie:"):
                ln = re.sub(r";\s*secure\b", "", ln, flags=re.I)     # od przeglądarki do tunelu jest http na tym samym komputerze
            if body is not None and lk.startswith("content-length:"):
                ln = "Content-Length: %d" % len(body)
            out.append(ln)
        w.write(("\r\n".join(out) + "\r\n\r\n").encode("latin1") + (body or b""))
        await w.drain()

    @staticmethod
    async def _pipe(r, w):
        try:
            while True:
                d = await r.read(65536)
                if not d:
                    return
                w.write(d)
                await w.drain()
        except (OSError, asyncio.IncompleteReadError):
            return


async def handle(core, c, m):
    """Polecenia panelu: link_search, link_open, link_forget."""
    s, cmd = core.settings, m["c"]
    if s.get("server_mode"):
        return "Ta funkcja działa tylko w programie na PC"
    saved = [x for x in s.get("link_servers", []) if isinstance(x, dict)]
    if cmd == "link_search":
        c.send_json({"t": "link_list", "raw": await search(core.lan_addresses())})
        return None
    if cmd == "link_forget":
        s["link_servers"] = [x for x in saved if (x["host"], x["port"]) != (m.get("host"), m.get("port"))]
        if s.get("link_auto") == "%s:%s" % (m.get("host"), m.get("port")):
            s["link_auto"] = ""
        s.save()
        c.send_json({"t": "settings", "settings": s.public()})
        return None
    try:
        host, port = parse_addr(str(m.get("addr") or ""))
        port, fp = await probe(host, port)
    except LinkError as e:
        c.send_json({"t": "link_fail", "msg": str(e)})
        return None
    old = next((x for x in saved if (x["host"], x["port"]) == (host, port)), None)
    if not old or old["fp"] != fp:
        if m.get("trust") != fp:
            c.send_json({"t": "link_ask", "host": host, "port": port, "fp": fp, "x": fmt_fp(fp), "changed": bool(old)})
            return None
    entry = {"host": host, "port": port, "fp": fp, "name": str(m.get("name") or (old or {}).get("name") or host)[:60],
             "used": int(time.time())}
    s["link_servers"] = ([entry] + [x for x in saved if x is not old])[:10]
    s.save()
    core.voice.stop("połączenie z serwerem")        # panel tego radia znika z ekranu - beacon nie może zostać bez nadzoru
    await core.link.start(entry)
    c.send_json({"t": "link", "url": core.link.url(c.lang)})
    return None
