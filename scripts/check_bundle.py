"""Measure uncompressed x86-64 Linux wheels and app files, without importing Linux code."""

import subprocess
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def size(path):
    if path.is_file():
        return path.stat().st_size
    return sum(f.stat().st_size for f in path.rglob("*") if f.is_file() and f.suffix != ".onnx")


def check():
    with tempfile.TemporaryDirectory() as work:
        target = Path(work) / "linux"
        exported = Path(work) / "requirements.txt"
        subprocess.run(
            [
                "uv",
                "export",
                "--locked",
                "--no-dev",
                "--no-emit-project",
                "--no-hashes",
                "--output-file",
                str(exported),
            ],
            check=True,
            cwd=ROOT,
            stdout=subprocess.DEVNULL,
        )
        subprocess.run(
            [
                "uv",
                "pip",
                "install",
                "--no-deps",
                "--only-binary=:all:",
                "--python-version",
                "3.13",
                "--python-platform",
                "x86_64-manylinux_2_34",
                "--target",
                str(target),
                "-r",
                str(exported),
            ],
            check=True,
            cwd=ROOT,
        )
        # Include the OCR model files in site-packages. Only models/ai.onnx in the repo is optional.
        deps = sum(p.stat().st_size for p in target.rglob("*") if p.is_file())
        source = sum(
            size(ROOT / name)
            for name in ["models", "samples", "templates", "public", "uv.lock", "pyproject.toml"]
        )
        source += sum(size(p) for p in ROOT.glob("*.py"))
        mib = 1024**2
        print(f"Linux runtime dependencies {deps / mib:.2f} MiB")
        print(f"App and assets {source / mib:.2f} MiB")
        print(f"Estimated total before Vercel runtime overhead {(source + deps) / mib:.2f} MiB")
        if (source + deps) / mib > 475:
            raise SystemExit(
                "Over the 475 MiB project budget. Check dependency changes before deploying."
            )


if __name__ == "__main__":
    check()
