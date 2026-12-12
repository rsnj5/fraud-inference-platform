import os
import uuid
from contextlib import asynccontextmanager

import httpx
from fastapi import FastAPI, HTTPException
from pydantic import BaseModel, Field

from app.metrics import DECISIONS, setup_metrics
from app.tracing import setup_tracing

INFERENCE_URL = os.getenv("INFERENCE_URL", "http://localhost:8000")


class TransactionIn(BaseModel):
    time: float = Field(ge=0)
    amount: float = Field(ge=0)
    v: list[float] = Field(min_length=28, max_length=28)
    merchant: str | None = None


class Decision(BaseModel):
    transaction_id: str
    decision: str  # APPROVE | REVIEW | DECLINE
    fraud_probability: float
    cached: bool


@asynccontextmanager
async def lifespan(app: FastAPI):
    app.state.http = httpx.AsyncClient(base_url=INFERENCE_URL, timeout=2.0)
    yield
    await app.state.http.aclose()


app = FastAPI(title="Transaction API", version="1.0.0", lifespan=lifespan)
setup_metrics(app, "transaction-api")
setup_tracing(app, "transaction-api")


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
async def submit(txn: TransactionIn):
    txn_id = str(uuid.uuid4())
    body = {"transaction_id": txn_id, "time": txn.time, "amount": txn.amount, "v": txn.v}
    try:
        r = await app.state.http.post("/predict", json=body)
        r.raise_for_status()
    except httpx.HTTPError:
        raise HTTPException(status_code=502, detail="Scoring failed")
    pred = r.json()

    p = pred["fraud_probability"]
    decision = "DECLINE" if pred["is_fraud"] else "REVIEW" if p >= 0.3 else "APPROVE"
    DECISIONS.labels(decision).inc()
    return Decision(
        transaction_id=txn_id,
        decision=decision,
        fraud_probability=p,
        cached=pred.get("cached", False),
    )
