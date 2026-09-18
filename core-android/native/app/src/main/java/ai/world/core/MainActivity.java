package ai.world.core;

import android.Manifest;
import android.app.Activity;
import android.content.ClipData;
import android.content.ClipboardManager;
import android.content.Intent;
import android.content.pm.PackageManager;
import android.graphics.Typeface;
import android.os.Build;
import android.os.Bundle;
import android.provider.Settings;
import android.view.View;
import android.widget.Button;
import android.widget.LinearLayout;
import android.widget.TextView;

public final class MainActivity extends Activity {
    private TextView status;
    private TextView pairingCode;

    @Override
    protected void onCreate(Bundle savedInstanceState) {
        super.onCreate(savedInstanceState);
        requestNotificationPermission();
        startKeepAlive();
        setContentView(buildUi());
    }

    @Override
    protected void onResume() {
        super.onResume();
        refreshStatus();
        refreshPairingCode();
    }

    private View buildUi() {
        LinearLayout root = new LinearLayout(this);
        root.setOrientation(LinearLayout.VERTICAL);
        root.setPadding(48, 64, 48, 48);
        TextView title = new TextView(this);
        title.setText("CORE Android Bridge");
        title.setTextSize(28f);
        title.setTypeface(Typeface.DEFAULT_BOLD);
        root.addView(title);

        TextView body = new TextView(this);
        body.setText(
                "Pont local Android pour CORE. " +
                "Aucun shell arbitraire n'est exposé.\n\n" +
                "Transport: 127.0.0.1:8765"
        );
        body.setTextSize(16f);
        body.setPadding(0, 24, 0, 24);
        root.addView(body);

        status = new TextView(this);
        status.setTextSize(18f);
        root.addView(status);

        Button accessibility = new Button(this);
        accessibility.setText("Ouvrir les réglages d'accessibilité");
        accessibility.setOnClickListener(v ->
                startActivity(new Intent(Settings.ACTION_ACCESSIBILITY_SETTINGS))
        );
        root.addView(accessibility);

        Button battery = new Button(this);
        battery.setText("Réglages batterie / arrière-plan");
        battery.setOnClickListener(v ->
                startActivity(
                        new Intent(
                                Settings.ACTION_IGNORE_BATTERY_OPTIMIZATION_SETTINGS
                        )
                )
        );
        root.addView(battery);

        TextView pairLabel = new TextView(this);
        pairLabel.setText("Code d'association local (5 minutes) :");
        pairLabel.setPadding(0, 32, 0, 8);
        root.addView(pairLabel);
        pairingCode = new TextView(this);
        pairingCode.setTextSize(30f);
        pairingCode.setTypeface(Typeface.MONOSPACE, Typeface.BOLD);
        root.addView(pairingCode);

        Button copy = new Button(this);
        copy.setText("Copier le code");
        copy.setOnClickListener(v -> {
            ClipboardManager clipboard =
                    (ClipboardManager) getSystemService(CLIPBOARD_SERVICE);
            clipboard.setPrimaryClip(
                    ClipData.newPlainText(
                            "CORE pairing code",
                            pairingCode.getText().toString()
                    )
            );
        });
        root.addView(copy);

        Button refresh = new Button(this);
        refresh.setText("Nouveau code");
        refresh.setOnClickListener(v -> refreshPairingCode());
        root.addView(refresh);

        TextView note = new TextView(this);
        note.setPadding(0, 28, 0, 0);
        note.setText(
                "Le code sert uniquement à associer Termux à ce bridge. " +
                "Le jeton permanent reste stocké localement."
        );
        root.addView(note);
        return root;
    }

    private void requestNotificationPermission() {
        if (
                Build.VERSION.SDK_INT >= 33
                && checkSelfPermission(Manifest.permission.POST_NOTIFICATIONS)
                != PackageManager.PERMISSION_GRANTED
        ) {
            requestPermissions(
                    new String[]{Manifest.permission.POST_NOTIFICATIONS},
                    2001
            );
        }
    }

    private void startKeepAlive() {
        Intent intent = new Intent(this, CoreKeepAliveService.class);
        try {
            startForegroundService(intent);
        } catch (RuntimeException ignored) {
            // UI remains usable; status will expose whether the bridge is active.
        }
    }

    private void refreshStatus() {
        boolean active = CoreAccessibilityService.isConnected();
        boolean persistent = CoreKeepAliveService.isRunning();
        status.setText(
                "Service d'accessibilité : "
                        + (active ? "ACTIF" : "INACTIF")
                        + "\nService persistant : "
                        + (persistent ? "ACTIF" : "INACTIF")
        );
    }

    private void refreshPairingCode() {
        TokenStore.getOrCreateToken(this);
        pairingCode.setText(TokenStore.refreshPairingCode(this));
    }
}
