"""Wspólna podstawa silników Icom (CI-V) i Kenwood.

Jeden wątek posiada port. Polecenia z panelu, telefonu i rigctld trafiają do kolejki jako funkcje; polecenia o tym
samym kluczu są scalane. Między nimi wątek odpytuje radio. Interfejs publiczny jest taki sam jak w CatEngine (Yaesu).
Klasa pochodna podaje: _open, _hello, _build (listy odczytów), w_* (zapisy) i items() (funkcje okna RADIO).
"""
import logging
import threading
import time
from collections import OrderedDict

from . import port as portmod
from . import rigs
from .menudefs import CTCSS

log = logging.getLogger("ik")


class CatError(Exception):
    pass


class Rejected(CatError):
    """Radio odpowiedziało, że polecenia nie zna albo teraz nie wykona."""


class NoReply(CatError):
    """Brak odpowiedzi w czasie."""


def near(lst, v):
    return min(range(len(lst)), key=lambda i: abs(lst[i] - v))


class EngineBase:
    protocol = "ik"
    RETRY_READ = 2

    def __init__(self, on_change=None, overrides=None, settings=None):
        self.on_change = on_change or (lambda d: None)
        self.overrides = overrides or {}
        self.settings = settings if settings is not None else {}
        self.ser = None
        self.profile = None
        self.model = None
        self.state = {"connected": False}
        self._q = OrderedDict()
        self._ql = threading.Lock()
        self._wake = threading.Event()
        self._stop = threading.Event()
        self._io = threading.RLock()
        self._thread = None
        self._hold = {}
        self._seq = 0
        self.poll_interval = 0.15
        self.sleeping = False
        self.paused = 0
        self.port = None
        self.last_error = ""
        self.raw_listeners = []
        self.auto_info = True
        self._tx_off = False
        self.ptt_line = "cat"
        self._cat_ptt = False
        self.pttl = None
        self._plan = (0, 0, False)
        self._noresp = 0
        self._bad = {}
        self._good = set()
        self.fast, self.slow, self.txr = [], [], []
        self._si = 0

    # ------------------------------------------------------------ połączenie
    def native_usb(self, model):
        """Radio z własnym USB: linie RTS/DTR nie zasilają kabla, a mogą być przypisane do SEND."""
        return False

    def connect(self, port, baud=0, model="auto", stopbits=0, quick=False):
        self.disconnect()
        bauds = [baud] if baud else self.bauds(model)
        prof = rigs.PROFILES.get(model) or {}
        sim = port.upper().startswith("SIM")
        tries = portmod.attempts(self.settings, port, model, self.protocol, bauds, stopbits, prof.get("stopbits", 1), scan=model == "auto",
                                 native_usb=self.native_usb(model), quick=quick)
        if sim:
            tries = [(bauds[0], 1, (0, 0, False))]
        err, cur = None, None
        try:
            for b, st, plan in tries:
                if cur != (b, st, plan[2]):
                    self._close()
                    try:
                        self.ser = self._open(port, b, model, st, plan)
                    except Exception as e:
                        raise CatError("Nie można otworzyć %s: %s" % (port, e))
                    cur = (b, st, plan[2])
                else:
                    portmod.set_lines(self.ser, plan)
                portmod.wait_lines()
                self._reset_rx()
                try:
                    m = self._hello(model)
                except CatError as e:
                    m, err = None, e if not isinstance(e, NoReply) or err is None else err
                    if not self.ser:
                        cur = None
                if m:
                    self._plan = plan
                    r = self._start(m, port, b, st)
                    for k in {m, model}:
                        portmod.remember(self.settings, port, k, {"baud": b, "stop": st, "rts": self._plan[0], "dtr": self._plan[1]})
                    return r
        except CatError:
            self._close()
            raise
        self._close()
        raise CatError(str(err) if err and not isinstance(err, NoReply) else self._no_answer(model, bauds))

    def _no_answer(self, model, bauds):
        return "Radio nie odpowiada (%s bd). Sprawdź port, prędkość w menu radia i czy radio jest włączone." % ", ".join(map(str, bauds))

    def _start(self, model, port, baud, stop=1):
        self.model = model
        p = dict(rigs.PROFILES[model])
        p["caps"] = dict(p["caps"])
        p["unsupported"] = set()
        self.profile = p
        self.port = port
        self.state = {"connected": True, "model": model, "model_name": p["name"], "radio_id": self._id_text(), "baud": baud, "stop": stop,
                      "lines": portmod.plan_text(self._plan), "port": port, "power_on": True, "tx": False, "vfo_mem": "VFO"}
        self._bad, self._good, self._hold, self._noresp = {}, set(), {}, 0
        self.sleeping, self.paused, self._si = False, 0, 0
        self._q.clear()
        self.ptt_line = "cat"
        self._cat_ptt = bool(p["caps"].get("ptt"))       # stan nadawania da się odczytać także przy PTT linią
        if self.settings.get("ptt_line") in ("rts", "dtr") and rigs.can_tx(model):
            try:
                self.pttl = portmod.PttLine(self.settings, self.ser, port)
            except Exception as e:
                raise CatError("Nie można otworzyć portu PTT %s: %s" % (self.settings.get("ptt_port"), e))
            self.ptt_line = self.pttl.line
            p["caps"]["ptt"] = True
        try:
            if self._tx_off or p["caps"].get("ptt"):      # poprzednie połączenie mogło się zerwać w trakcie nadawania
                self._release_tx()
        except CatError:
            pass
        self._tx_off = False
        self._build()
        self._after_open()
        self._probe()
        if self.state.get("tx") and (self._plan[0] or self._plan[1]):
            self._line_keys_tx()
        self._stop.clear()
        self._wake.clear()
        self._thread = threading.Thread(target=self._run, name="ik", daemon=True)
        self._thread.start()
        self.on_change(dict(self.state, profile=self.public_profile()))
        log.info("Połączono z %s na %s @ %d", model, port, baud)
        return self.state

    def _line_keys_tx(self):
        """Po podniesieniu linii radio nadaje: interfejs używa jej jako PTT. Opuść ją natychmiast."""
        r, d, _ = self._plan
        for p in ((0, d, False), (r, 0, False), (0, 0, False)):
            portmod.set_lines(self.ser, p)
            time.sleep(0.15)
            self._probe()
            if not self.state.get("tx"):
                log.warning("Linia portu włącza nadawanie - zostaje opuszczona")
                self._plan = p
                self.state["lines"] = portmod.plan_text(p)
                return

    def _id_text(self):
        return ""

    def _release_tx(self):
        pass

    def _after_open(self):
        pass

    def _before_close(self):
        pass

    def _close(self):
        if self.pttl:
            self.pttl.close()
            self.pttl = None
        try:
            if self.ser:
                self.ser.close()
        except Exception:
            pass
        self.ser = None

    def disconnect(self):
        self._stop.set()
        self._wake.set()
        t = self._thread
        if t and t is not threading.current_thread():
            t.join(timeout=3)
        self._thread = None
        if self.ser and self.state.get("connected"):
            try:
                if self.state.get("tx") or self._tx_off:
                    self._release_tx()
                self._before_close()
            except Exception:
                pass
        self._close()
        was = self.state.get("connected")
        self.state = {"connected": False}
        if was:
            self.on_change({"connected": False})

    @property
    def connected(self):
        return bool(self.ser and self.state.get("connected"))

    def public_profile(self):
        return rigs.public_profile(self.model, self.profile)

    # ------------------------------------------------------------ sondowanie funkcji
    def _probe(self):
        """Krótki odczyt wszystkiego po połączeniu. Polecenia, które radio dwa razy odrzuci, wyłączają swoje przyciski."""
        ch = {}
        for r in self.fast + self.slow:
            for _ in range(2):
                try:
                    self._take(ch, r)
                    self._good.add(r[0])
                    break
                except Rejected:
                    self._note_bad(r)
                    time.sleep(0.02)
                except CatError:
                    break
        if ch.get("freq_a"):
            self.state["band"] = rigs.band_of(self.profile, ch["freq_a"])

    def _line(self, on):
        """PTT linią interfejsu (radia bez nadawania przez CAT)."""
        try:
            self.pttl.set(on)
        except Exception as e:
            if self.pttl.own:                    # osobny port PTT padł (np. wyjęty kabel): połączenie z radiem zostaje
                self.last_error = "PTT: %s" % e
                self._tx_off = False
                self.state["tx"] = False
                self.on_change({"tx": False, "ptt_fail": True, "error": "Nie udało się włączyć nadawania linią %s: %s" % (self.ptt_line.upper(), e)}
                               if on else {"tx": False, "ptt_fail": True})
                return
            raise CatError("PTT: %s" % e)
        self._raw("TX", "%s=%d%s" % (self.ptt_line.upper(), on, " (%s)" % self.settings["ptt_port"] if self.pttl.own else ""))
        self._tx_off = False

    # odczyt = (klucz funkcji, funkcja zwracająca słownik zmian stanu, zależny_od_trybu)
    def _take(self, ch, r):
        try:
            d = r[1]() or {}
        except (ValueError, IndexError, KeyError, TypeError) as e:
            log.debug("niezrozumiała odpowiedź (%s): %r", r[0], e)       # ucięta albo przekłamana ramka – pomijamy
            return
        for k, v in d.items():
            self._set(ch, k, v)

    def _note_bad(self, r):
        k = r[0]
        if k in self._good or k in ("freq", "mode", "tx", "s"):
            return
        b = self._bad.setdefault(k, [0, set()])
        b[0] += 1
        b[1].add(self.state.get("mode_a"))
        if b[0] >= 2 and (len(b[1]) >= 2 or not (len(r) > 2 and r[2])):
            self._drop(k)

    def _drop(self, k):
        self.slow = [r for r in self.slow if r[0] != k]
        self.txr = [r for r in self.txr if r[0] != k]
        c = self.profile["caps"]
        if k in ("freq_b", "vfo", "mem_ch"):
            return
        self.profile["unsupported"].add(k)
        if k in c:
            c[k] = [] if isinstance(c[k], list) else False
        if k == "tone":
            c["dcs_ok"] = False
        c["clar"] = bool(c.get("rit") or c.get("xit"))
        c["fm_panel"] = bool(c.get("rpt") or c.get("tone") or c.get("mem_ch"))
        log.info("%s: radio odrzuca %s – wyłączam", self.model, k)
        if self.state.get("connected") and self._thread:
            self.on_change({"profile": self.public_profile()})

    # ------------------------------------------------------------ kolejka
    def q(self, key, fn):
        if not self.connected:
            return False
        with self._ql:
            if key is None:
                self._seq += 1
                key = "#%d" % self._seq
            self._q.pop(key, None)
            self._q[key] = fn
        self._wake.set()
        return True

    def call(self, fn, timeout=6.0):
        """Wykonaj fn w wątku radia i zwróć wynik (narzędzia: pamięci, zegar, terminal)."""
        if threading.current_thread() is self._thread:
            return fn()
        if not self.connected:
            raise CatError("Brak połączenia")
        box, ev = {}, threading.Event()

        def job():
            try:
                box["r"] = fn()
            except Exception as e:
                box["e"] = e
            ev.set()
        self.q(None, job)
        if not ev.wait(timeout):
            raise CatError("Radio nie odpowiedziało na czas")
        if "e" in box:
            raise box["e"]
        return box.get("r")

    def _drain(self):
        while True:
            with self._ql:
                if not self._q or self._stop.is_set():
                    return
                key, fn = self._q.popitem(last=False)
            try:
                fn()
            except Rejected:
                self._raw("RX", "(radio odrzuciło polecenie %s)" % key)
                self._rejected(key)
            except NoReply:
                if key == "TX" and self._tx_off:
                    self._requeue_tx(fn)
                    return
            except CatError:
                if key == "TX" and self._tx_off:          # puszczenie nadajnika nie może zginąć
                    self._requeue_tx(fn)
                raise

    def _requeue_tx(self, fn):
        with self._ql:
            self._q.setdefault("TX", fn)
        time.sleep(0.05)

    def _rejected(self, key):
        """Zapis odrzucony: przestań wstrzymywać odczyt, żeby panel wrócił do stanu radia."""
        for k in list(self._hold):
            if key.endswith(k):
                self._hold.pop(k, None)
        if key == "TX" and not self._tx_off:
            self.on_change({"tx": False, "ptt_fail": True, "error": "Radio odmówiło włączenia nadajnika (poza pasmem nadawania albo blokada TX)"})
            self.state["tx"] = False

    # ------------------------------------------------------------ pętla
    def _run(self):
        fails = 0
        while not self._stop.is_set():
            try:
                self._drain()
                if self.paused:
                    self._wake.wait(0.02)
                    self._wake.clear()
                    continue
                if self.sleeping:
                    if self._awake():
                        self.sleeping, self._noresp = False, 0
                        self.state["power_on"] = True
                        self._after_open()
                        self.on_change({"power_on": True, "sleeping": False})
                    else:
                        self._wake.wait(1.0)
                        self._wake.clear()
                    fails = 0
                    continue
                for r in list(self.fast):
                    self._drain()
                    self._poll(r)
                    if self.sleeping:
                        break
                if self.state.get("tx"):
                    for r in list(self.txr):
                        self._drain()
                        self._poll(r)
                elif self.slow and not self.sleeping:
                    for _ in range(min(3, len(self.slow))):
                        self._drain()
                        self._poll(self.slow[self._si % len(self.slow)])
                        self._si += 1
                        if not self.slow:
                            break
                fails = 0
            except CatError as e:
                fails += 1
                log.warning("błąd portu: %s", e)
                if fails > 5:
                    self.state["connected"] = False
                    self._tx_off = self._tx_off or bool(self.state.get("tx"))
                    self._close()
                    self.on_change({"connected": False, "lost": True, "error": "Utracono połączenie z radiem: %s" % e})
                    return
                self._wake.wait(0.2)
            except Exception:
                log.exception("pętla")
                self._wake.wait(0.2)
            try:
                self._idle(self.poll_interval)
            except CatError:
                pass

    def _idle(self, t):
        self._wake.wait(t)
        self._wake.clear()

    def _awake(self):
        try:
            return bool(self.fast and self.fast[0][1]() is not None)
        except CatError:
            return False

    def _poll(self, r):
        if self._stop.is_set():
            return
        ch = {}
        try:
            self._take(ch, r)
            self._noresp = 0
            self._good.add(r[0])
        except Rejected:
            self._noresp = 0
            self._note_bad(r)
        except NoReply:
            self._noresp += 1
            if self._noresp >= 8 and not self.sleeping:
                self.sleeping = True
                self.state["power_on"] = False
                self.on_change({"power_on": False, "sleeping": True})
            return
        if ch:
            self._changed(ch)

    def _changed(self, ch):
        if "freq_a" in ch:
            self._set(ch, "band", rigs.band_of(self.profile, ch["freq_a"]))
        if "tx" in ch:
            if self._tx_off:
                if ch["tx"]:
                    self._requeue_tx(self._release_tx)
            if not ch["tx"]:
                self._tx_off = False
                for k in ("po", "alc", "comp", "idd"):
                    if self.state.get(k):
                        self.state[k] = 0
                        ch[k] = 0
        self.on_change(ch)

    def _set(self, ch, k, v):
        h = self._hold.get(k)
        if h and h > time.time():
            return
        if self.state.get(k) != v:
            self.state[k] = v
            ch[k] = v
        elif k == "tx" and self._tx_off and not v:
            self._tx_off = False

    def hold(self, *fields, t=0.8):
        until = time.time() + t
        for f in fields:
            self._hold[f] = until

    def _raw(self, d, t):
        for f in list(self.raw_listeners):
            try:
                f(d, t)
            except Exception:
                pass

    # ------------------------------------------------------------ akcje wspólne
    def put_state(self, **kw):
        self.state.update(kw)
        self.hold(*kw)
        self.on_change(dict(kw))

    def max_power(self):
        p = self.profile
        return p.get("band_power", {}).get(self.state.get("band")) or p["max_power"]

    def set_freq(self, hz, vfo="A"):
        hz = int(hz)
        p = self.profile
        if hz < p.get("fmin", 30_000) or hz > p["fmax"]:
            return False
        k = "freq_a" if vfo == "A" else "freq_b"
        kw = {k: hz}
        if vfo == "A":
            kw["band"] = rigs.band_of(p, hz)
        self.put_state(**kw)
        return self.q("F" + k, lambda: self.w_freq(vfo, hz))

    def set_b(self, hz, mode=None):
        """VFO-B dla pracy split: tryb (kopia A=B albo chwilowe przełączenie na VFO-B) i częstotliwość."""
        p, hz = self.profile, int(hz)
        if hz < p.get("fmin", 30_000) or hz > p["fmax"] or mode and mode not in p["modes"]:
            return False
        if not mode:
            return self.set_freq(hz, "B")
        copy = self.cap("a_to_b") and mode == self.state.get("mode_a")
        if not copy and not self.can_mode_b():
            return False

        def job():
            try:
                if copy:
                    self.w_action("a_to_b")
                else:
                    self.w_mode_b(mode)
            finally:                             # częstotliwość nadawania musi dojść także wtedy, gdy radio odrzuci kopię
                self.w_freq("B", hz)
            self.put_state(freq_b=hz)
        self.put_state(freq_b=hz)
        return self.q(None, job)

    def can_mode_b(self):
        return False

    def set_mode(self, name):
        if name not in self.profile["modes"]:
            return False
        self.put_state(mode_a=name)
        self.q("Mmode_a", lambda: self.w_mode(name))
        return True

    def set_band(self, name, ft_mode=None, auto_sideband=True):
        b = rigs.band_entry(self.profile, name)
        if not b:
            return False
        modes = self.profile["modes"]
        if ft_mode in ("FT8", "FT4"):
            dial = (rigs.FT8_DIAL if ft_mode == "FT8" else rigs.FT4_DIAL).get(name)
            if dial:
                self.set_freq(dial)
                self.set_mode("DATA-U" if "DATA-U" in modes else "USB")
                return True
        mem = self.state.get("band_mem", {}).get(name)
        if mem and mem[0] and b[1] <= mem[0] <= b[2]:
            self.set_freq(mem[0])
            if mem[1] in modes:
                self.set_mode(mem[1])
            return True
        self.set_freq(b[3])
        cur = self.state.get("mode_a")
        if name in ("UKF", "AIR", "MW"):
            self.set_mode({"UKF": "WFM", "AIR": "AM", "MW": "AM"}[name])
        elif cur in ("WFM", "AM") and "USB" in modes and b[3] < 144_000_000:
            self.set_mode(rigs.default_sideband(b[3]) if name != "60" else "USB")
        elif auto_sideband and cur in ("LSB", "USB"):
            self.set_mode("USB" if name == "60" else rigs.default_sideband(b[3]))
        return True

    def ptt(self, on):
        if not self.profile["caps"].get("ptt"):
            return False
        on = bool(on)
        self.put_state(tx=on)
        self._tx_off = not on
        self.q("TX", (lambda: self.w_ptt(True)) if on else self._release_tx)
        return True

    def reads_tx(self):
        return any(r[0] == "tx" for r in self.fast)

    def cap(self, name):
        return bool(self.profile["caps"].get(name))

    def set_level(self, name, v):
        lv = self.profile["caps"].get("lvl", {}).get(name)
        if not self.cap(name):
            return False
        v = int(v)
        if name == "pwr" and not self.profile["caps"].get("pwr_pct"):
            v = max(self.profile["min_power"], min(int(self.max_power()), v))
        elif lv:
            v = max(lv[0], min(lv[1], v))
        self.put_state(**{name: v})
        self.q("L" + name, lambda: self.w_level(name, v))
        return True

    def toggle(self, name, on=None):
        if on is None:
            on = not self.state.get(name)
        on = bool(on)
        if name == "power_on":
            return self.power(on)
        if not self.cap(name):
            return False
        self.put_state(**{name: on})
        self.q("T" + name, lambda: self.w_toggle(name, on))
        return True

    def select(self, name, value):
        lst = self.profile["caps"].get(name)
        if not lst or value not in lst:
            return False
        self.put_state(**{name: value})
        self.q("S" + name, lambda: self.w_select(name, value))
        return True

    def action(self, name):
        cap = {"clar_clear": "clar", "qmb_store": "qmb", "qmb_recall": "qmb", "band_up": "band_updown", "band_down": "band_updown"}.get(name, name)
        if not self.cap(cap):
            return False
        if name == "atu_tune":
            self.put_state(atu_tuning=True)
        self.q(None, lambda: self.w_action(name))
        return True

    def clar_step(self, hz):
        if not self.cap("clar"):
            return
        lim = 9990 if self.protocol == "kenwood" else 9999
        v = max(-lim, min(lim, int(self.state.get("clar") or 0) + int(hz)))
        self.put_state(clar=v)
        self.q("Cclar", lambda: self.w_clar(v))

    def power(self, on):
        if not self.ser or not self.cap("power_onoff"):
            return False
        if on:
            def seq():
                try:
                    with self._io:
                        self.w_power_on()
                except Exception as e:
                    self.last_error = str(e)
                end = time.time() + 12
                while time.time() < end and self.connected:
                    time.sleep(0.5)
                    if not self.sleeping:
                        self.on_change({"info": "Radio włączone"})
                        return
                if self.connected:
                    self.on_change({"error": "Radio nie potwierdziło włączenia - sprawdź zasilacz i kabel"})
            self.sleeping = True
            threading.Thread(target=seq, daemon=True).start()
        else:
            def off():
                if self.state.get("tx"):
                    self._release_tx()
                try:
                    self.w_power_off()
                except Rejected:                 # model nie ma tego polecenia: przycisk znika, praca trwa dalej
                    self.sleeping = False
                    self.profile["caps"]["power_onoff"] = False
                    self.state["power_on"] = True
                    self.on_change({"power_on": True, "sleeping": False, "profile": self.public_profile(),
                                    "error": "To radio nie przyjmuje wyłączania przez CAT"})
                    return
                self.sleeping = True
            self.q("PWR", off)
            self.state["power_on"] = False
            self.on_change({"power_on": False, "sleeping": True})
        return True

    def pause(self):
        self.paused += 1
        self._wake.set()

    def resume(self):
        self.paused = max(0, self.paused - 1)
        self._wake.set()

    # zgodność z CatEngine
    def send(self, cmd, key=None):
        return False

    def ask(self, cmd, timeout=1.0):
        return self.query(cmd, timeout)

    def query(self, cmd, timeout=2.0):
        raise CatError("Terminal niedostępny")

    def _split_shift(self, shift, offset_hz):
        """Radio bez przesunięcia przemiennikowego: nadawanie na VFO-B (SPLIT)."""
        if shift and offset_hz and self.cap("split"):
            tx = int(self.state["freq_a"]) + (offset_hz if int(shift) == 1 else -offset_hz)
            self.w_freq("B", tx)
            self.w_toggle("split", True)
            self.put_state(freq_b=tx, split=True)
            self._auto_split = True
        elif not shift and getattr(self, "_auto_split", False):
            self.w_toggle("split", False)
            self.put_state(split=False)
            self._auto_split = False

    # przemiennik / ton na VFO
    def set_repeater(self, shift=None, offset_hz=None, tone_mode=None, ctcss=None, dcs=None):
        c = self.profile["caps"]
        kw = {}
        if shift is not None:
            kw["rpt_shift"] = int(shift)
        if tone_mode is not None and c.get("tone"):
            kw["tone_mode"] = int(tone_mode)
        if ctcss:
            kw["tone"] = near(CTCSS, float(ctcss))
        self.put_state(**kw)
        self.q(None, lambda: self.w_repeater(shift, offset_hz, tone_mode, ctcss, dcs))
        return True

    def items(self):
        return []
