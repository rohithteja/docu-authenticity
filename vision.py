"""Common feature extractor for training and serving. All maps use image coordinates."""

import json
from functools import lru_cache
from pathlib import Path

import cv2
import numpy as np
from PIL import Image

from fetch_model import PATH

MODELS = Path(__file__).parent / "models"
T = 32
NAMES = [
    "residual",
    "relative residual",
    "local residual contrast",
    "ELA",
    "ELA ratio",
    "intensity spread",
    "edge density",
    "JPEG grid",
    "relative brightness",
    "local ELA contrast",
]


def jpeg(gray, quality):
    data = cv2.imencode(".jpg", gray, [cv2.IMWRITE_JPEG_QUALITY, quality])[1]
    return cv2.imdecode(data, cv2.IMREAD_GRAYSCALE)


def features(gray):
    h, w = gray.shape
    gray = cv2.copyMakeBorder(gray, 0, -h % T, 0, -w % T, cv2.BORDER_REFLECT)
    m, n = np.array(gray.shape) // T

    def tiles(a):
        return a.reshape(m, T, n, T).transpose(0, 2, 1, 3).reshape(m, n, -1)

    def contrast(x):
        return (x + 0.25) / (cv2.blur(x, (9, 9)) + 0.25)

    def relative(x):
        return (x + 0.25) / (np.median(x) + 0.25)

    def clipped(a):
        return tiles(np.minimum(a, 12)).mean(2)

    g = gray.astype("float32")
    noise = np.abs(g - cv2.GaussianBlur(g, (5, 5), 1))
    ela = np.abs(g - jpeg(gray, 90))
    r, e = clipped(noise), clipped(ela)
    changes = np.minimum(np.abs(g - np.roll(g, 1, axis=1)), 20)
    grid = tiles(changes)[:, :, ::8].mean(2) / (tiles(changes).mean(2) + 0.1)
    x = np.stack(
        [
            r,
            relative(r),
            contrast(r),
            e,
            relative(e),
            tiles(g).std(2),
            tiles(noise > 15).mean(2),
            grid,
            relative(tiles(g).mean(2)),
            contrast(e),
        ],
        axis=2,
    )
    return x, ela[:h, :w], noise[:h, :w]


@lru_cache
def forest():
    return json.loads((MODELS / "forest.json").read_text())


def predict(x):
    """Vectorised inference on a data-only export of sklearn trees."""
    flat = x.reshape(-1, len(NAMES)).astype("float32")
    votes = np.zeros((len(flat), 3))
    for tree in forest():
        left, right, feature, threshold = (np.array(t) for t in tree[:4])
        nodes = np.zeros(len(flat), dtype=int)
        while True:
            active = np.where(left[nodes] != -1)[0]
            if not len(active):
                break
            idx = nodes[active]
            side = flat[active, feature[idx]] <= threshold[idx]
            nodes[active] = np.where(side, left[idx], right[idx])
        votes += np.array(tree[4])[nodes]
    return (votes / len(forest())).reshape(*x.shape[:2], 3)


def clone_mask(gray):
    """Match distinctive ORB descriptors then require a common spatial translation."""
    mask = np.zeros_like(gray)
    points, des = cv2.ORB_create(nfeatures=3000, fastThreshold=12).detectAndCompute(gray, None)
    if des is None or len(des) < 12:
        return mask, 0
    groups = {}
    for a, b in enumerate(cv2.BFMatcher(cv2.NORM_HAMMING).knnMatch(des, des, k=3)):
        if len(b) < 3 or b[1].distance > 28 or b[1].distance >= 0.72 * b[2].distance:
            continue
        j = b[1].trainIdx
        if a >= j:
            continue
        u, v = sorted([np.array(points[k].pt) for k in (a, j)], key=lambda p: p[1])
        if np.linalg.norm(v - u) < max(64, min(gray.shape) * 0.12):
            continue
        groups.setdefault(tuple(np.rint((v - u) / 5)), []).append([u, v])
    best = max(groups.values(), key=len, default=[])
    if len(best) < 12:
        return mask, 0
    for pts in np.array(best).transpose(1, 0, 2).astype("int32"):
        hull = cv2.convexHull(np.ascontiguousarray(pts))
        if cv2.contourArea(hull) < 800 or cv2.contourArea(hull) > gray.size * 0.12:
            return np.zeros_like(gray), 0
        cv2.fillConvexPoly(mask, hull, 255)
    return cv2.dilate(mask, np.ones((25, 25), np.uint8)), len(best)


def compression(gray):
    """A weak DCT histogram periodicity cue. Only interpret for original-size JPEGs."""
    h, w = gray.shape
    b = gray[: h // 8 * 8, : w // 8 * 8].astype("float32").reshape(h // 8, 8, w // 8, 8)
    blocks = b.transpose(0, 2, 1, 3).reshape(-1, 8, 8)
    basis = cv2.dct(np.eye(8, dtype="float32"), flags=cv2.DCT_ROWS).T
    ac = (basis @ blocks @ basis.T)[:, 0, 1]
    counts = np.histogram(np.abs(ac), bins=np.arange(1.5, 65.5))[0]
    if counts.sum() < 400:
        return None
    dips = (counts[1:-1] < 0.25 * np.minimum(counts[2:], counts[:-2])) & (counts[:-2] > 6)
    return int(dips.sum())


@lru_cache
def vit():
    import onnxruntime as rt

    opts = rt.SessionOptions()
    opts.intra_op_num_threads = 2
    return rt.InferenceSession(str(PATH), opts, providers=["CPUExecutionProvider"])


def ai_signal(rgb):
    if not PATH.exists():
        return None
    session = vit()
    pixels = Image.fromarray(rgb).resize((224, 224), Image.Resampling.BILINEAR)
    x = np.array(pixels, dtype="float32").transpose(2, 0, 1)[None] / 127.5 - 1
    logits = session.run(None, {session.get_inputs()[0].name: x})[0][0]
    votes = np.exp(logits - logits.max())
    return float(votes[1] / votes.sum())


def sd1_watermark(rgb):
    """Check the public CompVis StableDiffusionV1 dwtDct marker on the native pixel grid.

    The low-pass Haar band is half the sum of each 2x2 chroma block.
    Compute all votes as array operations so inference needs no PyTorch dependency.
    """
    target = np.unpackbits(np.frombuffer(b"StableDiffusionV1", dtype=np.uint8))
    rows, cols = (dim // 8 for dim in rgb.shape[:2])
    if rows * cols < 3 * target.size:
        return None
    chroma = cv2.cvtColor(rgb[: rows * 8, : cols * 8], cv2.COLOR_RGB2YUV)[:, :, 1]
    lowpass = chroma.reshape(rows * 4, 2, cols * 4, 2).sum((1, 3), dtype=np.uint16)
    blocks = lowpass.reshape(rows, 4, cols, 4).transpose(0, 2, 1, 3).reshape(-1, 16)
    votes = blocks[:, 1:].max(axis=1) % 72 > 36
    positions = np.arange(votes.size) % target.size
    ones = np.bincount(positions, weights=votes)
    majority = ones * 2 > np.bincount(positions)
    return bool(np.array_equal(majority, target))
