import hashlib
import unittest
from types import SimpleNamespace

import cv2
import numpy as np
import pymupdf as pdf

from app import SAMPLES, app
from provenance import codes, mrz
from vision import PATH, features, predict


class Pipeline(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.client = app.test_client()

    def upload(self, data, page=0):
        response = self.client.post(
            "/api/analyze?page=" + str(page), data=data, content_type="application/octet-stream"
        )
        self.assertEqual(response.status_code, 200, response.data[:200])
        r = response.get_json()
        self.assertEqual(r["sha256"], hashlib.sha256(data).hexdigest())
        self.assertEqual(r["score"], max(0, min(100, 75 + sum(f["points"] for f in r["findings"]))))
        self.assertEqual(set(r["views"]), {"Original", "Mask", "Heatmap", "ELA", "Noise"})
        return r

    def test_signed_pair(self):
        clean = self.upload((SAMPLES / "invoice-original.pdf").read_bytes())
        changed = self.upload((SAMPLES / "invoice-revised.pdf").read_bytes())
        self.assertEqual((clean["score"], changed["score"]), (95, 15))
        self.assertEqual(clean["boxes"], [])
        self.assertEqual(changed["meta"]["Revisions"], clean["meta"]["Revisions"] + 1)
        self.assertIn("Desktop PDF editor", changed["meta"]["Revision 3"])
        self.assertIn("9,860.00", changed["findings"][0]["detail"])
        self.assertIn("4,860.00", changed["findings"][0]["detail"])
        self.assertTrue(any(f["title"] == "Changes after signing" for f in changed["findings"]))

    def test_raster_examples(self):
        for name, title, points in [
            ("invoice-splice.jpg", "Splicing pattern", [(0.81, 0.69)]),
            ("duplicate-stamp.png", "Copy-move pattern", [(0.27, 0.71), (0.78, 0.87)]),
            ("erased-terms.jpg", "Inpainting pattern", [(0.2, 0.65)]),
        ]:
            with self.subTest(name=name):
                result = self.upload((SAMPLES / name).read_bytes())
                self.assertIn(title, [f["title"] for f in result["findings"]])
                self.assertEqual(len(result["boxes"]), len(points))
                for u, v in points:
                    self.assertTrue(
                        any(x <= u <= x + w and y <= v <= y + h for x, y, w, h in result["boxes"])
                    )
                if PATH.exists():
                    ai = next(f for f in result["findings"] if f["title"] == "AI image screening")
                    self.assertIn("Synthetic class output", ai["detail"])
                    self.assertEqual(ai["points"], 0)

    def test_watermark(self):
        r = self.upload((SAMPLES / "watermark-demo.png").read_bytes())
        self.assertTrue(any("Demo AI marker detected" in f["detail"] for f in r["findings"]))

    def test_multipage(self):
        doc = pdf.open()
        doc.new_page(width=320, height=410)
        doc.new_page(width=320, height=410).insert_text((20, 90), "Example two")
        r = self.upload(doc.tobytes(), 1)
        self.assertEqual((r["page"], r["pages"]), (2, 2))
        self.assertEqual(r["score"], 75)
        self.assertEqual(
            self.client.post(
                "/api/analyze?page=2", data=doc.tobytes(), content_type="application/octet-stream"
            ).status_code,
            422,
        )

    def test_bad_requests(self):
        for data, status in [(b"", 400), (b"bad", 422), (b"x" * (15 * 1024 * 1024 + 1), 413)]:
            r = self.client.post("/api/analyze", data=data, content_type="application/octet-stream")
            self.assertEqual(r.status_code, status)
        self.assertEqual(self.client.get("/api/example/missing.pdf").status_code, 404)
        self.assertEqual(self.client.post("/api/analyze", data="hi").status_code, 415)

    def test_unknown_image(self):
        im = np.full((96, 100, 3), 255, np.uint8)
        r = self.upload(cv2.imencode(".png", im)[1].tobytes())
        self.assertEqual(r["score"], 75)
        self.assertTrue(any(f["title"] == "Scan model abstained" for f in r["findings"]))

    def test_td3(self):
        line = "L898902C36UTO7408122F1204159ZE184226B<<<<<10"
        self.assertIs(mrz(line), True)
        self.assertIs(mrz(line[:-1] + "1"), False)
        self.assertIsNone(mrz("no passport here"))

    def test_codes(self):
        code = SimpleNamespace(bytes=b"DC04DEMO\x1fABC")
        self.assertIn("2D-Doc candidate", codes([code], "")[0][1])
        code.bytes = b"DA1|X|10|AAAA"
        self.assertEqual(codes([code], "")[0][0], "invalid")

    def test_probabilities(self):
        x = features(np.random.default_rng(42).integers(0, 255, (231, 331), dtype=np.uint8))[0]
        np.testing.assert_allclose(predict(x).sum(axis=2), 1, atol=1e-6)


if __name__ == "__main__":
    unittest.main()
