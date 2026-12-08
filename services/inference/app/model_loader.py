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
    version: str

    def score(self, time: float, amount: float, v: list[float]) -> float:
        row = pd.DataFrame([[time, *v, amount]], columns=self.features)
        return float(self.model.predict_proba(row)[0][1])


def load_bundle() -> ModelBundle:
    model_dir = Path(os.getenv("MODEL_DIR", DEFAULT_MODEL_DIR))
    meta = json.loads((model_dir / "model_meta.json").read_text())
    model = joblib.load(model_dir / "fraud_model.joblib")
    return ModelBundle(
        model=model,
        features=meta["features"],
        threshold=meta["threshold"],
        version=meta["model_version"],
    )