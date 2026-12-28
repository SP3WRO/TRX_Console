"""Test połączenia z radiem: sprawdza port, prędkość, linie RTS/DTR i polecenia CAT i układa z tego raport.

Raport ma pomóc w dwóch sprawach: użytkownik widzi, które ustawienie działa, a autor programu dostaje surowe odpowiedzi
radia, którego sam nie ma. Raport nie zawiera nic poza danymi o porcie i radiu (bez znaku, PIN-u i adresów sieciowych).
Test niczego w radiu nie zmienia i nie włącza nadawania; jedynie linie RTS/DTR są na chwilę podnoszone, a gdy radio
przejdzie przez to na nadawanie, program od razu je opuszcza i mówi, która linia jest podłączona do PTT."""
import sys
import time

from . import port as portmod
from . import rigs, rigs_ik

PROTO = {"new": "Yaesu", "old": "Yaesu", "civ": "Icom CI-V", "kenwood": "Kenwood", "kenth": "Kenwood TM/TH"}


class Stop(Exception):
    pass


def _show(d):
    """Bajty czytelnie: tekst, gdy to tekst, inaczej szesnastkowo."""
    if not d:
        return "-"
    if all(32 <= b < 127 or b in (10, 13) for b in d):
        return d.decode("ascii").replace("\r", "<CR>").replace("\n", "<LF>")
    return " ".join("%02X" % b for b in d[:40]) + (" …" if len(d) > 40 else "")


def port_info(port):
    try:
        from serial.tools import list_ports
        for p in list_ports.comports():
            if p.device == port or port.endswith(p.device):
                return "%s [%s]" % (p.description, p.hwid)
    except Exception:
        pass
    return ""


class Diag:
    def __init__(self, port, model, settings, lang="pl", step=None, version=""):
        self.port, self.model, self.settings, self.version = port, model, settings, version
        self.en = lang == "en"
        self.step = step or (lambda t: None)
        self.out, self.stop = [], False
        self.ok, self.advice = None, []

    def T(self, pl, en):
        return en if self.en else pl

    def say(self, pl, en=None):
        self.out.append(self.T(pl, en if en is not None else pl))

    def tip(self, pl, en):
        self.advice.append(self.T(pl, en))

    # ------------------------------------------------------------ zapytania rozpoznawcze
    def probes(self, proto):
        """(co wysłać, kiedy odpowiedź jest prawidłowa)"""
        if proto == "new":
            return [(b"ID;", lambda r: r.startswith(b"ID") and len(r) == 7)]
        if proto == "kenwood":
            return [(b"ID;", lambda r: r.startswith(b"ID") and len(r) == 6), (b"FA;", lambda r: r.startswith(b"FA") and r.endswith(b";") and len(r) > 8)]
        if proto == "kenth":
            return [(b"ID\r", lambda r: r.startswith(b"ID ") or r.startswith(b"ID\t"))]
        if proto == "civ":
            a = rigs_ik.DATA[self.model]["civ"] if self.model in rigs_ik.DATA else 0
            try:
                a = int(str(self.settings.get("civ_addr") or ""), 16) or a
            except ValueError:
                pass
            ok = lambda r: b"\xfe\xfe\xe0" in r
            ps = [(b"\xfe\xfe" + bytes([a, 0xE0]) + b"\x03\xfd", ok)] if a else []
            return ps + [(b"\xfe\xfe\x00\xe0\x19\x00\xfd", ok)]
        from .oldcat_defs import DEFS
        d = DEFS[self.model]
        rd = d.get("read")
        return [(rd["cmd"], lambda r: len(r) >= rd["len"])] if rd else []

    def ask(self, ser, tx, good, tmo):
        ser.reset_input_buffer()
        ser.write(tx)
        end, r = time.monotonic() + tmo, b""
        while time.monotonic() < end:
            d = ser.read(max(1, getattr(ser, "in_waiting", 0) or 1))
            if d:
                r += d
                if good(r):
                    return r, True
        return r, False

    def lines(self, ser):
        t = []
        for n in ("cts", "dsr", "cd", "ri"):
            try:
                t.append("%s=%d" % (n.upper(), bool(getattr(ser, n))))
            except Exception:
                t.append("%s=?" % n.upper())
        return " ".join(t)

    # ------------------------------------------------------------ przebieg
    def run(self):
        p = rigs.PROFILES.get(self.model)
        self.say("TRX Console %s, %s, test połączenia" % (self.version, sys.platform), "TRX Console %s, %s, connection test" % (self.version, sys.platform))
        self.say("Port: %s  %s" % (self.port, port_info(self.port)))
        self.say("Model: %s" % (p["name"] if p else self.T("auto", "auto")))
        st = self.settings
        self.say("Ustawienia: %s bd, stop %s, RTS %s, DTR %s, PTT %s %s" % (st.get("baud") or "auto", st.get("stopbits") or "auto", st.get("cat_rts") or "auto",
                 st.get("cat_dtr") or "auto", st.get("ptt_line") or "cat", st.get("ptt_port") or ""),
                 "Settings: %s Bd, stop %s, RTS %s, DTR %s, PTT %s %s" % (st.get("baud") or "auto", st.get("stopbits") or "auto", st.get("cat_rts") or "auto",
                 st.get("cat_dtr") or "auto", st.get("ptt_line") or "cat", st.get("ptt_port") or ""))
        self.say("")
        if self.port.upper().startswith("SIM"):
            self.ok = {"baud": 38400, "stop": 1, "rts": 0, "dtr": 0, "proto": p["protocol"] if p else "new"}
            self.say("To symulator – pomijam badanie portu.", "This is the simulator – the port check is skipped.")
        else:
            self.scan(p)
        if self.ok:
            self.survey()
        self.finish(p)
        return {"ok": self.ok, "advice": self.advice, "text": "\n".join(self.out)}

    def scan(self, p):
        protos = [p["protocol"]] if p else ["new", "kenwood", "civ", "kenth"]
        junk, any_rx, echo = {}, False, False
        for proto in protos:
            ps = self.probes(proto)
            if not ps:
                self.say("Ten model nie odsyła przez CAT żadnych danych, więc łączności nie da się sprawdzić automatycznie. Zmień "
                         "częstotliwość w programie i zobacz, czy zmieni się w radiu.",
                         "This model sends no data back over CAT, so the link cannot be checked automatically. Change the frequency in the "
                         "program and see whether it changes on the radio.")
                return
            bauds = self.bauds(proto, p)
            stop = 2 if proto in ("new", "old") else (p or {}).get("stopbits", 1)
            # wszystkie kombinacje linii, także przy ustawieniach ręcznych: test ma pokazać, co działa
            free = dict(self.settings, cat_rts="auto", cat_dtr="auto", ptt_line="cat")
            plans = portmod.line_plans(proto, free)
            self.say("[%s]" % PROTO[proto])
            for plan in plans:
                for b in bauds:
                    if self.stop:
                        raise Stop()
                    self.step(self.T("Sprawdzam %s, %d bd, %s…", "Checking %s, %d Bd, %s…") % (PROTO[proto], b, portmod.plan_text(plan)))
                    try:
                        ser = portmod.open_port(self.port, b, stop, *plan)
                    except Exception as e:
                        self.say("Nie można otworzyć portu: %s" % e, "Cannot open the port: %s" % e)
                        self.tip("Port jest zajęty albo go nie ma. Zamknij inne programy korzystające z radia (WSJT-X z własnym CAT, flrig, "
                                 "Omni-Rig, terminal) i sprawdź kabel.",
                                 "The port is busy or missing. Close other programs that use the radio (WSJT-X with its own CAT, flrig, Omni-Rig, "
                                 "a terminal) and check the cable.")
                        return
                    try:
                        time.sleep(0.06)
                        info = self.lines(ser)
                        for tx, good in ps:
                            r, ok = self.ask(ser, tx, good, 0.3 + 300.0 / b)
                            any_rx = any_rx or bool(r)
                            if r == tx or r.startswith(tx):
                                echo = True
                            if r or b == bauds[0]:
                                self.say("%6d bd  %-22s %s  TX %s  RX %s%s" % (b, portmod.plan_text(plan), info, _show(tx), _show(r), "  <== OK" if ok else ""))
                            if ok:
                                self.ok = {"baud": b, "stop": stop, "rts": plan[0], "dtr": plan[1], "proto": proto}
                                return
                            if r and r != tx:
                                junk[b] = junk.get(b, 0) + len(r)
                    except Exception as e:
                        self.say("%6d bd  %s" % (b, e))
                    finally:
                        try:
                            ser.close()
                        except Exception:
                            pass
        self.no_answer(p, junk, any_rx, echo)

    def bauds(self, proto, p):
        lst = {"new": [38400, 4800, 9600, 19200, 57600, 115200], "kenwood": [9600, 115200, 57600, 4800, 38400, 19200],
               "civ": [19200, 115200, 9600, 38400, 4800, 57600, 1200], "kenth": [9600, 57600, 38400, 19200],
               "old": [4800, 9600, 38400, 57600, 19200]}[proto]
        first = [x for x in (self.settings.get("baud"), p and p["baud"]) if x]
        return list(dict.fromkeys(first + lst))

    def no_answer(self, p, junk, any_rx, echo):
        menu = (p or {}).get("cat_menu"), (p or {}).get("rts_menu")
        if echo:
            self.tip("Wraca echo naszych poleceń, więc port i kabel CI-V działają, ale radio nie odpowiada. Sprawdź adres i prędkość CI-V w menu "
                     "radia oraz czy radio jest włączone.",
                     "Our commands come back as an echo, so the port and the CI-V cable work, but the radio does not answer. Check the CI-V address "
                     "and baud rate in the radio menu and whether the radio is on.")
        elif junk:
            self.tip("Radio coś wysyła, ale nieczytelnie. To zwykle zła prędkość, zły poziom napięć (TTL zamiast RS-232) albo drugi z dwóch portów radia.",
                     "The radio sends something, but it is not readable. This is usually a wrong baud rate, wrong voltage levels (TTL instead of RS-232) "
                     "or the other of the two radio ports.")
        else:
            self.tip("Z portu nie przyszedł ani jeden znak. Sprawdź po kolei: czy to właściwy port (przy dwóch wybierz „Enhanced”), czy radio jest "
                     "włączone, czy kabel jest dobry (RS-232 prosty, nie „null-modem”).",
                     "Not a single character came from the port. Check in turn: is it the right port (choose “Enhanced” if there are two), is the radio "
                     "on, is the cable right (straight RS-232, not a null-modem one).")
        if menu[0]:
            self.tip("Menu radia: CAT RATE to pozycja %s, CAT RTS to pozycja %s. Na próbę ustaw CAT RTS na DISABLE." % menu,
                     "Radio menu: CAT RATE is item %s, CAT RTS is item %s. Try setting CAT RTS to DISABLE." % menu)

    # ------------------------------------------------------------ polecenia
    def survey(self):
        """Właściwe połączenie silnikiem programu i przegląd odczytów: co radio przyjmuje, co odrzuca, co ma inną długość niż w instrukcji."""
        from .cat import Radio
        o = self.ok
        self.say("")
        st = dict(self.settings)
        st.update(serial_ok={}, ptt_line="cat", ptt_port="")
        if not self.port.upper().startswith("SIM"):
            st.update(cat_rts="on" if o["rts"] else "off", cat_dtr="on" if o["dtr"] else "off")
        r = Radio(settings=st)
        self.step(self.T("Sprawdzam polecenia CAT…", "Checking the CAT commands…"))
        try:
            s = r.connect(self.port, 0 if self.port.upper().startswith("SIM") else o["baud"], self.model, o["stop"])
        except Exception as e:
            self.say("Połączenie: %s" % e, "Connection: %s" % e)
            self.tip(str(e), str(e))
            return
        try:
            m = r.model
            self.say("Połączono: %s, ID %s, %s bd, %s" % (m, s.get("radio_id") or "-", s.get("baud"), s.get("lines") or ""),
                     "Connected: %s, ID %s, %s Bd, %s" % (m, s.get("radio_id") or "-", s.get("baud"), s.get("lines") or ""))
            o["model"] = m
            if not self.port.upper().startswith("SIM"):
                if (o["rts"], o["dtr"]) != tuple(map(int, r.engine._plan[:2])):
                    self.tip("Uwaga: podniesienie linii portu włączało nadawanie. Interfejs ma w niej PTT – program ją opuścił.",
                             "Note: raising a port line switched the transmitter on. The interface uses it for PTT – the program has lowered it.")
                o["rts"], o["dtr"] = map(int, r.engine._plan[:2])
            time.sleep(1.0)
            self.say("FA=%s MODE=%s S=%s TX=%s" % (r.state.get("freq_a"), r.state.get("mode_a"), r.state.get("s_raw"), r.state.get("tx")))
            if r.engine.protocol == "new":
                self.survey_ascii(r, m)
            else:
                un = sorted(r.profile.get("unsupported") or [])
                self.say("Funkcje odrzucone przez radio: %s" % (", ".join(un) or "brak"), "Functions refused by the radio: %s" % (", ".join(un) or "none"))
        finally:
            try:
                r.disconnect()
            except Exception:
                pass

    def survey_ascii(self, r, m):
        F = rigs.FORMATS.get(m, {})
        good, no, odd = [], [], []
        r.engine.pause()
        try:
            for c in sorted(r.profile.get("cmdset") or []):
                if self.stop:
                    raise Stop()
                if c in ("EX", "KM", "EM", "MR", "MT", "MZ", "TX"):       # menu i pamięci: długo trwa, a niewiele mówi
                    continue
                for n in F.get(c, [[], [2], []])[1]:
                    if n < 2:
                        continue
                    cmd = "DT1" if c == "DT" else c + "0" * (n - 2)
                    a = r.engine.ask(cmd + ";", 1.0)
                    if a is None:
                        no.append(cmd + "(-)")
                    elif a.startswith("?"):
                        no.append(cmd)
                    else:
                        good.append(a.rstrip(";"))
                        if F.get(c) and not rigs.format_ok(m, a.rstrip(";"), 2):
                            odd.append(a.rstrip(";"))
                    break
        finally:
            r.engine.resume()
        self.say("Odpowiedzi: %s" % " ".join(good), "Answers: %s" % " ".join(good))
        self.say("Odrzucone: %s" % (" ".join(no) or "brak"), "Refused: %s" % (" ".join(no) or "none"))
        if odd:
            self.say("Inna długość niż w instrukcji: %s" % " ".join(odd), "Length different from the manual: %s" % " ".join(odd))

    def finish(self, p):
        o = self.ok
        self.say("")
        if o:
            if not self.port.upper().startswith("SIM"):
                self.advice.insert(0, self.T("Działa: %d bd, %s.", "Works: %d Bd, %s.") % (o["baud"], portmod.plan_text((o["rts"], o["dtr"], False))))
        for a in self.advice:
            self.say("* " + a, "* " + a)

