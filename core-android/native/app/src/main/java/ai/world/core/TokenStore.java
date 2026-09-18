package ai.world.core;

import android.content.Context;
import android.content.SharedPreferences;
import android.util.Base64;

import java.nio.charset.StandardCharsets;
import java.security.MessageDigest;
import java.security.SecureRandom;
import java.util.Locale;

final class TokenStore {
    static final String PREFS = "core_bridge";
    static final String KEY_TOKEN = "bridge_token";
    static final String KEY_PAIR_CODE = "pair_code";
    static final String KEY_PAIR_EXPIRY = "pair_expiry";
    static final String KEY_PAIR_ATTEMPTS = "pair_attempts";
    private static final long PAIR_TTL_MS = 5 * 60 * 1000L;
    private static final int MAX_PAIR_ATTEMPTS = 8;

    private TokenStore() {}

    static SharedPreferences prefs(Context context) {
        return context.getSharedPreferences(PREFS, Context.MODE_PRIVATE);
    }

    static String getOrCreateToken(Context context) {
        SharedPreferences prefs = prefs(context);
        String existing = prefs.getString(KEY_TOKEN, null);
        if (existing != null && !existing.isEmpty()) {
            return existing;
        }
        byte[] raw = new byte[32];
        new SecureRandom().nextBytes(raw);
        String token = Base64.encodeToString(
                raw,
                Base64.NO_WRAP | Base64.URL_SAFE
        );
        prefs.edit().putString(KEY_TOKEN, token).apply();
        return token;
    }

    static String refreshPairingCode(Context context) {
        int value = 100000 + new SecureRandom().nextInt(900000);
        String code = String.format(Locale.US, "%06d", value);
        prefs(context).edit()
                .putString(KEY_PAIR_CODE, code)
                .putLong(KEY_PAIR_EXPIRY, System.currentTimeMillis() + PAIR_TTL_MS)
                .putInt(KEY_PAIR_ATTEMPTS, 0)
                .apply();
        return code;
    }

    static boolean consumePairingCode(Context context, String candidate) {
        SharedPreferences prefs = prefs(context);
        String expected = prefs.getString(KEY_PAIR_CODE, null);
        long expiry = prefs.getLong(KEY_PAIR_EXPIRY, 0L);
        int attempts = prefs.getInt(KEY_PAIR_ATTEMPTS, 0);
        if (
                expected == null
                        || System.currentTimeMillis() > expiry
                        || attempts >= MAX_PAIR_ATTEMPTS
        ) {
            return false;
        }

        boolean ok = secureEquals(expected, candidate);
        SharedPreferences.Editor editor = prefs.edit();
        if (ok) {
            editor.remove(KEY_PAIR_CODE)
                    .remove(KEY_PAIR_EXPIRY)
                    .remove(KEY_PAIR_ATTEMPTS);
        } else {
            int next = attempts + 1;
            editor.putInt(KEY_PAIR_ATTEMPTS, next);
            if (next >= MAX_PAIR_ATTEMPTS) {
                editor.remove(KEY_PAIR_CODE)
                        .remove(KEY_PAIR_EXPIRY);
            }
        }
        editor.apply();
        return ok;
    }

    static boolean validToken(Context context, String candidate) {
        String expected = getOrCreateToken(context);
        return secureEquals(expected, candidate);
    }

    private static boolean secureEquals(String left, String right) {
        if (left == null || right == null) {
            return false;
        }
        return MessageDigest.isEqual(
                left.getBytes(StandardCharsets.UTF_8),
                right.getBytes(StandardCharsets.UTF_8)
        );
    }
}
