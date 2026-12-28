package pl.czysty.trxremote

import io.github.jaredmdobson.concentus.OpusApplication
import io.github.jaredmdobson.concentus.OpusDecoder
import io.github.jaredmdobson.concentus.OpusEncoder

/** Opus 12 kHz mono (biblioteka Concentus, czysta Java): ok. 25 kb/s zamiast 192 kb/s. */
object Opus {
    const val RATE = 12000
    const val FRAME = 480          // 40 ms
}

class OpusRx {
    private val dec = OpusDecoder(Opus.RATE, 1)
    private val pcm = ShortArray(1440)

    /** Rozpakowana ramka albo null, gdy uszkodzona. */
    fun decode(b: ByteArray, off: Int, len: Int): ShortArray? = try {
        val n = dec.decode(b, off, len, pcm, 0, pcm.size, false)
        if (n > 0) pcm.copyOf(n) else null
    } catch (_: Exception) { null }
}

/** Mikrofon: PCM16 w dowolnych porcjach -> ramki 40 ms. */
class OpusTx(private val send: (ByteArray, Int) -> Unit) {
    private val enc = OpusEncoder(Opus.RATE, 1, OpusApplication.OPUS_APPLICATION_AUDIO).apply { bitrate = 24000; complexity = 3 }
    private val buf = ShortArray(Opus.FRAME)
    private var n = 0
    private val out = ByteArray(1500)

    fun reset() { n = 0 }

    fun feed(pcm16: ByteArray, len: Int) {
        for (i in 0 until len / 2) {
            buf[n++] = ((pcm16[i * 2].toInt() and 0xff) or (pcm16[i * 2 + 1].toInt() shl 8)).toShort()
            if (n == buf.size) {
                n = 0
                val k = try { enc.encode(buf, 0, buf.size, out, 0, out.size) } catch (_: Exception) { 0 }
                if (k > 0) send(out, k)
            }
        }
    }
}
