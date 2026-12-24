"""Test całego programu 2.1 na symulatorze FT-991A: dostęp, PTT, nazwy, przesunięcia, menu, ponowne łączenie.
Uruchomienie z katalogu pc:  python tests/test_21.py   (używa tymczasowego katalogu ustawień i portu 7911)"""
import asyncio, base64, json, os, struct, sys, tempfile, time
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
os.environ["HOME"] = os.environ["APPDATA"] = tempfile.mkdtemp()
from trx import core as C, repeaters, settings
PORT = 7911
bad = 0
def check(name, ok, info=""):
    global bad
    bad += not ok
    print("%-4s %s %s" % ("ok" if ok else "BŁĄD", name, info))

RXF = """<rxf><repeaters>%s</repeaters></rxf>""" % "".join(
    '<repeater><qra>%s</qra><status>WORKING</status><mode>%s</mode><qrg type="tx">%s</qrg><qrg type="rx">%s</qrg>'
    '<ctcss type="rx">%s</ctcss><qth>%s</qth><location><latitude>%s</latitude><longitude>%s</longitude></location></repeater>' % r
    for r in [("SR3WR", "FM", "439.1250", "431.5250", "110.9", "Wronki", 52.71, 16.38),
              ("SR9XX", "FM", "439.1250", "431.5250", "88.5", "Krakow", 50.06, 19.94),
              ("SR3AA", "FM", "145.7125", "145.1125", "94.8", "Pila", 53.15, 16.74),
              ("SR3CB", "FM", "145.7750", "438.6750", "94.8", "Oborniki", 52.65, 16.81),
              ("SR3DM", "MOTOTRBO", "439.1250", "431.5250", "", "Szamotuly", 52.70, 16.39)])

class WS:
    def __init__(s): s.q = asyncio.Queue(); s.state = {}; s.status = ""
    async def open(s, host="127.0.0.1", hdr="", hosth=None):
        s.r, s.w = await asyncio.open_connection(host, PORT)
        s.w.write(("GET /ws HTTP/1.1\r\nHost: %s\r\nUpgrade: websocket\r\nConnection: Upgrade\r\nSec-WebSocket-Key: %s\r\n%s\r\n"
                   % (hosth or "%s:%d" % (host, PORT), base64.b64encode(os.urandom(16)).decode(), hdr)).encode())
        s.status = (await s.r.readuntil(b"\r\n\r\n")).decode().split()[1]
        if s.status == "101": s.t = asyncio.create_task(s.loop())
        return s
    async def loop(s):
        try:
            while True:
                h = await s.r.readexactly(2); n = h[1] & 127
                if n == 126: n = struct.unpack("!H", await s.r.readexactly(2))[0]
                elif n == 127: n = struct.unpack("!Q", await s.r.readexactly(8))[0]
                d = await s.r.readexactly(n)
                if h[0] & 15 == 1:
                    m = json.loads(d)
                    if m["t"] == "welcome": s.state.update(m["state"])
                    if m["t"] == "state": s.state.update(m["s"])
                    else: s.q.put_nowait(m)
        except Exception: s.q.put_nowait({"t": "closed"})
    def send(s, **o):
        d = json.dumps(o).encode(); m = os.urandom(4)
        h = bytes([0x81]) + (bytes([0x80 | len(d)]) if len(d) < 126 else bytes([0xFE]) + struct.pack("!H", len(d)))
        s.w.write(h + m + bytes(b ^ m[i % 4] for i, b in enumerate(d)))
    async def wait(s, *types, t=25):
        end = time.time() + t
        while time.time() < end:
            try: m = await asyncio.wait_for(s.q.get(), end - time.time())
            except asyncio.TimeoutError: return None
            if m["t"] in types: return m
    async def tool(s, op, **k):
        s.send(t="tool", op=op, rid=1, **k); m = await s.wait("tool", t=60)
        return m["error"] or m["data"]

async def main():
    async def until(f, t=5):
        e = time.time() + t
        while time.time() < e:
            if f(): return True
            await asyncio.sleep(.05)
        return False
    web = os.path.join(os.path.dirname(__file__), "..", "web")
    repeaters.save_cache(RXF.encode(), "test.xml")
    core = C.Core(web)
    core.settings.update({"http_port": PORT, "port": "SIM:FT-991A", "remote_enabled": True, "locator": "JO82ER", "rigctld_port": 7912,
                          "wsjtx_enabled": False, "rpt_auto": False, "remote_pin": "123456"})
    C.HttpServer  # noqa
    await core.start()
    lan = (core.lan_addresses() or ["127.0.0.1"])[0]
    # --- dostęp
    a = await WS().open(hdr="Origin: http://zla-strona.example\r\n"); check("obca strona WWW odrzucona", a.status == "403")
    a = await WS().open(hosth="zla-strona.example"); check("obcy Host odrzucony", a.status == "403")
    pc = await WS().open(hdr="Origin: http://127.0.0.1:%d\r\n" % PORT); check("własny panel wpuszczony", pc.status == "101")
    await until(lambda: pc.state.get("connected"))
    ph = await WS().open(lan); ph.send(t="hello", pin="123456", name="tel", kind="android")
    check("telefon z dobrym PIN", (await ph.wait("welcome", "auth_failed", "closed"))["t"] == "welcome")
    res = [core.pin_error("10.0.0.9", "%06d" % i) for i in range(6)]
    check("blokada po 5 błędnych PIN", "Za dużo" in res[5] and "Za dużo" in core.pin_error("10.0.0.9", "123456"))
    check("telefon ze znanym PIN działa dalej", core.pin_error(lan, "123456") is None)
    # --- nazwy
    sim = core.cat.ser
    pc.send(t="cmd", c="freq", hz=439125000); pc.send(t="cmd", c="mode", m="FM")
    await until(lambda: (pc.state.get("name_a") or {}).get("name") == "SR3WR")
    n = pc.state.get("name_a"); check("nazwa przy częstotliwości", bool(n) and n["name"] == "SR3WR" and n["side"] == "out" and n["km"] < 10, n)
    check("nazwa także w telefonie", ph.state.get("name_a") == n)
    check("limit mocy 50 W na 70 cm", pc.state.get("pwr_max") == 50)
    pc.send(t="cmd", c="freq", hz=431525000); await until(lambda: (pc.state.get("name_a") or {}).get("side") == "in")
    check("rozpoznane wejście", (pc.state.get("name_a") or {}).get("side") == "in")
    pc.send(t="cmd", c="freq", hz=439130000); check("po przestrojeniu nazwa znika", await until(lambda: pc.state.get("name_a") is None))
    pc.send(t="cmd", c="freq_name", hz=439130000, name="Lokalna"); check("własna nazwa", await until(lambda: (pc.state.get("name_a") or {}).get("name") == "Lokalna"))
    # --- pamięci M1-M6
    pc.send(t="cmd", c="freq", hz=439125000); await until(lambda: (pc.state.get("name_a") or {}).get("name") == "SR3WR")
    pc.send(t="cmd", c="mem_store", i=0); await until(lambda: (pc.state.get("memories") or [None])[0])
    check("M1 pamięta nazwę", pc.state["memories"][0].get("n") == "SR3WR", pc.state["memories"][0])
    # --- lista, strojenie, przesunięcia
    d = await pc.tool("rpt_list", bands=["2", "70cm"], locator="JO82ER", max_km=100)
    ids = {r["call"]: r["id"] for r in d["items"]}; check("lista", set(ids) == {"SR3WR", "SR3AA", "SR3CB"}, ids)
    ex = getattr(sim, "ex", None) or sim.s.get("ex")
    before = await pc.tool("rpt_offsets")
    c = await pc.tool("rpt_check", ids=list(ids.values()))
    check("przesunięcia przed wysłaniem", c["cross"] == ["SR3CB"] and {x["key"]: x["need"] for x in c["bands"]} == {"144": 600, "430": 7600}, (before, c))
    d = await pc.tool("rpt_send", ids=list(ids.values()), start="020", offsets={"430": 7600, "144": 600})
    check("wysłanie do radia", len(d["results"]) == 2 and all(x["ok"] for x in d["results"]), d if isinstance(d, str) else d["results"])
    r = await asyncio.get_running_loop().run_in_executor(None, core.cat.ask, "EX083;"); check("w radiu 7600 kHz", r == "EX08307600;", r)
    ph.send(t="tool", op="rpt_list", rid=1, bands=["70cm"], locator="JO82ER", max_km=100); d = (await ph.wait("tool"))["data"]
    d = await ph.tool("rpt_tune", id=d["items"][0]["id"]); check("telefon: strojenie na przemiennik", d["call"] == "SR3WR" and not d["warn"], d)
    check("shift i ton ustawione", await until(lambda: pc.state.get("rpt_shift") == 2 and pc.state.get("tone_mode") == 2))
    # --- tryb pamięci
    await pc.tool("mem_recall", ch="020"); ok = await until(lambda: (pc.state.get("name_a") or {}).get("src") == "mem")
    check("nazwa kanału z radia", ok and bool(pc.state["name_a"]["name"]), pc.state.get("name_a"))
    await pc.tool("cat_item_set", id="vm")
    # --- menu
    p = await pc.tool("remote_plan"); check("plan pracy zdalnej", len(p["items"]) == 8, [(x["key"], x["now"], x["to"]) for x in p["items"]])
    old = {x["key"]: x["raw"] for x in p["items"]}
    r = await pc.tool("remote_apply"); p = await pc.tool("remote_plan"); check("zastosowany", r == {"failed": []} and all(x["raw"] == x["want"] for x in p["items"]), r)
    r = await pc.tool("remote_restore"); p = await pc.tool("remote_plan"); check("przywrócony", {x["key"]: x["raw"] for x in p["items"]} == old, r)
    # --- PTT
    while not ph.q.empty(): ph.q.get_nowait()
    ph.send(t="cmd", c="ptt", on=True); check("PTT z telefonu", await until(lambda: sim.s["tx"] == 1))
    pc.send(t="cmd", c="ptt", on=True); m = await pc.wait("ptt_refused", t=3); check("drugie źródło odrzucone", bool(m), m)
    pc.send(t="cmd", c="ptt", on=False); await asyncio.sleep(.4); check("puszczenie na PC nie przerywa telefonu", sim.s["tx"] == 1)
    check("brak keepalive zwalnia nadajnik", await until(lambda: sim.s["tx"] == 0, 4))
    core.settings["allow_remote_ptt"] = False
    os.makedirs(core.voice.folder, exist_ok=True)
    import wave
    w = wave.open(core.voice.path(1), "wb"); w.setnchannels(1); w.setsampwidth(2); w.setframerate(12000); w.writeframes(b"\0\0" * 12000); w.close()
    ph.send(t="cmd", c="voice_tx", slot=1); ph.send(t="cmd", c="action", a="atu_tune"); await asyncio.sleep(1)
    check("VOICE CQ z telefonu zablokowane", sim.s["tx"] == 0 and not core.voice.busy())
    core.audio.stop(); pc.send(t="cmd", c="voice_tx", slot=1); await asyncio.sleep(.8)
    check("VOICE CQ bez audio nie kluczuje", sim.s["tx"] == 0 and "brak wyjścia" in pc.state.get("cq_error", ""), pc.state.get("cq_error"))
    core.tools_busy = "mem_write"; pc.send(t="cmd", c="ptt", on=True); await asyncio.sleep(.4); check("PTT w trakcie zapisu pamięci odrzucone", sim.s["tx"] == 0)
    f0 = sim.s["fa"]; pc.send(t="cmd", c="freq", hz=145500000); await asyncio.sleep(.4); check("strojenie w trakcie zapisu wstrzymane", sim.s["fa"] == f0); core.tools_busy = ""
    # --- ponowne łączenie
    def boom(*a): raise OSError("odłączono")
    sim.write = boom; sim.read = boom
    check("utrata portu wykryta", await until(lambda: not core.cat.connected, 6))
    check("ponowne połączenie", await until(lambda: core.cat.connected, 10))
    # radio wyłączone przy starcie programu, włączone później; telefon łączy się dopiero po tym
    core.cat.disconnect(); core.want_conn = False
    good = core.cat.connect
    def off(*x, **k): raise C.CatError("brak odpowiedzi radia")
    core.cat.__dict__["connect"] = off
    await core.loop.run_in_executor(None, core._connect, "SIM:FT-991A", 0, "auto", 1)
    core.cat.__dict__["connect"] = good
    core.want_conn = True; await until(lambda: core.cat.connected, 15); await asyncio.sleep(.5)
    ph2 = await WS().open(lan); ph2.send(t="hello", pin="123456", name="tel2", kind="android"); await ph2.wait("welcome")
    check("telefon po późniejszym włączeniu radia widzi połączenie", ph2.state.get("connected") is True and not ph2.state.get("error"),
          (ph2.state.get("connected"), ph2.state.get("error"), ph2.state.get("waiting")))
    pc.send(t="cmd", c="disconnect"); await until(lambda: not core.cat.connected); await asyncio.sleep(5); check("po „Rozłącz” nie łączy sam", not core.cat.connected)
    await core.shutdown()
    print("BŁĘDY:", bad)
asyncio.run(main())
os._exit(bad > 0)
