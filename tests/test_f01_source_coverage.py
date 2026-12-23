"""Offline regression checks for the pinned MSYS2 source review."""

import hashlib
import io
import unittest

from scripts import f01_source_coverage as audit


class SourceCoverageTests(unittest.TestCase):
    def test_inventory(self):
        with (audit.DOCS / "f01-source-coverage.json").open("rb") as source:
            rows = audit.pinned_document(source, audit.COVERAGE_SHA256)
        self.assertEqual(len(rows), 11)
        entries = [(k, v) for row in rows.values() for k, v in row["sources"].items()]
        self.assertEqual(len(entries), 39)
        signatures = [k for k, v in entries if not v["checksum_declared"]]
        self.assertEqual(len(signatures), 6)
        self.assertTrue(all(k.endswith((".asc", ".sig")) for k in signatures))
        self.assertEqual([v["sha256"] for k, v in entries if k == "mingw-w64"],
                         [audit.GIT_SHA256] * 3)
        with self.assertRaises(ValueError):
            audit.coverage(io.BytesIO())

    def test_sources_require_unique_matching_checksums(self):
        digest = hashlib.sha256(b"fixture").hexdigest()
        metadata = "source = https://example.invalid/a.patch\nsha256sums = " + digest + "\n"
        files = {"a.patch": digest}
        self.assertTrue(audit.match_sources(metadata, files)["a.patch"]["checksum_declared"])
        for bad in (metadata * 2, metadata.replace(digest, "SKIP"), metadata.replace(digest, "0" * 64),
                    metadata.replace("a.patch", "missing"), metadata + "source = extra",
                    metadata + "source_x86_64 = extra"):
            with self.assertRaises(ValueError):
                audit.match_sources(bad, files)

    def test_only_detached_signatures_may_lack_declared_hash(self):
        meta = "source = a.sig\nsha256sums = SKIP"
        with self.assertRaises(ValueError):
            audit.match_sources(meta, {})
        row = audit.match_sources(meta, {"a.sig": "a" * 64})
        self.assertIs(row["a.sig"]["checksum_declared"], False)

    def test_git_source_requires_exact_revision(self):
        meta = "source = " + audit.GIT_SOURCE + "\nsha256sums = " + audit.GIT_SHA256
        self.assertIn("mingw-w64", audit.match_sources(meta, {}))
        with self.assertRaises(ValueError):
            audit.match_sources(meta.replace(audit.GIT_SOURCE, audit.GIT_SOURCE[:-1]), {})

    def test_reject_wrong_install_script(self):
        with self.assertRaises(ValueError):
            audit.check_install_sources(io.BytesIO(b"MINGW_INSTALL=ucrt64\n"), {})
