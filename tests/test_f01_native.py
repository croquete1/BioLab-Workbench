"""Synthetic fixtures only. No package execution."""

import base64
from dataclasses import replace
import hashlib
import json
import subprocess
import sys
import unittest
from unittest.mock import patch

from scripts import f01_native as native


class NativeTests(unittest.TestCase):
    def test_go_paths_require_pinned_binary_and_inventory(self):
        path = b"vendor/golang.org/x/net/a.go"
        data = b"\0" + path + b"\0" + path + b"\0"
        profile = replace(native.PROFILES["linux-x64"], binary=hashlib.sha256(data).hexdigest())
        with self.assertRaises(ValueError):
            native.go_paths(data, profile)
        with patch.dict(native.GO_PATHS, linux=hashlib.sha256(path + b"\n").hexdigest()):
            result = native.go_paths(data, profile)
            self.assertEqual(result["paths"], [path.decode()])
            self.assertFalse(result["composition_verified"])
            with self.assertRaises(ValueError):
                native.go_paths(data + b"x", profile)

    def test_closure_follows_required_graph_instead_of_flags(self):
        for profile in native.PROFILES.values():
            packages = {
                "": {"dependencies": {"sass": "1"}},
                profile.package: {"cpu": ["x64"], "os": [profile.platform], "optional": True},
                "node_modules/sass": {"optionalDependencies": {"watcher": "2"},
                                      "peerDependencies": {"peer": "1"}},
                "node_modules/watcher": {},
                "node_modules/peer": {"dependencies": {"sass": "1"}},
            }
            self.assertEqual(native.closure(packages, profile),
                             sorted([profile.package, "node_modules/sass", "node_modules/peer"]))
            del packages["node_modules/peer"]
            with self.assertRaises(ValueError):
                native.closure(packages, profile)
            with self.assertRaises(ValueError):
                native.closure({}, profile)

    def test_archive_and_binary_are_distinct(self):
        data = b"fixture"
        profile = replace(native.PROFILES["linux-x64"], binary=hashlib.sha256(data).hexdigest())
        self.assertIn("binary_sha256", native.check_bytes(data, profile, archive=False))
        for archive in (True, False):
            with self.assertRaises(ValueError):
                native.check_bytes(b"changed", profile, archive=archive)

    def test_statement_is_bound_to_sri_and_platform(self):
        profile = native.PROFILES["linux-x64"]
        sri = native.index()[profile.package]["integrity"]
        digest = base64.b64decode(sri.split("-")[1]).hex()
        payload = json.dumps({"subject": [{"name": "pkg:npm/%40esbuild/linux-x64@0.28.2",
                                           "digest": {"sha512": digest}}]}).encode()
        pin = hashlib.sha256(payload).hexdigest()
        profile = replace(profile, provenance=pin)

        def envelope(data):
            return {"bundle": {"dsseEnvelope": {"payload": base64.b64encode(data).decode(),
                                                "payloadType": "application/vnd.in-toto+json"}}}

        def report(first, second):
            return json.dumps({"attestations": [envelope(first), envelope(second)]}).encode()

        valid = report(b"other", payload)
        self.assertEqual(native.provenance(valid, profile)["statement_sha256"], pin)
        with self.assertRaises(ValueError):
            native.provenance(valid, replace(native.PROFILES["windows-x64"], provenance=pin))
        for invalid in (report(payload, payload), report(b"other", payload + b" "), b"{}",
                        b'{"attestations":[],"attestations":[]}'):
            with self.assertRaises(ValueError):
                native.provenance(invalid, profile)

    def test_cli_errors_do_not_echo_data(self):
        for mode in ("inventory", "provenance", "archive", "binary"):
            result = subprocess.run(
                [sys.executable, "-m", "scripts.f01_native", "linux-x64", mode],
                input=b"private-marker", capture_output=True, timeout=15, check=False,
            )
            self.assertEqual(result.returncode, 1)
            self.assertFalse(result.stdout)
            self.assertNotIn(b"private-marker", result.stderr)
