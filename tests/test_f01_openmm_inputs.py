"""Regression tests for the static OpenMM Windows review."""

import hashlib
import io
import unittest
from unittest.mock import patch

from scripts import f01_openmm_inputs as audit


class InputReviewTests(unittest.TestCase):
    def test_test_dependencies_remain_enabled(self):
        self.assertEqual(audit.review_delta(), {
            "BUILD_TESTING": "ON", "OPENMM_BUILD_CPU_TESTS": "ON", "OPENMM_BUILD_PME_PLUGIN": "ON",
        })
        with patch.object(audit, "BASE_PLAN", "0" * 64), self.assertRaises(ValueError):
            audit.review_delta()

    def test_pinned_input_coverage(self):
        with (audit.DOCS / "f01-openmm-inputs.json").open("rb") as source:
            doc = audit.pinned_document(source, audit.INPUTS_SHA256)
        self.assertEqual(len(doc["binaries"]), 20)
        self.assertEqual(len(doc["openmm"]), 11)
        self.assertEqual(len(doc["sources"]), 11)
        self.assertEqual({row["source"] for row in doc["binaries"].values()}, set(doc["sources"]))
        tools = audit.tool_review(doc["manifest_tool"])
        self.assertEqual(len(tools["candidates"]), 6)
        self.assertEqual(tools["imports_unverified"], ["CMAKE_MT"])
        self.assertEqual(len(tools["external"]), 4)
        with self.assertRaises(ValueError):
            audit.verify(io.BytesIO())

    def test_wrong_version_digest_or_duplicate_rejected(self):
        info = (b"pkgname = mingw-w64-clang-x86_64-x\npkgbase = example\n"
                b"pkgver = 1-1\npkgbuild_sha256sum = abc\n")
        args = ("x", "1-1", "example-1-1.src.tar.zst", "abc")
        audit.check_buildinfo(info, *args)
        for bad in (info + b"pkgver = 1-1\n", info.replace(b"abc", b"xyz"),
                    info.replace(b"1-1", b"1-2"), info.replace(b"example", b"other")):
            with self.assertRaises(ValueError):
                audit.check_buildinfo(bad, *args)

    def test_checked_reads_one_record(self):
        row = {"bytes": 2, "sha256": hashlib.sha256(b"ok").hexdigest()}
        stream = io.BytesIO(b"ok+")
        self.assertEqual(audit.checked(stream, row), b"ok")
        self.assertEqual(stream.read(), b"+")
        for raw in (b"o", b"no"):
            with self.assertRaises(ValueError):
                audit.checked(io.BytesIO(raw), row)
