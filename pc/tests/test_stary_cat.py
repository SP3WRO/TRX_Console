import sys, time
import os; sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
from trx import rigs
from trx.oldcat import OldCatEngine
bad = 0
for m, p in rigs.PROFILES.items():
    if p["protocol"] != "old": continue
    ch = []
    e = OldCatEngine(on_change=ch.append)
    e.connect("SIM:" + m, 0, m)
    e.set_freq(7_074_000); time.sleep(0.5)
    md = "LSB"; e.set_mode(md); time.sleep(0.6)
    ok_f = e.state.get("freq_a") == 7_074_000
    ok_m = e.state.get("mode_a") == md
    ser = e.ser
    sim_ok = ser.f == 7_074_000 and ser.mode == md
    ptt = e.ptt(True); time.sleep(0.4); simptt = ser.ptt; e.ptt(False); time.sleep(0.4)
    sp = e.toggle("split", True); time.sleep(0.3)
    caps = e.profile["caps"]
    print("%-11s read=%s f=%s m=%s sim=%s ptt=%s/%s split=%s/%s S=%s" % (m, bool(p["caps"]["read_back"]), ok_f, ok_m, sim_ok, ptt, simptt,
          sp, ser.split, e.state.get("s_text")))
    bad += not (ok_f and ok_m and sim_ok)
    e.disconnect()
print("BAD", bad)
