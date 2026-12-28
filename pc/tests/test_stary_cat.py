"""Stare radia Yaesu (bloki 5-bajtowe): sterowanie, odczyt stanu, flagi, S-metr, przemienniki – układ danych wg instrukcji."""
import os
import sys
import time
from concurrent.futures import ThreadPoolExecutor
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
from trx import rigs
from trx.oldcat import OldCatEngine

bad = 0


def wait(f, t=4.0):
    e = time.time() + t
    while time.time() < e:
        if f():
            return True
        time.sleep(0.02)
    return False


def run(m, p):
    e = OldCatEngine()
    err = []
    e.connect("SIM:" + m, 0, m)
    sim, c, d = e.ser, p["caps"], e.d
    chk = lambda ok, t: err.append(t) if not ok else None
    e.poll_interval = 0.05
    if (d.get("read") or {}).get("every"):
        d = e.d = dict(e.d, read=dict(e.d["read"], every=0.05))
    e.set_freq(7_074_000)
    chk(wait(lambda: sim.f == 7_074_000 and e.state["freq_a"] == 7_074_000), "częstotliwość %s" % e.state.get("freq_a"))
    for md in p["modes"]:
        e.set_mode(md)
        chk(wait(lambda: sim.mode == md), "tryb %s -> %s" % (md, sim.mode))
    e.set_mode("LSB")
    if c["read_back"]:                               # zmiana gałką radia musi być widoczna w programie
        time.sleep(1.0)
        sim.f, sim.mode = 14_250_000, "USB"
        chk(wait(lambda: e.state["freq_a"] == 14_250_000 and e.state["mode_a"] == "USB"), "odczyt %s %s" % (e.state["freq_a"], e.state["mode_a"]))
        chk(e.state.get("band") == "20", "pasmo")
    for cap, attr in (("split", None), ("lock", "lock"), ("rit", "rit"), ("atu", "atu")):
        if not c.get(cap):
            continue
        get = (lambda: sim.split) if cap == "split" else (lambda: sim.st[attr])
        for on in (True, False):
            chk(e.toggle(cap, on), "%s odrzucone" % cap)
            chk(m[:5] in ("FT-81", "FT-85", "FT-89") and m != "FT-890" and cap != "split" or wait(lambda: get() == on), "%s=%s" % (cap, on))
        mp = dict((d.get("read") or {}).get("map") or {}, **(d.get("flags") or {}).get("map", {}))
        if cap in mp:                                # stan zmieniony na radiu
            time.sleep(1.6)
            if cap == "split":
                sim.split = True
            else:
                sim.st[attr] = True
            chk(wait(lambda: e.state.get(cap)), "%s z flag radia" % cap)
            e.toggle(cap, False)
    if c["ptt"]:
        e.ptt(True); chk(wait(lambda: sim.ptt), "PTT wł.")
        e.ptt(False); chk(wait(lambda: not sim.ptt), "PTT wył.")
    if c.get("rpt"):
        for sh, name in ((1, "plus"), (2, "minus"), (0, "simplex")):
            e.set_repeater(shift=sh, offset_hz=600_000 if m != "FT-100D" else None)
            chk(wait(lambda: sim.shift == name) and e.state["rpt_shift"] == sh, "przesunięcie %s -> %s" % (name, sim.shift))
    if c.get("tone"):
        want = {"FT-847": 0x0E, "FT-100D": 8}.get(m, 88.5)
        e.set_repeater(tone_mode=2, ctcss=88.5)
        chk(wait(lambda: sim.tone == "enc" and sim.code == want), "ton 88,5 -> %s %s" % (sim.tone, sim.code))
    if c["swap"]:
        e.state["freq_b"], sim.fb = 7_100_000, 7_100_000
        a = e.state["freq_a"]
        time.sleep(0.3)
        e.action("swap")
        chk(wait(lambda: e.state["freq_a"] == 7_100_000 and sim.f == 7_100_000), "A/B %s" % e.state["freq_a"])
        time.sleep(1.0)
        chk(e.state["freq_a"] == 7_100_000, "A/B cofnięte przez odczyt: %s" % e.state["freq_a"])
        chk(e.state["freq_b"] == a, "VFO-B %s" % e.state["freq_b"])
    if c["meters"]:
        chk(e.state.get("s_text"), "S-metr")
    e.disconnect()
    return err


old = [(m, p) for m, p in rigs.PROFILES.items() if p["protocol"] == "old"]
with ThreadPoolExecutor(6) as ex:
    for (m, p), r in zip(old, ex.map(lambda x: run(*x), old)):
        bad += len(r)
        print("%-11s %s" % (m, "OK" if not r else r))

# FT-990 ze starszym oprogramowaniem odsyła zawsze 1508 bajtów
e = OldCatEngine()
from trx import oldcat
orig = oldcat.open_serial


def old_fw(*a, **k):
    s = orig(*a, **k)
    s.old_fw = True
    return s


oldcat.open_serial = old_fw
e.connect("SIM:FT-990", 0, "FT-990")
ok = e._full and e.state["freq_a"] == 14_200_000
e.disconnect()
oldcat.open_serial = orig
print("FT-990 < 1.3", "OK" if ok else "BŁĄD %s" % e.state)
bad += not ok

# FT-757GX (bez „II”) nie odpowiada: program ma sterować w ciemno
e = OldCatEngine()


def mute(*a, **k):
    s = orig(*a, **k)
    s._status = lambda: b""
    s.timeout = 0.05
    return s


oldcat.open_serial = mute
e.connect("SIM:FT-757GXII", 0, "FT-757GXII")
e.set_freq(7_050_000)
ok = wait(lambda: e.ser.f == 7_050_000) and e.state["freq_a"] == 7_050_000 and not e.state["read_back"]
e.disconnect()
oldcat.open_serial = orig
print("FT-757GX bez odczytu", "OK" if ok else "BŁĄD")
bad += not ok
print("BŁĘDY", bad)
sys.exit(bool(bad))
