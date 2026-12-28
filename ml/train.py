"""Train a fraud detection model and save it with its metadata.

Uses ml/data/creditcard.csv (Kaggle) if present, else generates synthetic data
with the same schema.
"""
import json
import os
from pathlib import Path

import joblib
import numpy as np
import pandas as pd
from sklearn.ensemble import HistGradientBoostingClassifier
from sklearn.metrics import (
    average_precision_score,
    classification_report,
    precision_recall_curve,
    roc_auc_score,
)
from sklearn.model_selection import train_test_split

ROOT = Path(__file__).parent
DATA_PATH = ROOT / "data" / "creditcard.csv"
MODEL_PATH = ROOT / "models" / "fraud_model.joblib"
META_PATH = ROOT / "models" / "model_meta.json"
SAMPLES_PATH = ROOT / "models" / "demo_samples.json"
SAMPLES_PER_CLASS = 40

FEATURES = ["Time"] + [f"V{i}" for i in range(1, 29)] + ["Amount"]
SEED = 42


def make_synthetic(n=60_000, fraud_rate=0.005, seed=SEED) -> pd.DataFrame:
    rng = np.random.default_rng(seed)
    n_fraud = int(n * fraud_rate)
    n_legit = n - n_fraud

    legit = rng.normal(0, 1, size=(n_legit, 28))
    fraud = rng.normal(0, 1.4, size=(n_fraud, 28))
    # fraud shifts a handful of components, similar to the real PCA features
    shift = {1: -2.5, 3: 2.0, 4: 1.5, 9: -2.0, 10: -2.5, 11: 2.0, 13: -3.0, 16: -2.0}
    for idx, s in shift.items():
        fraud[:, idx - 1] += s

    df = pd.DataFrame(np.vstack([legit, fraud]), columns=[f"V{i}" for i in range(1, 29)])
    df["Time"] = rng.uniform(0, 172_800, size=n)
    df["Amount"] = np.concatenate(
        [rng.lognormal(3.2, 1.2, n_legit), rng.lognormal(4.0, 1.6, n_fraud)]
    ).round(2)
    df["Class"] = np.concatenate([np.zeros(n_legit), np.ones(n_fraud)]).astype(int)
    return df.sample(frac=1, random_state=seed).reset_index(drop=True)


def load_data() -> pd.DataFrame:
    if DATA_PATH.exists():
        print(f"Using real dataset: {DATA_PATH}")
        return pd.read_csv(DATA_PATH)
    print("creditcard.csv not found, generating synthetic data")
    return make_synthetic()


def best_threshold(y_true, scores) -> float:
    """Threshold that maximises F1 on the precision-recall curve."""
    precision, recall, thresholds = precision_recall_curve(y_true, scores)
    f1 = 2 * precision[:-1] * recall[:-1] / np.clip(precision[:-1] + recall[:-1], 1e-9, None)
    return float(thresholds[np.argmax(f1)])


def demo_samples(X_test: pd.DataFrame, y_test: pd.Series, source: str) -> dict:
    """Random genuine and fraudulent transactions from the held-out test set.

    The demo page offers these as its Typical and Suspicious presets, so they always
    match the model that was just trained, and the model never saw them in training.
    They are picked at random, not by score: some fraud will be approved, as in reality.
    """
    def pick(label: int) -> list[dict]:
        rows = X_test[y_test == label]
        rows = rows.sample(min(SAMPLES_PER_CLASS, len(rows)), random_state=SEED)
        return [
            {
                "time": round(float(r["Time"]), 2),
                "amount": round(float(r["Amount"]), 2),
                "v": [round(float(r[f"V{i}"]), 6) for i in range(1, 29)],
            }
            for _, r in rows.iterrows()
        ]

    return {"source": source, "typical": pick(0), "suspicious": pick(1)}


def main():
    df = load_data()
    X, y = df[FEATURES], df["Class"]
    print(f"Rows: {len(df):,} | fraud rate: {y.mean():.4%}")

    X_train, X_test, y_train, y_test = train_test_split(
        X, y, test_size=0.2, stratify=y, random_state=SEED
    )

    model = HistGradientBoostingClassifier(
        max_iter=300,
        learning_rate=0.08,
        class_weight="balanced",
        random_state=SEED,
    )
    model.fit(X_train, y_train)

    scores = model.predict_proba(X_test)[:, 1]
    threshold = best_threshold(y_test, scores)
    preds = (scores >= threshold).astype(int)

    roc = roc_auc_score(y_test, scores)
    pr = average_precision_score(y_test, scores)
    print(f"ROC-AUC: {roc:.4f} | PR-AUC: {pr:.4f} | threshold: {threshold:.4f}")
    print(classification_report(y_test, preds, digits=4))

    MODEL_PATH.parent.mkdir(parents=True, exist_ok=True)
    joblib.dump(model, MODEL_PATH)
    META_PATH.write_text(
        json.dumps(
            {
                "model_version": os.getenv("MODEL_VERSION", "1.0.0"),
                "features": FEATURES,
                "threshold": threshold,
                "roc_auc": round(roc, 4),
                "pr_auc": round(pr, 4),
            },
            indent=2,
        )
    )
    source = "kaggle" if DATA_PATH.exists() else "synthetic"
    SAMPLES_PATH.write_text(json.dumps(demo_samples(X_test, y_test, source)))
    print(f"Saved model to {MODEL_PATH}")


if __name__ == "__main__":
    main()