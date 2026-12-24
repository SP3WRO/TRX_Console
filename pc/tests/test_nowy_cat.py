import sys, time
import os; sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
from trx import rigs
from trx.cat import Radio
from trx.tools import RadioTools
bad = 0
for m in rigs.MODEL_ORDER:
    p = rigs.PROFILES[m]
    if p["protocol"] != "new": continue
    ch = []
    r = Radio(on_change=ch.append)
    st = r.connect("SIM:" + m, 0, "auto")
    det = r.model
    if det != m:
        r.disconnect(); r = Radio(on_change=ch.append); r.connect("SIM", 0, m)
    time.sleep(1.2)
    r.set_freq(7_074_000); r.set_mode("USB"); time.sleep(0.8)
    ok_f = r.ser.s["fa"] == 7_074_000
    r.set_freq(14_100_000); time.sleep(0.6)
    ok_read = r.state.get("freq_a") == 14_100_000
    caps = r.profile["caps"]
    T = RadioTools(r, lambda d: None)
    memok = "-"
    if caps.get("mem_write"):
        res = T.write_memories([{"ch": r.profile["channels"][9], "freq": 28_960_000, "mode": "FM", "shift": 2, "tone_mode": 2,
                                 "ctcss": 88.5, "name": "TEST"}])
        back = T.read_memories(False, only=[r.profile["channels"][9]])
        memok = "%s %s" % (res[0]["ok"], back[0].get("ctcss") if back else None) + ("" if res[0]["ok"] else str(res[0]["notes"]))
    on = [k for k in ("fine","txw","zin","dnf","contour","xit","dt","mt","proc","rit","split","mem_write","power_onoff") if caps.get(k)]
    print("%-10s det=%-9s f=%s rd=%s unsup=%s mem=%s caps=%s" % (m, det, ok_f, ok_read, sorted(r.profile["unsupported"]), memok, " ".join(on)))
    bad += not (ok_f and ok_read)
    r.disconnect()
print("BAD", bad)
