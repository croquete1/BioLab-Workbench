import hashlib
import io
import os
import tempfile
import struct
from pathlib import Path
import unittest
from unittest.mock import MagicMock, Mock, patch
from subprocess import CompletedProcess, TimeoutExpired

from scripts import f01_qualification as q
from tests.test_f01_sandbox import _valid_inspect


class QualificationTests(unittest.TestCase):
    def test_isolation_timeout_omits_command(self):
        with patch.object(os, "environ", {"SYSTEMROOT": "C:\\Windows"}), patch.object(
                q.sandbox.subprocess, "run", side_effect=TimeoutExpired(["private-script"], 60)):
            with self.assertRaisesRegex(q.sandbox.SandboxError, "60 segundos") as failure:
                q.sandbox._powershell("private-script", environment={}, timeout=60)
            self.assertNotIn("private-script", str(failure.exception))
            self.assertTrue(failure.exception.__suppress_context__)

    def test_native_stage_rejects_bad_order_or_unrecognised_directory(self):
        from scripts import f01_tree

        with tempfile.TemporaryDirectory() as directory:
            tree = f01_tree.Tree(Path(directory) / "dynamic", 65536)
            for request in ("mkdir build", "mkdir build/a"):
                tree.request(request, io.BytesIO())
            with patch.object(f01_tree.subprocess, "run") as run:
                for request in ("native build/a", "native build/" + "a"*64, "native build/a extra"):
                    with self.assertRaises(ValueError):
                        tree.request(request, io.BytesIO())
                run.assert_not_called()

    def test_dynamic_tree_quota_and_paths(self):
        from scripts import f01_tree

        with tempfile.TemporaryDirectory() as directory:
            tree = f01_tree.Tree(Path(directory) / "dynamic", 4)
            empty = io.BytesIO()
            tree.request("mkdir build", empty)
            tree.request("mkdir build/a", empty)
            for name in ("../escape", "/abs", "build//file", "build/../x", "build/.slot", "missing/a",
                         "C:/file", "build/x\\y", "build/-x", "build/a/" + "a"*65):
                with self.assertRaises(ValueError):
                    tree.request("put " + name + " 1", io.BytesIO(b"x"))
            with self.assertRaises(ValueError):
                tree.request("put build/x 4", io.BytesIO(b"x"))
            with patch.object(f01_tree, "_write_slot", side_effect=lambda root, data:
                              (root / ".slot").write_bytes(data)):
                tree.request("put build/a/x 3", io.BytesIO(b"abc"))
                tree.request("put build/y 1", io.BytesIO(b"y"))
                self.assertEqual(tree.request("put build/z 1", io.BytesIO(b"z")), b"full\n")
                with self.assertRaises(ValueError):
                    tree.request("rename build/y build/a/x", empty)
                tree.request("rename build/a/x build/z", empty)
                self.assertEqual(tree.request("get build/z", empty), b"abc")
                self.assertEqual(tree.request("stat build/z", empty),
                                 b"3 " + hashlib.sha256(b"abc").hexdigest().encode() + b"\n")
                self.assertEqual(tree.request("free", empty), b"0\n")
                tree.request("delete build/z", empty)
                self.assertEqual(tree.free, 3)
            with patch.object(f01_tree, "_write_slot", side_effect=OSError):
                with self.assertRaises(OSError):
                    tree.request("put build/z 2", io.BytesIO(b"zz"))
            self.assertFalse((tree.base / ".slot").exists())
            self.assertEqual(tree.free, 3)

    def test_native_quota_is_aggregate_only_for_fixed_layouts(self):
        from scripts import f01_native_quota as native

        for count in (1, 2):
            paths, bound = native.layout(count)
            self.assertEqual(len(set(paths)), count)
            self.assertEqual(len(paths) * bound, q.sandbox.BUILD_SCRATCH)
            self.assertTrue(all(path.parent == Path(".") for path in paths))
        for invalid in (False, True, 0, 3, 1.0, "2"):
            with self.assertRaises(ValueError):
                native.layout(invalid)
        with patch.object(os, "environ", {"F01_RUNNER_ENVIRONMENT": "github-hosted"}), patch.object(
                os, "geteuid", create=True, return_value=0):
            with self.assertRaises(RuntimeError):
                native.probe()

    def test_xfs_image_geometry_is_not_a_quota(self):
        from scripts import f01_xfs as xfs

        header = bytearray(512)
        struct.pack_into(">4sIQ", header, 0, b"XFSB", 4096, xfs.IMAGE_BYTES // 4096)
        struct.pack_into(">I", header, 96, 16384)
        self.assertEqual(xfs.geometry(header)["log_bytes"], 64 * 1024**2)
        for offset, value in ((0, 0), (4, 1024), (96, 0), (96, 262144)):
            invalid = bytearray(header)
            struct.pack_into(">I", invalid, offset, value)
            with self.assertRaises(ValueError):
                xfs.geometry(invalid)

    def test_xfs_mounts_require_enforcement_and_write_access(self):
        from scripts import f01_xfs as xfs

        rows = [f"1 0 0:1 / /tmp {mode} - xfs /dev/test rw,{flags}" for mode, flags in (
            ("rw", "prjquota"), ("rw", "pquota"), ("ro", "pquota"), ("rw", "pqnoenforce"),
            ("rw", "pquota,noquota"), ("rw", "uquota"))]
        rows.append("2 0 0:2 / /tmp rw - ext4 /dev/test rw,prjquota")
        self.assertEqual(xfs.mount_counts(rows), {"xfs_mounts": 6, "rw_project_quota_mounts": 2})
        with patch.object(xfs.os, "geteuid", create=True, return_value=0):
            with self.assertRaises(ValueError):
                xfs.prepare()

    def test_compiler_tree_shares_one_quota(self):
        with tempfile.TemporaryDirectory() as directory, patch.object(q.sandbox, "BUILD_SCRATCH", 1024):
            root = Path(directory)
            with (root / "blocks.bin").open("x+b") as store:
                store.write(bytes(1024))
                store.flush()
                for bad in (b"", bytes(65537)):
                    with self.assertRaises(q.sandbox.SandboxError):
                        q.sandbox._install_compiler_output(root, store, bad)
                result = q.sandbox._install_compiler_output(root, store, b"compiled")
                self.assertEqual(result["aggregate_bytes"], 1024)
                self.assertTrue(result["extra_byte_rejected"])
                self.assertFalse(result["native_mount"])
                self.assertEqual((root / "build" / "fixture.dump").read_bytes(), b"compiled")
                self.assertFalse((root / "build" / "fixture.tmp").exists())
                self.assertEqual((root / "blocks.bin").stat().st_size, 1016)
                with self.assertRaises(q.sandbox.SandboxError):
                    q.sandbox._install_compiler_output(root, store, b"x")

    def test_quota_only_on_verified_disposable_image(self):
        image = Path.cwd() / "workspace.vhdx"
        label = "F01" + "a" * 16
        with patch.object(q.sandbox, "_powershell") as run:
            for args in ((image, "C", label), (image, "Z", "wrong"), (Path("workspace.vhdx"), "Z", label),
                         (image.with_name("other.vhdx"), "Z", label)):
                with self.assertRaises(q.sandbox.SandboxError):
                    q.sandbox._configure_build_quota(*args)
            run.assert_not_called()
            q.sandbox._configure_build_quota(image, "Z", label)
            script = run.call_args.args[0]
            self.assertEqual(run.call_args.kwargs["environment"]["F01_BYTES"], "10737418240")
            for check in ("$disk.IsBoot", "$disk.IsSystem", "$partition.DiskNumber", "$volume.FileSystemLabel"):
                self.assertLess(script.index(check), script.index("quota enforce"))
            self.assertIn("quota modify $target", script)
            self.assertIn(".Path -ne $volume.Path", script)

    def test_exact_stream_header_and_binary_round_trip(self):
        payload = bytes(range(256))

        def launch(writing, child, exchange):
            with os.fdopen(os.dup(child.fileno()), "wb" if writing else "rb") as peer:
                if writing:
                    peer.write(payload)
                    peer.close()
                exchange()
                if not writing:
                    self.assertEqual(peer.readline(66), hashlib.sha256(payload).hexdigest().encode() + b"\n")
                    self.assertEqual(peer.read(), payload)

        with patch.object(q.sandbox, "BUILD_SCRATCH", len(payload)):
            report = q.sandbox._dedicated_stream(launch)
        self.assertEqual(report["isolated_stream_bytes"], len(payload))
        self.assertFalse(report["filesystem_capacity_verified"])

    def test_isolated_storage_is_not_full_build_capacity(self):
        for size in (q.sandbox.WINDOWS_RESIDENT, q.sandbox.LINUX_RESIDENT):
            self.assertLess(size, q.sandbox.BUILD_SCRATCH)
        compile(q.sandbox.WINDOWS_STORAGE_PROBE, "<storage>", "exec")
        root, kernel = MagicMock(), Mock()
        kernel.WaitForSingleObject.return_value = 0
        path = root / "capacity.bin"
        with patch.object(q.sandbox, "_windows_job_active_processes", return_value=0):
            path.stat.return_value.st_size = q.sandbox.WINDOWS_RESIDENT
            q.sandbox._verify_windows_storage(root, 1, kernel, 2)
            path.stat.return_value.st_size -= 1
            with self.assertRaises(q.sandbox.SandboxError):
                q.sandbox._verify_windows_storage(root, 1, kernel, 2)
            kernel.WaitForSingleObject.return_value = 258
            with self.assertRaises(q.sandbox.SandboxError):
                q.sandbox._verify_windows_storage(root, 1, kernel, 2)

    def test_receipt_requires_separate_runner_and_completed_probe(self):
        repo = {"full_name": q.prep.producer.PROJECT, "id": 1487464566, "owner": {"id": 16768315}}
        base = {"head_sha": "a"*40, "status": "completed", "conclusion": "success", "run_attempt": 1}
        run = {**base, "id": 8, "repository": repo, "head_repository": repo, "event": "pull_request",
               "path": ".github/workflows/f01-rdkit-windows-x64.yml"}
        common = {**base, "run_id": 8, "runner_group_name": "GitHub Actions"}
        probe = {**common, "id": 9, "runner_id": 1, "name": "probe", "labels": ["windows-2025"],
                 "completed_at": "2026-12-23T12:00:00Z"}
        receipt = {**common, "id": 10, "runner_id": 2, "name": "receipt", "labels": ["ubuntu-24.04"],
                   "started_at": "2026-12-23T12:00:05Z"}
        args = ("rdkit", "windows-x64", base["head_sha"], run, {"total_count": 2, "jobs": [probe, receipt]})
        self.assertEqual(q.check_probe_pair(*args), (1, 2))
        for change in ({"runner_id": 1}, {"started_at": "2026-12-23T11:00:00Z"}, {"run_attempt": 2},
                       {"runner_group_name": "other"}, {"run_id": 9}, {"labels": ["self-hosted"]}):
            with patch.dict(receipt, change), self.assertRaises(ValueError):
                q.check_probe_pair(*args)

    def test_storage_and_load_thresholds(self):
        for value in ("19", "0", "20x", "020", "2000000"):
            with self.assertRaises(q.sandbox.SandboxError):
                q.sandbox._load_rounds(value)
        with patch.object(q.sandbox, "BUILD_SCRATCH", 1024), tempfile.TemporaryDirectory() as directory:
            with patch.object(q.sandbox.shutil, "disk_usage", return_value=Mock(free=2047)):
                with self.assertRaises(q.sandbox.SandboxError):
                    q.sandbox._dedicated_stream(Mock())
            for length in (0, 1023, 1024, 1025):
                data = bytes(length)
                with tempfile.TemporaryFile(dir=directory) as target:
                    if length == 1024:
                        self.assertEqual(q.sandbox._store_stream(io.BytesIO(data), target, directory),
                                         hashlib.sha256(data).hexdigest())
                    else:
                        with self.assertRaises(q.sandbox.SandboxError):
                            q.sandbox._store_stream(io.BytesIO(data), target, directory)
                    self.assertLessEqual(target.tell(), 1024)
            with tempfile.TemporaryFile(dir=directory) as target, patch.object(
                    hashlib, "file_digest", return_value=Mock()):
                with self.assertRaises(q.sandbox.SandboxError):
                    q.sandbox._store_stream(io.BytesIO(bytes(1024)), target, directory)

    def test_stream_requires_synthetic_profile(self):
        for args in ({"build_probe": False}, {"build_probe": True, "candidate_source": Mock()}):
            with self.assertRaises(q.sandbox.SandboxError):
                q.sandbox.run_windows(stream_probe=True, **args)
        with self.assertRaises(q.sandbox.SandboxError):
            q.sandbox.validate_linux_inspect(_valid_inspect(), stream_probe=True)

    def test_linux_cancel_rejects_oom_and_residual_pid(self):
        state = dict(ExitCode=137, Running=False, OOMKilled=False, Pid=0, Error="")
        for change in ({}, {"OOMKilled": True}, {"Pid": 1}, {"ExitCode": 0}, {"Running": True}):
            replies = [CompletedProcess([], 0, stdout=x) for x in ("", "F01_LIMITS_OK 21", "", "137")]
            with patch.object(q.sandbox, "_run", side_effect=replies), patch.object(
                q.sandbox, "_docker_json", return_value={"State": {**state, **change}}
            ):
                if change:
                    with self.assertRaises(q.sandbox.SandboxError):
                        q.sandbox._cancel_linux_build_probe("a"*64)
                else:
                    self.assertTrue(q.sandbox._cancel_linux_build_probe("a"*64)["cancellation_verified"])

    def test_windows_cancel_requires_live_job_and_complete_write(self):
        with self.assertRaises(q.sandbox.SandboxError):
            q.sandbox.run_windows(build_probe=True, synthetic_smoke_capacity=True)
        root, kernel = MagicMock(), Mock()
        kernel.WaitForSingleObject.return_value = 0
        (root / "passes").open.return_value.__enter__.return_value.read.return_value = b"21"
        for size, terminated in ((1, True), (16777216, False), (16777216, True)):
            (root / "load.bin").stat.return_value.st_size = size
            with patch.object(q.sandbox, "_wait_for_empty_windows_job", return_value=terminated):
                if size == 1 or not terminated:
                    with self.assertRaises(q.sandbox.SandboxError):
                        q.sandbox._cancel_windows_build_probe(root, 1, kernel, 2)
                else:
                    q.sandbox._cancel_windows_build_probe(root, 1, kernel, 2)

    def test_build_probe_does_not_replace_smoke_limits(self):
        doc = _valid_inspect()
        cfg = doc["HostConfig"]
        cfg.update(Memory=6*1024**3, MemorySwap=6*1024**3, NanoCpus=2_000_000_000, PidsLimit=128)
        cfg["Tmpfs"]["/tmp"] = cfg["Tmpfs"]["/tmp"].replace("33554432", "10737418240")
        q.sandbox.validate_linux_inspect(doc, build_probe=True)
        with self.assertRaises(q.sandbox.SandboxError):
            q.sandbox.validate_linux_inspect(doc)
        for field in ("Memory", "MemorySwap", "NanoCpus", "PidsLimit", "Tmpfs", "NetworkMode", "Privileged"):
            changed = {**doc, "HostConfig": {**cfg, field: _valid_inspect()["HostConfig"][field]}}
            if field in ("NetworkMode", "Privileged"):
                changed["HostConfig"][field] = True
            with self.assertRaises(q.sandbox.SandboxError):
                q.sandbox.validate_linux_inspect(changed, build_probe=True)
        with self.assertRaises(ValueError):
            q.measure({"limits_required": {}})

    def test_receipt_job_has_no_checkout_or_repository_permissions(self):
        self.assertTrue(all(line.startswith("  ") for line in q.SIGN_JOB.splitlines()))
        for token in ("permissions: {}", "needs: probe", "^[a-f0-9]{64}$", "openssl pkeyutl -verify",
                      "rm key", "-in altered", "f01-synthetic-v1"):
            self.assertIn(token, q.SIGN_JOB)
        for token in ("uses:", "checkout", "id-token", "secrets.", "upload-artifact"):
            self.assertNotIn(token, q.SIGN_JOB)

    def test_six_synthetic_workflows(self):
        names = set()
        for candidate in q.prep.EVIDENCE:
            for system in q.prep.build.SYSTEMS:
                name, template = q.render(candidate, system)
                names.add(name)
                for token in ("workflow_dispatch", "secrets.", "write", "pull_request_target", "upstream-smoke"):
                    self.assertNotIn(token, template)
                self.assertIn("persist-credentials: false", template)
                self.assertIn("python -m scripts.f01_sandbox " + system.removesuffix("-x64"), template)
                for event, ref in (("push", "refs/heads/main"), ("pull_request", "refs/pull/577/merge")):
                    env = {"GITHUB_REPOSITORY": q.prep.producer.PROJECT, "GITHUB_REPOSITORY_ID": "1487464566",
                           "GITHUB_REPOSITORY_OWNER_ID": "16768315", "F01_RUNNER_ENVIRONMENT": "github-hosted",
                           "RUNNER_OS": "Windows" if system == "windows-x64" else "Linux", "RUNNER_ARCH": "X64",
                           "GITHUB_WORKFLOW_REF": f"{q.prep.producer.PROJECT}/.github/workflows/{name}@{ref}",
                           "GITHUB_WORKFLOW_SHA": "a"*40, "GITHUB_RUN_ATTEMPT": "1", "GITHUB_SHA": "a"*40,
                           "GITHUB_REF": ref, "GITHUB_EVENT_NAME": event, "ImageOS": "fixture", "ImageVersion": "1"}
                    report = q.inventory(candidate, system, env)
                    self.assertEqual(report["producer_owner_id"], report["receipt_owner_id"])
                    self.assertFalse(report["independent_signer_verified"])
                    self.assertFalse(report["producer_qualified"] or report["execution_authorized"])
                    self.assertEqual(report["private_required"], candidate == "openmm")
                    for key in ("GITHUB_REPOSITORY_ID", "GITHUB_REPOSITORY_OWNER_ID", "GITHUB_REF",
                                "GITHUB_SHA", "GITHUB_WORKFLOW_REF", "GITHUB_WORKFLOW_SHA", "RUNNER_OS",
                                "GITHUB_EVENT_NAME", "RUNNER_ARCH", "F01_RUNNER_ENVIRONMENT", "GITHUB_RUN_ATTEMPT"):
                        with self.assertRaises(ValueError):
                            q.inventory(candidate, system, {**env, key: "unexpected"})
        self.assertEqual(len(names), 6)
