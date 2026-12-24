"""Symulator starych radiów Yaesu z binarnym CAT (tryb DEMO i testy).

Odtwarza polecenia z oldcat_defs: ustawienie częstotliwości i trybu, PTT, SPLIT, VFO,
blok statusu (częstotliwość/tryb w układzie danego modelu), S-metr FT-817 (E7/F7)
oraz echo + ACK FT-767GX.
"""
import threading
import time

from .oldcat_defs import DEFS
from . import oldcat


class OldSimSerial:
    def __init__(self, model="FT-817"):
        self.model = model if model in DEFS else "FT-817"
        self.d = DEFS[self.model]
        self.buf = b""
        self.out = b""
        self.lock = threading.Lock()
        self.timeout = 0.3
        self.f = 14_200_000
        self.fb = 7_100_000
        self.mode = "USB"
        self.ptt = False
        self.split = False
        self.on = True
        self.cat_on = "cat_on" not in self.d["cmds"]
        self.log = []

    def reset_input_buffer(self):
        self.out = b""

    def close(self):
        pass

    def write(self, data):
        with self.lock:
            self.buf += data
            while len(self.buf) >= 5:
                blk, self.buf = self.buf[:5], self.buf[5:]
                r = self._handle(blk)
                if r:
                    self.out += r
        return len(data)

    def read(self, n):
        t0 = time.time()
        while time.time() - t0 < self.timeout:
            with self.lock:
                if len(self.out) >= n:
                    r, self.out = self.out[:n], self.out[n:]
                    return r
            time.sleep(0.002)
        with self.lock:
            r, self.out = self.out, b""
        return r

    # ------------------------------------------------------------------
    def _status(self):
        rd = self.d["read"]
        buf = bytearray(rd["len"])
        dec = rd["freq_dec"]
        o = rd["freq_off"]
        if dec == "bcd_be_10":
            buf[o:o + 4] = oldcat.bcd_be(self.f // 10)
        elif dec == "bcd_le_10":
            buf[o:o + 4] = oldcat.bcd_le(self.f // 10)
        elif dec == "bin_be_10":
            buf[o:o + 3] = (self.f // 10).to_bytes(3, "big")
        elif dec == "bin_be":
            buf[o:o + 4] = self.f.to_bytes(4, "big")
        elif dec == "bin_be_mp":
            buf[o:o + 4] = (self.f * 16 // 10).to_bytes(4, "big")
        elif dec == "bin_be_125":
            buf[o:o + 4] = int(self.f / 1.25).to_bytes(4, "big")
        inv = {v: k for k, v in rd["mode_map"].items()}
        mm = self.mode if self.mode in inv else {"CW-L": "CW-U", "RTTY-U": "RTTY-L", "DATA-FM": "DATA-L",
                                                  "FM-N": "FM"}.get(self.mode, "USB")
        buf[rd["mode_off"]] = inv.get(mm, 0)
        return bytes(buf)

    def _handle(self, b):
        c = self.d["cmds"]
        fam = self.d["family"]
        self.log.append(b)
        if fam == "767":
            # echo, potem czekamy na ACK
            if b == c["ack"]:
                return bytes(86)
            if b == c.get("cat_on"):
                self.cat_on = True
            elif b == c.get("cat_off"):
                self.cat_on = False
            elif b[4] == self.d["freq_op"]:
                self.f = oldcat.from_bcd_be(b[:4][::-1]) * 10
            elif b[4] == self.d["mode_op"]:
                inv = {v: k for k, v in self.d["mode_set"].items()}
                self.mode = inv.get(b[3], self.mode)
            return b
        if "cat_on" in c and b == c["cat_on"]:
            self.cat_on = True
            return None
        if "cat_off" in c and b == c["cat_off"]:
            self.cat_on = False
            return None
        if "power_on" in c and b == c["power_on"]:
            self.on = True
            return None
        if b == self.d.get("wake"):
            return None
        if not self.on or not self.cat_on:
            return None
        if "power_off" in c and b == c["power_off"]:
            self.on = False
            return None
        op = b[4]
        if op == self.d["freq_op"] and b not in c.values():
            enc = self.d["freq_enc"]
            self.f = oldcat.from_bcd_be(b[:4] if enc == "bcd_be_10" else b[:4][::-1]) * 10
            return None
        if self.d.get("freq_b_op") is not None and op == self.d["freq_b_op"]:
            self.fb = oldcat.from_bcd_be(b[:4][::-1]) * 10
            return None
        if op == self.d["mode_op"] and b not in c.values():
            v = b[0] if fam == "817" else b[3]
            inv = {v2: k for k, v2 in self.d["mode_set"].items()}
            self.mode = inv.get(v, self.mode)
            return None
        for k, v in c.items():
            if isinstance(v, bytes) and v == b:
                if k == "ptt_on":
                    self.ptt = True
                elif k == "ptt_off":
                    self.ptt = False
                elif k == "split_on":
                    self.split = True
                elif k == "split_off":
                    self.split = False
                elif k in ("vfo_toggle", "vfo_b"):
                    self.f, self.fb = self.fb, self.f
                elif k == "vfo_a":
                    pass
                elif k == "a_to_b":
                    self.fb = self.f
                elif k == "read_rx":
                    s = int(5 + 3 * abs(((time.time() * 0.3) % 2) - 1))
                    return bytes([s & 0x0F])
                elif k == "read_tx":
                    return bytes([(0x00 if self.ptt else 0x80) | (8 if self.ptt else 0)])
                break
        rd = self.d.get("read")
        if rd and b == rd["cmd"]:
            return self._status()
        return None
