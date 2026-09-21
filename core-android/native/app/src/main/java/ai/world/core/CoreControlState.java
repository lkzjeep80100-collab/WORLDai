package ai.world.core;

import android.content.Context;
import android.content.SharedPreferences;

final class CoreControlState {
    private static final String PREFS = "core_control";
    private static final String KEY_ACTIONS_ENABLED = "actions_enabled";

    private CoreControlState() {
    }

    static boolean actionsEnabled(Context context) {
        return prefs(context).getBoolean(KEY_ACTIONS_ENABLED, true);
    }

    static boolean setActionsEnabled(Context context, boolean enabled) {
        prefs(context)
                .edit()
                .putBoolean(KEY_ACTIONS_ENABLED, enabled)
                .apply();
        return enabled;
    }

    static boolean toggleActionsEnabled(Context context) {
        return setActionsEnabled(context, !actionsEnabled(context));
    }

    private static SharedPreferences prefs(Context context) {
        return context.getSharedPreferences(PREFS, Context.MODE_PRIVATE);
    }
}
