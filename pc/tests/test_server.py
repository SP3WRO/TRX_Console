"""Tryb serwera (Linux): logowanie, uprawnienia, język, zwolnienie PTT przy zatrzymaniu. Tylko biblioteka standardowa."""
import base64, http.client, json, os, re, signal, socket, ssl, struct, subprocess, sys, tempfile, time
HERE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")
sys.path.insert(0, HERE)
from trx import i18n, webauth

home = tempfile.mkdtemp()
os.makedirs(home + "/.trxconsole")
P, T = 7911, 7912
PW = "tajne-haslo-1"
cfg = {"port": "SIM", "model": "IC-7300", "http_port": P, "https_port": T, "remote_pin": "123456", "rpt_auto": False,
       "wsjtx_enabled": False, "rigctld_enabled": False, "admin_pw": webauth.make_hash(PW), "last_model": "IC-7300"}
json.dump(cfg, open(home + "/.trxconsole/settings.json", "w"))
env = dict(os.environ, HOME=home, LANG="en_US.UTF-8")
bad = 0


def chk(ok, name):
    global bad
    bad += not ok
    print("ok  " if ok else "BŁĄD", name)


ctx = ssl._create_unverified_context()


def req(method, path, body=None, cookie=None, tls=True):
    c = http.client.HTTPSConnection("127.0.0.1", T, context=ctx, timeout=8) if tls else http.client.HTTPConnection("127.0.0.1", P, timeout=8)
    c.request(method, path, body, {"Cookie": "trxs=" + cookie} if cookie else {})
    r = c.getresponse()
    return r.status, r.read(), r


class WS:
    def __init__(self, cookie=None, origin=None, tls=True, lang="en"):
        s = socket.create_connection(("127.0.0.1", T if tls else P), 8)
        self.s = ctx.wrap_socket(s) if tls else s
        h = "GET /ws?lang=%s HTTP/1.1\r\nHost: 127.0.0.1:%d\r\nUpgrade: websocket\r\nConnection: Upgrade\r\nSec-WebSocket-Key: %s\r\n" % (
            lang, T if tls else P, base64.b64encode(os.urandom(16)).decode())
        if cookie:
            h += "Cookie: trxs=%s\r\n" % cookie
        if origin:
            h += "Origin: %s\r\n" % origin
        self.s.sendall((h + "\r\n").encode())
        self.f = self.s.makefile("rb")
        self.code = int(self.f.readline().split()[1])
        while self.f.readline().strip():
            pass

    def send(self, o):
        d = json.dumps(o).encode()
        m = os.urandom(4)
        n = len(d)
        hdr = struct.pack("!BB", 0x81, 0x80 | n) if n < 126 else struct.pack("!BBH", 0x81, 0xFE, n)
        self.s.sendall(hdr + m + bytes(b ^ m[i % 4] for i, b in enumerate(d)))

    def until(self, f, t=6):
        end = time.time() + t
        self.s.settimeout(t)
        try:
            while time.time() < end:
                a, b = self.f.read(2)
                n = b & 127
                if n == 126:
                    n = struct.unpack("!H", self.f.read(2))[0]
                elif n == 127:
                    n = struct.unpack("!Q", self.f.read(8))[0]
                d = self.f.read(n)
                if a & 15 == 1:
                    o = json.loads(d)
                    if f(o):
                        return o
        except (OSError, ValueError):
            pass
        return None


def polish(o, key=None):
    if key in i18n.SKIP:
        return []
    if isinstance(o, str):
        return [o] if re.search("[ąćęłńóśźżĄĆĘŁŃÓŚŹŻ]", o) else []
    if isinstance(o, dict):
        return sum((polish(v, k) for k, v in o.items()), [])
    return sum((polish(v) for v in o), []) if isinstance(o, list) else []


noset = tempfile.mkdtemp()
r = subprocess.run([sys.executable, HERE + "/trx_console.py", "--server"], env=dict(env, HOME=noset), capture_output=True, text=True, timeout=30)
chk(r.returncode == 2 and "password" in r.stdout, "bez hasła serwer nie startuje")
pr = subprocess.Popen([sys.executable, HERE + "/trx_console.py", "--server"], env=env, stdout=open(home + "/log", "w"), stderr=subprocess.STDOUT)
try:
    for _ in range(60):
        time.sleep(0.5)
        try:
            socket.create_connection(("127.0.0.1", T), 1).close()
            break
        except OSError:
            pass
    time.sleep(3)
    st, _, r = req("GET", "/", tls=False)
    chk(st == 302 and r.getheader("Location") == "https://127.0.0.1:%d/" % T, "http przekierowuje na https")
    chk(req("GET", "/app.js", tls=False)[0] == 302, "http nie wydaje plików panelu")
    st, b, _ = req("GET", "/")
    chk(st == 200 and b'id="pw"' in b, "bez sesji tylko logowanie")
    chk(req("GET", "/app.js")[0] == 302 and req("GET", "/index.html")[1].find(b'id="pw"') > 0, "pliki panelu niedostępne bez sesji")
    chk(req("GET", "/api/state")[0] == 403, "api niedostępne bez sesji")
    chk(req("DELETE", "/api/voice/1")[0] == 403, "kasowanie nagrań niedostępne bez sesji")
    chk(WS().code == 403, "websocket niedostępny bez sesji")
    chk(WS(cookie="zmyslona").code == 403, "zmyślona sesja odrzucona")
    st, b, _ = req("POST", "/login?lang=en", json.dumps({"password": "zle"}))
    chk(st == 403 and b == b"Wrong password", "złe hasło")
    st, _, r = req("POST", "/login", json.dumps({"password": PW}))
    ck = r.getheader("Set-Cookie") or ""
    chk(st == 200 and all(x in ck for x in ("HttpOnly", "Secure", "SameSite=Strict")), "logowanie i ciasteczko")
    tok = ck.split("trxs=")[1].split(";")[0]
    chk(b"btnRadio" in req("GET", "/", cookie=tok)[1], "panel po zalogowaniu")
    chk(WS(cookie=tok, origin="https://obca.example").code == 403, "obca strona nie użyje sesji")
    w = WS(cookie=tok, origin="https://127.0.0.1:%d" % T)
    m = w.until(lambda o: o["t"] == "welcome")
    chk(bool(m) and m["local"] and m["server"], "administrator ma pełne prawa")
    chk("admin_pw" not in m["settings"], "skrót hasła nie trafia do panelu")
    chk(polish(m) == [], "powitanie po angielsku %s" % polish(m)[:3])
    # PTT, potem zmiana ustawień
    w.send({"t": "cmd", "c": "settings_set", "settings": {"admin_pw": "x", "server_mode": False, "callsign": "SP3WRO"}})
    m = w.until(lambda o: o["t"] == "settings")
    saved = json.load(open(home + "/.trxconsole/settings.json"))
    chk(m["settings"]["callsign"] == "SP3WRO" and saved["admin_pw"].startswith("pbkdf2$") and saved["server_mode"], "panel nie nadpisze hasła ani trybu")
    # telefon / zwykły port także z 127.0.0.1 wymaga PIN-u
    q = WS(tls=False)
    q.send({"t": "cmd", "c": "settings_set", "settings": {"callsign": "ZLY"}})
    q.send({"t": "hello", "pin": "000000", "lang": "en"})
    m = q.until(lambda o: o["t"] in ("auth_failed", "welcome"))
    chk(m and m["t"] == "auth_failed", "zwykły port wymaga PIN-u")
    q = WS(tls=False)
    q.send({"t": "hello", "pin": "123456", "lang": "en"})
    m = q.until(lambda o: o["t"] == "welcome")
    chk(bool(m) and not m["local"] and "settings" not in m and polish(m) == [], "telefon: PIN, bez ustawień, po angielsku")
    q.send({"t": "cmd", "c": "settings_set", "settings": {"callsign": "ZLY"}})
    m = q.until(lambda o: o["t"] == "error")
    chk(m and m["msg"] == "This function is available only on the PC", "telefon nie zmienia ustawień")
    pl = WS(tls=False, lang="pl")
    pl.send({"t": "hello", "pin": "123456"})
    m = pl.until(lambda o: o["t"] == "welcome")
    chk(bool(polish(m)), "drugi telefon w tym samym czasie po polsku")
    # zmiana hasła
    w.send({"t": "cmd", "c": "admin_pw_set", "old": "zle", "new": "nowe-haslo-22"})
    chk((w.until(lambda o: o["t"] == "error") or {}).get("msg") == "Wrong password", "zmiana hasła wymaga obecnego")
    w.send({"t": "cmd", "c": "admin_pw_set", "old": PW, "new": "nowe-haslo-22"})
    chk(bool(w.until(lambda o: o["t"] == "relogin")), "zmiana hasła")
    chk(req("GET", "/api/state", cookie=tok)[0] == 403, "stara sesja unieważniona")
    st, _, r = req("POST", "/login", json.dumps({"password": "nowe-haslo-22"}))
    tok = (r.getheader("Set-Cookie") or "trxs=;").split("trxs=")[1].split(";")[0]
    chk(st == 200, "logowanie nowym hasłem")
    # zatrzymanie usługi w trakcie nadawania
    w = WS(cookie=tok)
    w.until(lambda o: o["t"] == "welcome")
    w.send({"t": "cmd", "c": "ptt", "on": True})
    chk(bool(w.until(lambda o: o["t"] == "state" and o["s"].get("tx"))), "PTT z panelu serwera")
    pr.send_signal(signal.SIGTERM)
    off = w.until(lambda o: o["t"] == "state" and (o["s"].get("tx") is False or o["s"].get("ptt_source") == ""))
    chk(bool(off), "SIGTERM zwalnia PTT")
    chk(pr.wait(15) == 0, "czyste zakończenie")
    # blokada zgadywania
    pr = subprocess.Popen([sys.executable, HERE + "/trx_console.py", "--server"], env=env, stdout=open(home + "/log2", "w"), stderr=subprocess.STDOUT)
    time.sleep(6)
    codes = [req("POST", "/login?lang=en", json.dumps({"password": "zle%d" % i}))[1] for i in range(6)]
    chk(codes[-1].startswith(b"Too many"), "blokada po 5 złych hasłach")
    chk(req("POST", "/login", json.dumps({"password": "nowe-haslo-22"}))[0] == 403, "w czasie blokady nawet dobre hasło czeka")
finally:
    pr.terminate()
    pr.wait(15)
print("BŁĘDY: %d" % bad)
sys.exit(bool(bad))
