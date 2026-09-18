package ai.world.core;

import android.content.BroadcastReceiver;
import android.content.Context;
import android.content.Intent;

public final class CoreBootReceiver extends BroadcastReceiver {
    @Override
    public void onReceive(Context context, Intent intent) {
        String action = intent == null ? null : intent.getAction();
        if (!Intent.ACTION_BOOT_COMPLETED.equals(action)
                && !Intent.ACTION_MY_PACKAGE_REPLACED.equals(action)) {
            return;
        }

        Intent keepAlive = new Intent(
                context,
                CoreKeepAliveService.class
        );
        try {
            context.startForegroundService(keepAlive);
        } catch (RuntimeException ignored) {
            // Android may defer background starts on vendor firmware.
            // Opening CORE Android Bridge remains the explicit fallback.
        }
    }
}
