package pl.czysty.trxremote

import android.content.Context
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.setValue
import java.util.Locale

/** Język aplikacji: polski albo angielski. Domyślnie jak w telefonie, przycisk na ekranie połączenia go zmienia. */
object Lang {
    var en by mutableStateOf(!isPolish())
        private set
    val code get() = if (en) "en" else "pl"

    private fun isPolish() = Locale.getDefault().language == "pl"

    fun load(c: Context) {
        en = when (c.getSharedPreferences("trx", Context.MODE_PRIVATE).getString("lang", "")) {
            "pl" -> false
            "en" -> true
            else -> !isPolish()
        }
    }

    fun set(c: Context, english: Boolean) {
        en = english
        c.getSharedPreferences("trx", Context.MODE_PRIVATE).edit().putString("lang", code).apply()
    }
}

fun tr(pl: String, en: String) = if (Lang.en) en else pl

private val MANIFEST_PL = listOf(
    "Programy TRX Console i TRX Remote są darmowe i takie pozostaną.",
    "Krótkofalarstwo opiera się na dzieleniu się wiedzą i pracą. Budujemy przemienniki, opisujemy anteny, pomagamy nowym kolegom i koleżankom w eterze i nie wystawiamy za to rachunków. Programy dla krótkofalowców powinny powstawać w tym samym duchu.",
    "Dlatego uważam, że aplikacje dla krótkofalowców powinny być zawsze darmowe: dla każdego, z wszystkimi funkcjami, bez płatnych wersji i bez opłat za odblokowanie radia.",
    "Korzystaj, przekaż dalej, zgłoś błąd, a jeśli sam coś zbudujesz, podziel się tym za darmo.",
    "73 de SP3WRO")
private val MANIFEST_EN = listOf(
    "TRX Console and TRX Remote are free and will stay free.",
    "Amateur radio is built on sharing knowledge and work. We build repeaters, describe antennas and help newcomers on the air, and we do not send anyone a bill for it. Software for radio amateurs should be made in the same spirit.",
    "That is why I believe apps for radio amateurs should always be free: for everyone, with every function, with no paid versions and no fees to unlock a radio.",
    "Use it, pass it on, report a bug, and if you build something yourself, share it for free.",
    "73 de SP3WRO")
val manifest get() = if (Lang.en) MANIFEST_EN else MANIFEST_PL
