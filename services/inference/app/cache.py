import hashlib
import json
import os

import redis

TTL_SECONDS = int(os.getenv("CACHE_TTL_SECONDS", "300"))


class PredictionCache:
    """Redis cache keyed on the feature content. Fails open: if Redis is down,
    scoring still works, just uncached."""

    def __init__(self, url: str | None):
        self.client = None
        if url:
            self.client = redis.Redis.from_url(
                url, socket_connect_timeout=0.2, socket_timeout=0.2, decode_responses=True
            )

    @staticmethod
    def key(model_version: str, time: float, amount: float, v: list[float]) -> str:
        raw = json.dumps([time, amount, v], separators=(",", ":"))
        return f"pred:{model_version}:{hashlib.sha256(raw.encode()).hexdigest()}"

    def get(self, key: str) -> float | None:
        if not self.client:
            return None
        try:
            val = self.client.get(key)
            return float(val) if val is not None else None
        except redis.RedisError:
            return None

    def set(self, key: str, prob: float) -> None:
        if not self.client:
            return
        try:
            self.client.setex(key, TTL_SECONDS, prob)
        except redis.RedisError:
            pass