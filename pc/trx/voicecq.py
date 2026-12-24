"""VOICE CQ: pamięci głosowe M1-M5 (pliki WAV) i beacon (automatyczne powtarzanie)."""
import json
import os
import threading
import time
import logging

from . import audio

log = logging.getLogger("voicecq")
SLOTS = 5


class VoiceCQ:
    def __init__(self, folder, ptt, audio_engine, on_status):
        self.folder = folder
        os.makedirs(folder, exist_ok=True)
        self.ptt = ptt                    # funkcja(on, source) -> None albo tekst odmowy
        self.audio = audio_engine
        self.on_status = on_status
        self._stop = threading.Event()
        self._thread = None
        self.status = {"cq_busy": False, "cq_slot": None, "beacon": False, "beacon_left": 0,
                       "beacon_count": 0, "beacon_phase": ""}
        self.names = self._load_names()

    # ------------------------------------------------------------ pliki
    def path(self, slot):
        return os.path.join(self.folder, "CQ-M%d.wav" % int(slot))

    def _names_file(self):
        return os.path.join(self.folder, "names.json")

    def _load_names(self):
        try:
            with open(self._names_file(), encoding="utf8") as f:
                return json.load(f)
        except Exception:
            return {}

    def set_name(self, slot, name):
        self.names[str(slot)] = name[:40]
        with open(self._names_file(), "w", encoding="utf8") as f:
            json.dump(self.names, f, ensure_ascii=False)

    def listing(self):
        out = []
        for i in range(1, SLOTS + 1):
            p = self.path(i)
            ex = os.path.exists(p)
            out.append({"slot": i, "exists": ex, "seconds": round(audio.wav_duration(p), 1) if ex else 0,
                        "name": self.names.get(str(i), "")})
        return out

    def save(self, slot, data):
        if not (1 <= int(slot) <= SLOTS):
            raise ValueError("slot 1-5")
        if data[:4] != b"RIFF" or data[8:12] != b"WAVE":
            raise ValueError("To nie jest plik WAV")
        with open(self.path(slot), "wb") as f:
            f.write(data)

    def delete(self, slot):
        p = self.path(slot)
        if os.path.exists(p):
            os.remove(p)

    # ------------------------------------------------------------ nadawanie
    def busy(self):
        return bool(self._thread and self._thread.is_alive())

    def _emit(self, **kw):
        self.status.update(kw)
        self.on_status(dict(self.status))

    def transmit(self, slot):
        if self.busy():
            return "Komunikat już jest nadawany"
        if not os.path.exists(self.path(slot)):
            return "Pamięć M%s jest pusta" % slot
        self._stop.clear()
        self._thread = threading.Thread(target=self._tx_once_thread, args=(slot,), daemon=True)
        self._thread.start()
        return None

    def _tx_once_thread(self, slot):
        try:
            self._tx_once(slot)
        finally:
            self._emit(cq_busy=False, cq_slot=None)

    def _tx_once(self, slot):
        if not self.audio.can_tx():
            self._emit(cq_error="VOICE CQ: brak wyjścia audio do radia - wybierz je w Ustawieniach → Audio i włącz AUDIO")
            return False
        err = self.ptt(True, "voice")
        if err:
            self._emit(cq_error="VOICE CQ: " + err)
            return False
        self._emit(cq_busy=True, cq_slot=slot, cq_error="")
        try:
            if self._stop.wait(0.35):            # przekaźnik TX
                return False
            dur = self.audio.play_wav_to_radio(self.path(slot))
            end = time.time() + dur + 0.1
            while time.time() < end:
                if self._stop.wait(0.05):
                    self.audio.clear_tx()
                    return False
            self._stop.wait(0.25)
        finally:
            self.ptt(False, "voice")
        return True

    def start_beacon(self, slot, pause_s=10, total_min=10):
        if self.busy():
            return "Komunikat już jest nadawany"
        if not os.path.exists(self.path(slot)):
            return "Pamięć M%s jest pusta" % slot
        pause_s = max(3, min(120, float(pause_s)))
        total_min = max(1, min(120, float(total_min)))
        self._stop.clear()
        self._thread = threading.Thread(target=self._beacon, args=(slot, pause_s, total_min), daemon=True)
        self._thread.start()
        return None

    def _beacon(self, slot, pause_s, total_min):
        end = time.time() + total_min * 60
        n = 0
        self._emit(beacon=True, beacon_count=0, cq_error="")
        try:
            while time.time() < end and not self._stop.is_set():
                self._emit(beacon_phase="TX", beacon_left=int(end - time.time()))
                if not self._tx_once(slot):
                    break
                n += 1
                self._emit(beacon_count=n, beacon_phase="NEXT", cq_busy=False)
                t_next = time.time() + pause_s
                while time.time() < min(t_next, end):
                    if self._stop.wait(0.5):
                        break
                    self._emit(beacon_left=int(end - time.time()), beacon_next=int(t_next - time.time()))
        finally:
            self._emit(beacon=False, beacon_phase="", cq_busy=False, cq_slot=None, beacon_left=0)

    def stop(self, reason=""):
        if self.busy():
            self._stop.set()
            if reason:
                log.info("VOICE CQ zatrzymany: %s", reason)
