from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "core-android" / "src"))

from adb_client import ADBClient, CommandResult


calls = []


def runner(argv, timeout=15):
    calls.append((list(argv), timeout))
    joined = " ".join(argv)
    if argv[-1] == "devices":
        return CommandResult(
            stdout=b"List of devices attached\nSERIAL123\tdevice\n",
            stderr=b"",
            returncode=0,
        )
    if "dumpsys activity activities" in joined:
        return CommandResult(
            stdout=(
                b"mResumedActivity: ActivityRecord{abc u0 "
                b"com.example/.MainActivity t42}\n"
            ),
            stderr=b"",
            returncode=0,
        )
    if "screencap -p" in joined:
        return CommandResult(
            stdout=b"\x89PNG\r\n\x1a\nFAKE",
            stderr=b"",
            returncode=0,
        )
    if "uiautomator dump" in joined:
        return CommandResult(
            stdout=b"UI hierchary dumped to: /sdcard/core-window.xml\n",
            stderr=b"",
            returncode=0,
        )
    if "exec-out cat /sdcard/core-window.xml" in joined:
        return CommandResult(
            stdout=(
                b'<?xml version="1.0"?><hierarchy>'
                b'<node text="OK" resource-id="id/ok" '
                b'class="android.widget.Button" package="com.example" '
                b'content-desc="" clickable="true" enabled="true" '
                b'scrollable="false" bounds="[0,0][100,100]" />'
                b'</hierarchy>'
            ),
            stderr=b"",
            returncode=0,
        )
    return CommandResult(stdout=b"", stderr=b"", returncode=0)


adb = ADBClient(
    adb_path="/fake/adb",
    serial="SERIAL123",
    runner=runner,
)

assert adb.require_device() == "SERIAL123"
assert adb.current_package() == "com.example"
assert adb.capture_png().startswith(b"\x89PNG")
assert "<hierarchy" in adb.dump_ui_xml()
print("ADB OBSERVATION COMMANDS: OK")

adb.tap(10, 20)
adb.swipe(10, 20, 30, 40, 250)
adb.text("hello world")
adb.keyevent("KEYCODE_BACK")
adb.launch_package("com.example")

flat = [" ".join(argv) for argv, _ in calls]
assert any("shell input tap 10 20" in item for item in flat)
assert any("shell input swipe 10 20 30 40 250" in item for item in flat)
assert any("shell input text hello%sworld" in item for item in flat)
assert any("shell input keyevent KEYCODE_BACK" in item for item in flat)
assert any("shell monkey -p com.example" in item for item in flat)
print("ADB ACTION COMMANDS WHITELISTED: OK")

try:
    adb.text("unsafe;rm")
except ValueError:
    print("UNSAFE TEXT INPUT BLOCKED: OK")
else:
    raise RuntimeError("unsafe text input was accepted")

print("ADB CLIENT: PASS")
