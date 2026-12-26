import io
import unittest
from unittest.mock import patch
from urllib.error import HTTPError

from scripts import f01_batch as review


class BatchTests(unittest.TestCase):
    def test_complete_offline(self):
        with patch.object(review.smoke, "_open_without_redirects") as request:
            result = review.batch()
        request.assert_not_called()
        self.assertEqual(len(result["builds"]), 6)
        self.assertEqual(len(result["smoke_scopes"]), 2)
        for system, item in zip(review.SYSTEMS, result["smoke_scopes"], strict=True):
            self.assertEqual(item["sha256"], review.smoke.scope_sha256(system))
            self.assertTrue(item["scope"]["eligibility"]["smoke_enabled"])
            self.assertEqual(item["scope"]["eligibility"]["provenance_gate"],
                             "owner-accepted-unattested")
            self.assertIn("sem atestação",
                          item["scope"]["eligibility"]["provenance_limitation"])
        self.assertTrue(all(v["status"] == "NOT_CHECKED" for v in result["registries"].values()))
        self.assertEqual(result["execution"], "NOT_RUN")

    def test_drift_prevents_requests(self):
        with patch.object(review.smoke, "_open_without_redirects") as request:
            with patch.object(review.smoke, "RDKIT_PROVENANCE_GATE", "verified"):
                with self.assertRaisesRegex(ValueError, "âmbito"):
                    review.batch(check_registries=True)
            with patch.object(review.builds, "SYSTEMS", ("linux-x64",)):
                with self.assertRaisesRegex(ValueError, "Cobertura"):
                    review.batch(check_registries=True)
            with patch.object(review.builds, "plan", return_value={"execution_authorized": True}):
                with self.assertRaisesRegex(ValueError, "plano"):
                    review.batch(check_registries=True)
        request.assert_not_called()

    def test_publication_is_not_approval(self):
        with patch.object(review.smoke, "_open_without_redirects") as request:
            request.return_value.__enter__.return_value.status = 200
            request.return_value.__enter__.return_value.read.return_value = b"{"
            result = review.batch(check_registries=True)
        self.assertEqual(request.call_count, 3)
        self.assertEqual(result["execution"], "NOT_RUN")
        self.assertTrue(all(v["status"] == "REVIEW_REQUIRED" for v in result["registries"].values()))

    def test_registry_failures(self):
        url = "https://example.invalid/"
        for error, expected in (
            (HTTPError(url, 404, "", {}, io.BytesIO()), "HTTP_404"),
            (HTTPError(url, 503, "", {}, io.BytesIO()), "UNKNOWN"),
            (TimeoutError(), "UNKNOWN"),
            (review.smoke.ArtifactError("redirect"), "UNKNOWN"),
        ):
            with patch.object(review.smoke, "_open_without_redirects", side_effect=error):
                self.assertEqual(review.registry_status(url), expected)
