package pl.czysty.trxremote

import android.Manifest
import android.content.Context
import android.content.pm.PackageManager
import android.media.AudioAttributes
import android.media.AudioFocusRequest
import android.media.AudioManager
import android.os.Build
import android.os.Bundle
import android.os.Handler
import android.os.Looper
import android.os.SystemClock
import android.view.WindowManager
import androidx.activity.ComponentActivity
import androidx.activity.compose.setContent
import androidx.activity.result.contract.ActivityResultContracts
import androidx.core.content.ContextCompat
import kotlinx.coroutines.flow.MutableStateFlow

class MainActivity : ComponentActivity() {
    lateinit var wf: WaterfallBuffer
    lateinit var player: RxPlayer
    lateinit var client: RemoteClient
    lateinit var mic: MicSender
    private val main = Handler(Looper.getMainLooper())

    val pttOn = MutableStateFlow(false)
    val pttLatched = MutableStateFlow(false)
    val audioOn = MutableStateFlow(true)
    val rxVolume = MutableStateFlow(100)          // głośność odsłuchu w telefonie, %
    val txAllowed = MutableStateFlow(false)
    val stepFlow = MutableStateFlow(1000L)
    val micLevel = MutableStateFlow(0f)
    val background = MutableStateFlow(false)
    private var pttAt = 0L

    private var tuneTarget = 0L
    private var tuneScheduled = false

    /** Strojenie przeciąganiem: wysyłamy najwyżej co 60 ms ostatnią wartość. */
    fun tuneTo(hz: Long) {
        tuneTarget = hz
        if (tuneScheduled) return
        tuneScheduled = true
        main.postDelayed({
            tuneScheduled = false
            client.cmd("freq", "vfo" to "A", "hz" to tuneTarget)
        }, 60)
    }

    private val prefs by lazy { getSharedPreferences("trx", Context.MODE_PRIVATE) }
    private val micPerm = registerForActivityResult(ActivityResultContracts.RequestPermission()) { ok ->
        // palec dawno puścił przycisk, więc zgoda nie może sama włączyć nadajnika
        client.message.value = if (ok) tr("Mikrofon gotowy – naciśnij PTT jeszcze raz.", "Microphone ready – press PTT again.") else tr("Bez zgody na mikrofon telefon nie może nadawać.", "Without microphone permission the phone cannot transmit.")
    }

    private val keepAlive = object : Runnable {
        override fun run() {
            if (pttOn.value) {
                client.cmd("ptt_keepalive")
                main.postDelayed(this, 400)
            }
        }
    }

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        Lang.load(this)
        wf = WaterfallBuffer()
        player = RxPlayer()
        client = RemoteClient(onPcm = { b, o, l -> player.push(b, o, l) }, onFft = { if (client.state.value["rf_scope"] != true) wf.push(it) },
            onOpus = { player.push(it) },
            onRf = { lo, hi, pts -> if (client.state.value["rf_scope"] == true) wf.pushRf(lo, hi, pts) })
        mic = MicSender { b, n -> client.sendMic(b, n) }
        mic.onLevel = { micLevel.value = it }
        client.onPttLost = { why ->
            // "" = PC zgłosił puszczenie; tuż po naciśnięciu może to być jeszcze poprzedni stan
            if (pttOn.value && !(why == "" && SystemClock.elapsedRealtime() - pttAt < 700)) {
                pttUp()
                if (!why.isNullOrEmpty()) client.message.value = why
            }
        }
        background.value = prefs.getBoolean("background", false)
        audioOn.value = prefs.getBoolean("audio", true)
        stepFlow.value = prefs.getLong("step", 1000L)
        txAllowed.value = prefs.getBoolean("tx_allowed", false)
        player.enabled = audioOn.value
        setRxVolume(prefs.getInt("rx_volume", 100))
        player.start()
        setContent { TrxApp(this) }
    }

    // ------------------------------------------------------------ połączenie
    fun savedHost() = prefs.getString("host", "") ?: ""
    fun savedPort() = prefs.getInt("port", 7800)
    fun savedPin() = prefs.getString("pin", "") ?: ""

    fun connect(host: String, port: Int, pin: String) {
        prefs.edit().putString("host", host).putInt("port", port).putString("pin", pin).apply()
        client.connect(host.trim(), port, pin.trim(), audioOn.value)
        wanted = true
        takeFocus()
        syncService()
        window.addFlags(WindowManager.LayoutParams.FLAG_KEEP_SCREEN_ON)
    }

    private val notifPerm = registerForActivityResult(ActivityResultContracts.RequestPermission()) { syncService() }

    /** Odsłuch przy zgaszonym ekranie: usługa działa, gdy jesteśmy połączeni i odsłuch jest włączony. */
    fun setBackground(on: Boolean) {
        background.value = on
        prefs.edit().putBoolean("background", on).apply()
        if (on && Build.VERSION.SDK_INT >= 33 &&
            ContextCompat.checkSelfPermission(this, Manifest.permission.POST_NOTIFICATIONS) != PackageManager.PERMISSION_GRANTED)
            notifPerm.launch(Manifest.permission.POST_NOTIFICATIONS)
        syncService()
    }

    // ------------------------------------------------------------ rozmowa telefoniczna i inne aplikacje z dźwiękiem
    private val audioMgr by lazy { getSystemService(Context.AUDIO_SERVICE) as AudioManager }
    /** Dźwięk zabrała rozmowa lub inna aplikacja: odsłuch cichnie, nadajnik jest puszczony i zablokowany. */
    val held = MutableStateFlow(false)
    private var focusLost = false       // zabrany na stałe (np. odtwarzacz muzyki): system sam go nie odda
    private val focusReq by lazy {
        AudioFocusRequest.Builder(AudioManager.AUDIOFOCUS_GAIN)
            .setAudioAttributes(AudioAttributes.Builder().setUsage(AudioAttributes.USAGE_MEDIA)
                .setContentType(AudioAttributes.CONTENT_TYPE_SPEECH).build())
            .setOnAudioFocusChangeListener({ onFocus(it) }, main).build()
    }

    fun onFocus(change: Int) {
        when (change) {
            AudioManager.AUDIOFOCUS_GAIN -> { focusLost = false; player.ducked = false; setHeld(false) }
            AudioManager.AUDIOFOCUS_LOSS_TRANSIENT_CAN_DUCK -> player.ducked = true
            AudioManager.AUDIOFOCUS_LOSS, AudioManager.AUDIOFOCUS_LOSS_TRANSIENT -> {
                focusLost = change == AudioManager.AUDIOFOCUS_LOSS
                pttUp()
                setHeld(true)
            }
        }
    }

    private fun setHeld(on: Boolean) {
        held.value = on
        player.held = on
    }

    fun takeFocus() {
        if (!wanted || !audioOn.value) return
        val ok = audioMgr.requestAudioFocus(focusReq) == AudioManager.AUDIOFOCUS_REQUEST_GRANTED
        focusLost = !ok
        player.ducked = false
        setHeld(!ok)                    // odmowa = trwa rozmowa
    }

    private fun dropFocus() {
        audioMgr.abandonAudioFocusRequest(focusReq)
        focusLost = false
        player.ducked = false
        setHeld(false)
    }

    private fun inCall() = audioMgr.mode == AudioManager.MODE_IN_CALL || audioMgr.mode == AudioManager.MODE_IN_COMMUNICATION ||
        audioMgr.mode == AudioManager.MODE_RINGTONE

    override fun onResume() { super.onResume(); if (focusLost) takeFocus() }      // powrót do aplikacji oddaje jej głos

    private var wanted = false
    /** Głośność odsłuchu tylko w tym telefonie: radio, PC i WSJT-X zostają bez zmian. */
    fun setRxVolume(percent: Int, save: Boolean = false) {
        val v = percent.coerceIn(0, (RxGain.MAX * 100).toInt())
        rxVolume.value = v
        player.volume = v / 100f
        if (save) prefs.edit().putInt("rx_volume", v).apply()
    }

    private fun syncService() = ListenService.set(this, wanted && background.value && audioOn.value)

    override fun onStart() { super.onStart(); if (wanted) client.setFft(true) }
    override fun onStop() { super.onStop(); if (wanted) client.setFft(false) }   // widmo niepotrzebne, gdy nic nie widać

    fun disconnect() {
        wanted = false
        dropFocus()
        syncService()
        pttUp()
        client.disconnect()
        window.clearFlags(WindowManager.LayoutParams.FLAG_KEEP_SCREEN_ON)
    }

    fun setAudio(on: Boolean) {
        audioOn.value = on
        player.enabled = on
        client.setAudio(on)
        if (on) takeFocus() else dropFocus()
        prefs.edit().putBoolean("audio", on).apply()
        syncService()
    }

    fun allowTx() {
        txAllowed.value = true
        prefs.edit().putBoolean("tx_allowed", true).apply()
    }

    // ------------------------------------------------------------ PTT
    fun pttDown(latched: Boolean = false) {
        if (pttOn.value) return
        if (inCall()) { client.message.value = tr("Trwa rozmowa telefoniczna – nadawanie zablokowane", "A phone call is in progress – transmitting is blocked"); return }
        client.micReset()
        if (ContextCompat.checkSelfPermission(this, Manifest.permission.RECORD_AUDIO) != PackageManager.PERMISSION_GRANTED) {
            micPerm.launch(Manifest.permission.RECORD_AUDIO)
            return
        }
        pttAt = SystemClock.elapsedRealtime()
        pttOn.value = true
        pttLatched.value = latched
        player.muted = true
        client.cmd("ptt", "on" to true)
        if (!mic.start()) client.message.value = tr("Nie udało się uruchomić mikrofonu telefonu", "Could not start the phone microphone")
        main.removeCallbacks(keepAlive)
        main.postDelayed(keepAlive, 400)
    }

    fun pttUp() {
        if (!pttOn.value) return
        pttOn.value = false
        pttLatched.value = false
        main.removeCallbacks(keepAlive)
        mic.stop()
        micLevel.value = 0f
        client.cmd("ptt", "on" to false)
        main.postDelayed({ if (!pttOn.value) player.muted = false }, 250)
    }

    override fun onPause() {
        super.onPause()
        // bezpieczeństwo: aplikacja w tle nigdy nie trzyma nadajnika
        pttUp()
    }

    override fun onDestroy() {
        pttUp()
        wanted = false
        dropFocus()
        syncService()
        client.disconnect()
        player.stop()
        super.onDestroy()
    }
}
