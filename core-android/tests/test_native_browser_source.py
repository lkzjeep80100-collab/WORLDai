from pathlib import Path
import xml.etree.ElementTree as ET

ROOT = Path(__file__).resolve().parents[2]
NATIVE = ROOT / "core-android" / "native" / "app" / "src" / "main"
ANDROID_NS = "{http://schemas.android.com/apk/res/android}"

manifest = ET.parse(NATIVE / "AndroidManifest.xml").getroot()
application = manifest.find("application")
assert application is not None

queries = manifest.find("queries")
assert queries is not None
query_packages = {
    node.attrib.get(ANDROID_NS + "name")
    for node in queries.findall("package")
}
assert "com.android.chrome" in query_packages
print("CHROME PACKAGE VISIBILITY DECLARED: OK")

activities = {
    node.attrib.get(ANDROID_NS + "name"): node
    for node in application.findall("activity")
}
browser = activities.get(".BrowserActivity")
assert browser is not None
assert browser.attrib.get(ANDROID_NS + "exported") == "true"
print("BOUNDED BROWSER ACTIVITY DECLARED: OK")
java = NATIVE / "java" / "ai" / "world" / "core"
source = (java / "BrowserActivity.java").read_text(encoding="utf-8")

assert "new WebView(this)" in source
assert "setJavaScriptEnabled(true)" in source
assert "setDomStorageEnabled(true)" in source
assert "setAllowFileAccess(false)" in source
assert "setAllowContentAccess(false)" in source
assert "MIXED_CONTENT_NEVER_ALLOW" in source
print("WEBVIEW HARDENING: OK")

for host in (
    "primeopinion.com",
    "testingtime.com",
    "oneforma.com",
    "clickworker.com",
    "prolific.com",
    "microtaches.com",
):
    assert f'"{host}"' in source
assert '"https".equalsIgnoreCase(uri.getScheme())' in source
print("HTTPS HOST ALLOWLIST: OK")
assert '"https://app.primeopinion.com/app-login"' in source
assert "class BrowserActivity extends Activity" in source
print("FIXED CORE BROWSER ENTRYPOINT: OK")

access = (java / "CoreAccessibilityService.java").read_text(encoding="utf-8")
bridge = (java / "BridgeServer.java").read_text(encoding="utf-8")
control = (java / "CoreControlState.java").read_text(encoding="utf-8")
assert "TYPE_ACCESSIBILITY_OVERLAY" in access
assert '"CORE ON"' in access
assert '"CORE OFF"' in access
assert "toggleActionsEnabled" in access
assert 'put("actions_enabled", CoreControlState.actionsEnabled(service))' in bridge
assert "requireActionsEnabled();" in bridge
assert 'KEY_ACTIONS_ENABLED = "actions_enabled"' in control
print("ON-DEVICE CORE ACTION TOGGLE: OK")

assert "domSnapshot()" in source
assert "domClick(String by, String selector)" in source
assert "domFill(String by, String selector, String value)" in source
assert "document.querySelector" in source
assert 'case "dom_snapshot"' in bridge
assert 'case "dom_click"' in bridge
assert 'case "dom_fill"' in bridge
assert "requireBrowserForeground()" in bridge
assert "requireSelectorType(request)" in bridge
assert "requireActionsEnabled();" in bridge
assert '"0.1.8"' in bridge
assert '"package_after"' in bridge
assert "new Handler(Looper.getMainLooper())" in source
assert "mainHandler.post(() ->" in source
client = (ROOT / "core-android" / "src" / "native_client.py").read_text(
    encoding="utf-8"
)
assert 'self._request("dom_snapshot")' in client
assert 'self._request("dom_click", by=by, selector=selector)' in client
assert '"dom_fill"' in client
assert 'case "click_text"' in bridge
assert "clickExactText(String exactText)" in access
assert '"click_text"' in client
print("BOUNDED CORE BROWSER DOM CONTROL: OK")
print("UNIQUE ACCESSIBILITY TEXT CLICK: OK")

print("CORE ANDROID BOUNDED BROWSER SOURCE: PASS")
