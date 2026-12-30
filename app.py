import json
import os
from functools import lru_cache
from pathlib import Path
from threading import Lock

import pymupdf
from flask import Flask, render_template, request, send_from_directory
from PIL import Image, UnidentifiedImageError

from analysis import InputError, analyze
from jpeg_model import weights
from vision import MODELS

app = Flask(__name__, static_folder="public/static", static_url_path="/static")


def configure(hosted):
    # Vercel handles domain routing. Restrict the standalone demo to local requests.
    app.config.update(
        HOSTED=hosted,
        MAX_CONTENT_LENGTH=(4 if hosted else 15) * 1024 * 1024,
        TRUSTED_HOSTS=None if hosted else ["127.0.0.1", "localhost"],
    )


configure(
    os.getenv("VERCEL") == "1"
    or bool(os.getenv("VERCEL_URL") or os.getenv("AWS_LAMBDA_FUNCTION_NAME"))
)

SAMPLES = Path(__file__).parent / "samples"
EXAMPLES = [
    "invoice-revised.pdf",
    "invoice-original.pdf",
    "invoice-splice.jpg",
    "duplicate-stamp.png",
    "erased-terms.jpg",
    "watermark-demo.png",
    "recompressed.jpg",
]
# PyMuPDF and the shared OCR instance run serially.
lock = Lock()


@app.after_request
def headers(response):
    response.headers["Content-Security-Policy"] = (
        "default-src 'self'; img-src 'self' data:; "
        "style-src 'self' 'unsafe-inline'; frame-ancestors 'none'; object-src 'none'; base-uri 'none'"
    )
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["Cache-Control"] = "no-store"
    return response


@app.get("/")
def home():
    return render_template(
        "index.html",
        hosted=app.config["HOSTED"],
        limit_mb=app.config["MAX_CONTENT_LENGTH"] // (1024 * 1024),
    )


@app.get("/api/metrics")
def metrics():
    return {**json.loads((MODELS / "metrics.json").read_text()), "jpeg": weights()["metrics"]}


@lru_cache(maxsize=7)
def example(name, hosted=False):
    return analyze((SAMPLES / name).read_bytes(), hosted=hosted)


@app.get("/api/example/<name>")
def demo(name):
    if name not in EXAMPLES:
        return {"error": "Unknown example."}, 404
    with lock:
        return example(name, app.config["HOSTED"])


@app.get("/samples/<name>")
def sample(name):
    if name not in EXAMPLES:
        return {"error": "Unknown example."}, 404
    return send_from_directory(SAMPLES, name, as_attachment=True)


@app.errorhandler(413)
def large(_):
    limit = app.config["MAX_CONTENT_LENGTH"] // (1024 * 1024)
    return {"error": f"The file exceeds the {limit} MB limit."}, 413


@app.post("/api/analyze")
def upload():
    if request.mimetype != "application/octet-stream":
        return {"error": "Expected raw file bytes."}, 415
    raw = request.get_data(cache=False)
    if not raw:
        return {"error": "Choose a non-empty image or PDF."}, 400
    try:
        with lock:
            return analyze(raw, request.args.get("page", 0, type=int), hosted=app.config["HOSTED"])
    except InputError as e:
        return {"error": str(e)}, 422
    except (
        UnidentifiedImageError,
        Image.DecompressionBombError,
        pymupdf.FileDataError,
        OSError,
        ValueError,
    ):
        return {"error": "Cannot open this file. Choose a valid PDF, JPEG, PNG or WebP."}, 422
    except Exception:
        app.logger.exception("Analysis failed")
        return {"error": "This file could not be analysed. Try a different export."}, 422


if __name__ == "__main__":
    app.run(host="127.0.0.1", port=5055, debug=False)
