def payload(**over):
    body = {"transaction_id": "t1", "time": 100.0, "amount": 25.5, "v": [0.0] * 28}
    body.update(over)
    return body


def test_health(client):
    assert client.get("/health").json() == {"status": "ok"}


def test_ready(client):
    r = client.get("/ready")
    assert r.status_code == 200
    assert r.json()["model_version"] == "test"


def test_predict(client):
    r = client.post("/predict", json=payload())
    assert r.status_code == 200
    body = r.json()
    assert 0.0 <= body["fraud_probability"] <= 1.0
    assert isinstance(body["is_fraud"], bool)


def test_predict_rejects_wrong_feature_count(client):
    r = client.post("/predict", json=payload(v=[0.0] * 5))
    assert r.status_code == 422


def test_predict_rejects_negative_amount(client):
    r = client.post("/predict", json=payload(amount=-1))
    assert r.status_code == 422

def test_metrics_endpoint(client):
    client.post("/predict", json=payload())
    body = client.get("/metrics").text
    assert "http_requests_total" in body
    assert "inference_cache_requests_total" in body
    assert "model_scoring_seconds" in body
