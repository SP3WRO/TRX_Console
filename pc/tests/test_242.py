"""Nowości 2.4.2: Opus, nagrywanie, ochrona SWR, kopia ustawień, wersje, WSJT-X/log na PC z radiem na serwerze."""
import http.client, io, json, math, os, signal, socket, struct, subprocess, sys, tempfile, time, wave
HERE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")
sys.path.insert(0, HERE)
sys.argv = sys.argv[:1]
from trx import backup, opus, update, webauth
from trx.settings import DEFAULTS
from wsutil import WS, chk, start, wait, req, done

PW, SP, ST, PC, RIG = "tajne-haslo-1", 7941, 7942, 7951, 7953

# ---- bez uruchamiania programu
chk(update.newer("v2.10.0", "2.9.9") and not update.newer("2.4.2", "2.4.2") and not update.newer("śmieć", "2.4.2") and not update.newer("2.4.1", "2.4.2"), "porównanie wersji")
s = dict(DEFAULTS, remote_pin="123456", admin_pw="x", callsign="SP3WRO", freq_names={"145600000": "SR3WR"})
e = json.loads(json.dumps(backup.export(s, "2.4.2")))
chk("123456" not in json.dumps(e) and not {"remote_pin", "admin_pw", "server_mode", "http_port"} & set(e["settings"]), "kopia bez PIN-u i hasła")
r = backup.read(e)
chk(r["callsign"] == "SP3WRO" and r["freq_names"] == {"145600000": "SR3WR"}, "kopia wczytana z powrotem")
e["settings"].update(admin_pw="zly", remote_pin="1", server_mode=True, max_tx_s="dużo", remote_enabled=1, obce=1, memories=[{"f": "x"}, {"f": 7e6, "m": "LSB"}],
                     link_servers=[{"host": "a b", "port": 1, "fp": "00"}])
r = backup.read(e)
chk(not {"admin_pw", "remote_pin", "server_mode", "max_tx_s", "remote_enabled", "obce"} & set(r) and r["memories"][0] is None and r["memories"][1]["f"] == 7000000
    and r["link_servers"] == [], "błędne i niedozwolone pola pominięte")
for bad in ([], {}, {"type": "inny", "settings": {}}):
    try:
        backup.read(bad); chk(False, "obcy plik")
    except ValueError:
        pass
chk(opus.available, "libopus jest")
enc, dec = opus.Encoder(), opus.Decoder()
pcm = b"".join(struct.pack("<h", int(9000 * math.sin(2 * math.pi * 800 * i / 12000))) for i in range(24000))
pk = [p for i in range(0, len(pcm), 480) for p in enc.feed(pcm[i:i + 480])]
out = b"".join(map(dec.decode, pk))
v = struct.unpack("<%dh" % (len(out) // 2), out)
rms = math.sqrt(sum(x * x for x in v[4000:]) / len(v[4000:]))
chk(len(pk) == 50 and abs(rms / (9000 / math.sqrt(2)) - 1) < 0.1, "Opus: %d ramek, poziom %.2f" % (len(pk), rms / (9000 / math.sqrt(2))))
chk(dec.decode(b"\xff\xff\xff") is not None, "uszkodzona ramka nie wywraca programu")


class Rig:
    def __init__(self, port=RIG):
        self.s = socket.create_connection(("127.0.0.1", port), 5); self.s.settimeout(6); self.f = self.s.makefile("rb")

    def q(self, c, n=1):
        self.s.sendall(c.encode() + b"\n")
        return [self.f.readline().decode().strip() for _ in range(n)]


hs, hp = tempfile.mkdtemp(), tempfile.mkdtemp()
srv = start(hs, {"port": "SIM:FT-991A", "model": "FT-991A", "http_port": SP, "https_port": ST, "remote_pin": "123456", "admin_pw": webauth.make_hash(PW), "update_check": False}, "--server")
pc = start(hp, {"port": "SIM:FT-891", "model": "FT-891", "http_port": PC, "rigctld_enabled": True, "rigctld_port": RIG, "update_check": False}, "--headless")
try:
    wait(ST); wait(PC)
    # ---- telefon: Opus i PCM
    size = {}
    for codecs in ([], ["opus"]):
        a = WS(SP, hello=False)
        a.send(t="hello", kind="android", pin="123456", audio=True, fft=False, lang="pl", codecs=codecs)
        m = a.until(lambda o: o["t"] == "welcome")
        n = a.count(4)
        size[bool(codecs)] = (sum(n.values()) / 4 * 8 / 1000, set(n))
        a.s.close()
    chk(size[False][1] == {1} and size[True][1] == {4}, "bez Opus idzie PCM, z Opus tylko Opus")
    chk(size[True][0] < size[False][0] / 5, "dźwięk %.0f -> %.0f kb/s" % (size[False][0], size[True][0]))
    # ---- nagrywanie i kopia na PC
    w = WS(PC)
    w.until(lambda o: o["t"] == "welcome")
    w.send(t="cmd", c="audio_start"); w.until(lambda o: o["t"] == "state" and o["s"].get("audio") == "sim")
    w.send(t="cmd", c="rec", on=True)
    chk(bool(w.until(lambda o: o["t"] == "state" and o["s"].get("rec"))), "nagrywanie włączone")
    time.sleep(3); items = json.loads(req(PC, "GET", "/api/rec")[1])["items"]
    chk(len(items) == 1 and items[0]["s"] >= 1, "plik rośnie w trakcie")
    f = "/api/rec/" + items[0]["file"]
    chk(req(PC, "DELETE", f)[0] == 400, "trwającego nagrania nie można usunąć")
    w.send(t="cmd", c="rec", on=False); w.until(lambda o: o["t"] == "state" and o["s"].get("rec") is False)
    st, b, r = req(PC, "GET", f)
    x = wave.open(io.BytesIO(b))
    chk(st == 200 and x.getframerate() == 12000 and 2.5 < x.getnframes() / 12000 < 5 and any(x.readframes(20000)) and "MHz_" in f, "WAV poprawny: " + items[0]["file"])
    chk(req(PC, "GET", "/api/rec/..%2fsettings.json")[0] == 404 and req(PC, "GET", "/api/rec/../../settings.json")[0] == 404, "nie da się pobrać innego pliku")
    chk(req(SP, "GET", "/api/rec")[0] != 200 and req(SP, "GET", "/api/settings")[0] != 200, "na zwykłym porcie serwera nagrań i kopii nie ma")
    chk(req(PC, "DELETE", f)[0] == 200 and not json.loads(req(PC, "GET", "/api/rec")[1])["items"], "nagranie usunięte")
    st, b, r = req(PC, "GET", "/api/settings")
    chk(st == 200 and "attachment" in r.getheader("Content-Disposition"), "kopia do pliku")
    d = json.loads(b); d["settings"]["callsign"] = "SP3ZBZ"
    chk(req(PC, "POST", "/api/settings", json.dumps(d))[0] == 200 and b"SP3ZBZ" in req(PC, "GET", "/api/settings")[1], "kopia wczytana")
    chk(req(PC, "POST", "/api/settings?lang=en", "nie json")[1] == b"This is not a TRX Console settings backup", "zły plik odrzucony")
    chk(req(PC, "POST", "/api/settings", json.dumps(d), {"Origin": "https://zla.example"})[0] == 403, "obca strona nie podmieni ustawień")

    # ---- SWR
    def ptt(on):
        w.send(t="cmd", c="ptt", on=on)
    ptt(True); chk(bool(w.until(lambda o: o["t"] == "state" and o["s"].get("tx"))), "nadawanie")
    for _ in range(6):
        w.send(t="cmd", c="ptt_keepalive"); time.sleep(0.3)
    w.send(t="cmd", c="cat_raw", x="ZZS150")
    t0 = time.time()
    got = None
    while time.time() - t0 < 6 and not got:
        w.send(t="cmd", c="ptt_keepalive")
        got = w.until(lambda o: o["t"] == "state" and o["s"].get("swr_trip"), 0.4)
    chk(bool(got), "SWR %s przerywa po %.1f s" % ((got or {}).get("s", {}).get("swr_trip"), time.time() - t0))
    time.sleep(1); st = json.loads(req(PC, "GET", "/api/state")[1])
    chk(not st["tx"] and not st["ptt_source"], "radio wróciło na odbiór")
    ptt(True); m = w.until(lambda o: o["t"] == "ptt_refused")
    chk(m and "UNBLOCK" in m["msg"], "PTT zablokowane do potwierdzenia")
    g = Rig(); chk(g.q("T 1") != ["RPRT 0"], "WSJT-X też zablokowany"); g.s.close()
    w.send(t="cmd", c="settings_set", settings={"swr_limit": 0})
    chk(bool(w.until(lambda o: o["t"] == "state" and o["s"].get("swr_trip") == 0)), "wyłączenie ochrony zdejmuje blokadę")
    ptt(True)
    for _ in range(8):
        w.send(t="cmd", c="ptt_keepalive"); time.sleep(0.3)
    x = json.loads(req(PC, "GET", "/api/state")[1])
    chk(x["tx"] and x["swr"] > 4 and not x["swr_trip"], "ochrona wyłączona: nadaje mimo SWR %.1f" % x["swr"])
    ptt(False); w.send(t="cmd", c="settings_set", settings={"swr_limit": 3})
    w.send(t="cmd", c="cat_raw", x="ZZS30"); w.send(t="cmd", c="swr_reset"); w.until(lambda o: o["t"] == "state" and o["s"].get("swr_trip") == 0)
    ptt(True); chk(bool(w.until(lambda o: o["t"] == "state" and o["s"].get("tx"))), "po odblokowaniu nadaje")
    ptt(False); w.until(lambda o: o["t"] == "state" and o["s"].get("tx") is False)

    # ---- WSJT-X na PC, radio na serwerze
    g = Rig(); g.q("F 14074000"); time.sleep(.5)
    chk(json.loads(req(PC, "GET", "/api/state")[1])["freq_a"] == 14074000, "rigctld steruje radiem lokalnym")
    w.send(t="cmd", c="settings_set", settings={"link_rig": True})
    w.send(t="cmd", c="link_open", addr="127.0.0.1:%d" % ST)
    m = w.until(lambda o: o["t"] == "link_ask")
    w.send(t="cmd", c="link_open", addr="127.0.0.1:%d" % ST, trust=m["fp"])
    tp = int(w.until(lambda o: o["t"] == "link")["url"].split(":")[2].split("/")[0])
    tok = req(tp, "POST", "/login", json.dumps({"password": PW}))[2].getheader("Set-Cookie").split("trxs=")[1].split(";")[0]
    c = http.client.HTTPConnection("127.0.0.1", tp, timeout=5)
    c.request("GET", "/rigctl", headers={"Upgrade": "trx-rigctl", "Connection": "Upgrade", "Cookie": "trxs=" + tok})
    chk(c.getresponse().status == 403, "strona WWW nie sięgnie do rigctl przez tunel")
    w.s.close()
    p = WS(tp, tok); p.until(lambda o: o["t"] == "welcome")
    time.sleep(2)
    try:
        dead = not g.q("f")[0]
    except OSError:
        dead = True
    chk(dead, "stare połączenie zamknięte przy zmianie radia")
    g = Rig(); chk(g.q("F 7074000") == ["RPRT 0"], "rozkaz przyjęty"); time.sleep(.5)
    chk(g.q("f") == ["7074000"], "odczyt z serwera")
    chk(json.loads(req(PC, "GET", "/api/state")[1])["freq_a"] == 14074000, "radio lokalne nietknięte")
    b = json.loads(req(tp, "GET", "/__link/state")[1])
    chk(not b["bad"] and "1" in b["text"], "pasek: " + b["text"])
    h = Rig(); h.q("f")                              # drugi program (log)
    chk(g.q("T 1") == ["RPRT 0"] and bool(p.until(lambda o: o["t"] == "state" and o["s"].get("tx"))), "PTT z WSJT-X na serwerze")
    h.s.shutdown(2); h.s.close(); time.sleep(1.5)
    chk(g.q("t") == ["1"], "zamknięcie logu nie przerywa nadawania")
    t0 = time.time(); g.s.shutdown(2); g.s.close()
    chk(bool(p.until(lambda o: o["t"] == "state" and o["s"].get("tx") is False, 6)), "zamknięcie WSJT-X zwalnia PTT (%.1f s)" % (time.time() - t0))
    g = Rig(); g.q("T 1"); p.until(lambda o: o["t"] == "state" and o["s"].get("tx"))
    t0 = time.time(); pc.send_signal(signal.SIGSTOP)      # PC zawisł: połączenia są otwarte, ale nikt nie odpowiada
    q = WS(SP, hello=False); q.send(t="hello", kind="android", pin="123456", audio=False, fft=False)
    q.until(lambda o: o["t"] == "welcome")
    ok = q.until(lambda o: o["t"] == "state" and o["s"].get("tx") is False, 6)
    chk(bool(ok) and time.time() - t0 < 5, "zawieszony PC: PTT zwolnione po %.1f s" % (time.time() - t0))
    pc.send_signal(signal.SIGCONT); time.sleep(3)
    p.s.close()
    w = WS(PC); w.until(lambda o: o["t"] == "welcome"); time.sleep(1)
    g = Rig(); chk(g.q("f") == ["14074000"], "po powrocie rigctld znów steruje radiem lokalnym")
finally:
    for x in (srv, pc):
        x.send_signal(signal.SIGCONT); x.terminate(); x.wait(15)
done()
