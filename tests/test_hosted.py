"""Regression checks for the Flask deployment without uploading any user data."""

import base64
import unittest

import cv2
import numpy as np

from analysis import preview_views
from app import SAMPLES, app, configure


class Hosted(unittest.TestCase):
    def setUp(self):
        self.addCleanup(configure, app.config["HOSTED"])
        configure(True)
        self.client = app.test_client()
        self.base = "https://verity-preview.vercel.app"

    def test_domain_and_upload_disclosure(self):
        page = self.client.get("/", base_url=self.base)
        self.assertEqual(page.status_code, 200)
        self.assertIn(b"Hosted demo", page.data)
        self.assertIn(b"Up to 4 MB", page.data)
        self.assertNotIn(b"Files stay on this device", page.data)
        self.assertNotIn(b"Analysis runs locally", page.data)
        with self.client.get("/static/app.js", base_url=self.base) as script:
            self.assertEqual(script.status_code, 200)
        configure(False)
        self.assertEqual(self.client.get("/", base_url=self.base).status_code, 400)
        self.assertIn(b"Up to 15 MB", self.client.get("/").data)

    def test_upload_and_limits(self):
        def post(data):
            return self.client.post(
                "/api/analyze",
                base_url=self.base,
                content_type="application/octet-stream",
                data=data,
            )

        self.assertEqual(post(b"x" * (4 * 1024 * 1024 + 1)).status_code, 413)
        result = post((SAMPLES / "invoice-revised.pdf").read_bytes())
        self.assertEqual(result.status_code, 200)
        self.assertEqual(result.json["score"], 15)
        self.assertLess(len(result.data), 4_500_000)

    def test_large_preview_budget(self):
        rng = np.random.default_rng(42)
        image = rng.integers(0, 256, (1600, 1600, 3), np.uint8)
        views = preview_views(
            {
                "Original": image,
                "Heatmap": image,
                "ELA": image[:, :, 0],
                "Noise": image[:, :, 1],
                "Mask": (image[:, :, 2] > 127).astype(np.uint8) * 255,
            },
            True,
        )
        self.assertEqual(len(views), 5)
        self.assertLessEqual(sum(map(len, views.values())), 3_900_000)
        mask = cv2.imdecode(
            np.frombuffer(base64.b64decode(views["Mask"].split(",")[1]), np.uint8), 0
        )
        self.assertEqual(set(np.unique(mask)), {0, 255})
