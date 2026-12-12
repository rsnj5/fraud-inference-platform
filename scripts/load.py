import collections
import random
import sys
import time

import httpx

URL = "http://localhost:8001/transactions"
FRAUD = {1: -3, 3: 2, 4: 1.5, 9: -2, 10: -2.5, 11: 2, 13: -3, 16: -2}


def vec(fraud: bool) -> list[float]:
    v = [0.0] * 28
    if fraud:
        for i, s in FRAUD.items():
            v[i - 1] = s
    return v


n = int(sys.argv[1]) if len(sys.argv) > 1 else 300
counts = collections.Counter()
with httpx.Client(timeout=5) as c:
    for _ in range(n):
        body = {
            "time": 1000,
            "amount": float(random.randint(10, 60)),
            "v": vec(random.random() < 0.1),
        }
        r = c.post(URL, json=body)
        counts[r.json().get("decision", r.status_code)] += 1
        time.sleep(0.02)
print(dict(counts))
