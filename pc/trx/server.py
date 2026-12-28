"""Minimalny serwer HTTP + WebSocket (tylko biblioteka standardowa).

Obsługuje panel PC (127.0.0.1) i aplikację Android (LAN, PIN)."""
import asyncio
import base64
import hashlib
import ipaddress
import json
import logging
import mimetypes
import os
import socket
import struct
import urllib.parse

from . import i18n, webauth

log = logging.getLogger("server")
WS_GUID = "258EAFA5-E914-47DA-95CA-C5AB0DC85B11"
mimetypes.add_type("application/javascript", ".js")
mimetypes.add_type("text/css", ".css")


def is_local(ip):
    try:
        return ipaddress.ip_address(ip).is_loopback
    except ValueError:
        return False


def is_lan(ip):
    try:
        a = ipaddress.ip_address(ip)
        if a.version == 6 and a.ipv4_mapped:
            a = a.ipv4_mapped
        return a.is_private or a.is_loopback or a.is_link_local
    except ValueError:
        return False


class WSClient:
    _n = 0

    def __init__(self, reader, writer, ip, admin=False, lang="pl", trust_local=True):
        WSClient._n += 1
        self.id = "c%d" % WSClient._n
        self.reader, self.writer, self.ip = reader, writer, ip
        self.local = (is_local(ip) and trust_local) or admin      # pełne prawa: panel na tym komputerze albo zalogowany administrator serwera
        self.web = admin
        self.lang = lang if lang in i18n.LANGS else "pl"
        self.authed = self.local
        self.name = "WWW " + ip if admin else "PC" if self.local else ip
        self.want_audio = False
        self.want_fft = True
        self.closed = False
        self.kind = "pc" if self.local else "remote"
        self.opus = False           # klient umie odbierać Opus
        self.opus_dec = None

    def _frame(self, opcode, data):
        n = len(data)
        if n < 126:
            hdr = struct.pack("!BB", 0x80 | opcode, n)
        elif n < 65536:
            hdr = struct.pack("!BBH", 0x80 | opcode, 126, n)
        else:
            hdr = struct.pack("!BBQ", 0x80 | opcode, 127, n)
        return hdr + data

    def send_json(self, obj):
        self.send_text(json.dumps(i18n.walk(obj, self.lang), separators=(",", ":")).encode("utf8"))

    def send_text(self, data):
        self._send(1, data)

    def send_bin(self, data, droppable=True):
        if droppable:
            try:
                if self.writer.transport.get_write_buffer_size() > 256 * 1024:
                    return  # klient nie nadąża (słaby Wi-Fi) - pomijamy ramkę audio/FFT
            except Exception:
                pass
        self._send(2, data)

    def _send(self, op, data):
        if self.closed:
            return
        try:
            self.writer.write(self._frame(op, data))
        except Exception:
            self.closed = True

    async def recv(self):
        """Zwraca (opcode, payload) albo None po zamknięciu."""
        buf = b""
        first_op = None
        while True:
            h = await self.reader.readexactly(2)
            b1, b2 = h
            fin, op = b1 & 0x80, b1 & 0x0F
            ln = b2 & 0x7F
            if ln == 126:
                ln = struct.unpack("!H", await self.reader.readexactly(2))[0]
            elif ln == 127:
                ln = struct.unpack("!Q", await self.reader.readexactly(8))[0]
            if ln > (4 * 1024 * 1024 if self.authed else 65536):
                return None
            mask = await self.reader.readexactly(4) if b2 & 0x80 else None
            data = await self.reader.readexactly(ln)
            if mask:
                data = bytes(b ^ mask[i % 4] for i, b in enumerate(data)) if ln < 64 else _unmask(data, mask)
            if op == 8:
                return None
            if op == 9:
                self._send(10, data)
                continue
            if op == 10:
                continue
            if op != 0:
                first_op = op
            buf += data
            if fin:
                return first_op, buf


def _unmask(data, mask):
    n = len(data)
    m = (mask * (n // 4 + 1))[:n]
    return (int.from_bytes(data, "little") ^ int.from_bytes(m, "little")).to_bytes(n, "little")


class HttpServer:
    def __init__(self, core, webroot, tls=None):
        self.core = core
        self.tls = tls              # kontekst SSL: panel administratora (tryb serwera)
        self.webroot = os.path.abspath(webroot)
        self.server = None
        self.host = None
        self.port = None

    async def start(self, host, port):
        await self.stop()
        self.server = await asyncio.start_server(self._conn, host, port, ssl=self.tls)
        self.host, self.port = host, port
        log.info("%s/WS na %s:%d", "HTTPS" if self.tls else "HTTP", host, port)

    async def stop(self):
        if self.server:
            self.server.close()
            try:
                await asyncio.wait_for(self.server.wait_closed(), 2)
            except Exception:
                pass
            self.server = None

    def _origin_ok(self, headers, local):
        """Strona WWW otwarta w przeglądarce na tym PC też łączy się z 127.0.0.1 - wpuszczamy tylko własny panel.
        Aplikacja TRX Remote nie wysyła nagłówka Origin. Panel przez HTTPS: Origin musi być tym samym adresem."""
        if self.tls:
            org = headers.get("origin")
            return org is None or org.lower() == "https://" + headers.get("host", "").lower()
        own = {"%s:%s" % (h, self.port) for h in ("127.0.0.1", "localhost", "[::1]")}
        if local and headers.get("host", "").lower() not in own:
            return False
        org = headers.get("origin")
        if org is None:
            return True
        return local and org.lower() in {"http://" + o for o in own}

    async def _conn(self, reader, writer):
        peer = writer.get_extra_info("peername") or ("0.0.0.0", 0)
        ip = peer[0]
        try:
            if not is_lan(ip):
                writer.close()
                return
            req = await asyncio.wait_for(reader.readuntil(b"\r\n\r\n"), 10)
            lines = req.decode("latin1").split("\r\n")
            method, target, _ = (lines[0].split(" ") + ["", "", ""])[:3]
            headers = {}
            for ln in lines[1:]:
                if ":" in ln:
                    k, v = ln.split(":", 1)
                    headers[k.strip().lower()] = v.strip()
            url = urllib.parse.urlsplit(target)
            q = urllib.parse.parse_qs(url.query)
            if self.core.settings.get("server_mode") and not self.tls and headers.get("upgrade", "").lower() != "websocket" \
                    and not url.path.startswith("/api/"):
                return self._redirect(writer, headers)
            if not self._origin_ok(headers, is_local(ip) and not self.tls):
                log.warning("Odrzucono połączenie z obcej strony: host=%s origin=%s", headers.get("host"), headers.get("origin"))
                return self._reply(writer, 403, b"origin")
            if headers.get("upgrade", "").lower() == "websocket" and url.path == "/ws":
                admin = bool(self.tls) and self.core.sessions.valid(webauth.cookie_token(headers))
                if self.tls and not admin:
                    return self._reply(writer, 403, b"login")
                await self._ws(reader, writer, headers, ip, admin, q.get("lang", ["pl"])[0])
                return
            if headers.get("upgrade", "").lower() == "trx-rigctl" and url.path == "/rigctl":
                if not self.tls or not self.core.sessions.valid(webauth.cookie_token(headers)):
                    return self._reply(writer, 403, b"login")
                sock = writer.get_extra_info("socket")
                try:                    # zerwana sieć ma zamknąć połączenie w kilka sekund, a nie po minutach
                    sock.setsockopt(socket.SOL_SOCKET, socket.SO_KEEPALIVE, 1)
                    for opt, v in (("TCP_KEEPIDLE", 2), ("TCP_KEEPINTVL", 1), ("TCP_KEEPCNT", 3)):
                        sock.setsockopt(socket.IPPROTO_TCP, getattr(socket, opt), v)
                except (OSError, AttributeError):
                    pass
                writer.write(b"HTTP/1.1 101 Switching Protocols\r\nUpgrade: trx-rigctl\r\nConnection: Upgrade\r\n\r\n")
                return await self.core.rignet._client(reader, writer)
            body = b""
            if method == "POST":
                n = int(headers.get("content-length", "0"))
                if n > 50 * 1024 * 1024:
                    return self._reply(writer, 413, b"too large")
                if self.tls and n > 65536 and not self.core.sessions.valid(webauth.cookie_token(headers)):
                    return self._reply(writer, 403, b"login")
                body = await reader.readexactly(n)
            if self.tls:
                await self._admin(writer, method, url.path, q, body, ip, headers)
            else:
                await self._http(writer, method, url.path, q, body, ip,
                                 is_local(ip) and not self.core.settings.get("server_mode"))
        except (asyncio.IncompleteReadError, ConnectionError, asyncio.TimeoutError, asyncio.LimitOverrunError):
            pass
        except Exception as e:
            log.exception("http: %s", e)
        finally:
            try:
                writer.close()
            except Exception:
                pass

    def _reply(self, writer, code, body, ctype="text/plain; charset=utf-8", extra=""):
        reason = {200: "OK", 302: "Found", 400: "Bad Request", 403: "Forbidden", 404: "Not Found", 413: "Too Large"}.get(code, "OK")
        hdr = ("HTTP/1.1 %d %s\r\nContent-Type: %s\r\nContent-Length: %d\r\nCache-Control: no-store\r\n"
               "X-Content-Type-Options: nosniff\r\nX-Frame-Options: DENY\r\n"
               "Connection: close\r\n%s\r\n") % (code, reason, ctype, len(body), extra)
        writer.write(hdr.encode("latin1") + body)

    def _redirect(self, writer, headers):
        host = headers.get("host", "").rsplit(":", 1)[0] if not headers.get("host", "").endswith("]") else headers["host"]
        if not host or not all(c.isalnum() or c in ".-[]:" for c in host):
            return self._reply(writer, 400, b"host")
        self._reply(writer, 302, b"", extra="Location: https://%s:%d/\r\n" % (host, int(self.core.settings["https_port"])))

    async def _admin(self, writer, method, path, q, body, ip, headers):
        """Panel serwera: bez ważnej sesji dostępna jest tylko strona logowania."""
        core, tok = self.core, webauth.cookie_token(headers)
        flags = "; Path=/; HttpOnly; Secure; SameSite=Strict"
        lang = q.get("lang", ["pl"])[0]
        if path == "/login" and method == "POST":
            if core.sessions.blocked(ip):
                return self._reply(writer, 403, i18n.tr("Za dużo błędnych prób - odczekaj minutę", lang).encode("utf8"))
            try:
                pw = str(json.loads(body.decode("utf8")).get("password", ""))[:256]
            except (ValueError, AttributeError):
                pw = ""
            ok = await core.loop.run_in_executor(None, webauth.check_hash, pw, core.settings.get("admin_pw", ""))
            if not ok:
                core.sessions.failed(ip)
                log.warning("Panel: złe hasło z %s", ip)
                await asyncio.sleep(1.0)
                return self._reply(writer, 403, i18n.tr("Złe hasło", lang).encode("utf8"))
            log.info("Panel: zalogowano z %s", ip)
            return self._reply(writer, 200, b"ok", extra="Set-Cookie: trxs=%s; Max-Age=%d%s\r\n" % (
                core.sessions.create(ip), webauth.SESSION_S, flags))
        if path == "/logout" and method == "POST":
            core.sessions.drop(tok)
            return self._reply(writer, 200, b"ok", extra="Set-Cookie: trxs=; Max-Age=0%s\r\n" % flags)
        if core.sessions.valid(tok):
            return await self._http(writer, method, path, q, body, ip, True)
        if path.startswith("/api/"):
            return self._reply(writer, 403, b"login")
        if path in ("/", "/index.html"):
            path = "/login.html"
        if path not in ("/login.html", "/style.css", "/i18n.js"):
            return self._reply(writer, 302, b"", extra="Location: /\r\n")
        return await self._http(writer, "GET", path, q, b"", ip, True)

    async def _http(self, writer, method, path, q, body, ip, local):
        if path.startswith("/api/"):
            err = None if local else self.core.pin_error(ip, q.get("pin", [""])[0])
            if err:
                return self._reply(writer, 403, err.encode("utf8"))
            code, ctype, data = self.core.http_api(method, path, q, body, local)
            if ctype.startswith("attachment:"):
                return self._reply(writer, code, data, "application/octet-stream",
                                   'Content-Disposition: attachment; filename="%s"\r\n' % ctype[11:])
            if code == 400:
                data = i18n.tr(data.decode("utf8", "replace"), q.get("lang", ["pl"])[0]).encode("utf8")
            return self._reply(writer, code, data, ctype)
        if not local:
            return self._reply(writer, 403, "Panel PC jest dostępny tylko lokalnie. Użyj aplikacji TRX Remote. / The PC panel is local only. Use the TRX Remote app.".encode())
        if path in ("", "/"):
            path = "/index.html"
        fp = os.path.abspath(os.path.join(self.webroot, path.lstrip("/")))
        if not fp.startswith(self.webroot + os.sep) or not os.path.isfile(fp):
            return self._reply(writer, 404, b"404")
        with open(fp, "rb") as f:
            data = f.read()
        ctype = mimetypes.guess_type(fp)[0] or "application/octet-stream"
        if ctype.startswith("text/") or ctype.endswith("javascript"):
            ctype += "; charset=utf-8"
        self._reply(writer, 200, data, ctype)

    async def _ws(self, reader, writer, headers, ip, admin=False, lang="pl"):
        key = headers.get("sec-websocket-key", "")
        acc = base64.b64encode(hashlib.sha1((key + WS_GUID).encode()).digest()).decode()
        writer.write(("HTTP/1.1 101 Switching Protocols\r\nUpgrade: websocket\r\nConnection: Upgrade\r\n"
                      "Sec-WebSocket-Accept: %s\r\n\r\n" % acc).encode())
        await writer.drain()
        # w trybie serwera zwykły port wymaga PIN-u zawsze, także od 127.0.0.1 (np. zza serwera proxy)
        c = WSClient(reader, writer, ip, admin, lang, not self.core.settings.get("server_mode"))
        self.core.client_open(c)
        try:
            while True:
                m = await c.recv()
                if m is None:
                    break
                op, data = m
                if op == 1:
                    try:
                        msg = json.loads(data.decode("utf8"))
                    except Exception:
                        continue
                    await self.core.client_msg(c, msg)
                elif op == 2:
                    self.core.client_bin(c, data)
                try:
                    await asyncio.wait_for(writer.drain(), 2)
                except asyncio.TimeoutError:
                    pass
        except (asyncio.IncompleteReadError, ConnectionError):
            pass
        finally:
            c.closed = True
            self.core.client_close(c)


class Discovery(asyncio.DatagramProtocol):
    """Telefon wysyła 'TRXCONSOLE?' broadcastem na UDP 7399, PC odpowiada JSON-em."""

    def __init__(self, core):
        self.core = core
        self.t = None

    def connection_made(self, t):
        self.t = t

    def datagram_received(self, data, addr):
        if data.strip() == b"TRXCONSOLE?" and is_lan(addr[0]):
            info = {"app": "TRXConsole", "name": self.core.station_name(), "port": self.core.settings["http_port"],
                    "model": self.core.cat.model or ""}
            if self.core.settings.get("server_mode"):
                info.update(server=True, https_port=int(self.core.settings["https_port"]))
            self.t.sendto(json.dumps(info).encode(), addr)
