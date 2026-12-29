import httpx
import pytest
from fastapi.testclient import TestClient

from app.main import app


def fake_inference(is_fraud: bool, prob: float, **extra):
    body = {"fraud_probability": prob, "is_fraud": is_fraud, "threshold": 0.9, "cached": False}
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json=body | extra)
    return httpx.AsyncClient(base_url="http://x", transport=httpx.MockTransport(handler))


BODY = {"time": 1.0, "amount": 10.0, "v": [0.0] * 28}


@pytest.mark.parametrize(
    "is_fraud,prob,expected",
    [(False, 0.01, "APPROVE"), (False, 0.5, "REVIEW"), (True, 0.97, "DECLINE")],
)
def test_decisions(is_fraud, prob, expected):
    with TestClient(app) as c:
        app.state.http = fake_inference(is_fraud, prob)
        r = c.post("/transactions", json=BODY)
    assert r.status_code == 200
    assert r.json()["decision"] == expected


@pytest.mark.parametrize(
    "prob,review_at,expected",
    [(0.02, 0.02, "REVIEW"), (0.019, 0.02, "APPROVE"), (0.35, 0.4, "APPROVE")],
)
def test_review_cutoff_comes_from_the_model(prob, review_at, expected):
    with TestClient(app) as c:
        app.state.http = fake_inference(False, prob, review_threshold=review_at)
        body = c.post("/transactions", json=BODY).json()
    assert body["decision"] == expected
    assert (body["review_threshold"], body["decline_threshold"]) == (review_at, 0.9)


def test_rejects_bad_payload():
    with TestClient(app) as c:
        assert c.post("/transactions", json={"time": 1, "amount": 5, "v": [1]}).status_code == 422


def test_accepts_json_integers_and_merchant():
    with TestClient(app) as c:
        app.state.http = fake_inference(False, 0.01)
        body = {"time": 1000, "amount": 42, "v": [0] * 28, "merchant": "shop-1"}
        assert c.post("/transactions", json=body).status_code == 200


ZEROS = ",".join(["0"] * 27)


@pytest.mark.parametrize(
    "raw",
    [
        '{"time":1,"amount":"42.5","v":[0,%s]}' % ZEROS,  # numeric string
        '{"time":1,"amount":true,"v":[0,%s]}' % ZEROS,  # boolean
        '{"time":Infinity,"amount":1,"v":[0,%s]}' % ZEROS,
        '{"time":1,"amount":1,"v":[NaN,%s]}' % ZEROS,
        '{"time":1,"amount":1e9,"v":[0,%s]}' % ZEROS,  # above max
        '{"time":1,"amount":1,"v":[0,%s],"x":1}' % ZEROS,  # unknown field
        '{"time":1,"amount":1,"v":[0,%s],"merchant":"%s"}' % (ZEROS, "m" * 129),  # merchant too long
    ],
)
def test_rejects_invalid_values(raw):
    with TestClient(app) as c:
        app.state.http = failing_inference()  # validation must reject before inference is called
        r = c.post("/transactions", content=raw, headers={"content-type": "application/json"})
    assert r.status_code == 422


def test_index_serves_the_web_page():
    with TestClient(app) as c:
        r = c.get("/")
    assert r.status_code == 200
    assert r.headers["content-type"].startswith("text/html")
    assert "Fraud Check" in r.text


def test_ui_config_lists_only_configured_tools(monkeypatch):
    import app.main as main

    monkeypatch.setattr(main, "MONITORING_URLS",
                        {"grafana": "http://g:3000/", "jaeger": "", "prometheus": "http://p:9090"})
    with TestClient(app) as c:
        assert c.get("/ui/config").json() == {"grafana": "http://g:3000", "prometheus": "http://p:9090"}


def test_metrics_endpoint():
    with TestClient(app) as c:
        r = c.get("/metrics")
    assert r.status_code == 200
    assert "http_requests_total" in r.text


def failing_inference():
    def handler(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("down", request=request)
    return httpx.AsyncClient(base_url="http://x", transport=httpx.MockTransport(handler))


def test_scoring_failure_returns_502():
    with TestClient(app) as c:
        app.state.http = failing_inference()
        assert c.post("/transactions", json=BODY).status_code == 502


def test_not_ready_when_inference_is_down():
    with TestClient(app) as c:
        app.state.http = failing_inference()
        assert c.get("/ready").status_code == 503


def test_ui_samples_passes_through_inference_samples():
    samples = {"model_version": "2.0.0", "source": "kaggle", "typical": [], "suspicious": []}

    def handler(request: httpx.Request) -> httpx.Response:
        assert request.url.path == "/samples"
        return httpx.Response(200, json=samples)

    with TestClient(app) as c:
        app.state.http = httpx.AsyncClient(base_url="http://x", transport=httpx.MockTransport(handler))
        r = c.get("/ui/samples")
    assert r.status_code == 200 and r.json() == samples


def test_ui_samples_404_when_inference_has_none():
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(404, json={"detail": "none"})

    with TestClient(app) as c:
        app.state.http = httpx.AsyncClient(base_url="http://x", transport=httpx.MockTransport(handler))
        assert c.get("/ui/samples").status_code == 404
