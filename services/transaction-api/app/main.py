import os
import uuid
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Annotated

import httpx
from fastapi import FastAPI, HTTPException, Request, Response
from fastapi.exceptions import RequestValidationError
from fastapi.responses import HTMLResponse, JSONResponse
from pydantic import BaseModel, ConfigDict, Field

from app.metrics import DECISIONS, setup_metrics
from app.tracing import current_trace_id, setup_tracing

INFERENCE_URL = os.getenv("INFERENCE_URL", "http://localhost:8000")
MAX_AMOUNT = 1_000_000
# Only for an inference service that doesn't send its model's own review threshold yet.
DEFAULT_REVIEW_THRESHOLD = 0.3
# The fraud-check web page: one self-contained file, read once at startup.
INDEX_HTML = (Path(__file__).parent / "static" / "index.html").read_text()
# Browser-facing addresses of the monitoring tools, for the page's Monitoring view.
# Unset (as in Kubernetes, where they are only reachable by port-forward) hides them.
MONITORING_URLS = {
    "grafana": os.getenv("GRAFANA_URL", ""),
    "jaeger": os.getenv("JAEGER_URL", ""),
    "prometheus": os.getenv("PROMETHEUS_URL", ""),
}

# A real number: JSON ints are fine, but no numeric strings, booleans, NaN or Infinity.
Finite = Annotated[float, Field(strict=True, allow_inf_nan=False)]


class TransactionIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    time: Finite = Field(ge=0)
    amount: Finite = Field(ge=0, le=MAX_AMOUNT)
    v: list[Finite] = Field(min_length=28, max_length=28)
    merchant: str | None = Field(default=None, max_length=128)


class Decision(BaseModel):
    transaction_id: str
    decision: str  # APPROVE | REVIEW | DECLINE
    fraud_probability: float
    cached: bool
    review_threshold: float
    decline_threshold: float


@asynccontextmanager
async def lifespan(app: FastAPI):
    app.state.http = httpx.AsyncClient(base_url=INFERENCE_URL, timeout=2.0)
    yield
    await app.state.http.aclose()


app = FastAPI(title="Transaction API", version="1.0.0", lifespan=lifespan)
setup_metrics(app, "transaction-api")
setup_tracing(app, "transaction-api")


@app.exception_handler(RequestValidationError)
async def validation_error(request: Request, exc: RequestValidationError):
    # The default handler echoes the rejected input back, which can't be encoded as
    # JSON when it is NaN or Infinity (that would turn a 422 into a 500).
    errors = [{"type": e["type"], "loc": list(e["loc"]), "msg": e["msg"]} for e in exc.errors()]
    return JSONResponse(status_code=422, content={"detail": errors})


@app.get("/", include_in_schema=False)
def index():
    return HTMLResponse(INDEX_HTML)


@app.get("/ui/config", include_in_schema=False)
def ui_config():
    return {key: url.rstrip("/") for key, url in MONITORING_URLS.items() if url}


@app.get("/ui/samples", include_in_schema=False)
async def ui_samples():
    """Preset transactions for the page, from the inference service's held-out test set."""
    try:
        r = await app.state.http.get("/samples")
        r.raise_for_status()
    except httpx.HTTPError:
        raise HTTPException(status_code=404, detail="No demo samples available")
    return r.json()


@app.get("/health")
def health():
    return {"status": "ok"}


@app.get("/ready")
async def ready():
    try:
        r = await app.state.http.get("/ready")
        r.raise_for_status()
    except httpx.HTTPError:
        raise HTTPException(status_code=503, detail="Inference service unavailable")
    return {"status": "ready"}


@app.post("/transactions", response_model=Decision)
async def submit(txn: TransactionIn, response: Response):
    txn_id = str(uuid.uuid4())
    if trace_id := current_trace_id():
        response.headers["X-Trace-Id"] = trace_id  # lets the page link to this request in Jaeger
    body = {"transaction_id": txn_id, "time": txn.time, "amount": txn.amount, "v": txn.v}
    try:
        r = await app.state.http.post("/predict", json=body)
        r.raise_for_status()
    except httpx.HTTPError:
        raise HTTPException(status_code=502, detail="Scoring failed")
    pred = r.json()

    p = pred["fraud_probability"]
    review_at = pred.get("review_threshold", DEFAULT_REVIEW_THRESHOLD)
    decision = "DECLINE" if pred["is_fraud"] else "REVIEW" if p >= review_at else "APPROVE"
    DECISIONS.labels(decision).inc()
    return Decision(
        transaction_id=txn_id,
        decision=decision,
        fraud_probability=p,
        cached=pred.get("cached", False),
        review_threshold=review_at,
        decline_threshold=pred["threshold"],
    )
