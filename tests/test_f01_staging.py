"""Synthetic inventory pairs, never upstream binaries."""

import copy
import json
import unittest

from scripts.f01_build_plan import fingerprint, plan
from scripts.f01_pins import staging_pins
from scripts.f01_staging import check_delta


def example(system="linux-x64"):
    delta = {name: {"before": before, "after": after or "a" * 64, "mode": "100644"}
             for name, (before, after) in staging_pins(system).items()}
    return {"plan_sha256": fingerprint(plan("rdkit", system)),
            "deltas": [delta, copy.deepcopy(delta)]}


class StagingTests(unittest.TestCase):
    def test_both_systems_retain_content_review(self):
        for system, count in (("linux-x64", 7), ("windows-x64", 8)):
            record = example(system)
            self.assertEqual(len(record["deltas"][0]), count)
            result = check_delta(json.dumps(record).encode(), system)
            self.assertTrue(result["reported_deltas_match"])
            self.assertEqual(len(result["pending_content_review"]), 3)
            self.assertFalse(result["execution_authorized"])
            self.assertFalse(result["attestation_verified"])

    def test_windows_header_is_not_a_linux_input(self):
        record = example("windows-x64")
        record["plan_sha256"] = example()["plan_sha256"]
        with self.assertRaises(ValueError):
            check_delta(json.dumps(record).encode(), "linux-x64")

    def test_equal_undeclared_changes_fail(self):
        for key in ("../escape", "Code/RDGeneral/ENUM.H", "/extra", "dir\\file"):
            record = example()
            for delta in record["deltas"]:
                delta[key] = delta["Code/RDGeneral/enum.h"]
            with self.assertRaises(ValueError):
                check_delta(json.dumps(record).encode(), "linux-x64")

    def test_changed_hashes_modes_and_missing_rows(self):
        for field in ("before", "after", "mode", "extra", "missing"):
            record = example()
            for delta in record["deltas"]:
                path = next(p for p in delta if p.endswith("RDLinfo.c"))
                if field == "missing":
                    del delta[path]
                else:
                    delta[path][field] = "120000" if field == "mode" else "0" * 64
            with self.assertRaises(ValueError):
                check_delta(json.dumps(record).encode(), "linux-x64")

    def test_different_generated_content_is_rejected(self):
        record = example()
        record["deltas"][1]["Code/RDGeneral/versions.h"]["after"] = "b" * 64
        with self.assertRaises(ValueError):
            check_delta(json.dumps(record).encode(), "linux-x64")

    def test_malformed_or_replayed_input(self):
        raw = json.dumps(example())
        for data in (b"", b"[]", b"{}", raw.replace("{", '{"deltas": [],', 1).encode(),
                     json.dumps(example("windows-x64")).encode()):
            with self.assertRaises(ValueError):
                check_delta(data, "linux-x64")
