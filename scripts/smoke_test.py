"""Post-deploy smoke test against the transaction API.

    python scripts/smoke_test.py [base_url]     (default http://localhost:8001)

Standard library only, so it runs on a bare CI runner. Exits non-zero on failure.
"""
import json
import sys
import time
import urllib.error
import urllib.request

BASE = (sys.argv[1] if len(sys.argv) > 1 else "http://localhost:8001").rstrip("/")


def call(method: str, path: str, body: dict | None = None) -> tuple[int, dict]:
    data = json.dumps(body).encode() if body is not None else None
    req = urllib.request.Request(
        BASE + path, data=data, method=method, headers={"Content-Type": "application/json"}
    )
    try:
        with urllib.request.urlopen(req, timeout=5) as r:
            return r.status, json.loads(r.read() or b"{}")
    except urllib.error.HTTPError as e:
        return e.code, {}


def wait_ready(timeout: float = 60) -> None:
    deadline = time.time() + timeout
    while time.time() < deadline:
        try:
            if call("GET", "/ready")[0] == 200:
                return
        except OSError:
            pass
        time.sleep(2)
    sys.exit(f"FAIL: {BASE}/ready not 200 after {timeout}s")


def check(cond: bool, msg: str) -> None:
    print(("ok   " if cond else "FAIL ") + msg)
    if not cond:
        sys.exit(1)


wait_ready()
check(call("GET", "/health") == (200, {"status": "ok"}), "GET /health")

# unique amount so the first call is a guaranteed cache miss
txn = {"time": 1000.0, "amount": round(time.time() % 1000, 3), "v": [0.0] * 28}
status, first = call("POST", "/transactions", txn)
check(status == 200, f"POST /transactions -> {status}")
check(first.get("decision") in {"APPROVE", "REVIEW", "DECLINE"}, f"decision={first.get('decision')}")
check(0.0 <= first.get("fraud_probability", -1) <= 1.0, "fraud_probability in [0, 1]")

status, second = call("POST", "/transactions", txn)
check(status == 200 and second.get("cached") is True, "identical transaction served from Redis cache")

check(call("POST", "/transactions", {"time": 1, "amount": 1, "v": [0.0]})[0] == 422, "bad payload -> 422")
print("smoke test passed")
