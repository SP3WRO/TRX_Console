"""Łączenie programu na PC z serwerem TRX Console na Linuksie.

Panel serwera otwiera się w oknie programu przez lokalny tunel: 127.0.0.1 -> https://serwer:7843. Tunel jest potrzebny,
bo serwer ma własny certyfikat (przeglądarka by ostrzegała), a mikrofon działa tylko na „bezpiecznej” stronie, jaką jest
127.0.0.1. Certyfikat zapamiętujemy przy pierwszym połączeniu; gdy się zmieni, nic nie zostanie wysłane (także hasło).
Logowanie i wszystkie uprawnienia sprawdza serwer – tunel niczego nie omija."""
import asyncio
import base64
import hashlib
import json
import logging
import re
import os
import socket
import ssl
import struct
import time

from . import i18n, webauth
from .audio import AudioEngine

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
  const q = document.createElement("span"); q.style.cssText = "font-weight:400;overflow:hidden;text-overflow:ellipsis;white-space:nowrap"; b.append(q);
  const upd = () => fetch("/__link/state").then(r => r.json()).then(j => { q.textContent = j.text; q.style.color = j.bad ? "#ffd27a" : ""; }).catch(() => {});
  upd(); setInterval(upd, 3000);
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
        self.token = ""             # sesja zalogowanego panelu; tylko w pamięci
        self.panels = 0             # otwarte panele serwera
        self.gone = 0
        self.bridge = None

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

    # ---------------- WSJT-X i logi na tym komputerze, radio na serwerze
    def rig_active(self):
        return self.bridge is not None

    def reconfigure(self):
        """Panel serwera otwarty i zgoda w ustawieniach = programy sterują radiem na serwerze."""
        self._drop()
        if self.core.settings.get("link_rig") and self.panels and self.token:
            self.bridge = Bridge(self)
            self.bridge.start()
            self.core.log_bridge(True)

    def _drop(self):
        b, self.bridge = self.bridge, None
        if b:
            b.stop()
            self.core.log_bridge(False)

    def leave(self):
        """Panel tego komputera wrócił na ekran."""
        self._drop()
        self.token = ""

    async def rigctl(self, r, w):
        """Połączenie WSJT-X/logu przekazane do rigctld na serwerze. Zerwanie z którejkolwiek strony zwalnia tam PTT."""
        t, sw = self.target, None
        try:
            sr, sw, _ = await open_tls(t["host"], int(t["port"]), t["fp"])
            sw.write(("GET /rigctl HTTP/1.1\r\nHost: %s:%d\r\nUpgrade: trx-rigctl\r\nConnection: Upgrade\r\nCookie: %s=%s\r\n\r\n"
                      % (t["host"], int(t["port"]), "trxs", self.token)).encode())
            head = await asyncio.wait_for(sr.readuntil(b"\r\n\r\n"), 8)
            if b" 101 " not in head.split(b"\r\n")[0]:
                self.core.notify({"error": "Serwer nie przyjął programu (WSJT-X/log). Potrzebna jest wersja 2.4.2 lub nowsza na serwerze"})
                return
            both = {asyncio.ensure_future(self._pipe(r, sw)), asyncio.ensure_future(self._pipe(sr, w))}
            await asyncio.wait(both, return_when=asyncio.FIRST_COMPLETED)
            for x in both:
                x.cancel()
        except (LinkError, OSError, asyncio.TimeoutError, asyncio.IncompleteReadError, asyncio.LimitOverrunError) as e:
            log.warning("rigctl -> serwer: %s", e)
        finally:
            if sw:
                sw.close()

    def _bridge_text(self):
        T, b = (lambda s: i18n.tr(s, self._lang())), self.bridge
        if not b:
            return {"text": "", "bad": False}
        st, err = b.state or ("wait", "")
        if st != "on":
            return {"text": T("WSJT-X i log: czekam na serwer"), "bad": True}
        if err:
            return {"text": "WSJT-X: " + T(err), "bad": True}
        n = self.core.rigctld.clients if self.core.rigctld else 0
        return {"text": T("WSJT-X i log sterują tym radiem (programów: %d)" % n) if self.core.rigctld
                else T("WSJT-X i log: włącz rigctld w ustawieniach tego komputera"), "bad": not self.core.rigctld}

    def _panel(self, d, token=""):
        self.panels += d
        if d > 0:
            self.token = token
            if not self.bridge or self.bridge.token != token:
                self.reconfigure()
        else:
            self.gone = time.time()

    async def stop(self):
        self._drop()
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
            if path == "/__link/state":
                return self._reply(w, "200 OK", json.dumps(self._bridge_text()).encode("utf8"), "application/json")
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
            if h.get("upgrade") and not ws:
                return self._reply(w, "403 Forbidden", b"upgrade", "text/plain")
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
                code = await self._answer(sr, w, path)
                if ws:
                    panel = code == 101 and path == "/ws"
                    if panel:
                        self._panel(1, webauth.cookie_token(h) or "")
                    down = asyncio.ensure_future(self._pipe(sr, w))
                    # koniec jednej strony zamyka drugą: serwer od razu wie, że panel zniknął, i zwalnia PTT
                    try:
                        await asyncio.wait({up, down}, return_when=asyncio.FIRST_COMPLETED)
                    finally:
                        down.cancel()
                        if panel:
                            self._panel(-1)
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
        return int((head[0].split(" ") + ["0"])[1])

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


class Bridge:
    """Dźwięk między serwerem a wirtualnymi kablami tego komputera oraz znak życia, bez którego serwer nie nada."""

    def __init__(self, link):
        self.link, self.core, self.token = link, link.core, link.token
        self.loop = asyncio.get_running_loop()
        self.task = None
        self.engine = None
        self.tx = False
        self.w = None
        self.state = ""

    def start(self):
        self.task = asyncio.ensure_future(self._run())

    def stop(self):
        if self.task:
            self.task.cancel()
        self._status("off")

    def _status(self, s, err=""):
        if (s, err) != self.state:
            self.state = (s, err)
            self.core.notify({"bridge": s, "bridge_error": err})

    def _mic(self, pcm):
        """Z wątku karty: dźwięk WSJT-X, wysyłany tylko podczas nadawania."""
        if self.tx:
            self.loop.call_soon_threadsafe(self._send, 2, b"\x10" + pcm)

    def _send(self, op, data):
        w = self.w
        if not w or w.transport.is_closing() or (op == 2 and w.transport.get_write_buffer_size() > 24000):
            return
        n, m = len(data), os.urandom(4)
        hdr = struct.pack("!BB", 0x80 | op, 0x80 | n) if n < 126 else struct.pack("!BBH", 0x80 | op, 0xFE, n)
        k = (m * (n // 4 + 1))[:n]
        w.write(hdr + m + (int.from_bytes(data, "little") ^ int.from_bytes(k, "little")).to_bytes(n, "little"))

    def _json(self, **o):
        self._send(1, json.dumps(o).encode())

    def _audio(self):
        s = self.core.settings
        rx, tx = s.get("link_rx_out") or "", s.get("link_tx_in") or ""
        if not rx and not tx:
            return ""
        e = AudioEngine(self._mic, lambda b: None)
        e.prefill, e.max_queue = 0.15, 1.0          # ciągły odbiór: większy zapas niż przy rozmowie
        err = e.start_pipe(tx, rx)
        self.engine = None if err else e
        return err or ""

    async def _run(self):
        err = await self.loop.run_in_executor(None, self._audio)
        try:
            while True:
                try:
                    await self._session(err)
                except (LinkError, OSError, asyncio.TimeoutError, asyncio.IncompleteReadError, asyncio.LimitOverrunError, ValueError) as e:
                    log.info("mostek: %s", e)
                self.tx = False
                self._status("wait", err)
                await asyncio.sleep(2)
        finally:
            self.tx = False
            if self.w:
                self.w.close()
            if self.engine:
                self.engine.stop()

    async def _alive(self):
        n = 0
        while True:
            self._json(t="cmd", c="bridge_alive")
            n += 1
            if n % 8 == 0:
                self._send(9, b"")          # odpowiedź na ping: wiemy, że serwer żyje, także gdy radio milczy
            if not self.link.panels and time.time() - self.link.gone > 15:      # panel zamknięty: nikt nie pilnuje radia
                self.loop.call_soon(self.link.leave)
                return
            await asyncio.sleep(0.5)

    async def _session(self, err):
        t = self.link.target
        r, self.w, _ = await open_tls(t["host"], int(t["port"]), t["fp"])
        alive = None
        try:
            host = "%s:%d" % (t["host"], int(t["port"]))
            self.w.write(("GET /ws?lang=%s HTTP/1.1\r\nHost: %s\r\nOrigin: https://%s\r\nUpgrade: websocket\r\nConnection: Upgrade\r\n"
                          "Sec-WebSocket-Version: 13\r\nSec-WebSocket-Key: %s\r\nCookie: %s=%s\r\n\r\n"
                          % (self.link._lang(), host, host, base64.b64encode(os.urandom(16)).decode(), "trxs", self.token)).encode())
            head = await asyncio.wait_for(r.readuntil(b"\r\n\r\n"), 8)
            if b" 101 " not in head.split(b"\r\n")[0]:
                raise LinkError("serwer odmówił")
            e = self.engine
            self._json(t="hello", kind="bridge", name="WSJT-X / log", fft=False, audio=bool(e and e.outstream), lang=self.link._lang())
            alive = asyncio.ensure_future(self._alive())
            while True:
                a, b = await asyncio.wait_for(r.readexactly(2), 30)
                n = b & 127
                if n > 125:
                    n = int.from_bytes(await r.readexactly(2 if n == 126 else 8), "big")
                if n > 8_000_000:
                    raise LinkError("ramka")
                d = await r.readexactly(n)
                op = a & 15
                if op == 8:
                    raise LinkError("koniec")
                if op == 2 and d[:1] == b"\x01" and e and e.outstream:
                    e.push_tx_pcm12(d[1:])
                elif op == 1:
                    m = json.loads(d)
                    st = m.get("state") if m.get("t") == "welcome" else m.get("s") if m.get("t") == "state" else None
                    if m.get("t") == "welcome":
                        self._status("on", err)
                    if st and "ptt_source" in st:
                        self.tx = st["ptt_source"] == "rignet"
        finally:
            if alive:
                alive.cancel()
            self.w.close()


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
