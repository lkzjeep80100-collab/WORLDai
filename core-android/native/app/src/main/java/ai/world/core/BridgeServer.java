package ai.world.core;

import org.json.JSONObject;

import java.io.BufferedReader;
import java.io.BufferedWriter;
import java.io.InputStreamReader;
import java.io.OutputStreamWriter;
import java.net.InetAddress;
import java.net.InetSocketAddress;
import java.net.ServerSocket;
import java.net.Socket;
import java.nio.charset.StandardCharsets;

import android.util.Log;

final class BridgeServer {
    static final int PORT = 8765;
    private static final int MAX_REQUEST_CHARS = 2 * 1024 * 1024;
    private static final String TAG = "COREBridge";

    private final CoreAccessibilityService service;
    private volatile boolean running;
    private ServerSocket server;
    private Thread thread;

    BridgeServer(CoreAccessibilityService service) {
        this.service = service;
    }

    synchronized void start() {
        if (running) {
            return;
        }
        running = true;
        thread = new Thread(this::serve, "core-native-bridge");
        thread.start();
    }

    synchronized boolean isRunning() {
        return running && thread != null && thread.isAlive();
    }

    synchronized void stop() {
        running = false;
        try {
            if (server != null) {
                server.close();
            }
        } catch (Exception ignored) {
        }
    }

    private void serve() {
        try {
            server = new ServerSocket();
            server.setReuseAddress(true);
            server.bind(
                    new InetSocketAddress(
                            InetAddress.getByName("127.0.0.1"),
                            PORT
                    )
            );
            while (running) {
                try (Socket client = server.accept()) {
                    client.setSoTimeout(7000);
                    handleClient(client);
                } catch (Exception exc) {
                    if (running) {
                        Log.w(TAG, "Client request failed", exc);
                    }
                }
            }
        } catch (Exception exc) {
            Log.e(TAG, "Bridge server failed", exc);
        } finally {
            running = false;
            server = null;
        }
    }

    private void handleClient(Socket client) throws Exception {
        BufferedReader reader = new BufferedReader(
                new InputStreamReader(
                        client.getInputStream(),
                        StandardCharsets.UTF_8
                )
        );
        BufferedWriter writer = new BufferedWriter(
                new OutputStreamWriter(
                        client.getOutputStream(),
                        StandardCharsets.UTF_8
                )
        );
        String line = reader.readLine();
        JSONObject response;
        if (line == null || line.length() > MAX_REQUEST_CHARS) {
            response = error("invalid_request", "request missing or too large");
        } else {
            try {
                response = execute(new JSONObject(line));
            } catch (Exception exc) {
                response = error(
                        "execution_error",
                        exc.getClass().getSimpleName() + ": " + safe(exc.getMessage())
                );
            }
        }
        writer.write(response.toString());
        writer.write("\n");
        writer.flush();
    }

    private JSONObject execute(JSONObject request) throws Exception {
        String op = request.optString("op", "");
        if ("status".equals(op)) {
            return ok()
                    .put("ready", true)
                    .put("version", "0.1.1")
                    .put("transport", "loopback-accessibility")
                    .put("persistent", CoreKeepAliveService.isRunning());
        }

        if ("pair".equals(op)) {
            String code = request.optString("code", "");
            if (!TokenStore.consumePairingCode(service, code)) {
                return error("pair_denied", "invalid or expired pairing code");
            }
            return ok().put(
                    "token",
                    TokenStore.getOrCreateToken(service)
            );
        }

        String token = request.optString("token", "");
        if (!TokenStore.validToken(service, token)) {
            return error("unauthorized", "invalid bridge token");
        }

        switch (op) {
            case "foreground":
                return ok().put(
                        "package",
                        nullable(service.currentPackage())
                );
            case "hierarchy":
                return ok().put("xml", service.hierarchyXml());
            case "screenshot":
                return ok().put(
                        "png_base64",
                        service.captureScreenshotBase64()
                );
            case "tap":
                requireExpectedPackage(request);
                require(service.tap(
                        request.getInt("x"),
                        request.getInt("y")
                ), "tap failed");
                return ok();
            case "swipe":
                requireExpectedPackage(request);
                require(service.swipe(
                        request.getInt("x1"),
                        request.getInt("y1"),
                        request.getInt("x2"),
                        request.getInt("y2"),
                        request.optInt("duration_ms", 300)
                ), "swipe failed");
                return ok();
            case "text":
                requireExpectedPackage(request);
                require(
                        service.setText(request.getString("value")),
                        "text action failed"
                );
                return ok();
            case "back":
                requireExpectedPackage(request);
                require(service.back(), "back action failed");
                return ok();
            case "home":
                require(service.home(), "home action failed");
                return ok();
            case "launch":
                String packageName = request.getString("package");
                if (!packageName.matches("[A-Za-z0-9_.]{1,160}")) {
                    throw new IllegalArgumentException("invalid package");
                }
                require(
                        service.launchPackage(packageName),
                        "package has no launch activity"
                );
                return ok();
            default:
                return error("unsupported_operation", "operation is not allowlisted");
        }
    }

    private void requireExpectedPackage(JSONObject request) {
        String expected = request.optString("expected_package", "");
        if (expected.isEmpty()) {
            throw new IllegalArgumentException("expected_package is required");
        }
        String current = service.currentPackage();
        if (!expected.equals(current)) {
            throw new SecurityException(
                    "foreground changed: expected=" + expected +
                            ", current=" + current
            );
        }
    }

    private static void require(boolean value, String message) {
        if (!value) {
            throw new IllegalStateException(message);
        }
    }

    private static JSONObject ok() {
        try {
            return new JSONObject().put("ok", true);
        } catch (Exception impossible) {
            throw new IllegalStateException(impossible);
        }
    }

    private static JSONObject error(String code, String message) {
        try {
            return new JSONObject()
                    .put("ok", false)
                    .put("error", code)
                    .put("message", safe(message));
        } catch (Exception impossible) {
            throw new IllegalStateException(impossible);
        }
    }

    private static Object nullable(String value) {
        return value == null ? JSONObject.NULL : value;
    }

    private static String safe(String value) {
        if (value == null) {
            return "";
        }
        return value.length() > 240 ? value.substring(0, 240) : value;
    }
}
