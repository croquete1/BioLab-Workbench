from dataclasses import replace
import hashlib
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
            self.assertFalse(item["scope"]["eligibility"]["smoke_enabled"])
        self.assertTrue(all(v["status"] == "NOT_CHECKED" for v in result["registries"].values()))
        self._check_source_frames(result)

    def _check_source_frames(self, plans):
        def frame(data):
            return len(data).to_bytes(8, "big") + data

        payload = b"fixture"
        oid = hashlib.sha1(b"blob 7\0fixture", usedforsecurity=False).hexdigest()
        resource = "wrappers/python/openmm/app/data/excluded"
        for mode, blob, accepted in (
            ("100644", oid, True), ("120000", oid, False),
            ("100644", "0" * 40, False), ("100644", "1" * 40, False),
        ):
            tree = (f"100644 blob {'0' * 40}\t{resource}\0"
                    f"100644 blob {'0' * 40}\tcopy\0"
                    f"{mode} blob {blob}\tmanifest\0").encode()
            source = replace(review.builds.SOURCES["openmm"],
                             inventory_sha256=hashlib.sha256(tree).hexdigest(),
                             files={"manifest": hashlib.sha256(payload).hexdigest()})
            data = frame(tree) + frame(payload)
            with self.subTest(mode=mode, blob=blob), patch.object(review, "batch", return_value=plans), \
                    patch.object(review, "PLANS", {"openmm": ()}), \
                    patch.object(review.materials, "exclusion_rows",
                                 return_value=[{"path": "excluded", "git_blob": "0" * 40}]), \
                    patch.dict(review.builds.SOURCES, {"openmm": source}):
                if accepted:
                    with patch.object(review.materials, "exclusion_rows", return_value=[]):
                        with self.assertRaises(ValueError):
                            review.check_sources(io.BytesIO(data))
                    report = review.check_sources(io.BytesIO(data))
                    self.assertEqual(report["sources"]["openmm"]["excluded_aliases"], ["copy"])
                    self.assertEqual(len(report["sources"]["openmm"]["plans"]), 2)
                    self.assertFalse(report["execution_authorized"])
                    self.assertFalse(report["attestation_verified"])
                    data += b"x"
                for invalid in (data, data[:-2]):
                    with self.assertRaises(ValueError):
                        review.check_sources(io.BytesIO(invalid))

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
