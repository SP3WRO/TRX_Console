"""Icom i Kenwood: każdy model na symulatorze – strojenie, tryby, przyciski, PTT, pamięci, okno RADIO."""
import sys, time, os
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
from trx import rigs, rigs_ik
from trx.cat import Radio
from trx.iktools import EngineTools


def wait(f, t=2.5):
    e = time.time() + t
    while time.time() < e:
        if f():
            return True
        time.sleep(0.01)
    return False


def run(m):
    bad = []
    ev = []
    r = Radio(on_change=lambda d: ev.append(d))
    r.poll_interval = 0.01
    T = EngineTools(r, lambda d: None)
    want_caps = {k: bool(v) for k, v in rigs.PROFILES[m]["caps"].items()}
    r.connect("SIM", 0, m)
    sim = r.engine.ser
    wrong = set()                                # polecenia niezgodne z instrukcją (sprawdza symulator)
    p = r.profile
    chk = lambda ok, t: bad.append(t) if not ok else None
    chk(not p["unsupported"], "odrzucone: %s" % sorted(p["unsupported"]))
    chk({k: bool(v) for k, v in p["caps"].items()} == want_caps, "caps zmienione")
    chk(r.state.get("freq_a", 0) > 0 and r.state.get("mode_a") in p["modes"], "brak częstotliwości/trybu %s" % r.state.get("mode_a"))
    get = lambda: r.engine.call(lambda: None)
    for b in p["bands"]:
        r.set_band(b[0]); get()
        r.engine._hold.clear()
        chk(wait(lambda: r.state["band"] == b[0] and r.state["freq_a"] == b[3]), "pasmo %s -> %s" % (b[0], r.state.get("freq_a")))
        time.sleep(0.03)
        chk(r.state["freq_a"] == b[3], "pasmo %s nie utrzymane" % b[0])
    home = next((b for b in p["bands"] if b[0] in ("20", "2", "6", "70cm")), p["bands"][0])
    r.set_freq(home[3]); get()
    for md in p["modes"]:
        r.set_mode(md); get(); r.engine._hold.clear(); time.sleep(0.02)
        chk(wait(lambda: r.state["mode_a"] == md), "tryb %s -> %s" % (md, r.state["mode_a"]))
    r.set_mode("FM" if "FM" in p["modes"] else "USB"); get()
    c = p["caps"]
    if c["vfo_b"]:
        r.set_freq(home[3] + 25_000, "B"); get(); r.engine._hold.clear(); time.sleep(0.05)
        chk(wait(lambda: r.state.get("freq_b") == home[3] + 25_000), "VFO-B %s" % r.state.get("freq_b"))
        chk(r.state["freq_a"] == home[3], "VFO-A zepsute przez B")
    for k in ("af", "rf", "sql", "mic", "pwr", "ks", "nr_level", "width", "shift"):
        if c.get(k):
            if k == "nr_level" and c.get("nr"):
                r.toggle("nr", True)
            lo, hi = (r.profile["min_power"], int(r.max_power())) if k == "pwr" and not c.get("pwr_pct") else c["lvl"].get(k, [0, 100])[:2]
            for v in (lo, (lo + hi) // 2, min(hi, 31 if k == "width" else hi)):
                if k == "shift": v = v // 50 * 50
                r.set_level(k, v); get(); r.engine._hold.clear(); time.sleep(0.02)
                n = len(r.engine.slow)
                chk(wait(lambda: abs(r.state[k] - v) <= (1 if m[0] == "I" else 0)), "poziom %s=%s -> %s" % (k, v, r.state.get(k)))
                time.sleep(0.03)
                chk(abs(r.state[k] - v) <= (1 if m[0] == "I" else 0), "poziom %s=%s wraca %s" % (k, v, r.state.get(k)))
    for k in ("nb", "nr", "dnf", "notch", "proc", "vox", "lock", "rit", "xit", "split", "atu"):
        if c.get(k):
            for on in (True, False):
                chk(r.toggle(k, on), "toggle %s" % k); get(); r.engine._hold.clear(); time.sleep(0.06)
                chk(wait(lambda: bool(r.state.get(k)) == on), "przycisk %s=%s -> %s" % (k, on, r.state.get(k)))
    for k in ("agc", "ipo", "att"):
        for v in c.get(k) or []:
            r.select(k, v); get(); r.engine._hold.clear(); time.sleep(0.06)
            chk(wait(lambda: r.state.get(k) == v), "lista %s=%s -> %s" % (k, v, r.state.get(k)))
    if c.get("clar"):
        r.action("clar_clear"); r.clar_step(120); get(); r.engine._hold.clear(); time.sleep(0.06)
        chk(wait(lambda: r.state.get("clar") == 120), "clar %s" % r.state.get("clar"))
        r.action("clar_clear")
    if c.get("ptt"):
        r.ptt(True); chk(wait(lambda: sim.tx), "PTT wł."); time.sleep(0.1)
        r.engine._hold.clear(); time.sleep(0.05)
        chk(r.state["tx"], "stan TX")
        if c.get("meter_tx"):
            chk(wait(lambda: (r.state.get("po") or "PO" not in c["meters"]) and (r.state.get("swr") or "SWR" not in c["meters"])), "mierniki TX %s %s" % (r.state.get("po"), r.state.get("swr")))
        r.ptt(False); chk(wait(lambda: not sim.tx), "PTT wył."); r.engine._hold.clear(); time.sleep(0.05)
        chk(wait(lambda: not r.state["tx"]), "stan RX")
        r.ptt(True); wait(lambda: sim.tx); wrong |= set(getattr(sim, "rejected", ())); r.disconnect(); chk(not sim.tx, "nadajnik po rozłączeniu")
        r.connect("SIM", 0, m); sim = r.engine.ser
    else:
        chk(r.ptt(True) is False, "PTT powinno być niedostępne")
    if c.get("rpt") or c.get("tone"):
        r.set_mode("FM"); get()
        T.apply_fm(2, 2, 94.8, 600_000); get(); r.engine._hold.clear(); time.sleep(0.12)
        if c.get("rpt"):
            chk(wait(lambda: r.state.get("rpt_shift") == 2), "przesunięcie %s" % r.state.get("rpt_shift"))
        if c.get("tone") and p["max_power"]:
            chk(wait(lambda: r.state.get("tone_mode") == 2 and r.state.get("tone") == 10), "ton %s %s" % (r.state.get("tone_mode"), r.state.get("tone")))
        if c.get("offset"):
            chk(T.cat_read(T.cat_items()["offs"]) == 600, "offset %s" % T.cat_read(T.cat_items()["offs"]))
        T.apply_fm(0, 0)
        get()
    items = T.cat_items()
    n = T.cat_read_all()
    for i, v in n.items():
        chk(v is not None or i == "dcs", "okno RADIO: %s bez odczytu" % i)
    for i, it in items.items():
        if it["kind"] in ("int", "enum", "toggle", "tone") and it.get("set") and it.get("get") and i not in ("main",):
            try:
                v = n.get(i)
                T.cat_set(i, it["max"] if it["kind"] == "int" else it["opts"][-1][0] if it["kind"] == "enum" else 12 if it["kind"] == "tone" else True)
            except Exception as e:
                bad.append("okno RADIO: zapis %s: %s" % (i, e))
    T.apply_fm(0, 0); get()
    if c.get("mem_write"):
        chs = p["channels"]
        ch = chs[5]
        f = home[3]
        if m in ("IC-9700",): ch, f = "144-05", 145_600_000
        if m == "IC-9100": ch, f = "144-05", 145_600_000
        md = "FM" if "FM" in p["modes"] else "USB"
        row = {"ch": ch, "name": "SR3WR", "freq": f, "mode": md, "shift": 2 if p["mem"] != "s7600" and md == "FM" else 0, "offset_khz": 600,
               "tone_mode": 2 if c.get("tone") and md == "FM" else 0, "ctcss": 94.8}
        fa = r.state["freq_a"]
        res = T.write_memories([row])
        chk(res[0]["ok"], "zapis pamięci: %s" % res)
        if c.get("mem_read"):
            back = T.read_channel(ch)
            chk(back and back["freq"] == f and back["shift"] == row["shift"] and (not c.get("mem_names") or back["name"] == "SR3WR"), "odczyt pamięci %s" % back)
            allm = T.read_memories(only=chs[:12] if ch in chs[:12] else [ch])
            chk(len(allm) == 1, "lista pamięci %d" % len(allm))
        time.sleep(0.1)
        chk(r.state["freq_a"] == fa, "VFO po zapisie pamięci %s != %s" % (r.state["freq_a"], fa))
        T.recall_channel(ch); get(); time.sleep(0.1)
        chk(r.state.get("vfo_mem") == "MEM", "wywołanie kanału: %s" % r.state.get("vfo_mem"))
        T.cat_set("vm", None)
        time.sleep(0.05)
    if c.get("dt"):
        T.sync_clock(60)
        ck = T.read_clock()
        chk(ck and ck["date"] == time.strftime("%Y%m%d"), "zegar %s" % ck)
    if c.get("rf_scope"):
        got = []
        r.engine.on_scope = lambda lo, hi, pts: got.append((lo, hi, len(pts)))
        r.toggle("rf_scope", True)
        chk(wait(lambda: len(got) > 2), "widmo RF"); r.toggle("rf_scope", False); get()
        if got:
            chk(got[0][2] == rigs_ik.DATA[m]["scope"][0] and got[0][0] < r.state["freq_a"] < got[0][1], "widmo RF %s" % (got[0],))
        r.select("rf_span", "±25k"); get(); r.engine._hold.clear(); chk(wait(lambda: r.state["rf_span"] == "±25k"), "span")
    if c.get("power_onoff"):
        r.power(False); chk(wait(lambda: not sim.on), "wyłączenie"); time.sleep(0.1)
        r.power(True); chk(wait(lambda: sim.on and r.state["power_on"], 5), "włączenie")
    r.disconnect()
    wrong |= set(getattr(sim, "rejected", ()))
    wrong -= {"IF"} if m in ("TS-890S", "TS-990S") else set()        # próba rozpoznania wersji oprogramowania
    chk(not wrong, "niezgodne z instrukcją: %s" % sorted(wrong)[:12])
    return bad


if __name__ == "__main__":
    ms = sys.argv[1:] or rigs_ik.ICOM_ORDER + rigs_ik.KEN_ORDER
    from concurrent.futures import ThreadPoolExecutor
    tot = 0
    def one(m):
        try:
            return m, run(m)
        except Exception as e:
            import traceback
            return m, ["WYJĄTEK " + traceback.format_exc()[-700:]]
    with ThreadPoolExecutor(6) as ex:
        for m, bad in ex.map(one, ms):
            tot += len(bad)
            if bad:
                print(m, "\n   ".join([""] + bad[:8]))
    print("modele: %d, błędy: %d" % (len(ms), tot))
    sys.exit(bool(tot))
