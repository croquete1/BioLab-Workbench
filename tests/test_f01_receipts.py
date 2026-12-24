"""Synthetic records test evidence matching, never confer a trusted identity."""
import base64
import hashlib
import unittest
from unittest.mock import patch

from scripts import f01_receipts as receipts
from tests.test_f01_producer import attempt

BASE, HEAD, MERGE = (c * 40 for c in "abc")
ARGS = (577, BASE, HEAD, MERGE)


def sample() -> dict:
    entries = []
    total = receipts.q.sandbox.BUILD_SCRATCH
    for candidate in receipts.q.prep.EVIDENCE:
        for system in receipts.build.SYSTEMS:
            contract = receipts.q.prep.contract(candidate, system, MERGE, receipts.producer.LOCAL)
            profile = contract["producer"]
            run, jobs = attempt(len(entries) + 1, system)
            run.update(head_sha=HEAD, head_branch="test", event="pull_request",
                       path=".github/workflows/" + profile["workflow"],
                       pull_requests=[{"number": ARGS[0], "base": {"sha": BASE, "ref": "main"},
                                       "head": {"sha": HEAD, "ref": "test"}}])
            for job, name in zip(jobs["jobs"], ("probe", "receipt"), strict=True):
                job.update(name=name, head_sha=HEAD)
            observed = {"cancellation_verified": True, "load_seconds_min": 20, "passes": 20}
            stream = {"isolated_stream_bytes": total, "verified_runner_bytes": total,
                      "sandbox_access": False, "filesystem_capacity_verified": False}
            report = {"observed": observed, "runner_storage": stream, "revision": MERGE,
                      "contract_sha256": receipts.build.fingerprint(contract), "workflow": profile["workflow"],
                      "limits_required": profile["limits"], "private_required": candidate == "openmm",
                      "producer_owner_id": receipts.OWNER, "receipt_owner_id": receipts.OWNER,
                      "execution_authorized": False, "producer_qualified": False, "independent_signer_verified": False}
            if system == "linux-x64":
                observed.update(cgroup_verified=True, disk_capacity_verified=False)
                stream["mediated_tree"] = {"output_sha256": receipts.posix.OUTPUT, "native_mount": False}
                report["posix_storage"] = {
                    "schema": "f01-posix-v2", "docker_bind": False, "compiler": "mawk-dump",
                    "cxx_compiler": "g++-13", "cxx_manifest_sha256": receipts.posix.CXX, "cxx_passes": 2,
                    "elapsed_ms": 180000, "transfer_ms": 175000, "cpu_usage_usec": 90000000,
                    "pipe_payload_bytes": 100000000,
                    "compiler_sha256": receipts.posix.OUTPUT, "execution_authorized": False,
                    "virtual_disk_bytes": receipts.disk.SIZE, "usable_bytes": total, "recovered_bytes": total,
                    "ext4_in_guest": True, "remount_verified": True, "enospc_verified": True,
                    "distinct_blocks_verified_bytes": total, "read_bytes": total, "written_bytes": total,
                    "flushes": 1, "requests": 12345, "memory_peak_bytes": 1000,
                    "appliance_sha256": receipts.APPLIANCE_SHA256}
            else:
                observed.update(compiler="cpython", job_limits_read_back=True, disk_capacity_verified=True,
                                overflow_rejected=True, quota_verified_bytes=total)
            entries.append({"candidate": candidate, "system": system, "run": run, "jobs": jobs,
                            "public_key": str(run["id"]) * 64, "signature": "fixture", "report": report})
    return {"commit": {"sha": MERGE, "parents": [{"sha": BASE}, {"sha": HEAD}]}, "entries": entries}


def key(message, public, signature, **kwargs):
    return public


class ReceiptTests(unittest.TestCase):
    @patch.object(receipts, "verify", side_effect=key)
    def test_six_receipts_and_witness_never_authorize_execution(self, verifier):
        data = sample()
        first = receipts.audit(data, *ARGS)
        self.assertEqual(first["receipt_signatures_verified"], 6)
        self.assertFalse(first["pinned_countersignature_verified"])
        data["entries"].reverse()
        data["witness"] = {"public_key": "witness", "signature": "fixture"}
        with self.assertRaises(ValueError):
            receipts.audit(data, *ARGS)
        pin = "f"*64
        result = receipts.audit(data, *ARGS, witness=("123", pin))
        self.assertTrue(result["pinned_countersignature_verified"])
        self.assertEqual(first["bundle_sha256"], result["bundle_sha256"])
        verifier.assert_called_with(f"f01-witness-v1 123 {pin} {result['bundle_sha256']}\n".encode(),
                                    "witness", "fixture", pin=pin)
        for field in ("execution_authorized", "producer_qualified", "independent_signer_verified",
                      "attestation_verified"):
            self.assertFalse(result[field])
        for invalid in ((receipts.OWNER, pin), ("123", "1"*64), ("123", "bad"), ("0", pin)):
            with self.assertRaises(ValueError):
                receipts.audit(data, *ARGS, witness=invalid)

    @patch.object(receipts, "verify", side_effect=key)
    def test_reject_cross_profile_reuse_and_downgrade(self, verifier):
        data = sample()
        first, second = data["entries"][:2]
        observed = first["report"]["posix_storage"]
        for target, change in (
                (data, {"entries": data["entries"][:-1]}),
                (data["commit"], {"parents": [{"sha": HEAD}, {"sha": BASE}]}),
                (second, {"public_key": first["public_key"]}),
                (second["jobs"]["jobs"][1], {"runner_id": first["jobs"]["jobs"][0]["runner_id"]}),
                (first["report"], {"revision": HEAD}), (first["report"], {"producer_qualified": True}),
                (first["report"], {"independent_signer_verified": 0}),
                (first["run"]["pull_requests"][0], {"number": 578}),
                (observed, {"enospc_verified": False}), (observed, {"appliance_sha256": "b"*64}),
                (observed, {"schema": "f01-posix-v1"}), (observed, {"cxx_passes": 1}),
                (observed, {"cxx_manifest_sha256": "a"*64}), (observed, {"elapsed_ms": 0}),
                (observed, {"pipe_payload_bytes": receipts.disk.SIZE*3}), (observed, {"cpu_usage_usec": 0}),
                (observed, {"transfer_ms": 180001}), (observed, {"elapsed_ms": 500000, "transfer_ms": 420001}),
                (observed, {"distinct_blocks_verified_bytes": receipts.disk.BUILD_SCRATCH-1}),
                (second["report"]["observed"], {"quota_verified_bytes": 1})):
            with self.subTest(change=change), patch.dict(target, change), self.assertRaises(ValueError):
                receipts.audit(data, *ARGS)

    @patch.object(receipts.subprocess, "run")
    def test_invalid_key_or_wrong_pin_fails_before_verification(self, run):
        der = receipts.ED25519_SPKI + bytes(32)
        public = base64.b64encode(der).decode()
        signature = base64.b64encode(bytes(64)).decode()
        for bad, sig, digest in ((public, signature, "1"*64), (public, signature[:-1], None),
                                 ("A"*59+"=", signature, None), (public + "\n", signature, None)):
            with self.assertRaises(ValueError):
                receipts.verify(b"fixture", bad, sig, pin=digest)
        run.assert_not_called()
        digest = hashlib.sha256(der).hexdigest()
        self.assertEqual(receipts.verify(b"fixture", public, signature, pin=digest), digest)
        run.assert_called_once()
        self.assertIn("-verify", run.call_args.args[0])
        self.assertTrue(run.call_args.kwargs["check"])
