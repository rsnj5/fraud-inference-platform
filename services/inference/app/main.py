from contextlib import asynccontextmanager

from fastapi import FastAPI, HTTPException

from app.model_loader import ModelBundle, load_bundle
from app.schemas import Prediction, Transaction


@asynccontextmanager
async def lifespan(app: FastAPI):
    app.state.bundle = load_bundle()  # load once at startup, not per request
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
    """Liveness: the process is up."""
    return {"status": "ok"}


@app.get("/ready")
def ready():
    """Readiness: the model is loaded and we can serve traffic."""
    bundle = get_bundle()
    return {"status": "ready", "model_version": bundle.version}


@app.post("/predict", response_model=Prediction)
def predict(txn: Transaction):
    bundle = get_bundle()
    prob = bundle.score(txn.time, txn.amount, txn.v)
    return Prediction(
        transaction_id=txn.transaction_id,
        fraud_probability=round(prob, 6),
        is_fraud=prob >= bundle.threshold,
        threshold=bundle.threshold,
        model_version=bundle.version,
    )