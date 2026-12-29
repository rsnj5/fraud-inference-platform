"""Measure API latency and throughput for cache misses and cache hits.

Usage: python scripts/bench.py [seconds per step] [concurrency ...]

Each step sends requests from N concurrent clients, each waiting for its reply before
sending the next. "miss" makes every transaction unique, so the model scores all of them.
"hit" repeats a few transactions that are already cached. The client shares the machine
with the services, so treat the results as a comparison, not as a capacity figure.
"""
import asyncio
import itertools
import sys
import time

import httpx

BASE = "http://localhost:8001"


async def run(c, make_body, clients, seconds):
    latencies, hits, errors = [], 0, 0
    end = time.perf_counter() + seconds

    async def client():
        nonlocal hits, errors
        while time.perf_counter() < end:
            start = time.perf_counter()
            try:
                r = await c.post(f"{BASE}/transactions", json=make_body())
                r.raise_for_status()
            except httpx.HTTPError:
                errors += 1
                continue
            latencies.append((time.perf_counter() - start) * 1000)
            hits += r.json()["cached"]

    start = time.perf_counter()
    await asyncio.gather(*(client() for _ in range(clients)))
    return sorted(latencies), hits, errors, time.perf_counter() - start


async def main():
    seconds = float(sys.argv[1]) if len(sys.argv) > 1 else 8
    steps = [int(a) for a in sys.argv[2:]] or [1, 8]
    unique = itertools.count(time.time_ns() // 1000)  # never repeats between runs
    cached = [{"time": i, "amount": 42.5, "v": [0.1] * 28} for i in range(20)]
    repeat = itertools.cycle(cached)
    modes = {
        "miss": lambda: {"time": next(unique), "amount": 42.5, "v": [0.1] * 28},
        "hit": lambda: next(repeat),
    }
    async with httpx.AsyncClient(timeout=10) as c:
        for body in cached + [modes["miss"]() for _ in range(100)]:  # warm up
            await c.post(f"{BASE}/transactions", json=body)
        print(f"{'mode':5}{'clients':>8}{'req/s':>8}{'p50 ms':>8}{'p95 ms':>8}{'p99 ms':>8}{'cached':>8}{'errors':>8}")
        for clients in steps:
            for mode, make_body in modes.items():
                lat, hits, errors, took = await run(c, make_body, clients, seconds)
                if not lat:
                    print(f"{mode:5}{clients:8}  every request failed ({errors})")
                    continue
                p50, p95, p99 = (lat[int(len(lat) * q)] for q in (0.5, 0.95, 0.99))
                print(f"{mode:5}{clients:8}{len(lat) / took:8.0f}{p50:8.1f}{p95:8.1f}{p99:8.1f}{hits / len(lat):8.0%}{errors:8}")


asyncio.run(main())
