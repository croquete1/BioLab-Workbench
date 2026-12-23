"""Regression tests for embedded notices and the approved builder exclusions."""

import hashlib
import io
import unittest

from scripts import f01_build_plan as plans
from scripts import f01_embedded_rights as audit


class EmbeddedRightsTests(unittest.TestCase):
    def test_plans_bind_inventory_and_notices(self):
        doc = audit.inventory()
        self.assertEqual(len(doc["excluded_archives"]), 106)
        self.assertEqual(len(doc["files"]), 747)
        self.assertEqual(sum(r["bytes"] for r in doc["files"].values()), 10800359)
        for system in plans.SYSTEMS:
            materials = {row["uri"]: row["digest"]["sha256"]
                         for row in plans.required_materials("openmm", system) if row["uri"].startswith("file:")}
            for path in audit.REQUIRED:
                self.assertEqual(materials["file:src/" + path], doc["files"][path]["sha256"])
            self.assertEqual(materials["file:f01-embedded-rights.json"], plans.EMBEDDED_SHA256)

    def test_rename_does_not_change_archive_digest(self):
        raw = b"package"
        excluded = {"original": hashlib.sha256(raw).hexdigest()}
        with self.assertRaises(ValueError):
            audit.check_archive(io.BytesIO(raw), excluded)
        result = audit.check_archive(io.BytesIO(b"different"), excluded)
        self.assertIs(result["excluded_archive_match"], False)
        self.assertNotIn("redistribution_authorized", result)

    def test_require_exact_header_and_no_extra_bytes(self):
        data = b"GNU Lesser General Public License, either version 3 or any later version"
        row = {"bytes": len(data), "sha256": hashlib.sha256(data).hexdigest()}
        result = audit.verify(io.BytesIO(data), {audit.FACTORY: row})
        self.assertIs(result["final_linkage_verified"], False)
        for raw in (data[:-1], data + b"x", data.lower()):
            with self.assertRaises(ValueError):
                audit.verify(io.BytesIO(raw), {audit.FACTORY: row})
        with self.assertRaises(ValueError):
            audit.verify(io.BytesIO(data * 2), {audit.FACTORY: row, "other.cpp": row})

    def test_hilbert_display_line_required_in_both_sources(self):
        row = {"bytes": 1, "sha256": hashlib.sha256(b"x").hexdigest()}
        header = b"GNU Lesser General Public License, either version 3 or any later version"
        factory = {"bytes": len(header), "sha256": hashlib.sha256(header).hexdigest()}
        for name in ("libraries/hilbert/src/hilbert.cpp", "docs-source/licenses/Licenses.txt"):
            with self.assertRaises(ValueError):
                audit.verify(io.BytesIO(b"x" + header), {name: row, audit.FACTORY: factory})
