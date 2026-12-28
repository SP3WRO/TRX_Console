"""Sterowanie z WSJT-X: te same polecenia i w tej samej kolejności, jakie WSJT-X 3.0 (hamlib 4.7.1) wysyła do rigctld.
Sprawdza liczbę linii odpowiedzi (brakująca = 20 s czekania w WSJT-X), czas, a w symulatorze radia skutek każdego polecenia."""
import asyncio, os, socket, sys, threading, time
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
from trx import rigs, rigs_ik
from trx.cat import Radio
from trx.rigctld import RigctldServer

DIAL = {"20": 14074000, "40": 7074000, "6": 50313000, "10": 28074000, "2": 144174000, "1.25": 222075000, "70cm": 432175000, "23cm": 1296175000}


def setup(model):
    """Tryb jak w ustawieniach WSJT-X („Data/Pkt”, a gdy radio nie ma trybu danych – „USB”), dwie częstotliwości, przesunięcie „Fake It”, linia PTT."""
    p = rigs.PROFILES[model]
    m = p["modes"]
    mode = "PKTUSB" if "DATA-U" in m else "USB" if "USB" in m else "FM"
    names = [b[0] for b in p["bands"]]
    f = [DIAL[b] for b in ("20", "40", "6", "10", "2", "1.25", "70cm", "23cm") if b in names]
    if mode == "FM":
        f = [round(x / 100000) * 100000 for x in f]
    f = (f * 2)[:2] if len(f) > 1 else [f[0], f[0] + 100000]
    return mode, f[0], f[1], 25000 if mode == "FM" else 500, "cat" if p["caps"].get("ptt", True) else "rts"


bad = 0


class Core:
    """Tyle z rdzenia programu, ile potrzebuje serwer rigctld."""
    app, tools_busy, ptt_source = {}, "", ""
    link = type("L", (), {"rig_active": staticmethod(lambda: False)})()

    def __init__(self, line):
        self.settings = {"ptt_line": line}
        self.msgs = []
        self.cat = Radio(settings=self.settings)

    @staticmethod
    def rx_only(m):
        d = rigs_ik.DATA.get(m)
        return bool(d) and not d["tx"]

    def notify(self, d):
        self.msgs.append(d)

    def tuning_blocked(self):
        return None

    def max_power(self):
        p = self.cat.profile
        return p.get("band_power", {}).get(self.cat.state.get("band")) or p["max_power"]

    def pwr_top(self):
        return 100 if self.cat.profile["caps"].get("pwr_pct") else self.max_power()

    def set_ptt(self, on, src):
        self.ptt_source = src if on else ""
        return "nie" if self.cat.ptt(on) is False else None


class Rig:
    """Klient liczący linie tak jak hamlib 4.7.1: czyta dokładnie tyle, ile powinno przyjść."""
    def __init__(self, port):
        self.s = socket.create_connection(("127.0.0.1", port))
        self.s.settimeout(1.5)
        self.b = b""
        self.slow = 0

    def line(self):
        while b"\n" not in self.b:
            x = self.s.recv(65536)
            if not x:
                raise OSError("rozłączony")
            self.b += x
        r, _, self.b = self.b.partition(b"\n")
        return r.decode()

    def q(self, cmd, n=1):
        assert not self.b, "nadmiarowa odpowiedź przed %s: %r" % (cmd, self.b)
        t = time.time()
        self.s.sendall(cmd.encode() + b"\n")
        try:
            r = [self.line() for _ in range(n)]
        except socket.timeout:
            raise AssertionError("za mało linii po %s" % cmd)
        self.slow = max(self.slow, time.time() - t)
        return r if n > 1 else r[0]


def vfos(s):
    """(częstotliwość, tryb) obu VFO w symulatorze radia, niezależnie od rodziny."""
    if hasattr(s, "s") and isinstance(getattr(s, "s"), dict) and "fa" in s.s:                 # Yaesu, polecenia tekstowe
        return (s.s["fa"], s.s["md"]), (s.s["fb"], s.s["mdb"])
    if hasattr(s, "vfo") and isinstance(s.vfo, list):                                         # Icom
        return tuple((v["f"], (v["m"], v["d"])) for v in s.vfo[:2])
    if hasattr(s, "modeb"):                                                                   # Yaesu, polecenia binarne
        a, b = (s.f, s.mode), (s.fb, s.modeb)
        return (b, a) if getattr(s, "_b", False) else (a, b)
    if not hasattr(s, "md"):                                                                  # Kenwood TM/TH: jedno VFO na pasmo
        return (int(s.v[1]), ""), (0, "")
    return (s.f["A"], s.md["0"]), (s.f["B"], s.md["1"])                                       # Kenwood


def until(f, t=3.0):
    e = time.time() + t
    while time.time() < e:
        if f():
            return True
        time.sleep(0.02)
    return False


def spy(ser, line):
    """Zapis tego, co i w jakiej kolejności dochodzi do radia: zmiana częstotliwości VFO-A oraz nadawanie."""
    log = []
    c, w = type(ser), type(ser).write

    def write(self, data):
        if self is not ser:
            return w(self, data)
        fa, tx = vfos(ser)[0][0], on(ser)
        r = w(self, data)
        if vfos(ser)[0][0] != fa:
            log.append("F%d" % vfos(ser)[0][0])
        if on(ser) != tx:
            log.append("TX" if on(ser) else "RX")
        return r
    ser.__class__ = type(c.__name__, (c,), dict(write=write, **({line: property(lambda s: False, lambda s, v: log.append("TX" if v else "RX"))}
                                                                if line != "cat" else {})))
    return log


def on(s):
    return bool(getattr(s, "tx", 0) or getattr(s, "ptt", 0) or (isinstance(getattr(s, "s", None), dict) and s.s.get("tx")))


def run(model, line, port):
    global bad
    mode, F1, F2, dF, auto = setup(model)
    line = line or auto
    err = []
    chk = lambda ok, t: err.append(t) if not ok else None
    core = Core(line)
    core.cat.poll_interval = 0.05
    core.cat.connect("SIM", 0, model)
    srv = RigctldServer(core, port=port)
    loop = asyncio.new_event_loop()
    threading.Thread(target=loop.run_forever, daemon=True).start()
    asyncio.run_coroutine_threadsafe(srv.start(), loop).result(5)
    ser, caps = core.cat.engine.ser, core.cat.profile["caps"]
    log = spy(ser, line)
    g = Rig(port)
    q = g.q
    try:
        # otwarcie połączenia
        chk(q("\\get_powerstat") == "1", "powerstat")
        chk(q("\\chk_vfo") == "0", "chk_vfo")
        d = q("\\dump_state", 3)
        chk(d[0] == "1", "dump_state")
        while d[-1] != "done":
            d.append(g.line())
        lv = int([x for x in d if x.startswith("0x")][-4], 16)
        chk(bool(lv & 1 << 28) == ("SWR" in caps.get("meters", ())), "poziomy w dump_state")
        chk(q("v") == "VFOA", "v")
        f0 = int(q("f"))
        if f0:                                    # radio jeszcze nie podało częstotliwości: WSJT-X pomija test
            lim = 5 if core.cat.protocol != "kenth" else 6250          # radiotelefony FM stroją się tylko co krok
            q("F %f" % (f0 + 55)); chk(abs(int(q("f")) - f0 - 55) <= lim, "test rozdzielczości"); q("F %f" % f0)

        def tune(hz):
            """Zmiana częstotliwości i trybu tak, jak robi to rig_set_mode w hamlib 4.7.1."""
            chk(q("F %f" % hz) == "RPRT 0", "F")
            if q("m", 2)[0] != mode:
                for _ in range(2):
                    chk(q("\\get_lock_mode", 2) == ["0", "RPRT 0"], "get_lock_mode: hamlib 4.7 czeka na drugą linię")
                    if q("m", 2)[0] != mode:
                        chk(q("M %s -1" % mode) == "RPRT 0", "M")
                    q("F %f" % hz)
            chk(q("m", 2)[0] == mode, "m po M")

        def poll(f, split=0, ptt=0):
            q("v")
            chk(q("s", 2) == [str(split), "VFOB" if split else "VFOA"], "s")
            if not (split and ptt):
                chk(abs(int(q("f")) - f) <= 5 and q("m", 2)[0] == mode, "odczyt częstotliwości i trybu")
            chk(q("t") == str(ptt), "t")
            if ptt and caps.get("meter_tx"):
                return q("l SWR") and 0, float(q("l RFPOWER_METER_WATTS"))
        tune(F1); poll(F1)
        chk(until(lambda: vfos(ser)[0][0] == F1), "radio nie przestrojone")
        time.sleep(0.4)                          # polecenie trybu idzie zaraz za częstotliwością
        a_mode = vfos(ser)[0][1]

        if not rigs.PROFILES[model]["bands"] or core.rx_only(model):          # odbiornik: nadawania nie wolno udawać
            chk(q("T 1") == "RPRT -9" and q("t") == "0" and not [x for x in log if x[0] != "F"], "odbiornik przyjął nadawanie")
            tune(F2); poll(F2)
            return
        # nadawanie i mierniki
        chk(q("T 1") == "RPRT 0", "T 1")
        chk(until(lambda: "TX" in log), "radio nie nadaje")
        if caps.get("meter_tx") and line == "cat":
            chk(until(lambda: (poll(F1, 0, 1) or (0, 0))[1] > 0), "brak mocy w WSJT-X")
        chk(q("T 0") == "RPRT 0", "T 0")
        chk(until(lambda: log[-1:] == ["RX"]), "radio dalej nadaje")

        # „Fake It”: najpierw częstotliwość, potem nadawanie; po nadawaniu powrót
        for i in range(3):
            del log[:]
            q("F %f" % (F1 - dF)); q("T 1")
            chk(until(lambda: "TX" in log), "Fake It: brak nadawania")
            q("T 0"); q("F %f" % F1); q("m", 2)
            until(lambda: len(log) >= 4)
            chk(log == ["F%d" % (F1 - dF), "TX", "RX", "F%d" % F1], "Fake It: kolejność %s" % log)

        # split w radiu („Rig”): hamlib nie wysyła trybu VFO-B, a musi on być taki sam jak w VFO-A
        if caps.get("split"):
            del log[:]
            chk(q("S 1 VFOB") == "RPRT 0", "S 1")
            q("f"); q("V VFOB"); q("f"); q("V VFOA"); q("V VFOB")
            chk(q("I %f" % (F1 - dF)) == "RPRT 0", "I")
            q("V VFOA"); q("M %s -1" % mode); chk(q("f") == str(F1), "f po V VFOA")
            q("V VFOB"); chk(q("f") == str(F1 - dF), "f VFO-B"); chk(q("x", 2)[0] == mode, "x"); q("V VFOA")
            ok = until(lambda: vfos(ser) == ((F1, a_mode), (F1 - dF, a_mode)))
            chk(ok, "split: VFO w radiu %s, tryb A %s" % (vfos(ser), a_mode))
            until(lambda: core.cat.state.get("split"))
            poll(F1, 1); q("T 1"); chk(until(lambda: log[-1:] == ["TX"]), "split: brak nadawania"); poll(F1, 1, 1)
            q("T 0"); chk(until(lambda: log[-1:] == ["RX"]), "split: dalej nadaje")
            q("I %f" % (F1 - 2 * dF))
            chk(until(lambda: vfos(ser)[1][0] == F1 - 2 * dF) and vfos(ser)[0] == (F1, a_mode), "split: druga zmiana TX %s" % (vfos(ser),))
            chk(q("S 0 currVFO") == "RPRT 0", "S 0")
            until(lambda: not core.cat.state.get("split"))
            poll(F1)
        else:
            chk(q("S 1 VFOB") == "RPRT -11", "split, którego radio nie ma")
        r = q("G TUNE")
        chk(r == ("RPRT 0" if caps.get("atu_tune") else "RPRT -11"), "G TUNE %s" % r)
        tune(F2); poll(F2)
        chk(q("F %d" % (rigs.PROFILES[model]["fmax"] + 1000)) == "RPRT -1", "częstotliwość spoza zakresu przyjęta")

        # inne programy: odpowiedzi rozszerzone, polecenia sklejone, nieznane
        chk(q("+f", 3) == ["get_freq:", "Frequency: %d" % F2, "RPRT 0"], "+f")
        chk(q(";m") == "get_mode:;Mode: %s;Passband: 3000;RPRT 0" % mode, ";m")
        chk(q("+F %d" % F1, 2) == ["set_freq: %d" % F1, "RPRT 0"], "+F")
        chk(q("F%d" % F2) == "RPRT 0" and q("f m", 3) == [str(F2), mode, "3000"], "sklejone polecenia")
        chk(q("\\get_vfo_info VFOA", 5)[:2] == [str(F2), mode], "get_vfo_info")
        for x in ("l FOO", "M FOO 0", "F", "F abc", "?", "\\nic", "+", "G NIC", "L RFPOWER"):
            r = q(x) if x != "+" else "RPRT -"
            chk(r.startswith("RPRT -"), "%s -> %s" % (x, r))
        time.sleep(0.05)
        chk(not g.b, "nadmiar %r" % g.b)
        chk(g.slow < 0.5, "najdłuższa odpowiedź %.2f s" % g.slow)
        # zerwane połączenie w czasie nadawania zwalnia nadajnik
        q("T 1"); until(lambda: log[-1:] == ["TX"]); g.s.close()
        chk(until(lambda: log[-1:] == ["RX"]), "zerwane połączenie nie wyłączyło nadawania")
    except (AssertionError, OSError) as e:
        err.append("%s: %s" % (type(e).__name__, e))
    finally:
        core.cat.disconnect()
        asyncio.run_coroutine_threadsafe(srv.stop(), loop)
        bad += len(err)
        print("%-12s %-6s PTT %-3s %s" % (model, mode, line, "ok" if not err else "BŁĄD " + "; ".join(err)), flush=True)


todo = [(m, None) for m in rigs.PROFILES if len(sys.argv) < 2 or m in sys.argv[1:]]
if len(sys.argv) < 2:
    todo += [("FTDX1200", "rts"), ("FT-991A", "dtr"), ("FT-857", "rts"), ("TS-570D", "rts"), ("IC-7300", "dtr")]
th = [threading.Thread(target=run, args=x + (7930 + i,)) for i, x in enumerate(todo)]
gate = threading.Semaphore(6)


def lane(t):
    with gate:
        t.start()
        t.join()


lanes = [threading.Thread(target=lane, args=(t,)) for t in th]
[x.start() for x in lanes]
[x.join() for x in lanes]
print("BŁĘDY: %d" % bad)
sys.exit(bool(bad))
