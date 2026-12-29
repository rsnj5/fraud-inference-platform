import json

import joblib
import numpy as np
import pandas as pd
import pytest
from fastapi.testclient import TestClient
from sklearn.ensemble import HistGradientBoostingClassifier

FEATURES = ["Time"] + [f"V{i}" for i in range(1, 29)] + ["Amount"]


@pytest.fixture(scope="session")
def client(tmp_path_factory):
    d = tmp_path_factory.mktemp("models")
    rng = np.random.default_rng(0)
    X = pd.DataFrame(rng.normal(size=(500, 30)), columns=FEATURES)
    y = (X["V1"] + rng.normal(size=500) > 1.5).astype(int)
    joblib.dump(HistGradientBoostingClassifier(max_iter=20).fit(X, y), d / "fraud_model.joblib")
    (d / "model_meta.json").write_text(
        json.dumps({"model_version": "test", "features": FEATURES,
                    "threshold": 0.5, "review_threshold": 0.1})
    )

    import os
    os.environ["MODEL_DIR"] = str(d)
    from app.main import app

    with TestClient(app) as c:  # context manager runs the lifespan
        yield c