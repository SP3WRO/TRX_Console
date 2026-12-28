@file:OptIn(ExperimentalLayoutApi::class)

package pl.czysty.trxremote

import androidx.compose.foundation.Canvas
import androidx.compose.foundation.background
import androidx.compose.foundation.border
import androidx.compose.foundation.clickable
import androidx.compose.foundation.gestures.detectHorizontalDragGestures
import androidx.compose.foundation.gestures.detectTapGestures
import androidx.compose.foundation.horizontalScroll
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.verticalScroll
import androidx.compose.foundation.layout.*
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.text.KeyboardOptions
import androidx.compose.material3.*
import androidx.compose.runtime.*
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.draw.drawBehind
import androidx.compose.ui.geometry.Offset
import androidx.compose.ui.geometry.Size
import androidx.compose.ui.graphics.Brush
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.Path
import androidx.compose.ui.graphics.PathEffect
import androidx.compose.ui.graphics.asImageBitmap
import androidx.compose.ui.graphics.drawscope.Stroke
import androidx.compose.ui.input.pointer.pointerInput
import androidx.compose.ui.layout.layout
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.platform.LocalDensity
import androidx.compose.ui.text.SpanStyle
import androidx.compose.ui.text.TextStyle
import androidx.compose.ui.text.buildAnnotatedString
import androidx.compose.ui.text.font.FontFamily
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.input.KeyboardType
import androidx.compose.ui.text.style.TextAlign
import androidx.compose.ui.text.withStyle
import androidx.compose.ui.unit.IntOffset
import androidx.compose.ui.unit.IntSize
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.delay
import kotlinx.coroutines.launch
import kotlinx.coroutines.withContext
import org.json.JSONArray
import kotlin.math.abs
import kotlin.math.roundToInt

// ---------------------------------------------------------------- kolory "ekranu radia"
object C {
    val body = Color(0xFF1B1D20)
    val metal1 = Color(0xFF2B2E32)
    val metal2 = Color(0xFF1C1E21)
    val screen = Color.Black
    val line = Color(0xFF1D2530)
    val cyan = Color(0xFF29B6FF)
    val cyan2 = Color(0xFF7FD3FF)
    val blueTop = Color(0xFF2A7FE0)
    val blueBot = Color(0xFF0F4EA8)
    val white = Color(0xFFF2F5F8)
    val grey = Color(0xFF9AA3AD)
    val dim = Color(0xFF4C5966)
    val orange = Color(0xFFFF8C1A)
    val yellow = Color(0xFFFFE14D)
    val green = Color(0xFF35E06B)
    val red = Color(0xFFFF3030)
}

private val Digits = FontFamily.SansSerif

// ================================================================ wejście
@Composable
fun TrxApp(a: MainActivity) {
    val link by a.client.link.collectAsState()
    val profile by a.client.profile.collectAsState()
    val msg by a.client.message.collectAsState()
    var showRadio by remember { mutableStateOf(false) }

    MaterialTheme(colorScheme = darkColorScheme(primary = C.cyan, background = C.body, surface = C.metal1)) {
        Surface(Modifier.fillMaxSize(), color = C.body) {
            if (showRadio && profile != null && link != Link.AUTH_FAILED) {
                RadioScreen(a, onLeave = { a.disconnect(); showRadio = false })
            } else {
                ConnectScreen(a, link, onConnected = { showRadio = true })
                LaunchedEffect(link, profile) { if (link == Link.CONNECTED && profile != null) showRadio = true }
            }
            msg?.let { m ->
                LaunchedEffect(m) { delay(4500); if (a.client.message.value == m) a.client.message.value = null }
                Box(Modifier.fillMaxSize().padding(12.dp), contentAlignment = Alignment.TopCenter) {
                    Text(m, color = Color.White, fontSize = 14.sp,
                        modifier = Modifier.clip(RoundedCornerShape(6.dp)).background(Color(0xEE3A1010))
                            .border(1.dp, C.red, RoundedCornerShape(6.dp)).padding(horizontal = 14.dp, vertical = 9.dp)
                            .clickable { a.client.message.value = null })
                }
            }
        }
    }
}

// ================================================================ ekran połączenia
@Composable
fun ConnectScreen(a: MainActivity, link: Link, onConnected: () -> Unit) {
    var host by remember { mutableStateOf(a.savedHost()) }
    var port by remember { mutableStateOf(a.savedPort().toString()) }
    var pin by remember { mutableStateOf(a.savedPin()) }
    var found by remember { mutableStateOf<List<Found>>(emptyList()) }
    var scanning by remember { mutableStateOf(false) }
    var about by remember { mutableStateOf(false) }
    val audio by a.audioOn.collectAsState()
    val scope = rememberCoroutineScope()
    val ctx = LocalContext.current

    fun scan() {
        scanning = true
        scope.launch {
            val r = withContext(Dispatchers.IO) { Discovery.scan(ctx) }
            found = r; scanning = false
            if (r.size == 1 && host.isBlank()) { host = r[0].host; port = r[0].port.toString() }
        }
    }
    LaunchedEffect(Unit) { scan() }

    Column(Modifier.fillMaxSize().background(Brush.verticalGradient(listOf(Color(0xFF2A2D31), C.body)))
        .systemBarsPadding().verticalScroll(rememberScrollState()).padding(20.dp), verticalArrangement = Arrangement.spacedBy(12.dp)) {
        Row(verticalAlignment = Alignment.Bottom) {
            Text("TRX", color = C.white, fontSize = 34.sp, fontWeight = FontWeight.ExtraBold, fontFamily = Digits)
            Spacer(Modifier.width(8.dp))
            Text("REMOTE", color = C.cyan, fontSize = 14.sp, fontWeight = FontWeight.Bold, letterSpacing = 4.sp,
                modifier = Modifier.padding(bottom = 6.dp))
            Spacer(Modifier.width(8.dp))
            Text("by SP3WRO", color = C.grey, fontSize = 12.sp, modifier = Modifier.padding(bottom = 6.dp))
            Spacer(Modifier.weight(1f))
            RigButton(if (Lang.en) "PL" else "EN") { Lang.set(ctx, !Lang.en) }
        }
        Text(tr("Zdalny panel radia przez TRX Console na PC albo serwer Linux (ta sama sieć Wi-Fi).", "Remote radio panel through TRX Console or a Linux server (the same Wi-Fi network)."), color = C.grey, fontSize = 13.sp)

        Panel {
            Row(verticalAlignment = Alignment.CenterVertically) {
                Label(tr("STACJE W SIECI", "STATIONS IN THE NETWORK")); Spacer(Modifier.weight(1f))
                RigButton(if (scanning) tr("SZUKAM…", "SEARCHING…") else tr("SZUKAJ", "SEARCH"), enabled = !scanning) { scan() }
            }
            if (found.isEmpty() && !scanning) Text(tr("Nie znaleziono. Na PC: Ustawienia → Zdalny dostęp → włącz i kliknij „Zezwól w Zaporze Windows”. Telefon musi być w tej samej sieci Wi-Fi.", "Nothing found. On the PC: Settings → Remote access → turn it on and click “Allow in Windows Firewall”. The phone must be in the same Wi-Fi network."),
                color = C.grey, fontSize = 12.sp, modifier = Modifier.padding(top = 6.dp))
            found.forEach { f ->
                Row(Modifier.fillMaxWidth().padding(top = 6.dp).clip(RoundedCornerShape(4.dp))
                    .background(if (host == f.host) Color(0xFF0B2D55) else Color(0xFF05080C))
                    .border(1.dp, if (host == f.host) C.cyan else C.line, RoundedCornerShape(4.dp))
                    .clickable { host = f.host; port = f.port.toString() }.padding(10.dp)) {
                    Column {
                        Text(f.name, color = C.white, fontWeight = FontWeight.Bold)
                        Text("${f.host}:${f.port}", color = C.grey, fontSize = 12.sp)
                    }
                }
            }
        }
        Panel {
            Label(tr("RĘCZNIE", "MANUALLY"))
            Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                Field(host, { host = it }, tr("Adres PC (np. 192.168.1.20)", "PC address (e.g. 192.168.1.20)"), Modifier.weight(1f))
                Field(port, { port = it.filter(Char::isDigit) }, "Port", Modifier.width(90.dp), KeyboardType.Number)
            }
            Field(pin, { pin = it.filter(Char::isDigit).take(6) }, tr("PIN z TRX Console (Ustawienia → Zdalny dostęp)", "PIN from TRX Console (Settings → Remote access)"),
                Modifier.fillMaxWidth(), KeyboardType.NumberPassword)
            Row(verticalAlignment = Alignment.CenterVertically, modifier = Modifier.padding(top = 4.dp)) {
                Checkbox(checked = audio, onCheckedChange = { a.setAudio(it) })
                Text(tr("Odsłuch radia w telefonie", "Hear the radio on the phone"), color = C.white)
            }
            val bg by a.background.collectAsState()
            Row(verticalAlignment = Alignment.CenterVertically) {
                Checkbox(checked = bg, enabled = audio, onCheckedChange = { a.setBackground(it) })
                Text(tr("Słuchaj także przy zgaszonym ekranie", "Keep listening with the screen off"), color = if (audio) C.white else C.grey)
            }
        }
        val busy = link == Link.CONNECTING
        Box(Modifier.fillMaxWidth().height(56.dp)) {
            RigButton(if (busy) tr("ŁĄCZENIE…", "CONNECTING…") else tr("POŁĄCZ", "CONNECT"), modifier = Modifier.fillMaxSize(), primary = true,
                enabled = host.isNotBlank() && pin.length >= 4 && !busy) {
                a.connect(host, port.toIntOrNull() ?: 7800, pin)
            }
        }
        if (busy) TextButton(onClick = { a.disconnect() }) { Text(tr("Anuluj", "Cancel"), color = C.grey) }
        else TextButton(onClick = { about = true }) { Text(tr("O aplikacji: dlaczego jest darmowa", "About: why this app is free"), color = C.cyan) }
        if (about) AlertDialog(onDismissRequest = { about = false },
            confirmButton = { TextButton(onClick = { about = false }) { Text(tr("Zamknij", "Close")) } },
            title = { Text("TRX Remote by SP3WRO") },
            text = {
                Column(Modifier.verticalScroll(rememberScrollState()), verticalArrangement = Arrangement.spacedBy(10.dp)) {
                    manifest.forEachIndexed { i, s -> Text(s, fontWeight = if (i == 0) FontWeight.Bold else FontWeight.Normal) }
                    Text(tr("wersja ", "version ") + BuildConfig.VERSION_NAME, color = C.grey, fontSize = 12.sp)
                }
            })
    }
}

/** Nowsze wydanie na GitHubie (sprawdza je TRX Console, telefon porównuje ze swoją wersją). */
fun newerVersion(latest: String?, own: String): Boolean {
    fun p(v: String): List<Int>? { return v.trim().removePrefix("v").split(".").map { it.toIntOrNull() ?: return null }.let { l -> List(3) { l.getOrElse(it) { 0 } } } }
    val x = p(latest ?: return false) ?: return false
    val y = p(own) ?: return false
    for (i in 0..2) if (x[i] != y[i]) return x[i] > y[i]
    return false
}

@Composable
fun SwrBanner(c: RemoteClient, swr: Double) {
    if (swr <= 0) return
    Row(Modifier.fillMaxWidth().background(Color(0xFF7A0C0C)).padding(horizontal = 12.dp, vertical = 8.dp), verticalAlignment = Alignment.CenterVertically) {
        Column(Modifier.weight(1f)) {
            Text(tr("WYSOKIE SWR ", "HIGH SWR ") + "%.1f".format(java.util.Locale.US, swr), color = Color.White, fontWeight = FontWeight.Bold, fontSize = 15.sp)
            Text(tr("Nadawanie zablokowane. Sprawdź antenę, kabel i pasmo.", "Transmitting is blocked. Check the antenna, cable and band."), color = Color.White, fontSize = 12.sp)
        }
        Spacer(Modifier.width(8.dp))
        RigButton(tr("ODBLOKUJ", "UNBLOCK")) { c.cmd("swr_reset") }
    }
}

// ================================================================ panel radia
@Composable
fun RadioScreen(a: MainActivity, onLeave: () -> Unit) {
    val st by a.client.state.collectAsState()
    val profile by a.client.profile.collectAsState()
    val link by a.client.link.collectAsState()
    val ptt by a.pttOn.collectAsState()
    val latched by a.pttLatched.collectAsState()
    val txAllowed by a.txAllowed.collectAsState()
    val audio by a.audioOn.collectAsState()
    var askTx by remember { mutableStateOf(false) }
    var askOff by remember { mutableStateOf(false) }
    var latchReq by remember { mutableStateOf(false) }
    var showLimits by remember { mutableStateOf(false) }
    val p = profile ?: OFFLINE_PROFILE
    val c = a.client

    fun b(k: String) = st[k] == true
    val radioOk = b("connected")

    Column(Modifier.fillMaxSize().systemBarsPadding()) {
        // ---- pasek górny
        Row(Modifier.fillMaxWidth().background(Brush.verticalGradient(listOf(Color(0xFF2C2F33), C.body)))
            .padding(horizontal = 10.dp, vertical = 6.dp), verticalAlignment = Alignment.CenterVertically) {
            Box(Modifier.size(9.dp).clip(RoundedCornerShape(50))
                .background(if (link == Link.CONNECTED && radioOk) C.green else if (link == Link.CONNECTED) C.orange else C.red))
            Spacer(Modifier.width(8.dp))
            Column(Modifier.weight(1f).clickable { showLimits = true }) {
                Text(p.name + if (p.limits.isNotEmpty()) "  ⓘ" else "", color = C.white, fontWeight = FontWeight.Bold,
                    fontSize = 14.sp, maxLines = 1)
                Text(if (link != Link.CONNECTED) tr("Ponowne łączenie z PC…", "Reconnecting to the PC…")
                    else c.host + when { !radioOk -> tr(" · radio niepołączone", " · radio not connected"); st["power_on"] == false -> tr(" · radio wyłączone", " · radio off"); else -> "" },
                    color = C.grey, fontSize = 11.sp, maxLines = 1)
            }
            val pwrOn = radioOk && st["power_on"] != false
            if (!radioOk || p.cap("power_onoff")) {
                PowerButton(on = pwrOn) {
                    if (!radioOk) c.cmd("power_on_port")
                    else if (st["power_on"] == false) c.cmd("toggle", "n" to "power_on", "on" to true)
                    else askOff = true
                }
                Spacer(Modifier.width(6.dp))
            }
            RigToggle("🔊", audio) { a.setAudio(!audio) }
            Spacer(Modifier.width(6.dp))
            RigButton("✕") { onLeave() }
        }

        SwrBanner(c, (st["swr_trip"] as? Number)?.toDouble() ?: 0.0)
        val held by a.held.collectAsState()
        if (held && audio) Text(tr("Odsłuch wyciszony na czas rozmowy lub innego dźwięku. Dotknij, aby wrócić.", "Listening is muted during a call or another sound. Tap to resume."),
            color = C.white, fontSize = 12.sp, modifier = Modifier.fillMaxWidth().background(Color(0xFF0B2D55)).clickable { a.takeFocus() }.padding(horizontal = 12.dp, vertical = 7.dp))
        if (link == Link.CONNECTED && (!radioOk || st["power_on"] == false)) OfflineBanner(a, st, radioOk)

        // ---- wyświetlacz przypięty, reszta przewijana
        BoxWithConstraints(Modifier.weight(1f).fillMaxWidth()) {
            val landscape = maxWidth > maxHeight
            val low = maxHeight < 560.dp
            if (landscape) {
                Row(Modifier.fillMaxSize()) {
                    Column(Modifier.weight(1.15f).fillMaxHeight().padding(start = 8.dp, top = 6.dp, end = 4.dp, bottom = 6.dp),
                        verticalArrangement = Arrangement.spacedBy(6.dp)) {
                        RadioDisplay(a, st, p, Modifier.weight(1f), fill = true)
                        TuneRow(a, st)
                    }
                    Controls(a, st, p, Modifier.weight(1f).fillMaxHeight())
                }
            } else {
                Column(Modifier.fillMaxSize()) {
                    Column(Modifier.padding(start = 8.dp, end = 8.dp, top = 6.dp), verticalArrangement = Arrangement.spacedBy(6.dp)) {
                        RadioDisplay(a, st, p, Modifier, fill = false, compact = low)
                        TuneRow(a, st)
                    }
                    Box(Modifier.fillMaxWidth().height(1.dp).background(Color(0xFF0B0C0E)))
                    Controls(a, st, p, Modifier.weight(1f).fillMaxWidth())
                }
            }
        }

        // ---- PTT przypięte na dole (tylko radia, które nadają na polecenie z PC)
        if (p.cap("ptt")) Row(Modifier.fillMaxWidth().background(C.metal2).padding(8.dp), horizontalArrangement = Arrangement.spacedBy(8.dp)) {
            val tx = ptt || b("tx")
            val canTx = radioOk && st["power_on"] != false
            Box(Modifier.weight(1f).height(64.dp).clip(RoundedCornerShape(10.dp))
                .background(if (ptt) Brush.verticalGradient(listOf(Color(0xFFFF3A2A), Color(0xFFB30C0C)))
                else Brush.verticalGradient(listOf(Color(0xFF4A1C1C), Color(0xFF2A0E0E))))
                .border(1.dp, if (tx) Color(0xFFFF6B6B) else Color.Black, RoundedCornerShape(10.dp))
                .pointerInput(txAllowed, latched, canTx) {
                    detectTapGestures(onPress = {
                        if (!canTx) { c.message.value = tr("Radio nie jest połączone/włączone", "The radio is not connected/on"); return@detectTapGestures }
                        if (!txAllowed) { latchReq = false; askTx = true; return@detectTapGestures }
                        if (latched) { a.pttUp(); return@detectTapGestures }
                        a.pttDown()
                        tryAwaitRelease()
                        if (!a.pttLatched.value) a.pttUp()
                    })
                }, contentAlignment = Alignment.Center) {
                Column(horizontalAlignment = Alignment.CenterHorizontally) {
                    Text("PTT", color = if (canTx) Color.White else Color(0xFF8A6A6A), fontSize = 24.sp,
                        fontWeight = FontWeight.ExtraBold, letterSpacing = 4.sp)
                    if (ptt) MicBar(a)
                    Text(if (ptt) tr("NADAJESZ", "ON AIR") else if (b("tx")) tr("radio nadaje", "radio is transmitting") else if (canTx) tr("przytrzymaj", "hold") else tr("radio niedostępne", "radio unavailable"),
                        color = Color(0xFFFFC2C2), fontSize = 11.sp)
                }
            }
            Box(Modifier.width(92.dp).height(64.dp)) {
                RigToggle("HOLD", latched, Modifier.fillMaxSize()) {
                    if (!canTx) c.message.value = tr("Radio nie jest połączone/włączone", "The radio is not connected/on")
                    else if (!txAllowed) { latchReq = true; askTx = true }
                    else if (latched || ptt) a.pttUp() else a.pttDown(latched = true)
                }
            }
        }
    }

    if (askOff) AlertDialog(
        onDismissRequest = { askOff = false },
        confirmButton = { TextButton(onClick = { askOff = false; c.cmd("toggle", "n" to "power_on", "on" to false) }) { Text(tr("Wyłącz", "Turn off")) } },
        dismissButton = { TextButton(onClick = { askOff = false }) { Text(tr("Anuluj", "Cancel")) } },
        title = { Text(tr("Wyłączyć radio?", "Turn the radio off?")) },
        text = { Text(tr("Radio przejdzie w czuwanie. Włączysz je z powrotem przyciskiem zasilania (wymaga połączenia USB z PC).", "The radio will go to standby. You can turn it back on with the power button (needs a USB connection to the PC).")) },
    )
    if (askTx) AlertDialog(
        onDismissRequest = { askTx = false },
        confirmButton = { TextButton(onClick = { a.allowTx(); askTx = false; if (latchReq) a.pttDown(latched = true) }) { Text(tr("Zezwól", "Allow")) } },
        dismissButton = { TextButton(onClick = { askTx = false }) { Text(tr("Anuluj", "Cancel")) } },
        title = { Text(tr("Nadawanie z tego telefonu", "Transmitting from this phone")) },
        text = { Text(tr("PTT kluczuje radio, a mikrofon telefonu idzie do radia przez TRX Console. Nadajnik zwalnia się sam po utracie łączności lub wyjściu z aplikacji. Radio musi brać modulację z tylnego gniazda/USB: na PC Ustawienia → Audio → Przygotuj radio. FT-891 potrzebuje zewnętrznego interfejsu audio.", "PTT keys the radio and the phone microphone goes to the radio through TRX Console. The transmitter is released by itself when the connection is lost or you leave the app. The radio must take its modulation from the rear jack/USB: on the PC Settings → Audio → Prepare the radio. The FT-891 needs an external audio interface.")) },
    )
    if (showLimits) AlertDialog(
        onDismissRequest = { showLimits = false },
        confirmButton = { TextButton(onClick = { showLimits = false }) { Text("OK") } },
        title = { Text(p.name) },
        text = {
            Column(Modifier.verticalScroll(rememberScrollState())) {
                Text(when (p.protocol) {
                    "old" -> tr("Yaesu, stary binarny CAT – podstawowe sterowanie.", "Yaesu, old binary CAT – basic control.")
                    "civ" -> "Icom CI-V."
                    "kenwood" -> "Kenwood CAT."
                    "kenth" -> "Kenwood TM/TH."
                    else -> "Yaesu CAT ASCII."
                }, fontSize = 13.sp)
                if (p.offline) Text(tr("Profil ostatnio używanego radia – radio nie jest teraz połączone z PC.", "Profile of the last used radio – no radio is connected to the PC now."), fontSize = 13.sp, color = C.orange)
                p.limits.forEach { Text("• $it", fontSize = 13.sp, modifier = Modifier.padding(top = 4.dp)) }
                Text(tr("Przyciski, których to radio nie ma, są ukryte.", "Buttons this radio does not have are hidden."), fontSize = 12.sp, color = C.grey, modifier = Modifier.padding(top = 6.dp))
            }
        },
    )
}

/** Poziom mikrofonu pod napisem PTT: zielony, czerwony przy przesterowaniu. */
@Composable
fun MicBar(a: MainActivity) {
    val lv by a.micLevel.collectAsState()
    val f = if (lv <= 0.001f) 0f else (1f + kotlin.math.log10(lv) / 2.5f).coerceIn(0f, 1f)
    Box(Modifier.width(150.dp).height(5.dp).clip(RoundedCornerShape(3.dp)).background(Color(0x66000000))) {
        Box(Modifier.fillMaxHeight().fillMaxWidth(f).background(if (lv > 0.97f) C.yellow else C.green))
    }
}

/** Komunikat, gdy TRX Console działa, ale radio jest niepołączone albo wyłączone. */
@Composable
fun OfflineBanner(a: MainActivity, st: Map<String, Any?>, radioOk: Boolean) {
    val c = a.client
    Row(Modifier.fillMaxWidth().background(Color(0xFF3A2A10)).padding(horizontal = 10.dp, vertical = 6.dp),
        verticalAlignment = Alignment.CenterVertically) {
        Column(Modifier.weight(1f)) {
            Text(if (radioOk) tr("Radio wyłączone (czuwanie)", "Radio off (standby)") else tr("Radio niepołączone z TRX Console", "Radio not connected to TRX Console"),
                color = C.yellow, fontWeight = FontWeight.Bold, fontSize = 13.sp)
            val err = (st["error"] as? String)?.takeIf { it.isNotBlank() }
            Text(err ?: if (radioOk) tr("Włącz je przyciskiem obok.", "Turn it on with the button next to this text.") else tr("PC spróbuje włączyć radio i połączyć się z nim.", "The PC will try to turn the radio on and connect to it."),
                color = C.grey, fontSize = 11.sp, maxLines = 2)
        }
        Spacer(Modifier.width(8.dp))
        RigButton(tr("WŁĄCZ RADIO", "TURN RADIO ON"), primary = true) {
            if (!radioOk) c.cmd("power_on_port") else c.cmd("toggle", "n" to "power_on", "on" to true)
            c.message.value = tr("Włączam radio…", "Turning the radio on…")
        }
    }
}

/** Przewijana część: pasma, tryby, poziomy, funkcje, FM, VOICE CQ, spoty – tylko to, co ma radio. */
@Composable
fun Controls(a: MainActivity, st: Map<String, Any?>, p: Profile, modifier: Modifier) {
    val c = a.client
    fun s(k: String) = st[k]
    fun b(k: String) = st[k] == true
    fun n(k: String) = (st[k] as? Number)?.toDouble() ?: 0.0
    LazyColumn(modifier, contentPadding = PaddingValues(8.dp), verticalArrangement = Arrangement.spacedBy(8.dp)) {
        if (p.bands.isNotEmpty() || p.modes.isNotEmpty()) item {
            Panel {
                Label(tr("PASMO", "BAND"))
                FlowRow(horizontalArrangement = Arrangement.spacedBy(5.dp), verticalArrangement = Arrangement.spacedBy(5.dp)) {
                    p.bands.forEach { bd ->
                        RigButton(bandName(bd.name), selected = s("band") == bd.name,
                            modifier = Modifier.widthIn(min = 58.dp)) { c.cmd("band", "b" to bd.name) }
                    }
                    if (p.cap("band_updown")) {
                        RigButton("◀ BAND") { c.cmd("action", "a" to "band_down") }
                        RigButton("BAND ▶") { c.cmd("action", "a" to "band_up") }
                    }
                }
                Spacer(Modifier.height(8.dp)); Label(tr("TRYB", "MODE"))
                FlowRow(horizontalArrangement = Arrangement.spacedBy(5.dp), verticalArrangement = Arrangement.spacedBy(5.dp)) {
                    p.modes.forEach { m ->
                        RigButton(m, selected = s("mode_a") == m, modifier = Modifier.widthIn(min = 64.dp)) { c.cmd("mode", "m" to m) }
                    }
                }
            }
        }
        val levels = listOf(
            Triple("af", "AF", p.level("af", 0f, 255f)), Triple("rf", "RF", 0f to p.capInt("rf_max", 255).toFloat()),
            Triple("sql", "SQL", p.level("sql", 0f, 100f)), Triple("pwr", if (p.capNew("pwr_pct")) "PWR%" else "PWR", (if (p.capNew("pwr_pct")) 0 else p.minPower).toFloat() to ((st["pwr_max"] as? Number)?.toFloat()?.takeIf { it > 0 } ?: p.maxPower.toFloat())),
            Triple("mic", "MIC", p.level("mic", 0f, 100f)), Triple("ks", "KEY", p.level("ks", 4f, 60f)),
            Triple("nr_level", "DNR", p.level("nr_level", 1f, 15f)), Triple("width", "WIDTH", p.level("width", 0f, 23f)),
            Triple("shift", "SHIFT", -p.capInt("shift_max", 1200).toFloat() to p.capInt("shift_max", 1200).toFloat()),
        ).filter { p.cap(it.first) && !p.offline }
        item { Column(verticalArrangement = Arrangement.spacedBy(6.dp)) { ListenPanel(a) } }
        if (levels.isNotEmpty()) item {
            Panel {
                Label(tr("POZIOMY", "LEVELS"))
                levels.forEach { (k, t, r) ->
                    LevelSlider(t, k, n(k), r.first, maxOf(r.second, r.first + 1f), c, if (k == "width") (s("width_txt") as? String)?.ifBlank { null } else null)
                }
            }
        }
        val toggles = listOf("nb" to "NB", "nr" to "DNR", "dnf" to "DNF", "notch" to "NOTCH", "contour" to "CONT",
            "proc" to "PROC", "split" to "SPLIT", "vox" to "VOX", "lock" to "LOCK", "atu" to "ATU",
            "rit" to "RIT", "xit" to "XIT", "fine" to "FINE", "txw" to "TXW", "rf_scope" to tr("WIDMO RF", "RF SPECTRUM"))
            .filter { (if (it.first == "rf_scope") p.capNew("rf_scope") else p.cap(it.first)) && !p.offline }
        val actions = listOf(Triple("swap", "A▸◂B", "swap"), Triple("a_to_b", "A▸B", "a_to_b"),
            Triple("clar", "CLAR 0", "clar_clear"), Triple("zin", "ZIN", "zin"), Triple("atu_tune", "TUNE", "atu_tune"))
            .filter { p.cap(it.first) && !p.offline }
        val sels = listOf("agc" to "AGC", "ipo" to "PRE", "att" to "ATT", "rf_span" to "SPAN")
            .filter { (if (it.first == "rf_span") p.capNew("rf_span") && b("rf_scope") else p.cap(it.first)) && !p.offline }
        if (toggles.isNotEmpty() || actions.isNotEmpty() || sels.isNotEmpty()) item {
            Panel {
                Label(tr("FUNKCJE", "FUNCTIONS"))
                FlowRow(horizontalArrangement = Arrangement.spacedBy(5.dp), verticalArrangement = Arrangement.spacedBy(5.dp)) {
                    toggles.forEach { (k, t) -> RigToggle(t, b(k), Modifier.widthIn(min = 64.dp)) { c.cmd("toggle", "n" to k) } }
                    actions.forEach { (k, t, act) ->
                        RigButton(t, selected = k == "atu_tune" && b("atu_tuning")) { c.cmd("action", "a" to act) }
                    }
                }
                if (sels.isNotEmpty()) {
                    Spacer(Modifier.height(6.dp))
                    Row(horizontalArrangement = Arrangement.spacedBy(6.dp)) {
                        sels.forEach { (k, t) ->
                            CycleButton(t, s(k) as? String, jlist(p.caps.optJSONArray(k)), Modifier.weight(1f)) {
                                c.cmd("select", "n" to k, "v" to it)
                            }
                        }
                    }
                }
            }
        }
        if (p.cap("fm_panel") && !p.offline) item { FmMemPanel(a, st, p) }
        item { RepeatersPanel(a, p) }
        if (p.cap("ptt")) item { VoicePanel(a, st) }
        item { SpotsPanel(a) }
        item { Spacer(Modifier.height(8.dp)) }
    }
}

/** Przycisk zasilania z rysowaną ikoną (znak ⏻ nie istnieje w czcionkach wielu telefonów). */
@Composable
fun PowerButton(on: Boolean, onClick: () -> Unit) {
    val col = if (on) C.green else C.red
    Box(Modifier.height(40.dp).widthIn(min = 44.dp).clip(RoundedCornerShape(5.dp))
        .background(if (on) Brush.verticalGradient(listOf(Color(0xFF3A3E44), Color(0xFF1D2023)))
        else Brush.verticalGradient(listOf(Color(0xFF5A1A1A), Color(0xFF2A0C0C))))
        .border(1.dp, if (on) Color(0xFF0B0C0E) else C.red.copy(alpha = .6f), RoundedCornerShape(5.dp))
        .clickable { onClick() }.padding(horizontal = 10.dp), contentAlignment = Alignment.Center) {
        Row(verticalAlignment = Alignment.CenterVertically) {
            PowerIcon(col, Modifier.size(20.dp))
            if (!on) { Spacer(Modifier.width(5.dp)); Text(tr("WŁ", "ON"), color = Color.White, fontWeight = FontWeight.Bold, fontSize = 13.sp) }
        }
    }
}

@Composable
fun PowerIcon(color: Color, modifier: Modifier) {
    Canvas(modifier) {
        val w = size.minDimension
        val sw = w * 0.13f
        val r = w / 2 - sw
        val c = Offset(size.width / 2, size.height / 2 + sw * 0.3f)
        drawArc(color, startAngle = -60f, sweepAngle = 300f, useCenter = false,
            topLeft = Offset(c.x - r, c.y - r), size = Size(2 * r, 2 * r), style = Stroke(width = sw, cap = androidx.compose.ui.graphics.StrokeCap.Round))
        drawLine(color, Offset(c.x, sw / 2), Offset(c.x, c.y), strokeWidth = sw, cap = androidx.compose.ui.graphics.StrokeCap.Round)
    }
}

private fun jlist(a: JSONArray?): List<String> = a?.let { (0 until it.length()).map { i -> it.getString(i) } } ?: emptyList()

// ---------------------------------------------------------------- "ekran radia"
@Composable
fun RadioDisplay(a: MainActivity, st: Map<String, Any?>, p: Profile, modifier: Modifier = Modifier,
                 fill: Boolean = false, compact: Boolean = false) {
    fun b(k: String) = st[k] == true
    val tx = b("tx")
    val split = b("split")
    var edit by remember { mutableStateOf<String?>(null) }
    Column(modifier.fillMaxWidth().clip(RoundedCornerShape(10.dp))
        .background(Brush.verticalGradient(listOf(Color(0xFF34383D), Color(0xFF1D1F22)))).padding(5.dp)) {
        Column(Modifier.fillMaxWidth().then(if (fill) Modifier.weight(1f) else Modifier).clip(RoundedCornerShape(5.dp))
            .background(C.screen).border(1.dp, Color(0xFF2A2F36), RoundedCornerShape(5.dp)).padding(6.dp)) {
            // wskaźniki - jedna linia, przewijana w bok
            Row(Modifier.fillMaxWidth().horizontalScroll(rememberScrollState()), horizontalArrangement = Arrangement.spacedBy(4.dp),
                verticalAlignment = Alignment.CenterVertically) {
                RxTx(tx)
                Ind((st["mode_a"] as? String) ?: "---", true, bright = true)
                if (p.cap("agc")) {
                    val agc = st["agc"] as? String
                    Ind("AGC-" + (agc?.let { if (it == "OFF") "OFF" else it.take(1) } ?: "-"), agc != null && agc != "OFF")
                }
                if (p.cap("ipo")) { val ipo = st["ipo"] as? String; Ind(if (p.ik && (ipo == null || ipo == "OFF")) "PRE" else ipo ?: "IPO", ipo != null && ipo != "IPO" && ipo != "OFF") }
                if (p.cap("att")) { val att = st["att"] as? String; Ind("ATT", att != null && att != "OFF") }
                listOf("nb" to "NB", "nr" to "DNR", "dnf" to "DNF", "notch" to "NOTCH", "proc" to "PROC", "vox" to "VOX",
                    "lock" to "LOCK").forEach { (k, t) -> if (p.cap(k)) Ind(t, b(k)) }
                if (split) Ind("SPLIT", true)
            }
            Spacer(Modifier.height(4.dp))
            Meter(st, p)
            Spacer(Modifier.height(2.dp))
            // VFO-B + CLAR
            if (p.cap("vfo_b")) Row(verticalAlignment = Alignment.CenterVertically) {
                Tag("VFO-B"); Spacer(Modifier.width(6.dp))
                Text(fmtFreq((st["freq_b"] as? Number)?.toLong() ?: 0), color = if (tx && split) Color(0xFFFF6A5A) else Color(0xFFCFD8E2),
                    fontSize = 20.sp, fontFamily = Digits, modifier = Modifier.clickable { edit = "B" })
                Spacer(Modifier.width(6.dp))
                Box(Modifier.weight(1f)) { StationLabel(st["name_b"], size = 13) }
                val clar = (st["clar"] as? Number)?.toInt() ?: 0
                val on = b("rit") || b("xit")
                if (p.cap("clar")) Text(if (b("rit") && b("xit")) "RIT/XIT" else if (b("xit")) "XIT" else if (b("rit")) "RIT" else "CLAR",
                    color = if (on) Color.White else C.dim, fontSize = 11.sp, fontWeight = FontWeight.Bold,
                    modifier = Modifier.clip(RoundedCornerShape(2.dp)).background(if (on) Color(0xFFA86A00) else Color(0xFF26303B))
                        .padding(horizontal = 5.dp, vertical = 1.dp))
                Spacer(Modifier.width(4.dp))
                if (p.cap("clar")) Text((if (clar >= 0) "+" else "−") + "%.2f".format(abs(clar) / 1000.0), color = if (on) C.yellow else C.dim,
                    fontSize = 15.sp, fontWeight = FontWeight.Bold)
            }
            // VFO-A
            Row(verticalAlignment = Alignment.CenterVertically, modifier = Modifier.padding(top = 4.dp)) {
                Tag("VFO-A"); Spacer(Modifier.width(6.dp))
                Text((st["mode_a"] as? String) ?: "", color = C.cyan2, fontWeight = FontWeight.Bold, fontSize = 14.sp)
                Spacer(Modifier.width(6.dp))
                Text((st["band"] as? String)?.let { bandName(it, " ") } ?: "", color = C.grey, fontSize = 12.sp)
                Spacer(Modifier.width(8.dp))
                StationLabel(st["name_a"], Modifier.weight(1f))
            }
            BigFreq(a, (st["freq_a"] as? Number)?.toLong() ?: 0, tx && !split, compact) { edit = "A" }
            if (fill) Spectrum(a, st, 56.dp, Modifier.weight(1f))
            else Spectrum(a, st, if (compact) 36.dp else 46.dp, Modifier.height(if (compact) 60.dp else 92.dp))
        }
    }
    edit?.let { vfo -> FreqDialog(vfo, p, onDone = { hz -> if (hz != null) a.client.cmd("freq", "vfo" to vfo, "hz" to hz); edit = null }) }
}

@Composable
fun Meter(st: Map<String, Any?>, p: Profile) {
    val tx = st["tx"] == true
    val raw = (st["s_raw"] as? Number)?.toFloat() ?: 0f
    val po = (st["po"] as? Number)?.toFloat() ?: 0f
    val swr = (st["swr"] as? Number)?.toFloat() ?: 1f
    val maxP = ((st["po_max"] ?: st["pwr_max"]) as? Number)?.toInt()?.takeIf { it > 0 } ?: p.maxPower.coerceAtLeast(1)
    val frac = if (tx) (po / maxP).coerceIn(0f, 1f) else (raw / 255f).coerceIn(0f, 1f)
    val scale = if (tx) listOf(0f, .25f, .5f, .75f, 1f).map { it to (if (it == 1f) "${maxP}W" else (maxP * it).roundToInt().toString()) }
    else listOf(.02f to "S", .06f to "1", .18f to "3", .29f to "5", .41f to "7", .51f to "9", .67f to "+20", .83f to "+40", .97f to "+60")
    val dens = LocalDensity.current
    Column {
        Box(Modifier.fillMaxWidth().height(15.dp)) {
            scale.forEach { (f, t) ->
                Text(t, color = if (!tx && f > .52f) Color(0xFFFF4A3A) else Color.White, fontSize = 10.sp, lineHeight = 12.sp, fontWeight = FontWeight.Bold,
                    modifier = Modifier.fillMaxWidth().layoutOffset(f))
            }
        }
        Canvas(Modifier.fillMaxWidth().height(10.dp).border(1.dp, C.line)) {
            val seg = with(dens) { 4.dp.toPx() }
            var x = 0f
            val filled = size.width * frac
            while (x < size.width) {
                val lit = x < filled
                val red = !tx && x > size.width * .51f
                val col = when {
                    lit && tx -> Color(0xFFFFD27A)
                    lit -> Color(0xFFD8F2FF)
                    red -> Color(0x40FF3228)
                    else -> Color(0xFF11161C)
                }
                drawRect(col, Offset(x, 1f), Size(minOf(seg * .75f, size.width - x), size.height - 2f))
                x += seg
            }
        }
        Row(verticalAlignment = Alignment.CenterVertically) {
            Text(if (tx) "PO" else "S", color = C.cyan, fontWeight = FontWeight.Bold, fontSize = 12.sp)
            Spacer(Modifier.width(6.dp))
            Text(if (tx) "${po.roundToInt()} W" else (st["s_text"] as? String ?: "--"), color = Color.White, fontWeight = FontWeight.Bold, fontSize = 13.sp)
            Spacer(Modifier.weight(1f))
            val vdd = (st["vdd"] as? Number)?.toFloat()
            val more = listOfNotNull(if (p.cap("meter_tx")) "SWR %.1f".format(swr) else null,
                if (p.cap("meter_vdd")) "VDD %s V".format(vdd?.let { "%.1f".format(it) } ?: "--") else null)
            Text(more.joinToString("   "), color = C.grey, fontSize = 11.sp)
        }
    }
}

/** Przesunięcie etykiety skali na ułamek szerokości (wyśrodkowane). */
private fun Modifier.layoutOffset(f: Float) = this.then(
    Modifier.layout { m, cs ->
        val pl = m.measure(cs.copy(minWidth = 0))
        layout(cs.maxWidth, pl.height) {
            val x = (cs.maxWidth * f - pl.width / 2f).roundToInt().coerceIn(0, maxOf(0, cs.maxWidth - pl.width))
            pl.place(x, 0)
        }
    }
)

@Composable
fun BigFreq(a: MainActivity, hz: Long, tx: Boolean, compact: Boolean = false, onClick: () -> Unit) {
    val stepState by a.stepFlow.collectAsState()
    val step = rememberUpdatedState(stepState)
    var acc by remember { mutableStateOf(0f) }
    var pending by remember { mutableStateOf(0L) }
    val dens = LocalDensity.current
    val unit = with(dens) { 14.dp.toPx() }
    val shown = if (pending != 0L) pending else hz
    val s = fmtFreq(shown)
    val main = s.dropLast(4)
    val tail = s.takeLast(4)
    Text(buildAnnotatedString {
        withStyle(SpanStyle(fontSize = if (compact) 40.sp else if (shown >= 1_000_000_000) 44.sp else 48.sp)) { append(main) }
        withStyle(SpanStyle(fontSize = if (compact) 26.sp else 30.sp, color = Color(0xFFCFD8E2))) { append(tail) }
    }, color = if (tx) Color(0xFFFF6A5A) else Color.White, fontFamily = Digits, fontWeight = FontWeight.Medium,
        style = TextStyle(textAlign = TextAlign.Start),
        modifier = Modifier.fillMaxWidth()
            .pointerInput(Unit) {
                detectHorizontalDragGestures(
                    onDragStart = { acc = 0f; pending = a.client.long("freq_a") },
                    onDragEnd = { pending = 0L },
                    onDragCancel = { pending = 0L },
                ) { _, dx ->
                    acc += dx
                    val steps = (acc / unit).toInt()
                    if (steps != 0) {
                        acc -= steps * unit
                        pending += steps * step.value
                        a.tuneTo(pending)
                    }
                }
            }
            .clickable { onClick() })
}

@Composable
fun Spectrum(a: MainActivity, st: Map<String, Any?>, specH: androidx.compose.ui.unit.Dp, wfModifier: Modifier) {
    val tick by a.wf.tick.collectAsState()
    val rf = if (tick >= 0) a.wf.rf else null
    val fa = (st["freq_a"] as? Number)?.toDouble() ?: 0.0
    val stepHz by a.stepFlow.collectAsState()
    // widmo RF: dotknięcie stroi radio na wskazaną częstotliwość
    val tapTune = Modifier.pointerInput(rf, stepHz) {
        detectTapGestures { o -> rf?.let { (lo, hi) ->
            val f = lo + (hi - lo) * o.x / size.width
            a.tuneTo(Math.round(f / stepHz) * stepHz)
        } }
    }
    Spacer(Modifier.height(3.dp))
    Box(Modifier.fillMaxWidth().height(specH).border(1.dp, C.line).then(if (rf != null) tapTune else Modifier)) {
        Canvas(Modifier.fillMaxSize()) {
            if (tick < 0) return@Canvas
            val dash = PathEffect.dashPathEffect(floatArrayOf(4f, 6f))
            for (k in 1..7) {
                val x = size.width * k / 8
                drawLine(Color(0xFF2A333D), Offset(x, 0f), Offset(x, size.height), pathEffect = dash)
            }
            val sp = a.wf.spectrum
            val path = Path()
            path.moveTo(0f, size.height)
            for (i in sp.indices) {
                val v = ((sp[i] - 60f) / 150f * 1.6f).coerceIn(0f, 1f)
                path.lineTo(i * size.width / (sp.size - 1), size.height - v * size.height)
            }
            path.lineTo(size.width, size.height); path.close()
            drawPath(path, Brush.verticalGradient(listOf(Color(0xF278C8FF), Color(0xBF1E78E6), Color(0x8C0A328C))))
            drawPath(path, Color(0xFFE8F6FF), style = Stroke(width = 1.5f))
            rf?.let { (lo, hi) ->
                val x = ((fa - lo) / (hi - lo) * size.width).toFloat()
                if (x in 0f..size.width) drawLine(Color(0xFFFF5A4A), Offset(x, 0f), Offset(x, size.height), strokeWidth = 2f)
            }
        }
    }
    Box(wfModifier.fillMaxWidth().border(1.dp, C.line).then(if (rf != null) tapTune else Modifier)) {
        Canvas(Modifier.fillMaxSize()) {
            if (tick < 0) return@Canvas
            a.wf.withBitmap { bmp ->
                drawImage(bmp.asImageBitmap(), srcOffset = IntOffset.Zero, srcSize = IntSize(bmp.width, bmp.height),
                    dstOffset = IntOffset.Zero, dstSize = IntSize(size.width.toInt(), size.height.toInt()))
            }
        }
    }
    Row(Modifier.fillMaxWidth()) {
        val marks = rf?.let { (lo, hi) -> (0..4).map { "%.3f".format((lo + (hi - lo) * it / 4) / 1e6) } } ?: listOf("0", "1k", "2k", "3k", "4k")
        marks.forEachIndexed { i, t ->
            Text(t, color = C.grey, fontSize = 9.sp, modifier = Modifier.weight(1f),
                textAlign = if (i == 0) TextAlign.Start else if (i == 4) TextAlign.End else TextAlign.Center)
        }
    }
}

@Composable
fun TuneRow(a: MainActivity, st: Map<String, Any?>) {
    val step by a.stepFlow.collectAsState()
    Row(horizontalArrangement = Arrangement.spacedBy(6.dp), verticalAlignment = Alignment.CenterVertically) {
        RigButton("◀◀", Modifier.weight(1f)) { a.client.cmd("step", "vfo" to "A", "hz" to -step * 10) }
        RigButton("◀", Modifier.weight(1f)) { a.client.cmd("step", "vfo" to "A", "hz" to -step) }
        val steps = listOf(10L, 100L, 500L, 1000L, 5000L, 10000L)
        RigButton("STEP " + fmtStep(step), Modifier.weight(1.6f)) {
            a.stepFlow.value = steps[(steps.indexOf(step) + 1) % steps.size]
        }
        RigButton("▶", Modifier.weight(1f)) { a.client.cmd("step", "vfo" to "A", "hz" to step) }
        RigButton("▶▶", Modifier.weight(1f)) { a.client.cmd("step", "vfo" to "A", "hz" to step * 10) }
    }
}

/** 20 -> 20m, 70cm -> 70cm, AIR -> AIR */
fun bandName(b: String, sep: String = "") = if (b.all { it.isDigit() || it == '.' }) b + sep + "m" else b

fun fmtStep(s: Long) = if (s >= 1000) "${s / 1000} kHz" else "$s Hz"

fun fmtFreq(hz: Long): String {
    if (hz <= 0) return "--.---.---"
    val mhz = hz / 1_000_000
    val khz = (hz / 1000) % 1000
    val h = hz % 1000
    return "%d.%03d.%03d".format(mhz, khz, h)
}

@Composable
fun FreqDialog(vfo: String, p: Profile, onDone: (Long?) -> Unit) {
    var t by remember { mutableStateOf("") }
    AlertDialog(onDismissRequest = { onDone(null) },
        title = { Text(tr("Częstotliwość VFO-$vfo", "VFO-$vfo frequency")) },
        text = {
            Column {
                OutlinedTextField(t, { t = it.replace(',', '.') }, singleLine = true,
                    keyboardOptions = KeyboardOptions(keyboardType = KeyboardType.Decimal),
                    textStyle = TextStyle(fontSize = 26.sp, fontFamily = Digits))
                Text(tr("np. 7.074 (MHz) lub 14250 (kHz)", "e.g. 7.074 (MHz) or 14250 (kHz)"), color = C.grey, fontSize = 12.sp)
            }
        },
        confirmButton = { TextButton(onClick = { onDone(parseFreq(t, p)) }) { Text(tr("Ustaw", "Set")) } },
        dismissButton = { TextButton(onClick = { onDone(null) }) { Text(tr("Anuluj", "Cancel")) } })
}

fun parseFreq(t0: String, p: Profile? = null): Long? {
    val t = t0.trim()
    if (t.isEmpty()) return null
    if (t.count { it == '.' } >= 2) return t.replace(".", "").toLongOrNull()
    val v = t.toDoubleOrNull() ?: return null
    // 1296.2 w radiu z pasmem 23 cm to MHz, nie kHz
    if (v >= 1000 && p != null && p.fmax >= 1_000_000_000 && v * 1e6 <= p.fmax && v * 1e6 >= p.fmin &&
        p.bands.none { v * 1000 >= it.lo && v * 1000 <= it.hi }) return (v * 1_000_000).roundToLong2()
    return if (v < 1000) (v * 1_000_000).roundToLong2() else (v * 1000).roundToLong2()
}

private fun Double.roundToLong2() = Math.round(this)

// ---------------------------------------------------------------- VOICE CQ, spoty
@Composable
fun VoicePanel(a: MainActivity, st: Map<String, Any?>) {
    val voice by a.client.voice.collectAsState()
    var pause by remember { mutableStateOf("10") }
    var mins by remember { mutableStateOf("10") }
    var slot by remember { mutableStateOf(1) }
    Panel {
        Row(verticalAlignment = Alignment.CenterVertically) {
            Label("VOICE CQ"); Spacer(Modifier.weight(1f))
            if (st["beacon"] == true) {
                val left = (st["beacon_left"] as? Number)?.toInt() ?: 0
                Text("${if (st["beacon_phase"] == "TX") tr("NADAJE", "TRANSMITTING") else tr("PRZERWA", "PAUSE")} · ${st["beacon_count"] ?: 0}× · ${left / 60}:%02d".format(left % 60),
                    color = C.yellow, fontSize = 12.sp)
            }
        }
        Row(horizontalArrangement = Arrangement.spacedBy(5.dp)) {
            voice.forEach { v ->
                val busy = st["cq_busy"] == true && (st["cq_slot"] as? Number)?.toInt() == v.slot
                Column(Modifier.weight(1f), horizontalAlignment = Alignment.CenterHorizontally) {
                    RigButton("M${v.slot}", Modifier.fillMaxWidth(), enabled = v.exists, selected = busy || slot == v.slot && st["beacon"] == true) {
                        slot = v.slot
                        a.client.cmd("voice_tx", "slot" to v.slot)
                    }
                    Text(if (v.exists) (v.name.ifBlank { "%.1f s".format(v.seconds) }) else tr("pusta", "empty"), color = C.grey, fontSize = 9.sp, maxLines = 1)
                }
            }
        }
        Spacer(Modifier.height(6.dp))
        Row(verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(6.dp)) {
            Text("Beacon M", color = C.cyan, fontSize = 12.sp)
            RigButton("$slot") { slot = slot % 5 + 1 }
            Field(pause, { pause = it.filter(Char::isDigit).take(3) }, "s", Modifier.width(64.dp), KeyboardType.Number)
            Field(mins, { mins = it.filter(Char::isDigit).take(3) }, "min", Modifier.width(64.dp), KeyboardType.Number)
            RigButton("▶", primary = true) {
                a.client.cmd("beacon_start", "slot" to slot, "pause" to (pause.toIntOrNull() ?: 10), "minutes" to (mins.toIntOrNull() ?: 10))
            }
            RigButton("■ STOP") { a.client.cmd("voice_stop") }
        }
        Text(tr("Nagrania M1–M5 nagrywasz w TRX Console na PC (zakładka VOICE CQ).", "You record M1–M5 in TRX Console on the PC (VOICE CQ tab)."), color = C.dim, fontSize = 10.sp)
    }
}

@Composable
fun SpotsPanel(a: MainActivity) {
    val spots by a.client.spots.collectAsState()
    val profile by a.client.profile.collectAsState()
    val st by a.client.state.collectAsState()
    Panel {
        Row { Label("DX CLUSTER"); Spacer(Modifier.weight(1f))
            Text(if (st["cluster_state"] == "on") tr("połączony", "connected") else tr("wyłączony na PC", "off on the PC"), color = C.grey, fontSize = 11.sp) }
        val bands = profile?.bands ?: emptyList()
        val list = spots.filter { s -> bands.any { (s.khz * 1000).toLong() in it.lo..it.hi } }.take(25)
        if (list.isEmpty()) Text(tr("Brak spotów.", "No spots."), color = C.dim, fontSize = 12.sp)
        list.forEach { s ->
            Row(Modifier.fillMaxWidth().clickable { a.client.cmd("spot_tune", "khz" to s.khz, "comment" to s.comment) }
                .padding(vertical = 4.dp), verticalAlignment = Alignment.CenterVertically) {
                Text(s.utc, color = C.grey, fontSize = 11.sp, modifier = Modifier.width(38.dp))
                Text("%.1f".format(s.khz), color = Color.White, fontSize = 12.sp, modifier = Modifier.width(66.dp))
                Text(s.call, color = C.yellow, fontWeight = FontWeight.Bold, fontSize = 13.sp, modifier = Modifier.width(90.dp))
                Text(s.comment, color = C.grey, fontSize = 11.sp, maxLines = 1)
            }
        }
    }
}

// ---------------------------------------------------------------- elementy "panelu"
@Composable
fun Panel(content: @Composable ColumnScope.() -> Unit) {
    Column(Modifier.fillMaxWidth().clip(RoundedCornerShape(8.dp))
        .background(Brush.verticalGradient(listOf(C.metal1, C.metal2)))
        .border(1.dp, Color(0xFF0B0C0E), RoundedCornerShape(8.dp)).padding(9.dp), content = content)
}

@Composable
fun Label(t: String) = Text(t, color = C.cyan, fontSize = 11.sp, fontWeight = FontWeight.Bold, letterSpacing = 2.sp,
    modifier = Modifier.padding(bottom = 5.dp))

@Composable
fun Tag(t: String) = Text(t, color = Color.White, fontSize = 11.sp, fontWeight = FontWeight.Bold,
    modifier = Modifier.clip(RoundedCornerShape(2.dp)).background(Brush.verticalGradient(listOf(C.blueTop, C.blueBot)))
        .padding(horizontal = 5.dp, vertical = 1.dp))

@Composable
fun Ind(t: String, on: Boolean, bright: Boolean = false) = Text(t, fontSize = 11.sp, fontWeight = FontWeight.Bold,
    color = if (on || bright) Color.White else C.dim,
    modifier = Modifier.clip(RoundedCornerShape(2.dp)).background(if (on && !bright) Color(0xFF0B2D55) else Color(0xFF05080C))
        .border(1.dp, if (bright) Color(0xFF4B5A6A) else if (on) C.cyan else Color(0xFF2A3440), RoundedCornerShape(2.dp))
        .padding(horizontal = 5.dp, vertical = 1.dp))

@Composable
fun RxTx(tx: Boolean) = Text(if (tx) "TX" else "RX", fontSize = 12.sp, fontWeight = FontWeight.ExtraBold,
    color = if (tx) Color.White else C.green,
    modifier = Modifier.clip(RoundedCornerShape(2.dp)).background(if (tx) Color(0xFFC01010) else Color(0xFF0B3A1A))
        .padding(horizontal = 7.dp, vertical = 1.dp))

@Composable
fun RigButton(text: String, modifier: Modifier = Modifier, enabled: Boolean = true, selected: Boolean = false,
              primary: Boolean = false, onClick: () -> Unit) {
    val bg = when {
        selected || primary -> Brush.verticalGradient(listOf(Color(0xFF1F4F8F), Color(0xFF123466)))
        else -> Brush.verticalGradient(listOf(Color(0xFF3A3E44), Color(0xFF24272B), Color(0xFF1D2023)))
    }
    Box(modifier.heightIn(min = 40.dp).clip(RoundedCornerShape(5.dp)).background(bg)
        .border(1.dp, if (selected) C.cyan2.copy(alpha = .5f) else Color(0xFF0B0C0E), RoundedCornerShape(5.dp))
        .clickable(enabled = enabled) { onClick() }.padding(horizontal = 9.dp, vertical = 6.dp),
        contentAlignment = Alignment.Center) {
        Text(text, color = if (enabled) Color(0xFFE8ECEF) else Color(0xFF555B62), fontWeight = FontWeight.Bold, fontSize = 13.sp, maxLines = 1)
    }
}

/** Klawisz z pomarańczową diodą jak na panelu radia. */
@Composable
fun RigToggle(text: String, on: Boolean, modifier: Modifier = Modifier, onClick: () -> Unit) {
    Box(modifier.heightIn(min = 42.dp).clip(RoundedCornerShape(5.dp))
        .background(Brush.verticalGradient(listOf(Color(0xFF3A3E44), Color(0xFF24272B), Color(0xFF1D2023))))
        .border(1.dp, Color(0xFF0B0C0E), RoundedCornerShape(5.dp))
        .clickable { onClick() }
        .drawBehind {
            val w = 16.dp.toPx(); val h = 3.dp.toPx()
            drawRoundRect(if (on) C.orange else Color(0xFF3A2A1A), Offset((size.width - w) / 2, 3.dp.toPx()), Size(w, h),
                androidx.compose.ui.geometry.CornerRadius(h, h))
        }
        .padding(start = 9.dp, end = 9.dp, top = 10.dp, bottom = 6.dp), contentAlignment = Alignment.Center) {
        Text(text, color = Color(0xFFE8ECEF), fontWeight = FontWeight.Bold, fontSize = 13.sp, maxLines = 1)
    }
}

@Composable
fun CycleButton(label: String, value: String?, options: List<String>, modifier: Modifier, onPick: (String) -> Unit) {
    Column(modifier) {
        Text(label, color = C.cyan, fontSize = 10.sp, fontWeight = FontWeight.Bold)
        RigButton(value ?: "--", Modifier.fillMaxWidth(), enabled = options.isNotEmpty()) {
            val i = options.indexOf(value)
            onPick(options[(i + 1).mod(options.size)])
        }
    }
}

/** Głośność odsłuchu w telefonie, z podbiciem ponad 100%. Działa także bez połączonego radia. */
@Composable
fun UpdateNote(st: Map<String, Any?>) {
    val u = st["update"] as? org.json.JSONObject ?: return
    val v = u.optString("latest")
    if (!newerVersion(v, BuildConfig.VERSION_NAME)) return
    val ctx = LocalContext.current
    Text(tr("Jest nowa wersja TRX Remote: $v. Dotknij, aby otworzyć stronę.", "A new version of TRX Remote is available: $v. Tap to open the page."), color = C.cyan2, fontSize = 12.sp,
        modifier = Modifier.fillMaxWidth().clickable {
            try { ctx.startActivity(android.content.Intent(android.content.Intent.ACTION_VIEW, android.net.Uri.parse("https://github.com/SP3WRO/TRX_Console/releases/latest"))) } catch (_: Exception) {}
        }.padding(8.dp))
}

@Composable
fun ListenPanel(a: MainActivity) {
    val on by a.audioOn.collectAsState()
    val v by a.rxVolume.collectAsState()
    val st by a.client.state.collectAsState()
    UpdateNote(st)
    if (st.containsKey("rec")) Panel {
        val rec = st["rec"] == true
        val s = (st["rec_s"] as? Number)?.toInt() ?: 0
        Row(verticalAlignment = Alignment.CenterVertically) {
            RigToggle("REC", rec) { a.client.cmd("rec", "on" to !rec) }
            Spacer(Modifier.width(10.dp))
            Text(if (rec) tr("Nagrywa TRX Console  ", "TRX Console is recording  ") + "%d:%02d:%02d".format(s / 3600, s / 60 % 60, s % 60)
                else tr("Nagranie odbioru zapisze się na PC lub serwerze.", "The recording is saved on the PC or server."), color = C.grey, fontSize = 12.sp)
        }
    }
    if (!on) return
    Panel {
        Label(tr("ODSŁUCH W TELEFONIE", "PHONE LISTENING VOLUME"))
        Row(verticalAlignment = Alignment.CenterVertically) {
            Text("VOL", color = C.cyan, fontSize = 12.sp, fontWeight = FontWeight.Bold, modifier = Modifier.width(50.dp))
            Slider(value = v.toFloat(), valueRange = 0f..RxGain.MAX * 100, modifier = Modifier.weight(1f),
                colors = SliderDefaults.colors(thumbColor = C.cyan2, activeTrackColor = C.cyan, inactiveTrackColor = Color(0xFF0B0D10)),
                onValueChange = { a.setRxVolume((it / 10).roundToInt() * 10) },
                onValueChangeFinished = { a.setRxVolume(a.rxVolume.value, save = true) })
            Text("$v%", color = Color.White, fontSize = 13.sp, fontWeight = FontWeight.Bold,
                textAlign = TextAlign.End, modifier = Modifier.width(44.dp))
        }
        Text(tr("Tylko w tym telefonie. Powyżej 100% wzmacnia cichy sygnał; poziomy w radiu i na PC się nie zmieniają.",
            "On this phone only. Above 100% it boosts a quiet signal; radio and PC levels stay unchanged."), color = C.grey, fontSize = 11.sp)
    }
}

@Composable
fun LevelSlider(label: String, key: String, value: Double, min: Float, max: Float, c: RemoteClient, shown: String? = null) {
    var local by remember { mutableStateOf<Float?>(null) }
    var lastSent by remember { mutableStateOf(0L) }
    val v = local ?: value.toFloat()
    Row(verticalAlignment = Alignment.CenterVertically) {
        Text(label, color = C.cyan, fontSize = 12.sp, fontWeight = FontWeight.Bold, modifier = Modifier.width(50.dp))
        Slider(value = v.coerceIn(min, max), valueRange = min..max, modifier = Modifier.weight(1f),
            colors = SliderDefaults.colors(thumbColor = C.cyan2, activeTrackColor = C.cyan, inactiveTrackColor = Color(0xFF0B0D10)),
            onValueChange = {
                local = it
                val now = System.currentTimeMillis()
                if (now - lastSent > 90) { lastSent = now; c.cmd("level", "n" to key, "v" to it.roundToInt()) }
            },
            onValueChangeFinished = { local?.let { c.cmd("level", "n" to key, "v" to it.roundToInt()) }; local = null })
        Text(if (local == null && shown != null) shown else v.roundToInt().toString(), color = Color.White, fontSize = 13.sp, fontWeight = FontWeight.Bold,
            textAlign = TextAlign.End, modifier = Modifier.width(44.dp))
    }
}

@Composable
fun Field(value: String, onChange: (String) -> Unit, label: String, modifier: Modifier,
          kb: KeyboardType = KeyboardType.Text) {
    OutlinedTextField(value, onChange, label = { Text(label, fontSize = 11.sp) }, singleLine = true, modifier = modifier,
        keyboardOptions = KeyboardOptions(keyboardType = kb),
        colors = OutlinedTextFieldDefaults.colors(focusedBorderColor = C.cyan, unfocusedBorderColor = Color(0xFF3A3E43),
            focusedTextColor = Color.White, unfocusedTextColor = Color.White))
}


// ---------------------------------------------------------------- FM / przemiennik i pamięci radia
@Composable
fun FmMemPanel(a: MainActivity, st: Map<String, Any?>, p: Profile) {
    val c = a.client
    val mems by c.memories.collectAsState()
    val busy by c.toolBusy.collectAsState()
    val shift = (st["rpt_shift"] as? Number)?.toInt() ?: 0
    val tm = (st["tone_mode"] as? Number)?.toInt() ?: 0
    val tone = (st["tone"] as? Number)?.toInt() ?: 0
    var pickTone by remember { mutableStateOf(false) }
    if (pickTone) ToneDialog(tone) { i ->
        pickTone = false
        if (i != null) c.tool("cat_item_set", "id" to (if (p.model == "FT-991") "cn991" else "cn"), "v" to i.toString())
    }
    val tmNames = if (p.ik) listOf("OFF", "TSQL", "TONE") + (if (p.dcs) listOf("DTCS") else emptyList())
        else if (p.model == "FT-991A") listOf("OFF", "TSQ", "ENC", "DCS", "DCS ENC")
        else if (p.dcs) listOf("OFF", "TSQ", "ENC", "DCS") else listOf("OFF", "TSQ", "ENC")
    Panel {
        Row(verticalAlignment = Alignment.CenterVertically) {
            Label(tr("FM / PAMIĘCI RADIA", "FM / RADIO MEMORIES")); Spacer(Modifier.weight(1f))
            Text(tr("kanał ${st["mem_ch"] ?: "—"} · ${st["vfo_mem"] ?: "VFO"}", "channel ${st["mem_ch"] ?: "—"} · ${st["vfo_mem"] ?: "VFO"}"), color = C.grey, fontSize = 11.sp)
        }
        if (p.cap("rpt") || p.cap("tone")) Row(horizontalArrangement = Arrangement.spacedBy(5.dp)) {
            if (p.cap("rpt")) RigButton("SHIFT " + listOf("SIMP", "+", "−")[shift.coerceIn(0, 2)], Modifier.weight(1f)) {
                c.tool("cat_item_set", "id" to "os", "v" to ((shift + 1) % 3).toString())
            }
            if (p.cap("tone")) RigButton(tr("TON ", "TONE ") + tmNames.getOrElse(tm) { "?" }, Modifier.weight(1f)) {
                c.tool("cat_item_set", "id" to "ct", "v" to ((tm + 1) % tmNames.size).toString())
            }
            if (p.cap("tone")) RigButton("%.1f Hz".format(TONES.getOrElse(tone) { 0.0 }), Modifier.weight(1f)) { pickTone = true }
        }
        Spacer(Modifier.height(5.dp))
        if (p.cap("mem_ch")) Row(horizontalArrangement = Arrangement.spacedBy(5.dp)) {
            RigButton("V/M", Modifier.weight(1f)) { c.tool("cat_item_set", "id" to "vm") }
            RigButton("CH ▼", Modifier.weight(1f)) { c.tool("cat_item_set", "id" to "chd") }
            RigButton("CH ▲", Modifier.weight(1f)) { c.tool("cat_item_set", "id" to "chu") }
            if (p.cap("mem_read")) RigButton(busy ?: tr("ODCZYTAJ", "READ"), Modifier.weight(1.4f), enabled = busy == null) { c.readMemories() }
        }
        if (p.caps.optBoolean("dt")) {
            Spacer(Modifier.height(5.dp))
            RigButton(tr("ZEGAR RADIA ← PC", "RADIO CLOCK ← PC"), Modifier.fillMaxWidth()) {
                val tz = java.util.TimeZone.getDefault().getOffset(System.currentTimeMillis()) / 60000
                c.tool("clock_sync", "tz" to tz) { data, err ->
                    c.message.value = err ?: tr("Zegar radia ustawiony", "Radio clock set")
                }
            }
        }
        mems.forEach { m ->
            Row(Modifier.fillMaxWidth().clickable { c.tool("mem_recall", "ch" to m.ch) }.padding(vertical = 5.dp),
                verticalAlignment = Alignment.CenterVertically) {
                Text(m.ch, color = C.cyan2, fontWeight = FontWeight.Bold, fontSize = 13.sp, modifier = Modifier.width(if (m.ch.length > 4) 64.dp else 44.dp))
                Text(m.name.ifBlank { "—" }, color = Color.White, fontSize = 13.sp, modifier = Modifier.weight(1f), maxLines = 1)
                Text(fmtFreq(m.freq), color = C.yellow, fontSize = 13.sp)
                Spacer(Modifier.width(6.dp))
                Text(m.mode + (if (m.shift == 1) " +" else if (m.shift == 2) " −" else "") +
                    (m.ctcss?.let { if (m.toneMode in 1..2) " T%.1f".format(it) else "" } ?: ""),
                    color = C.grey, fontSize = 11.sp, modifier = Modifier.widthIn(min = 70.dp), textAlign = TextAlign.End)
            }
        }
    }
}

val TONES = listOf(67.0, 69.3, 71.9, 74.4, 77.0, 79.7, 82.5, 85.4, 88.5, 91.5, 94.8, 97.4, 100.0, 103.5, 107.2, 110.9, 114.8,
    118.8, 123.0, 127.3, 131.8, 136.5, 141.3, 146.2, 151.4, 156.7, 159.8, 162.2, 165.5, 167.9, 171.3, 173.8, 177.3, 179.9,
    183.5, 186.2, 189.9, 192.8, 196.6, 199.5, 203.5, 206.5, 210.7, 218.1, 225.7, 229.1, 233.6, 241.8, 250.3, 254.1)
