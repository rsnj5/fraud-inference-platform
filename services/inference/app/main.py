import os
from contextlib import asynccontextmanager

from fastapi import FastAPI, HTTPException

from app.cache import PredictionCache
from app.model_loader import ModelBundle, load_bundle
from app.schemas import Prediction, Transaction


@asynccontextmanager
async def lifespan(app: FastAPI):
    app.state.bundle = load_bundle()
    app.state.cache = PredictionCache(os.getenv("REDIS_URL"))
    yield
    app.state.bundle = None


app = FastAPI(title="Fraud Inference Service", version="1.0.0", lifespan=lifespan)


def get_bundle() -> ModelBundle:
    bundle = getattr(app.state, "bundle", None)
    if bundle is None:
        raise HTTPException(status_code=503, detail="Model not loaded")
    return bundle


@app.get("/health")
def health():
    return {"status": "ok"}


@app.get("/ready")
def ready():
    bundle = get_bundle()
    return {"status": "ready", "model_version": bundle.version}


@app.post("/predict", response_model=Prediction)
def predict(txn: Transaction):
    bundle = get_bundle()
    cache: PredictionCache = app.state.cache

    key = cache.key(bundle.version, txn.time, txn.amount, txn.v)
    prob = cache.get(key)
    cached = prob is not None
    if not cached:
        prob = bundle.score(txn.time, txn.amount, txn.v)
        cache.set(key, prob)

    return Prediction(
        transaction_id=txn.transaction_id,
        fraud_probability=round(prob, 6),
        is_fraud=prob >= bundle.threshold,
        threshold=bundle.threshold,
        model_version=bundle.version,
        cached=cached,
    )