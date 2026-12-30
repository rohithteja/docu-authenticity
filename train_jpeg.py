"""Train an aligned JPEG recompression baseline on paired synthetic scans."""

import io
import json

import cv2
import numpy as np
from PIL import Image
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import confusion_matrix, roc_auc_score
from sklearn.preprocessing import StandardScaler

from jpeg_model import PATH, vector
from train import paper
from vision import jpeg


def encode_features(a, quality):
    data = cv2.imencode(".jpg", a, [cv2.IMWRITE_JPEG_QUALITY, quality])[1].tobytes()
    with Image.open(io.BytesIO(data)) as im:
        return vector(np.asarray(im), im.quantization[0])


def pairs(start, stop):
    x = []
    for seed in range(start, stop):
        a, rng = paper(seed)
        first = int(rng.integers(55, 96))
        final = int(rng.integers(73, 99))
        x.extend([encode_features(a, final), encode_features(jpeg(a, first), final)])
    return np.array(x), np.tile([0, 1], stop - start)


if __name__ == "__main__":
    x, y = pairs(500, 740)
    xt, yt = pairs(740, 800)
    scaler = StandardScaler().fit(x)
    clf = LogisticRegression(alpha=4.0, max_iter=500, random_state=0).fit(scaler.transform(x), y)
    p = clf.predict_proba(scaler.transform(xt))[:, 1]
    metrics = {
        "train_pairs": len(y) // 2,
        "test_pairs": len(yt) // 2,
        "auroc": roc_auc_score(yt, p),
        "confusion": confusion_matrix(yt, p >= 0.5).tolist(),
    }
    model = {
        "mean": scaler.mean_.tolist(),
        "scale": scaler.scale_.tolist(),
        "weights": clf.coef_[0].tolist(),
        "bias": float(clf.intercept_[0]),
        "metrics": metrics,
    }
    PATH.write_text(json.dumps(model, indent=2))
    print(metrics)
