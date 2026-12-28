package pl.czysty.trxremote

import android.annotation.SuppressLint
import android.media.AudioAttributes
import android.media.AudioFormat
import android.media.AudioRecord
import android.media.AudioTrack
import android.media.MediaRecorder
import java.util.concurrent.ArrayBlockingQueue
import java.util.concurrent.TimeUnit

/**
 * Głośność odsłuchu z podbiciem i ogranicznikiem. Gdy wzmocniony sygnał przekroczyłby zakres, wzmocnienie natychmiast
 * spada i wraca w ok. 0,25 s, więc silna stacja jest głośna, ale nie obcięta.
 */
class RxGain(rate: Int = 12000) {
    private val release = Math.exp(-1.0 / (0.25 * rate)).toFloat()
    private var env = 0f

    fun process(s: ShortArray, gain: Float) {
        if (gain <= 1f && env <= CEIL) {                 // bez podbicia nie ma czego ograniczać
            if (gain != 1f) for (i in s.indices) s[i] = (s[i] * gain).toInt().toShort()
            return
        }
        for (i in s.indices) {
            val x = s[i] * gain
            env = maxOf(kotlin.math.abs(x), env * release)
            s[i] = (if (env > CEIL) x * CEIL / env else x).toInt().coerceIn(-32768, 32767).toShort()
        }
    }

    companion object { const val CEIL = 30000f; const val MAX = 3f }
}

/** Odtwarzanie audio RX (PCM16 12 kHz) z buforem na wahania Wi-Fi. */
class RxPlayer {
    private val rate = 12000
    private val q = ArrayBlockingQueue<ShortArray>(64)
    @Volatile var enabled = false
    @Volatile var muted = false          // wyciszenie podczas nadawania (bez sprzężenia)
    @Volatile var held = false           // głos zabrała rozmowa albo inna aplikacja
    @Volatile var ducked = false         // chwilowo ciszej, np. pod komunikatem nawigacji
    @Volatile var volume = 1.0f          // 0..RxGain.MAX, tylko w telefonie
    private val rxGain = RxGain(rate)
    private var thread: Thread? = null
    @Volatile private var running = false

    fun start() {
        if (running) return
        running = true
        thread = Thread({ loop() }, "rx-audio").apply { start() }
    }

    fun stop() {
        running = false
        thread?.interrupt()
        thread = null
        q.clear()
    }

    fun push(buf: ByteArray, off: Int, len: Int) {
        if (!enabled) return
        val n = len / 2
        val s = ShortArray(n)
        var j = off
        for (i in 0 until n) {
            s[i] = ((buf[j].toInt() and 0xff) or (buf[j + 1].toInt() shl 8)).toShort()
            j += 2
        }
        if (!q.offer(s)) { q.clear(); q.offer(s) }     // za duże opóźnienie - zaczynamy od nowa
    }

    /** Ramka Opus (40 ms) dzielona na paczki po 20 ms, żeby bufor liczył czas tak samo jak przy PCM. */
    fun push(s: ShortArray) {
        if (!enabled) return
        var i = 0
        while (i < s.size) {
            val p = s.copyOfRange(i, minOf(i + 240, s.size))
            if (!q.offer(p)) { q.clear(); q.offer(p) }
            i += 240
        }
    }

    private fun loop() {
        val min = AudioTrack.getMinBufferSize(rate, AudioFormat.CHANNEL_OUT_MONO, AudioFormat.ENCODING_PCM_16BIT)
        val track = AudioTrack.Builder()
            .setAudioAttributes(AudioAttributes.Builder()
                .setUsage(AudioAttributes.USAGE_MEDIA)
                .setContentType(AudioAttributes.CONTENT_TYPE_SPEECH).build())
            .setAudioFormat(AudioFormat.Builder().setSampleRate(rate)
                .setEncoding(AudioFormat.ENCODING_PCM_16BIT)
                .setChannelMask(AudioFormat.CHANNEL_OUT_MONO).build())
            .setBufferSizeInBytes(maxOf(min * 2, rate / 2))   // ~250 ms
            .setTransferMode(AudioTrack.MODE_STREAM)
            .build()
        track.play()
        val silence = ShortArray(240)
        var primed = false
        try {
            while (running) {
                // jitter buffer: czekamy na ~3 pakiety (60 ms) zanim zaczniemy grać
                if (!primed) {
                    if (q.size < 3) { Thread.sleep(10); continue }
                    primed = true
                }
                val s = q.poll(100, TimeUnit.MILLISECONDS)
                if (s == null) { primed = false; continue }
                if (!enabled || muted || held) {
                    track.write(silence, 0, minOf(silence.size, s.size))
                    continue
                }
                rxGain.process(s, if (ducked) minOf(volume, 1f) * 0.25f else volume)
                track.write(s, 0, s.size)
            }
        } catch (_: InterruptedException) {
        } finally {
            try { track.stop(); track.release() } catch (_: Exception) {}
        }
    }
}

/** Mikrofon telefonu -> PCM16 12 kHz w paczkach po 40 ms. */
class MicSender(private val send: (ByteArray, Int) -> Unit) {
    @Volatile private var running = false
    private var thread: Thread? = null
    @Volatile var gain = 1.0f
    /** Szczyt poziomu 0..1 z ostatniej paczki. */
    var onLevel: (Float) -> Unit = {}

    @SuppressLint("MissingPermission")
    fun start(): Boolean {
        if (running) return true
        val rates = intArrayOf(48000, 24000, 12000, 16000, 44100)
        var rec: AudioRecord? = null
        var rate = 0
        for (r in rates) {
            val min = AudioRecord.getMinBufferSize(r, AudioFormat.CHANNEL_IN_MONO, AudioFormat.ENCODING_PCM_16BIT)
            if (min <= 0) continue
            try {
                val a = AudioRecord(MediaRecorder.AudioSource.MIC, r, AudioFormat.CHANNEL_IN_MONO,
                    AudioFormat.ENCODING_PCM_16BIT, maxOf(min, r / 5))
                if (a.state == AudioRecord.STATE_INITIALIZED) { rec = a; rate = r; break }
                a.release()
            } catch (_: Exception) {}
        }
        val ar = rec ?: return false
        running = true
        thread = Thread({ loop(ar, rate) }, "mic").apply { start() }
        return true
    }

    fun stop() {
        running = false
        thread?.join(300)
        thread = null
    }

    private fun loop(ar: AudioRecord, rate: Int) {
        val inN = rate / 25                       // 40 ms
        val inBuf = ShortArray(inN)
        val step = rate / 12000.0
        val outMax = 480 + 8
        val out = ByteArray(outMax * 2)
        var pos = 0.0
        ar.startRecording()
        try {
            while (running) {
                val n = ar.read(inBuf, 0, inN)
                if (n <= 0) continue
                var o = 0
                var pk = 0
                for (i in 0 until n) { val v = kotlin.math.abs(inBuf[i].toInt()); if (v > pk) pk = v }
                onLevel(pk / 32768f)
                // prosta decymacja z uśrednianiem (filtr dolnoprzepustowy "na skróty")
                while (pos < n && o < outMax) {
                    val i = pos.toInt()
                    val k = step.toInt().coerceAtLeast(1)
                    var acc = 0
                    var c = 0
                    for (m in 0 until k) { if (i + m < n) { acc += inBuf[i + m]; c++ } }
                    val v = ((acc / maxOf(c, 1)) * gain).toInt().coerceIn(-32768, 32767)
                    out[o * 2] = (v and 0xff).toByte()
                    out[o * 2 + 1] = ((v shr 8) and 0xff).toByte()
                    o++
                    pos += step
                }
                pos -= n
                if (o > 0) send(out, o * 2)
            }
        } finally {
            try { ar.stop(); ar.release() } catch (_: Exception) {}
        }
    }
}
