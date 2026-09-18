from pathlib import Path
import xml.etree.ElementTree as ET

ROOT = Path(__file__).resolve().parents[2]
APP = ROOT / "core-android" / "native" / "app"
MANIFEST = APP / "src" / "main" / "AndroidManifest.xml"
JAVA = APP / "src" / "main" / "java" / "ai" / "world" / "core"

ANDROID = "{http://schemas.android.com/apk/res/android}"
root = ET.parse(MANIFEST).getroot()

permissions = {
    node.attrib.get(ANDROID + "name")
    for node in root.findall("uses-permission")
}
assert "android.permission.FOREGROUND_SERVICE" in permissions
assert "android.permission.FOREGROUND_SERVICE_SPECIAL_USE" in permissions
assert "android.permission.RECEIVE_BOOT_COMPLETED" in permissions
assert "android.permission.POST_NOTIFICATIONS" in permissions
print("NATIVE PERSISTENCE PERMISSIONS: OK")
application = root.find("application")
assert application is not None

services = {
    node.attrib.get(ANDROID + "name"): node
    for node in application.findall("service")
}
keep_alive = services[".CoreKeepAliveService"]
assert keep_alive.attrib.get(ANDROID + "foregroundServiceType") == "specialUse"
assert keep_alive.attrib.get(ANDROID + "stopWithTask") == "false"

properties = {
    node.attrib.get(ANDROID + "name")
    for node in keep_alive.findall("property")
}
assert "android.app.PROPERTY_SPECIAL_USE_FGS_SUBTYPE" in properties
print("SPECIAL-USE KEEP-ALIVE SERVICE: OK")
receivers = {
    node.attrib.get(ANDROID + "name"): node
    for node in application.findall("receiver")
}
receiver = receivers[".CoreBootReceiver"]
assert receiver.attrib.get(ANDROID + "exported") == "false"
actions = {
    node.attrib.get(ANDROID + "name")
    for intent in receiver.findall("intent-filter")
    for node in intent.findall("action")
}
assert "android.intent.action.BOOT_COMPLETED" in actions
assert "android.intent.action.MY_PACKAGE_REPLACED" in actions
print("BOOT/UPDATE RECOVERY RECEIVER: OK")

keep_text = (JAVA / "CoreKeepAliveService.java").read_text(encoding="utf-8")
bridge_text = (JAVA / "BridgeServer.java").read_text(encoding="utf-8")
access_text = (JAVA / "CoreAccessibilityService.java").read_text(encoding="utf-8")
assert "START_STICKY" in keep_text
assert "WATCHDOG_MS = 5000L" in keep_text
assert "FOREGROUND_SERVICE_TYPE_SPECIAL_USE" in keep_text
assert "isRunning()" in bridge_text
assert "ensureBridgeAlive()" in access_text
assert '"0.1.1"' in bridge_text
print("KEEP-ALIVE WATCHDOG SOURCE: OK")
print("CORE ANDROID NATIVE PERSISTENCE SOURCE: PASS")
