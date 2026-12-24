"""Silnik starego, binarnego CAT Yaesu (bloki 5-bajtowe).

Ma ten sam interfejs co CatEngine (connect, set_freq, set_mode, ptt, toggle, action,
state, public_profile …), więc reszta programu (panel, telefon, rigctld, WSJT-X)
działa bez zmian. Funkcje, których model nie ma, zwracają False – przyciski są ukryte,
bo profil modelu ich nie zgłasza w "caps".
"""
import logging
import threading
import time

from . import rigs
from .oldcat_defs import DEFS

log = logging.getLogger("oldcat")


class CatError(Exception):
    pass


def bcd_be(value, ndig=8):
    s = "%0*d" % (ndig, value)
    return bytes(int(s[i]) << 4 | int(s[i + 1]) for i in range(0, ndig, 2))


def bcd_le(value, ndig=8):
    return bcd_be(value, ndig)[::-1]


def from_bcd_be(b):
    v = 0
    for x in b:
        v = v * 100 + (x >> 4) * 10 + (x & 0x0F)
    return v


def decode_freq(data, dec):
    if dec == "bcd_be_10":
        return from_bcd_be(data[:4]) * 10
    if dec == "bcd_le_10":
        return from_bcd_be(data[:4][::-1]) * 10
    if dec == "bin_be_10":
        return int.from_bytes(data[:3], "big") * 10
    if dec == "bin_be":
        return int.from_bytes(data[:4], "big")
    if dec == "bin_be_mp":
        return int.from_bytes(data[:4], "big") * 10 // 16
    if dec == "bin_be_125":
        return int(int.from_bytes(data[:4], "big") * 1.25)
    raise ValueError(dec)


def encode_freq(hz, enc):
    v = int(round(hz / 10.0))
    if enc == "bcd_be_10":
        return bcd_be(v)
    return bcd_le(v)


def s_raw_from_units(n):
    """S-metr 0-15 (FT-817: 0-9 = S0-S9, 10-15 = +10…+60 dB) -> skala 0-255 programu."""
    if n <= 9:
        return int(round(n * 130 / 9))
    return int(round(130 + (n - 9) * (125 / 6)))


def open_serial(port, baud, stopbits=2):
    if port.upper().startswith("SIM"):
        from .oldsim import OldSimSerial
        model = port.split(":", 1)[1] if ":" in port else "FT-817"
        return OldSimSerial(model)
    import serial
    return serial.Serial(port=port, baudrate=baud, bytesize=8, parity="N",
                         stopbits=2 if stopbits == 2 else 1, timeout=0.3,
                         write_timeout=1, rtscts=False, dsrdtr=False)


class OldCatEngine:
    protocol = "old"

    def __init__(self, on_change=None, overrides=None):
        self.on_change = on_change or (lambda d: None)
        self.overrides = overrides or {}
        self.ser = None
        self.profile = None
        self.model = None
        self.d = None
        self.state = {"connected": False}
        self._io = threading.Lock()
        self._stop = threading.Event()
        self._wake = threading.Event()
        self._thread = None
        self._hold = {}
        self._pending = {}           # ostatnie polecenia do wysłania (scalane)
        self._plock = threading.Lock()
        self.poll_interval = 0.3
        self.port = None
        self.last_error = ""
        self.raw_listeners = []
        self.paused = 0
        self.sleeping = False
        self._vfo_b = False
        self._tx_off = False

    # ------------------------------------------------------------ połączenie
    def connect(self, port, baud=0, model="auto", stopbits=2):
        self.disconnect()
        if model not in DEFS:
            raise CatError("Stare radia (protokół binarny) nie odpowiadają na zapytanie ID – wybierz model "
                           "ręcznie w Ustawieniach.")
        self.model = model
        self.d = DEFS[model]
        self.profile = dict(rigs.PROFILES[model])
        b = baud or self.profile["baud"]
        try:
            self.ser = open_serial(port, b, stopbits or self.d.get("stopbits", 2))
        except Exception as e:
            raise CatError("Nie można otworzyć %s: %s" % (port, e))
        try:
            self.ser.reset_input_buffer()
        except Exception:
            pass
        if "cat_on" in self.d["cmds"]:
            self._send(self.d["cmds"]["cat_on"])
            time.sleep(0.1)
        if self._tx_off and "ptt_off" in self.d["cmds"]:     # poprzednie połączenie zerwane przy nadawaniu
            self._send(self.d["cmds"]["ptt_off"])
        rd = self.d.get("read")
        if rd:
            data = self._read_status()
            if not data:
                try:
                    self.ser.close()
                except Exception:
                    pass
                self.ser = None
                raise CatError("Radio %s nie odpowiada na %s bd. Sprawdź prędkość CAT (menu radia), kabel i "
                               "czy radio jest włączone." % (model, b))
        self.port = port
        self.state = {"connected": True, "model": model, "model_name": self.profile["name"], "radio_id": "",
                      "baud": b, "port": port, "power_on": True, "tx": False, "freq_a": 0, "freq_b": 0,
                      "mode_a": self.profile["modes"][0], "split": False, "read_back": bool(rd)}
        if rd:
            self._apply_status(self._read_status() or b"")
        self._stop.clear()
        self._thread = threading.Thread(target=self._run, name="oldcat", daemon=True)
        self._thread.start()
        self.on_change(dict(self.state, profile=self.public_profile()))
        log.info("Połączono (protokół binarny) z %s na %s @ %d", model, port, b)
        return self.state

    def public_profile(self):
        return rigs.public_profile(self.model, self.profile)

    def disconnect(self):
        self._stop.set()
        self._wake.set()
        if self._thread and self._thread is not threading.current_thread():
            self._thread.join(timeout=2)
        self._thread = None
        if self.ser:
            try:
                if self.state.get("tx") and "ptt_off" in self.d["cmds"]:
                    self._send(self.d["cmds"]["ptt_off"])
                if "cat_off" in self.d["cmds"]:
                    self._send(self.d["cmds"]["cat_off"])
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

    # ------------------------------------------------------------ I/O
    def _raw(self, d, b):
        t = " ".join("%02X" % x for x in b)
        for f in list(self.raw_listeners):
            try:
                f(d, t)
            except Exception:
                pass

    def _send(self, block, read=0):
        with self._io:
            try:
                self.ser.write(block)
                self._raw("TX", block)
                if self.d["family"] == "767":
                    echo = self.ser.read(5)
                    self.ser.write(self.d["cmds"]["ack"])
                    self.ser.read(86)              # blok statusu po ACK – pomijamy
                    if echo != block:
                        log.debug("767: echo %r != %r", echo, block)
                    return None
                time.sleep(0.02)
                if read:
                    data = self.ser.read(read)
                    if data:
                        self._raw("RX", data)
                    return data
            except Exception as e:
                self.last_error = str(e)
                raise CatError(str(e))
        return None

    def _read_status(self):
        rd = self.d.get("read")
        if not rd:
            return None
        data = self._send(rd["cmd"], read=rd["len"])
        if not data or len(data) < rd["len"]:
            return None
        return data

    # ------------------------------------------------------------ pętla
    def _queue(self, key, block):
        with self._plock:
            self._pending.pop(key, None)
            self._pending[key] = block
        self._wake.set()

    def _drain(self):
        while True:
            with self._plock:
                if not self._pending:
                    return
                key = next(iter(self._pending))
                block = self._pending.pop(key)
            if callable(block):
                block()
            else:
                try:
                    self._send(block)
                except CatError:
                    if key == "TX" and self._tx_off:      # puszczenie nadajnika nie może zginąć
                        with self._plock:
                            self._pending.setdefault("TX", block)
                    raise
                time.sleep(0.03)

    def _run(self):
        fails = 0
        while not self._stop.is_set():
            try:
                self._drain()
                if not self.paused and self.d.get("read"):
                    data = self._read_status()
                    if data is None:
                        fails += 1
                        if fails == 8:
                            self.on_change({"power_on": False, "sleeping": True,
                                            "info": "Radio nie odpowiada (wyłączone?)"})
                    else:
                        if fails >= 8:
                            self.on_change({"power_on": True, "sleeping": False})
                        fails = 0
                        self._apply_status(data)
                    self._meters()
            except CatError as e:
                fails += 1
                log.warning("CAT (binarny) błąd: %s", e)
                if fails > 20:
                    self.state["connected"] = False
                    self._tx_off = self._tx_off or bool(self.state.get("tx"))
                    try:
                        self.ser.close()
                    except Exception:
                        pass
                    self.ser = None
                    self.on_change({"connected": False, "lost": True, "error": "Utracono połączenie z radiem: %s" % e})
                    return
            self._wake.wait(self.poll_interval)
            self._wake.clear()

    def _set(self, ch, k, v):
        h = self._hold.get(k)
        if h and h > time.time():
            return
        if self.state.get(k) != v:
            self.state[k] = v
            ch[k] = v

    def _apply_status(self, data):
        rd = self.d.get("read")
        if not rd or not data:
            return
        ch = {}
        try:
            f = decode_freq(data[rd["freq_off"]:], rd["freq_dec"])
            if 30_000 <= f <= 1_300_000_000:
                self._set(ch, "freq_b" if self._vfo_b else "freq_a", f)
                if not self._vfo_b:
                    self._set(ch, "band", rigs.band_of(self.profile, f))
            mb = data[rd["mode_off"]]
            if "mode_mask" in rd:
                mb &= rd["mode_mask"]
            m = rd["mode_map"].get(mb)
            if m:
                self._set(ch, "mode_a", m)
        except (IndexError, ValueError):
            pass
        if ch:
            self.on_change(ch)

    def _meters(self):
        if self.d.get("smeter") != "e7":
            return
        c = self.d["cmds"]
        ch = {}
        tx = self._send(c["read_tx"], read=1)
        if tx:
            is_tx = not (tx[0] & 0x80)
            if self._tx_off:
                if is_tx:
                    with self._plock:
                        if self._tx_off:
                            self._pending["TX"] = c["ptt_off"]
                else:
                    self._tx_off = False
            self._set(ch, "tx", is_tx)
            if is_tx:
                self._set(ch, "po", round((tx[0] & 0x0F) / 15.0 * self.profile["max_power"], 1))
        if not self.state.get("tx"):
            rx = self._send(c["read_rx"], read=1)
            if rx:
                raw = s_raw_from_units(rx[0] & 0x0F)
                self._set(ch, "s_raw", raw)
                self._set(ch, "s_text", rigs.s_text(raw))
        if ch:
            self.on_change(ch)

    def hold(self, *fields, t=0.8):
        until = time.time() + t
        for f in fields:
            self._hold[f] = until

    # ------------------------------------------------------------ akcje
    def send(self, cmd, key=None):
        """Zgodność z CatEngine: polecenia tekstowe nie istnieją w protokole binarnym."""
        return False

    def query(self, cmd, timeout=1.0):
        raise CatError("Terminal CAT: %s używa protokołu binarnego – wpisz bajty hex, np. 00 00 00 00 03" % self.model)

    def query_hex(self, text, nread=0):
        """Terminal CAT dla protokołu binarnego: '00 00 00 00 03' [+ liczba bajtów odpowiedzi]."""
        b = bytes(int(x, 16) for x in text.replace(",", " ").split())
        if len(b) != 5:
            raise CatError("Polecenie binarne ma 5 bajtów")
        r = self._send(b, read=nread)
        return " ".join("%02X" % x for x in (r or b""))

    def set_freq(self, hz, vfo="A"):
        hz = int(hz)
        if hz < 30_000 or hz > self.profile.get("fmax", 470_000_000):
            return
        k = "freq_a" if vfo == "A" else "freq_b"
        self.state[k] = hz
        self.hold(k, "band")
        if vfo == "A":
            self.state["band"] = rigs.band_of(self.profile, hz)
        self.on_change({k: hz, "band": self.state.get("band")})
        enc = encode_freq(hz, self.d["freq_enc"])
        op = self.d["freq_op"] if vfo == "A" else self.d.get("freq_b_op")
        if op is None:
            return
        self._queue("F" + vfo, enc + bytes([op]))

    def set_mode(self, name):
        if name not in self.d["mode_set"]:
            return False
        v = self.d["mode_set"][name]
        if self.d["family"] == "817":
            block = bytes([v, 0, 0, 0, self.d["mode_op"]])
        else:
            block = bytes([0, 0, 0, v, self.d["mode_op"]])
        self.state["mode_a"] = name
        self.hold("mode_a")
        self.on_change({"mode_a": name})
        self._queue("MD", block)
        return True

    def set_band(self, name, ft_mode=None, auto_sideband=True):
        b = rigs.band_entry(self.profile, name)
        if not b:
            return False
        if ft_mode in ("FT8", "FT4"):
            dial = (rigs.FT8_DIAL if ft_mode == "FT8" else rigs.FT4_DIAL).get(name)
            if dial:
                self.set_freq(dial)
                self.set_mode("DATA-U" if "DATA-U" in self.d["mode_set"] else "USB")
                return True
        mem = self.state.get("band_mem", {}).get(name)
        self.set_freq(mem[0] if mem else b[3])
        if mem:
            self.set_mode(mem[1])
        elif auto_sideband and self.state.get("mode_a") in ("LSB", "USB"):
            self.set_mode("LSB" if b[3] < 10_000_000 else "USB")
        return True

    def ptt(self, on):
        c = self.d["cmds"]
        if "ptt_on" not in c:
            return False
        self.state["tx"] = bool(on)
        self.hold("tx", t=0.6)
        self.on_change({"tx": bool(on)})
        self._tx_off = not on
        self._queue("TX", c["ptt_on"] if on else c["ptt_off"])
        return True

    def set_level(self, name, v):
        return False

    def toggle(self, name, on=None):
        if on is None:
            on = not self.state.get(name)
        on = bool(on)
        c = self.d["cmds"]
        key = {"split": "split", "lock": "lock", "rit": "clar", "atu": "tuner"}.get(name)
        if name == "power_on":
            return self.power(on)
        if not key or (key + "_on") not in c:
            return False
        self.state[name] = on
        self.hold(name)
        self.on_change({name: on})
        self._queue(name, c[key + ("_on" if on else "_off")])
        return True

    def select(self, name, value):
        return False

    def action(self, name):
        c = self.d["cmds"]
        if name == "swap":
            if "vfo_toggle" in c:
                self._queue("VFO", c["vfo_toggle"])
            elif "vfo_a" in c:
                self._vfo_b = not self._vfo_b
                self._queue("VFO", c["vfo_b"] if self._vfo_b else c["vfo_a"])
            else:
                return False
            fa, fb = self.state.get("freq_a"), self.state.get("freq_b")
            if fb:
                self.state["freq_a"], self.state["freq_b"] = fb, fa
                self.on_change({"freq_a": fb, "freq_b": fa})
            return True
        if name == "a_to_b" and "a_to_b" in c:
            self._queue("AB", c["a_to_b"])
            return True
        if name == "atu_tune" and "tuner_tune" in c:
            self._queue("TUNE", c["tuner_tune"])
            return True
        return False

    def set_repeater(self, shift=None, offset_hz=None, tone_mode=None, ctcss=None):
        """Przemiennik w VFO (FM): kierunek, offset, ton – tylko modele, które to mają."""
        c = self.d["cmds"]
        if shift is not None:
            k = {0: "rpt_simplex", 1: "rpt_plus", 2: "rpt_minus"}[int(shift)]
            if k in c:
                self._queue("OS", c[k])
        if offset_hz and isinstance(c.get("rpt_offset"), int):
            self._queue("OF", bcd_be(int(offset_hz) // 10) + bytes([c["rpt_offset"]]))
        if ctcss and isinstance(c.get("ctcss_tone"), int):
            t = int(round(float(ctcss) * 10))
            self._queue("CN", bcd_be(t, 4) + b"\x00\x00" + bytes([c["ctcss_tone"]]))
        if tone_mode is not None:
            k = {0: "tone_off", 1: "tone_tsql", 2: "tone_enc", 3: "tone_dcs"}.get(int(tone_mode))
            if k in c:
                self._queue("CT", c[k])

    def clar_step(self, hz):
        return False

    def power(self, on):
        c = self.d["cmds"]
        if "power_on" not in c or not self.ser:
            return False
        if on:
            def seq():
                with self._io:
                    try:
                        if "wake" in self.d:
                            self.ser.write(self.d["wake"])
                            time.sleep(0.1)
                        self.ser.write(c["power_on"])
                        self._raw("TX", c["power_on"])
                    except Exception as e:
                        self.last_error = str(e)
                time.sleep(1.5)
                self.state["power_on"] = True
                self.on_change({"power_on": True, "sleeping": False, "info": "Radio włączone"})
            threading.Thread(target=seq, daemon=True).start()
        else:
            self._queue("PS", c["power_off"])
            self.state["power_on"] = False
            self.on_change({"power_on": False, "sleeping": True})
        return True

    # ------------------------------------------------------------ zgodność z narzędziami
    def pause(self):
        self.paused += 1

    def resume(self):
        self.paused = max(0, self.paused - 1)

    def ask(self, cmd, timeout=1.0):
        raise CatError("%s: funkcja niedostępna w protokole binarnym" % self.model)

    put = ask
    query_set = ask


def power_on_port(port, model, baud=0):
    """Włączenie starego radia (FT-817/818/857/897), gdy program nie jest z nim połączony."""
    d = DEFS[model]
    from . import rigs as _r
    ser = open_serial(port if not port.upper().startswith("SIM") else "SIM:" + model, baud or _r.PROFILES[model]["baud"],
                      d.get("stopbits", 2))
    try:
        if "wake" in d:
            ser.write(d["wake"])
            time.sleep(0.1)
        ser.write(d["cmds"]["power_on"])
        time.sleep(0.3)
    finally:
        try:
            ser.close()
        except Exception:
            pass
