import os
from contextlib import asynccontextmanager

from fastapi import FastAPI, HTTPException, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse

from app.cache import PredictionCache
from app.metrics import CACHE_REQUESTS, PREDICTIONS, SCORE_LATENCY, setup_metrics
from app.model_loader import ModelBundle, load_bundle, load_samples
from app.schemas import Prediction, Transaction
from app.tracing import setup_tracing


@asynccontextmanager
async def lifespan(app: FastAPI):
    app.state.bundle = load_bundle()
    app.state.samples = load_samples()
    app.state.cache = PredictionCache(os.getenv("REDIS_URL"))
    yield
    app.state.bundle = None


app = FastAPI(title="Fraud Inference Service", version="1.0.0", lifespan=lifespan)
setup_metrics(app, "inference")
setup_tracing(app, "inference")


@app.exception_handler(RequestValidationError)
async def validation_error(request: Request, exc: RequestValidationError):
    # The default handler echoes the rejected input back, which can't be encoded as
    # JSON when it is NaN or Infinity (that would turn a 422 into a 500).
    errors = [{"type": e["type"], "loc": list(e["loc"]), "msg": e["msg"]} for e in exc.errors()]
    return JSONResponse(status_code=422, content={"detail": errors})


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


@app.get("/samples", include_in_schema=False)
def samples():
    """Held-out test transactions for the demo page's presets."""
    data = getattr(app.state, "samples", None)
    if not data:
        raise HTTPException(status_code=404, detail="No demo samples for this model")
    return {"model_version": get_bundle().version, **data}


@app.post("/predict", response_model=Prediction)
def predict(txn: Transaction):
    bundle = get_bundle()
    cache: PredictionCache = app.state.cache

    key = cache.key(bundle.version, txn.time, txn.amount, txn.v)
    prob = cache.get(key)
    cached = prob is not None
    CACHE_REQUESTS.labels("hit" if cached else "miss").inc()
    if not cached:
        with SCORE_LATENCY.time():
            prob = bundle.score(txn.time, txn.amount, txn.v)
        cache.set(key, prob)

    is_fraud = prob >= bundle.threshold
    PREDICTIONS.labels("fraud" if is_fraud else "legit").inc()

    return Prediction(
        transaction_id=txn.transaction_id,
        fraud_probability=round(prob, 6),
        is_fraud=is_fraud,
        threshold=bundle.threshold,
        review_threshold=bundle.review_threshold,
        model_version=bundle.version,
        cached=cached,
    )
