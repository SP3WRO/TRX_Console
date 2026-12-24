package pl.czysty.trxremote

import android.graphics.Bitmap
import kotlinx.coroutines.flow.MutableStateFlow

/** Bufor waterfalla (linie FFT 0-4 kHz z PC) + ostatnie widmo do wykresu. */
class WaterfallBuffer(val w: Int = 512, val h: Int = 220) {
    private val pixels = IntArray(w * h)
    val bitmap: Bitmap = Bitmap.createBitmap(w, h, Bitmap.Config.ARGB_8888)
    val spectrum = FloatArray(w)
    val tick = MutableStateFlow(0L)
    @Volatile var gain = 1.0f
    private val pal = buildPalette()
    private val lock = Any()

    /** Zakres widma RF [Hz]; null = widmo akustyczne 0-4 kHz. */
    @Volatile var rf: Pair<Double, Double>? = null

    fun pushRf(lo: Double, hi: Double, pts: ByteArray) {
        val out = ByteArray(pts.size) { (60 + (pts[it].toInt() and 0xff) * 0.76f).toInt().coerceAtMost(255).toByte() }
        draw(out)
        rf = lo to hi
    }

    fun push(line: ByteArray) {
        rf = null
        draw(line)
    }

    private fun draw(line: ByteArray) {
        val n = line.size
        if (n == 0) return
        synchronized(lock) {
            // przesuń w dół o jedną linię
            System.arraycopy(pixels, 0, pixels, w, w * (h - 1))
            for (x in 0 until w) {
                val i = (x * n) / w
                val raw = line[i].toInt() and 0xff
                spectrum[x] = spectrum[x] * 0.6f + raw * 0.4f
                var v = ((raw - 60 - 60 * (1 - gain)) * 2.2f * gain).toInt()
                v = v.coerceIn(0, 255)
                pixels[x] = pal[v]
            }
            bitmap.setPixels(pixels, 0, w, 0, 0, w, h)
        }
        tick.value = tick.value + 1
    }

    fun withBitmap(block: (Bitmap) -> Unit) = synchronized(lock) { block(bitmap) }

    private fun buildPalette(): IntArray {
        // "TYPE 1": granat -> niebieski -> cyjan -> żółty -> czerwony -> biały (jak scope w radiu)
        val stops = arrayOf(
            floatArrayOf(0f, 0f, 0f, 30f), floatArrayOf(.18f, 0f, 10f, 90f), floatArrayOf(.38f, 0f, 70f, 200f),
            floatArrayOf(.55f, 0f, 190f, 255f), floatArrayOf(.7f, 255f, 240f, 0f), floatArrayOf(.85f, 255f, 70f, 0f),
            floatArrayOf(1f, 255f, 255f, 255f),
        )
        return IntArray(256) { i ->
            val x = i / 255f
            var k = 0
            while (k < stops.size - 2 && x > stops[k + 1][0]) k++
            val a = stops[k]; val b = stops[k + 1]
            val f = ((x - a[0]) / (b[0] - a[0])).coerceIn(0f, 1f)
            val r = (a[1] + (b[1] - a[1]) * f).toInt()
            val g = (a[2] + (b[2] - a[2]) * f).toInt()
            val bl = (a[3] + (b[3] - a[3]) * f).toInt()
            (0xff shl 24) or (r shl 16) or (g shl 8) or bl
        }
    }
}
