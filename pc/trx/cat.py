"""Silnik CAT dla radiostacji Yaesu z protokołem ASCII (FT-450 i nowsze).

Jeden wątek posiada port COM. Inne części programu (panel, telefon,
rigctld) wrzucają polecenia do kolejki; polecenia tego samego rodzaju
(np. kolejne FA przy kręceniu kółkiem) są scalane, więc radio dostaje
tylko ostatnią wartość. Pomiędzy poleceniami wątek odpytuje radio i
aktualizuje słownik stanu.

Odpytywane są tylko polecenia, które model ma według instrukcji CAT (rigs.PROFILES[..]["cmdset"]).
Jeśli radio mimo to odrzuca polecenie w kilku trybach, silnik uznaje je za nieobsługiwane,
wyłącza odpowiadające mu przyciski i przesyła nowy profil do panelu i telefonu.

Radio pracuje w trybie Auto Information (AI1): samo wysyła zmiany z panelu, więc gałka mocy czy
głośności widoczna jest od razu. Odpytywanie zostaje jako zabezpieczenie.
"""
import os
import re
import sys
import threading
import time
import logging
from collections import OrderedDict

from . import port as portmod
from . import rigs

log = logging.getLogger("cat")

FAST_POLL = ["IF;", "SM0;", "TX;"]
TX_POLL = ["RM5;", "RM6;", "RM4;", "RM3;", "RM7;"]
SLOW_POLL = ["FB;", "AG0;", "RG0;", "SQ0;", "MG;", "PC;", "KS;", "NB0;", "NR0;",
             "BC0;", "GT0;", "PA0;", "RA0;", "VX;", "LK;", "AC;", "SH0;",
             "IS0;", "CO00;", "RL0;", "TS;", "OS0;", "CT0;", "MC;"]

# funkcja/przycisk -> polecenie CAT, którego wymaga (do wyliczania "caps" z zestawu poleceń)
CAP_CMD = {"fine": "FN", "txw": "TS", "zin": "ZI", "qmb": "QI", "atu": "AC", "atu_tune": "AC", "contour": "CO",
           "dnf": "BC", "dnr": "NR", "nr": "NR", "nb": "NB", "notch": "BP", "vox": "VX", "lock": "LK",
           "xit": "XT", "power_onoff": "PS", "dt": "DT", "mt": "MT", "proc": "PR", "af": "AG", "rf": "RG",
           "sql": "SQ", "mic": "MG", "pwr": "PC", "ks": "KS", "nr_level": "RL", "width": "SH", "shift": "IS",
           "swap": "SV", "clar": "RC", "mem": "MC", "rpt": "OS", "tone": "CT", "ipo": "PA",
           "att": "RA", "agc": "GT", "band_updown": "BU", "monitor": "ML", "cw_keyer": "KY", "dvs": "PB"}


def derive_caps(p):
    """Uzupełnij caps profilu na podstawie zestawu poleceń i poleceń uznanych za nieobsługiwane."""
    caps = dict(p["caps"])
    un = set(p.get("unsupported", ()))
    has = lambda c: rigs.has_cmd(p, c) and c not in un
    need = dict(CAP_CMD, **({"nb": "NL", "nr": "RL"} if p["cmd"]["nb_by_level"] else {}))
    for cap, c in need.items():
        cur = caps.get(cap, True)
        if isinstance(cur, list):
            if not has(c):
                caps[cap] = []
        else:
            caps[cap] = bool(cur) and has(c)
    caps["a_to_b"] = bool(p["caps"].get("a_to_b", True)) and has(p["cmd"]["a_to_b"][:2])
    caps["b_to_a"] = has("BA")
    sp = p["cmd"]["split"]
    caps["split"] = bool(p["caps"].get("split", True)) and has(sp)
    rit = "CF" if p["cmd"]["rit"].startswith("CF") else "RT"
    caps["rit"] = has(rit)
    caps["clar"] = caps["rit"] and (has("RU") or has("RC") or p["cmd"]["rit"] == "CF710")
    if p["cmd"]["rit"] == "CF":
        caps["xit"] = False
    elif p["cmd"]["rit"] == "CF710":
        caps["xit"] = has("CF")
    mt = p.get("mem")
    caps["mem_read"] = bool(mt) and has("MR") and bool(p.get("channels"))
    caps["mem_write"] = bool(mt) and p["cmd"]["mem_write"] and (has("MW") or has("MT")) and bool(p.get("channels"))
    caps["rpt"] = has("OS")
    caps["tone"] = has("CT") and has("CN")
    caps["fm_panel"] = caps["rpt"] and caps["tone"] and any(b[1] >= 28_000_000 for b in p["bands"])
    caps["meters"] = [m for m in p["caps"].get("meters", []) if has("RM") or m == "S"]
    caps["meter_tx"] = has("RM")
    caps["meter_vdd"] = "VDD" in caps["meters"]
    caps["mycall"] = bool(p["caps"].get("mycall"))
    caps["menu"] = bool(p.get("menu"))
    caps["read_back"] = True
    caps["catalog"] = True
    caps["clock_tab"] = bool(caps.get("dt") and p["cmd"]["has_dt"]) or caps["mycall"]
    caps["rf_max"] = p["cmd"]["rf_max"]
    caps["shift_max"] = p["cmd"]["shift_max"]
    caps["dt"] = caps.get("dt", True) and p["cmd"]["has_dt"]
    return caps


def model_poll(p):
    """Dodatkowe odpytywanie zależne od modelu."""
    out = []
    if p["cmd"]["split"] == "ST":
        out.append("ST;")
    else:
        out.append("FT;")
    if p["caps"].get("fine"):
        out.append("FN;")
    if p["cmd"]["has_vdd"] and "VDD" in p["caps"].get("meters", []):
        out.append("RM8;")
    out.append("CN0;" if p.get("tone2") else "CN00;")
    if p["caps"].get("proc"):
        out.append(p["cmd"]["proc_read"])
    if p["caps"].get("notch"):
        out.append(p["cmd"]["notch_read"])
    if p["cmd"]["nb_by_level"]:
        out.append("NL0;")
    if p["cmd"]["pa_by_band"]:
        out += ["PA1;", "PA2;"]
    if p["cmd"]["mc_vfo"]:
        out.append("MC0;")
    if p["cmd"]["rit"].startswith("CF"):
        out.append("CF000;" if p["cmd"]["rit"] == "CF710" else "CF0;")
    return out


class CatError(Exception):
    pass


def open_serial(port, baud, stopbits=1, plan=(1, 0, False)):
    if port.upper().startswith("SIM"):
        from .sim import SimSerial
        model = port.split(":", 1)[1] if ":" in port else "FTDX10"
        return SimSerial(model if rigs.PROFILES.get(model, {}).get("protocol") == "new" else "FTDX10")
    return portmod.open_port(port, baud, stopbits, *plan)


def list_ports():
    out = []
    try:
        from serial.tools import list_ports as lp
        links = {}
        by_id = "/dev/serial/by-id"          # Linux: nazwa stała, niezależna od kolejności podłączania
        if os.path.isdir(by_id):
            for n in sorted(os.listdir(by_id)):
                links.setdefault(os.path.realpath(os.path.join(by_id, n)), os.path.join(by_id, n))
        for p in lp.comports():
            if sys.platform.startswith("linux") and p.device.startswith("/dev/ttyS") and not p.hwid.strip("n/a"):
                continue                     # nieistniejące porty płyty głównej
            dev = links.get(p.device, p.device)
            out.append({"port": dev, "desc": (p.description or "") + (" (%s)" % p.device if dev != p.device else "")})
    except Exception:
        pass
    out.append({"port": "SIM", "desc": "Symulator wybranego modelu (demo bez radia)"})
    return out


class CatEngine:
    protocol = "new"

    def __init__(self, on_change=None, overrides=None, settings=None):
        self.on_change = on_change or (lambda d: None)
        self.overrides = overrides or {}
        self.settings = settings if settings is not None else {}
        self._head = "1"           # FTX-1: 1 = sam panel, 2 = ze wzmacniaczem SPA-1
        self.pttl = None           # PTT linią RTS/DTR zamiast przez CAT
        self.ser = None
        self.profile = None
        self.model = None
        self.state = {"connected": False}
        self._queue = OrderedDict()
        self._line_want = self._sending = False
        self._qlock = threading.Lock()
        self._wake = threading.Event()
        self._io = threading.Lock()
        self._thread = None
        self._stop = threading.Event()
        self._hold = {}            # pole -> czas, do którego ignorujemy odczyt (po zmianie z panelu)
        self._slow_i = 0
        self._seq = 0
        self.poll_interval = 0.15
        self.sleeping = False      # radio wyłączone (PS0) - odpytujemy tylko PS
        self.paused = 0            # >0: pętla odpytywania wstrzymana (np. operacje na pamięciach)
        self.port = None
        self.last_error = ""
        self.raw_listeners = []    # funkcje(kierunek, tekst) do terminala CAT
        self.auto_info = True      # tryb AI (ustawienie programu)
        self._rx = b""             # bufor odebranych znaków
        self._tx_off = False       # czekamy na potwierdzenie, że nadajnik puścił
        self._noresp = 0

    # ------------------------------------------------------------ połączenie
    def _hello(self, tmo):
        """Odpowiedź na ID;. Po próbie ze złą prędkością w radiu mogą zostać śmieci i pierwszą odpowiedzią bywa '?;'."""
        self._rx = b""
        for i in range(4):
            r = self._xfer("ID;", timeout=tmo)
            if r is None:
                return None
            if r.startswith("ID"):
                return r
            time.sleep(0.03)
        return None

    def connect(self, port, baud=0, model="auto", stopbits=0, quick=False):
        self.disconnect()
        self.other = ""
        prof = rigs.PROFILES.get(model) or {}
        first = [prof["baud"]] if prof else []
        bauds = [baud] if baud else first + [b for b in rigs.BAUD_CANDIDATES if b not in first]
        plans = portmod.attempts(self.settings, port, model, "new", bauds, stopbits, prof.get("stopbits", 2), scan=model == "auto", quick=quick)
        if port.upper().startswith("SIM"):
            plans = [(bauds[0], 1, (1, 0, False))]
        cur, ser, garbage = None, None, 0
        try:
            for i, (b, st, plan) in enumerate(plans):
                if cur != (b, st, plan[2]):
                    if ser:
                        ser.close()
                    ser = self.ser = None
                    try:
                        ser = self.ser = open_serial(port, b, st, plan)
                    except Exception as e:
                        raise CatError("Nie można otworzyć %s: %s" % (port, e))
                    cur = (b, st, plan[2])
                else:
                    portmod.set_lines(ser, plan)
                portmod.wait_lines()
                try:
                    ser.reset_input_buffer()
                except Exception:
                    pass
                self._junk = 0
                try:
                    rid = self._hello(0.2 + 200.0 / b if not quick else 0.4)
                except CatError as e:
                    log.info("%s @ %d: %s", port, b, e)
                    rid, cur = None, None
                garbage += self._junk
                if not rid:
                    continue
                if model == "auto" and re.fullmatch(r"ID(\d{3})?;", rid):
                    # Kenwood podaje ID 3-cyfrowe; samo "ID;" to echo naszej ramki, czyli szyna CI-V (Icom)
                    self.other = "kenwood" if len(rid) == 6 else "civ"
                    raise CatError("Na tym porcie jest radio innego producenta")
                if rid == "ID;":
                    continue                    # echo kabla, nie odpowiedź radia
                res = self._connected(rid, port, b, st, plan, model)
                ser = None
                return res
        finally:
            if ser:
                try:
                    ser.close()
                except Exception:
                    pass
                self.ser = None
        tried = ", ".join(str(b) for b in dict.fromkeys(p[0] for p in plans))
        if garbage:
            raise CatError("Z %s przychodzą nieczytelne znaki (próbowano %s bd). Sprawdź CAT RATE w menu radia i czy to właściwy port." % (port, tried))
        menu = prof.get("cat_menu")
        raise CatError("Radio nie odpowiada (%s bd). Sprawdź port%s, CAT RATE%s i czy radio jest włączone. "
                       "Pomoże TEST POŁĄCZENIA w Ustawieniach → Radio."
                       % (tried, "" if prof.get("rs232") else " (Enhanced)", " (menu %s)" % menu if menu else ""))

    def _connected(self, rid, port, b, st, plan, model):
        radio_id = rid[2:6]
        det = rigs.ID_TO_MODEL.get(radio_id)
        asked = model
        if model == "auto":
            if not det:
                raise CatError("Radio odpowiada ID %s – tego ID nie ma w programie. Wybierz model ręcznie "
                               "w Ustawieniach (program użyje formatów najbliższej rodziny)." % radio_id)
            model = det
        elif det and det != model:
            log.warning("Wybrano %s, a radio zgłasza ID %s (%s)", model, radio_id, det)
        self.model = model
        self.profile = self._make_profile(model)
        self.port = port
        self.state = {"connected": True, "model": model, "model_name": self.profile["name"], "radio_id": radio_id,
                      "baud": b, "stop": st, "port": port}
        try:
            tx = self._xfer("TX;") or ""
            # radio kluczowane przez CAT po zerwanym połączeniu albo awarii programu - zwolnij nadajnik
            if tx.startswith("TX1"):
                log.warning("Radio nadawało przez CAT przy łączeniu - zwalniam nadajnik")
                self._xfer("TX0;", expect=False)
            elif tx.startswith("TX2") and (plan[0] or plan[1]):
                plan = self._line_keys_tx(plan)
        except CatError:
            self.state = {"connected": False}
            raise
        try:
            self.pttl = portmod.PttLine(self.settings, self.ser, port)
        except Exception as e:
            self.state = {"connected": False}
            raise CatError("Nie można otworzyć portu PTT %s: %s" % (self.settings.get("ptt_port"), e))
        for m in {asked, model}:
            portmod.remember(self.settings, port, m, {"baud": b, "stop": st, "rts": plan[0], "dtr": plan[1]})
        self.state["lines"] = portmod.plan_text(plan)
        self._plan = plan
        self._tx_off = False
        self._noresp = 0
        self.sleeping = False
        self.paused = 0
        self._queue.clear()
        self._ai(True)
        self._stop.clear()
        self._thread = threading.Thread(target=self._run, name="cat", daemon=True)
        self.on_change(dict(self.state, profile=self.public_profile()))     # przed startem wątku: potem idą już odczyty
        self._thread.start()
        log.info("Połączono z %s (ID %s) na %s @ %d 8N%d, %s", model, radio_id, port, b, st, portmod.plan_text(plan))
        return self.state

    def _line_keys_tx(self, plan):
        """Po podniesieniu linii radio nadaje: interfejs używa jej jako PTT. Opuść ją natychmiast."""
        for p in ((0, plan[1], False), (plan[0], 0, False), (0, 0, False)):
            portmod.set_lines(self.ser, p)
            time.sleep(0.12)
            if (self._xfer("TX;") or "").startswith("TX0"):
                log.warning("Linia portu włącza nadawanie - zostaje opuszczona")
                return p
        portmod.set_lines(self.ser, (0, 0, False))
        if self._xfer("ID;"):
            return (0, 0, False)
        menu = self.profile.get("cat_menu")
        raise CatError("Linia RTS na tym porcie włącza nadawanie, a radio bez niej nie odpowiada. W menu radia ustaw CAT RTS "
                       "na DISABLE%s i połącz ponownie." % (" (menu %s)" % menu if menu else ""))

    def _make_profile(self, model):
        p = dict(rigs.PROFILES[model])
        p["cmd"] = dict(p["cmd"], **self.overrides.get(model, {}))
        p["unsupported"] = set()
        from . import menudefs
        try:
            p["menu"] = bool(menudefs.load(model))
        except Exception:
            p["menu"] = False
        p["caps"] = derive_caps(p)
        self._nq = {}
        self._nqn = {}
        self._good = set()
        return p

    def public_profile(self):
        return rigs.public_profile(self.model, self.profile)

    def _usable(self, cmd):
        """Czy wolno wysłać/odpytać polecenie (zestaw poleceń modelu i brak '?;')."""
        p = self.profile
        c = cmd[:2]
        return rigs.has_cmd(p, c) and c not in p.get("unsupported", ())

    # Polecenia, których nigdy nie wyłączamy (podstawa pracy programu).
    NEVER_MARK = {"FA", "FB", "IF", "MD", "SM", "RM", "TX", "PS", "ID", "AI", "BS", "AG", "PC", "VS", "ST", "FT",
                  "OI", "SQ", "MC", "MR"}

    def _mark_unsupported(self, cmd):
        """Polecenie uznajemy za nieobsługiwane dopiero, gdy radio odrzuca je w co najmniej dwóch różnych
        trybach i nigdy nie odpowiedziało poprawnie. Wiele odczytów zależy od trybu (np. SH/IS/CO w FM
        dają '?;' na FT-991A) – tych nie wolno wyłączać po jednym trybie."""
        c = cmd[:2]
        if c in self.NEVER_MARK or c in self._good:
            return
        modes = self._nq.setdefault(c, set())
        modes.add(self.state.get("mode_a"))
        self._nqn[c] = self._nqn.get(c, 0) + 1
        if self._nqn[c] >= 4 and len(modes) >= 2 and c not in self.profile["unsupported"]:
            self.profile["unsupported"].add(c)
            self.profile["caps"] = derive_caps(self.profile)
            log.info("%s: radio nie obsługuje %s – wyłączam", self.model, c)
            self.on_change({"profile": self.public_profile()})

    def _mark_good(self, cmd):
        c = cmd[:2]
        if c in self._good:
            return
        self._good.add(c)
        if c in self.profile["unsupported"]:
            self.profile["unsupported"].discard(c)
            self.profile["caps"] = derive_caps(self.profile)
            self.on_change({"profile": self.public_profile()})

    def disconnect(self):
        self._stop.set()
        self._wake.set()
        if self._thread and self._thread is not threading.current_thread():
            self._thread.join(timeout=2)
        self._thread = None
        if self.pttl:
            self.pttl.close()
            self.pttl = None
        if self.ser:
            try:
                if self.state.get("tx") or self._tx_off:
                    self.ser.write(b"TX0;")
                    time.sleep(0.05)
                if self.auto_info and self._usable("AI"):
                    self.ser.write(b"AI0;")
                self.ser.close()
            except Exception:
                pass
        self.ser = None
        was = self.state.get("connected")
        self.state = {"connected": False}
        if was:
            self.on_change({"connected": False})

    @property
    def connected(self):
        return bool(self.ser and self.state.get("connected"))

    # ------------------------------------------------------------ niskopoziomowe I/O
    def _xfer(self, cmd, tries=1, expect=True, timeout=0.25):
        """Wyślij polecenie; jeśli expect, odczytaj odpowiedź do ';'."""
        with self._io:
            for _ in range(tries):
                try:
                    if expect:
                        self._flush_stale()
                    self.ser.write(cmd.encode("ascii"))
                    self._raw("TX", cmd)
                    if not expect:
                        return None
                    txt = self._read_reply(cmd, timeout)
                except Exception as e:
                    self.last_error = str(e)
                    raise CatError(str(e))
                if txt:
                    return txt
            return None

    def _ai(self, on):
        if self.auto_info and self._usable("AI"):
            self._xfer("AI%d;" % on, expect=False)

    def _pull(self):
        n = getattr(self.ser, "in_waiting", 0)
        if n:
            self._rx += self.ser.read(n)
            if len(self._rx) > 8192:
                self._rx = b""

    def _pop_frame(self):
        i = self._rx.find(b";")
        if i < 0:
            return None
        f, self._rx = self._rx[:i + 1], self._rx[i + 1:]
        return f.decode("ascii", "replace").strip()

    def _read_frame(self, timeout):
        """Jedna odpowiedź do ';'. Limit liczony jest od ostatniego odebranego znaku."""
        end = time.monotonic() + timeout
        while True:
            f = self._pop_frame()
            if f is not None:
                return f
            self._pull()
            if b";" in self._rx:
                continue
            if time.monotonic() >= end:
                return None
            b = self.ser.read(1)
            if b:
                self._rx += b
                end = time.monotonic() + timeout

    def _unsolicited(self, txt):
        """Ramka, o którą nie pytaliśmy: zmiana z panelu radia (AI) albo spóźnione '?;'."""
        if txt.startswith("?"):
            self._raw("RX", "(pominięte) " + txt)
            return
        self._raw("RX", "(AI) " + txt)
        if not self.paused:
            self._parse(txt)

    def _flush_stale(self):
        """Przed pytaniem obsłuż wszystko, co już przyszło, żeby nie wzięto tego za odpowiedź."""
        self._pull()
        while True:
            f = self._pop_frame()
            if f is None:
                break
            self._unsolicited(f)
        if self._rx:                              # ramka w połowie odebrana
            f = self._read_frame(0.05)
            if f:
                self._unsolicited(f)
            else:
                self._rx = b""

    def _read_reply(self, cmd, timeout=0.25):
        """Odpowiedź pasująca do zapytania (ten sam 2-literowy prefiks) albo '?;'.
        Ramki nie na temat (zmiany z panelu, spóźnione) obsługiwane są osobno."""
        want = cmd[:2]
        for _ in range(12):
            txt = self._read_frame(timeout)
            if not txt:
                self._junk = getattr(self, "_junk", 0) + len(self._rx)       # znaki bez ';' = zła prędkość
                return None
            if txt.startswith(want):
                self._raw("RX", txt)
                return txt
            if txt.startswith("?"):
                # może to spóźnione odrzucenie polecenia ustawiającego - sprawdź, czy zaraz nie przyjdzie właściwa
                self._raw("RX", txt)
                t2 = self._read_frame(0.06)
                if t2:
                    if t2.startswith(want):
                        self._raw("RX", t2)
                        return t2
                    self._unsolicited(t2)
                return txt
            self._unsolicited(txt)
        return None

    def _idle(self, t):
        """Przerwa między cyklami; w tym czasie odbieramy zmiany, które radio wysyła samo."""
        end = time.monotonic() + t
        while not self._wake.is_set() and not self._stop.is_set():
            left = end - time.monotonic()
            if left <= 0:
                break
            self._wake.wait(min(0.02, left))
            if self.auto_info:
                with self._io:
                    try:
                        self._pull()
                        f = self._pop_frame()
                        while f is not None:
                            self._unsolicited(f)
                            f = self._pop_frame()
                    except CatError:
                        raise
                    except Exception as e:
                        raise CatError(str(e))
        self._wake.clear()

    def _raw(self, d, t):
        for f in list(self.raw_listeners):
            try:
                f(d, t)
            except Exception:
                pass

    # ------------------------------------------------------------ API kolejki
    def send(self, cmd, key=None):
        """Wrzuć polecenie ustawiające. key = klucz scalania (domyślnie prefiks)."""
        if not self.connected:
            return False
        if key is None:
            key = cmd[:2] if cmd[:2] in ("FA", "FB", "PC", "MG", "KS", "SQ", "AG", "RG", "IS", "SH") else None
        with self._qlock:
            if key is None:
                self._seq += 1
                key = "#%d" % self._seq
            self._queue.pop(key, None)
            self._queue[key] = cmd
        self._wake.set()
        return True

    def query(self, cmd, timeout=1.0):
        """Odczyt synchroniczny (np. z terminala CAT)."""
        if not self.connected:
            raise CatError("Brak połączenia")
        box = {}
        ev = threading.Event()
        with self._qlock:
            self._seq += 1
            self._queue["?%d" % self._seq] = (cmd, box, ev)
        self._wake.set()
        ev.wait(timeout)
        return box.get("r")

    def hold(self, *fields, t=0.6):
        until = time.time() + t
        for f in fields:
            self._hold[f] = until

    # ------------------------------------------------------------ pętla wątku
    def _run(self):
        fails = 0
        last_slow = 0
        while not self._stop.is_set():
            try:
                self._drain()
                if self.paused:
                    self._wake.wait(0.05)
                    self._wake.clear()
                    continue
                if self.sleeping:
                    r = self._xfer("PS;")
                    if r and r.startswith("PS1"):
                        self.sleeping = False
                        self._noresp = 0
                        self._ai(True)            # radio wyłącza AI przy wyłączeniu zasilania
                        self.state["power_on"] = True
                        self.on_change({"power_on": True, "sleeping": False})
                    self._wake.wait(1.0)
                    self._wake.clear()
                    fails = 0
                    continue
                for c in FAST_POLL:
                    self._drain()
                    if self._usable(c):
                        self._poll(c)
                if self.state.get("tx"):
                    for c in TX_POLL:
                        if self._usable(c):
                            self._poll(c)
                now = time.time()
                if now - last_slow > 0.05:
                    slow = self._slow_list()
                    for _ in range(min(3, len(slow))):
                        self._poll(slow[self._slow_i % len(slow)])
                        self._slow_i += 1
                    last_slow = now
                fails = 0
            except CatError as e:
                if self.sleeping:
                    self._wake.wait(1.0)
                    continue
                fails += 1
                log.warning("CAT błąd: %s", e)
                if fails > 5:
                    self.state["connected"] = False
                    self.on_change({"connected": False, "lost": True, "error": "Utracono połączenie z radiem: %s" % e})
                    if self.pttl:
                        self.pttl.close()
                        self.pttl = None
                    try:
                        self.ser.close()
                    except Exception:
                        pass
                    self.ser = None
                    return
            try:
                self._idle(self.poll_interval)
            except CatError:
                pass                              # błąd portu policzy następny cykl

    def _slow_list(self):
        cm = self.profile["cmd"]
        out = [c for c in SLOW_POLL + model_poll(self.profile) if self._usable(c)]
        if cm["mc_vfo"]:
            out = [c for c in out if c != "MC;"]
        if cm["pa_by_band"]:                      # tylko przedwzmacniacz bieżącego pasma
            pa = {"2": "PA1;", "70cm": "PA2;"}.get(self.state.get("band"), "PA0;")
            out = [c for c in out if c[:2] != "PA" or c == pa]
        return out

    def _drain(self):
        while True:
            with self._qlock:
                self._sending = bool(self._queue)
                if not self._queue:
                    return
                _, item = self._queue.popitem(last=False)
            if callable(item):
                item()
            elif isinstance(item, tuple):
                cmd, box, ev = item[:3]
                try:
                    if len(item) > 3:
                        self._xfer(cmd, expect=False)
                        time.sleep(0.03)
                    else:
                        box["r"] = self._xfer(cmd)
                        if box["r"] and not box["r"].startswith("?"):
                            self._parse(box["r"])
                finally:
                    ev.set()
            else:
                try:
                    self._xfer(item, expect=False)
                except CatError:
                    if item == "TX0;":            # puszczenie nadajnika nie może zginąć
                        with self._qlock:
                            if self._tx_off:
                                self._queue.setdefault("TX", item)
                    raise
                time.sleep(0.02)

    def _poll(self, cmd):
        r = self._xfer(cmd)
        if r is None:
            self._noresp += 1
            if self._noresp >= 8 and not self.sleeping:
                # radio przestało odpowiadać - najpewniej wyłączone przyciskiem
                self.sleeping = True
                self.state["power_on"] = False
                self.on_change({"power_on": False, "sleeping": True})
            return
        self._noresp = 0
        if r.startswith("?"):
            self._mark_unsupported(cmd)
            return
        self._mark_good(cmd)
        self._parse(r)

    # ------------------------------------------------------------ parsowanie odpowiedzi
    def _set(self, ch, k, v):
        h = self._hold.get(k)
        if h and h > time.time():
            return
        if self.state.get(k) != v:
            self.state[k] = v
            ch[k] = v

    def _parse(self, r):
        ch = {}
        body = r[:-1]
        p = self.profile
        try:
            if body.startswith("IF") and len(body) >= 2 + p["cmd"]["mem_digits"] + p["cmd"]["fa_digits"] + 8:
                # IF + kanał(3, FTX-1: 5) + f(9, starsze: 8) + clar(5) + rxclar(1) + txclar(1) + mode(1) + vfo/mem
                o = 2 + p["cmd"]["mem_digits"]
                fd = p["cmd"]["fa_digits"]
                f = int(body[o:o + fd])
                o += fd
                clar = int(body[o:o + 5])
                self._set(ch, "freq_a", f)
                self._set(ch, "clar", clar)
                self._set(ch, "rit", body[o + 5] == "1")
                self._set(ch, "xit", body[o + 6] == "1")
                self._set(ch, "mode_a", rigs.mode_name(p, body[o + 7]))
                if len(body) > o + 8 and body[o + 8] in "12" and body[2:2 + p["cmd"]["mem_digits"]].strip("0"):
                    self._set(ch, "mem_ch", body[2:2 + p["cmd"]["mem_digits"]])
                if len(body) > o + 8:
                    self._set(ch, "vfo_mem", {"0": "VFO", "1": "MEM", "2": "MT", "3": "QMB", "4": "QMB-MT",
                                              "5": "PMS", "6": "HOME"}.get(body[o + 8], body[o + 8]))
                self._set(ch, "band", rigs.band_of(p, f))
            elif body.startswith("FA") and body[2:].isdigit():
                self._set(ch, "freq_a", int(body[2:]))
            elif body.startswith("FB") and body[2:].isdigit():
                self._set(ch, "freq_b", int(body[2:]))
            elif body.startswith("MD0"):
                self._set(ch, "mode_a", rigs.mode_name(p, body[3:4]))
            elif body.startswith("SM0"):
                raw = int(body[3:6])
                self._set(ch, "s_raw", raw)
                self._set(ch, "s_text", rigs.s_text(raw))
            elif body.startswith("TX"):
                tx = body[2:3] in ("1", "2")
                if self._tx_off:
                    if body[2:3] == "1":          # radio nadal kluczowane przez CAT - powtórz TX0
                        with self._qlock:
                            if self._tx_off:
                                self._queue["TX"] = "TX0;"
                    else:
                        self._tx_off = False
                self._set(ch, "tx", tx)
                if not tx:
                    for k in ("po", "alc", "comp", "idd"):
                        if self.state.get(k):
                            self.state[k] = 0
                            ch[k] = 0
            elif body.startswith("RM") and len(body) >= 6:
                n, raw = body[2], int(body[3:6])
                if n == "5":
                    self._set(ch, "po", round(rigs.po_watts(raw, p["max_power"]), 1))
                elif n == "6":
                    self._set(ch, "swr", round(rigs.swr_value(raw), 2))
                elif n == "4":
                    self._set(ch, "alc", raw)
                elif n == "3":
                    self._set(ch, "comp", raw)
                elif n == "7":
                    self._set(ch, "idd", round(rigs.idd_amps(raw), 1))
                elif n == "8":
                    self._set(ch, "vdd", round(rigs.vdd_volts(raw), 1))
            elif body.startswith("AG0"):
                self._set(ch, "af", int(body[3:6]))
            elif body.startswith("RG0"):
                self._set(ch, "rf", int(body[3:6]))
            elif body.startswith("SQ0"):
                self._set(ch, "sql", int(body[3:6]))
            elif body.startswith("MG"):
                self._set(ch, "mic", int(body[2:5]))
            elif body.startswith("PC"):
                if p["cmd"]["pc_head"]:                      # FTX-1: PC1… sam panel (do 10 W, bywa „PC10.5”), PC2… z SPA-1 (do 100 W)
                    self._head = body[2:3]
                    self._set(ch, "pwr", max(1, int(round(float(body[3:])))))
                else:
                    self._set(ch, "pwr", int(body[2:5]))
            elif body.startswith("PR") and len(body) == (3 if p["cmd"]["proc_read"] == "PR;" else 4):
                if body[2:3] == "0" or len(body) == 3:          # PR1x to korektor mikrofonu
                    self._set(ch, "proc", body[-1] == p["cmd"]["proc_on"])
            elif body.startswith("KS"):
                self._set(ch, "ks", int(body[2:5]))
            elif body.startswith("NB0"):
                self._set(ch, "nb", body[3:4] in ("1", "2"))      # 2 = szerokie zakłócenia
            elif body.startswith("NR0"):
                self._set(ch, "nr", body[3:4] == "1")
            elif body.startswith("RL0"):
                v = int(body[3:5])
                if p["cmd"]["nb_by_level"]:                  # FTX-1: poziom 0 = wyłączone
                    self._set(ch, "nr", v > 0)
                if v or not p["cmd"]["nb_by_level"]:
                    self._set(ch, "nr_level", v)
            elif body.startswith("NL0") and p["cmd"]["nb_by_level"]:
                self._set(ch, "nb", int(body[3:6]) > 0)
            elif body.startswith("BC0"):
                self._set(ch, "dnf", body[3:4] == "1")
            elif body.startswith("BP0") and len(body) == 6:      # FTDX9000: BP0nnn, 000 = wyłączony
                self._set(ch, "notch", body[3:] != "000")
            elif body.startswith("BP00"):
                self._set(ch, "notch", body[-1:] == "1")
            elif body.startswith("GT0"):
                v = body[3:4]
                names = {c: n for n, c in p["cmd"]["agc"].items()}
                self._set(ch, "agc", names.get(v) or ("SLOW" if v == "3" else "AUTO"))      # 4-6 to AUTO
            elif body.startswith("PA") and body[2:3] in (("0", "1", "2") if p["cmd"]["pa_by_band"] else ("0",)):
                v = int(body[3:4])
                ipo = p["caps"]["ipo"]
                self._set(ch, "ipo", ipo[v] if v < len(ipo) else str(v))
            elif body.startswith("RA0"):
                v = int(body[3:4])
                att = p["caps"]["att"]
                self._set(ch, "att", att[v] if v < len(att) else str(v))
            elif body.startswith("ST"):
                self._set(ch, "split", body[2:3] in ("1", "2"))
            elif body.startswith("CF001") and len(body) >= 10:
                self._set(ch, "clar", int(body[5:10]))
            elif body.startswith("FT") and p["cmd"]["split"] == "FT":
                self._set(ch, "split", body[2:3] in ("1", "3"))
            elif body.startswith("CF000") and p["cmd"]["rit"] == "CF710" and len(body) >= 7:
                self._set(ch, "rit", body[5:6] == "1")
                self._set(ch, "xit", body[6:7] == "1")
            elif body.startswith("CF0") and p["cmd"]["rit"] == "CF":
                self._set(ch, "rit", body[3:4] == "1")
            elif body.startswith("OS0"):
                self._set(ch, "rpt_shift", int(body[3:4]))
            elif body.startswith("CT0"):
                self._set(ch, "tone_mode", p["cmd"]["ct_map"].get(int(body[3:4]), 0) if p["cmd"]["ct_map"] else int(body[3:4]))
            elif body.startswith("CN00") or (body.startswith("CN0") and p.get("tone2")):
                self._set(ch, "tone", int(body[4:] if body.startswith("CN00") and not p.get("tone2") else body[3:]))
            elif body.startswith("MC"):
                self._set(ch, "mem_ch", body[3:] if p["cmd"]["mc_vfo"] else body[2:])
            elif body.startswith("VX"):
                self._set(ch, "vox", body[2:3] == "1")
            elif body.startswith("LK"):
                self._set(ch, "lock", body[2:3] in (("1", "5", "7") if p["cmd"]["lock47"] else ("1",)))
            elif body.startswith("FN"):
                self._set(ch, "fine", body[2:3] == "1")
            elif body.startswith("TS"):
                self._set(ch, "txw", body[2:3] == "1")
            elif body.startswith("AC"):
                v = body[2:5]
                self._set(ch, "atu", v[-1] in ("1", "2", "3"))      # FTX-1 z ATAS też zgłasza tu strojenie
                self._set(ch, "atu_tuning", v[-1] in ("2", "3"))
            elif body.startswith("SH0"):
                m = re.search(r"(\d{2})$", body)
                if m:
                    self._set(ch, "width", int(m.group(1)))
            elif body.startswith("IS0"):
                m = re.search(r"([+-]\d{4})$", body)
                if m:
                    self._set(ch, "shift", int(m.group(1)))
            elif body.startswith("CO00"):
                self._set(ch, "contour", body[4:].strip("+-0") != "")
            elif body.startswith("PS"):
                self._set(ch, "power_on", body[2:3] == "1")
                if body[2:3] == "0":
                    self.sleeping = True
        except (ValueError, IndexError):
            pass
        if ch:
            self.on_change(ch)

    # ------------------------------------------------------------ akcje wysokiego poziomu
    def set_freq(self, hz, vfo="A"):
        hz = int(hz)
        if hz < 30_000 or hz > self.profile.get("fmax", 470_000_000):
            return False
        k = "freq_a" if vfo == "A" else "freq_b"
        self.state[k] = hz
        self.hold(k, "band")
        if vfo == "A":
            self.state["band"] = rigs.band_of(self.profile, hz)
        self.on_change({k: hz, "band": self.state.get("band")})
        fd = self.profile["cmd"]["fa_digits"]
        return self.send(("F%s%0*d;" % (vfo, fd, hz)), key="F" + vfo)

    def set_b(self, hz, mode=None):
        """VFO-B dla pracy split. Poleceniem MD radio zmienia tylko VFO-A, więc tryb przenosi kopia A=B."""
        if hz < 30_000 or hz > self.profile.get("fmax", 470_000_000):
            return False
        if mode and (mode != self.state.get("mode_a") or not self.action("a_to_b")):
            return False
        return self.set_freq(hz, "B")

    def set_mode(self, name):
        c = rigs.mode_code(self.profile, name)
        if not c or name not in self.profile["modes"]:
            return False
        self.state["mode_a"] = name
        self.hold("mode_a")
        self.on_change({"mode_a": name})
        self.send("MD0%s;" % c, key="MD")
        return True

    def set_band(self, name, ft_mode=None, auto_sideband=True):
        b = rigs.band_entry(self.profile, name)
        if not b:
            return False
        if ft_mode in ("FT8", "FT4"):
            dial = (rigs.FT8_DIAL if ft_mode == "FT8" else rigs.FT4_DIAL).get(name)
            if dial:
                self.set_freq(dial)
                self.set_mode("DATA-U")
                return True
        if b[4] and self._usable("BS"):
            self.send("BS%s;" % b[4])
            self.hold("freq_a", "mode_a", "band", t=0.05)
        else:
            mem = self.state.get("band_mem", {}).get(name)
            self.set_freq(mem[0] if mem else b[3])
            if mem:
                self.set_mode(mem[1])
        if auto_sideband:
            threading.Timer(0.35, self._fix_sideband, args=(name,)).start()
        return True

    def _fix_sideband(self, band, tries=8):
        """Po przycisku pasma: LSB poniżej 10 MHz (bez 60 m), USB wyżej. Tylko fonia - DATA i CW
        zostają takie, jakie są (FT8 pracuje w DATA-U na każdym paśmie)."""
        if not self.connected:
            return
        f = self.state.get("freq_a") or 0
        if rigs.band_of(self.profile, f) != band:       # odczyt jeszcze ze starego pasma
            if tries:
                threading.Timer(0.2, self._fix_sideband, args=(band, tries - 1)).start()
            return
        m = self.state.get("mode_a")
        want = "LSB" if f < 10_000_000 and band != "60" else "USB"
        if m in ("LSB", "USB") and m != want:
            self.set_mode(want)

    def ptt(self, on):
        self.state["tx"] = bool(on)
        self.hold("tx", t=0.4)
        self.on_change({"tx": bool(on)})
        if self.pttl and self.pttl.line:
            self._line_want = bool(on)
            if on:                               # przez kolejkę: częstotliwość ustawiona tuż przed PTT (WSJT-X „Fake It”) musi dojść pierwsza
                with self._qlock:
                    self._queue.pop("TX", None)
                    now = not self._queue and not self._sending
                    if not now:
                        self._queue["TX"] = self._line_on
                if now:                          # nic nie czeka na wysłanie: nadawanie od razu, bez czekania na odczyt stanu
                    self._line_on()
                self._wake.set()
                return True
            try:
                self.pttl.set(False)             # puszczenie bez czekania
            except Exception as e:
                self.last_error = "PTT: %s" % e
        with self._qlock:
            self._tx_off = not on
        self.send("TX1;" if on else "TX0;", key="TX")

    def _line_on(self):
        try:
            self.pttl.on_if(lambda: self._line_want)
        except Exception as e:
            self.last_error = "PTT: %s" % e
            self.state["tx"] = False
            self.on_change({"tx": False, "ptt_fail": True, "error": "Nie udało się włączyć nadawania linią %s: %s" % (self.pttl.line.upper(), e)})

    def reads_tx(self):
        return True

    def max_power(self):
        """Największa moc na bieżącym paśmie (FT-991/991A: 50 W na 2 m i 70 cm)."""
        p = self.profile
        if p["cmd"]["pc_head"]:
            return 100 if self._head == "2" else 10
        return p.get("band_power", {}).get(self.state.get("band"), p["max_power"])

    def set_level(self, name, v):
        v = int(v)
        p = self.profile
        if name == "af":
            v = max(0, min(255, v)); cmd = "AG0%03d;" % v
        elif name == "rf":
            v = max(0, min(p["cmd"]["rf_max"], v)); cmd = "RG0%03d;" % v
        elif name == "sql":
            v = max(0, min(p["cmd"]["sql_max"], v)); cmd = "SQ0%03d;" % v
        elif name == "mic":
            v = max(0, min(p["cmd"]["mic_max"], v)); cmd = "MG%03d;" % v
        elif name == "pwr":
            v = max(p["min_power"], min(self.max_power(), v))
            cmd = "PC%s%03d;" % (self._head, v) if p["cmd"]["pc_head"] else "PC%03d;" % v
        elif name == "ks":
            v = max(4, min(60, v)); cmd = "KS%03d;" % v
        elif name == "nr_level":
            v = max(1, min(p["cmd"]["nr_max"], v)); cmd = "RL0%02d;" % v
        elif name == "width":
            v = max(0, min(p["cmd"]["width_max"], v)); cmd = "%s%02d;" % (p["cmd"]["width_prefix"], v)
        elif name == "shift":
            sm = p["cmd"]["shift_max"]
            v = max(-sm, min(sm, v)); cmd = "%s%+05d;" % (p["cmd"]["shift_prefix"], v)
        else:
            return False
        if not self._usable(cmd):
            return False
        self.state[name] = v
        self.hold(name)
        self.on_change({name: v})
        self.send(cmd, key="L" + name)
        return True

    def toggle(self, name, on=None):
        if on is None:
            on = not self.state.get(name)
        on = bool(on)
        p = self.profile
        c = {
            "nb": ("NL0%03d;" % (5 if on else 0)) if p["cmd"]["nb_by_level"] else "NB0%d;" % on,
            "nr": ("RL0%02d;" % ((self.state.get("nr_level") or 5) if on else 0)) if p["cmd"]["nb_by_level"] else "NR0%d;" % on, "dnf": "BC0%d;" % on,
            "notch": ("BP0%03d;" % (int(self.state.get("notch_f") or 100) if on else 0)) if p["cmd"]["notch_read"] == "BP0;"
            else "BP00%03d;" % on, "vox": "VX%d;" % on, "lock": "LK%d;" % on,
            "fine": "FN%d;" % on, "txw": "TS%d;" % on,
            "split": (p["cmd"]["split_on" if on else "split_off"] or "FT%d;" % (3 if on else 2)) if p["cmd"]["split"] == "FT"
            else "ST%d;" % on,
            "rit": ("CF000%d%d000;" % (on, 1 if self.state.get("xit") else 0)) if p["cmd"]["rit"] == "CF710"
            else ("CF0%d0;" % on) if p["cmd"]["rit"] == "CF" else "RT%d;" % on,
            "xit": ("CF000%d%d000;" % (1 if self.state.get("rit") else 0, on)) if p["cmd"]["rit"] == "CF710"
            else None if p["cmd"]["rit"] == "CF" else "XT%d;" % on,
            "contour": "%s%0*d;" % (p["cmd"]["contour_prefix"], p["cmd"].get("contour_digits", 4), on),
            "proc": p["cmd"]["proc_set"] % (p["cmd"]["proc_on"] if on else p["cmd"]["proc_off"]),
            "atu": p["cmd"]["atu_set"] % on, "power_on": "PS%d;" % on,
        }.get(name)
        if not c:
            return False
        if name == "power_on":
            return self.power(on)
        if not self._usable(c):
            return False
        self.state[name] = on
        self.hold(name)
        self.on_change({name: on})
        self.send(c)
        return True

    def select(self, name, value):
        p = self.profile
        if name == "agc":
            cmd = "GT0%s;" % p["cmd"]["agc"][value]
        elif name == "ipo":
            i, b = p["caps"]["ipo"].index(value), 0
            if p["cmd"]["pa_by_band"]:                       # osobny przedwzmacniacz dla 144 i 430 MHz, tylko wł./wył.
                b = {"2": 1, "70cm": 2}.get(self.state.get("band"), 0)
                i = min(i, 1) if b else i
            cmd = "PA%d%d;" % (b, i)
        elif name == "att":
            cmd = "RA0%d;" % p["caps"]["att"].index(value)
        else:
            return False
        if not self._usable(cmd):
            return False
        self.state[name] = value
        self.hold(name)
        self.on_change({name: value})
        self.send(cmd)
        return True

    def action(self, name):
        cmds = {"swap": "SV;", "a_to_b": self.profile["cmd"]["a_to_b"], "b_to_a": "BA;", "clar_clear": "RC;" if self._usable("RC") else "CF001+0000;",
                "atu_tune": self.profile["cmd"]["atu_tune"] or self.profile["cmd"]["atu_set"] % 2, "zin": self.profile["cmd"]["zi"], "qmb_store": "QI;", "qmb_recall": "QR;",
                "band_up": "BU0;", "band_down": "BD0;"}
        c = cmds.get(name)
        if not c or not self._usable(c):
            return False
        if name == "atu_tune":
            self.state["atu_tuning"] = True
            self.on_change({"atu_tuning": True})
        self.send(c)
        return True

    def clar_step(self, hz):
        hz = int(hz)
        c = ("RU%04d;" if hz > 0 else "RD%04d;") % min(9999, abs(hz))
        if self._usable(c):
            self.send(c)
        elif self.profile["cmd"]["rit"] == "CF710":              # bez RU/RD: wartość bezwzględna
            v = max(-9999, min(9999, int(self.state.get("clar") or 0) + hz))
            self.state["clar"] = v
            self.hold("clar")
            self.on_change({"clar": v})
            self.send("CF001%+05d;" % v, key="CF")


    # ------------------------------------------------------------ zasilanie
    def power(self, on):
        """PS1 wymaga "budzenia": pierwsze PS1; budzi procesor, drugie po 1-2 s włącza radio."""
        if not self.ser or not self.profile["caps"].get("power_onoff"):
            return False
        if on:
            def seq():
                with self._io:
                    try:
                        self.ser.write(b"PS1;")
                        time.sleep(1.2)
                        self.ser.write(b"PS1;")
                        self._raw("TX", "PS1; (budzenie) + PS1;")
                    except Exception as e:
                        self.last_error = str(e)
                end = time.time() + 9
                while time.time() < end and self.connected:
                    time.sleep(0.5)
                    if not self.sleeping:         # pętla CAT dostała PS1
                        self.on_change({"info": "Radio włączone"})
                        return
                if self.connected:
                    self.on_change({"error": "Radio nie potwierdziło włączenia - sprawdź zasilacz i kabel USB"})
            if self.state.get("power_on") is False:
                self.sleeping = True
            threading.Thread(target=seq, daemon=True).start()
        else:
            if self.state.get("tx"):
                self.send("TX0;")
            self.send("PS0;")
            self.sleeping = True
            self.state["power_on"] = False
            self.on_change({"power_on": False, "sleeping": True})
        return True

    # ------------------------------------------------------------ operacje wsadowe (pamięci, menu)
    def pause(self):
        if not self.paused and self.auto_info and self._usable("AI"):
            self.send("AI0;")                     # w trakcie odczytu pamięci/menu radio ma mówić tylko na pytanie
        self.paused += 1
        time.sleep(0.25)

    def resume(self):
        self.paused = max(0, self.paused - 1)
        if not self.paused and self.connected and self.auto_info and self._usable("AI"):
            self.send("AI1;")
        self._wake.set()

    def ask(self, cmd, timeout=1.0):
        """Odczyt w trakcie pauzy (z kolejki wątku CAT)."""
        return self.query(cmd, timeout)

    def put(self, cmd):
        """Ustawienie z czekaniem aż zostanie wysłane (kolejność zachowana)."""
        self.query_set(cmd)

    def query_set(self, cmd, timeout=1.0):
        if not self.connected:
            raise CatError("Brak połączenia")
        box = {}
        ev = threading.Event()
        with self._qlock:
            self._seq += 1
            self._queue["!%d" % self._seq] = (cmd, box, ev, "set")
        self._wake.set()
        ev.wait(timeout)


def power_on_port(port, baud, stopbits=0, settings=None, model=""):
    """Włączenie radia, gdy program nie jest jeszcze połączony (radio wyłączone nie odpowiada na ID)."""
    ok = portmod.recall(settings, port, model) or {}
    ser = open_serial(port, baud or ok.get("baud") or (rigs.PROFILES.get(model) or {}).get("baud") or 38400, stopbits or ok.get("stop") or 2,
                      (ok.get("rts", 0), ok.get("dtr", 0), False))
    try:
        ser.write(b"PS1;")
        time.sleep(1.2)
        ser.write(b"PS1;")
        time.sleep(0.3)
    finally:
        try:
            ser.close()
        except Exception:
            pass


class Radio:
    """Pośrednik: wybiera silnik CAT wg protokołu modelu (Yaesu ASCII, Yaesu binarny, Icom CI-V, Kenwood HF, Kenwood TM/TH).
    Reszta programu trzyma jeden obiekt i nie musi wiedzieć, który silnik pracuje."""

    def __init__(self, on_change=None, overrides=None, settings=None):
        from .oldcat import OldCatEngine, CatError as OldErr
        from .ikbase import CatError as IkErr
        from .civ import CivEngine
        from .kenwood import KenwoodEngine
        from .kenth import ThEngine
        d = self.__dict__
        d["_errs"] = (OldErr, IkErr)
        d["settings"] = settings if settings is not None else {}
        ov = overrides
        d["engines"] = {"new": CatEngine(on_change=on_change, overrides=ov, settings=d["settings"]),
                        "old": OldCatEngine(on_change=on_change, overrides=ov, settings=d["settings"]),
                        "civ": CivEngine(on_change=on_change, overrides=ov, settings=d["settings"]),
                        "kenwood": KenwoodEngine(on_change=on_change, overrides=ov, settings=d["settings"]),
                        "kenth": ThEngine(on_change=on_change, overrides=ov, settings=d["settings"])}
        d["new"], d["old"] = d["engines"]["new"], d["engines"]["old"]
        for e in d["engines"].values():
            e.raw_listeners = d["new"].raw_listeners
        d["_clock"] = threading.Lock()
        d["_eng"] = d["new"]
        d["on_step"] = None                  # funkcja(tekst): postęp automatycznego wykrywania
        d["last_auto"] = ""                  # ostatnio wykryty model - przy ponownym łączeniu sprawdzany najpierw

    def __getattr__(self, k):
        return getattr(self.__dict__["_eng"], k)

    def __setattr__(self, k, v):
        d = self.__dict__
        if k == "poll_interval":
            for n, e in d["engines"].items():
                e.poll_interval = max(0.25, v) if n == "old" else v
            return
        if k == "auto_info":
            d["new"].auto_info = v
            return
        if k in d:
            d[k] = v
            return
        setattr(d["_eng"], k, v)

    @property
    def engine(self):
        return self.__dict__["_eng"]

    def connect(self, port, baud=0, model="auto", stopbits=0, quick=False):
        """stopbits: 1, 2 albo 0 = automatycznie. quick: ponowne łączenie w tle, próba tylko ostatniego ustawienia."""
        with self.__dict__["_clock"]:             # dwa połączenia naraz (PC i telefon) - po kolei
            return self._connect(port, baud, model, stopbits, quick)

    def set_auto_info(self, on):
        e = self.__dict__["new"]
        if e.connected and e is self.engine and not e.paused and e._usable("AI"):
            e.send("AI%d;" % on)
        e.auto_info = on

    def disconnect(self):
        with self.__dict__["_clock"]:
            self.engine.disconnect()

    def _use(self, proto):
        d = self.__dict__
        eng = d["engines"][proto]
        for e in d["engines"].values():
            if e is not eng and e.connected:
                e.disconnect()
        d["_eng"] = eng
        return eng

    def _one(self, port, baud, model, stopbits, quick=False):
        p = rigs.PROFILES[model]
        eng = self._use(p["protocol"])
        try:
            return eng.connect(port, baud, model, stopbits, quick=quick)
        except self._errs as e:
            raise CatError(str(e))

    def _connect(self, port, baud, model, stopbits, quick=False):
        d = self.__dict__
        up = port.upper()
        if up == "SIM":
            port = "SIM:" + (model if model in rigs.PROFILES else "FTDX10")
        if up.startswith("SIM"):
            m = port.split(":", 1)[1]
            if m in rigs.PROFILES and model == "auto":
                model = m
            if model in rigs.PROFILES:
                port = "SIM:" + model
        if model in rigs.PROFILES:
            return self._one(port, baud, model, stopbits, quick)
        # Auto: najpierw ostatnio wykryty model, potem Yaesu, Kenwood HF, Icom, Kenwood TM/TH
        step = d["on_step"] or (lambda t: None)
        last = d["last_auto"] or d["settings"].get("last_model")
        if last in rigs.PROFILES and rigs.PROFILES[last]["protocol"] in ("civ", "kenwood", "kenth"):
            pr = rigs.PROFILES[last]["protocol"]
            step("Szukam radia (%s)…" % rigs.PROFILES[last]["name"])
            try:
                return self._auto(pr, port, baud, stopbits, hint=last, quick=quick)
            except CatError:
                if quick:
                    raise
        err = None
        d["new"].other = ""
        order = [("new", "Yaesu"), ("kenwood", "Kenwood"), ("civ", "Icom"), ("kenth", "Kenwood TM/TH")]
        for pr, name in order:
            if pr == "kenwood" and d["new"].other == "civ":
                continue
            step("Szukam radia: %s…" % name)
            try:
                return self._auto(pr, port, baud, stopbits, quick=quick)
            except CatError as e:
                if "Nie można otworzyć" in str(e) or "wybierz model ręcznie" in str(e).lower() or "wybierz go ręcznie" in str(e):
                    raise
                err = err or e
        raise CatError("Nie wykryto radia na %s. Sprawdź port, prędkość i czy radio jest włączone. Starsze modele (np. Yaesu FT-817/857, "
                       "Icom sprzed 2000 r.) nie przedstawiają się przez CAT – wybierz model ręcznie." % port)

    def _auto(self, proto, port, baud, stopbits, hint=None, quick=False):
        eng = self._use(proto)
        try:
            if hint and proto == "kenwood":
                r = eng.connect(port, baud or self.__dict__.get("last_baud", 0), "auto", stopbits, quick=quick)
            elif hint:
                r = eng.connect(port, baud or self.__dict__.get("last_baud", 0) or rigs.PROFILES[hint]["baud"], "auto", stopbits, quick=quick)
            else:
                r = eng.connect(port, baud, "auto", stopbits, quick=quick)
            self.__dict__["last_auto"] = eng.model
            self.__dict__["last_baud"] = eng.state.get("baud", 0)
            return r
        except self._errs as e:
            raise CatError(str(e))


def power_on_any(port, model, baud=0, stopbits=0, settings=None):
    """Włączenie radia, z którym program nie jest połączony."""
    p = rigs.PROFILES[model]
    pr = p["protocol"]
    if pr == "new":
        return power_on_port(port, baud, stopbits, settings, model)
    if pr == "old":
        from .oldcat import power_on_port as old_on
        return old_on(port, model, baud, settings)
    from .civ import CivEngine
    from .kenwood import KenwoodEngine
    if pr == "kenth":
        raise CatError("%s nie włącza się przez CAT" % p["name"])
    e = (CivEngine if pr == "civ" else KenwoodEngine)(settings=settings or {})
    for b in [baud] if baud else [p["baud"], 9600] if pr == "kenwood" else [p["baud"]]:
        ok = portmod.recall(settings, port, model) or {}
        e.ser = e._open(port, ok.get("baud") or b, model, stopbits or ok.get("stop") or p.get("stopbits", 1),
                        (ok.get("rts", 0), ok.get("dtr", 0), False))
        try:
            e._reset_rx()
            if pr == "civ":
                e.addr = e._address(model)
            e.w_power_on()
            time.sleep(0.4)
        finally:
            e._close()
