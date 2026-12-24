"""Serwer (Linux): panel w przeglądarce przez HTTPS, chroniony hasłem administratora.

Hasło trzymamy jako skrót PBKDF2. Po zalogowaniu przeglądarka dostaje losowy identyfikator sesji w ciasteczku
HttpOnly/Secure/SameSite=Strict. HTTPS jest konieczny także dlatego, że przeglądarki udostępniają mikrofon
tylko bezpiecznym stronom."""
import hashlib
import hmac
import logging
import os
import secrets
import socket
import ssl
import subprocess
import time

log = logging.getLogger("webauth")
ITER = 310_000
SESSION_S = 12 * 3600
MIN_LEN = 8


def make_hash(password):
    salt = secrets.token_bytes(16)
    d = hashlib.pbkdf2_hmac("sha256", password.encode("utf8"), salt, ITER)
    return "pbkdf2$%d$%s$%s" % (ITER, salt.hex(), d.hex())


def check_hash(password, stored):
    try:
        _, it, salt, want = stored.split("$")
        d = hashlib.pbkdf2_hmac("sha256", password.encode("utf8"), bytes.fromhex(salt), int(it))
        return hmac.compare_digest(d.hex(), want)
    except (ValueError, AttributeError):
        return False


class Sessions:
    def __init__(self):
        self._s = {}            # token -> [ostatnie użycie, ip]
        self._fail = {}         # ip -> [czasy nieudanych prób]

    def blocked(self, ip):
        now = time.time()
        self._fail = {k: [t for t in v if now - t < 600] for k, v in self._fail.items() if v and now - v[-1] < 600}
        mine = [t for t in self._fail.get(ip, []) if now - t < 60]
        return len(mine) >= 5 or sum(map(len, self._fail.values())) >= 40

    def failed(self, ip):
        self._fail.setdefault(ip, []).append(time.time())

    def create(self, ip):
        self._fail.pop(ip, None)
        t = secrets.token_urlsafe(32)
        self._s[t] = [time.time(), ip]
        return t

    def valid(self, token):
        s = self._s.get(token or "")
        if not s:
            return False
        if time.time() - s[0] > SESSION_S:
            self._s.pop(token, None)
            return False
        s[0] = time.time()
        return True

    def drop(self, token=None):
        if token is None:
            self._s.clear()
        else:
            self._s.pop(token, None)


def cookie_token(headers):
    for part in headers.get("cookie", "").split(";"):
        k, _, v = part.strip().partition("=")
        if k == "trxs":
            return v
    return ""


def ensure_cert(folder):
    """Własny certyfikat (samopodpisany, 10 lat). Tworzy go openssl przy pierwszym starcie serwera."""
    crt, key = os.path.join(folder, "server.crt"), os.path.join(folder, "server.key")
    if not (os.path.exists(crt) and os.path.exists(key)):
        host = socket.gethostname() or "trxconsole"
        old = os.umask(0o077)
        try:
            subprocess.run(["openssl", "req", "-x509", "-newkey", "rsa:2048", "-nodes", "-days", "3650", "-sha256",
                            "-subj", "/CN=%s/O=TRX Console by SP3WRO" % host.replace("/", ""),
                            "-addext", "subjectAltName=DNS:%s,DNS:%s.local,DNS:localhost" % (host, host),
                            "-keyout", key, "-out", crt], check=True, capture_output=True, timeout=60)
        finally:
            os.umask(old)
        log.info("Utworzono certyfikat HTTPS: %s", crt)
    return crt, key


def ssl_context(folder):
    ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    ctx.minimum_version = ssl.TLSVersion.TLSv1_2
    ctx.load_cert_chain(*ensure_cert(folder))
    return ctx
