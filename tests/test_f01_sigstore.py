"""Offline control checks. Temporary fixtures never invoke a real signer or build."""
import copy
import hashlib
import io
import os
import subprocess
import sys
import unittest
from unittest.mock import Mock, patch

from scripts import f01_sigstore as sig
from tests.test_f01_producer import REF, encoded, export, frame


ROOT = b"fixture root"
PIN = hashlib.sha256(ROOT).hexdigest()


def workspace():
    return sig.workspace(sig.producer.ReviewStream(io.BytesIO(frame(ROOT))), PIN)


def record(n: int, attempt: int = 1) -> dict:
    run = f"https://github.com/{REF.repository}/actions/runs/{n}/attempts/{attempt}"
    return export({"_type": "https://in-toto.io/Statement/v1", "predicateType": sig.producer.PREDICATE,
                   "predicate": {"runDetails": {"metadata": {"invocationId": run}}}})


class SigstoreTests(unittest.TestCase):
    def test_capture_is_exact_and_rejects_misalignment(self):
        source = io.BytesIO(frame(b"artifact") + frame(b"unrelated"))
        output = io.BytesIO()
        reader = sig.FirstFrame(source, output)
        self.assertEqual(sig.build.frame_length(reader, 8), 8)
        self.assertEqual(reader.read(3) + reader.read(5), b"artifact")
        self.assertEqual(sig.build.metadata_frame(reader), b"unrelated")
        self.assertEqual(output.getvalue(), b"artifact")
        for size in (1, 8):
            with self.assertRaises(ValueError):
                sig.FirstFrame(io.BytesIO(bytes(8)), output).read(size)
        for length in (4, 5):
            reader = sig.FirstFrame(io.BytesIO(frame(b"data") + b"x"), Mock(write=Mock(return_value=3)))
            reader.read(8)
            with self.assertRaises(ValueError):
                reader.read(length)

    @patch.object(sig.subprocess, "run")
    def test_root_verifier_and_subject_are_checked_before_launch(self, run):
        for pin in ("b"*64, "invalid"):
            evidence = sig.producer.ReviewStream(io.BytesIO(frame(ROOT)))
            with self.assertRaises(ValueError), sig.workspace(evidence, pin):
                self.fail("unexpected workspace")
        with workspace() as path:
            (path / "artifact").write_bytes(b"fixture")
            with self.assertRaises(ValueError):
                sig.verify_pair(path, REF, [record(1), record(2)], {"sha256": "a"*64, "bytes": 7}, PIN)
            with (patch.dict(sig.VERIFIERS, {sys.platform: (path / "artifact", "c"*64)}),
                  self.assertRaises(ValueError)):
                sig.verify_one(path, REF, record(1), PIN)
        self.assertFalse(path.exists())
        run.assert_not_called()

    @patch.object(sig.subprocess, "run")
    def test_offline_verifier_does_not_inherit_credentials_or_trust_exports(self, run):
        data = b"example"
        measured = {"sha256": hashlib.sha256(data).hexdigest(), "bytes": len(data)}
        first, second = record(1), record(2)
        environment = {"GH_TOKEN": "fixture", "GH_DEBUG": "api", "SystemRoot": os.environ.get("SystemRoot", "")}
        with workspace() as path, patch.object(os, "environ", environment):
            (path / "artifact").write_bytes(data)
            # The dummy file passes only the test pin. subprocess.run is mocked.
            with patch.dict(sig.VERIFIERS, {sys.platform: (path / "artifact", measured["sha256"])}):
                run.side_effect = [Mock(stdout=encoded(row)) for row in (first, second)]
                result = sig.verify_pair(path, REF, [first, second], measured, PIN)
                self.assertEqual(result["verified_bundles"], 2)
                args = run.call_args.args[0]
                self.assertEqual(args[1:-4], REF.verify_args())
                self.assertEqual(args[-4:], ["--bundle", "bundle.jsonl", "--custom-trusted-root", "root.jsonl"])
                self.assertFalse({"GH_TOKEN", "GITHUB_TOKEN", "GH_DEBUG", "PATH"} & run.call_args.kwargs["env"].keys())
                self.assertTrue(run.call_args.kwargs["check"])
                changed = copy.deepcopy(first)
                changed["verificationResult"]["verifiedTimestamps"][0]["timestamp"] = "2026-01-02T00:00:00Z"
                for failure in (Mock(stdout=encoded(changed)), Mock(stdout=b"[]"),
                                subprocess.TimeoutExpired("gh", 60), subprocess.CalledProcessError(1, "gh")):
                    run.side_effect = [failure]
                    with self.assertRaises(ValueError):
                        sig.verify_one(path, REF, first, PIN)
                    self.assertFalse((path / "bundle.jsonl").exists())
                for repeated in (first, record(1, 2)):
                    run.side_effect = [Mock(stdout=encoded(row)) for row in (first, repeated)]
                    with self.assertRaisesRegex(ValueError, "Duplicate run"):
                        sig.verify_pair(path, REF, [first, repeated], measured, PIN)
        self.assertFalse(path.exists())
