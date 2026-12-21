import json
import unittest
from unittest.mock import patch

from scripts import f01_npm_history as history


class HistoryTests(unittest.TestCase):
    def test_population(self):
        records = history.observations()
        self.assertEqual(len(records), 22)
        keys = set()
        for row in records.values():
            self.assertLess(row["verified_at"], "2025-01-29")
            self.assertEqual(row["matches"], sorted(set(row["matches"])))
            keys.update(row["matches"])
        self.assertEqual(len(keys), 264)
        self.assertTrue(keys <= history.index()["archives"].keys())

    def test_exact_name_version_and_digest(self):
        rows = {"foo@1.2.3": {"integrity": "sha512-test"}}
        entry = {"version": "1.2.3", "integrity": "sha512-test"}
        old = {"lockfileVersion": 1, "dependencies": {"foo": entry}}
        new = {"packages": {"node_modules/foo": entry}}
        for name, text in (
            ("package-lock.json", json.dumps(old)),
            ("package-lock.json", json.dumps(new)),
            ("yarn.lock", '  version "1.2.3"\n  resolved "https://registry.yarnpkg.com/foo/-/foo-1.2.3.tgz"\n  integrity sha512-test\n'),
            ("pnpm-lock.yaml", "  foo@1.2.3:\n    resolution: {integrity: sha512-test}\n"),
        ):
            self.assertEqual(history.matches(text.encode(), name, rows), ["foo@1.2.3"])
            for part in ("foo", "1.2.3", "sha512-test"):
                changed = text.replace(part, "other")
                self.assertEqual(history.matches(changed.encode(), name, rows), [])

    def test_reject_before_parsing(self):
        with patch.object(history, "SHA256", "0" * 64), self.assertRaises(ValueError):
            history.observations()
        with patch.object(history, "matches") as reader:
            for repo in ("../other", "GoogleChrome/lighthouse"):
                with self.assertRaises(ValueError):
                    history.replay(repo, b"{}")
            reader.assert_not_called()
        with self.assertRaises(ValueError):
            history.coverage("rxjs", b"{}")
