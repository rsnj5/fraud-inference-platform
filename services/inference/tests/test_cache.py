from app.cache import PredictionCache
from app.main import app


class FakeRedis:
    def __init__(self):
        self.store = {}

    def get(self, key):
        return self.store.get(key)

    def setex(self, key, ttl, value):
        self.store[key] = str(value)


BODY = {"transaction_id": "t1", "time": 5.0, "amount": 12.0, "v": [0.1] * 28}


def test_second_identical_request_is_served_from_cache(client):
    cache = app.state.cache
    original = cache.client
    cache.client = FakeRedis()
    try:
        first = client.post("/predict", json=BODY).json()
        second = client.post("/predict", json=BODY).json()
    finally:
        cache.client = original
    assert first["cached"] is False
    assert second["cached"] is True
    assert second["fraud_probability"] == first["fraud_probability"]


def test_key_depends_on_model_version_and_features():
    k = PredictionCache.key
    assert k("1", 1.0, 2.0, [0.0] * 28) == k("1", 1.0, 2.0, [0.0] * 28)
    assert k("1", 1.0, 2.0, [0.0] * 28) != k("2", 1.0, 2.0, [0.0] * 28)
    assert k("1", 1.0, 2.0, [0.0] * 28) != k("1", 1.0, 3.0, [0.0] * 28)


def test_cache_fails_open_when_redis_is_unreachable():
    cache = PredictionCache("redis://127.0.0.1:1/0")
    cache.set("k", 0.5)  # must not raise
    assert cache.get("k") is None
