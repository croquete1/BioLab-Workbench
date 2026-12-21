"""Offline CLANG64 coverage checks without third-party binaries."""

import hashlib
import io
import sys
import tarfile
import unittest

from scripts import f01_clang64_coverage as audit


class CoverageTests(unittest.TestCase):
    def test_inventory(self):
        with (audit.DOCS / "f01-clang64-coverage.json").open("rb") as source:
            doc = audit.pinned_document(source, audit.COVERAGE_SHA256)
        with (audit.DOCS / "f01-clang64-members.json").open("rb") as source:
            members = audit.pinned_document(source, audit.CLANG64_MEMBERS_SHA256)["members"]
        self.assertEqual(doc["imports"], audit.import_groups(members))
        self.assertIn("libiconv-2.dll", doc["imports"]["tools"])
        self.assertNotIn("libiconv-2.dll", doc["imports"]["runtime_candidates"])
        self.assertEqual(set(doc["imports"]["tools"]) & set(doc["imports"]["runtime_candidates"]),
                         {"libc++.dll"})
        rows = doc["packages"]
        self.assertEqual(sum(r["files"] for r in rows.values()), 9289)
        self.assertEqual(sum(len(r["notices"]) for r in rows.values()), 31)
        self.assertEqual([k for k, r in rows.items() if r["excluded_install"]], ["libxml2"])
        self.assertEqual(set(doc["additional"]) - audit.LINK_INPUTS, {
            "clang64/include/llvm/Support/LICENSE.TXT",
            "clang64/share/doc/zlib/zlib/LICENSE",
            "clang64/share/doc/zlib/zlib1-dll/LICENSE",
        })
        for key in ("redistribution_authorized", "execution_authorized", "build_verified"):
            self.assertIs(doc[key], False)

    def test_invalid_archive_rejected_before_parsing(self):
        for raw in (b"", b"x"):
            with self.assertRaises(ValueError):
                audit.scan(io.BytesIO(raw), {"bytes": 1, "sha256": "0" * 64}, set())

    @unittest.skipUnless(sys.version_info >= (3, 14), "requires tarfile zstd")
    def test_scan_rejects_case_collision_and_links(self):
        for kind in (tarfile.REGTYPE, tarfile.SYMTYPE):
            buf = io.BytesIO()
            with tarfile.open(fileobj=buf, mode="w:zst") as archive:
                entry = tarfile.TarInfo("clang64/bin/a")
                entry.type = kind
                archive.addfile(entry)
            raw = buf.getvalue()
            package = {"bytes": len(raw), "sha256": hashlib.sha256(raw).hexdigest()}
            if kind == tarfile.REGTYPE:
                files = audit.scan(io.BytesIO(raw), package, set())
                self.assertEqual(files[entry.name]["bytes"], 0)
            with self.assertRaises(ValueError):
                audit.scan(io.BytesIO(raw), package, {"clang64/bin/a"} if kind == tarfile.REGTYPE else set())
