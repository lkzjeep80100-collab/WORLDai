from pathlib import Path
import xml.etree.ElementTree as ET

ROOT = Path(__file__).resolve().parents[2]
NATIVE = ROOT / "core-android" / "native" / "app" / "src" / "main"
ANDROID_NS = "{http://schemas.android.com/apk/res/android}"

manifest = ET.parse(NATIVE / "AndroidManifest.xml").getroot()
permissions = {
    node.attrib.get(ANDROID_NS + "name")
    for node in manifest.findall("uses-permission")
}

assert "android.permission.FOREGROUND_SERVICE" in permissions
assert "android.permission.FOREGROUND_SERVICE_SPECIAL_USE" in permissions
assert "android.permission.RECEIVE_BOOT_COMPLETED" in permissions
print("PERSISTENT SERVICE PERMISSIONS: OK")

application = manifest.find("application")
assert application is not None
services = {
    node.attrib.get(ANDROID_NS + "name"): node
    for node in application.findall("service")
}
keep_alive = services.get(".CoreKeepAliveService")
assert keep_alive is not None
assert keep_alive.attrib.get(ANDROID_NS + "foregroundServiceType") == "specialUse"
assert keep_alive.attrib.get(ANDROID_NS + "stopWithTask") == "false"
print("SPECIAL-USE FOREGROUND SERVICE DECLARED: OK")

receivers = {
    node.attrib.get(ANDROID_NS + "name"): node
    for node in application.findall("receiver")
}
assert ".CoreBootReceiver" in receivers
print("BOOT RECOVERY RECEIVER DECLARED: OK")

java = NATIVE / "java" / "ai" / "world" / "core"
keep_source = (java / "CoreKeepAliveService.java").read_text(encoding="utf-8")
access_source = (java / "CoreAccessibilityService.java").read_text(encoding="utf-8")
bridge_source = (java / "BridgeServer.java").read_text(encoding="utf-8")
main_source = (java / "MainActivity.java").read_text(encoding="utf-8")

assert "START_STICKY" in keep_source
assert "CoreAccessibilityService.ensureBridgeAlive()" in keep_source
assert "startForeground(" in keep_source
assert "static void ensureBridgeAlive()" in access_source
assert "bridge == null || !bridge.isRunning()" in access_source
assert "startForegroundService(" in access_source

assert "synchronized boolean isRunning()" in bridge_source
assert 'put("persistent", CoreKeepAliveService.isRunning())' in bridge_source
assert "finally" in bridge_source

assert "startKeepAlive();" in main_source
assert "CoreKeepAliveService.isRunning()" in main_source
print("KEEP-ALIVE WATCHDOG + BRIDGE RESTART SOURCE: OK")

print("CORE ANDROID NATIVE PERSISTENCE SOURCE: PASS")
