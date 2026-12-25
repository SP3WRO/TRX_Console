"""Program na PC -> tunel -> serwer Linux: certyfikat, logowanie, PTT, odporność na obce strony. Tylko biblioteka standardowa."""
import base64, http.client, json, os, signal, socket, struct, subprocess, sys, tempfile, time
HERE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")
sys.path.insert(0, HERE)
from trx import webauth

PW, SP, ST, PC = "tajne-haslo-1", 7921, 7922, 7931
bad = 0


def chk(ok, name):
    global bad
    bad += not ok
    print("ok  " if ok else "BŁĄD", name, flush=True)


def start(home, cfg, *args):
    os.makedirs(home + "/.trxconsole", exist_ok=True)
    f = home + "/.trxconsole/settings.json"
    if not os.path.exists(f):
        json.dump(dict({"port": "SIM", "rpt_auto": False, "wsjtx_enabled": False, "rigctld_enabled": False}, **cfg), open(f, "w"))
    return subprocess.Popen([sys.executable, HERE + "/trx_console.py", *args], env=dict(os.environ, HOME=home, LANG="en_US.UTF-8"),
                            stdout=open(home + "/log", "a"), stderr=subprocess.STDOUT)


def wait(port):
    for _ in range(80):
        try:
            socket.create_connection(("127.0.0.1", port), 1).close()
            time.sleep(2)
            return
        except OSError:
            time.sleep(0.3)


def req(port, method, path, body=None, headers=None):
    c = http.client.HTTPConnection("127.0.0.1", port, timeout=12)
    c.request(method, path, body, headers or {})
    r = c.getresponse()
    return r.status, r.read(), r


class WS:
    def __init__(self, port, cookie=None, origin=None):
        self.s = socket.create_connection(("127.0.0.1", port), 8)
        h = "GET /ws?lang=en HTTP/1.1\r\nHost: 127.0.0.1:%d\r\nUpgrade: websocket\r\nConnection: Upgrade\r\nSec-WebSocket-Key: %s\r\nOrigin: %s\r\n" % (
            port, base64.b64encode(os.urandom(16)).decode(), origin or "http://127.0.0.1:%d" % port)
        self.s.sendall((h + ("Cookie: trxs=%s\r\n" % cookie if cookie else "") + "\r\n").encode())
        self.f = self.s.makefile("rb")
        self.code = int(self.f.readline().split()[1])
        while self.f.readline().strip():
            pass

    def send(self, **o):
        d, m = json.dumps(o).encode(), os.urandom(4)
        hdr = struct.pack("!BB", 0x81, 0x80 | len(d)) if len(d) < 126 else struct.pack("!BBH", 0x81, 0xFE, len(d))
        self.s.sendall(hdr + m + bytes(b ^ m[i % 4] for i, b in enumerate(d)))

    def until(self, f, t=15):
        end = time.time() + t
        self.s.settimeout(t)
        try:
            while time.time() < end:
                a, b = self.f.read(2)
                n = b & 127
                if n > 125:
                    n = int.from_bytes(self.f.read(2 if n == 126 else 8), "big")
                d = self.f.read(n)
                if a & 15 == 1 and f(json.loads(d)):
                    return json.loads(d)
        except (OSError, ValueError):
            pass
        return None


hs, hp = tempfile.mkdtemp(), tempfile.mkdtemp()
srv = start(hs, {"model": "IC-7300", "http_port": SP, "https_port": ST, "remote_pin": "123456", "admin_pw": webauth.make_hash(PW), "callsign": "SP3WRO"}, "--server")
pc = start(hp, {"model": "FT-991A", "http_port": PC}, "--headless")
try:
    wait(ST); wait(PC)
    w = WS(PC)
    w.until(lambda o: o["t"] == "welcome")
    kinds = ("link", "link_ask", "link_fail")

    def link(**k):
        w.send(t="cmd", c="link_open", **k)
        return w.until(lambda o: o["t"] in kinds) or {}
    chk(link(addr="to nie adres")["t"] == "link_fail", "zły adres odrzucony")
    chk("not responding" in link(addr="127.0.0.1:1")["msg"], "brak serwera: czytelny komunikat po angielsku")
    chk("no TRX Console server" in link(addr="127.0.0.1:%d" % PC).get("msg", "no TRX Console server"), "zwykły program to nie serwer")
    w.send(t="cmd", c="link_search")
    m = w.until(lambda o: o["t"] == "link_list")
    chk(m is not None and all(x["port"] == ST for x in m["raw"]), "wyszukiwanie (%d znalezionych)" % len(m["raw"] if m else []))
    m = link(addr="127.0.0.1:%d" % SP, name="Dom")          # port telefonu -> sam znajduje HTTPS
    chk(m["t"] == "link_ask" and m["port"] == ST and not m["changed"], "pierwsze połączenie pyta o certyfikat")
    info = subprocess.run([sys.executable, HERE + "/trx_console.py", "--server", "--info"], env=dict(os.environ, HOME=hs), capture_output=True, text=True).stdout
    chk(m["x"] in info, "odcisk zgadza się z „trxconsole info”")
    chk(link(addr="127.0.0.1:%d" % ST, trust="00")["t"] == "link_ask", "zły odcisk nie wystarcza")
    m = link(addr="127.0.0.1:%d" % ST, trust=m["fp"], name="Dom")
    chk(m["t"] == "link", "połączono")
    tp = int(m["url"].split(":")[2].split("/")[0])
    st, b, r = req(tp, "GET", "/")
    chk(st == 200 and b'id="pw"' in b and b"/__link/bar.js" in b, "strona logowania z paskiem powrotu")
    chk(b"Dom" in req(tp, "GET", "/__link/bar.js")[1], "pasek z nazwą serwera")
    chk(req(tp, "GET", "/", headers={"Host": "zla.example"})[0] == 403, "obca nazwa hosta odrzucona")
    chk(req(tp, "POST", "/login", "{}", {"Origin": "https://zla.example"})[0] == 403, "obca strona odrzucona")
    chk(WS(tp).code == 403, "tunel nie omija logowania")
    chk(req(tp, "POST", "/login?lang=en", json.dumps({"password": "zle"}))[1] == b"Wrong password", "złe hasło")
    st, _, r = req(tp, "POST", "/login", json.dumps({"password": PW}), {"Origin": "http://127.0.0.1:%d" % tp})
    ck = r.getheader("Set-Cookie") or ""
    chk(st == 200 and "HttpOnly" in ck and "Secure" not in ck, "logowanie przez tunel")
    tok = ck.split("trxs=")[1].split(";")[0]
    chk(WS(tp, tok, "https://zla.example").code == 403, "obca strona nie użyje sesji")
    v = WS(tp, tok)
    m = v.until(lambda o: o["t"] == "welcome")
    chk(m and m["server"] and m["local"] and m["profile"]["model"] == "IC-7300", "panel serwera: IC-7300")
    big = os.urandom(300000)
    st, b, _ = req(tp, "POST", "/api/voice/9?lang=en", big, {"Cookie": "trxs=" + tok})
    chk(st in (400, 404), "duże wysyłanie przechodzi przez tunel (%d)" % st)
    # zniknięcie panelu w trakcie nadawania
    q = WS(tp, tok)
    q.until(lambda o: o["t"] == "welcome")
    v.send(t="cmd", c="ptt", on=True)
    chk(bool(q.until(lambda o: o["t"] == "state" and o["s"].get("tx"))), "PTT przez tunel")
    t0 = time.time()
    v.s.shutdown(socket.SHUT_RDWR); v.s.close()
    ok = q.until(lambda o: o["t"] == "state" and o["s"].get("tx") is False, 8)
    chk(bool(ok) and time.time() - t0 < 4, "zamknięcie okna zwalnia PTT (%.1f s)" % (time.time() - t0))
    # serwer wyłączony, potem z innym certyfikatem
    srv.send_signal(signal.SIGTERM); srv.wait(15)
    st, b, _ = req(tp, "GET", "/")
    chk(st == 502 and b"No connection to the server" in b and b"refresh" in b, "serwer wyłączony: strona czeka")
    os.remove(hs + "/.trxconsole/server.crt"); os.remove(hs + "/.trxconsole/server.key")
    srv = start(hs, {}, "--server"); wait(ST)
    st, b, _ = req(tp, "POST", "/login", json.dumps({"password": PW}))
    chk(st == 502, "po zmianie certyfikatu hasło nie jest wysyłane")
    chk(b"certificate has changed" in req(tp, "GET", "/")[1], "ostrzeżenie o zmianie certyfikatu")
    m = link(addr="127.0.0.1:%d" % ST)
    chk(m["t"] == "link_ask" and m["changed"], "ponowne pytanie po zmianie certyfikatu")
    s = json.load(open(hp + "/.trxconsole/settings.json"))
    chk(s["link_servers"][0]["name"] == "Dom" and PW not in json.dumps(s), "serwer zapamiętany, hasło nie")
    w.send(t="cmd", c="link_forget", host="127.0.0.1", port=ST)
    chk((w.until(lambda o: o["t"] == "settings") or {}).get("settings", {}).get("link_servers") == [], "usunięcie z listy")
finally:
    for p in (srv, pc):
        p.terminate()
        p.wait(15)
print("BŁĘDY: %d" % bad)
sys.exit(bool(bad))
