package pl.czysty.trxremote

import android.content.Context
import android.net.wifi.WifiManager
import org.json.JSONObject
import java.net.DatagramPacket
import java.net.DatagramSocket
import java.net.InetAddress
import java.net.SocketTimeoutException

data class Found(val host: String, val port: Int, val name: String, val model: String)

/** Wysyła "TRXCONSOLE?" broadcastem na UDP 7399 i zbiera odpowiedzi programów TRX Console w sieci. */
object Discovery {
    fun scan(ctx: Context, timeoutMs: Int = 1500): List<Found> {
        val wifi = ctx.applicationContext.getSystemService(Context.WIFI_SERVICE) as WifiManager
        val lock = wifi.createMulticastLock("trx-discovery").apply { setReferenceCounted(false); acquire() }
        val out = LinkedHashMap<String, Found>()
        try {
            DatagramSocket().use { sock ->
                sock.broadcast = true
                sock.soTimeout = 250
                val msg = "TRXCONSOLE?".toByteArray()
                val targets = mutableListOf(InetAddress.getByName("255.255.255.255"))
                subnetBroadcast(wifi)?.let { targets.add(it) }
                val end = System.currentTimeMillis() + timeoutMs
                var lastSend = 0L
                val buf = ByteArray(1024)
                while (System.currentTimeMillis() < end) {
                    if (System.currentTimeMillis() - lastSend > 500) {
                        for (t in targets) try { sock.send(DatagramPacket(msg, msg.size, t, 7399)) } catch (_: Exception) {}
                        lastSend = System.currentTimeMillis()
                    }
                    try {
                        val p = DatagramPacket(buf, buf.size)
                        sock.receive(p)
                        val o = JSONObject(String(p.data, 0, p.length))
                        if (o.optString("app") == "TRXConsole") {
                            val h = p.address.hostAddress ?: continue
                            out[h] = Found(h, o.optInt("port", 7800), o.optString("name"), o.optString("model"))
                        }
                    } catch (_: SocketTimeoutException) {
                    } catch (_: Exception) {}
                }
            }
        } finally {
            lock.release()
        }
        return out.values.toList()
    }

    @Suppress("DEPRECATION")
    private fun subnetBroadcast(wifi: WifiManager): InetAddress? {
        val dhcp = wifi.dhcpInfo ?: return null
        if (dhcp.ipAddress == 0) return null
        val mask = if (dhcp.netmask != 0) dhcp.netmask else 0x00ffffff
        val bc = (dhcp.ipAddress and mask) or mask.inv()
        val q = ByteArray(4) { k -> ((bc shr (k * 8)) and 0xff).toByte() }
        return InetAddress.getByAddress(q)
    }
}
