"""One-time, optional download. No user data is sent."""

import hashlib
from pathlib import Path
from tempfile import NamedTemporaryFile
from urllib.request import urlopen

PATH = Path(__file__).parent / "models" / "ai.onnx"
URL = (
    "https://huggingface.co/onnx-community/ai-image-detection-ONNX/resolve/"
    "e3cfe99f2841930a040a6281682c10c989965603/onnx/model_quantized.onnx"
)
SHA = "11a8189f453b9bd7f3bbb6527f8aa5a116e6b6559ca933951ed434abf6ac8d95"


def fetch():
    if PATH.exists() and hashlib.sha256(PATH.read_bytes()).hexdigest() == SHA:
        return
    print("Downloading optional CapCheck image classifier (87 MB)…")
    with urlopen(URL, timeout=90) as response:
        data = response.read(90_000_000)
    if hashlib.sha256(data).hexdigest() != SHA:
        raise ValueError("Unexpected model checksum")
    with NamedTemporaryFile(dir=PATH.parent, delete=False) as handle:
        handle.write(data)
    Path(handle.name).replace(PATH)


if __name__ == "__main__":
    fetch()
    print("Verified", PATH)
