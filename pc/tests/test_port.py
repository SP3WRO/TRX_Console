"""Łączenie z radiem przez „prawdziwy” port: prędkości, linie RTS/DTR, PTT linią i na osobnym porcie.

Port jest podstawiony (FakePort), ale silniki pracują dokładnie tak jak z radiem. Każdy przypadek opisuje, czego radio
i kabel oczekują, a test sprawdza, czy program sam to znajdzie i czy po drodze nie włączy nadajnika."""
import os
import sys
import time
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
from trx import port as portmod
from trx import rigs
from trx.cat import CatError, Radio
from trx.diag import Diag

bad = 0


def check(name, ok, info=""):
    global bad
    bad += not ok
    print(("  ok   " if ok else "  BŁĄD ") + name, info if not ok else "")


class World:
    """Radio z kablem: jakie ustawienia portu są potrzebne i co jest podłączone do linii."""

    def __init__(self, model, baud, rts=None, dtr=None, ptt=None, ident=None, addr=None, busy=()):
        self.model, self.baud, self.rts, self.dtr, self.ptt, self.busy = model, baud, rts, dtr, ptt, busy
        p = rigs.PROFILES[model]
        self.proto = p["protocol"]
        if self.proto == "new":
            from trx.sim import SimSerial
            self.sim = SimSerial(model)
            if ident:
                self.sim.p = dict(self.sim.p, ids=[ident])
        elif self.proto == "old":
            from trx.oldsim import OldSimSerial
            self.sim = OldSimSerial(model)
        else:
            from trx import iksim
            self.sim = {"civ": iksim.CivSim, "kenwood": iksim.KenSim, "kenth": iksim.ThSim}[self.proto](model)
            if addr:
                self.sim.addr = addr
        self.opened, self.keyed, self.maxkey = [], False, 0.0
        self.t0 = None

    def line_tx(self, on):
        if on and not self.keyed:
            self.t0 = time.time()
        if not on and self.keyed:
            self.maxkey = max(self.maxkey, time.time() - self.t0)
        if on != self.keyed:
            self.keyed = on
            s = getattr(self.sim, "s", None)
            if isinstance(s, dict) and "tx" in s:
                s["tx"] = (2 if self.proto == "new" else True) if on else (0 if self.proto == "new" else False)
            elif hasattr(self.sim, "tx"):
                self.sim.tx = on


class FakePort:
    def __init__(self, world, name, baud, stop, rts, dtr, timeout):
        self.w, self.port, self.baudrate, self.stopbits = world, name, baud, stop
        self._l = {"rts": False, "dtr": False}
        self.timeout = timeout
        self.rts, self.dtr = rts, dtr
        self.cts = self.dsr = self.cd = self.ri = False
        self.main = name == "COM1"
        world.opened.append((name, baud, stop, int(rts), int(dtr)))
        if self.main:
            world.sim.timeout = timeout

    def _set(self, k, v):
        self._l[k] = bool(v)
        p = self.w.ptt
        if p and p == (self.port, k):
            self.w.line_tx(bool(v))

    rts = property(lambda s: s._l["rts"], lambda s, v: s._set("rts", v))
    dtr = property(lambda s: s._l["dtr"], lambda s, v: s._set("dtr", v))

    def good(self):
        w = self.w
        return self.main and self.baudrate == w.baud and (w.rts is None or w.rts == self.rts) and (w.dtr is None or w.dtr == self.dtr)

    def write(self, d):
        if not self.main:
            return len(d)
        if self.baudrate == self.w.baud and (self.good() or self.w.rts):      # radio odbiera, ale bez RTS nie odpowie
            r = self.w.sim.write(d)
            if not self.good():
                self.w.sim.reset_input_buffer()
            return r
        return len(d)

    @property
    def in_waiting(self):
        return getattr(self.w.sim, "in_waiting", 0) if self.good() else 0

    def read(self, n=1):
        if not self.good():
            time.sleep(self.timeout or 0.01)
            return b""
        return self.w.sim.read(n)

    def reset_input_buffer(self):
        if self.good():
            self.w.sim.reset_input_buffer()

    def close(self):
        for k in ("rts", "dtr"):
            self._set(k, False)


W = None


def fake_open(port, baud, stopbits=1, rts=False, dtr=False, flow=False, timeout=0.02):
    if port in W.busy:
        raise OSError("port zajęty")
    return FakePort(W, port, baud, stopbits, rts or flow, dtr, timeout)


portmod.open_port = fake_open


def go(name, world, model, expect=None, settings=None, baud=0, err=None, **kw):
    """Łączy i sprawdza wynik. expect: (model, baud, rts, dtr)."""
    global W
    W = world
    st = settings if settings is not None else {}
    ev = []
    r = Radio(on_change=ev.append, settings=st)
    t = time.time()
    try:
        s = r.connect("COM1", baud, model, 0, **kw)
    except CatError as e:
        check(name, bool(err) and err in str(e), "nie połączono: %s" % e)
        return None, st
    t = time.time() - t
    if err:
        check(name, False, "miał być błąd, a jest połączenie")
        return r, st
    ok = st.get("serial_ok", {}).get("COM1|" + r.model, {})
    got = (r.model, s["baud"], ok.get("rts"), ok.get("dtr"))
    check(name + " (%.1f s)" % t, expect is None or got == expect, "jest %s, miało być %s" % (got, expect))
    time.sleep(0.5)
    check("   czyta częstotliwość", (r.state.get("freq_a") or 0) > 0 or not rigs.PROFILES[r.model].get("read_back", True), r.state)
    return r, st


print("Yaesu CAT ASCII")
r, st = go("FTDX1200 z FFT-1 (ID 0582), 4800 bd, CAT RTS = ENABLE, wybrany model", World("FTDX1200", 4800, rts=True, ident="0582"), "FTDX1200",
           ("FTDX1200", 4800, 1, 0))
r and r.disconnect()
n = len(W.opened)
r, st = go("   drugie łączenie idzie od razu na zapamiętane ustawienie", W, "FTDX1200", ("FTDX1200", 4800, 1, 0), settings=st)
check("   jedna próba", len(W.opened) - n == 1, W.opened[n:])
r and r.disconnect()
r, st = go("FTDX1200 (ID 0583) w trybie Auto, 38400 bd, RTS", World("FTDX1200", 38400, rts=True), "auto", ("FTDX1200", 38400, 1, 0))
r and r.disconnect()
r, st = go("FT-450D: kabel zasilany z DTR i RTS", World("FT-450D", 9600, rts=True, dtr=True), "FT-450D", ("FT-450D", 9600, 1, 1))
r and r.disconnect()
w = World("FT-950", 38400, ptt=("COM1", "rts"))
r, st = go("FT-950 z interfejsem, który ma PTT w RTS: linia nie może być podniesiona", w, "FT-950", ("FT-950", 38400, 0, 0))
check("   nadajnik ani razu nie włączony", w.maxkey == 0 and not w.keyed, w.maxkey)
r and r.disconnect()
w = World("FT-991A", 4800, dtr=True, ptt=("COM1", "rts"))
r, st = go("FT-991A: DTR zasila interfejs, RTS to PTT", w, "FT-991A")
if r:
    check("   program opuścił RTS", not w.keyed and r.engine.ser.dtr, (r.engine.ser.rts, r.engine.ser.dtr))
    r.disconnect()
w = World("FTDX3000", 38400, rts=True, ptt=("COM1", "rts"))
go("RTS potrzebne radiu i jednocześnie włącza nadawanie: czytelny błąd", w, "FTDX3000", err="CAT RTS")
check("   nadajnik zwolniony", not w.keyed)
go("radio wyłączone: podpowiedź z numerem menu", World("FTDX1200", 1200), "FTDX1200", err="menu 039")

print("PTT linią")
w = World("FTDX1200", 38400, ptt=("COM2", "rts"))
r, st = go("PTT linią RTS na osobnym porcie", w, "FTDX1200", settings={"ptt_line": "rts", "ptt_port": "COM2"})
if r:
    r.ptt(True); time.sleep(0.5)
    check("   nadaje i radio to potwierdza", w.keyed and r.state["tx"])
    r.ptt(False); time.sleep(0.6)
    check("   wraca na odbiór", not w.keyed and not r.state["tx"])
    r.ptt(True); time.sleep(0.2); r.disconnect()
    check("   rozłączenie w trakcie nadawania zwalnia PTT", not w.keyed)
w = World("FT-857", 38400, ptt=("COM1", "rts"))
r, st = go("FT-857 (stary CAT) 38400 bd, PTT linią RTS na tym samym porcie", w, "FT-857", settings={"ptt_line": "rts"})
if r:
    check("   łączenie nie włączyło nadajnika", w.maxkey == 0, w.maxkey)
    r.ptt(True); time.sleep(0.2); a = w.keyed
    r.ptt(False); time.sleep(0.2)
    check("   PTT", a and not w.keyed)
    r.disconnect()
class Broken:
    def __setattr__(self, k, v):
        raise OSError("port zniknął")

    def close(self):
        pass


for m in ("FTDX1200", "FT-857", "IC-706MkIIG", "TS-590SG"):
    w = World(m, rigs.PROFILES[m]["baud"], ptt=("COM2", "rts"))
    r, st = go("%s: osobny port PTT wyjęty w trakcie pracy" % m, w, m, settings={"ptt_line": "rts", "ptt_port": "COM2"})
    if r:
        ev = []
        for e in r.engines.values():
            e.on_change = ev.append
        r.engine.pttl.ser = r.engine.pttl.own = Broken()
        r.ptt(True); time.sleep(0.6)
        check("   błąd zgłoszony, radio dalej połączone, brak nadawania",
              [x for x in ev if x.get("ptt_fail") and x.get("error")] and r.connected and not r.state["tx"], ev[-3:])
        r.ptt(False); r.disconnect()
go("port PTT zajęty: czytelny błąd", World("FTDX10", 38400, busy=("COM2",)), "FTDX10", settings={"ptt_line": "dtr", "ptt_port": "COM2"}, err="portu PTT COM2")
w = World("IC-706MkIIG", 9600, rts=True, dtr=True, ptt=("COM2", "dtr"))
r, st = go("IC-706MkIIG (bez PTT przez CAT): kabel CI-V zasilany z linii, PTT linią DTR drugiego portu", w, "IC-706MkIIG",
           ("IC-706MkIIG", 9600, 1, 1), settings={"ptt_line": "dtr", "ptt_port": "COM2"})
if r:
    check("   przycisk PTT dostępny", r.profile["caps"]["ptt"])
    r.ptt(True); time.sleep(0.3); a = w.keyed
    r.ptt(False); time.sleep(0.3)
    check("   PTT", a and not w.keyed)
    r.disconnect()

print("Icom i Kenwood")
w = World("IC-7300", 115200, ptt=("COM1", "rts"))
r, st = go("IC-7300 przez USB: linie zostają opuszczone", w, "IC-7300", ("IC-7300", 115200, 0, 0))
check("   bez włączenia nadajnika", w.maxkey == 0)
r and r.disconnect()
r, st = go("IC-718 z kablem zasilanym z DTR", World("IC-718", 9600, dtr=True), "IC-718", ("IC-718", 9600, 0, 1))
r and r.disconnect()
r, st = go("TS-450S, 4800 bd, RTS", World("TS-450S", 4800, rts=True), "TS-450S", ("TS-450S", 4800, 1, 0))
r and r.disconnect()
r, st = go("TS-590SG w trybie Auto z RTS", World("TS-590SG", 57600, rts=True), "auto", ("TS-590SG", 57600, 1, 0))
r and r.disconnect()
r, st = go("TM-D710 z RTS i DTR", World("TM-D710", 57600, rts=True, dtr=True), "TM-D710", ("TM-D710", 57600, 1, 1))
r and r.disconnect()

print("Stare Yaesu")
r, st = go("FT-817 9600 bd, bez linii", World("FT-817", 9600), "FT-817", ("FT-817", 9600, 0, 0))
r and r.disconnect()
r, st = go("FT-1000MP z DTR", World("FT-1000MP", 4800, dtr=True), "FT-1000MP", ("FT-1000MP", 4800, 0, 1))
r and r.disconnect()

print("Ustawienia ręczne")
r, st = go("RTS „zawsze włączona” i DTR „zawsze włączona”", World("FT-2000", 38400, rts=True, dtr=True), "FT-2000", ("FT-2000", 38400, 1, 1),
           settings={"cat_rts": "on", "cat_dtr": "on"})
check("   bez prób z opuszczonymi liniami", all(o[3] and o[4] for o in W.opened), W.opened)
r and r.disconnect()

print("Test połączenia")
W = World("FTDX1200", 4800, rts=True, ident="0582")
rep = Diag("COM1", "FTDX1200", {}, "pl").run()
check("znajduje ustawienie", rep["ok"] and (rep["ok"]["baud"], rep["ok"]["rts"]) == (4800, 1), rep["ok"])
check("raport zawiera odpowiedzi radia", "ID0582" in rep["text"] and "Odrzucone: brak" in rep["text"], rep["text"][-1500:])
W = World("FTDX1200", 300)
rep = Diag("COM1", "FTDX1200", {}, "en").run()
check("brak odpowiedzi: wskazówki", not rep["ok"] and "039" in " ".join(rep["advice"]), rep["advice"])
W = World("IC-7100", 19200, ptt=("COM1", "dtr"), dtr=False)
rep = Diag("COM1", "IC-7100", {}, "pl").run()
check("Icom", bool(rep["ok"]), rep["text"][-800:])
if "-v" in sys.argv:
    W = World("FTDX1200", 4800, rts=True, ident="0582")
    print(Diag("COM1", "FTDX1200", {}, "pl").run()["text"])
print("BŁĘDY:", bad)
sys.exit(bool(bad))
