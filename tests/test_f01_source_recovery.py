"""Regression tests for the separate revision-2 review."""

import hashlib
import io
import tarfile
import unittest

from scripts import f01_source_recovery as recovery


class RecoveryTests(unittest.TestCase):
    def test_revision_changes_are_local_and_explicit(self):
        old = list(recovery.ALTERNATIVES)
        original = old + ["other-1-x86_64"]
        self.assertEqual(recovery.scenario(original, old),
                         list(recovery.ALTERNATIVES.values()) + ["other-1-x86_64"])
        self.assertEqual(original, old + ["other-1-x86_64"])
        for invalid in ([], old[:-1], old + ["unknown"]):
            with self.assertRaises(ValueError):
                recovery.scenario(original, invalid)

    def test_avoid_duplicate_provider(self):
        old, new = next(iter(recovery.ALTERNATIVES.items()))
        with self.assertRaises(ValueError):
            recovery.scenario([old, new], [old])

    def test_alternatives_already_pinned_and_historical_gaps_retained(self):
        trust = recovery.pinned("f01-source-trust.json", recovery.TRUST_SHA256)
        pins = recovery.pinned("f01-source-recovery.json", recovery.RECOVERY_SHA256)
        self.assertEqual(len(pins["metadata_bytes"]), 187)
        self.assertLessEqual(pins["metadata_bytes"].keys(), trust["archives"].keys())
        self.assertLessEqual(set(recovery.ALTERNATIVES.values()), pins["metadata_bytes"].keys())
        missing = {n for row in trust["owners"].values()
                   for n in row["resolution"]["unavailable_archives"]}
        self.assertEqual(missing, recovery.ALTERNATIVES.keys())
        self.assertTrue(missing.isdisjoint(pins["metadata_bytes"]))

    def test_reject_incomplete_evidence(self):
        with self.assertRaises(ValueError):
            recovery.review(io.BytesIO(b"partial"))

    def test_collisions_and_shadowed_paths(self):
        def payload(*files, directories=()):
            return recovery.Payload(set(files), set(directories), {}, False)

        paths = {"a": payload("usr/bin/tool"), "b": payload("usr/bin/other")}
        self.assertEqual(recovery.check_layout(["a", "b"], paths), 2)
        for bad in (payload("usr/bin/tool"), payload("usr"), payload(directories=["usr/bin/tool"])):
            with self.assertRaises(ValueError):
                recovery.check_layout(["a", "b"], {**paths, "b": bad})

    def test_archive_paths_and_hardlinks(self):
        def archive(name, target=None):
            data = io.BytesIO()
            with tarfile.open(fileobj=data, mode="w") as tar:
                for path in (".PKGINFO", "bin/a", "share/licenses/a/LICENSE", ".INSTALL", name):
                    item = tarfile.TarInfo(path)
                    if path == name and target:
                        item.type = tarfile.LNKTYPE
                        item.linkname = target
                    tar.addfile(item)
            return data.getvalue()

        digest = hashlib.sha256(b"").hexdigest()
        result = recovery.read_payload(io.BytesIO(archive("bin/b", "bin/a")), digest, "r|")
        self.assertTrue(result.install_script)
        self.assertEqual(result.notices, {"share/licenses/a/LICENSE": digest})
        for name, target in (("bin/B", "missing"), ("BIN/A", None), ("../a", None)):
            with self.assertRaises(ValueError):
                recovery.read_payload(io.BytesIO(archive(name, target)), digest, "r|")
