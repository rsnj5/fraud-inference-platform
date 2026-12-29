"""Send N transactions through the API so the dashboards have traffic.

About 10% are fraud. When the model ships demo samples (GET /ui/samples), the
transactions are real held-out ones, so the decisions match what the model does on
real data. Otherwise it falls back to fixed vectors built for the synthetic model.
"""
import collections
import random
import sys
import time

import httpx

BASE = "http://localhost:8001"
FRAUD = {1: -3, 3: 2, 4: 1.5, 9: -2, 10: -2.5, 11: 2, 13: -3, 16: -2}


def vec(fraud: bool) -> list[float]:
    v = [0.0] * 28
    if fraud:
        for i, s in FRAUD.items():
            v[i - 1] = s
    return v


def load_samples(c: httpx.Client) -> dict | None:
    try:
        r = c.get(f"{BASE}/ui/samples")
        r.raise_for_status()
        s = r.json()
        return s if s.get("typical") and s.get("suspicious") else None
    except (httpx.HTTPError, ValueError):
        return None


def transaction(samples: dict | None, fraud: bool) -> dict:
    if samples:
        return dict(random.choice(samples["suspicious" if fraud else "typical"]))
    return {"time": 1000, "amount": float(random.randint(10, 60)), "v": vec(fraud)}


n = int(sys.argv[1]) if len(sys.argv) > 1 else 300
counts = collections.Counter()
with httpx.Client(timeout=5) as c:
    samples = load_samples(c)
    print("using", f"{samples['source']} demo samples" if samples else "fixed synthetic vectors")
    for _ in range(n):
        r = c.post(f"{BASE}/transactions", json=transaction(samples, random.random() < 0.1))
        counts[r.json().get("decision", r.status_code)] += 1
        time.sleep(0.02)
print(dict(counts))
