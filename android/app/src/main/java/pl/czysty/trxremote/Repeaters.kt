@file:OptIn(ExperimentalLayoutApi::class)

package pl.czysty.trxremote

import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.*
import androidx.compose.foundation.lazy.grid.GridCells
import androidx.compose.foundation.lazy.grid.LazyVerticalGrid
import androidx.compose.foundation.lazy.grid.itemsIndexed
import androidx.compose.material3.AlertDialog
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.runtime.*
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import org.json.JSONArray
import org.json.JSONObject

/** Nazwa stacji przysłana przez PC (kanał pamięci radia albo przemiennik z listy). */
data class StationName(val name: String, val detail: String, val input: Boolean)

fun stationName(v: Any?): StationName? {
    val o = v as? JSONObject ?: return null
    fun s(k: String) = if (o.isNull(k)) "" else o.optString(k)
    val bits = mutableListOf<String>()
    if (s("ch").isNotBlank()) bits += tr("k. ", "ch. ") + s("ch")
    if (s("call").isNotBlank()) bits += s("call")
    if (s("qth").isNotBlank()) bits += s("qth")
    if (!o.isNull("km")) bits += "%.0f km".format(o.optDouble("km"))
    if (s("mode").isNotBlank()) bits += s("mode")
    if (o.optInt("more") > 0) bits += "+" + o.optInt("more")
    return StationName(s("name"), bits.joinToString(" · "), s("side") == "in")
}

@Composable
fun StationLabel(v: Any?, modifier: Modifier = Modifier, size: Int = 17) {
    val n = stationName(v) ?: return
    Row(modifier, verticalAlignment = Alignment.CenterVertically) {
        if (n.name.isNotBlank()) Text(n.name, color = C.yellow, fontWeight = FontWeight.Bold, fontSize = size.sp, maxLines = 1,
            overflow = TextOverflow.Ellipsis, modifier = Modifier.weight(1f, fill = false))
        Spacer(Modifier.width(6.dp))
        Text((if (n.input) tr("WEJŚCIE · ", "INPUT · ") else "") + n.detail, color = if (n.input) C.orange else Color(0xFFC9D3DD),
            fontSize = (size - 5).coerceAtLeast(10).sp, maxLines = 1, overflow = TextOverflow.Ellipsis, modifier = Modifier.weight(1f, fill = false))
    }
}

private val RB = listOf("10", "6", "4", "2", "70cm", "23cm")

/** Lista przemienników z PC (przemienniki.net): dotknięcie stroi radio, ustawia przesunięcie i ton. */
@Composable
fun RepeatersPanel(a: MainActivity, p: Profile, startOpen: Boolean = false) {
    val c = a.client
    val have = p.bands.map { it.name }.filter { it in RB }
    if (have.isEmpty() || "FM" !in p.modes) return
    var open by remember { mutableStateOf(startOpen) }
    var bands by remember(p.model) { mutableStateOf(have.filter { it == "2" || it == "70cm" }.ifEmpty { have }.toSet()) }
    var km by remember { mutableIntStateOf(60) }
    var q by remember { mutableStateOf("") }
    var items by remember { mutableStateOf<List<JSONObject>>(emptyList()) }
    var note by remember { mutableStateOf("") }

    fun load() {
        note = tr("Pobieram listę z PC…", "Getting the list from the PC…")
        c.tool("rpt_list", "bands" to JSONArray(bands.toList()), "max_km" to km, "q" to q) { data, err ->
            val o = data as? JSONObject
            if (err != null || o == null) { note = err ?: tr("Brak odpowiedzi", "No reply"); return@tool }
            val arr = o.optJSONArray("items") ?: JSONArray()
            items = (0 until minOf(arr.length(), 60)).map { arr.getJSONObject(it) }
            note = when {
                o.optInt("total") == 0 -> tr("Brak listy na PC. Pobierz ją w TRX Console: RADIO → Przemienniki.", "There is no list on the PC. Download it in TRX Console: RADIO → Repeaters.")
                o.optString("center").isEmpty() -> tr("Wpisz lokator w TRX Console (Ustawienia → Przemienniki), żeby widzieć odległości.", "Enter your locator in TRX Console (Settings → Repeaters) to see distances.")
                items.isEmpty() -> tr("Nic nie znaleziono – zwiększ odległość albo zmień pasmo.", "Nothing found – increase the distance or change the band.")
                else -> tr("Znaleziono ${o.optInt("shown")}. Dotknij, aby dostroić radio.", "Found: ${o.optInt("shown")}. Tap to tune the radio.")
            }
        }
    }

    LaunchedEffect(p.model) { if (open) load() }
    Panel {
        Row(verticalAlignment = Alignment.CenterVertically) {
            Label(tr("PRZEMIENNIKI", "REPEATERS")); Spacer(Modifier.weight(1f))
            RigButton(if (open) tr("ZWIŃ", "HIDE") else tr("POKAŻ", "SHOW")) { open = !open; if (open) load() }
        }
        if (!open) return@Panel
        FlowRow(horizontalArrangement = Arrangement.spacedBy(5.dp), verticalArrangement = Arrangement.spacedBy(5.dp)) {
            have.forEach { b ->
                RigToggle(if (b.endsWith("cm")) b else "$b m", b in bands) {
                    bands = if (b in bands) bands - b else bands + b
                    if (bands.isEmpty()) { items = emptyList(); note = tr("Wybierz pasmo.", "Choose a band.") } else load()
                }
            }
            RigButton("do $km km") { val l = listOf(30, 60, 100, 200); km = l[(l.indexOf(km) + 1) % l.size]; load() }
        }
        Row(verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(6.dp)) {
            Field(q, { q = it.take(20) }, tr("znak lub miejscowość", "call or town"), Modifier.weight(1f))
            RigButton(tr("SZUKAJ", "SEARCH")) { load() }
        }
        if (note.isNotBlank()) Text(note, color = C.grey, fontSize = 11.sp, modifier = Modifier.padding(vertical = 4.dp))
        items.forEach { r ->
            Row(Modifier.fillMaxWidth().clickable {
                c.tool("rpt_tune", "id" to r.optInt("id")) { d, err ->
                    val warn = (d as? JSONObject)?.optString("warn").orEmpty()
                    if (err != null) c.message.value = err
                    else if (warn.isNotEmpty()) c.message.value = tr("$warn. Popraw to na PC: RADIO → Pamięci radia.", "$warn. Correct it on the PC: RADIO → Radio memories.")
                }
            }.padding(vertical = 6.dp), verticalAlignment = Alignment.CenterVertically) {
                Text(r.optString("call"), color = C.yellow, fontWeight = FontWeight.Bold, fontSize = 14.sp, modifier = Modifier.width(72.dp), maxLines = 1)
                Column(Modifier.weight(1f)) {
                    Text(if (r.isNull("qth")) "" else r.optString("qth"), color = Color.White, fontSize = 12.sp, maxLines = 1, overflow = TextOverflow.Ellipsis)
                    Text(if (r.isNull("dist_km")) "" else "%.0f km".format(r.optDouble("dist_km")), color = C.grey, fontSize = 11.sp)
                }
                Column(horizontalAlignment = Alignment.End) {
                    Text(fmtFreq(r.optLong("out_hz")), color = Color.White, fontSize = 13.sp, fontWeight = FontWeight.Bold)
                    val off = r.optLong("offset_hz") / 1e6
                    val sh = when (r.optInt("shift")) { 1 -> "+%.1f".format(off); 2 -> "−%.1f".format(off); else -> "simp" }
                    Text(sh + if (r.isNull("ctcss")) "" else "  T%.1f".format(r.optDouble("ctcss")), color = C.grey, fontSize = 11.sp)
                }
            }
        }
    }
}

/** Wybór tonu CTCSS z siatki zamiast klikania po kolei. */
@Composable
fun ToneDialog(current: Int, onPick: (Int?) -> Unit) {
    AlertDialog(onDismissRequest = { onPick(null) }, title = { Text(tr("Ton CTCSS [Hz]", "CTCSS tone [Hz]")) },
        confirmButton = { TextButton(onClick = { onPick(null) }) { Text(tr("Zamknij", "Close")) } },
        text = {
            LazyVerticalGrid(GridCells.Adaptive(64.dp), Modifier.heightIn(max = 420.dp),
                horizontalArrangement = Arrangement.spacedBy(5.dp), verticalArrangement = Arrangement.spacedBy(5.dp)) {
                itemsIndexed(TONES) { i, t -> RigButton("%.1f".format(t), selected = i == current) { onPick(i) } }
            }
        })
}
