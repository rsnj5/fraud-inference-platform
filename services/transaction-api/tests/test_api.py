import httpx
import pytest
from fastapi.testclient import TestClient

from app.main import app


def fake_inference(is_fraud: bool, prob: float):
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200, json={"fraud_probability": prob, "is_fraud": is_fraud, "cached": False}
        )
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


def test_rejects_bad_payload():
    with TestClient(app) as c:
        assert c.post("/transactions", json={"time": 1, "amount": 5, "v": [1]}).status_code == 422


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
