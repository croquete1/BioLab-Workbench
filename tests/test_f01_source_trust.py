"""Regression tests for the offline CLANG64 builder evidence."""

import io
import unittest

from scripts import f01_source_trust as audit


class SourceTrustTests(unittest.TestCase):
    def inventory(self):
        with (audit.DOCS / "f01-source-trust.json").open("rb") as source:
            return audit.pinned_document(source, audit.TRUST_SHA256)

    def test_inventory(self):
        doc = self.inventory()
        self.assertEqual(len(doc["archives"]), 390)
        self.assertEqual(len(doc["signatures"]), 6)
        self.assertEqual(len({r["fingerprint"] for r in doc["signatures"].values()}), 4)
        resolutions = [r["resolution"] for r in doc["owners"].values()]
        self.assertEqual(sum(len(r["direct"]) for r in resolutions), 128)
        self.assertEqual(len({n for r in resolutions for n in r["direct"].values()}), 32)
        self.assertEqual({n for r in resolutions for n in r["unavailable_archives"]}, {
            "curl-8.24.0-1-x86_64", "libcurl-8.24.0-1-x86_64", "libpsl-0.23.3-1-x86_64",
        })
        with self.assertRaises(ValueError):
            audit.verify(io.BytesIO())

    def test_system_imports_must_already_be_covered(self):
        imports = self.inventory()["manifest_imports"]
        audit.check_imports(imports)
        imports["kernel32.dll"][0] = "Unknown"
        with self.assertRaises(ValueError):
            audit.check_imports(imports)

    def test_provider_scoped_to_builder_and_cycles_terminate(self):
        compiler = {"name": "clang", "provides": ["cc"], "depends": ["cc", "other"]}
        packages = {"old": compiler, "new": compiler}
        result = audit.resolve(["cc"], ["old"], packages)
        self.assertEqual(result["direct"], {"cc": "old"})
        self.assertEqual(result["unresolved"], ["other"])
        for environment in ([], ["old", "new"]):
            with self.assertRaises(ValueError):
                audit.resolve(["cc"], environment, packages)

    def test_numeric_minimum_and_exact_release(self):
        package = {"name": "a", "version": "2.10-3"}
        for requirement in ("a>=2.9", "a=2.10", "a=2.10-3"):
            audit.check_requirement(requirement, package)
        for requirement in ("a>=2.11", "a=2.10-2", "a>=x", "b=2.10"):
            with self.assertRaises(ValueError):
                audit.check_requirement(requirement, package)

    def test_missing_signature_fails_before_read(self):
        with self.assertRaises(ValueError):
            audit.verify_signers(io.BytesIO(), {}, {
                "example": {"sources": {"a.sig": {"checksum_declared": False}}},
            })

    def test_same_epoch_requires_numeric_version(self):
        package = {"name": "mintty", "version": "1~3.8.3-1"}
        audit.check_requirement("mintty>=1~2.2.1", package)
        for bad in ("mintty>=2~2.2.1", "mintty>=1~4", "mintty>=1~x"):
            with self.assertRaises(ValueError):
                audit.check_requirement(bad, package)

    def test_conflicts_distinguish_release_and_ignore_self(self):
        packages = {
            "a": {"name": "a", "provides": ["self"], "conflicts": ["self", "b<2.1-3"]},
            "b": {"name": "b", "provides": [], "conflicts": [], "version": "2.1-3"},
        }
        self.assertEqual(audit.check_conflicts(["a", "b"], packages), 2)
        for bad in ("b<=2.1-3", "b", "b<2.1-4", "b>2"):
            packages["a"]["conflicts"] = [bad]
            with self.assertRaises(ValueError):
                audit.check_conflicts(["a", "b"], packages)
