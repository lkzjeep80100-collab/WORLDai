package ai.world.core;

import android.accessibilityservice.AccessibilityService;
import android.accessibilityservice.GestureDescription;
import android.content.Intent;
import android.graphics.Bitmap;
import android.graphics.Path;
import android.graphics.Rect;
import android.graphics.Color;
import android.graphics.PixelFormat;
import android.graphics.Typeface;
import android.graphics.drawable.GradientDrawable;
import android.hardware.HardwareBuffer;
import android.net.Uri;
import android.os.Bundle;
import android.os.Handler;
import android.os.Looper;
import android.util.Base64;
import android.view.Display;
import android.view.Gravity;
import android.view.WindowManager;
import android.view.accessibility.AccessibilityEvent;
import android.view.accessibility.AccessibilityNodeInfo;
import android.widget.TextView;

import java.io.ByteArrayOutputStream;
import java.util.concurrent.CountDownLatch;
import java.util.concurrent.TimeUnit;
import java.util.concurrent.atomic.AtomicBoolean;
import java.util.concurrent.atomic.AtomicReference;

public final class CoreAccessibilityService extends AccessibilityService {
    private static volatile CoreAccessibilityService INSTANCE;
    private final Handler main = new Handler(Looper.getMainLooper());
    private BridgeServer bridge;
    private WindowManager overlayWindow;
    private TextView controlOverlay;

    static boolean isConnected() {
        return INSTANCE != null;
    }

    static void ensureBridgeAlive() {
        CoreAccessibilityService service = INSTANCE;
        if (service != null) {
            service.ensureBridge();
        }
    }

    static void refreshControlOverlayIfConnected() {
        CoreAccessibilityService service = INSTANCE;
        if (service != null) {
            service.main.post(service::refreshControlOverlay);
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

    private int dp(int value) {
        return Math.round(value * getResources().getDisplayMetrics().density);
    }

    private GradientDrawable controlBackground(boolean enabled) {
        GradientDrawable background = new GradientDrawable();
        background.setCornerRadius(dp(18));
        background.setColor(enabled ? Color.rgb(20, 92, 56) : Color.rgb(100, 38, 38));
        background.setStroke(dp(1), Color.WHITE);
        return background;
    }

    private void installControlOverlay() {
        if (controlOverlay != null) {
            refreshControlOverlay();
            return;
        }
        overlayWindow = (WindowManager) getSystemService(WINDOW_SERVICE);
        TextView control = new TextView(this);
        control.setGravity(Gravity.CENTER);
        control.setTextColor(Color.WHITE);
        control.setTextSize(13f);
        control.setTypeface(Typeface.DEFAULT_BOLD);
        control.setPadding(dp(12), dp(7), dp(12), dp(7));
        control.setOnClickListener(v -> {
            CoreControlState.toggleActionsEnabled(this);
            refreshControlOverlay();
        });

        WindowManager.LayoutParams params = new WindowManager.LayoutParams(
                dp(92),
                dp(42),
                WindowManager.LayoutParams.TYPE_ACCESSIBILITY_OVERLAY,
                WindowManager.LayoutParams.FLAG_NOT_FOCUSABLE
                        | WindowManager.LayoutParams.FLAG_LAYOUT_IN_SCREEN,
                PixelFormat.TRANSLUCENT
        );
        params.gravity = Gravity.TOP | Gravity.END;
        params.x = dp(12);
        params.y = dp(96);
        overlayWindow.addView(control, params);
        controlOverlay = control;
        refreshControlOverlay();
    }

    private void refreshControlOverlay() {
        if (controlOverlay == null) {
            return;
        }
        boolean enabled = CoreControlState.actionsEnabled(this);
        controlOverlay.setText(enabled ? "CORE ON" : "CORE OFF");
        controlOverlay.setBackground(controlBackground(enabled));
        controlOverlay.setContentDescription(
                enabled
                        ? "CORE actions active. Touch to pause."
                        : "CORE actions paused. Touch to resume."
        );
    }

    private void removeControlOverlay() {
        if (overlayWindow != null && controlOverlay != null) {
            try {
                overlayWindow.removeView(controlOverlay);
            } catch (RuntimeException ignored) {
            }
        }
        controlOverlay = null;
        overlayWindow = null;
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
        installControlOverlay();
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
        removeControlOverlay();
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

    private AccessibilityNodeInfo uniqueEditableNode(
            AccessibilityNodeInfo root
    ) {
        AccessibilityNodeInfo[] found = new AccessibilityNodeInfo[1];
        int[] count = new int[] {0};
        collectEditableNodes(root, found, count);
        return count[0] == 1 ? found[0] : null;
    }

    private void collectEditableNodes(
            AccessibilityNodeInfo node,
            AccessibilityNodeInfo[] found,
            int[] count
    ) {
        if (node == null || count[0] > 1) {
            return;
        }
        CharSequence className = node.getClassName();
        boolean editTextClass =
                className != null
                        && "android.widget.EditText".contentEquals(className);
        if (node.isEditable() || editTextClass) {
            count[0]++;
            if (count[0] == 1) {
                found[0] = node;
            }
            if (count[0] > 1) {
                return;
            }
        }
        for (int i = 0; i < node.getChildCount(); i++) {
            AccessibilityNodeInfo child = node.getChild(i);
            if (child != null) {
                collectEditableNodes(child, found, count);
            }
        }
    }

    private AccessibilityNodeInfo uniqueClickableTextNode(
            AccessibilityNodeInfo root,
            String exactText
    ) {
        AccessibilityNodeInfo[] found = new AccessibilityNodeInfo[1];
        int[] count = new int[] {0};
        collectClickableTextNodes(root, exactText, found, count);
        return count[0] == 1 ? found[0] : null;
    }

    private void collectClickableTextNodes(
            AccessibilityNodeInfo node,
            String exactText,
            AccessibilityNodeInfo[] found,
            int[] count
    ) {
        if (node == null || count[0] > 1) {
            return;
        }
        CharSequence text = node.getText();
        if (
                node.isEnabled()
                        && node.isClickable()
                        && text != null
                        && exactText.contentEquals(text)
        ) {
            count[0]++;
            if (count[0] == 1) {
                found[0] = node;
            }
            if (count[0] > 1) {
                return;
            }
        }
        for (int i = 0; i < node.getChildCount(); i++) {
            AccessibilityNodeInfo child = node.getChild(i);
            if (child != null) {
                collectClickableTextNodes(child, exactText, found, count);
            }
        }
    }

    boolean clickExactText(String exactText) throws InterruptedException {
        if (exactText == null || exactText.isBlank() || exactText.length() > 240) {
            return false;
        }
        AccessibilityNodeInfo root = getRootInActiveWindow();
        if (root == null) {
            return false;
        }
        AccessibilityNodeInfo target =
                uniqueClickableTextNode(root, exactText);
        if (target == null) {
            return false;
        }
        CountDownLatch latch = new CountDownLatch(1);
        AtomicBoolean result = new AtomicBoolean(false);
        main.post(() -> {
            result.set(
                    target.performAction(
                            AccessibilityNodeInfo.ACTION_CLICK
                    )
            );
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
            target = uniqueEditableNode(root);
        }
        if (target == null) {
            return false;
        }
        final AccessibilityNodeInfo selected = target;
        Bundle args = new Bundle();
        args.putCharSequence(
                AccessibilityNodeInfo.ACTION_ARGUMENT_SET_TEXT_CHARSEQUENCE,
                text
        );
        CountDownLatch latch = new CountDownLatch(1);
        AtomicBoolean result = new AtomicBoolean(false);
        main.post(() -> {
            selected.performAction(AccessibilityNodeInfo.ACTION_FOCUS);
            selected.performAction(AccessibilityNodeInfo.ACTION_CLICK);
            result.set(
                    selected.performAction(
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

    boolean launchBrowser(String rawUrl) throws InterruptedException {
        if (rawUrl != null && !rawUrl.isBlank() && !BrowserActivity.isAllowed(rawUrl)) {
            return false;
        }
        Intent intent = new Intent(this, BrowserActivity.class);
        intent.addFlags(
                Intent.FLAG_ACTIVITY_NEW_TASK
                        | Intent.FLAG_ACTIVITY_REORDER_TO_FRONT
                        | Intent.FLAG_ACTIVITY_SINGLE_TOP
        );
        if (rawUrl != null && !rawUrl.isBlank()) {
            intent.setData(Uri.parse(rawUrl));
        }
        CountDownLatch latch = new CountDownLatch(1);
        AtomicBoolean result = new AtomicBoolean(false);
        main.post(() -> {
            try {
                startActivity(intent);
                result.set(true);
            } catch (RuntimeException ignored) {
                result.set(false);
            } finally {
                latch.countDown();
            }
        });
        if (!latch.await(2, TimeUnit.SECONDS)) {
            return false;
        }
        return result.get();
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
