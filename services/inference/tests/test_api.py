import pytest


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
    assert (body["review_threshold"], body["threshold"]) == (0.1, 0.5)


def test_predict_rejects_wrong_feature_count(client):
    r = client.post("/predict", json=payload(v=[0.0] * 5))
    assert r.status_code == 422


def test_predict_rejects_negative_amount(client):
    r = client.post("/predict", json=payload(amount=-1))
    assert r.status_code == 422


def test_predict_accepts_json_integers(client):
    r = client.post("/predict", json=payload(time=100, amount=25, v=[0] * 28))
    assert r.status_code == 200


ZEROS = ",".join(["0"] * 27)


@pytest.mark.parametrize(
    "raw",
    [
        '{"transaction_id":"t1","time":1,"amount":"25.5","v":[0%s]}' % ("," + ZEROS),  # numeric string
        '{"transaction_id":"t1","time":1,"amount":true,"v":[0%s]}' % ("," + ZEROS),  # boolean
        '{"transaction_id":"t1","time":1,"amount":Infinity,"v":[0%s]}' % ("," + ZEROS),
        '{"transaction_id":"t1","time":1,"amount":1,"v":[NaN%s]}' % ("," + ZEROS),
        '{"transaction_id":"t1","time":1,"amount":1e9,"v":[0%s]}' % ("," + ZEROS),  # above max
        '{"transaction_id":"t1","time":1,"amount":1,"v":[0%s],"x":1}' % ("," + ZEROS),  # unknown field
        '{"transaction_id":"","time":1,"amount":1,"v":[0%s]}' % ("," + ZEROS),  # empty id
    ],
)
def test_predict_rejects_invalid_values(client, raw):
    r = client.post("/predict", content=raw, headers={"content-type": "application/json"})
    assert r.status_code == 422


def test_metrics_endpoint(client):
    client.post("/predict", json=payload())
    body = client.get("/metrics").text
    assert "http_requests_total" in body
    assert "inference_cache_requests_total" in body
    assert "model_scoring_seconds" in body


def test_samples_404_when_model_has_none(client):
    assert client.get("/samples").status_code == 404


def test_samples_served_with_model_version(client):
    from app.main import app

    sample = {"time": 1.0, "amount": 2.0, "v": [0.0] * 28}
    app.state.samples = {"source": "synthetic", "typical": [sample], "suspicious": [sample]}
    try:
        body = client.get("/samples").json()
    finally:
        app.state.samples = None
    assert body["model_version"] == "test"
    assert body["typical"] == [sample] and body["suspicious"] == [sample]
