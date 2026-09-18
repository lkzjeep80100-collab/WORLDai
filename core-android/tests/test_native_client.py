from pathlib import Path
import base64
import json
import socket
import sys
import tempfile
import threading

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "core-android" / "src"))

from native_client import NativeAccessibilityClient

TOKEN = "T" * 43
PNG = b"\x89PNG\r\n\x1a\nCORE"


def serve(listener, count):
    for _ in range(count):
        conn, _ = listener.accept()
        with conn:
            raw = b""
            while b"\n" not in raw:
                raw += conn.recv(65536)
            request = json.loads(raw.split(b"\n", 1)[0])
            op = request["op"]
            if op == "pair":
                response = {"ok": True, "token": TOKEN}
            elif request.get("token") != TOKEN:
                response = {
                    "ok": False,
                    "error": "unauthorized",
                    "message": "bad token",
                }
            elif op == "foreground":
                response = {"ok": True, "package": "com.example"}
            elif op == "screenshot":
                response = {
                    "ok": True,
                    "png_base64": base64.b64encode(PNG).decode("ascii"),
                }
            else:
                response = {
                    "ok": False,
                    "error": "unsupported",
                    "message": op,
                }
            conn.sendall(json.dumps(response).encode("utf-8") + b"\n")


with tempfile.TemporaryDirectory() as tmpdir:
    listener = socket.socket()
    listener.bind(("127.0.0.1", 0))
    listener.listen()
    port = listener.getsockname()[1]
    thread = threading.Thread(
        target=serve,
        args=(listener, 3),
        daemon=True,
    )
    thread.start()

    token_path = Path(tmpdir) / "native-token"
    client = NativeAccessibilityClient(
        token_path=token_path,
        port=port,
    )
    client.pair("123456")
    assert token_path.read_text(encoding="utf-8").strip() == TOKEN
    assert client.current_package() == "com.example"
    assert client.capture_png() == PNG

    thread.join(timeout=2)
    listener.close()
    assert not thread.is_alive()
    print("NATIVE ACCESSIBILITY CLIENT PAIRING: OK")
    print("NATIVE ACCESSIBILITY CLIENT AUTH: OK")
    print("NATIVE ACCESSIBILITY CLIENT SCREENSHOT: OK")

print("CORE ANDROID NATIVE CLIENT: PASS")
