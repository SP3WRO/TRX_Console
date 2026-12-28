"""Nagrywanie odbioru do WAV (12 kHz, 16 bit, mono – ok. 86 MB na godzinę). Co godzinę zaczyna się nowy plik."""
import logging
import os
import re
import shutil
import threading
import time
import wave

from .settings import data_dir

log = logging.getLogger("rec")
RATE = 12000
PART_S = 3600
MAX_S = 12 * 3600
MIN_FREE = 300 * 1024 * 1024
NAME = re.compile(r"^[0-9A-Za-z._-]{1,80}\.wav$")


def rec_dir():
    music = os.path.join(os.path.expanduser("~"), "Music")
    d = os.path.join(music if os.path.isdir(music) else data_dir(), "TRX Console", "Recordings")
    os.makedirs(d, exist_ok=True)
    return d


class Recorder:
    def __init__(self, label, notify):
        self.label = label          # () -> "145.600MHz_FM"
        self.notify = notify
        self._l = threading.RLock()
        self._w = None
        self._buf = []
        self._n = 0                 # próbki w bieżącym pliku
        self._total = 0
        self.file = ""

    @property
    def on(self):
        return self._w is not None

    def _open(self):
        d = rec_dir()
        if shutil.disk_usage(d).free < MIN_FREE:
            return "Za mało miejsca na dysku na nagranie"
        base = "%s_%s" % (time.strftime("%Y-%m-%d_%H%M%SZ", time.gmtime()), re.sub(r"[^0-9A-Za-z._-]", "", self.label()))
        name, i = base + ".wav", 2
        while os.path.exists(os.path.join(d, name)):
            name, i = "%s_%d.wav" % (base, i), i + 1
        try:
            w = wave.open(os.path.join(d, name), "wb")
        except OSError as e:
            return "Nie można zapisać nagrania: %s" % e
        w.setnchannels(1); w.setsampwidth(2); w.setframerate(RATE)
        self._w, self.file, self._n, self._buf = w, name, 0, []
        return None

    def start(self):
        with self._l:
            if self._w:
                return None
            self._total = 0
            err = self._open()
        if not err:
            self.notify({"rec": True, "rec_s": 0, "rec_file": self.file})
        return err

    def _close(self):
        w, self._w = self._w, None
        if w:
            try:
                if self._buf:
                    w.writeframes(b"".join(self._buf))
                w.close()
            except OSError as e:
                log.warning("zamykanie nagrania: %s", e)
        self._buf = []

    def stop(self, why=""):
        with self._l:
            if not self._w:
                return
            self._close()
        self.notify({"rec": False, "rec_file": self.file, **({"error": why} if why else {})})

    def seconds(self):
        return self._total // RATE

    def feed(self, pcm):
        """Z wątku dźwięku."""
        why = ""
        with self._l:
            if not self._w:
                return
            self._buf.append(pcm)
            self._n += len(pcm) // 2
            self._total += len(pcm) // 2
            if len(self._buf) >= 25:                    # co pół sekundy na dysk (nagłówek też), więc awaria nie niszczy pliku
                try:
                    self._w.writeframes(b"".join(self._buf))
                    self._buf = []
                except OSError as e:
                    why = "Nagrywanie przerwane: %s" % e
            if not why and self._total >= MAX_S * RATE:
                why = "Nagrywanie zakończone po 12 godzinach"
            if not why and self._n >= PART_S * RATE:
                self._close()
                why = self._open() or ""
        if why:
            self.stop(why)

    @staticmethod
    def listing():
        d, out = rec_dir(), []
        for n in os.listdir(d):
            if NAME.match(n):
                st = os.stat(os.path.join(d, n))
                out.append({"file": n, "size": st.st_size, "s": max(0, st.st_size - 44) // (RATE * 2), "t": int(st.st_mtime)})
        return sorted(out, key=lambda x: x["file"], reverse=True)[:500]

    @staticmethod
    def path(name):
        """Ścieżka istniejącego nagrania albo None (nazwa nie może wyjść poza folder)."""
        p = os.path.join(rec_dir(), name)
        return p if NAME.match(name) and os.path.isfile(p) else None
