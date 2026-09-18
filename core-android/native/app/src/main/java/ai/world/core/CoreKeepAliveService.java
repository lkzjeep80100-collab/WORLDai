package ai.world.core;

import android.app.Notification;
import android.app.NotificationChannel;
import android.app.NotificationManager;
import android.app.PendingIntent;
import android.app.Service;
import android.content.Intent;
import android.content.pm.ServiceInfo;
import android.os.Build;
import android.os.Handler;
import android.os.IBinder;
import android.os.Looper;
import android.util.Log;

public final class CoreKeepAliveService extends Service {
    private static final String CHANNEL_ID = "core_runtime";
    private static final String TAG = "COREKeepAlive";
    private static final int NOTIFICATION_ID = 4101;
    private static final long WATCHDOG_MS = 5000L;
    private static volatile boolean RUNNING;

    static boolean isRunning() {
        return RUNNING;
    }

    private final Handler main = new Handler(Looper.getMainLooper());
    private final Runnable watchdog = new Runnable() {
        @Override
        public void run() {
            CoreAccessibilityService.ensureBridgeAlive();
            main.postDelayed(this, WATCHDOG_MS);
        }
    };
    @Override
    public void onCreate() {
        super.onCreate();
        RUNNING = true;
        createChannel();
        Notification notification = buildNotification();
        if (Build.VERSION.SDK_INT >= 34) {
            startForeground(
                    NOTIFICATION_ID,
                    notification,
                    ServiceInfo.FOREGROUND_SERVICE_TYPE_SPECIAL_USE
            );
        } else {
            startForeground(NOTIFICATION_ID, notification);
        }
        main.post(watchdog);
    }

    @Override
    public int onStartCommand(Intent intent, int flags, int startId) {
        CoreAccessibilityService.ensureBridgeAlive();
        return START_STICKY;
    }

    @Override
    public void onDestroy() {
        RUNNING = false;
        main.removeCallbacks(watchdog);
        super.onDestroy();
    }
    @Override
    public IBinder onBind(Intent intent) {
        return null;
    }

    private void createChannel() {
        if (Build.VERSION.SDK_INT < Build.VERSION_CODES.O) {
            return;
        }
        NotificationChannel channel = new NotificationChannel(
                CHANNEL_ID,
                "CORE runtime",
                NotificationManager.IMPORTANCE_LOW
        );
        channel.setDescription(
                "Keeps the local CORE Android bridge available while enabled."
        );
        NotificationManager manager = getSystemService(
                NotificationManager.class
        );
        manager.createNotificationChannel(channel);
    }

    private Notification buildNotification() {
        Intent open = new Intent(this, MainActivity.class);
        open.addFlags(
                Intent.FLAG_ACTIVITY_NEW_TASK
                        | Intent.FLAG_ACTIVITY_CLEAR_TOP
        );
        PendingIntent pending = PendingIntent.getActivity(
                this,
                0,
                open,
                PendingIntent.FLAG_UPDATE_CURRENT
                        | PendingIntent.FLAG_IMMUTABLE
        );

        return new Notification.Builder(this, CHANNEL_ID)
                .setContentTitle("CORE Android actif")
                .setContentText(
                        "Bridge local protégé et surveillance du runtime actifs"
                )
                .setSmallIcon(android.R.drawable.ic_dialog_info)
                .setContentIntent(pending)
                .setOngoing(true)
                .setCategory(Notification.CATEGORY_SERVICE)
                .build();
    }
}
