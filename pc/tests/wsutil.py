"""Wspólne narzędzia testów: uruchamianie programu i prosty klient WebSocket (tylko biblioteka standardowa)."""
import base64, http.client, json, os, socket, struct, subprocess, sys, time
HERE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")
_bad = 0


def chk(ok, name):
    global _bad
    _bad += not ok
    print("ok  " if ok else "BŁĄD", name, flush=True)


def done():
    print("BŁĘDY: %d" % _bad)
    sys.exit(bool(_bad))


def start(home, cfg, *args):
    os.makedirs(home + "/.trxconsole", exist_ok=True)
    f = home + "/.trxconsole/settings.json"
    if not os.path.exists(f):
        json.dump(dict({"rpt_auto": False, "wsjtx_enabled": False, "rigctld_enabled": False}, **cfg), open(f, "w"))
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
    def __init__(self, port, cookie=None, hello=True):
        self.s = socket.create_connection(("127.0.0.1", port), 8)
        h = "GET /ws?lang=en HTTP/1.1\r\nHost: 127.0.0.1:%d\r\nUpgrade: websocket\r\nConnection: Upgrade\r\nSec-WebSocket-Key: %s\r\nOrigin: http://127.0.0.1:%d\r\n" % (
            port, base64.b64encode(os.urandom(16)).decode(), port)
        self.s.sendall((h + ("Cookie: trxs=%s\r\n" % cookie if cookie else "") + "\r\n").encode())
        self.b = b""
        while b"\r\n\r\n" not in self.b:
            self.b += self.s.recv(4096)
        head, self.b = self.b.split(b"\r\n\r\n", 1)
        self.code = int(head.split()[1])
        if hello and self.code == 101:
            self.send(t="hello", kind="pc", lang="en", fft=False, audio=False)

    def send(self, **o):
        d, m = json.dumps(o).encode(), os.urandom(4)
        hdr = struct.pack("!BB", 0x81, 0x80 | len(d)) if len(d) < 126 else struct.pack("!BBH", 0x81, 0xFE, len(d))
        self.s.sendall(hdr + m + bytes(b ^ m[i % 4] for i, b in enumerate(d)))

    def _need(self, n, end):
        while len(self.b) < n:
            self.s.settimeout(max(0.01, end - time.time()))
            d = self.s.recv(65536)
            if not d:
                raise OSError("koniec")
            self.b += d

    def frame(self, end):
        """(rodzaj, dane); przekroczony czas nie gubi danych."""
        self._need(2, end)
        n, k = self.b[1] & 127, 2
        if n > 125:
            k = 4 if n == 126 else 10
            self._need(k, end)
            n = int.from_bytes(self.b[2:k], "big")
        self._need(k + n, end)
        op, d = self.b[0] & 15, self.b[k:k + n]
        self.b = self.b[k + n:]
        return op, d

    def until(self, f, t=15):
        end = time.time() + t
        try:
            while time.time() < end:
                op, d = self.frame(end)
                if op == 1:
                    o = json.loads(d)
                    if f(o):
                        return o
        except OSError:
            pass
        return None

    def count(self, t):
        """Bajty ramek binarnych wg pierwszego bajtu."""
        end, out = time.time() + t, {}
        try:
            while time.time() < end:
                op, d = self.frame(end)
                if op == 2:
                    out[d[0]] = out.get(d[0], 0) + len(d)
        except OSError:
            pass
        return out
