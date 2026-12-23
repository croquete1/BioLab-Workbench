"""No upstream data or executable dependency required."""

import hashlib
import io
import json
import subprocess
import sys
import unittest
from unittest.mock import patch

from scripts import f01_materials as materials


class ShortReader(io.BytesIO):
    def read(self, size=-1):
        return super().read(min(2, size))


class MaterialsTests(unittest.TestCase):
    def setUp(self):
        self.rows = [materials.npm_archive(ShortReader(b"a")),
                     materials.npm_archive(ShortReader(b"xyz"))]
        canonical = "".join(sorted(f"{r['integrity']} {r['bytes']}\n" for r in self.rows))
        self.enterContext(patch.multiple(
            materials, NPM_BYTES=4, NPM_COUNT=2,
            NPM_SET_SHA256=hashlib.sha256(canonical.encode()).hexdigest(),
        ))

    def test_inventory_accepts_reordering(self):
        report = materials.npm_set(json.dumps(self.rows[::-1]).encode())
        self.assertTrue(report["reported_integrities_match"])
        self.assertEqual(report["total_bytes"], 4)

    def test_full_snapshot_cannot_substitute_for_viewer_inventory(self):
        with self.assertRaises(ValueError):
            materials.npm_set(json.dumps(self.rows).encode(), viewer=True)
        with self.assertRaises(ValueError):
            materials.npm_set(json.dumps([self.rows[0]] * 198).encode(), viewer=True)

    def test_reject_substitution_and_compensating_sizes(self):
        a, b = self.rows
        for rows in ([a], [a, a], [a, b, a], [a | {"bytes": True}, b],
                     [a | {"bytes": 2}, b | {"bytes": 2}],
                     [a | {"integrity": "sha512-" + "A" * 86 + "=="}, b],
                     [a | {"approval": True}, b]):
            with self.assertRaises(ValueError):
                materials.npm_set(json.dumps(rows).encode())

    def test_reject_duplicate_keys(self):
        payload = json.dumps(self.rows).replace('"bytes": 1', '"bytes": 1, "bytes": 1')
        with self.assertRaises(ValueError):
            materials.npm_set(payload.encode())

    def test_archive_limit_and_short_reads(self):
        with patch.object(materials, "MAX_NPM_BYTES", 3):
            self.assertEqual(materials.npm_archive(io.BytesIO(b"xyz")), self.rows[1])
            for data in (b"", b"xyzw"):
                with self.assertRaises(ValueError):
                    materials.npm_archive(ShortReader(data))

    def test_exclusion_index_has_expected_entries(self):
        self.assertEqual(len(materials.exclusions()), 89)
        self.assertEqual(len(json.loads(materials.INDEX.read_bytes())), 97)

    def test_index_tampering_blocks_checks(self):
        with patch.object(materials, "INDEX_SHA256", "0" * 64), self.assertRaises(ValueError):
            materials.inspect_blob(io.BytesIO(b"fixture"))

    def test_exclusion_uses_content_not_filename(self):
        key = hashlib.sha1(b"blob 3\0abc", usedforsecurity=False).hexdigest()
        with patch.object(materials, "exclusions", return_value={key: 3}):
            with self.assertRaises(ValueError):
                materials.inspect_blob(ShortReader(b"abc"))
            for payload in (b"abd", b"abcd", b"abcdefg"):
                result = materials.inspect_blob(ShortReader(payload))
                self.assertEqual(result["sha256"], hashlib.sha256(payload).hexdigest())
                self.assertEqual(result["bytes"], len(payload))

    def test_blob_size_limit(self):
        with patch.object(materials, "exclusions", return_value={"key": 1}), \
                patch.object(materials, "MAX_BLOB", 4):
            for payload in (b"", b"12345"):
                with self.assertRaises(ValueError):
                    materials.inspect_blob(ShortReader(payload))

    def test_cli_never_authorizes(self):
        for mode in ("openmm-blob", "npm-archive", "npm-set", "viewer-set", "viewer-lock"):
            result = subprocess.run(
                [sys.executable, "-m", "scripts.f01_materials", mode],
                input=b"private-marker", capture_output=True, timeout=15, check=False,
            )
            self.assertNotIn(b"private-marker", result.stdout + result.stderr)
            if mode in ("npm-set", "viewer-set", "viewer-lock"):
                self.assertEqual(result.returncode, 1)
                self.assertFalse(result.stdout)
            else:
                self.assertEqual(result.returncode, 0)
                doc = json.loads(result.stdout)
                for key in ("execution_authorized", "rights_verified", "attestation_verified"):
                    self.assertIs(doc[key], False)

    def test_viewer_walk_prefers_nearest_and_keeps_peers_and_cycles(self):
        packages = {
            "node_modules/@test/root": {"dependencies": {"dep": "1"}},
            "node_modules/dep": {},
            "node_modules/@test/root/node_modules/dep": {
                "peerDependencies": {"peer": "2", "absent": "3"},
                "peerDependenciesMeta": {"absent": {"optional": True}},
                "optionalDependencies": {"optional": "4"},
            },
            "node_modules/peer": {"dependencies": {"@test/root": "1"}},
            "node_modules/optional": {},
        }
        with patch.object(materials, "VIEWER_ROOTS", ("@test/root",)):
            self.assertEqual(materials.viewer_paths(packages),
                             sorted(set(packages) - {"node_modules/dep"}))
            del packages["node_modules/peer"]
            with self.assertRaises(ValueError):
                materials.viewer_paths(packages)

    def test_viewer_rejects_modified_lock_before_parsing(self):
        with patch.object(json, "loads", side_effect=AssertionError), self.assertRaises(ValueError):
            materials.viewer_lock(b'{"packages": {}}')
