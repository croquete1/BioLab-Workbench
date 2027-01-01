"""Prova fixa da F02. O runner dos testes nunca recebe os limites do trabalhador."""
import os
from pathlib import Path
import struct
import subprocess
import sys
import tempfile
import time
import unittest
from unittest.mock import patch

from tests.fixtures import echo_limits as limits, echo_probe as probe

DIRECTORY = Path(probe.__file__).resolve().parent
DESCRIPTOR = DIRECTORY / "adapter-bounded-v1.tsv"
FRAME = (b"contract\t1\nrequest_id\t17\nadapter_id\tfixture-adapter\nadapter_version\t1.2.3\n"
         b"operation\tfixture-echo\npayload_bytes\t3\n---\n\x00\xff\n")


class EchoProbeTests(unittest.TestCase):
    def test_double_loss_requires_original_owner_exit_and_empty_job(self):
        from unittest.mock import MagicMock
        from tests.fixtures import delivery_tree
        from tests.fixtures.delivery_tree import WindowsTree, WITNESS_LOST

        view = MagicMock()
        view.exit_code.side_effect = {11: 1, 12: 0, 13: 0, 14: 0}.__getitem__
        tree = WindowsTree(view, 11, 12, (13, 14), Path("profile"), 5)
        with patch("tests.fixtures.echo_profile._require_removed") as removed:
            owner = MagicMock(pid=10)
            owner.poll.return_value = 1
            view.passive_counts.return_value = (5, 0)
            tree.finish(10, WITNESS_LOST, killed=owner)
            removed.assert_called_once_with(tree.profile)
            for pid, status, active in [(9, 1, 0), (10, None, 0), (10, 0, 0), (10, 1, 1)]:
                owner.pid = pid
                owner.poll.return_value = status
                view.passive_counts.return_value = (5, active)
                with self.subTest(pid=pid, status=status, active=active), \
                        patch.object(delivery_tree.time, "monotonic", side_effect=[0, 2]), \
                        self.assertRaises(limits.ObservationError):
                    tree.finish(10, WITNESS_LOST, killed=owner)

            from scripts import verify_local_delivery as delivery

            owner.pid, owner.poll.return_value = 10, 1
            for total, active in ((5, 1), (12, 4), (4294967295, 4294967295)):
                view.passive_counts.reset_mock()
                view.passive_counts.return_value = (total, active)
                with self.subTest(total=total, active=active), \
                        patch.object(delivery_tree.time, "monotonic", side_effect=[0, 2]):
                    try:
                        tree.finish(10, WITNESS_LOST, killed=owner)
                    except limits.ObservationError as error:
                        message = delivery._diagnostic(error)
                    else:
                        self.fail("Job não vazio aceite")
                    self.assertIn(f"active:{active} total:{total} expected:0", message)
                    self.assertLessEqual(len(message), 192)
                    self.assertRegex(message, r"^F02-DIAG [a-zA-Z0-9 _:-]+\n\Z")
                    view.passive_counts.assert_called_once_with()

            # Todos os handles originais já confirmaram a saída. A contagem
            # deve estabilizar em zero, sem novas associações.
            view.passive_counts.reset_mock()
            view.passive_counts.side_effect = [(5, 1), (5, 0)]
            with patch.object(delivery_tree.time, "monotonic", side_effect=[0, 0, 0.01, 0.02, 0.02]), \
                    patch.object(delivery_tree.time, "sleep"):
                tree.finish(10, WITNESS_LOST, killed=owner)
            self.assertEqual(view.passive_counts.call_count, 2)
            for counts, ticks in (
                ([(5, 1), (6, 0)], [0, 0.1, 0.2]),
                ([(5, 1), (5, 2)], [0, 0.1, 0.2]),
                ([(5, 1), (5, 1)], [0, 0.1, 2]),
                ([(5, 1), (5, 0)], [0, 0.1, 2]),
                ([(6, 0)], [0, 0.1]),
                ([(5, 6)], [0, 0.1]),
            ):
                view.passive_counts.side_effect = counts
                with self.subTest(counts=counts, ticks=ticks), \
                        patch.object(delivery_tree.time, "monotonic", side_effect=ticks), \
                        patch.object(delivery_tree.time, "sleep"), self.assertRaises(limits.ObservationError):
                    tree.finish(10, WITNESS_LOST, killed=owner)

        # WITNESS na VM Windows: os quatro processos já saíram, mas o
        # contador exterior ainda inclui um segundo membro na primeira leitura.
        tree = WindowsTree(view, 11, 12, (13, 14), Path("profile"), 9)
        with patch("tests.fixtures.echo_profile._require_removed"), patch.object(delivery_tree.time, "sleep"):
            for counts, ids, times, valid in (
                ([(9, 2), (9, 1)], {10}, [0, 0.1, 0.2], True),
                ([(9, 1)], {10}, [0, 0.1], True),
                ([(9, 2), (10, 1)], {10}, [0, 0.1, 0.2], False),
                ([(9, 2), (9, 3)], {10}, [0, 0.1, 0.2], False),
                ([(9, 0)], {10}, [0, 0.1], False),
                ([(9, 1)], {11}, [0, 0.1], False),
                ([(9, 2), (9, 1)], {10}, [0, 0.1, 2], False),
                ([(9, 2)], {10}, [0, 2], False),
            ):
                view.passive_counts.side_effect = counts
                view.active_ids.return_value = ids
                with self.subTest(counts=counts, ids=ids, times=times), patch.object(
                        delivery_tree.time, "monotonic", side_effect=times):
                    if valid:
                        tree.finish(10, WITNESS_LOST)
                    else:
                        with self.assertRaises(limits.ObservationError):
                            tree.finish(10, WITNESS_LOST)

        captured = MagicMock()
        captured.active_ids.return_value = {10, 11, 12, 13, 14}
        captured.witness.side_effect = lambda stack, pid: pid
        from types import SimpleNamespace
        windows = SimpleNamespace(observe_container=lambda handle: Path("profile") if handle == 12 else None)
        with patch.dict(sys.modules, {"tests.fixtures.echo_windows": windows}):
            captured.passive_counts.side_effect = [(5, 5), (5, 5)]
            self.assertEqual(WindowsTree.capture(captured, 10, 11, MagicMock()).total, 5)
            captured.passive_counts.side_effect = [(5, 5), (6, 5)]
            with self.assertRaises(limits.ObservationError):
                WindowsTree.capture(captured, 10, 11, MagicMock())

        # Na reabertura, os únicos dois membros esperados são o dono e
        # a sonda fixa. O contador tem de chegar a zero antes de prosseguir.
        from contextlib import contextmanager
        from scripts import verify_local_delivery as delivery
        for changed in (False, True):
            with self.subTest(changed=changed):
                process = MagicMock(returncode=delivery.REFUSED if changed else 0)
                process.poll.return_value = process.returncode
                process.communicate.return_value = (b"" if changed else b"REVIEWED", b"")
                job = MagicMock()
                job.passive_counts.side_effect = [(2, 1), (2, 0), (2, 0)]
                reopening = delivery_tree.GuardedOwner(process, job)
                site = MagicMock(folder=Path("folder"), storage=Path("storage"))
                @contextmanager
                def observe_reopening(*_):
                    yield reopening
                    reopening.empty()
                with patch.object(delivery, "observe", side_effect=observe_reopening), \
                        patch.object(delivery_tree.time, "monotonic", side_effect=[0, 0.1, 0.2]), \
                        patch.object(delivery_tree.time, "sleep"):
                    delivery._open(Path("binary"), site, b"pair", changed=changed)
                self.assertEqual(job.passive_counts.call_count, 3)
                for counts, ticks in (
                    ([(2, 1), (3, 0)], [0, 0.1, 0.2]),
                    ([(2, 1), (2, 2)], [0, 0.1, 0.2]),
                    ([(2, 1), (2, 1)], [0, 0.1, 2]),
                    ([(2, 1), (2, 0)], [0, 0.1, 2]),
                    ([(3, 0)], [0, 0.1]),
                    ([(1, 0)], [0, 0.1]),
                ):
                    job.passive_counts.side_effect = counts
                    with self.subTest(counts=counts), \
                            patch.object(delivery, "observe", side_effect=observe_reopening), \
                            patch.object(delivery_tree.time, "monotonic", side_effect=ticks), \
                            patch.object(delivery_tree.time, "sleep"), self.assertRaises(limits.ObservationError):
                        delivery._open(Path("binary"), site, b"pair", changed=changed)
                job.passive_counts.reset_mock()
                process.communicate.return_value = (b"incorrect", b"")
                with patch.object(delivery, "observe", side_effect=observe_reopening), \
                        self.assertRaises(limits.ObservationError):
                    delivery._open(Path("binary"), site, b"pair", changed=changed)
                job.passive_counts.assert_not_called()

    def test_profile_owner_failure_never_receives_release_before_readiness(self):
        from unittest.mock import MagicMock
        from tests.fixtures import echo_profile as profile

        for nonce, status in [(b"", 24), (b"x", None), (b"x" * profile.NONCE_BYTES, 24)]:
            owner = MagicMock()
            owner.poll.return_value = status
            owner.wait.return_value = 24
            owner.stdin.write.side_effect = [1, BrokenPipeError()]
            with self.subTest(length=len(nonce)), patch.object(profile.subprocess, "Popen") as start, \
                    patch.object(profile, "_receive", return_value=nonce), patch.object(profile, "observe") as observe:
                start.return_value.__enter__.return_value = owner
                with self.assertRaises(limits.ObservationError):
                    with profile.disposable():
                        self.fail("perfil sem confirmação")
                observe.assert_not_called()
                owner.stdin.write.assert_called_once_with(b"P")
                owner.stdin.close.assert_called_once()
                owner.wait.assert_called_once_with(timeout=8)

    def test_profile_release_failure_still_closes_and_waits(self):
        from unittest.mock import MagicMock
        from tests.fixtures import echo_profile as profile

        for result in (0, None, BrokenPipeError()):
            owner = MagicMock()
            owner.stdin.write.side_effect = [result]
            owner.wait.return_value = 0
            with self.subTest(result=result), patch.object(profile, "_receive") as read:
                with self.assertRaises((BrokenPipeError, limits.ObservationError)):
                    profile._finish_owner(owner, True)
                owner.stdin.close.assert_called_once()
                owner.wait.assert_called_once_with(timeout=8)
                read.assert_not_called()

    def test_profile_release_requires_receipt_and_physical_removal(self):
        from contextlib import nullcontext
        from unittest.mock import MagicMock, call
        from tests.fixtures import echo_profile as profile

        for receipt in (profile.REMOVED, b"", b"DD"):
            owner = MagicMock()
            owner.poll.return_value = None
            owner.wait.return_value = 0
            owner.stdin.write.return_value = 1
            folder = Path("profile/AC")
            with self.subTest(receipt=receipt), patch.object(profile.subprocess, "Popen") as start, \
                    patch.object(profile, "_receive", side_effect=[b"x" * profile.NONCE_BYTES, receipt]), \
                    patch.object(profile, "observe", return_value=nullcontext((1, folder))), \
                    patch.object(profile, "_require_removed") as removed:
                start.return_value.__enter__.return_value = owner
                expected = nullcontext() if receipt == profile.REMOVED else self.assertRaises(limits.ObservationError)
                with expected, profile.disposable():
                    pass
                self.assertEqual(owner.stdin.write.call_args_list, [call(b"P"), call(profile.END)])
                owner.wait.assert_called_once_with(timeout=8)
                removed.assert_called_once_with(folder.parent)

    def test_delivery_diagnostic_identifies_stage_without_external_text(self):
        from scripts import verify_local_delivery as delivery

        steps = ("create", "submit", "reserve", "launch", "issue", "input", "handshake", "notify")
        causes = ("quota", "publication", "queue", "disk_full", "storage", "allocation")
        for code, cause in enumerate(causes, 71):
            self.assertEqual(delivery._owner_status(code), f" owner:{code} stage:reserve_{cause}")
        self.assertEqual(delivery._owner_status(77), " owner:77")
        for code, stage in enumerate(steps, 41):
            self.assertEqual(delivery._owner_status(code), f" owner:{code} stage:{stage}")
        from unittest.mock import MagicMock
        from tests.fixtures import echo_loss

        for winerror, code in ((39, 51), (112, 51), (5, 52), (32, 53), (33, 53), (999, 59)):
            failure = OSError("PRIVATE")
            failure.winerror = winerror
            self.assertEqual(echo_loss._failure_code(failure), code)
        self.assertEqual(echo_loss._failure_code(subprocess.TimeoutExpired("PRIVATE", 1)), 54)
        child = MagicMock()
        with (patch.object(echo_loss.sys, "platform", "win32"),
              patch.object(limits, "remaining", return_value=1),
              patch.object(limits, "take_control", side_effect=limits.ObservationError("PRIVATE"))):
            for code in range(51, 64):
                child.wait.return_value = code
                with self.assertRaises(echo_loss.StartupRefusal) as caught:
                    echo_loss._initial_notice(child, "deliver-integrated", 1)
                with patch.object(echo_loss, "_observe", side_effect=caught.exception):
                    self.assertEqual(echo_loss.guarded(FRAME, 1, integrated=True), (code, b""))
                self.assertIn("stage:", delivery._owner_status(code))
            for code in (0, 24, 50, 64):
                child.wait.return_value = code
                with self.assertRaisesRegex(limits.ObservationError, "PRIVATE"):
                    echo_loss._initial_notice(child, "deliver-integrated", 1)
            child.wait.reset_mock()
            with self.assertRaises(limits.ObservationError):
                echo_loss._initial_notice(child, "deliver-shared", 1)
            child.wait.assert_not_called()
        if sys.platform == "win32":
            # Sem o Job original, recusar no volume antes de reservar espaço.
            frame = FRAME.replace(b"payload_bytes\t3\n---\n\x00\xff\n",
                                  b"payload_bytes\t65536\n---\n" + bytes(range(256)) * 256)
            with tempfile.TemporaryDirectory() as folder:
                result = subprocess.run(
                    [sys.executable, "-I", "-S", "-B", probe.__file__, "deliver-integrated"],
                    input=len(frame).to_bytes(4, "big") + frame, cwd=folder,
                    env={key: os.environ[key] for key in ("WINDIR", "SystemRoot")},
                    capture_output=True, timeout=15,
                )
                self.assertEqual((result.returncode, result.stdout, result.stderr), (55, b"", b""))
                self.assertEqual(os.listdir(folder), [])
        for code in (-1, 0, 24, 30, 40, 49):
            self.assertEqual(delivery._owner_status(code), f" owner:{code}")

        denied = PermissionError("PRIVATE")
        denied.winerror = 5
        for error, kind in [(PermissionError("PRIVATE"), "io"),
                            (denied, "io win32:5"),
                            (delivery.SpaceMismatch(0, 36864), "ntfs expected:0 free:36864"),
                            (subprocess.TimeoutExpired("PRIVATE", 1), "timeout"),
                            (limits.ObservationError("PRIVATE"), "check")]:
            with self.subTest(kind=kind), patch.object(delivery, "_json", side_effect=error):
                try:
                    delivery._check_report(b"PRIVATE", False)
                except type(error) as failure:
                    message = delivery._diagnostic(failure)
                else:
                    self.fail("falha simulada não observada")
                self.assertRegex(message, rf"^F02-DIAG setup {kind} verify_local_delivery:[0-9]+\n\Z")
                self.assertLessEqual(len(message), 192)

    def invoke(self, mode, frame=FRAME):
        with tempfile.TemporaryDirectory() as root:
            env = {key: os.environ[key] for key in ("WINDIR", "SystemRoot") if key in os.environ}
            result = subprocess.run(
                [sys.executable, "-I", "-S", "-B", str(DIRECTORY / "echo_probe.py"), mode],
                env=env, input=frame, capture_output=True, cwd=root, timeout=25,
            )
            self.assertEqual(list(Path(root).iterdir()), [])
            self.assertEqual(result.stderr, b"")
            return result.returncode, result.stdout

    def test_delivery_publishes_only_after_final_checks(self):
        from contextlib import contextmanager, nullcontext
        from io import StringIO
        from types import SimpleNamespace
        from scripts import verify_local_delivery as delivery

        flags = SimpleNamespace(isolated=True, no_site=True)
        for mode, platform, quota in (("--prove-ntfs", "win32", "NTFS"),
                                      ("--prove-tmpfs", "linux", "tmpfs"),
                                      ("", "win32", "aplicação-Windows")):
            for failure in ("descriptor", "case", "cleanup", "final", None):
                if mode == "--prove-tmpfs" and failure == "cleanup":
                    continue
                args = [mode, "X"] if mode == "--prove-ntfs" else ([mode] if mode else [])
                runtime = SimpleNamespace(flags=flags, dont_write_bytecode=True, platform=platform,
                                          argv=["verify", *args], stdout=StringIO())
                seen = []

                @contextmanager
                def resource(*args):
                    seen.append("enter")
                    yield object()
                    if failure == "cleanup":
                        raise OSError("cleanup")

                def verify(binaries, site, case, *, release):
                    seen.append(case)
                    if failure == "case" and case == delivery.Case.CANCEL:
                        raise limits.ObservationError("cancel")

                def descriptor():
                    if failure == "descriptor" or (failure == "final" and delivery.Case.BOTH in seen):
                        raise limits.ObservationError("descriptor")

                target = nullcontext if mode else resource
                with (self.subTest(mode=mode, failure=failure),
                      patch.object(delivery, "ROOT", Path.cwd().resolve()),
                      patch.object(delivery, "sys", runtime),
                      patch.object(delivery, "prepared", resource),
                      patch.object(delivery, "integration_target", target),
                      patch.object(delivery.guard, "_linux_start"),
                      patch.object(delivery, "require_descriptor", descriptor),
                      patch.object(delivery, "build_producers", return_value={}),
                      patch.object(delivery, "area", return_value=nullcontext()),
                      patch.object(delivery, "_verify", verify)):
                    if failure:
                        try:
                            delivery.main()
                        except (limits.ObservationError, OSError) as error:
                            stage = {"descriptor": "setup", "case": "CANCEL",
                                     "cleanup": "cleanup", "final": "descriptor"}[failure]
                            self.assertTrue(delivery._diagnostic(error).startswith(f"F02-DIAG {stage} "))
                        else:
                            self.fail("falha simulada sem recusa")
                        self.assertEqual(runtime.stdout.getvalue(), "")
                        if failure == "descriptor":
                            self.assertEqual(seen, [])
                    else:
                        self.assertEqual(delivery.main(), 0)
                        rows = runtime.stdout.getvalue().splitlines()
                        self.assertEqual(len(rows), 8)
                        for case, row in zip(delivery.Case, rows, strict=True):
                            self.assertIn(f"{case.value} {quota}=2097152 ", row)

    def test_capture_pipes_bound_both_channels_without_a_disk_handle(self):
        from scripts import capture_delivery_evidence as capture

        for out, err, accepted in ((2048, 4096, True), (2049, 0, False), (1, 4097, False)):
            code = ("import os,stat,sys\n"
                    "assert all(stat.S_ISFIFO(os.fstat(i).st_mode) for i in (1,2))\n"
                    f"sys.stdout.buffer.write(b'x'*{out})\n"
                    f"sys.stderr.buffer.write(b'y'*{err})\n")
            command = [sys.executable, "-I", "-S", "-B", "-c", code]
            saved = {}
            with self.subTest(out=out, err=err):
                if accepted:
                    self.assertEqual(capture._collect(command, saved.__setitem__), 0)
                    self.assertEqual(saved, {"stdout": b"x" * out, "stderr": b"y" * err,
                                             "exit": b"0\n"})
                else:
                    with self.assertRaises(ValueError):
                        capture._collect(command, saved.__setitem__)
                    self.assertNotIn("exit", saved)
                    self.assertNotIn("stdout" if out > 2048 else "stderr", saved)

    def test_capture_standard_pair_preserves_streams_and_refuses_reuse(self):
        from scripts import capture_delivery_evidence as capture, check_delivery_evidence as evidence

        sha = "ab" * 20
        with tempfile.TemporaryDirectory() as parent:
            root = Path(parent).resolve()
            target = root / "build"
            target.mkdir()
            for platform, quota, process in (("win32", "aplicação-Windows", "Job=0"),
                                             ("linux", "reservas", "waitpid=ECHILD")):
                data = "".join(f"F02 integração {case} {quota}=2097152 {process} reabertura=ok\n"
                               for case in evidence.CASES).encode()

                def run(command, **options):
                    self.assertEqual(command[1:-1], ["-I", "-S", "-B", "-X", "utf8", "-W", "error"])
                    self.assertEqual(Path(command[-1]), capture.ROOT / "scripts" / "verify_local_delivery.py")
                    self.assertEqual(options["timeout"], 300)
                    options["stdout"].write(data)
                    return subprocess.CompletedProcess(command, 0)

                folder = root / platform
                with (patch.dict(os.environ, {"CARGO_TARGET_DIR": str(target)}, clear=True),
                      patch.object(capture, "PLATFORM", platform),
                      patch.object(capture, "_checkout") as check,
                      patch.object(capture.subprocess, "run", side_effect=run) as launch):
                    self.assertEqual(capture.capture(sha, folder), 0)
                    self.assertEqual(check.call_count, 2)
                    with self.assertRaises(FileExistsError):
                        capture.capture(sha, folder)
                    with self.assertRaises(ValueError):
                        capture.capture(sha, target / "nested")
                    self.assertEqual(launch.call_count, 1)
                    self.assertEqual((folder / "stdout").read_bytes(), data)
            report = evidence.check("standard", sha, root / "win32", root / "linux")
            self.assertFalse(report["origin_verified"])
            with self.assertRaises(ValueError):
                evidence.check("physical", sha, root / "win32", root / "linux")

    def test_capture_failure_never_commits_partial_evidence(self):
        from scripts import capture_delivery_evidence as capture

        for stage in ("start", "timeout", "exit", "changed", "truncated", "diagnostic"):
            with self.subTest(stage=stage), tempfile.TemporaryDirectory() as parent:
                root = Path(parent).resolve()
                target = root / "build"
                target.mkdir()
                folder = root / "result"
                checks = [ValueError() if stage == "start" else None,
                          ValueError() if stage == "changed" else None]

                def run(command, **options):
                    options["stdout"].write(b"partial")
                    if stage == "timeout":
                        raise subprocess.TimeoutExpired(command, 300)
                    if stage == "diagnostic":
                        options["stderr"].write(b"warning")
                    return subprocess.CompletedProcess(command, 3 if stage == "exit" else 0)

                with (patch.dict(os.environ, {"CARGO_TARGET_DIR": str(target)}, clear=True),
                      patch.object(capture, "_checkout", side_effect=checks),
                      patch.object(capture.subprocess, "run", side_effect=run) as launch):
                    if stage == "exit":
                        self.assertEqual(capture.capture("ab" * 20, folder), 1)
                        self.assertEqual((folder / "exit").read_bytes(), b"3\n")
                    else:
                        with self.assertRaises(subprocess.TimeoutExpired if stage == "timeout" else ValueError):
                            capture.capture("ab" * 20, folder)
                    self.assertEqual(launch.call_count, int(stage != "start"))
                    self.assertFalse((folder / "commit").exists())
                    if stage != "start":
                        self.assertEqual((folder / "stdout").read_bytes(), b"partial")

        from scripts import check_delivery_evidence as evidence
        sha = "ab" * 20
        for platform, quota, process in (("win32", "aplicação-Windows", "Job=0"),
                                         ("linux", "reservas", "waitpid=ECHILD")):
            stages = [(name, "before") for name in ("stdout", "stderr", "exit")]
            stages += [(name, "after") for name in ("stdout", "stderr", "exit", "commit")]
            for name, stage in stages:
                with self.subTest(platform=platform, replacement=name, stage=stage), \
                        tempfile.TemporaryDirectory() as parent:
                    root = Path(parent).resolve()
                    target = root / "build"
                    target.mkdir()
                    folder = root / "result"
                    data = "".join(f"F02 integração {case} {quota}=2097152 {process} reabertura=ok\n"
                                   for case in evidence.CASES).encode()
                    def run(command, **options):
                        options["stdout"].write(data)
                        return subprocess.CompletedProcess(command, 0)
                    def replace():
                        original = folder / name
                        preserved = root / (name + ".original")
                        original.rename(preserved)
                        original.write_bytes(preserved.read_bytes())
                        self.assertFalse(original.samefile(preserved))
                    verify = capture._verify
                    def verify_then_replace(*args):
                        result = verify(*args)
                        if stage == "before":
                            replace()
                        return result
                    snapshot = evidence._snapshot
                    def snapshot_then_replace(path):
                        if stage == "after":
                            replace()
                        return snapshot(path)
                    with (patch.dict(os.environ, {"CARGO_TARGET_DIR": str(target)}, clear=True),
                          patch.object(capture, "PLATFORM", platform),
                          patch.object(capture, "_checkout"),
                          patch.object(capture.subprocess, "run", side_effect=run),
                          patch.object(capture, "_verify", side_effect=verify_then_replace),
                          patch.object(evidence, "_snapshot", side_effect=snapshot_then_replace),
                          self.assertRaises(ValueError)):
                        capture.capture(sha, folder)
                    if stage == "before":
                        self.assertFalse((folder / "commit").exists())
                    else:
                        # Não remover por nome um marcador cuja identidade é
                        # incerta. A recolha falhou; os registos ficam para revisão.
                        self.assertTrue((folder / "commit").exists())

    def test_delivery_evidence_requires_same_commit_and_complete_pair(self):
        import json
        from scripts import check_delivery_evidence as evidence, verify_local_delivery as delivery

        sha = "a1" * 20
        with tempfile.TemporaryDirectory() as parent:
            windows, linux = Path(parent) / "windows", Path(parent) / "linux"
            for folder in (windows, linux):
                folder.mkdir()
                (folder / "commit").write_bytes(sha.encode() + b"\n")
                (folder / "exit").write_bytes(b"0\n")
                (folder / "stderr").write_bytes(b"")
            for profile, win, lin in (("standard", "aplicação-Windows", "reservas"),
                                      ("physical", "NTFS", "tmpfs")):
                for folder, quota, process, end in ((windows, win, "Job=0", "\r\n"),
                                                    (linux, lin, "waitpid=ECHILD", "\n")):
                    rows = [f"F02 integração {case.value} {quota}=2097152 {process} reabertura=ok{end}"
                            for case in delivery.Case]
                    (folder / "stdout").write_bytes("".join(rows).encode())
                args = (profile, sha, windows, linux)
                result = evidence.check(*args)
                self.assertEqual(result["linux"]["cases"], 8)
                for field in ("origin_verified", "execution_authorized", "phase_approved"):
                    self.assertIs(result[field], False)
                with self.assertRaises(ValueError):
                    evidence.check("standard" if profile == "physical" else "physical", *args[1:])
                for folder in (windows, linux):
                    raw = (folder / "stdout").read_bytes()
                    lines = raw.splitlines(keepends=True)
                    for name, value in (("exit", b"3\n"), ("exit", b"1\n"), ("stderr", b"x"),
                                        ("commit", b"b" * 40 + b"\n"), ("stdout", raw[:-1]),
                                        ("stdout", raw.replace(b"2097152", b"2097151", 1)),
                                        ("stdout", lines[1] + b"".join(lines[1:])),
                                        ("stdout", b"".join(reversed(lines))), ("stdout", raw + b"x" * 2048)):
                        path = folder / name
                        saved = path.read_bytes()
                        path.write_bytes(value)
                        with self.subTest(profile=profile, field=name), self.assertRaises(ValueError):
                            evidence.check(*args)
                        path.write_bytes(saved)

                # Duas pastas distintas não bastam quando partilham um
                # ficheiro físico. Cada canal deve ter a identidade própria.
                for source, target in ((windows, linux), (linux, windows)):
                    for name in ("commit", "exit", "stderr"):
                        original = target / name
                        preserved = target / (name + ".preserved")
                        original.rename(preserved)
                        try:
                            os.link(source / name, original)
                            with self.subTest(profile=profile, alias=target.name, name=name), \
                                    self.assertRaises(ValueError):
                                evidence.check(*args)
                        finally:
                            if original.exists():
                                original.unlink()
                            preserved.rename(original)

                # Simular uma troca do objeto aberto enquanto o nome original
                # já voltou ao lugar. Os bytes e as leituras do caminho coincidem.
                original_open = Path.open
                for folder in (windows, linux):
                    for name in evidence.LIMITS:
                        target = folder / name
                        alternate = Path(parent) / "alternate"
                        alternate.write_bytes(target.read_bytes())
                        self.assertFalse(target.samefile(alternate))
                        def open_alternate(path, *a, **kw):
                            return original_open(alternate if path == target else path, *a, **kw)
                        with self.subTest(profile=profile, opened=folder.name, name=name), \
                                patch.object(Path, "open", new=open_alternate), self.assertRaises(ValueError):
                            evidence.check(*args)
                self.assertEqual(evidence.check(*args), result)

            for invocation in (["-m", "scripts.check_delivery_evidence"], ["scripts/check_delivery_evidence.py"]):
                command = [sys.executable, "-B", "-X", "utf8", *invocation, *args]
                good = subprocess.run(command, cwd=DIRECTORY.parents[1], capture_output=True, timeout=15)
                self.assertEqual((good.returncode, good.stderr), (0, b""))
                self.assertEqual(json.loads(good.stdout), result)
                bad = subprocess.run(command[:-1] + [windows], cwd=DIRECTORY.parents[1],
                                     capture_output=True, timeout=15)
                self.assertEqual((bad.returncode, bad.stdout), (2, b""))

        # Trocar uma captura ou uma entrada por um objeto com os mesmos bytes
        # não conserva a identidade observada antes da verificação.
        for profile, win_quota, linux_quota in (("standard", "aplicação-Windows", "reservas"),
                                               ("physical", "NTFS", "tmpfs")):
            for side in ("windows", "linux"):
                for kind in ("folder", "commit", "exit", "stdout", "stderr"):
                    with self.subTest(profile=profile, side=side, kind=kind), tempfile.TemporaryDirectory() as directory:
                        root = Path(directory)
                        win, lin = root / "windows", root / "linux"
                        captures = {}
                        for folder, quota, process in ((win, win_quota, "Job=0"),
                                                       (lin, linux_quota, "waitpid=ECHILD")):
                            folder.mkdir()
                            data = {
                                "commit": sha.encode() + b"\n", "exit": b"0\n", "stderr": b"",
                                "stdout": "".join(
                                    f"F02 integração {case.value} {quota}=2097152 {process} reabertura=ok\n"
                                    for case in delivery.Case
                                ).encode("utf-8"),
                            }
                            for name, value in data.items():
                                (folder / name).write_bytes(value)
                            captures[folder] = data
                        selected = win if side == "windows" else lin
                        original = evidence._verify
                        calls = 0

                        def verify(payload, expected_sha, quota, process):
                            nonlocal calls
                            result = original(payload, expected_sha, quota, process)
                            calls += 1
                            if calls == 2:
                                target = selected if kind == "folder" else selected / kind
                                identity = target.lstat().st_ino
                                target.rename(root / "preserved")
                                if kind == "folder":
                                    target.mkdir()
                                    for name, value in captures[selected].items():
                                        (target / name).write_bytes(value)
                                else:
                                    target.write_bytes(captures[selected][kind])
                                self.assertNotEqual(target.lstat().st_ino, identity)
                            return result

                        with patch.object(evidence, "_verify", side_effect=verify), self.assertRaisesRegex(
                                ValueError, "capturas instáveis"):
                            evidence.check(profile, sha, win, lin)

    def test_bundle_is_pinned_and_content_changes_require_another_descriptor(self):
        current = DESCRIPTOR.read_bytes().replace(b"\r\n", b"\n")
        self.assertEqual(probe.fixture_descriptor(), current)
        probe.require_descriptor()
        for selected in (*probe.BUNDLE, *(Path(item).name for item in probe.INTEGRATION)):
            def read(file, limit):
                data = file.read_bytes()
                self.assertLessEqual(len(data), limit)
                return data + b"\n" if file.name == selected else data

            with patch.object(probe, "read_regular_file", side_effect=read):
                with self.subTest(selected=selected), self.assertRaises(limits.ObservationError):
                    probe.require_descriptor()

    def test_resource_change_prevents_the_worker_from_starting(self):
        def read(file, _limit):
            return file.read_bytes().replace(b"memory_mib\t128", b"memory_mib\t129")

        with patch.object(probe, "read_regular_file", side_effect=read), \
                patch.object(probe.subprocess, "Popen") as start:
            with self.assertRaises(limits.ObservationError):
                probe.supervise("echo", FRAME, time.monotonic() + probe.DEADLINE)
            start.assert_not_called()

    def test_boundaries_and_unknown_modes_return_no_frame(self):
        for value in (b"", b"x" * (probe.MAX_FRAME + 1)):
            self.assertEqual(self.invoke("echo", value), (2, b""))
        self.assertEqual(self.invoke("--external"), (64, b""))

    def test_only_the_expected_binary_echo_can_complete(self):
        expected = FRAME.replace(b"payload_bytes\t", b"status\tok\npayload_bytes\t")
        self.assertEqual(self.invoke("echo"), (0, expected))
        for invalid in (
            FRAME.replace(b"fixture-echo", b"unrecognised"),
            FRAME.replace(b"request_id\t17", b"request_id\t01"),
            FRAME.replace(b"payload_bytes\t3", b"payload_bytes\t" + b"9" * 8000),
            FRAME + b"late",
        ):
            self.assertEqual(self.invoke("echo", invalid), (probe.FAILED, b""))

    def test_unconfirmed_workers_and_overflows_never_publish_the_prefix(self):
        for mode, code in (("overflow", probe.EXCEEDED), ("exit-nonzero", probe.FAILED),
                           ("lost", probe.INCOMPLETE), ("timeout", probe.TIMED_OUT)):
            with self.subTest(mode=mode):
                self.assertEqual(self.invoke(mode), (code, b""))

    def test_watchdog_also_interrupts_a_writer_with_a_full_pipe(self):
        large = FRAME.split(b"payload_bytes\t", 1)[0] + b"payload_bytes\t65536\n---\n" + bytes(65536)
        self.assertEqual(self.invoke("timeout", large), (probe.TIMED_OUT, b""))

    def test_control_frame_must_be_complete_and_have_no_early_stop(self):
        packet = len(FRAME).to_bytes(4, "big") + FRAME
        valid = b"C" + (17).to_bytes(4, "big")
        for invalid in (b"", bytes(4), (probe.MAX_FRAME + 1).to_bytes(4, "big"),
                        packet[:-1], packet + valid):
            with self.subTest(length=len(invalid)):
                self.assertEqual(self.invoke("cancel", invalid), (probe.REFUSED, b""))

    def test_partial_echo_requires_the_current_stop_and_final_eof(self):
        identifier = (17).to_bytes(4, "big")
        valid = b"C" + identifier
        for stop in (valid, b"", valid[:-1], valid + b"!", b"C" + (16).to_bytes(4, "big")):
            with self.subTest(stop=stop), tempfile.TemporaryDirectory() as root:
                env = {key: os.environ[key] for key in ("WINDIR", "SystemRoot") if key in os.environ}
                with subprocess.Popen(
                    [sys.executable, "-I", "-S", "-B", str(DIRECTORY / "echo_probe.py"), "cancel"],
                    env=env, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                    stderr=subprocess.PIPE, cwd=root,
                ) as child:
                    child.stdin.write(len(FRAME).to_bytes(4, "big") + FRAME)
                    child.stdin.flush()
                    self.assertEqual(child.stderr.read(5), b"R" + identifier)
                    self.assertIsNone(child.poll())
                    child.stdin.write(stop)
                    child.stdin.close()
                    expected = probe.CANCELLED if stop == valid else probe.REFUSED
                    self.assertEqual(child.wait(timeout=20), expected)
                    self.assertEqual(child.stdout.read(), b"")
                    self.assertEqual(child.stderr.read(), b"")
                self.assertEqual(list(Path(root).iterdir()), [])

    def test_confined_roundtrip_preserves_every_byte_including_empty_and_full_payloads(self):
        for body in (b"", b"\x00\xff\n\r--\n", bytes(range(256)) * 256):
            length = str(len(body)).encode("ascii")
            frame = FRAME.split(b"payload_bytes\t")[0] + b"payload_bytes\t" + length + b"\n---\n" + body
            expected = frame.replace(b"payload_bytes\t", b"status\tok\npayload_bytes\t", 1)
            with self.subTest(length=len(body)):
                self.assertEqual(self.invoke("confined", frame), (0, expected))

    def test_confined_invalid_request_never_produces_a_response(self):
        for invalid in (
            FRAME.replace(b"fixture-echo", b"unknown"),
            FRAME.replace(b"request_id\t17", b"request_id\t0"),
            FRAME[:-1], FRAME + b"x",
        ):
            self.assertEqual(self.invoke("confined", invalid), (probe.FAILED, b""))
        self.assertEqual(self.invoke("confined", FRAME * 1024), (2, b""))
        self.assertEqual(self.invoke("confined/other"), (64, b""))

    def test_missing_native_observation_refuses_delivery_and_releases_resources(self):
        if sys.platform == "win32":
            from tests.fixtures import echo_profile, echo_windows

            with patch.object(echo_profile, "_require_removed",
                              wraps=echo_profile._require_removed) as release, \
                    patch.object(echo_windows, "_verify_token",
                                 side_effect=limits.ObservationError("no token")):
                with self.assertRaisesRegex(limits.ObservationError, "no token"):
                    echo_windows.roundtrip(FRAME, time.monotonic() + probe.DEADLINE)
                release.assert_called_once()
                self.assertFalse(release.call_args.args[0].exists())
        else:
            self.assertEqual(sys.platform, "linux")
            for proof in (b"", (1).to_bytes(4, "big")):
                # A identidade deve coincidir com o pai real antes de se
                # instalar o filtro e comunicar a prontidão.
                result = subprocess.run(
                    [sys.executable, "-I", "-S", "-B", str(DIRECTORY / "adapter-process.py"),
                     "limited-echo"], env={}, capture_output=True,
                    input=limits.RELEASE + proof, timeout=10,
                )
                self.assertNotEqual(result.returncode, 0)
                self.assertEqual(result.stdout, b"")

    def test_kernel_stops_the_worker_when_the_controlling_process_is_lost(self):
        with tempfile.TemporaryDirectory() as root:
            env = {key: os.environ[key] for key in ("WINDIR", "SystemRoot") if key in os.environ}
            result = subprocess.run(
                [sys.executable, "-I", "-S", "-B", str(DIRECTORY / "echo_loss.py"), "witness"],
                env=env, input=b"", capture_output=True, cwd=root, timeout=35,
            )
            self.assertEqual((result.returncode, result.stdout, result.stderr), (0, b"", b""))
            self.assertEqual(list(Path(root).iterdir()), [])

    def test_confined_descriptor_change_is_refused_before_any_process_or_profile(self):
        with patch.object(probe, "require_descriptor", side_effect=limits.ObservationError), \
                patch.object(probe.subprocess, "Popen") as start:
            with self.assertRaises(limits.ObservationError):
                probe.supervise("confined", FRAME, time.monotonic() + probe.DEADLINE)
            start.assert_not_called()

    def test_loss_witness_rejects_noncanonical_data_before_spawning(self):
        from tests.fixtures import echo_loss

        full = FRAME.split(b"payload_bytes")[0] + b"payload_bytes\t65536\n---\n" + bytes(range(256)) * 256
        altered = full[:-1] + b"!"
        for frame in (b"", FRAME, altered, full + b"\n", full.replace(b"\t17\n", b"\t017\n")):
            data = len(frame).to_bytes(4, "big") + frame

            def read(count, **_kwargs):
                nonlocal data
                chunk, data = data[:count], data[count:]
                return chunk

            with self.subTest(length=len(frame)), patch.object(limits, "read_control", side_effect=read), \
                    patch.object(echo_loss.subprocess, "Popen") as start:
                with self.assertRaises((limits.ObservationError, ValueError)):
                    echo_loss.witness(attached=True)
                start.assert_not_called()

    def _check_receipt(self, stream, notice: bytes, action: bytes) -> None:
        platform, total = (b"W", 3) if sys.platform == "win32" else (b"L", 2)
        expected = b"BLT1" + notice + action + platform + struct.pack(
            ">BBIII", total, 0, 128 * 1024 * 1024, 65536, 0,
        )
        self.assertEqual(stream.read(len(expected) + 1), expected)

    def _check_witness(self, control: bytes, expected: int, *, pause: bool = False) -> None:
        frame = FRAME.split(b"payload_bytes")[0] + b"payload_bytes\t65536\n---\n" + bytes(range(256)) * 256
        message = len(frame).to_bytes(4, "big") + frame
        env = {key: os.environ[key] for key in ("WINDIR", "SystemRoot") if key in os.environ}
        with tempfile.TemporaryDirectory() as root:
            with subprocess.Popen(
                [sys.executable, "-I", "-S", "-B", str(DIRECTORY / "echo_loss.py"), "watch"],
                env=env, cwd=root, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                stderr=subprocess.PIPE, close_fds=True,
            ) as child:
                try:
                    child.stdin.write(message)
                    child.stdin.flush()
                    notice = limits.take_control(5, time.monotonic() + limits.DEADLINE, source=child.stderr)
                    self.assertEqual(notice, b"R" + (17).to_bytes(4, "big"))
                    if pause:
                        # Sem a cópia da testemunha o trabalhador leria EOF nesta pausa.
                        time.sleep(1)
                    self.assertIsNone(child.poll())
                    child.stdin.write(control)
                    child.stdin.close()
                    self.assertEqual(child.wait(timeout=30), expected)
                    self.assertEqual(child.stdout.read(1), b"")
                    if expected == 0:
                        self._check_receipt(child.stderr, notice, b"K")
                    else:
                        self.assertEqual(child.stderr.read(1), b"")
                finally:
                    if child.poll() is None:
                        child.stdin.close()
                        child.wait(timeout=30)
            self.assertEqual(list(Path(root).iterdir()), [])

    def test_loss_witness_never_confirms_missing_or_late_control(self):
        for control in (b"", b"C" + (16).to_bytes(4, "big"), b"C" + (17).to_bytes(4, "big") + b"X"):
            with self.subTest(control=control):
                self._check_witness(control, probe.REFUSED)

    def test_loss_witness_never_renews_a_spent_deadline(self):
        from tests.fixtures import echo_loss

        with patch.object(probe, "require_descriptor") as check, \
                patch.object(echo_loss.subprocess, "Popen") as start, \
                patch.object(limits.time, "monotonic", side_effect=(1.0, 11.0)), \
                self.assertRaises(limits.ObservationError):
            echo_loss.witness(attached=True)
        check.assert_called_once()
        start.assert_not_called()
        with patch.object(limits, "read_control") as reader:
            self.assertFalse(echo_loss._handshake(bytes(4), 0.0))
            reader.assert_not_called()

    def test_failed_worker_observation_leaves_no_children_or_profile(self):
        # A recolha de descendentes em Linux exige um intérprete dedicado.
        with tempfile.TemporaryDirectory() as root:
            result = subprocess.run(
                [sys.executable, "-I", "-S", "-B", str(DIRECTORY / "echo_observation_failure.py")],
                env={key: os.environ[key] for key in ("WINDIR", "SystemRoot") if key in os.environ},
                cwd=root, stdin=subprocess.DEVNULL, capture_output=True, timeout=35,
            )
            self.assertEqual((result.returncode, result.stdout, result.stderr), (0, b"", b""))
            self.assertEqual(list(Path(root).iterdir()), [])

    def test_loss_witness_confirms_only_after_the_partial_input_and_the_worker_exit(self):
        self._check_witness(b"C" + (17).to_bytes(4, "big"), 0)

    def test_worker_input_stays_open_until_the_kernel_stops_it(self):
        self._check_witness(b"C" + (17).to_bytes(4, "big"), 0, pause=True)

    def _refuse_delivery(self, command: bytes | None) -> None:
        frame = FRAME.split(b"payload_bytes")[0] + b"payload_bytes\t65536\n---\n" + bytes(range(256)) * 256
        frame = len(frame).to_bytes(4, "big") + frame
        env = {key: os.environ[key] for key in ("WINDIR", "SystemRoot") if key in os.environ}
        with tempfile.TemporaryDirectory() as root:
            directory = Path(root) / "delivery"
            directory.mkdir()
            started = time.monotonic()
            with subprocess.Popen(
                [sys.executable, "-I", "-S", "-B", str(DIRECTORY / "echo_probe.py"), "deliver"],
                env=env, cwd=directory, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                stderr=subprocess.PIPE, close_fds=True,
            ) as child:
                try:
                    child.stdin.write(frame)
                    child.stdin.flush()
                    ready = limits.take_control(45, started + 20, source=child.stderr)
                    self.assertEqual(ready[:5], b"D" + (17).to_bytes(4, "big"))
                    self.assertTrue(any(ready[5:21]))
                    magic, volume, index, allocated = struct.unpack(">4sQQI", ready[21:])
                    self.assertEqual((magic, allocated), (b"BLQ2", 65_536))
                    self.assertEqual(volume, int.from_bytes(ready[5:13], "big"))
                    self.assertNotIn(index, (0, int.from_bytes(ready[13:21], "big")))
                    self.assertIsNone(child.poll())
                    if command is not None:
                        child.stdin.write(command)
                        child.stdin.close()
                    self.assertEqual(child.wait(timeout=25), probe.REFUSED)
                    if command is None:
                        self.assertGreaterEqual(time.monotonic() - started, probe.DEADLINE)
                    self.assertEqual(child.stdout.read(1), b"")
                    self.assertEqual(child.stderr.read(1), b"")
                finally:
                    if child.poll() is None:
                        child.stdin.close()
                        child.wait(timeout=30)
            self.assertEqual(list(directory.iterdir()), [])

    def test_native_delivery_stops_on_a_missing_decision_without_extending_the_deadline(self):
        self._refuse_delivery(None)

    def test_native_delivery_refuses_bad_control_before_releasing_the_remaining_input(self):
        identifier = (17).to_bytes(4, "big")
        for command in (b"", b"G" + identifier[:3], b"C" + bytes(4), b"G" + identifier + b"!", b"X" + identifier):
            with self.subTest(control=command):
                self._refuse_delivery(command)
        self.assertEqual(self.invoke("deliver", len(FRAME).to_bytes(4, "big") + FRAME), (probe.REFUSED, b""))

    def test_deadline_is_shared_by_ingress_preparation_and_delivery(self):
        from contextlib import ExitStack
        import io
        import threading
        from types import SimpleNamespace

        with patch.object(probe, "read_control") as reader, self.assertRaises(limits.ObservationError):
            probe.receive("confined", 0.0)
        reader.assert_not_called()
        with patch.object(probe, "require_descriptor") as check, \
                patch.object(probe.subprocess, "Popen") as launch, \
                patch.object(limits.time, "monotonic", side_effect=(1.0, 11.0)):
            with self.assertRaises(limits.ObservationError):
                probe.supervise("echo", FRAME, 11.0)
            check.assert_called_once()
            launch.assert_not_called()
        child = SimpleNamespace(stdin=io.BytesIO(), stdout=io.BytesIO(limits.PROOF))
        ready = threading.Event()
        expected = limits.RELEASE
        with ExitStack() as context:
            if sys.platform == "linux":
                expected += os.getpid().to_bytes(4, "big")
                context.enter_context(patch("tests.fixtures.echo_linux.verify_worker"))
            with patch.object(limits.time, "monotonic", side_effect=(1.0, 11.0)), \
                    self.assertRaises(limits.ObservationError):
                probe.transfer(child, FRAME, ready, False, 11.0)
        self.assertFalse(ready.is_set())
        self.assertEqual(child.stdin.getvalue(), expected)

    def test_external_policy_observation_must_be_complete_for_every_required_field(self):
        if sys.platform == "win32":
            import ctypes
            from tests.fixtures import echo_windows as windows

            expected = dict(windows.REQUIRED_POLICIES)
            self.assertEqual(expected, {2: 1, 6: 1, 8: 5, 10: 7, 13: 1})
            values = expected.copy()

            class Kernel:
                @staticmethod
                def GetProcessMitigationPolicy(_handle, kind, output, size):
                    if size != ctypes.sizeof(windows.w.DWORD):
                        return False
                    ctypes.cast(output, ctypes.POINTER(windows.w.DWORD))[0] = values[kind]
                    return True

            windows._verify_policies(1, Kernel)
            for changed in expected:
                for value in (0, expected[changed] | 0x80000000):
                    values[changed] = value
                    with self.subTest(field=changed, value=value), self.assertRaises(limits.ObservationError):
                        windows._verify_policies(1, Kernel)
                values[changed] = expected[changed]
        else:
            self.assertEqual(sys.platform, "linux")
            from tests.fixtures import echo_linux as linux

            fields = {
                "Pid": "17", "Tgid": "17", "PPid": str(os.getpid()), "Threads": "1",
                "Uid": " ".join([str(os.geteuid())] * 4),
                "Gid": " ".join([str(os.getegid())] * 4),
                "NoNewPrivs": "1", "Seccomp": "2", "Seccomp_filters": "3",
                "CapEff": "0"*16, "CapPrm": "0"*16, "CapInh": "0"*16, "CapAmb": "0"*16,
            }
            rows = {key: f"{key}:\t{value}\n".encode() for key, value in fields.items()}
            correct = b"".join(rows.values())
            linux._check_status(correct, 17, 2)
            for field, row in rows.items():
                for change in (b"", row * 2, field.encode() + b":\t0\n"):
                    with self.subTest(field=field), self.assertRaises(limits.ObservationError):
                        linux._check_status(correct.replace(row, change), 17, 2)
            for bad in (correct[:-1], correct + b"x"*linux.STATUS_LIMIT):
                with self.assertRaises(limits.ObservationError):
                    linux._check_status(bad, 17, 2)
            with self.assertRaises(limits.ObservationError):
                linux._check_status(correct, 17, 3)

    def test_failed_external_check_prevents_the_first_payload_byte(self):
        if sys.platform == "win32":
            from tests.fixtures import echo_profile, echo_windows as windows

            # Controlo positivo no próprio teste. As recusas na fronteira
            # externa ficam genéricas, os campos numéricos ficam neste lado.
            probe.require_descriptor()
            self.assertEqual(windows.roundtrip(FRAME, time.monotonic() + probe.DEADLINE), FRAME)
            for proof in ("_private_file", "_verify_policies"):
                with self.subTest(proof=proof), \
                        patch.object(echo_profile, "_require_removed", wraps=echo_profile._require_removed) as release, \
                        patch.object(windows, proof, side_effect=limits.ObservationError("no evidence")), \
                        patch.object(windows, "_send") as writer:
                    with self.assertRaisesRegex(limits.ObservationError, "no evidence"):
                        windows.roundtrip(FRAME, time.monotonic() + probe.DEADLINE)
                    writer.assert_not_called()
                    self.assertTrue(release.called)
                    for args, _ in release.call_args_list:
                        self.assertFalse(args[0].exists())
        else:
            import io
            import threading
            from types import SimpleNamespace

            self.assertEqual(sys.platform, "linux")
            child = SimpleNamespace(stdin=io.BytesIO(), stdout=io.BytesIO(limits.PROOF))
            ready = threading.Event()
            with patch("tests.fixtures.echo_linux.verify_worker", side_effect=limits.ObservationError), \
                    self.assertRaises(limits.ObservationError):
                probe.transfer(child, FRAME, ready, False, time.monotonic() + probe.DEADLINE)
            self.assertEqual(child.stdin.getvalue(), limits.RELEASE + os.getpid().to_bytes(4, "big"))
            self.assertFalse(ready.is_set())
