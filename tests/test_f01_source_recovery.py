"""Regression tests for the separate revision-2 review."""

import io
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
