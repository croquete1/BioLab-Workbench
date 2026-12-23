import base64
import hashlib
import unittest
from unittest.mock import patch

from scripts import f01_npm_provenance as npm


class NpmObservationTests(unittest.TestCase):
    def test_population_and_pinned_payloads(self):
        rows = npm.snapshot()
        self.assertEqual(len(rows), 122)
        self.assertEqual(sum(len(v["signatures"]) for v in rows.values()), 153)
        self.assertEqual(sum("verified_source" in v for v in rows.values()), 10)
        self.assertTrue(all(v["signatures"] for v in rows.values()))
        self.assertTrue(rows.keys() <= npm.index().keys())
        for profile in npm.PROFILES.values():
            source = rows[profile.package]["verified_source"]
            self.assertEqual(source["payload_sha256"], profile.provenance)

    def test_reject_snapshot_drift_and_untrusted_lock(self):
        with patch.object(npm, "SHA256", "0" * 64), self.assertRaises(ValueError):
            npm.snapshot()
        with self.assertRaises(ValueError):
            npm.coverage(b"{}")

    def test_nested_package_message_and_mismatches(self):
        key = "node_modules/outer/node_modules/@scope/name"
        data = b"fixture"
        record = {"sha256": hashlib.sha256(data).hexdigest()}
        sri = "sha512-" + base64.b64encode(hashlib.sha512(data).digest()).decode()
        row = {"version": "1.0.0", "integrity": sri, "bytes": len(data)}
        with patch.object(npm, "snapshot", return_value={key: record}), patch.object(
            npm, "index", return_value={key: row}
        ):
            result = npm.compare_archive(key, data)
            self.assertEqual(result["registry_message"], "@scope/name@1.0.0:" + sri)
            for path, raw in (("../invalid", data), (key, b"fixturX"), (key, data[:-1])):
                with self.assertRaises(ValueError):
                    npm.compare_archive(path, raw)
            record["sha256"] = "0" * 64
            with self.assertRaises(ValueError):
                npm.compare_archive(key, data)
