import hashlib
import io
import json
import unittest
from unittest.mock import patch

from scripts import f01_npm_sources as sources


class NpmSourceTests(unittest.TestCase):
    def test_population_and_totals(self):
        rows = sources.observations()
        self.assertEqual(len(rows), 112)
        self.assertEqual(sum(r["exact"] == r["files"] for r in rows.values()), 11)
        self.assertEqual(sum(r["js_total"] == r["js_exact"] > 0 for r in rows.values()), 72)
        for row in rows.values():
            self.assertEqual(row["exact"] + row["absent_count"] + len(row["changed"]), row["files"])
        with patch.object(sources, "SHA256", "0" * 64), self.assertRaises(ValueError):
            sources.observations()

    def test_missing_is_distinct_from_changed(self):
        digest = hashlib.sha256(b"a").hexdigest()
        files = {"b.js": digest, "a.mjs": digest, "x.json": digest}
        original = {"a.mjs": digest, "b.js": "0" * 64, "x.json": None}
        result = sources.compare_files(files, original)
        self.assertEqual(result["changed"], ["b.js"])
        self.assertEqual(result["absent_count"], 1)
        self.assertEqual(result["js_exact"], 1)
        self.assertEqual(result, sources.compare_files(dict(reversed(list(files.items()))), original))
        for bad in ({}, original | {"a.mjs": True}, original | {"b.js": "F" * 64},
                    original | {"extra": None}):
            with self.assertRaises(ValueError):
                sources.compare_files(files, bad)

    def test_reject_before_tar_parser(self):
        key = "node_modules/debug"
        count = sources.observations()[key]["files"]
        raw = json.dumps({str(i): None for i in range(count)}).encode()
        with patch.object(sources.tarfile, "open") as parser:
            for doc in (raw, b'{"a":null,"a":null}', b'[]'):
                with self.assertRaises(ValueError):
                    sources.replay(key, io.BytesIO(len(doc).to_bytes(8, "big") + doc + b"bad"))
            parser.assert_not_called()
