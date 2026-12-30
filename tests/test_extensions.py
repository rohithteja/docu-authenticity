import base64
import unittest
from types import SimpleNamespace
from unittest.mock import patch

import cv2
import numpy as np
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.asymmetric import ec, utils
from PIL import Image

from analysis import analyze
from app import SAMPLES, example
from jpeg_model import recompression
from provenance import verify_seal, xmp_fields
from vision import sd1_watermark


class Extensions(unittest.TestCase):
    def test_jpeg_example_and_abstention(self):
        with Image.open(SAMPLES / "recompressed.jpg") as img:
            self.assertGreater(recompression(np.array(img.convert("L")), img.quantization[0]), 0.5)
        self.assertIsNone(recompression(np.zeros((64, 64), np.uint8), [2] * 64))
        check = next(
            f for f in example("recompressed.jpg")["findings"] if f["title"] == "Double compression"
        )
        self.assertIn("repeated saves", check["detail"])
        self.assertEqual(check["points"], 0)

    def test_xmp(self):
        packet = b'<x xmlns:t="urn:x"><t:CreatorTool>Studio</t:CreatorTool><a t:ModifyDate="2024-02-01"/></x>'
        self.assertEqual(
            xmp_fields(packet), {"XMP CreatorTool": "Studio", "XMP ModifyDate": "2024-02-01"}
        )
        self.assertIn("XMP parsing", xmp_fields("<broken"))
        self.assertIn("XMP parsing", xmp_fields('<!DOCTYPE x [<!ENTITY x "x">]><x>&x;</x>'))

    def test_credential_and_descriptions(self):
        r = example("watermark-demo.png")
        self.assertEqual(r["meta"]["C2PA signer"], "Sample Renderer")
        self.assertIn("signingCredential.untrusted", r["meta"]["C2PA issues"])
        self.assertIn("dataDrivenMedia", r["findings"][0]["detail"])
        for item in r["findings"]:
            self.assertIn(item["status"], {"Ran", "Unavailable", "Abstained"})
            self.assertTrue(item["kind"] and item["explanation"])
        self.assertEqual(len(r["layout"]), 320)

    def test_missing_optional_model(self):
        with patch("analysis.ai_signal", return_value=None):
            data = cv2.imencode(".png", np.full((100, 100, 3), 255, np.uint8))[1].tobytes()
            r = analyze(data)
        item = next(f for f in r["findings"] if f["title"] == "AI image screening")
        self.assertEqual(item["status"], "Unavailable")
        self.assertEqual(item["points"], 0)

    def test_known_watermark_bit_grid(self):
        # Synthetic chroma calibration vector with repeated reference bits.
        bits = np.unpackbits(np.frombuffer(b"StableDiffusionV1", np.uint8))
        yuv = np.full((256, 256, 3), 128, np.uint8)
        yuv[:, :, 1] = np.resize(np.where(bits, 140, 130), (32, 32)).repeat(8, 0).repeat(8, 1)
        self.assertTrue(sd1_watermark(cv2.cvtColor(yuv, cv2.COLOR_YUV2RGB)))
        self.assertFalse(sd1_watermark(np.full_like(yuv, 128)))
        self.assertIsNone(sd1_watermark(yuv[:16]))

    def test_seal_verifies_only_with_matching_test_key(self):
        key = ec.generate_private_key(ec.SECP256R1())
        store = SimpleNamespace(
            get=lambda issuer: (
                [SimpleNamespace(public_key=key.public_key())] if issuer == "TEST" else []
            )
        )
        payload = b"DC03TESTDEMO00000000010110EXAMPLE"
        sig = key.sign(payload, ec.ECDSA(hashes.SHA256()))
        packed = b"".join(v.to_bytes(32, "big") for v in utils.decode_dss_signature(sig))
        sealed = payload + b"\x1f" + base64.b32encode(packed).rstrip(b"=")
        self.assertIn("matched an offline key", verify_seal(sealed, store))
        self.assertIn(
            "No signature match", verify_seal(sealed.replace(b"EXAMPLE", b"EDITED"), store)
        )
        self.assertIn("unverified", verify_seal(sealed))


if __name__ == "__main__":
    unittest.main()
