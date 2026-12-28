"""Każde polecenie, które program wysyła do radia Yaesu z CAT ASCII, musi mieć format z instrukcji tego modelu.

Test naciska wszystkie przyciski, przesuwa wszystkie suwaki do obu końców, ustawia każdą pozycję okna „Wszystkie funkcje”
na każdą dozwoloną wartość, zapisuje i czyta pamięci oraz ustawia tony. Symulator odrzuca polecenia o długości innej niż w
defs/formats.json (spisane z tabel instrukcji), a tu sprawdzamy, że nie było ani jednego takiego polecenia."""
import os
import re
import sys
import time
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
from trx import catalog, rigs
from trx.cat import Radio
from trx.tools import RadioTools, ToolError

bad = 0


def say(m, *a):
    global bad
    bad += 1
    print("  BŁĄD", m, *a)


only = sys.argv[1:]
if not only:                    # każdy model w osobnym procesie, bo test głównie czeka na radio
    import subprocess
    from concurrent.futures import ThreadPoolExecutor
    ms = [m for m in rigs.MODEL_ORDER if rigs.PROFILES[m]["protocol"] == "new"]
    with ThreadPoolExecutor(8) as ex:
        res = list(ex.map(lambda m: subprocess.run([sys.executable, __file__, m], capture_output=True, text=True), ms))
    for x in res:
        print("\n".join(l for l in (x.stdout + x.stderr[-1500:]).splitlines() if not l.startswith("BŁĘDY: 0")))
    print("BŁĘDY:", sum(x.returncode != 0 for x in res))
    sys.exit(any(x.returncode for x in res))
for m in rigs.MODEL_ORDER:
    p = rigs.PROFILES[m]
    if p["protocol"] != "new" or only and m not in only:
        continue
    if m not in rigs.FORMATS:
        say(m, "brak formatów z instrukcji")
        continue
    r = Radio()
    r.poll_interval = 0.02
    r.connect("SIM", 0, m)
    s = r.engine.ser
    sent = []
    r.raw_listeners.append(lambda d, t: sent.append(t) if d == "TX" else None)
    caps = r.profile["caps"]
    modes = r.profile["modes"]

    def settle(t=0.25):
        end = time.time() + 6
        time.sleep(0.05)
        while r.engine._queue and time.time() < end:
            time.sleep(0.02)
        time.sleep(t)
    for name in ("USB", "FM", "CW-U"):
        r.set_mode(name)
        settle()
        for k in ("nb", "nr", "dnf", "notch", "vox", "lock", "fine", "txw", "split", "rit", "xit", "contour", "proc", "atu"):
            if not caps.get(k):
                continue
            if name == "FM" and k in ("contour",):
                continue
            for on in (True, False):
                if r.toggle(k, on) is False:
                    say(m, k, "caps mówi, że jest, a toggle odmawia")
                settle(0.0)
                r.engine._hold.clear()
                time.sleep(0.9 if name == "USB" else 0.0)
                if name == "USB" and r.state.get(k) != on:
                    say(m, k, "po ustawieniu %s radio pokazuje %s" % (on, r.state.get(k)))
        if name == "FM":
            continue
        for k in ("af", "rf", "sql", "mic", "pwr", "ks", "nr_level", "width", "shift"):
            if caps.get(k) is False:
                continue
            for v in (-5000, 5000, 7):
                if r.set_level(k, v) is False:
                    if v == -5000 and k in ("af", "rf", "pwr", "mic"):
                        say(m, k, "poziom niedostępny")
                    break
                settle(0.0)
    r.set_mode("USB")
    for k in ("agc", "ipo", "att"):
        for v in caps.get(k) or []:
            r.select(k, v)
            settle(0.0)
            r.engine._hold.clear()
            time.sleep(0.5)
            if r.state.get(k) != v:
                say(m, k, "ustawiono %s, radio pokazuje %s" % (v, r.state.get(k)))
    for b in p["bands"]:
        r.set_band(b[0])
        settle(0.0)
    for mo in modes:
        r.set_mode(mo)
        settle(0.0)
        r.engine._hold.clear()
        time.sleep(0.12)
        if r.state.get("mode_a") != mo:
            say(m, "tryb", mo, "->", r.state.get("mode_a"))
    r.set_mode("USB")
    for a in ("swap", "a_to_b", "b_to_a", "clar_clear", "atu_tune", "zin", "qmb_store", "qmb_recall", "band_up", "band_down"):
        if caps.get({"zin": "zin", "qmb_store": "qmb", "qmb_recall": "qmb", "band_up": "band_updown", "band_down": "band_updown",
                     "clar_clear": "clar"}.get(a, a)):
            if r.action(a) is False:
                say(m, a, "przycisk jest, a polecenia nie ma")
            settle(0.0)
    if caps.get("clar"):
        r.clar_step(100)
        r.clar_step(-20)
        settle()
        if r.state.get("clar") != 80 and "RU" in (p.get("cmdset") or []) + ["RU"]:
            time.sleep(0.5)
            if r.state.get("clar") != 80:
                say(m, "clar", r.state.get("clar"))
    r.ptt(True)
    settle(0.3)
    if s.s["tx"] != 1:
        say(m, "PTT nie włącza")
    r.ptt(False)
    settle(0.3)
    if s.s["tx"]:
        say(m, "PTT nie puszcza")
    # --- wszystkie funkcje
    T = RadioTools(r, lambda d: None)
    r.set_mode("FM")
    settle()
    n = 0
    for iid, it in T.cat_items().items():
        if it["kind"] == "ro" or iid in ("mx",):
            continue
        if iid in ("cof", "apf", "apff", "is891", "sh891"):
            r.set_mode("CW-U")
            settle(0.05)
        k = it["kind"]
        vals = [None] if k == "action" else [True, False] if k == "toggle" else [o[0] for o in it["opts"]] if k == "enum" else \
            [it["min"], it["max"]] if k == "int" else [0, 5] if k in ("tone", "dcs") else ["CQ TEST"] if k == "text" else \
            [[f[2] for f in it["multi"]["fields"]], [f[1] for f in it["multi"]["fields"]]]
        for v in vals:
            before, b2 = len(s.rejected), len(s.refused)
            try:
                T.cat_set(iid, v)
            except ToolError as e:
                say(m, iid, v, "ToolError", e)
                continue
            settle(0.0)
            n += 1
            if len(s.rejected) > before:
                say(m, iid, it["name"], v, "odrzucone:", s.rejected[before:])
            elif [c for c in s.refused[b2:] if c[:2] not in ("SH", "IS", "CO", "OS")]:
                say(m, iid, it["name"], v, "poza zakresem:", s.refused[b2:])
            elif it.get("read") and k != "action" and it.get("fmt") != "ss_level":
                got = T.cat_read(it)
                if got is None:
                    say(m, iid, "brak odczytu", it["read"])
                elif k in ("enum", "int", "toggle", "multi") and got != v and not (iid in ("ft", "ft10", "rf", "ac") or it.get("ans_map")):
                    say(m, iid, it["name"], "ustawiono", v, "odczyt", got)
        r.set_mode("FM")
    # --- pamięci, ton, zegar
    settle()
    if caps.get("mem_write"):
        ch = r.profile["channels"][20]
        f = 145_725_000 if p["fmax"] > 146_000_000 else 29_620_000
        res = T.write_memories([{"ch": ch, "freq": f, "mode": "FM", "shift": 2, "tone_mode": 2, "ctcss": 88.5, "name": "TEST"}])
        if not res[0]["ok"]:
            say(m, "zapis pamięci", res[0]["notes"])
        if s.mem.get(ch, {}).get("cn") != 8:
            say(m, "ton w pamięci", s.mem.get(ch))
    if caps.get("mem_read"):
        ch = r.profile["channels"][1]
        got = T.read_memories(True, only=[ch])
        if not got or not got[0].get("ctcss"):
            say(m, "odczyt pamięci", got)
        T.recall_channel(ch)
        settle(0.4)
    for tm in (0, 1, 2):
        T.apply_fm(1, tm, 100.0)
        settle(0.6)
        r.engine._hold.clear()
        time.sleep(0.8)
        if caps.get("tone") and r.state.get("tone_mode") != tm:
            say(m, "tryb tonu", tm, r.state.get("tone_mode"))
    if caps.get("dt"):
        T.sync_clock()
        settle()
        if not T.read_clock()["time"]:
            say(m, "zegar")
    rej = [c for c in dict.fromkeys(s.rejected)]
    if rej:
        say(m, "odrzucone polecenia:", rej)
    ref = [c for c in dict.fromkeys(s.refused) if c not in ("SH0", "IS0", "CO00") and c[:3] not in ("FA0",)]
    if ref:
        say(m, "polecenia odrzucone przez radio:", ref)
    if s.bad_answers:
        print("  uwaga: symulator odpowiada w złym formacie", m, s.bad_answers[:6])
        bad += 1
    print("%-10s poleceń różnych: %3d, pozycji katalogu ustawionych: %d" % (m, len({re.sub(r"[0-9+-].*", "", x) for x in sent}), n))
    r.disconnect()
print("BŁĘDY:", bad)
sys.exit(bool(bad))
