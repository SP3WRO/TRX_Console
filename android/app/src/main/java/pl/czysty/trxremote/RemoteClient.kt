package pl.czysty.trxremote

import android.os.Handler
import android.os.Looper
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.StateFlow
import okhttp3.OkHttpClient
import okhttp3.Request
import okhttp3.Response
import okhttp3.WebSocket
import okhttp3.WebSocketListener
import okio.ByteString
import okio.ByteString.Companion.toByteString
import org.json.JSONArray
import org.json.JSONObject
import java.util.concurrent.TimeUnit

/** Pasmo z profilu radia przysłanego przez TRX Console. */
data class Band(val name: String, val lo: Long, val hi: Long)

data class Profile(
    val model: String, val name: String, val modes: List<String>, val bands: List<Band>,
    val caps: JSONObject, val maxPower: Int, val minPower: Int,
    val offline: Boolean = false, val protocol: String = "new", val dcs: Boolean = false,
    val channels: List<String> = emptyList(), val limits: List<String> = emptyList(),
    val vendor: String = "Yaesu", val fmin: Long = 30_000, val fmax: Long = 470_000_000,
) {
    val ik get() = vendor == "Icom" || vendor == "Kenwood"
    /** Funkcja znana tylko nowszemu TRX Console: brak klucza = nie ma. */
    fun capNew(k: String) = caps.has(k) && cap(k)
    /** Zakres suwaka podany przez PC (caps.lvl) albo domyślny. */
    fun level(k: String, lo: Float, hi: Float): Pair<Float, Float> {
        // Yaesu podaje samą górną granicę (np. squelch FTDX1200 0–255)
        val a = caps.optJSONObject("lvl")?.optJSONArray(k)
            ?: return lo to capInt((if (k == "nr_level") "nr" else k) + "_max", hi.toInt()).toFloat()
        return a.optDouble(0).toFloat() to a.optDouble(1).toFloat()
    }
    /** Czy radio ma funkcję. Brak klucza (starszy TRX Console) = tak. Pusta lista = nie. */
    fun cap(k: String): Boolean {
        if (!caps.has(k)) return true
        return when (val v = caps.opt(k)) {
            is Boolean -> v
            is JSONArray -> v.length() > 0
            is Number -> v.toDouble() != 0.0
            null, JSONObject.NULL -> false
            else -> true
        }
    }
    fun capInt(k: String, def: Int) = caps.optInt(k, def).takeIf { it > 0 } ?: def
}

/** Profil zastępczy, gdy PC nie przysłał żadnego (stary TRX Console bez radia). */
val OFFLINE_PROFILE get() = Profile("", tr("Radio niepołączone", "Radio not connected"), emptyList(), emptyList(), JSONObject(), 100, 5, offline = true)

data class Spot(val utc: String, val khz: Double, val call: String, val comment: String, val de: String)
data class VoiceSlot(val slot: Int, val exists: Boolean, val seconds: Double, val name: String)
data class MemCh(val ch: String, val name: String, val freq: Long, val mode: String, val shift: Int, val toneMode: Int, val ctcss: Double?)

enum class Link { DISCONNECTED, CONNECTING, CONNECTED, AUTH_FAILED }

/**
 * Połączenie WebSocket z TRX Console na PC.
 * Tekst = JSON (stan, polecenia), binarnie: 0x01 PCM16 12 kHz (audio RX), 0x02 linia FFT (waterfall), 0x03 widmo RF,
 * 0x04 audio RX w Opus; od telefonu mikrofon przy PTT: 0x10 PCM16 12 kHz albo 0x11 Opus.
 */
class RemoteClient(
    private val onPcm: (ByteArray, Int, Int) -> Unit,
    private val onFft: (ByteArray) -> Unit,
    private val onOpus: (ShortArray) -> Unit = {},
    private val onRf: (Double, Double, ByteArray) -> Unit = { _, _, _ -> },
) {
    private val http = OkHttpClient.Builder()
        .pingInterval(5, TimeUnit.SECONDS)
        .connectTimeout(4, TimeUnit.SECONDS)
        .readTimeout(0, TimeUnit.MILLISECONDS)
        .build()
    private var ws: WebSocket? = null
    private val main = Handler(Looper.getMainLooper())

    val state = MutableStateFlow<Map<String, Any?>>(emptyMap())
    val profile = MutableStateFlow<Profile?>(null)
    val spots = MutableStateFlow<List<Spot>>(emptyList())
    val voice = MutableStateFlow<List<VoiceSlot>>(emptyList())
    val link = MutableStateFlow(Link.DISCONNECTED)
    val message = MutableStateFlow<String?>(null)
    val memories = MutableStateFlow<List<MemCh>>(emptyList())
    val toolBusy = MutableStateFlow<String?>(null)
    private var rid = 0
    private var rx = OpusRx()
    @Volatile private var micOpus = false
    private val tx = OpusTx { b, n -> sendBin(0x11, b, n) }
    private val toolCallbacks = HashMap<Int, (Any?, String?) -> Unit>()

    /** Operacja narzędzi radia (odpowiedź przychodzi asynchronicznie). */
    fun tool(op: String, vararg kv: Pair<String, Any?>, cb: ((Any?, String?) -> Unit)? = null) {
        val id = ++rid
        if (cb != null) synchronized(toolCallbacks) { toolCallbacks[id] = cb }
        val o = JSONObject().put("t", "tool").put("op", op).put("rid", id)
        for ((k, v) in kv) o.put(k, v)
        sendJson(o)
    }

    fun readMemories() {
        toolBusy.value = tr("Odczyt pamięci…", "Reading memories…")
        tool("mem_read", "tones" to true) { data, err ->
            toolBusy.value = null
            if (err != null) { message.value = err; return@tool }
            val a = data as? JSONArray ?: return@tool
            memories.value = (0 until a.length()).map { i ->
                val r = a.getJSONObject(i)
                MemCh(r.optString("ch"), r.optString("name"), r.optLong("freq"), r.optString("mode"),
                    r.optInt("shift"), r.optInt("tone_mode"), if (r.has("ctcss")) r.optDouble("ctcss") else null)
            }
        }
    }

    var host = ""; private set
    var port = 7800; private set
    private var pin = ""
    private var wantAudio = true
    private var shouldRun = false
    private var gen = 0
    @Volatile var myId = ""; private set

    /** PC nie uważa już tego telefonu za nadającego (zerwane łącze, odmowa, przejęcie PTT). Wołane w wątku UI. */
    var onPttLost: ((String?) -> Unit)? = null
    private fun pttLost(why: String?) { main.post { onPttLost?.invoke(why) } }

    /** Po zerwaniu połączenia odpowiedzi już nie przyjdą – zwolnij czekające przyciski. */
    private fun failPending() {
        val cbs = synchronized(toolCallbacks) { toolCallbacks.values.toList().also { toolCallbacks.clear() } }
        toolBusy.value = null
        cbs.forEach { cb -> main.post { cb(null, tr("Przerwane połączenie z PC", "The connection to the PC was interrupted")) } }
    }

    fun connect(host: String, port: Int, pin: String, audio: Boolean) {
        this.host = host; this.port = port; this.pin = pin; this.wantAudio = audio
        shouldRun = true
        open()
    }

    private fun open() {
        val myGen = ++gen
        ws?.cancel()
        link.value = Link.CONNECTING
        val req = Request.Builder().url("ws://$host:$port/ws").build()
        ws = http.newWebSocket(req, object : WebSocketListener() {
            override fun onOpen(webSocket: WebSocket, response: Response) {
                rx = OpusRx(); micOpus = false
                val hello = JSONObject()
                    .put("t", "hello").put("pin", pin).put("kind", "android").put("lang", Lang.code)
                    .put("name", android.os.Build.MODEL ?: "Android")
                    .put("audio", wantAudio).put("fft", true).put("codecs", JSONArray().put("opus"))
                webSocket.send(hello.toString())
            }

            override fun onMessage(webSocket: WebSocket, text: String) {
                if (myGen == gen) handleJson(text)
            }

            override fun onMessage(webSocket: WebSocket, bytes: ByteString) {
                if (myGen != gen || bytes.size < 2) return
                val arr = bytes.toByteArray()
                when (arr[0].toInt()) {
                    1 -> onPcm(arr, 1, arr.size - 1)
                    4 -> rx.decode(arr, 1, arr.size - 1)?.let(onOpus)
                    2 -> onFft(arr.copyOfRange(1, arr.size))
                    3 -> if (arr.size > 30) {        // widmo RF z radia (Icom): od, do [Hz], punkty 0-255
                        val bb = java.nio.ByteBuffer.wrap(arr).order(java.nio.ByteOrder.LITTLE_ENDIAN)
                        onRf(bb.getDouble(1), bb.getDouble(9), arr.copyOfRange(17, arr.size))
                    }
                }
            }

            override fun onClosing(webSocket: WebSocket, code: Int, reason: String) {
                webSocket.close(1000, null)
            }

            override fun onClosed(webSocket: WebSocket, code: Int, reason: String) = dropped(myGen)

            override fun onFailure(webSocket: WebSocket, t: Throwable, response: Response?) {
                if (myGen == gen && link.value == Link.CONNECTING && state.value.isEmpty()) {
                    message.value = tr("Brak połączenia z $host:$port – ${t.message ?: tr("błąd", "error")}", "No connection to $host:$port – ${t.message ?: tr("błąd", "error")}")
                }
                dropped(myGen)
            }
        })
    }

    private fun dropped(myGen: Int) {
        if (myGen != gen) return
        if (link.value == Link.AUTH_FAILED) return
        link.value = Link.DISCONNECTED
        failPending()
        pttLost(tr("Utracono łączność z PC – nadawanie zakończone", "Connection to the PC lost – transmission ended"))
        if (shouldRun) main.postDelayed({ if (shouldRun && myGen == gen) open() }, 2000)
    }

    fun disconnect() {
        shouldRun = false
        gen++
        ws?.close(1000, "bye")
        ws = null
        failPending()
        link.value = Link.DISCONNECTED
        state.value = emptyMap()
    }

    fun setAudio(on: Boolean) {
        wantAudio = on
        sendJson(JSONObject().put("t", "sub").put("audio", on))
    }

    fun setFft(on: Boolean) = sendJson(JSONObject().put("t", "sub").put("fft", on))

    // ------------------------------------------------------------ odbiór
    private fun handleJson(text: String) {
        val m = try { JSONObject(text) } catch (e: Exception) { return }
        when (m.optString("t")) {
            "welcome" -> {
                link.value = Link.CONNECTED
                message.value = null
                myId = m.optString("id")
                micOpus = m.optJSONArray("codecs")?.let { a -> (0 until a.length()).any { a.optString(it) == "opus" } } ?: false
                state.value = toMap(m.optJSONObject("state"))
                profile.value = parseProfile(m.optJSONObject("profile")) ?: OFFLINE_PROFILE
                spots.value = parseSpots(m.optJSONArray("spots"))
                voice.value = parseVoice(m.optJSONArray("voice"))
            }
            "state" -> {
                val d = toMap(m.optJSONObject("s"))
                state.value = state.value + d
                (d["ptt_source"] as? String)?.let { if (it != "ws:$myId") pttLost(if (it.isEmpty()) "" else tr("Nadaje już ktoś inny", "Someone else is already transmitting")) }
                (d["error"] as? String)?.takeIf { it.isNotEmpty() }?.let { message.value = it }
                (d["cq_error"] as? String)?.takeIf { it.isNotEmpty() }?.let { message.value = it }
            }
            "profile" -> profile.value = parseProfile(m.optJSONObject("profile"))
            "spot" -> m.optJSONObject("spot")?.let { s ->
                spots.value = (listOf(parseSpot(s)) + spots.value).take(80)
            }
            "voice" -> voice.value = parseVoice(m.optJSONArray("voice"))
            "ptt_refused" -> { message.value = m.optString("msg"); pttLost(null) }
            "error" -> message.value = m.optString("msg")
            "tool" -> {
                val cb = synchronized(toolCallbacks) { toolCallbacks.remove(m.optInt("rid")) }
                val err = if (m.isNull("error")) null else m.optString("error")
                val data = if (m.isNull("data")) null else m.opt("data")
                if (cb != null) main.post { cb(data, err) } else if (err != null) message.value = err
            }
            "progress" -> toolBusy.value = "${m.optString("label")}: ${m.optInt("i")}/${m.optInt("n")}"
            "auth_failed" -> {
                link.value = Link.AUTH_FAILED
                shouldRun = false
                message.value = m.optString("msg")
            }
        }
    }

    private fun toMap(o: JSONObject?): Map<String, Any?> {
        if (o == null) return emptyMap()
        val out = HashMap<String, Any?>()
        for (k in o.keys()) {
            val v = o.opt(k)
            out[k] = if (v == JSONObject.NULL) null else v
        }
        return out
    }

    private fun parseProfile(o: JSONObject?): Profile? {
        if (o == null) return null
        val modes = o.optJSONArray("modes")?.let { a -> (0 until a.length()).map { a.getString(it) } } ?: emptyList()
        val bands = o.optJSONArray("bands")?.let { a ->
            (0 until a.length()).map { i ->
                val b = a.getJSONObject(i); Band(b.getString("name"), b.getLong("lo"), b.getLong("hi"))
            }
        } ?: emptyList()
        fun strs(k: String) = o.optJSONArray(k)?.let { a -> (0 until a.length()).map { a.optString(it) } } ?: emptyList()
        return Profile(o.optString("model"), o.optString("name"), modes, bands,
            o.optJSONObject("caps") ?: JSONObject(), o.optInt("max_power", 100), o.optInt("min_power", 5),
            o.optBoolean("offline", false), o.optString("protocol", "new"), o.optBoolean("dcs", false),
            strs("channels"), strs("limits"), o.optString("vendor", "Yaesu"), o.optLong("fmin", 30_000), o.optLong("fmax", 470_000_000))
    }

    private fun parseSpot(s: JSONObject) = Spot(s.optString("utc"), s.optDouble("khz"), s.optString("call"),
        s.optString("comment"), s.optString("de"))

    private fun parseSpots(a: JSONArray?) = a?.let { (0 until it.length()).map { i -> parseSpot(it.getJSONObject(i)) } } ?: emptyList()

    private fun parseVoice(a: JSONArray?) = a?.let {
        (0 until it.length()).map { i ->
            val v = it.getJSONObject(i)
            VoiceSlot(v.optInt("slot"), v.optBoolean("exists"), v.optDouble("seconds"), v.optString("name"))
        }
    } ?: emptyList()

    // ------------------------------------------------------------ wysyłanie
    fun sendJson(o: JSONObject) { ws?.send(o.toString()) }

    fun cmd(c: String, vararg kv: Pair<String, Any?>) {
        val o = JSONObject().put("t", "cmd").put("c", c)
        for ((k, v) in kv) o.put(k, v)
        sendJson(o)
    }

    fun sendMic(pcm16: ByteArray, len: Int) {
        // słabe Wi-Fi: zaległy dźwięk nie może opóźniać polecenia „puść PTT” (12 kB = pół sekundy mowy)
        if ((ws?.queueSize() ?: 0L) > if (micOpus) 1_500L else 12_000L) return
        if (micOpus) tx.feed(pcm16, len) else sendBin(0x10, pcm16, len)
    }

    private fun sendBin(type: Int, b: ByteArray, len: Int) {
        val pkt = ByteArray(len + 1)
        pkt[0] = type.toByte()
        System.arraycopy(b, 0, pkt, 1, len)
        ws?.send(pkt.toByteString())
    }

    fun micReset() = tx.reset()

    // pomocnicze odczyty stanu
    fun long(k: String): Long = (state.value[k] as? Number)?.toLong() ?: 0L
    fun int(k: String): Int = (state.value[k] as? Number)?.toInt() ?: 0
    fun bool(k: String): Boolean = state.value[k] == true
    fun str(k: String): String = state.value[k] as? String ?: ""
}

/** Odpowiednik: StateFlow tylko do odczytu. */
fun <T> MutableStateFlow<T>.ro(): StateFlow<T> = this
