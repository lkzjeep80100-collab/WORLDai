import json
import threading
import urllib.error
import urllib.request

from server import make_server

TOKEN = "test-token-0123456789-abcdefghijklmnopqrstuvwxyz"


class FakeService:
    def health(self):
        return {"service": "CORE Bridge", "version": "0.1"}

    def tools(self):
        return [{"name": "project.status", "risk": 0, "bridge_direct": True}]

    def message(self, text):
        return {"status": "COMPLETED", "message": text}

    def execute_tool(self, name, arguments):
        return {"status": "COMPLETED", "tool": name, "result": arguments}


server = make_server("127.0.0.1", 0, service=FakeService(), token=TOKEN)
thread = threading.Thread(target=server.serve_forever, daemon=True)
thread.start()
base = f"http://127.0.0.1:{server.server_port}"


def call(method, path, body=None, token=TOKEN):
    data = None
    headers = {"Authorization": f"Bearer {token}"}
    if body is not None:
        data = json.dumps(body).encode()
        headers["Content-Type"] = "application/json"
    req = urllib.request.Request(base + path, data=data, headers=headers, method=method)
    with urllib.request.urlopen(req, timeout=5) as r:
        return r.status, json.loads(r.read().decode())

try:
    status, health = call("GET", "/v1/health")
    assert status == 200 and health["service"] == "CORE Bridge"
    print("AUTHENTICATED HTTP HEALTH: OK")

    try:
        call("GET", "/v1/health", token="wrong")
    except urllib.error.HTTPError as exc:
        assert exc.code == 401
        print("BAD TOKEN REJECTED: OK")
    else:
        raise RuntimeError("bridge accepted bad token")

    status, result = call("POST", "/v1/tool", {"tool": "project.status", "arguments": {}})
    assert status == 200
    assert result["status"] == "COMPLETED"
    assert result["tool"] == "project.status"
    print("HTTP TOOL RPC ROUTING: OK")
finally:
    server.shutdown()
    server.server_close()

print("BRIDGE HTTP: PASS")
