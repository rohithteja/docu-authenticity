"""Run uv run --group train train.py to rebuild the classification model and held-out metrics."""

import json

import cv2
import numpy as np
from sklearn.ensemble import RandomForestClassifier
from sklearn.metrics import average_precision_score, confusion_matrix, roc_auc_score

from vision import MODELS, NAMES, T, features, forest, jpeg, predict

CLASSES = ["background", "splice", "inpaint"]


def paper(seed):
    rng = np.random.default_rng(seed)
    rand = rng.integers
    h, w = 640, 512
    a = np.full((h, w), rand(221, 255), np.uint8)
    for y in range(40, 610, int(rand(30, 58))):
        for x in [24, 330]:
            cv2.putText(
                a,
                str(rand(10000, 10000000)),
                (x + int(rand(20)), y),
                int(rand(4)),
                float(rng.uniform(0.45, 0.95)),
                int(rand(20, 155)),
                int(rand(1, 3)),
                cv2.LINE_AA,
            )
        if rng.random() < 0.45:
            cv2.line(a, (20, y + 10), (490, y + 10), int(rand(80, 210)), 1)
    a = np.clip(a + rng.normal(0, rng.uniform(3, 8), a.shape), 0, 255).astype("uint8")
    return a, rng


def document(seed):
    a, rng = paper(seed)
    h, w = a.shape
    rand = rng.integers
    if rng.random() < 0.4:
        a = jpeg(a, int(rand(79, 98)))
    mask = np.zeros_like(a)
    for k in [1, 2]:
        x, y = int(rand(18, 310)), int(rand(36, 155)) + 265 * (k - 1)
        region = np.s_[y : y + int(rand(76, 144)), x : x + int(rand(98, 180))]
        mask[region] = k
        if k == 1:
            donor = np.full(a[region].shape, rand(216, 255), np.uint8)
            cv2.putText(donor, str(rand(100, 99999)), (9, 53), 0, 0.9, 45, 2, cv2.LINE_AA)
            donor = donor + rng.normal(0, rng.choice([1, 11, 15, 19]), donor.shape)
            a[region] = np.clip(donor, 0, 255)
        else:
            a = cv2.inpaint(a, (mask == 2).astype("uint8"), 3, cv2.INPAINT_TELEA)
    if rng.random() < 0.7:
        a = jpeg(a, int(rand(81, 99)))
    x = features(a)[0].reshape(-1, len(NAMES))
    y = np.stack([(mask == k).reshape(h // T, T, w // T, T).mean((1, 3)) for k in range(3)]).argmax(
        0
    )
    return x, y.ravel()


def dataset(start, stop):
    return [np.concatenate(v) for v in zip(*(document(i) for i in range(start, stop)))]


if __name__ == "__main__":
    x, y = dataset(0, 100)
    xt, yt = dataset(100, 130)
    clf = RandomForestClassifier(
        n_estimators=48, max_depth=10, min_samples_leaf=6, random_state=14, n_jobs=2
    ).fit(x, y)
    trees = []
    for estimator in clf.estimators_:
        t = estimator.tree_
        probs = t.value[:, 0, :]
        trees.append(
            [
                v.tolist()
                for v in [
                    t.children_left,
                    t.children_right,
                    t.feature,
                    t.threshold,
                    (probs / probs.sum(1, keepdims=True)).round(7),
                ]
            ]
        )
    (MODELS / "forest.json").write_text(json.dumps(trees, separators=(",", ":")))
    forest.cache_clear()
    p = predict(xt.reshape(-1, 1, len(NAMES)))[:, 0, :]
    np.testing.assert_allclose(p, clf.predict_proba(xt), atol=1e-6)
    pred = p.argmax(1)
    metrics = {
        "train_docs": 100,
        "test_docs": 30,
        "test_tiles": len(yt),
        "classes": CLASSES,
        "auroc": roc_auc_score(yt > 0, 1 - p[:, 0]),
        "average_precision": average_precision_score(yt > 0, 1 - p[:, 0]),
        "prevalence": float((yt > 0).mean()),
        "confusion": confusion_matrix(yt, pred).tolist(),
        "importance": dict(zip(NAMES, clf.feature_importances_.tolist())),
    }
    (MODELS / "metrics.json").write_text(json.dumps(metrics, indent=2))
    print(metrics)
