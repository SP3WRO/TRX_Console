"""Audio: odbiór z USB Audio CODEC radia i nadawanie do jego wejścia USB.

RX: 48 kHz z karty -> decymacja do 12 kHz PCM16 mono -> klienci (PC, telefon)
    oraz widmo (FFT 0-4 kHz, 1 linia / ~80 ms) do waterfalla.
TX: PCM16 12 kHz od klienta (mikrofon telefonu/PC) lub plik WAV z VOICE CQ
    -> interpolacja do 48 kHz -> wyjście USB Audio CODEC radia.

Wymaga numpy + sounddevice. Bez nich (albo z radiem-symulatorem) działa
generator sygnału testowego, żeby waterfall i dźwięk były widoczne w trybie DEMO.
"""
import logging
import math
import threading
import time
import wave
from collections import deque

log = logging.getLogger("audio")

try:
    import numpy as np
except Exception:  # pragma: no cover
    np = None

try:
    import sounddevice as sd
except Exception:  # pragma: no cover
    sd = None

RATE_DEV = 48000
RATE_NET = 12000
DEC = RATE_DEV // RATE_NET
FFT_N = 2048           # przy 12 kHz: 5.86 Hz/bin
FFT_MAX_HZ = 4000
FFT_BINS = 512         # tyle wartości wysyłamy na linię (0..4 kHz)
FFT_EVERY = 0.08       # s


def _lowpass(ntaps=63, cutoff=0.9 * RATE_NET / 2, rate=RATE_DEV):
    n = np.arange(ntaps) - (ntaps - 1) / 2
    h = np.sinc(2 * cutoff / rate * n) * np.hamming(ntaps)
    return (h / h.sum()).astype(np.float32)


_pa_lock = threading.Lock()


def refresh_devices():
    """PortAudio zapamiętuje listę kart przy starcie; po podłączeniu radia trzeba ją odczytać na nowo.
    Wolno to robić tylko bez otwartych strumieni."""
    if sd is None:
        return
    with _pa_lock:
        try:
            sd._terminate()
            sd._initialize()
        except Exception as e:
            log.warning("odświeżanie listy kart: %s", e)


def list_devices():
    """Lista urządzeń (preferujemy host API MME na Windows - najmniej kłopotów z częstotliwością)."""
    if sd is None:
        return {"inputs": [], "outputs": [], "available": False}
    try:
        apis = sd.query_hostapis()
        devs = sd.query_devices()
    except Exception as e:
        return {"inputs": [], "outputs": [], "available": False, "error": str(e)}
    pref = None
    for i, a in enumerate(apis):
        if a["name"] in ("MME", "ALSA", "Core Audio"):
            pref = i
            break
    ins, outs = [], []
    for i, d in enumerate(devs):
        if pref is not None and d["hostapi"] != pref:
            continue
        item = {"index": i, "name": d["name"], "api": apis[d["hostapi"]]["name"]}
        if d["max_input_channels"] > 0:
            ins.append(item)
        if d["max_output_channels"] > 0:
            outs.append(item)
    return {"inputs": ins, "outputs": outs, "available": True}


def find_codec(kind="input"):
    """Znajdź 'USB AUDIO CODEC' radia."""
    d = list_devices()
    for it in d["inputs" if kind == "input" else "outputs"]:
        n = " ".join(it["name"].lower().split())        # Linux: „USB AUDIO  CODEC” z dwiema spacjami
        if "usb audio codec" in n:
            return it["name"]
    return None


class AudioEngine:
    def __init__(self, on_pcm, on_fft, on_status=None):
        self.on_pcm = on_pcm            # bytes PCM16 12 kHz
        self.on_fft = on_fft            # bytes uint8[FFT_BINS]
        self.on_status = on_status or (lambda s: None)
        self.instream = None
        self.outstream = None
        self.sim_thread = None
        self._sim_stop = threading.Event()
        self.running = False
        self.mode = "off"
        self._tx = deque()              # bloki float32 48 kHz
        self._tx_lock = threading.Lock()
        self._tx_samples = 0
        self.in_name = None
        self.out_name = None
        self.sim_tx = False             # symulator: "nadawane" audio wraca na waterfall
        self.prefill = 0.06             # tyle dźwięku zbieramy przed startem odtwarzania [s]
        self.max_queue = 0.6
        self.mic_gain = 1.0             # wzmocnienie mikrofonu telefonu/PC
        self.demo = False               # radio-symulator: "nadawanie" ma sens bez karty
        self.last_cb = 0
        self.on_level = lambda pk: None
        self._live = False              # w kolejce jest mikrofon na żywo (z buforem wygładzającym)
        self._fill = True
        self._last_push = 0
        self._last_level = 0
        if np is not None:
            self._h = _lowpass()
            self._up = _lowpass(ntaps=95, cutoff=0.9 * RATE_NET / 2) * DEC
            self._up_zi = np.zeros(len(self._up) - 1, dtype=np.float32)
            self._zi = np.zeros(len(self._h) - 1, dtype=np.float32)
            self._ring = np.zeros(FFT_N, dtype=np.float32)
            self._win = np.hanning(FFT_N).astype(np.float32)
        self._last_fft = 0
        self._sim_freq_hint = 0

    # ---------------------------------------------------------------- start/stop
    def start(self, in_name=None, out_name=None, simulate=False):
        self.stop()
        self.demo = bool(simulate)
        if np is None:
            self.on_status({"audio": "off", "audio_error": "Brak numpy - zainstaluj: pip install numpy sounddevice"})
            return False
        if simulate or sd is None:
            self.mode = "sim"
            self._sim_stop = threading.Event()          # własny dla wątku: poprzedni mógł jeszcze nie skończyć
            self.sim_thread = threading.Thread(target=self._sim_loop, args=(self._sim_stop,), daemon=True, name="audio-sim")
            self.sim_thread.start()
            self.running = True
            msg = "symulator" if simulate else "symulator (brak sounddevice: pip install sounddevice)"
            self.on_status({"audio": "sim", "audio_info": msg})
            return True
        refresh_devices()
        in_name = in_name or find_codec("input")
        out_name = out_name or find_codec("output")
        if not in_name:
            self.on_status({"audio": "off", "audio_error": "Nie znaleziono wejścia USB AUDIO CODEC - wybierz je w Ustawieniach"})
            return False
        try:
            self.instream = self._open(sd.InputStream, self._dev(in_name, True), self._in_cb)
            self.instream.start()
            self.in_name = in_name
            if out_name:
                self.outstream = self._open(sd.OutputStream, self._dev(out_name, False), self._out_cb)
                self.outstream.start()
                self.out_name = out_name
        except Exception as e:
            self.stop()
            self.on_status({"audio": "off", "audio_error": "Błąd karty dźwiękowej: %s" % e})
            return False
        self.mode = "dev"
        self.last_cb = time.time()
        self.running = True
        self.on_status({"audio": "on", "audio_info": "RX: %s | TX: %s" % (in_name, out_name or "brak")})
        return True

    def start_pipe(self, in_name, out_name):
        """Same podane urządzenia (wirtualny kabel do WSJT-X), bez szukania karty radia. Zwraca tekst błędu albo None."""
        self.stop()
        if np is None or sd is None:
            return "Brak numpy - zainstaluj: pip install numpy sounddevice"
        try:
            if in_name:
                self.instream = self._open(sd.InputStream, self._dev(in_name, True), self._in_cb)
                self.instream.start()
            if out_name:
                self.outstream = self._open(sd.OutputStream, self._dev(out_name, False), self._out_cb)
                self.outstream.start()
        except Exception as e:
            self.stop()
            return "Błąd karty dźwiękowej: %s" % e
        self.mode, self.running, self.last_cb = "pipe", True, time.time()
        return None

    def pipe_ok(self):
        try:
            return all(s.active for s in (self.instream, self.outstream) if s)
        except Exception:
            return False

    @staticmethod
    def _open(cls, dev, cb):
        """Mono, a gdy karta przyjmuje tylko stereo (ALSA na Linuksie nie przelicza kanałów) – dwa kanały."""
        try:
            return cls(device=dev, channels=1, samplerate=RATE_DEV, blocksize=960, dtype="float32", callback=cb)
        except sd.PortAudioError:
            return cls(device=dev, channels=2, samplerate=RATE_DEV, blocksize=960, dtype="float32", callback=cb)

    def can_tx(self):
        """Czy dźwięk z programu trafi do nadajnika."""
        if not self.running:
            return False
        return self.demo if self.mode == "sim" else self.outstream is not None

    def stalled(self):
        """Karta zniknęła (wyłączone radio, wyjęty kabel) albo strumień stanął."""
        return self.mode == "dev" and time.time() - self.last_cb > 3

    def _dev(self, name, is_in):
        d = list_devices()
        for it in d["inputs" if is_in else "outputs"]:
            if it["name"] == name:
                return it["index"]
        for it in d["inputs" if is_in else "outputs"]:
            if name.lower() in it["name"].lower():
                return it["index"]
        base = name.split(" (hw:")[0]           # Linux: numer karty zmienia się po ponownym podłączeniu
        for it in d["inputs" if is_in else "outputs"]:
            if it["name"].split(" (hw:")[0] == base:
                return it["index"]
        raise RuntimeError("brak urządzenia '%s'" % name)

    def stop(self):
        self._sim_stop.set()
        for s in (self.instream, self.outstream):
            if s:
                try:
                    s.stop(); s.close()
                except Exception:
                    pass
        self.instream = self.outstream = None
        self.running = False
        self.mode = "off"
        self.clear_tx()

    # ---------------------------------------------------------------- RX
    def _in_cb(self, indata, frames, t, status):
        self.last_cb = time.time()
        self._process_rx(indata[:, 0].copy())

    def _process_rx(self, x48):
        # filtr dolnoprzepustowy + decymacja
        buf = np.concatenate([self._zi, x48])
        y = np.convolve(buf, self._h, mode="valid")
        self._zi = buf[-(len(self._h) - 1):]
        y12 = y[::DEC]
        self._feed12(y12)

    def _feed12(self, y12):
        pcm = np.clip(y12 * 32767, -32768, 32767).astype("<i2").tobytes()
        try:
            self.on_pcm(pcm)
        except Exception:
            pass
        n = len(y12)
        if n >= FFT_N:
            self._ring[:] = y12[-FFT_N:]
        else:
            self._ring = np.roll(self._ring, -n)
            self._ring[-n:] = y12
        now = time.time()
        if now - self._last_fft >= FFT_EVERY:
            self._last_fft = now
            spec = np.abs(np.fft.rfft(self._ring * self._win)) / (FFT_N / 4)
            db = 20 * np.log10(spec + 1e-9)
            maxbin = int(FFT_MAX_HZ / (RATE_NET / FFT_N))
            db = db[:maxbin]
            # przeskalowanie do FFT_BINS
            idx = np.linspace(0, maxbin - 1, FFT_BINS)
            db = np.interp(idx, np.arange(maxbin), db)
            v = np.clip((db + 130) * 255 / 130, 0, 255).astype(np.uint8)
            try:
                self.on_fft(v.tobytes())
            except Exception:
                pass

    # ---------------------------------------------------------------- TX
    def _out_cb(self, outdata, frames, t, status):
        outdata[:] = 0
        self._fill_out(outdata[:, 0], frames)
        for ch in range(1, outdata.shape[1]):
            outdata[:, ch] = outdata[:, 0]

    def _fill_out(self, out, frames):
        i = 0
        with self._tx_lock:
            if self._live and self._fill:
                # mikrofon przez Wi-Fi przychodzi nierówno: zacznij, gdy zbierze się zapas (prefill)
                if self._tx_samples < self.prefill * RATE_DEV and time.time() - self._last_push < 0.09:
                    return
                self._fill = False
            while i < frames and self._tx:
                blk = self._tx[0]
                k = min(frames - i, len(blk))
                out[i:i + k] = blk[:k]
                if k < len(blk):
                    self._tx[0] = blk[k:]
                else:
                    self._tx.popleft()
                i += k
                self._tx_samples -= k
            if not self._tx:
                self._fill = True

    def clear_tx(self):
        with self._tx_lock:
            self._tx.clear()
            self._tx_samples = 0
            self._live = False
            self._fill = True
            if np is not None:
                self._up_zi = np.zeros(len(self._up) - 1, dtype=np.float32)

    def tx_seconds_queued(self):
        return self._tx_samples / RATE_DEV

    def push_tx_pcm12(self, data, gain=None):
        """PCM16 12 kHz (mikrofon klienta) -> kolejka TX 48 kHz."""
        if np is None:
            return
        x = np.frombuffer(data, dtype="<i2").astype(np.float32) / 32768.0
        if len(x) == 0:
            return
        x = np.clip(x * (self.mic_gain if gain is None else gain), -1.0, 1.0)
        now = time.time()
        if now - self._last_level > 0.2:
            self._last_level = now
            self.on_level(float(np.max(np.abs(x))))
        # zera między próbkami + filtr dolnoprzepustowy z pamięcią między pakietami (bez obrazów widma i trzasków)
        z = np.zeros(len(x) * DEC, dtype=np.float32)
        z[::DEC] = x
        buf = np.concatenate([self._up_zi, z])
        y = np.convolve(buf, self._up, mode="valid").astype(np.float32)
        self._up_zi = buf[-(len(self._up) - 1):]
        self._last_push = now
        self._live = True
        self._push48(np.clip(y, -1.0, 1.0), max_queue=self.max_queue)

    def _push48(self, y, max_queue=None):
        with self._tx_lock:
            if max_queue and self._tx_samples > max_queue * RATE_DEV:
                # za duże opóźnienie (zatkana sieć) - wyrzuć stare próbki
                self._tx.clear()
                self._tx_samples = 0
            self._tx.append(y)
            self._tx_samples += len(y)

    def play_wav_to_radio(self, path):
        """Załaduj WAV do kolejki TX. Zwraca czas trwania w sekundach."""
        y = load_wav48(path)
        self._live = False
        self._push48(y)
        return len(y) / RATE_DEV

    # ---------------------------------------------------------------- symulator
    def _sim_loop(self, stop):
        rng = np.random.default_rng()
        t = 0.0
        block = RATE_NET // 50
        phase = {}
        nxt = time.time()
        while not stop.is_set():
            n = np.arange(block) / RATE_NET + t
            y = rng.normal(0, 0.004, block).astype(np.float32)
            # trzy "stacje": CW 700 Hz z kluczowaniem, nośna 1500 Hz, "SSB" 600-2400 Hz
            key = (math.sin(t * 9) > 0.1) * (math.sin(t * 0.7) > -0.5)
            y += 0.05 * key * np.sin(2 * np.pi * 700 * n)
            y += 0.01 * np.sin(2 * np.pi * 1500 * n)
            env = max(0.0, math.sin(t * 2.3)) * (0.5 + 0.5 * math.sin(t * 0.31))
            for f in (650, 900, 1300, 1700, 2200):
                ph = phase.get(f, 0.0)
                y += 0.012 * env * np.sin(2 * np.pi * (f + 40 * math.sin(t * 5 + f)) * n + ph)
            with self._tx_lock:
                tx_active = self._tx_samples > 0
            if tx_active:
                # zjedz kolejkę TX tak jak karta dźwiękowa i pokaż ją na widmie
                need = block * DEC
                buf = np.zeros(need, dtype=np.float32)
                i = 0
                with self._tx_lock:
                    while i < need and self._tx:
                        blk = self._tx[0]
                        k = min(need - i, len(blk))
                        buf[i:i + k] = blk[:k]
                        if k < len(blk):
                            self._tx[0] = blk[k:]
                        else:
                            self._tx.popleft()
                        i += k
                        self._tx_samples -= k
                y = buf[::DEC] * 0.5 + y * 0.1
            self._feed12(y)
            t += block / RATE_NET
            nxt += block / RATE_NET
            d = nxt - time.time()
            if d > 0:
                time.sleep(d)
            else:
                nxt = time.time()


def load_wav48(path):
    """Wczytaj WAV (8/16/24/32 bit, mono/stereo, dowolne fs) jako float32 48 kHz mono."""
    with wave.open(path, "rb") as w:
        ch, sw, fs, n = w.getnchannels(), w.getsampwidth(), w.getframerate(), w.getnframes()
        raw = w.readframes(n)
    if sw == 1:
        x = (np.frombuffer(raw, np.uint8).astype(np.float32) - 128) / 128
    elif sw == 2:
        x = np.frombuffer(raw, "<i2").astype(np.float32) / 32768
    elif sw == 3:
        b = np.frombuffer(raw, np.uint8).reshape(-1, 3)
        v = (b[:, 0].astype(np.int32) | (b[:, 1].astype(np.int32) << 8) | (b[:, 2].astype(np.int32) << 16))
        v = np.where(v & 0x800000, v - 0x1000000, v)
        x = v.astype(np.float32) / 8388608
    else:
        x = np.frombuffer(raw, "<i4").astype(np.float32) / 2147483648
    if ch > 1:
        x = x.reshape(-1, ch).mean(axis=1)
    if fs != RATE_DEV:
        m = int(len(x) * RATE_DEV / fs)
        x = np.interp(np.arange(m) * fs / RATE_DEV, np.arange(len(x)), x).astype(np.float32)
    return x.astype(np.float32)


def wav_duration(path):
    try:
        with wave.open(path, "rb") as w:
            return w.getnframes() / float(w.getframerate())
    except Exception:
        return 0.0
