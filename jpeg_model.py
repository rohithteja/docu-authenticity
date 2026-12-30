"""Small aligned recompression classifier. Inputs are decoded luminance and the final DQT."""

import json
from functools import lru_cache

import cv2
import numpy as np

from vision import MODELS

PATH = MODELS / "jpeg.json"


def vector(gray, table):
    """Measure gaps and concentration across ten low-frequency AC histograms."""
    h, w = gray.shape
    blocks = gray[: h // 8 * 8, : w // 8 * 8].reshape(h // 8, 8, w // 8, 8)
    blocks = blocks.transpose(0, 2, 1, 3).reshape(-1, 8, 8).astype("float32")
    basis = cv2.dct(np.eye(8, dtype="float32"), flags=cv2.DCT_ROWS).T
    dct = basis @ blocks @ basis.T
    result = []
    for u, v in [(0, 1), (1, 0), (1, 1), (0, 2), (2, 0), (2, 1), (1, 2), (2, 2), (0, 3), (3, 0)]:
        q = max(table[u * 8 + v], 1)
        coeff = np.rint(np.abs(dct[:, u, v]) / q).astype(int)
        counts = np.bincount(coeff, minlength=33)[:33]
        mass = counts[1:].astype(float) / max(1, counts[1:].sum())
        dips = np.minimum(mass[2:], mass[:-2]) - mass[1:-1]
        result.extend(
            [
                q,
                counts[0] / len(coeff),
                mass[0],
                mass.max(),
                np.abs(np.diff(mass)).sum(),
                np.maximum(dips, 0).sum(),
                float(np.square(mass).sum()),
            ]
        )
    return np.array(result)


@lru_cache
def weights():
    return json.loads(PATH.read_text())


def recompression(gray, table):
    if min(gray.shape) < 128 or not table or len(table) != 64:
        return None
    model = weights()
    x = (vector(gray, table) - model["mean"]) / model["scale"]
    logit = x @ model["weights"] + model["bias"]
    return float(1 / (1 + np.exp(-np.clip(logit, -40, 40))))
