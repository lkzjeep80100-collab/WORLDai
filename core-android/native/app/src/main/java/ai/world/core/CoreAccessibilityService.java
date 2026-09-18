package ai.world.core;

import android.accessibilityservice.AccessibilityService;
import android.accessibilityservice.GestureDescription;
import android.content.Intent;
import android.graphics.Bitmap;
import android.graphics.Path;
import android.graphics.Rect;
import android.hardware.HardwareBuffer;
import android.os.Bundle;
import android.os.Handler;
import android.os.Looper;
import android.util.Base64;
import android.view.Display;
import android.view.accessibility.AccessibilityEvent;
import android.view.accessibility.AccessibilityNodeInfo;

import java.io.ByteArrayOutputStream;
import java.util.concurrent.CountDownLatch;
import java.util.concurrent.TimeUnit;
import java.util.concurrent.atomic.AtomicBoolean;
import java.util.concurrent.atomic.AtomicReference;

public final class CoreAccessibilityService extends AccessibilityService {
    private static volatile CoreAccessibilityService INSTANCE;
    private final Handler main = new Handler(Looper.getMainLooper());
    private BridgeServer bridge;

    static boolean isConnected() {
        return INSTANCE != null;
    }

    static void ensureBridgeAlive() {
        CoreAccessibilityService service = INSTANCE;
        if (service != null) {
            service.ensureBridge();
        }
    }

    private synchronized void ensureBridge() {
        if (bridge == null || !bridge.isRunning()) {
            if (bridge != null) {
                bridge.stop();
            }
            bridge = new BridgeServer(this);
            bridge.start();
        }
    }

    @Override
    protected void onServiceConnected() {
        super.onServiceConnected();
        INSTANCE = this;
        TokenStore.getOrCreateToken(this);
        try {
            startForegroundService(
                    new Intent(this, CoreKeepAliveService.class)
            );
        } catch (RuntimeException ignored) {
            // MainActivity can start it when foreground-service launch is restricted.
        }
        ensureBridge();
    }

    @Override
    public void onAccessibilityEvent(AccessibilityEvent event) {
        // Events wake the service; command execution remains explicit.
    }

    @Override
    public void onInterrupt() {
        // No continuous feedback channel is used.
    }

    @Override
    public void onDestroy() {
        if (bridge != null) {
            bridge.stop();
            bridge = null;
        }
        INSTANCE = null;
        super.onDestroy();
    }

    String currentPackage() {
        AccessibilityNodeInfo root = getRootInActiveWindow();
        if (root == null || root.getPackageName() == null) {
            return null;
        }
        return root.getPackageName().toString();
    }
    String hierarchyXml() {
        AccessibilityNodeInfo root = getRootInActiveWindow();
        StringBuilder out = new StringBuilder(8192);
        out.append("<hierarchy>");
        if (root != null) {
            appendNode(root, out);
        }
        out.append("</hierarchy>");
        return out.toString();
    }

    private void appendNode(AccessibilityNodeInfo node, StringBuilder out) {
        Rect bounds = new Rect();
        node.getBoundsInScreen(bounds);
        out.append("<node")
                .append(attr("text", value(node.getText())))
                .append(attr("content-desc", value(node.getContentDescription())))
                .append(attr("resource-id", value(node.getViewIdResourceName())))
                .append(attr("class", value(node.getClassName())))
                .append(attr("package", value(node.getPackageName())))
                .append(attr("clickable", Boolean.toString(node.isClickable())))
                .append(attr("enabled", Boolean.toString(node.isEnabled())))
                .append(attr("scrollable", Boolean.toString(node.isScrollable())))
                .append(attr(
                        "bounds",
                        "[" + bounds.left + "," + bounds.top + "][" +
                                bounds.right + "," + bounds.bottom + "]"
                ))
                .append(">");
        for (int i = 0; i < node.getChildCount(); i++) {
            AccessibilityNodeInfo child = node.getChild(i);
            if (child != null) {
                appendNode(child, out);
            }
        }
        out.append("</node>");
    }

    private static String value(CharSequence value) {
        return value == null ? "" : value.toString();
    }

    private static String attr(String name, String value) {
        return " " + name + "=\"" + xmlEscape(value) + "\"";
    }

    private static String xmlEscape(String value) {
        return value
                .replace("&", "&amp;")
                .replace("\"", "&quot;")
                .replace("<", "&lt;")
                .replace(">", "&gt;");
    }

    boolean tap(int x, int y) throws InterruptedException {
        Path path = new Path();
        path.moveTo(x, y);
        GestureDescription gesture = new GestureDescription.Builder()
                .addStroke(new GestureDescription.StrokeDescription(path, 0, 80))
                .build();
        return dispatchAndWait(gesture);
    }
    boolean swipe(
            int x1,
            int y1,
            int x2,
            int y2,
            int durationMs
    ) throws InterruptedException {
        int duration = Math.max(50, Math.min(durationMs, 2000));
        Path path = new Path();
        path.moveTo(x1, y1);
        path.lineTo(x2, y2);
        GestureDescription gesture = new GestureDescription.Builder()
                .addStroke(
                        new GestureDescription.StrokeDescription(
                                path,
                                0,
                                duration
                        )
                )
                .build();
        return dispatchAndWait(gesture);
    }

    private boolean dispatchAndWait(GestureDescription gesture)
            throws InterruptedException {
        CountDownLatch latch = new CountDownLatch(1);
        AtomicBoolean success = new AtomicBoolean(false);
        main.post(() -> dispatchGesture(
                gesture,
                new GestureResultCallback() {
                    @Override
                    public void onCompleted(GestureDescription description) {
                        success.set(true);
                        latch.countDown();
                    }

                    @Override
                    public void onCancelled(GestureDescription description) {
                        latch.countDown();
                    }
                },
                main
        ));
        if (!latch.await(3, TimeUnit.SECONDS)) {
            return false;
        }
        return success.get();
    }

    boolean back() throws InterruptedException {
        return globalAction(GLOBAL_ACTION_BACK);
    }

    boolean home() throws InterruptedException {
        return globalAction(GLOBAL_ACTION_HOME);
    }

    private boolean globalAction(int action) throws InterruptedException {
        CountDownLatch latch = new CountDownLatch(1);
        AtomicBoolean result = new AtomicBoolean(false);
        main.post(() -> {
            result.set(performGlobalAction(action));
            latch.countDown();
        });
        if (!latch.await(2, TimeUnit.SECONDS)) {
            return false;
        }
        return result.get();
    }

    boolean setText(String text) throws InterruptedException {
        AccessibilityNodeInfo root = getRootInActiveWindow();
        if (root == null) {
            return false;
        }
        AccessibilityNodeInfo target =
                root.findFocus(AccessibilityNodeInfo.FOCUS_INPUT);
        if (target == null) {
            return false;
        }
        Bundle args = new Bundle();
        args.putCharSequence(
                AccessibilityNodeInfo.ACTION_ARGUMENT_SET_TEXT_CHARSEQUENCE,
                text
        );
        CountDownLatch latch = new CountDownLatch(1);
        AtomicBoolean result = new AtomicBoolean(false);
        main.post(() -> {
            result.set(
                    target.performAction(
                            AccessibilityNodeInfo.ACTION_SET_TEXT,
                            args
                    )
            );
            latch.countDown();
        });
        if (!latch.await(2, TimeUnit.SECONDS)) {
            return false;
        }
        return result.get();
    }

    boolean launchPackage(String packageName) {
        Intent intent = getPackageManager().getLaunchIntentForPackage(packageName);
        if (intent == null) {
            return false;
        }
        intent.addFlags(Intent.FLAG_ACTIVITY_NEW_TASK);
        startActivity(intent);
        return true;
    }

    String captureScreenshotBase64() throws Exception {
        CountDownLatch latch = new CountDownLatch(1);
        AtomicReference<String> encoded = new AtomicReference<>();
        AtomicReference<String> failure = new AtomicReference<>();
        main.post(() -> takeScreenshot(
                Display.DEFAULT_DISPLAY,
                getMainExecutor(),
                new TakeScreenshotCallback() {
                    @Override
                    public void onSuccess(ScreenshotResult screenshot) {
                        HardwareBuffer buffer = screenshot.getHardwareBuffer();
                        try {
                            Bitmap hardware = Bitmap.wrapHardwareBuffer(
                                    buffer,
                                    screenshot.getColorSpace()
                            );
                            if (hardware == null) {
                                failure.set("could not wrap screenshot buffer");
                                return;
                            }
                            Bitmap bitmap = hardware.copy(
                                    Bitmap.Config.ARGB_8888,
                                    false
                            );
                            ByteArrayOutputStream bytes =
                                    new ByteArrayOutputStream();
                            bitmap.compress(Bitmap.CompressFormat.PNG, 100, bytes);
                            bitmap.recycle();
                            encoded.set(
                                    Base64.encodeToString(
                                            bytes.toByteArray(),
                                            Base64.NO_WRAP
                                    )
                            );
                        } catch (Exception exc) {
                            failure.set(exc.toString());
                        } finally {
                            buffer.close();
                            latch.countDown();
                        }
                    }

                    @Override
                    public void onFailure(int errorCode) {
                        failure.set("screenshot error " + errorCode);
                        latch.countDown();
                    }
                }
        ));

        if (!latch.await(5, TimeUnit.SECONDS)) {
            throw new IllegalStateException("screenshot timed out");
        }
        if (failure.get() != null) {
            throw new IllegalStateException(failure.get());
        }
        if (encoded.get() == null) {
            throw new IllegalStateException("empty screenshot result");
        }
        return encoded.get();
    }
}
