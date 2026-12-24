package pl.czysty.trxremote

import android.app.Notification
import android.app.NotificationChannel
import android.app.NotificationManager
import android.app.PendingIntent
import android.app.Service
import android.content.Context
import android.content.Intent
import android.content.pm.ServiceInfo
import android.net.wifi.WifiManager
import android.os.Build
import android.os.IBinder
import android.os.PowerManager
import androidx.core.app.NotificationCompat
import androidx.core.app.ServiceCompat
import androidx.core.content.ContextCompat

/**
 * Podtrzymuje odsłuch radia przy zgaszonym ekranie: powiadomienie + blokady procesora i Wi-Fi.
 * Tylko odbiór – nadawanie zawsze kończy się po zejściu aplikacji z ekranu.
 */
class ListenService : Service() {
    private var wake: PowerManager.WakeLock? = null
    private var wifi: WifiManager.WifiLock? = null

    override fun onBind(i: Intent?): IBinder? = null

    override fun onStartCommand(intent: Intent?, flags: Int, startId: Int): Int {
        val nm = getSystemService(NotificationManager::class.java)
        nm.createNotificationChannel(NotificationChannel(CH, tr("Odsłuch radia", "Radio audio"), NotificationManager.IMPORTANCE_LOW))
        val open = PendingIntent.getActivity(this, 0,
            Intent(this, MainActivity::class.java).addFlags(Intent.FLAG_ACTIVITY_SINGLE_TOP), PendingIntent.FLAG_IMMUTABLE)
        val n: Notification = NotificationCompat.Builder(this, CH)
            .setSmallIcon(android.R.drawable.ic_lock_silent_mode_off)
            .setContentTitle(tr("TRX Remote – odsłuch radia", "TRX Remote – radio audio"))
            .setContentText(tr("Dotknij, aby wrócić do panelu", "Tap to return to the panel"))
            .setContentIntent(open).setOngoing(true).build()
        try {
            ServiceCompat.startForeground(this, 1, n,
                if (Build.VERSION.SDK_INT >= 29) ServiceInfo.FOREGROUND_SERVICE_TYPE_MEDIA_PLAYBACK else 0)
        } catch (e: Exception) { stopSelf(); return START_NOT_STICKY }
        if (wake == null) {
            wake = getSystemService(PowerManager::class.java)
                .newWakeLock(PowerManager.PARTIAL_WAKE_LOCK, "trxremote:listen").apply { acquire(12 * 3600_000L) }
            @Suppress("DEPRECATION")
            wifi = (applicationContext.getSystemService(Context.WIFI_SERVICE) as WifiManager)
                .createWifiLock(WifiManager.WIFI_MODE_FULL_HIGH_PERF, "trxremote:listen").apply { acquire() }
        }
        return START_NOT_STICKY
    }

    override fun onDestroy() {
        try { wake?.release() } catch (_: Exception) {}
        try { wifi?.release() } catch (_: Exception) {}
        wake = null; wifi = null
        super.onDestroy()
    }

    companion object {
        private const val CH = "listen"
        fun set(ctx: Context, on: Boolean) {
            val i = Intent(ctx, ListenService::class.java)
            try { if (on) ContextCompat.startForegroundService(ctx, i) else ctx.stopService(i) } catch (_: Exception) {}
        }
    }
}
