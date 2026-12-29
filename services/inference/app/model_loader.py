import json
import os
from dataclasses import dataclass
from pathlib import Path

import joblib
import pandas as pd

# repo_root/ml/models by default; override with MODEL_DIR (used in Docker/K8s)
_here = Path(__file__).resolve()
DEFAULT_MODEL_DIR = (
    _here.parents[3] if len(_here.parents) > 3 else _here.parent
) / "ml" / "models"


@dataclass
class ModelBundle:
    model: object
    features: list[str]
    threshold: float
    review_threshold: float
    version: str

    def score(self, time: float, amount: float, v: list[float]) -> float:
        row = pd.DataFrame([[time, *v, amount]], columns=self.features)
        return float(self.model.predict_proba(row)[0][1])


def model_dir() -> Path:
    return Path(os.getenv("MODEL_DIR", DEFAULT_MODEL_DIR))


def load_samples() -> dict | None:
    """Demo transactions written by ml/train.py next to the model, if present."""
    path = model_dir() / "demo_samples.json"
    return json.loads(path.read_text()) if path.exists() else None


def load_bundle() -> ModelBundle:
    model_dir_ = model_dir()
    meta = json.loads((model_dir_ / "model_meta.json").read_text())
    model = joblib.load(model_dir_ / "fraud_model.joblib")
    return ModelBundle(
        model=model,
        features=meta["features"],
        threshold=meta["threshold"],
        review_threshold=meta["review_threshold"],
        version=meta["model_version"],
    )