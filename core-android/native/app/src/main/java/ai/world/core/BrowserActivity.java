package ai.world.core;

import android.app.Activity;
import android.graphics.Color;
import android.net.Uri;
import android.os.Bundle;
import android.os.Handler;
import android.os.Looper;
import android.webkit.CookieManager;
import android.webkit.WebResourceRequest;
import android.webkit.WebSettings;
import android.webkit.WebView;
import android.webkit.WebViewClient;
import android.widget.TextView;
import android.widget.LinearLayout;

import org.json.JSONArray;
import org.json.JSONObject;
import org.json.JSONTokener;

import java.util.Locale;
import java.util.Set;
import java.util.concurrent.CountDownLatch;
import java.util.concurrent.TimeUnit;
import java.util.concurrent.atomic.AtomicReference;

public final class BrowserActivity extends Activity {
    private static final String DEFAULT_URL =
            "https://app.primeopinion.com/app-login";

    private static final Set<String> ALLOWED_HOSTS = Set.of(
            "primeopinion.com",
            "testingtime.com",
            "oneforma.com",
            "clickworker.com",
            "prolific.com",
            "microtaches.com"
    );
    private static volatile BrowserActivity activeInstance;
    private WebView webView;
    private TextView status;

    @Override
    protected void onCreate(Bundle savedInstanceState) {
        super.onCreate(savedInstanceState);

        LinearLayout root = new LinearLayout(this);
        root.setOrientation(LinearLayout.VERTICAL);
        root.setBackgroundColor(Color.WHITE);

        status = new TextView(this);
        status.setTextSize(13f);
        status.setPadding(24, 16, 24, 16);
        root.addView(status);

        webView = new WebView(this);
        webView.setImportantForAccessibility(
                WebView.IMPORTANT_FOR_ACCESSIBILITY_YES
        );
        root.addView(
                webView,
                new LinearLayout.LayoutParams(
                        LinearLayout.LayoutParams.MATCH_PARENT,
                        0,
                        1f
                )
        );
        configureWebView(webView);

        String requested = getIntent().getDataString();
        String start = isAllowed(requested) ? requested : DEFAULT_URL;
        status.setText(start);
        webView.loadUrl(start);
        setContentView(root);
    }

    private void configureWebView(WebView view) {
        WebSettings settings = view.getSettings();
        settings.setJavaScriptEnabled(true);
        settings.setDomStorageEnabled(true);
        settings.setDatabaseEnabled(true);
        settings.setAllowFileAccess(false);
        settings.setAllowContentAccess(false);
        settings.setMixedContentMode(WebSettings.MIXED_CONTENT_NEVER_ALLOW);
        settings.setJavaScriptCanOpenWindowsAutomatically(false);
        settings.setSupportMultipleWindows(false);

        CookieManager cookies = CookieManager.getInstance();
        cookies.setAcceptCookie(true);
        cookies.setAcceptThirdPartyCookies(view, true);

        view.setWebViewClient(new WebViewClient() {
            @Override
            public boolean shouldOverrideUrlLoading(
                    WebView target,
                    WebResourceRequest request
            ) {
                String url = request.getUrl().toString();
                if (!isAllowed(url)) {
                    status.setText("Blocked: " + request.getUrl().getHost());
                    return true;
                }
                status.setText(url);
                return false;
            }

            @Override
            public void onPageFinished(WebView target, String url) {
                status.setText(url);
                target.evaluateJavascript(
                        "(function(){"
                        + "for(const a of document.querySelectorAll('a[target]')){a.target='_self';}"
                        + "window.open=function(u){if(u){window.location.href=u;}return window;};"
                        + "})()",
                        null
                );
            }
        });
    }

    @Override
    protected void onResume() {
        super.onResume();
        activeInstance = this;
    }

    @Override
    protected void onPause() {
        if (activeInstance == this) {
            activeInstance = null;
        }
        super.onPause();
    }

    static BrowserActivity requireActive() {
        BrowserActivity current = activeInstance;
        if (current == null || current.webView == null) {
            throw new IllegalStateException("CORE Browser is not active");
        }
        return current;
    }

    String domSnapshot() throws Exception {
        String script =
                "(function(){"
                + "const q='button,a,input,textarea,select,[role],[contenteditable=true],[tabindex]';"
                + "const clean=v=>(v||'').replace(/\\s+/g,' ').trim().slice(0,240);"
                + "const out=[];"
                + "for(const el of Array.from(document.querySelectorAll(q))){"
                + "const r=el.getBoundingClientRect();"
                + "const st=getComputedStyle(el);"
                + "if(r.width<=0||r.height<=0||st.display==='none'||st.visibility==='hidden')continue;"
                + "out.push({tag:(el.tagName||'').toLowerCase(),id:clean(el.id),"
                + "name:clean(el.getAttribute('name')),type:clean(el.getAttribute('type')),"
                + "text:clean(el.innerText||el.textContent||el.getAttribute('value')),"
                + "aria_label:clean(el.getAttribute('aria-label')),"
                + "placeholder:clean(el.getAttribute('placeholder')),"
                + "role:clean(el.getAttribute('role')),disabled:!!el.disabled});"
                + "if(out.length>=200)break;"
                + "}"
                + "return JSON.stringify(out);"
                + "})()";
        return evaluateJson(script);
    }

    String domClick(String by, String selector) throws Exception {
        String lookup = selectorLookup(by, selector);
        String script =
                "(function(){try{" + lookup
                + "if(!el)return JSON.stringify({matched:false,clicked:false});"
                + "el.scrollIntoView({block:'center',inline:'center'});"
                + "el.click();"
                + "const txt=((el.innerText||el.textContent||el.value||'')+'').replace(/\\s+/g,' ').trim().slice(0,160);"
                + "return JSON.stringify({matched:true,clicked:true,tag:(el.tagName||'').toLowerCase(),text:txt});"
                + "}catch(e){return JSON.stringify({matched:false,clicked:false,error:String(e).slice(0,160)});}})()";
        return evaluateJson(script);
    }

    String domFill(String by, String selector, String value) throws Exception {
        String lookup = selectorLookup(by, selector);
        String quotedValue = JSONObject.quote(value);
        String script =
                "(function(){try{" + lookup
                + "if(!el)return JSON.stringify({matched:false,filled:false});"
                + "const tag=(el.tagName||'').toLowerCase();"
                + "const editable=tag==='input'||tag==='textarea'||tag==='select'||el.isContentEditable;"
                + "if(!editable)return JSON.stringify({matched:true,filled:false,reason:'not_editable',tag:tag});"
                + "el.focus();const v=" + quotedValue + ";"
                + "if(el.isContentEditable){el.innerText=v;}"
                + "else if(tag==='input'){const s=Object.getOwnPropertyDescriptor(HTMLInputElement.prototype,'value');"
                + "if(s&&s.set)s.set.call(el,v);else el.value=v;}"
                + "else if(tag==='textarea'){const s=Object.getOwnPropertyDescriptor(HTMLTextAreaElement.prototype,'value');"
                + "if(s&&s.set)s.set.call(el,v);else el.value=v;}"
                + "else{el.value=v;}"
                + "el.dispatchEvent(new Event('input',{bubbles:true}));"
                + "el.dispatchEvent(new Event('change',{bubbles:true}));"
                + "return JSON.stringify({matched:true,filled:true,tag:tag});"
                + "}catch(e){return JSON.stringify({matched:false,filled:false,error:String(e).slice(0,160)});}})()";
        return evaluateJson(script);
    }

    private String selectorLookup(String by, String selector) {
        String quoted = JSONObject.quote(selector);
        switch (by) {
            case "id":
                return "let el=document.getElementById(" + quoted + ");";
            case "css":
                return "let el=document.querySelector(" + quoted + ");";
            case "text":
                return "const wanted=" + quoted + ".trim().toLowerCase();"
                        + "const c=Array.from(document.querySelectorAll('button,a,input,[role=button],[onclick],label,option'));"
                        + "const label=e=>((e.innerText||e.textContent||e.value||e.getAttribute('aria-label')||'')+'').replace(/\\s+/g,' ').trim().toLowerCase();"
                        + "let el=c.find(e=>label(e)===wanted)||c.find(e=>label(e).includes(wanted));";
            default:
                throw new IllegalArgumentException("unsupported DOM selector type");
        }
    }

    private String evaluateJson(String script) throws Exception {
        CountDownLatch latch = new CountDownLatch(1);
        AtomicReference<String> encoded = new AtomicReference<>();
        AtomicReference<Throwable> failure = new AtomicReference<>();

        Handler mainHandler = new Handler(Looper.getMainLooper());
        mainHandler.post(() -> {
            try {
                WebView activeWebView = webView;
                if (
                        activeWebView == null
                        || !isAllowed(activeWebView.getUrl())
                ) {
                    throw new SecurityException(
                            "CORE Browser URL is not allowlisted"
                    );
                }
                activeWebView.evaluateJavascript(script, value -> {
                    encoded.set(value);
                    latch.countDown();
                });
            } catch (Throwable exc) {
                failure.set(exc);
                latch.countDown();
            }
        });

        if (!latch.await(4, TimeUnit.SECONDS)) {
            throw new IllegalStateException("DOM evaluation timed out");
        }

        Throwable error = failure.get();
        if (error != null) {
            if (error instanceof Exception) {
                throw (Exception) error;
            }
            throw new IllegalStateException(
                    "DOM evaluation failed",
                    error
            );
        }

        String raw = encoded.get();
        if (raw == null) {
            throw new IllegalStateException("DOM evaluation returned no result");
        }
        Object decoded = new JSONTokener(raw).nextValue();
        if (!(decoded instanceof String)) {
            throw new IllegalStateException("DOM evaluation returned invalid JSON");
        }
        return (String) decoded;
    }

    static boolean isAllowed(String rawUrl) {
        if (rawUrl == null || rawUrl.isBlank()) {
            return false;
        }
        Uri uri = Uri.parse(rawUrl);
        if (!"https".equalsIgnoreCase(uri.getScheme())) {
            return false;
        }
        String host = uri.getHost();
        if (host == null) {
            return false;
        }
        String normalized = host.toLowerCase(Locale.ROOT);
        for (String allowed : ALLOWED_HOSTS) {
            if (
                    normalized.equals(allowed)
                    || normalized.endsWith("." + allowed)
            ) {
                return true;
            }
        }
        return false;
    }

    @Override
    public void onBackPressed() {
        if (webView != null && webView.canGoBack()) {
            webView.goBack();
            return;
        }
        super.onBackPressed();
    }

    @Override
    protected void onDestroy() {
        if (webView != null) {
            webView.destroy();
        }
        super.onDestroy();
    }
}
