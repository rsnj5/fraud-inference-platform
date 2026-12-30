"""Compare the model in train.py with simpler and more complex alternatives.

Usage: python ml/compare_models.py    (about 2 to 3 minutes on the Kaggle data)

Every model gets the same 5 folds of the training split. The hold-out is never used, so
the results can guide the choice of model without biasing the final evaluation.
"""
import time

import numpy as np
from sklearn.ensemble import ExtraTreesClassifier
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import average_precision_score, precision_score, recall_score
from sklearn.model_selection import StratifiedKFold, cross_val_predict, train_test_split
from sklearn.neural_network import MLPClassifier
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler

from train import FEATURES, SEED, best_threshold, build_model, load_data

MODELS = {
    "Logistic Regression": make_pipeline(StandardScaler(), LogisticRegression(max_iter=1000)),
    "Neural network (64, 32)": make_pipeline(
        StandardScaler(),
        MLPClassifier((64, 32), alpha=1e-3, batch_size=1024, early_stopping=True,
                      max_iter=40, random_state=SEED),
    ),
    "Gradient boosting (used)": build_model(),
    "Extra Trees": ExtraTreesClassifier(200, min_samples_leaf=2, n_jobs=4, random_state=SEED,
                                        class_weight="balanced_subsample"),
}


def score_ms(model, row, n=200) -> float:
    """Median time to score one transaction, as the inference service does."""
    if "n_jobs" in model.get_params():
        model.set_params(n_jobs=1)  # starting threads for one row only slows it down
    times = []
    for _ in range(n):
        start = time.perf_counter()
        model.predict_proba(row)
        times.append((time.perf_counter() - start) * 1000)
    return float(np.median(times))


def main():
    df = load_data()
    X, _, y, _ = train_test_split(
        df[FEATURES], df["Class"], test_size=0.2, stratify=df["Class"], random_state=SEED
    )
    folds = StratifiedKFold(5, shuffle=True, random_state=SEED)
    print(f"{'model':26}{'PR-AUC':>8}{'precision':>11}{'recall':>8}{'false alarms':>14}{'ms/score':>10}  PR-AUC per fold")
    for name, model in MODELS.items():
        scores = cross_val_predict(model, X, y, cv=folds, method="predict_proba")[:, 1]
        preds = scores >= best_threshold(y, scores)
        per_fold = [average_precision_score(y.iloc[i], scores[i]) for _, i in folds.split(X, y)]
        ms = score_ms(model.fit(X, y), X.iloc[[0]])
        print(
            f"{name:26}{average_precision_score(y, scores):8.3f}{precision_score(y, preds):11.1%}"
            f"{recall_score(y, preds):8.1%}{int((preds & (y == 0)).sum()):14}{ms:10.1f}  "
            + " ".join(f"{p:.3f}" for p in per_fold),
            flush=True,
        )


if __name__ == "__main__":
    main()
