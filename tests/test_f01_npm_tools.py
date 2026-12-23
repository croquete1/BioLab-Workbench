import base64
import hashlib
import unittest
from unittest.mock import patch

from scripts import f01_npm_tools as tools


class NpmToolTests(unittest.TestCase):
    def test_pinned_observations(self):
        report = tools.index()
        self.assertEqual(len(report["archives"]), 342)
        for row in report["archives"].values():
            self.assertTrue(row["integrity"].startswith("sha512-"))
            self.assertEqual(len(base64.b64decode(row["integrity"][7:], validate=True)), 64)
        mapped = report["mapped"]
        self.assertEqual(len(mapped), 74)
        for path, row in mapped.items():
            self.assertEqual(path.startswith("node_modules/rxjs/"),
                             row["mapped_sha256"] == row["source_sha256"])

    def test_reject_modified_inputs(self):
        with patch.object(tools, "INDEX_SHA256", "0" * 64), self.assertRaises(ValueError):
            tools.index()
        for name in tools.LOCKS:
            with self.assertRaises(ValueError):
                tools.inspect_lock(name, b"{}")

    def test_nested_resolution_peers_cycles_and_missing(self):
        packages = {
            "node_modules/a": {"dependencies": {"b": "1"}, "optionalDependencies": {"c": "1"}},
            "node_modules/b": {},
            "node_modules/a/node_modules/b": {"peerDependencies": {"a": "1"}},
            "node_modules/@types/test": {},
        }
        with patch.dict(tools.ROOTS, {"rxjs": ("a",)}):
            self.assertEqual(tools.closure(packages, "rxjs"), set(packages) - {"node_modules/b"})
            packages["node_modules/a"]["dependencies"]["missing"] = "1"
            with self.assertRaises(ValueError):
                tools.closure(packages, "rxjs")

    def test_archive_bound_to_name_version_and_bytes(self):
        data = b"fixture"
        sri = "sha512-" + base64.b64encode(hashlib.sha512(data).digest()).decode()
        report = {"archives": {"a@1": {"bytes": len(data), "integrity": sri}}}
        with patch.object(tools, "index", return_value=report):
            self.assertEqual(tools.compare_archive("a@1", data)["integrity"], sri)
            for key, raw in (("a@2", data), ("a@1", b"fixturX"), ("a@1", data[:-1])):
                with self.assertRaises(ValueError):
                    tools.compare_archive(key, raw)
