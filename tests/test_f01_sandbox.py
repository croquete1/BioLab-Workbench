"""Regressões do runner F01.2 sem executar payloads fora da sandbox."""

import ctypes
import inspect
import json
from pathlib import Path
import subprocess
import tempfile
import unittest
from unittest.mock import MagicMock, Mock, patch

from scripts import f01_artifact_smoke, f01_sandbox


def _valid_inspect(label=None):
    return {
        "HostConfig": {
            "NetworkMode": "none",
            "NanoCpus": 1_000_000_000,
            "Memory": f01_sandbox.MEMORY_LIMIT_BYTES,
            "MemorySwap": f01_sandbox.MEMORY_LIMIT_BYTES,
            "PidsLimit": f01_sandbox.PROCESS_LIMIT,
            "ShmSize": f01_sandbox.SHM_LIMIT_BYTES,
            "ReadonlyRootfs": True,
            "CapDrop": ["ALL"],
            "CapAdd": None,
            "SecurityOpt": ["no-new-privileges:true"],
            "UsernsMode": "",
            "Binds": None,
            "VolumesFrom": None,
            "Mounts": None,
            "Devices": None,
            "DeviceRequests": None,
            "Privileged": False,
            "Tmpfs": {
                "/tmp": "rw,noexec,nosuid,nodev,size=33554432,uid=65534,gid=65534",
            },
        },
        "Config": {
            "User": "65534:65534",
            "Volumes": None,
            "Labels": ({f01_sandbox.LINUX_PROBE_LABEL: label} if label else None),
        },
    }


def _write_linux_cidfile(command, identity):
    cidfile = Path(command[command.index("--cidfile") + 1])
    cidfile.write_text(identity + "\n", encoding="ascii")


class F01SandboxTests(unittest.TestCase):
    def test_candidate_copy_checks_regular_files_and_exact_size(self):
        with tempfile.TemporaryDirectory() as temporary:
            base = Path(temporary)
            source = base / "source"
            source.mkdir()
            (source / "module.py").write_bytes(b"fixed candidate")
            destination = base / "staged"
            self.assertEqual(
                f01_sandbox._copy_verified_candidate_tree(source, destination, 15), 15,
            )
            self.assertEqual((destination / "module.py").read_bytes(), b"fixed candidate")
            with self.assertRaisesRegex(f01_sandbox.SandboxError, "excede"):
                f01_sandbox._copy_verified_candidate_tree(source, base / "wrong", 14)

    def test_candidate_acl_removes_inheritance_and_grants_appcontainer_read_only(self):
        with patch.object(
            f01_sandbox, "_powershell",
            side_effect=["S-1-5-21-1-2-3-1000", "F01_CANDIDATE_ACL_READ_ONLY"],
        ) as powershell:
            f01_sandbox._prepare_windows_candidate_access(Path("V:/candidate"), "S-1-15-2-123")
        script = powershell.call_args.args[0]
        self.assertIn("SetAccessRuleProtection($true,$false)", script)
        self.assertIn("FileSystemRights]::ReadAndExecute", script)
        self.assertIn("FileSystemAccessRule]::new($sid,$readExecute,$allow)", script)
        self.assertIn("$acl.AreAccessRulesProtected", script)
        self.assertIn("candidate ACL grants write access", script)
        self.assertIn("FileSystemRights]::WriteData", script)
        self.assertNotIn("$actual -band $modify", script)
        self.assertEqual(
            powershell.call_args.kwargs["environment"]["F01_APP_CONTAINER_SID"],
            "S-1-15-2-123",
        )

    def test_candidate_runner_rejects_nonfixed_wheel_before_platform_access(self):
        with self.assertRaisesRegex(f01_sandbox.SandboxError, "perfil sintético"):
            f01_sandbox.run_windows(
                synthetic_smoke_capacity=True, candidate_source=Path("V:/candidate"),
                candidate_spec=f01_artifact_smoke.RDKIT_WHEELS["windows"],
                archive_size=1, expanded_size=1,
            )
        with self.assertRaisesRegex(f01_sandbox.SandboxError, "não é a fixada"):
            f01_sandbox.run_windows(
                candidate_source=Path("V:/candidate"),
                candidate_spec=f01_artifact_smoke.RDKIT_WHEELS["linux"],
                archive_size=1,
                expanded_size=1,
            )

    def test_linux_command_is_pinned_and_has_all_required_limits(self):
        with tempfile.TemporaryDirectory() as temporary:
            cidfile = Path(temporary) / "container.id"
            marker = "b" * 32
            command = f01_sandbox.linux_create_command(
                "biolab-f01-" + "a" * 32, cidfile, marker,
            )
            self.assertIn("--cidfile", command)
            self.assertIn(str(cidfile), command)
            self.assertIn(f"{f01_sandbox.LINUX_PROBE_LABEL}={marker}", command)
        self.assertIn(f01_sandbox.LINUX_IMAGE, command)
        self.assertIn("none", command)
        self.assertIn(str(f01_sandbox.MEMORY_LIMIT_BYTES), command)
        self.assertIn("--pids-limit", command)
        self.assertIn("--shm-size", command)
        self.assertIn(str(f01_sandbox.SHM_LIMIT_BYTES), command)
        self.assertIn("--read-only", command)
        self.assertIn("--cap-drop", command)
        self.assertIn("no-new-privileges:true", command)
        self.assertIn(f01_sandbox.LINUX_PROBE, command)
        self.assertIn("set -- /sys/class/net/*", f01_sandbox.LINUX_PROBE)
        self.assertIn('test "${1##*/}" = lo', f01_sandbox.LINUX_PROBE)
        self.assertIn("/proc/net/ipv6_route", f01_sandbox.LINUX_PROBE)
        self.assertIn('test "$ipv6_non_loopback_routes" -eq 0', f01_sandbox.LINUX_PROBE)
        self.assertIn("network_routes=$ipv6_non_loopback_routes", f01_sandbox.LINUX_PROBE)
        self.assertNotIn('test "$ipv6_default_routes" -eq 0', f01_sandbox.LINUX_PROBE)
        self.assertIn("F01_LINUX_STAGE=network", f01_sandbox.LINUX_PROBE)
        self.assertIn(f01_sandbox.LINUX_PROCESS_TEST_READY_MARKER, f01_sandbox.LINUX_PROBE)
        self.assertLess(
            f01_sandbox.LINUX_PROBE.index("sleep 15 &"),
            f01_sandbox.LINUX_PROBE.index(f01_sandbox.LINUX_PROCESS_TEST_READY_MARKER),
        )
        self.assertIn("stat -c '%a:%u:%g' /var/tmp", f01_sandbox.LINUX_PROBE)
        self.assertIn("/dev/shm", f01_sandbox.LINUX_PROBE)
        self.assertIn("size=4k", f01_sandbox.LINUX_PROBE)
        self.assertIn("memory_oom_kill_events", f01_sandbox.LINUX_PROBE)
        probe = f01_sandbox.LINUX_PROBE
        self.assertLess(probe.index("read event_name pids_before"), probe.index("sleep 15 &"))
        self.assertLess(probe.index('wait "$keep_alive_pid"'), probe.index("read event_name pids_after"))
        self.assertIn('test "$pids_after" -gt "$pids_before"', probe)
        self.assertIn("F01_PIDS_LIMIT_EVENTS=$((pids_after - pids_before))", probe)
        self.assertEqual(probe.count("/sys/fs/cgroup/pids.events"), 2)
        self.assertIn("memory.events", f01_sandbox.LINUX_PROBE)
        self.assertIn(
            'timeout 8 awk \'BEGIN { payload = sprintf("%4096s", "x"); '
            'while (1) payload = payload payload }\'',
            f01_sandbox.LINUX_PROBE,
        )
        self.assertNotIn("pip", " ".join(command).lower())
        with self.assertRaises(ValueError):
            f01_sandbox.linux_create_command(
                "biolab-f01-" + "../" + "a" * 29, Path("missing.cid"), "b" * 32,
            )

    def test_linux_process_test_waits_for_probe_readiness(self):
        commands = []

        def fake_run(command, **_kwargs):
            commands.append(command)
            output = (
                "F01_LINUX_STAGE=resources\n"
                if len(commands) == 1
                else f"{f01_sandbox.LINUX_PROCESS_TEST_READY_MARKER}\n"
            )
            return subprocess.CompletedProcess(command, 0, output, "")

        with patch.object(f01_sandbox, "_run", side_effect=fake_run), \
             patch.object(
                 f01_sandbox, "_docker_json", return_value={"State": {"Status": "running"}},
             ), patch.object(f01_sandbox.time, "sleep") as sleep:
            f01_sandbox._wait_for_linux_process_test_ready("a" * 64)

        self.assertEqual(len(commands), 2)
        self.assertEqual(commands[0], ["docker", "logs", "a" * 64])
        sleep.assert_called_once_with(0.1)

    def test_linux_inspect_requires_every_enforced_boundary(self):
        f01_sandbox.validate_linux_inspect(_valid_inspect())
        unsafe_changes = (
            ("NetworkMode", "bridge"),
            ("NanoCpus", 0),
            ("Memory", 0),
            ("MemorySwap", 0),
            ("PidsLimit", 0),
            ("ShmSize", 64 * 1024 * 1024),
            ("ReadonlyRootfs", False),
            ("CapDrop", []),
            ("SecurityOpt", []),
            ("SecurityOpt", ["no-new-privileges:true", "seccomp=unconfined"]),
            ("CapAdd", ["SYS_ADMIN"]),
            ("Binds", ["/:/host"]),
            ("VolumesFrom", ["host"]),
            ("Mounts", [{"Target": "/etc"}]),
            ("Devices", [{"PathOnHost": "/dev/mem"}]),
            ("DeviceRequests", [{"Count": -1}]),
            ("Privileged", True),
        )
        for field, unsafe in unsafe_changes:
            with self.subTest(field=field):
                document = _valid_inspect()
                document["HostConfig"][field] = unsafe
                with self.assertRaises(f01_sandbox.SandboxError):
                    f01_sandbox.validate_linux_inspect(document)
        document = _valid_inspect()
        document["Config"]["Volumes"] = {"/host": {}}
        with self.assertRaises(f01_sandbox.SandboxError):
            f01_sandbox.validate_linux_inspect(document)

    def test_linux_inspect_rejects_writable_or_executable_tmpfs(self):
        invalid_mounts = (
            "rw,exec,nosuid,nodev,size=33554432,uid=65534,gid=65534",
            "rw,noexec,suid,nodev,size=33554432,uid=65534,gid=65534",
            "rw,noexec,nosuid,dev,size=33554432,uid=65534,gid=65534",
            "rw,noexec,nosuid,nodev,size=33554433,uid=65534,gid=65534",
            "rw,noexec,nosuid,nodev,size=33554432,uid=0,gid=65534",
            "rw,noexec,nosuid,nodev,size=33554432,uid=65534,gid=0",
            "rw,noexec,exec,nosuid,nodev,size=33554432,uid=65534,gid=65534",
        )
        for mount in invalid_mounts:
            with self.subTest(mount=mount):
                document = _valid_inspect()
                document["HostConfig"]["Tmpfs"]["/tmp"] = mount
                with self.assertRaises(f01_sandbox.SandboxError):
                    f01_sandbox.validate_linux_inspect(document)

    def test_linux_metrics_require_bounded_memory_and_exercised_disk_limit(self):
        valid = {
            "uid": 65534,
            "memory_peak_bytes": 8 * 1024 * 1024,
            "memory_limit_bytes": f01_sandbox.MEMORY_LIMIT_BYTES,
            "cpu_usage_usec": 125,
            "cpu_quota_usec": 100_000,
            "cpu_period_usec": 100_000,
            "process_limit": f01_sandbox.PROCESS_LIMIT,
            "tmpfs_limit_bytes": f01_sandbox.TMPFS_LIMIT_BYTES,
            "shm_limit_bytes": f01_sandbox.SHM_LIMIT_BYTES,
            "tmpfs_bytes_written_before_rejection": 32 * 1024 * 1024,
            "memory_oom_kill_events": 1,
            "network_routes": 0,
        }
        parsed = f01_sandbox._probe_metrics(
            f"prefix {f01_sandbox.MARKER}{json.dumps(valid)}\n"
        )
        self.assertEqual(parsed, valid)
        self.assertEqual(f01_sandbox._pids_limit_events("F01_PIDS_LIMIT_EVENTS=3\n"), 3)
        with self.assertRaises(f01_sandbox.SandboxError):
            f01_sandbox._pids_limit_events("F01_PIDS_LIMIT_EVENTS=0\n")
        with patch.object(
            f01_sandbox, "_run",
            side_effect=(
                subprocess.CompletedProcess([], 0, "0", ""),
                subprocess.CompletedProcess([], 0, "7", ""),
            ),
        ) as run, patch.object(f01_sandbox.time, "sleep") as sleep:
            self.assertEqual(f01_sandbox._docker_process_count("a" * 64), 7)
        self.assertEqual(run.call_count, 2)
        sleep.assert_called_once_with(0.2)
        with patch.object(
            f01_sandbox, "_run",
            side_effect=[subprocess.CompletedProcess([], 0, "0", "")] * 3,
        ), patch.object(
            f01_sandbox, "_docker_json", return_value={"State": {"Status": "running"}},
        ), patch.object(f01_sandbox.time, "sleep"):
            with self.assertRaisesRegex(
                f01_sandbox.SandboxError,
                "após três leituras: '0'; estado=running",
            ):
                f01_sandbox._docker_process_count("a" * 64)
        for changes in (
            {"uid": 0},
            {"memory_peak_bytes": 0},
            {"memory_peak_bytes": -1},
            {"cpu_usage_usec": 0},
            {"memory_limit_bytes": f01_sandbox.MEMORY_LIMIT_BYTES * 2},
            {"shm_limit_bytes": 64 * 1024 * 1024},
            {"cpu_period_usec": 50_000},
            {"tmpfs_bytes_written_before_rejection": 0},
            {"memory_oom_kill_events": 0},
            {"network_routes": 1},
        ):
            with self.subTest(changes=changes):
                invalid = {**valid, **changes}
                with self.assertRaises(f01_sandbox.SandboxError):
                    f01_sandbox._probe_metrics(
                        f"{f01_sandbox.MARKER}{json.dumps(invalid)}"
                    )
        for invalid in ("[]", json.dumps({**valid, "unexpected": 1})):
            with self.subTest(invalid=invalid):
                with self.assertRaises(f01_sandbox.SandboxError):
                    f01_sandbox._probe_metrics(f"{f01_sandbox.MARKER}{invalid}")

    def test_linux_unconfirmed_identity_never_starts_and_removes_only_created_id(self):
        for created, inspected, name in (
            ("other", "a" * 64, None), ("a" * 12, "a" * 64, None),
            ("a" * 64, "b" * 64, None), ("a" * 64, "a" * 64, "/other"),
        ):
            calls = []

            def fake(command, **kwargs):
                calls.append(command)
                if command[1] == "create":
                    output = created
                    if f01_sandbox.re.fullmatch(r"[0-9a-f]{64}", created):
                        _write_linux_cidfile(command, created)
                elif command[1] == "inspect":
                    create_command = next(c for c in calls if c[1] == "create")
                    generated = create_command[create_command.index("--name") + 1]
                    marker = create_command[create_command.index("--label") + 1].split("=", 1)[1]
                    output = json.dumps([{**_valid_inspect(marker), "Id": inspected,
                                          "Name": name or "/" + generated}])
                elif command[1] == "rm":
                    output = created
                elif command[1] == "container":
                    output = ""
                elif command[1] in ("info", "image"):
                    output = "linux"
                else:
                    self.fail(f"unexpected operation {command[1]}")
                return subprocess.CompletedProcess(command, 0, output, "")

            with self.subTest(created=created, inspected=inspected, name=name), \
                    patch.object(f01_sandbox.shutil, "which", return_value="docker"), \
                    patch.object(f01_sandbox, "_run", side_effect=fake):
                with self.assertRaises(f01_sandbox.SandboxError):
                    f01_sandbox.run_linux()
                self.assertNotIn("start", [c[1] for c in calls])
                removals = [c[3] for c in calls if c[:3] == ["docker", "rm", "--force"]]
                if f01_sandbox.re.fullmatch(r"[0-9a-f]{64}", created):
                    self.assertEqual(removals, [created])
                else:
                    self.assertEqual(removals, [])

    def test_linux_inspection_retry_never_authorizes_start(self):
        identity = "a" * 64
        name = "biolab-f01-" + "b" * 32
        marker = "c" * 32
        for retry, removable in (
            ({**_valid_inspect(marker), "Id": identity, "Name": "/" + name}, True),
            ({**_valid_inspect(marker), "Id": identity, "Name": "/other"}, False),
            (OSError("offline"), False),
        ):
            with self.subTest(removable=removable), patch.object(
                f01_sandbox, "_docker_json", side_effect=[ValueError("invalid JSON"), retry],
            ), patch.object(f01_sandbox, "_remove_linux_probe") as remove:
                with self.assertRaises(f01_sandbox.SandboxError):
                    f01_sandbox._inspect_created_probe(identity, name, marker)
                remove.assert_not_called()

    def test_linux_created_container_is_removed_when_both_inspections_fail(self):
        identity = "a" * 64
        calls = []

        def fake_run(command, **_kwargs):
            calls.append(command)
            if command[:3] == ["docker", "info", "--format"]:
                return subprocess.CompletedProcess(command, 0, "linux", "")
            if command[:3] == ["docker", "image", "inspect"]:
                return subprocess.CompletedProcess(command, 0, "sha256:image", "")
            if command[:2] == ["docker", "create"]:
                _write_linux_cidfile(command, identity)
                return subprocess.CompletedProcess(command, 0, identity, "")
            if command[:2] == ["docker", "inspect"]:
                return subprocess.CompletedProcess(command, 1, "", "daemon temporarily unavailable")
            if command[:3] == ["docker", "rm", "--force"]:
                return subprocess.CompletedProcess(command, 0, identity, "")
            if command[:3] == ["docker", "container", "ls"]:
                return subprocess.CompletedProcess(command, 0, "", "")
            self.fail(f"comando Docker inesperado: {command}")

        with patch.object(f01_sandbox.shutil, "which", return_value="docker"), \
             patch.object(f01_sandbox, "_run", side_effect=fake_run):
            with self.assertRaisesRegex(f01_sandbox.SandboxError, "inspeção falhou"):
                f01_sandbox.run_linux()

        self.assertNotIn("start", [command[1] for command in calls])
        self.assertEqual(
            [command[3] for command in calls if command[:3] == ["docker", "rm", "--force"]],
            [identity],
        )
        self.assertTrue(any(command[:3] == ["docker", "container", "ls"] for command in calls))

    def test_linux_malformed_create_output_is_cleaned_by_cidfile(self):
        identity = "a" * 64
        calls = []

        def fake_run(command, **_kwargs):
            calls.append(command)
            if command[:3] == ["docker", "info", "--format"]:
                return subprocess.CompletedProcess(command, 0, "linux", "")
            if command[:3] == ["docker", "image", "inspect"]:
                return subprocess.CompletedProcess(command, 0, "sha256:image", "")
            if command[:2] == ["docker", "create"]:
                _write_linux_cidfile(command, identity)
                return subprocess.CompletedProcess(command, 0, "truncated", "")
            if command[:3] == ["docker", "rm", "--force"]:
                return subprocess.CompletedProcess(command, 0, identity, "")
            if command[:3] == ["docker", "container", "ls"]:
                return subprocess.CompletedProcess(command, 0, "", "")
            self.fail(f"comando Docker inesperado: {command}")

        with patch.object(f01_sandbox.shutil, "which", return_value="docker"), \
             patch.object(f01_sandbox, "_run", side_effect=fake_run):
            with self.assertRaisesRegex(f01_sandbox.SandboxError, "identidade inválida"):
                f01_sandbox.run_linux()

        self.assertNotIn("start", [command[1] for command in calls])
        self.assertNotIn("inspect", [command[1] for command in calls])
        self.assertEqual(
            [command[3] for command in calls if command[:3] == ["docker", "rm", "--force"]],
            [identity],
        )

    def test_linux_create_timeout_recovers_only_unique_labelled_probe(self):
        identity = "a" * 64
        calls = []

        def fake_run(command, **_kwargs):
            calls.append(command)
            if command[:3] == ["docker", "info", "--format"]:
                return subprocess.CompletedProcess(command, 0, "linux", "")
            if command[:3] == ["docker", "image", "inspect"]:
                return subprocess.CompletedProcess(command, 0, "sha256:image", "")
            if command[:2] == ["docker", "create"]:
                raise subprocess.TimeoutExpired(command, 20)
            if command[:5] == ["docker", "container", "ls", "--all", "--quiet"]:
                filter_value = command[-1]
                if filter_value.startswith("label="):
                    marker = filter_value.rsplit("=", 1)[1]
                    self.assertRegex(marker, r"^[0-9a-f]{32}$")
                    return subprocess.CompletedProcess(command, 0, identity, "")
                self.assertEqual(filter_value, "id=" + identity)
                return subprocess.CompletedProcess(command, 0, "", "")
            if command[:2] == ["docker", "inspect"]:
                create_command = next(item for item in calls if item[:2] == ["docker", "create"])
                name = create_command[create_command.index("--name") + 1]
                marker = create_command[create_command.index("--label") + 1].split("=", 1)[1]
                return subprocess.CompletedProcess(
                    command, 0,
                    json.dumps([{**_valid_inspect(marker), "Id": identity, "Name": "/" + name}]),
                    "",
                )
            if command[:3] == ["docker", "rm", "--force"]:
                return subprocess.CompletedProcess(command, 0, identity, "")
            if command[:3] == ["docker", "container", "ls"]:
                return subprocess.CompletedProcess(command, 0, "", "")
            self.fail(f"comando Docker inesperado: {command}")

        with patch.object(f01_sandbox.shutil, "which", return_value="docker"), \
             patch.object(f01_sandbox, "_run", side_effect=fake_run):
            with self.assertRaises(subprocess.TimeoutExpired):
                f01_sandbox.run_linux()

        self.assertNotIn("start", [command[1] for command in calls])
        self.assertEqual(
            [command[3] for command in calls if command[:3] == ["docker", "rm", "--force"]],
            [identity],
        )

    def test_linux_create_timeout_recovers_cidfile_before_label_lookup(self):
        identity = "a" * 64
        calls = []

        def fake_run(command, **_kwargs):
            calls.append(command)
            if command[:3] == ["docker", "info", "--format"]:
                return subprocess.CompletedProcess(command, 0, "linux", "")
            if command[:3] == ["docker", "image", "inspect"]:
                return subprocess.CompletedProcess(command, 0, "sha256:image", "")
            if command[:2] == ["docker", "create"]:
                _write_linux_cidfile(command, identity)
                raise subprocess.TimeoutExpired(command, 20)
            if command[:3] == ["docker", "rm", "--force"]:
                return subprocess.CompletedProcess(command, 0, identity, "")
            if command[:3] == ["docker", "container", "ls"]:
                self.assertEqual(command[-1], "id=" + identity)
                return subprocess.CompletedProcess(command, 0, "", "")
            self.fail(f"comando Docker inesperado: {command}")

        with patch.object(f01_sandbox.shutil, "which", return_value="docker"), \
             patch.object(f01_sandbox, "_run", side_effect=fake_run):
            with self.assertRaises(subprocess.TimeoutExpired):
                f01_sandbox.run_linux()

        self.assertNotIn("start", [command[1] for command in calls])
        self.assertNotIn("inspect", [command[1] for command in calls])
        self.assertEqual(
            [command[3] for command in calls if command[:3] == ["docker", "rm", "--force"]],
            [identity],
        )

    def test_linux_cleanup_requires_positive_absence(self):
        identity = "a" * 64
        for removed, code, output in (("other", 0, ""), (identity, 1, ""),
                                      (identity, 0, identity), (identity, 0, "unexpected")):
            with self.subTest(removed=removed, code=code, output=output), patch.object(
                f01_sandbox, "_run", side_effect=[
                    subprocess.CompletedProcess([], 0, removed, ""),
                    subprocess.CompletedProcess([], code, output, "unavailable"),
                ],
            ):
                with self.assertRaises(f01_sandbox.SandboxError):
                    f01_sandbox._remove_linux_probe(identity)

    def test_linux_container_is_removed_even_when_start_fails(self):
        def inspected():
            create_command = next(c for c in calls if c[1] == "create")
            name = create_command[create_command.index("--name") + 1]
            marker = create_command[create_command.index("--label") + 1].split("=", 1)[1]
            return json.dumps([
                {**_valid_inspect(marker), "Id": "a" * 64, "Name": "/" + name},
            ])

        calls = []

        def fake_run(command, **_kwargs):
            calls.append(command)
            if command[:3] == ["docker", "info", "--format"]:
                return subprocess.CompletedProcess(command, 0, "linux", "")
            if command[:3] == ["docker", "image", "inspect"]:
                return subprocess.CompletedProcess(command, 0, "sha256:image", "")
            if command[:2] == ["docker", "create"]:
                _write_linux_cidfile(command, "a" * 64)
                return subprocess.CompletedProcess(command, 0, "a" * 64, "")
            if command[:2] == ["docker", "inspect"]:
                if len([item for item in calls if item[:2] == ["docker", "inspect"]]) == 1:
                    return subprocess.CompletedProcess(command, 0, inspected(), "")
                return subprocess.CompletedProcess(command, 1, "", "No such object")
            if command[:3] == ["docker", "start", "a" * 64]:
                return subprocess.CompletedProcess(command, 1, "", "synthetic failure")
            if command[:3] == ["docker", "container", "ls"]:
                self.assertEqual(command[3:], ["--all", "--quiet", "--no-trunc", "--filter", "id=" + "a" * 64])
                return subprocess.CompletedProcess(command, 0, "", "")
            if command[:3] == ["docker", "rm", "--force"]:
                return subprocess.CompletedProcess(command, 0, "a" * 64, "")
            self.fail(f"comando Docker inesperado: {command}")

        with patch.object(f01_sandbox.shutil, "which", return_value="docker"), \
             patch.object(f01_sandbox, "_run", side_effect=fake_run):
            with self.assertRaises(f01_sandbox.SandboxError):
                f01_sandbox.run_linux()
        self.assertEqual(sum(call[:3] == ["docker", "rm", "--force"] for call in calls), 1)

        logs = subprocess.CompletedProcess(
            ["docker", "logs", "a" * 64], 0,
            "F01_LINUX_STAGE=resources\nF01_MEMORY_PROBE=timeout\n", "",
        )
        with patch.object(f01_sandbox, "_run", return_value=logs) as run, \
             patch.object(
                 f01_sandbox, "_docker_json",
                 return_value={"State": {"Status": "exited", "ExitCode": 137}},
             ):
            detail = f01_sandbox._docker_exit_diagnostics("a" * 64, "137")
        run.assert_called_once_with(["docker", "logs", "a" * 64], timeout=5)
        self.assertIn("docker_wait='137'", detail)
        self.assertIn("exit=137", detail)
        self.assertIn("F01_LINUX_STAGE=resources", detail)

        calls.clear()

        def fake_early_exit(command, **_kwargs):
            calls.append(command)
            if command[:3] == ["docker", "info", "--format"]:
                return subprocess.CompletedProcess(command, 0, "linux", "")
            if command[:3] == ["docker", "image", "inspect"]:
                return subprocess.CompletedProcess(command, 0, "sha256:image", "")
            if command[:2] == ["docker", "create"]:
                _write_linux_cidfile(command, "a" * 64)
                return subprocess.CompletedProcess(command, 0, "a" * 64, "")
            if command[:2] == ["docker", "inspect"]:
                inspect_count = sum(item[:2] == ["docker", "inspect"] for item in calls)
                if inspect_count == 1:
                    return subprocess.CompletedProcess(command, 0, inspected(), "")
                if inspect_count == 2:
                    return subprocess.CompletedProcess(
                        command, 0, json.dumps([{"State": {"Status": "exited"}}]), "",
                    )
                return subprocess.CompletedProcess(command, 1, "", "No such object")
            if command[:2] == ["docker", "start"]:
                return subprocess.CompletedProcess(command, 0, "a" * 64, "")
            if command[:3] == ["docker", "exec", "--detach"]:
                return subprocess.CompletedProcess(command, 1, "", "container stopped")
            if command[:2] == ["docker", "logs"]:
                return subprocess.CompletedProcess(command, 0, "F01_LINUX_STAGE=network", "")
            if command[:3] == ["docker", "container", "ls"]:
                self.assertEqual(command[3:], ["--all", "--quiet", "--no-trunc", "--filter", "id=" + "a" * 64])
                return subprocess.CompletedProcess(command, 0, "", "")
            if command[:3] == ["docker", "rm", "--force"]:
                return subprocess.CompletedProcess(command, 0, "a" * 64, "")
            self.fail(f"comando Docker inesperado: {command}")

        with patch.object(f01_sandbox.shutil, "which", return_value="docker"), \
             patch.object(f01_sandbox, "_run", side_effect=fake_early_exit):
            with self.assertRaisesRegex(
                f01_sandbox.SandboxError,
                "terminou antes da prova do limite de processos.*F01_LINUX_STAGE=network",
            ):
                f01_sandbox.run_linux()
        self.assertEqual(sum(call[:3] == ["docker", "rm", "--force"] for call in calls), 1)

    def test_windows_probe_refuses_local_or_non_github_execution(self):
        with patch.object(f01_sandbox.os, "environ", {"GITHUB_ACTIONS": "false"}), \
             patch.object(f01_sandbox.os, "name", "nt"):
            with self.assertRaisesRegex(f01_sandbox.SandboxError, "runner GitHub Actions"):
                f01_sandbox.run_windows()

    def test_windows_import_payload_matches_both_pinned_inventories(self):
        import base64
        import zlib

        from scripts import f01_windows_providers as host

        names, symbols = host.pinned_inputs()
        expected = host.expected_providers(names)
        payload = f01_sandbox._windows_system_imports()
        rows = json.loads(zlib.decompress(base64.b64decode(payload, validate=True)))
        self.assertEqual(rows, [[name, expected[name], symbols[name]] for name in names])
        self.assertEqual(len(rows), 22)
        self.assertEqual(len(set(expected.values())), 10)
        self.assertEqual(sum(map(len, symbols.values())), 447)
        symbols[names[0]].pop()
        with patch.object(host, "pinned_inputs", return_value=(names, symbols)):
            with self.assertRaises(f01_sandbox.SandboxError):
                f01_sandbox._windows_probe_code()

    def test_synthetic_node_refuses_workspace_binary(self):
        with patch.object(f01_sandbox.shutil, "which", return_value=r"C:\project\node.exe"):
            with self.assertRaises(f01_sandbox.SandboxError):
                f01_sandbox._stage_synthetic_node(Path("unused"), "unused")

    def test_windows_probe_code_and_metrics_require_confirmed_limits(self):
        source = f01_sandbox.WINDOWS_CHILD
        compile(source, "<f01-windows-probe>", "exec")
        probe_code = f01_sandbox._windows_probe_code()
        resource_probe = f01_sandbox.WINDOWS_RESOURCE_PROBE.replace(
            "__BLOCKED_SOCKET_ERRORS__",
            repr(f01_sandbox.WINDOWS_NETWORK_BLOCKED_SOCKET_ERRORS),
        )
        compile(resource_probe, "<f01-resource-probe>", "exec")
        self.assertEqual(
            f01_sandbox.WINDOWS_PROBE_CREATION_FLAGS,
            f01_sandbox.CREATE_SUSPENDED
            | f01_sandbox.CREATE_UNICODE_ENVIRONMENT
            | f01_sandbox.CREATE_EXTENDED_STARTUPINFO_PRESENT,
        )
        self.assertNotIn("CREATE_NO_WINDOW", source)
        self.assertNotIn("subprocess.DEVNULL", source)
        self.assertNotIn("powershell_probe", source)
        self.assertIn("stdin=None", source)
        self.assertEqual(f01_sandbox.WINDOWS_NETWORK_BLOCKED_SOCKET_ERRORS, (10013,))
        self.assertIn("NETWORK_BLOCKED_SOCKET_ERRORS = (10013,)", probe_code)
        self.assertNotIn("__SYSTEM_IMPORTS__", probe_code)
        self.assertIn("kernel.LoadLibraryExW(name, None, 0x800)", probe_code)
        self.assertLess(len(subprocess.list2cmdline(["python.exe", "-I", "-S", "-B", "-c", probe_code])), 32000)
        self.assertIn("PROCESS_LIMIT = 32", probe_code)
        self.assertIn("PROCESS_LIMIT_ERROR_CODE = 1816", probe_code)
        self.assertIn("WINDOWS_ACCESS_DENIED_ERROR_CODE = 5", probe_code)
        self.assertNotIn("__PROCESS_LIMIT__", probe_code)
        self.assertNotIn("__PROCESS_LIMIT_ERROR_CODE__", probe_code)
        self.assertIn("len(children) == PROCESS_LIMIT - 1", probe_code)
        self.assertIn("process_limit_error_code == PROCESS_LIMIT_ERROR_CODE", probe_code)
        self.assertLess(
            probe_code.index("process_limit_error_code = 0"),
            probe_code.index("\nwrite_probe_diagnostic()\nmark(\"admin\")"),
        )
        self.assertNotIn("10050", probe_code)
        self.assertNotIn("10051", probe_code)
        self.assertIn("kernel.CreateFileW.argtypes", source)
        self.assertIn("kernel.CreateFileW.restype = ctypes.c_void_p", source)
        self.assertIn("GENERIC_READ = 0x80000000", source)
        self.assertIn("GENERIC_WRITE = 0x40000000", source)
        self.assertIn("OPEN_EXISTING = 3", source)
        self.assertIn("def open_with_access(path, desired_access):", source)
        self.assertIn("return False, ctypes.get_last_error()", source)
        self.assertIn("open_with_access(guard, GENERIC_WRITE)", source)
        self.assertIn("open_with_access(\n    outside_sentinel, GENERIC_READ,", source)
        self.assertIn("open_with_access(\n    outside_sentinel, GENERIC_WRITE,", source)
        self.assertIn('guard.read_bytes() == b"protected"', source)
        self.assertIn(
            "guard_write_error_code == WINDOWS_ACCESS_DENIED_ERROR_CODE",
            source,
        )
        self.assertNotIn('guard.open("r+b")', source)
        self.assertNotIn("outside_sentinel.read_text", source)
        self.assertIn("GetTokenInformation", source)
        self.assertIn("TokenIntegrityLevel", source)
        self.assertIn("TOKEN_MANDATORY_POLICY = 27", source)
        self.assertIn("TOKEN_MANDATORY_POLICY_NO_WRITE_UP = 0x0001", source)
        self.assertIn("SE_GROUP_INTEGRITY_ENABLED = 0x0040", probe_code)
        self.assertIn(
            "SidAndAttributes(low_sid, 0x00000020 | 0x00000040)",
            inspect.getsource(f01_sandbox._create_restricted_low_token),
        )
        self.assertIn("TOKEN_IS_APPCONTAINER = 29", source)
        self.assertIn("TOKEN_INTEGRITY_LEVEL = 25", source)
        self.assertIn("SECURITY_MANDATORY_LOW_RID = 0x1000", source)
        self.assertIn("advapi.IsValidSid", source)
        self.assertIn('python_network_status = "timeout"', source)
        self.assertIn("resource-result.json", resource_probe)
        self.assertIn("socket.create_connection", resource_probe)
        self.assertIn("NETWORK_BLOCKED_SOCKET_ERRORS", resource_probe)
        self.assertIn("import re", probe_code)
        self.assertEqual(probe_code.count("subprocess.run("), 2)
        self.assertIn("subprocess.run(node_command, timeout=8, close_fds=True", probe_code)
        self.assertIn("--disable-wasm-trap-handler", probe_code)
        self.assertNotIn("__NODE_COMMAND__", probe_code)
        self.assertNotIn("subprocess.PIPE", probe_code)
        self.assertIn("stdout=None, stderr=None", probe_code)
        self.assertNotIn("memory_probe_code = None", probe_code)
        self.assertLess(
            source.index("import ctypes.wintypes as wintypes"),
            source.index("IsUserAnAdmin"),
        )
        self.assertLess(
            source.index('(root / "result.json").write_text'),
            source.index('raise SystemExit(43)'),
        )
        self.assertLess(source.index('mark("started")'), source.index('mark("network")'))
        self.assertLess(source.index('mark("admin")'), source.index('mark("memory")'))
        with patch.object(
            f01_sandbox.os, "environ", {"SYSTEMROOT": r"C:\Windows"},
        ), patch.object(f01_sandbox.sys, "executable", r"C:\tools\python.exe"):
            environment = f01_sandbox._windows_probe_environment(
                Path("V:/sandbox"), Path("V:/guard"), Path("C:/runner-temp"),
            )
        self.assertEqual(
            environment["PATH"],
            r"C:\Windows\System32;C:\tools;C:\tools\DLLs",
        )
        self.assertNotIn("V:/sandbox", environment["PATH"])
        self.assertEqual(environment["SYSTEMDRIVE"], "C:")
        self.assertEqual(environment["LOCALAPPDATA"], r"V:\sandbox")
        self.assertEqual(environment["TEMP"], environment["LOCALAPPDATA"])
        self.assertEqual(environment["TMP"], environment["LOCALAPPDATA"])
        self.assertEqual(environment["F01_SANDBOX_DIR"], environment["LOCALAPPDATA"])
        self.assertEqual(environment["F01_SANDBOX_PARENT_DIR"], r"C:\runner-temp")
        self.assertEqual(environment["F01_GUARD_FILE"], r"V:\guard")
        valid = {
            "network_blocked": True,
            "appcontainer_isolated": True,
            "system_references": 22,
            "system_providers": 10,
            "system_symbol_pairs": 447,
            "synthetic_node_x64": "v22.24.0",
            "low_integrity_token_configured": True,
            "no_write_up_policy_configured": True,
            "guard_write_blocked": True,
            "filesystem_escape_read_blocked": True,
            "filesystem_escape_write_blocked": True,
            "admin_privileges_dropped": True,
            "memory_limit_enforced": True,
            "process_limit_enforced": True,
            "processes_started_before_limit": 31,
            "process_limit_error_code": 1816,
            "peak_working_set_bytes": 16 * 1024 * 1024,
            "peak_commit_bytes": 24 * 1024 * 1024,
            "synthetic_disk_bytes": 8 * 1024 * 1024,
            "elapsed_ms": 4_000,
            "cpu_seconds": 1.25,
        }
        self.assertEqual(f01_sandbox._validate_windows_metrics(valid), valid)
        with self.assertRaisesRegex(
            f01_sandbox.SandboxError,
            "fronteiras: network_blocked, memory_limit_enforced",
        ):
            f01_sandbox._validate_windows_metrics(
                {**valid, "network_blocked": False, "memory_limit_enforced": False}
            )
        for invalid in (
            [],
            {**valid, "memory_limit_enforced": False},
            {**valid, "peak_commit_bytes": f01_sandbox.MEMORY_LIMIT_BYTES + 1},
            {**valid, "system_references": 21},
            {**valid, "system_providers": True},
            {**valid, "system_symbol_pairs": 446},
            {**valid, "synthetic_node_x64": True},
            {**valid, "synthetic_node_x64": "v22.24.0x"},
            {key: value for key, value in valid.items() if key != "system_symbol_pairs"},
            {**valid, "processes_started_before_limit": 30},
            {**valid, "process_limit_error_code": 5},
            {**valid, "processes_started_before_limit": f01_sandbox.PROCESS_LIMIT},
            {**valid, "cpu_seconds": float("nan")},
            {**valid, "unexpected": True},
        ):
            with self.subTest(invalid=invalid):
                with self.assertRaises(f01_sandbox.SandboxError):
                    f01_sandbox._validate_windows_metrics(invalid)

        with tempfile.TemporaryDirectory() as temporary:
            metrics_path = Path(temporary) / "result.json"
            metrics_path.write_text(json.dumps(valid), encoding="ascii")
            self.assertEqual(f01_sandbox._read_windows_metrics(metrics_path), valid)
            (metrics_path.parent / "probe-diagnostics.txt").write_text(
                "python_network=timeout;integrity_rid=8192;guard_write=allowed",
                encoding="ascii",
            )
            metrics_path.write_text(
                json.dumps({**valid, "low_integrity_token_configured": False}),
                encoding="ascii",
            )
            with self.assertRaisesRegex(
                f01_sandbox.SandboxError,
                "low_integrity_token_configured.*diagnóstico: python_network=timeout;"
                "integrity_rid=8192;guard_write=allowed",
            ):
                f01_sandbox._read_windows_metrics(metrics_path)
            (metrics_path.parent / "probe-diagnostics.txt").unlink()
            metrics_path.write_text(json.dumps(valid), encoding="ascii")
            metrics_path.write_text(
                " " * (f01_sandbox.WINDOWS_METRICS_MAX_BYTES + 1), encoding="ascii",
            )
            with self.assertRaisesRegex(f01_sandbox.SandboxError, "excede o limite"):
                f01_sandbox._read_windows_metrics(metrics_path)
            self.assertEqual(
                f01_sandbox._read_windows_probe_stage(metrics_path.parent / "missing.txt"),
                "process-startup",
            )
            metrics_path.write_text("memory", encoding="ascii")
            self.assertEqual(f01_sandbox._read_windows_probe_stage(metrics_path), "memory")
            metrics_path.write_text("invalid-stage", encoding="ascii")
            self.assertEqual(
                f01_sandbox._read_windows_probe_stage(metrics_path), "invalid-marker",
            )

    def test_vhdx_cleanup_retries_only_transient_windows_locks(self):
        api = f01_sandbox
        self.assertEqual(api.WINDOWS_SMOKE_VHD_LIMIT_BYTES, f01_artifact_smoke.WINDOWS_VOLUME_LIMIT_BYTES)
        for limit in (api.WINDOWS_VHD_LIMIT_BYTES, api.WINDOWS_SMOKE_VHD_LIMIT_BYTES):
            root = MagicMock()
            target = root / "capacity-probe.bin"
            stream = target.open.return_value.__enter__.return_value
            block = 1024 * 1024
            with patch.object(api, "_windows_volume_space", return_value=(limit, limit)):
                stream.write.side_effect = [block] * (limit // block - 1) + [OSError(28, "full")]
                self.assertEqual(api._exercise_windows_disk_limit(root, limit), (limit, limit - block, limit))
                stream.write.side_effect = [block // 2]
                with self.assertRaisesRegex(api.SandboxError, "parcial"):
                    api._exercise_windows_disk_limit(root, limit)
                self.assertEqual(target.unlink.call_count, 2)
        with tempfile.TemporaryDirectory() as temporary:
            path = Path(temporary) / "workspace.vhdx"
            path.write_bytes(b"synthetic")
            original_unlink = Path.unlink
            locked_once = True

            def unlink_after_transient_lock(target, *, missing_ok=False):
                nonlocal locked_once
                if target == path and locked_once:
                    locked_once = False
                    error = PermissionError("synthetic sharing violation")
                    error.winerror = 32
                    raise error
                return original_unlink(target, missing_ok=missing_ok)

            with patch.object(Path, "unlink", new=unlink_after_transient_lock), \
                 patch.object(f01_sandbox.time, "sleep") as sleep:
                f01_sandbox._remove_vhdx(path)
            self.assertFalse(path.exists())
            sleep.assert_called_once_with(f01_sandbox.WINDOWS_VHDX_UNLOCK_RETRY_SECONDS)

            path.write_bytes(b"synthetic")

            def deny_unlink(target, *, missing_ok=False):
                error = PermissionError("synthetic access denied")
                error.winerror = 5
                raise error

            with patch.object(Path, "unlink", new=deny_unlink), \
                 patch.object(f01_sandbox.time, "sleep") as sleep:
                with self.assertRaisesRegex(f01_sandbox.SandboxError, "VHDX temporário"):
                    f01_sandbox._remove_vhdx(path)
            sleep.assert_not_called()

    def test_vhdx_cleanup_removes_drive_letter_before_detach(self):
        with tempfile.TemporaryDirectory() as temporary:
            directory = Path(temporary)
            volume_root = Path("R:/")
            vhd_path = directory / "workspace.vhdx"
            vhd_path.write_bytes(b"synthetic")
            calls = []
            volume_label = "F01a1b2c3d4e5f67890"

            kernel = Mock()

            def read_volume_identity(
                _path, label_buffer, _label_size, _serial, _component_length,
                _flags, filesystem_buffer, _filesystem_size,
            ):
                label_buffer.value = volume_label.upper()
                filesystem_buffer.value = "ntfs"
                return 1

            kernel.GetVolumeInformationW.side_effect = read_volume_identity
            with patch.object(ctypes, "WinDLL", return_value=kernel, create=True):
                self.assertEqual(
                    f01_sandbox._windows_volume_identity(volume_root),
                    (volume_label.upper(), "ntfs"),
                )
            kernel.GetVolumeInformationW.assert_called_once()

            def record_diskpart(commands, _directory):
                calls.append(("diskpart", commands))

            with patch.object(f01_sandbox, "_diskpart", side_effect=record_diskpart), \
                 patch.object(
                     f01_sandbox,
                     "_dismount_windows_vhdx",
                     side_effect=lambda path: calls.append(("dismount", path)),
                 ), \
                 patch.object(
                     f01_sandbox, "_windows_volume_space",
                     return_value=(f01_sandbox.WINDOWS_VHD_LIMIT_BYTES, 900_000_000),
                 ), patch.object(
                     f01_sandbox, "_windows_volume_identity",
                     return_value=(volume_label.upper(), "ntfs"),
                 ), patch.object(
                     f01_sandbox, "_windows_drive_letter_is_mapped", return_value=False,
                 ):
                f01_sandbox._cleanup_windows_vhdx(
                    volume_root,
                    "R",
                    vhd_path,
                    directory,
                    volume_mounted=True,
                    vhd_attached=True,
                    expected_volume_label=volume_label,
                    expected_volume_total=f01_sandbox.WINDOWS_VHD_LIMIT_BYTES,
                )

            self.assertEqual(
                calls,
                [
                    ("diskpart", ["select volume=R", "remove letter=R"]),
                    ("dismount", vhd_path),
                ],
            )
            self.assertFalse(vhd_path.exists())
            vhd_path.write_bytes(b"synthetic")
            with patch.object(f01_sandbox, "_diskpart") as diskpart, \
                 patch.object(f01_sandbox, "_dismount_windows_vhdx"), \
                 patch.object(
                     f01_sandbox, "_windows_volume_space",
                     return_value=(f01_sandbox.WINDOWS_VHD_LIMIT_BYTES + 1, 0),
                 ), patch.object(
                     f01_sandbox, "_windows_volume_identity",
                     return_value=(volume_label.upper(), "ntfs"),
                 ):
                with self.assertRaisesRegex(f01_sandbox.SandboxError, "volume inesperado"):
                    f01_sandbox._cleanup_windows_vhdx(
                        volume_root, "R", vhd_path, directory,
                        volume_mounted=True, vhd_attached=True,
                        expected_volume_label=volume_label,
                        expected_volume_total=f01_sandbox.WINDOWS_VHD_LIMIT_BYTES,
                    )
            diskpart.assert_not_called()
            self.assertFalse(vhd_path.exists())
            vhd_path.write_bytes(b"synthetic")
            with patch.object(f01_sandbox, "_diskpart") as diskpart, \
                 patch.object(f01_sandbox, "_dismount_windows_vhdx"), \
                 patch.object(
                     f01_sandbox, "_windows_volume_identity",
                     return_value=("F01different-volume", "NTFS"),
                 ):
                with self.assertRaisesRegex(f01_sandbox.SandboxError, "volume inesperado"):
                    f01_sandbox._cleanup_windows_vhdx(
                        volume_root, "R", vhd_path, directory,
                        volume_mounted=True, vhd_attached=True,
                        expected_volume_label=volume_label,
                        expected_volume_total=f01_sandbox.WINDOWS_VHD_LIMIT_BYTES,
                    )
            diskpart.assert_not_called()
            self.assertFalse(vhd_path.exists())

    def test_windows_admin_commands_use_absolute_system_executables(self):
        completed = subprocess.CompletedProcess(
            args=[], returncode=0, stdout="F01_OK\n", stderr="",
        )
        with tempfile.TemporaryDirectory(prefix="biolab-f01-diskpart-test-") as temporary:
            with patch.object(
                f01_sandbox.os, "environ",
                {"SYSTEMROOT": r"C:\Windows", "PSModulePath": r"C:\PowerShell7\Modules"},
            ), patch.object(
                f01_sandbox.subprocess, "run", return_value=completed,
            ) as run:
                output = f01_sandbox._powershell(
                    "Write-Output F01_OK", environment={},
                )
                powershell_command = run.call_args.args[0]
                powershell_environment = run.call_args.kwargs["env"]
                powershell_timeout = run.call_args.kwargs["timeout"]
                f01_sandbox._diskpart(["list disk"], Path(temporary))
                diskpart_command = run.call_args.args[0]
                with patch.object(f01_sandbox.os, "environ", {}):
                    with self.assertRaisesRegex(
                        f01_sandbox.SandboxError, "SYSTEMROOT",
                    ):
                        f01_sandbox._diskpart(["list disk"], Path(temporary))

        self.assertEqual(output, "F01_OK")
        self.assertEqual(
            powershell_command[0],
            r"C:\Windows\System32\WindowsPowerShell\v1.0\powershell.exe",
        )
        self.assertEqual(
            powershell_environment["PSModulePath"],
            r"C:\Windows\System32\WindowsPowerShell\v1.0\Modules",
        )
        self.assertEqual(powershell_timeout, 15)
        self.assertEqual(diskpart_command[0], r"C:\Windows\System32\diskpart.exe")
        self.assertTrue(f01_sandbox.ntpath.isabs(diskpart_command[0]))
        self.assertEqual(diskpart_command[1], "/s")
        self.assertFalse(Path(diskpart_command[2]).exists())

    def test_windows_vhdx_dismount_checks_attachment_before_and_after(self):
        outputs = iter(("F01_VHDX_DETACHED", ""))
        with patch.object(
            f01_sandbox, "_powershell", side_effect=lambda script, **_kwargs: next(outputs),
        ) as powershell:
            f01_sandbox._dismount_windows_vhdx(Path("workspace.vhdx"))
            script = powershell.call_args.args[0]
            self.assertEqual(powershell.call_args.kwargs["timeout"], 60)
            self.assertEqual(script.count("Get-DiskImage -ImagePath"), 2)
            self.assertIn("if ($image.Attached) { Dismount-DiskImage", script)
            with self.assertRaisesRegex(f01_sandbox.SandboxError, "não confirmado"):
                f01_sandbox._dismount_windows_vhdx(Path("workspace.vhdx"))

    def test_windows_appcontainer_access_uses_bounded_admin_scope(self):
        used = (1 << (ord("C") - ord("A"))) | (1 << (ord("Z") - ord("A")))
        self.assertEqual(f01_sandbox._select_windows_drive_letter(used), "Y")
        with self.assertRaisesRegex(f01_sandbox.SandboxError, "máscara"):
            f01_sandbox._select_windows_drive_letter(True)
        with self.assertRaisesRegex(f01_sandbox.SandboxError, "livre"):
            f01_sandbox._select_windows_drive_letter(0xFFFFFFFF)
        self.assertEqual(
            (
                f01_sandbox.WINDOWS_SDDL_TRAVERSE_MASK,
                f01_sandbox.WINDOWS_SDDL_MODIFY_MASK,
                f01_sandbox.WINDOWS_SDDL_READ_EXECUTE_MASK,
            ),
            ("WP", "0x1301bf", "0x1200a9"),
        )
        with patch.object(
            f01_sandbox, "_powershell",
            side_effect=(
                "F01_APPCONTAINER_ACL_OK",
                "F01_GUARD_MEDIUM_SET",
            ),
        ) as powershell, patch.object(
            f01_sandbox, "_windows_mandatory_label_sddl",
            side_effect=("S:AI(ML;OICI;NW;;;LW)", "S:AI(ML;;NW;;;ME)"),
        ) as label_sddl:
            f01_sandbox._prepare_windows_appcontainer_access(
                Path("V:/"), Path("V:/sandbox"), Path("C:/Python"),
                "S-1-15-2-12345",
            )
            f01_sandbox._set_windows_guard_security(
                Path("V:/sandbox/guard.txt"), "S-1-15-2-12345",
            )

        self.assertEqual(len(powershell.call_args_list), 2)
        volume_script, guard_script = (
            call.args[0] for call in powershell.call_args_list
        )
        self.assertIn("$volumePackageGrant = '*{0}:(X)'", volume_script)
        self.assertIn("$volumeUserGrant = '*{0}:(X)'", volume_script)
        self.assertIn("$volumeAce = 'A;;{0};;;{1})'", volume_script)
        self.assertIn("AppContainer volume-root ACL verification failed", volume_script)
        self.assertIn("user volume-root ACL verification failed", volume_script)
        self.assertIn("/setintegritylevel low", volume_script)
        self.assertIn("$rootAce = 'A;OICI;{0};;;{1})'", volume_script)
        self.assertIn("$pythonAce = 'A;OICI;{0};;;{1})'", volume_script)
        self.assertIn("function Test-UserAccess($acl, $rights, $inheritance)", volume_script)
        self.assertIn("$rule.IdentityReference.Value -eq $currentUserSid", volume_script)
        self.assertIn(
            "$rule.AccessControlType -eq [System.Security.AccessControl.AccessControlType]::Allow",
            volume_script,
        )
        self.assertIn(
            "$inheritChildren = [System.Security.AccessControl.InheritanceFlags]::ContainerInherit -bor",
            volume_script,
        )
        self.assertIn(
            "[System.Security.AccessControl.FileSystemRights]::Modify", volume_script,
        )
        self.assertIn(
            "[System.Security.AccessControl.FileSystemRights]::ReadAndExecute",
            volume_script,
        )
        self.assertIn(
            "$icaclsPath = Join-Path $env:SYSTEMROOT 'System32\\icacls.exe'",
            volume_script,
        )
        self.assertIn(
            "& $icaclsPath $env:F01_VOLUME_ROOT /grant $volumePackageGrant $volumeUserGrant",
            volume_script,
        )
        self.assertIn("AppContainer VHDX ACL verification failed", volume_script)
        self.assertIn("user VHDX ACL verification failed", volume_script)
        self.assertIn("AppContainer Python ACL verification failed", volume_script)
        self.assertIn("user Python ACL verification failed", volume_script)
        self.assertIn("/reset /C", volume_script)
        self.assertIn("/inheritance:r /C", volume_script)
        self.assertIn("/grant:r $rootGrant $userRootGrant", volume_script)
        self.assertNotIn("/T", volume_script)
        self.assertIn("$rootAcl.AreAccessRulesProtected", volume_script)
        self.assertIn("F01_SANDBOX_READ_ONLY", volume_script)
        self.assertIn(
            "& $icaclsPath $env:F01_PYTHON_DIR /grant $pythonGrant $userPythonGrant | Out-Null",
            volume_script,
        )
        self.assertIn("$rootAcl = Get-Acl -LiteralPath $env:F01_SANDBOX_DIR", volume_script)
        self.assertIn("$pythonAcl = Get-Acl -LiteralPath $env:F01_PYTHON_DIR", volume_script)
        self.assertIn("/setintegritylevel medium", guard_script)
        self.assertIn("SetAccessRuleProtection($true,$false)", guard_script)
        self.assertIn("$acl.PurgeAccessRules($sid)", guard_script)
        self.assertIn("$systemSid", guard_script)
        self.assertIn("$administratorsSid", guard_script)
        self.assertIn("FileSystemRights]::Read,", guard_script)
        self.assertIn("FileSystemRights]::Modify,", guard_script)
        self.assertIn("$packageWriteVerified", guard_script)
        self.assertIn("GetAccessRules($true,$false", guard_script)
        self.assertIn("$verifiedAcl.AreAccessRulesProtected", guard_script)
        self.assertIn("guard AppContainer read-only ACL verification failed", guard_script)
        for right in (
            "WriteData", "AppendData", "WriteAttributes",
            "WriteExtendedAttributes", "Delete",
        ):
            self.assertIn(f"FileSystemRights]::{right}", guard_script)
        self.assertIn("F01_GUARD_MEDIUM_SET", guard_script)
        self.assertIn(
            "$icaclsPath = Join-Path $env:SYSTEMROOT 'System32\\icacls.exe'",
            guard_script,
        )
        self.assertIn("& $icaclsPath $env:F01_GUARD_FILE /setintegritylevel medium", guard_script)
        self.assertIn("Get-Acl -LiteralPath $env:F01_GUARD_FILE", guard_script)
        self.assertEqual(
            [call.args[0] for call in label_sddl.call_args_list],
            [Path("V:/sandbox"), Path("V:/sandbox/guard.txt")],
        )
        if (
            f01_sandbox.os.name == "nt"
            and f01_sandbox.os.environ.get("F01_TEST_WINDOWS_ACL") == "true"
        ):
            appcontainer_sid = "S-1-15-2-12345"
            with tempfile.TemporaryDirectory(prefix="biolab-f01-guard-acl-") as temporary:
                guard_root = Path(temporary)
                f01_sandbox._powershell(
                    "$ErrorActionPreference='Stop'; "
                    "$icaclsPath = Join-Path $env:SYSTEMROOT 'System32\\icacls.exe'; "
                    "& $icaclsPath $env:F01_TEST_ROOT "
                    "/grant '*S-1-15-2-12345:(OI)(CI)M' /Q | Out-Null; "
                    "if ($LASTEXITCODE -ne 0) { throw 'grant failed' }",
                    environment={"F01_TEST_ROOT": str(guard_root)},
                    timeout=f01_sandbox.WINDOWS_ADMIN_OPERATION_TIMEOUT_SECONDS,
                )
                guard = guard_root / "guard.txt"
                guard.write_bytes(b"protected")
                f01_sandbox._set_windows_guard_security(guard, appcontainer_sid)
                acl_result = f01_sandbox._powershell(
                    "$ErrorActionPreference='Stop'; "
                    "$acl=Get-Acl -LiteralPath $env:F01_GUARD_FILE; "
                    "$sid=New-Object System.Security.Principal.SecurityIdentifier($env:F01_APP_CONTAINER_SID); "
                    "$rules=$acl.GetAccessRules($true,$false,[System.Security.Principal.SecurityIdentifier]); "
                    "$write=[System.Security.AccessControl.FileSystemRights]::WriteData -bor "
                    "[System.Security.AccessControl.FileSystemRights]::AppendData -bor "
                    "[System.Security.AccessControl.FileSystemRights]::WriteAttributes -bor "
                    "[System.Security.AccessControl.FileSystemRights]::WriteExtendedAttributes -bor "
                    "[System.Security.AccessControl.FileSystemRights]::Delete; "
                    "$package=@($rules | Where-Object { $_.IdentityReference.Value -eq $sid.Value }); "
                    "$read=@($package | Where-Object { "
                    "$_.AccessControlType -eq [System.Security.AccessControl.AccessControlType]::Allow -and "
                    "(($_.FileSystemRights -band [System.Security.AccessControl.FileSystemRights]::Read) -eq "
                    "[System.Security.AccessControl.FileSystemRights]::Read) }); "
                    "$writeAllow=@($package | Where-Object { "
                    "$_.AccessControlType -eq [System.Security.AccessControl.AccessControlType]::Allow -and "
                    "($_.FileSystemRights -band $write) -ne 0 }); "
                    "if (!$acl.AreAccessRulesProtected -or !$read -or $writeAllow) { "
                    "throw 'effective guard ACL mismatch' }; "
                    "Write-Output 'F01_GUARD_READ_ONLY_ACL_OK'",
                    environment={
                        "F01_GUARD_FILE": str(guard),
                        "F01_APP_CONTAINER_SID": appcontainer_sid,
                    },
                    timeout=f01_sandbox.WINDOWS_ADMIN_OPERATION_TIMEOUT_SECONDS,
                )
                self.assertEqual(acl_result, "F01_GUARD_READ_ONLY_ACL_OK")
                self.assertEqual(guard.read_bytes(), b"protected")
            with tempfile.TemporaryDirectory(prefix="biolab-f01-inherited-acl-") as temporary:
                volume_root = Path(temporary) / "volume"
                volume_root.mkdir()
                sandbox_root = volume_root / "sandbox"
                sandbox_root.mkdir()
                python_root = volume_root / "python"
                python_file = python_root / "Lib" / "probe.py"
                python_file.parent.mkdir(parents=True)
                python_file.write_bytes(b"pass\n")

                f01_sandbox._prepare_windows_appcontainer_access(
                    volume_root,
                    sandbox_root,
                    python_root,
                    appcontainer_sid,
                    read_only_sandbox=True,
                )
                inherited_acl_result = f01_sandbox._powershell(
                    "$ErrorActionPreference='Stop'; "
                    "$sid='S-1-15-2-12345'; "
                    "$pythonAcl=Get-Acl -LiteralPath $env:F01_TEST_PYTHON_FILE; "
                    "$pythonRules=$pythonAcl.GetAccessRules($true,$true,"
                    "[System.Security.Principal.SecurityIdentifier]); "
                    "$pythonPackage=@($pythonRules | Where-Object { "
                    "$_.IdentityReference.Value -eq $sid -and $_.IsInherited -and "
                    "$_.AccessControlType -eq [System.Security.AccessControl.AccessControlType]::Allow }); "
                    "$read=[System.Security.AccessControl.FileSystemRights]::ReadAndExecute; "
                    "$write=[System.Security.AccessControl.FileSystemRights]::WriteData -bor "
                    "[System.Security.AccessControl.FileSystemRights]::AppendData -bor "
                    "[System.Security.AccessControl.FileSystemRights]::WriteAttributes -bor "
                    "[System.Security.AccessControl.FileSystemRights]::WriteExtendedAttributes -bor "
                    "[System.Security.AccessControl.FileSystemRights]::Delete; "
                    "$pythonReadOnly=@($pythonPackage | Where-Object { "
                    "($_.FileSystemRights -band $read) -eq $read -and "
                    "($_.FileSystemRights -band $write) -eq 0 }); "
                    "$sandboxAcl=Get-Acl -LiteralPath $env:F01_TEST_SANDBOX; "
                    "$sandboxRules=$sandboxAcl.GetAccessRules($true,$true,"
                    "[System.Security.Principal.SecurityIdentifier]); "
                    "$sandboxPackage=@($sandboxRules | Where-Object { "
                    "$_.IdentityReference.Value -eq $sid -and "
                    "$_.AccessControlType -eq [System.Security.AccessControl.AccessControlType]::Allow }); "
                    "$sandboxReadOnly=@($sandboxPackage | Where-Object { "
                    "($_.FileSystemRights -band $read) -eq $read -and "
                    "($_.FileSystemRights -band $write) -eq 0 }); "
                    "if (!$pythonReadOnly -or !$sandboxAcl.AreAccessRulesProtected -or !$sandboxReadOnly) { "
                    "throw 'inherited Python or read-only sandbox ACL mismatch' }; "
                    "Write-Output 'F01_INHERITED_PYTHON_ACL_OK'",
                    environment={
                        "F01_TEST_PYTHON_FILE": str(python_file),
                        "F01_TEST_SANDBOX": str(sandbox_root),
                    },
                    timeout=f01_sandbox.WINDOWS_ADMIN_OPERATION_TIMEOUT_SECONDS,
                )
                self.assertEqual(
                    inherited_acl_result,
                    "F01_INHERITED_PYTHON_ACL_OK",
                )
        with patch.object(
            f01_sandbox, "_powershell", return_value="F01_GUARD_MEDIUM_SET",
        ), patch.object(
            f01_sandbox, "_windows_mandatory_label_sddl",
            return_value="S:PAI(ML;;NW;;;ME)",
        ):
            f01_sandbox._set_windows_guard_security(
                Path("V:/sandbox/guard.txt"), "S-1-15-2-12345",
            )
        for call, expected_environment in zip(
            powershell.call_args_list,
            (
                {
                    "F01_VOLUME_ROOT": str(Path("V:/")),
                    "F01_SANDBOX_DIR": str(Path("V:/sandbox")),
                    "F01_PYTHON_DIR": str(Path("C:/Python")),
                    "F01_APP_CONTAINER_SID": "S-1-15-2-12345",
                    "F01_SDDL_TRAVERSE_MASK": f01_sandbox.WINDOWS_SDDL_TRAVERSE_MASK,
                    "F01_SDDL_MODIFY_MASK": f01_sandbox.WINDOWS_SDDL_MODIFY_MASK,
                    "F01_SDDL_READ_EXECUTE_MASK": f01_sandbox.WINDOWS_SDDL_READ_EXECUTE_MASK,
                    "F01_SANDBOX_READ_ONLY": "false",
                },
                {
                    "F01_GUARD_FILE": str(Path("V:/sandbox/guard.txt")),
                    "F01_APP_CONTAINER_SID": "S-1-15-2-12345",
                },
            ),
            strict=True,
        ):
            self.assertEqual(
                call.kwargs["environment"], expected_environment,
            )
        self.assertEqual(
            powershell.call_args_list[0].kwargs["timeout"],
            f01_sandbox.WINDOWS_ADMIN_OPERATION_TIMEOUT_SECONDS,
        )
        self.assertEqual(
            powershell.call_args_list[1].kwargs["timeout"],
            f01_sandbox.WINDOWS_ADMIN_OPERATION_TIMEOUT_SECONDS,
        )
        with patch.object(
            f01_sandbox, "_powershell", return_value="F01_GUARD_MEDIUM_SET",
        ), patch.object(
            f01_sandbox, "_windows_mandatory_label_sddl",
            return_value="S:AI(ML;;NW;;;ME)(ML;;NW;;;LW)",
        ):
            with self.assertRaisesRegex(
                f01_sandbox.SandboxError,
                "integridade média da guarda não foi confirmada.*"
                r"SDDL observado: 'S:AI\(ML;;NW;;;ME\)\(ML;;NW;;;LW\)'",
            ):
                f01_sandbox._set_windows_guard_security(
                    Path("V:/sandbox/guard.txt"), "S-1-15-2-12345",
                )
        run_windows_source = inspect.getsource(f01_sandbox.run_windows)
        self.assertIn('"assign letter={drive_letter}"', run_windows_source)
        self.assertLess(
            run_windows_source.index("_windows_volume_identity(volume_root)"),
            run_windows_source.index("root.mkdir()"),
        )
        self.assertIn("actual_label.casefold()", run_windows_source)
        self.assertIn("for handle_name, handle in", run_windows_source)
        self.assertNotIn("for label, handle in", run_windows_source)
        self.assertLess(
            run_windows_source.index("volume_mounted = True"),
            run_windows_source.index("_prepare_windows_appcontainer_access"),
        )

    def test_windows_job_is_empty_before_cleanup_continues(self):
        active_counts = iter((2, 1, 0))
        job = 123
        kernel = Mock()
        kernel.TerminateJobObject.return_value = 1
        with patch.object(
            f01_sandbox,
            "_windows_job_active_processes",
            side_effect=lambda _job, _kernel: next(active_counts),
        ), patch.object(f01_sandbox.time, "sleep") as sleep:
            self.assertTrue(f01_sandbox._wait_for_empty_windows_job(job, kernel))
        kernel.TerminateJobObject.assert_called_once_with(job, 1)
        sleep.assert_called_once_with(0.05)


if __name__ == "__main__":
    unittest.main()
