"""Port szeregowy radia: linie RTS/DTR, bity stopu, PTT linią i zapamiętane działające ustawienie.

Radia i kable różnią się tym, czego oczekują od linii RTS i DTR:
  * Yaesu z menu CAT RTS = ENABLE oraz Kenwood odpowiadają dopiero, gdy komputer podniesie RTS,
  * wiele kabli CI-V i starszych interfejsów bierze z RTS/DTR zasilanie,
  * w innych interfejsach (np. Digirig) RTS albo DTR włącza nadawanie, więc musi być opuszczona.
Tego nie da się odgadnąć z nazwy portu, dlatego przy ustawieniu „auto” program sprawdza kolejne kombinacje i zapamiętuje
tę, na której radio odpowiedziało. Kombinacje z opuszczonymi liniami idą pierwsze tam, gdzie to możliwe.
"""
import logging
import threading
import time

log = logging.getLogger("port")

# Podsłuch dla testu połączenia: funkcja(kierunek, bajty lub opis). Normalnie wyłączony.
TAP = None


class Tap:
    """Przezroczysta nakładka na port, która pokazuje cały ruch (tylko podczas testu połączenia)."""

    def __init__(self, ser):
        self.__dict__["_s"] = ser

    def __getattr__(self, k):
        return getattr(self._s, k)

    def __setattr__(self, k, v):
        setattr(self._s, k, v)

    def write(self, d):
        if TAP:
            TAP("TX", bytes(d))
        return self._s.write(d)

    def read(self, n=1):
        d = self._s.read(n)
        if d and TAP:
            TAP("RX", bytes(d))
        return d


def open_port(port, baud, stopbits=1, rts=False, dtr=False, flow=False, timeout=0.02):
    """Otwiera port z liniami ustawionymi, zanim system je pokaże na wtyku."""
    import serial
    s = serial.Serial()
    s.port, s.baudrate, s.bytesize, s.parity = port, baud, 8, "N"
    s.stopbits = 2 if stopbits == 2 else 1
    s.timeout, s.write_timeout = timeout, 1
    s.rtscts, s.dsrdtr = bool(flow), False
    if not flow:
        s.rts = bool(rts)
    s.dtr = bool(dtr)
    s.open()
    return Tap(s) if TAP else s


# Kolejność prób (RTS, DTR). Zawsze zaczynamy od opuszczonych linii: tam, gdzie RTS albo DTR jest podłączone do PTT
# (Digirig, wiele domowych interfejsów), podniesienie linii włączyłoby nadajnik.
AUTO = {
    "new": [(0, 0), (1, 0), (1, 1), (0, 1)],
    "old": [(0, 0), (0, 1), (1, 1), (1, 0)],
    "civ": [(0, 0), (0, 1), (1, 1)],
    "kenwood": [(0, 0), (1, 0), (1, 1)],
    "kenth": [(0, 0), (1, 1), (1, 0)],
}
AUTO_SCAN = {"new": [(0, 0), (1, 0)], "civ": [(0, 0), (1, 1)], "kenwood": [(0, 0), (1, 0)], "kenth": [(0, 0), (1, 1)]}


def line_plans(proto, settings, scan=False, native_usb=False):
    """Lista (rts, dtr, sterowanie_przepływem) do sprawdzenia."""
    s = settings or {}
    want_r, want_d = s.get("cat_rts") or "auto", s.get("cat_dtr") or "auto"
    same = not (s.get("ptt_port") or "")
    ptt = s.get("ptt_line") if same else ""
    out = []
    for r, d in (AUTO_SCAN if scan else AUTO)[proto]:
        if native_usb and proto == "civ" and (r or d):
            continue                    # radio z własnym USB nie potrzebuje zasilania z linii, a USB SEND mogłoby włączyć nadawanie
        r = {"on": 1, "off": 0, "flow": 1}.get(want_r, r)
        d = {"on": 1, "off": 0}.get(want_d, d)
        if ptt == "rts":                # linia zajęta przez PTT nigdy nie jest podnoszona do CAT
            r = 0
        if ptt == "dtr":
            d = 0
        t = (r, d, want_r == "flow" and ptt != "rts")
        if t not in out:
            out.append(t)
    return out


def stop_bits(settings_stop, profile_stop):
    """Bity stopu: wybrane przez użytkownika albo wg modelu. Nadawanie z dwoma działa też z radiem, które oczekuje jednego
    (drugi jest dla niego zwykłą przerwą), więc w razie wątpliwości profil ma 2."""
    if settings_stop in (1, 2):
        return settings_stop
    return 2 if profile_stop == 2 else 1


def set_lines(ser, plan):
    """Zmiana linii na otwartym porcie."""
    r, d, flow = plan
    if flow:
        ser.dtr = bool(d)
        return
    try:
        if ser.rts != bool(r):
            ser.rts = bool(r)
        if ser.dtr != bool(d):
            ser.dtr = bool(d)
    except (OSError, ValueError, AttributeError):       # porty wirtualne bez linii modemowych
        pass


def plan_text(plan):
    r, d, flow = plan
    return "RTS/CTS, DTR=%d" % d if flow else "RTS=%d, DTR=%d" % (r, d)


def remember(settings, port, model, d):
    if settings is None or not port or port.upper().startswith("SIM"):
        return
    m = dict(settings.get("serial_ok") or {})
    m["%s|%s" % (port, model)] = d
    while len(m) > 20:
        m.pop(next(iter(m)))
    settings["serial_ok"] = m


def recall(settings, port, model):
    d = ((settings or {}).get("serial_ok") or {}).get("%s|%s" % (port, model))
    return d if isinstance(d, dict) and {"baud", "stop", "rts", "dtr"} <= set(d) else None


def attempts(settings, port, model, proto, bauds, stop, profile_stop, scan=False, native_usb=False, quick=False):
    """Kolejne próby połączenia: (prędkość, bity stopu, plan linii). Najpierw to, co ostatnio działało.

    Najpierw wszystkie prędkości przy jednym ustawieniu linii, dopiero potem następne: dzięki temu linia, która mogłaby
    włączyć nadawanie, jest podnoszona dopiero, gdy bez niej radio naprawdę nie odpowiada."""
    plans = line_plans(proto, settings, scan, native_usb)
    seen, out = set(), []

    def add(b, st, p):
        if (b, st, p) not in seen:
            seen.add((b, st, p))
            out.append((b, st, p))
    ok = recall(settings, port, model)
    if ok and ok["baud"] in bauds and (stop not in (1, 2) or ok["stop"] == stop):
        for p in plans:
            if (p[0], p[1]) == (ok["rts"], ok["dtr"]):
                add(ok["baud"], ok["stop"], p)
        if quick and out:
            return out
    st = stop_bits(stop, profile_stop)
    for p in plans:
        for b in bauds:
            add(b, st, p)
    return out


class PttLine:
    """PTT (albo SEND) linią RTS/DTR na porcie CAT lub na osobnym porcie, np. drugim porcie SCU-17."""

    def __init__(self, settings, cat_ser, cat_port):
        self.line = settings.get("ptt_line") if settings.get("ptt_line") in ("rts", "dtr") else ""
        self.own, self.ser, self.on = None, cat_ser, False
        self.lock = threading.Lock()
        p = settings.get("ptt_port") or ""
        if self.line and p and p != cat_port:
            if p.upper().startswith("SIM"):
                self.own = self.ser = type("NoPort", (), {"close": lambda s: None})()
            else:
                self.own = self.ser = open_port(p, 9600)

    def set(self, on):
        with self.lock:
            setattr(self.ser, self.line, bool(on))
            self.on = bool(on)

    def on_if(self, wanted):
        """Włącz, o ile w międzyczasie nie przyszło puszczenie PTT (sprawdzane pod tą samą blokadą co wyłączanie)."""
        with self.lock:
            if wanted():
                setattr(self.ser, self.line, True)
                self.on = True

    def close(self):
        try:
            if self.on:
                self.set(False)
        except Exception:
            pass
        if self.own:
            try:
                self.own.close()
            except Exception:
                pass
            self.own = None


def wait_lines():
    time.sleep(0.04)         # konwerter w kablu potrzebuje chwili po włączeniu zasilania z linii
