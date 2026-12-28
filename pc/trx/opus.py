"""Kodek Opus przez ctypes (libopus). Gdy biblioteki nie ma, program wysyła zwykłe PCM.

Linux: pakiet libopus0. Windows: opus.dll z pakietu PyOgg (dołączany do programu .exe)."""
import ctypes
import ctypes.util
import logging
import os
import sys

log = logging.getLogger("opus")
RATE = 12000
FRAME = 480             # 40 ms
BITRATE_RX = 24000
_AUDIO, _BITRATE, _COMPLEXITY = 2049, 4002, 4010


def _find():
    names = []
    if sys.platform == "win32":
        base = getattr(sys, "_MEIPASS", None)
        if base:
            names += [os.path.join(base, "opus.dll"), os.path.join(base, "pyogg", "opus.dll")]
        for p in sys.path:
            names.append(os.path.join(p, "pyogg", "opus.dll"))
        names = [n for n in names if os.path.exists(n)]
    else:
        names += [ctypes.util.find_library("opus") or "", "libopus.so.0"]
    for n in names:
        if n:
            try:
                return ctypes.CDLL(n)
            except OSError as e:
                log.warning("%s: %s", n, e)
    return None


def _load():
    lib = _find()
    if not lib:
        return None
    try:
        i, p = ctypes.c_int, ctypes.c_void_p
        lib.opus_encoder_create.restype = p
        lib.opus_encoder_create.argtypes = [ctypes.c_int32, i, i, ctypes.POINTER(i)]
        lib.opus_encoder_destroy.argtypes = [p]
        lib.opus_encode.argtypes = [p, ctypes.c_char_p, i, ctypes.c_char_p, ctypes.c_int32]
        lib.opus_encoder_ctl.argtypes = [p, i]          # reszta to argumenty zmienne
        lib.opus_decoder_create.restype = p
        lib.opus_decoder_create.argtypes = [ctypes.c_int32, i, ctypes.POINTER(i)]
        lib.opus_decoder_destroy.argtypes = [p]
        lib.opus_decode.argtypes = [p, ctypes.c_char_p, ctypes.c_int32, ctypes.c_char_p, i, i]
        return lib
    except AttributeError as e:
        log.warning("libopus: %s", e)
        return None


_lib = _load()
available = _lib is not None


class Encoder:
    """PCM16 12 kHz mono w dowolnych porcjach -> ramki Opus po 40 ms."""

    def __init__(self, bitrate=BITRATE_RX):
        err = ctypes.c_int()
        self.h = _lib.opus_encoder_create(RATE, 1, _AUDIO, ctypes.byref(err))
        if err.value or not self.h:
            raise RuntimeError("opus: %d" % err.value)
        _lib.opus_encoder_ctl(self.h, _BITRATE, ctypes.c_int32(bitrate))
        _lib.opus_encoder_ctl(self.h, _COMPLEXITY, ctypes.c_int32(5))
        self.buf = b""
        self.out = ctypes.create_string_buffer(1500)

    def feed(self, pcm):
        self.buf += pcm
        res = []
        while len(self.buf) >= FRAME * 2:
            n = _lib.opus_encode(self.h, self.buf[:FRAME * 2], FRAME, self.out, len(self.out))
            self.buf = self.buf[FRAME * 2:]
            if n > 0:
                res.append(self.out.raw[:n])
        return res

    def __del__(self):
        if getattr(self, "h", None) and _lib:
            _lib.opus_encoder_destroy(self.h)


class Decoder:
    MAX = 1440          # 120 ms

    def __init__(self):
        err = ctypes.c_int()
        self.h = _lib.opus_decoder_create(RATE, 1, ctypes.byref(err))
        if err.value or not self.h:
            raise RuntimeError("opus: %d" % err.value)
        self.out = ctypes.create_string_buffer(self.MAX * 2)

    def decode(self, pkt):
        n = _lib.opus_decode(self.h, bytes(pkt), len(pkt), self.out, self.MAX, 0)
        return self.out.raw[:n * 2] if n > 0 else b""

    def __del__(self):
        if getattr(self, "h", None) and _lib:
            _lib.opus_decoder_destroy(self.h)
