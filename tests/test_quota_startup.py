"""O arranque aceita operações fixas sem comandos nem caminhos do cliente."""
from pathlib import Path
import json
import subprocess
import tempfile
import sys
import unittest
from unittest.mock import patch

from scripts import output_ledger as ledger, quota_startup as startup, workspace_startup as workspace


class QuotaStartupTests(unittest.TestCase):
    def invoke(self, *args):
        return subprocess.run([sys.executable, "-I", "-S", "-B", "-X", "utf8", "-W", "error",
                               str(Path(startup.__file__).resolve()), *args],
                              capture_output=True, timeout=25)

    def test_invalid_args_and_development_never_confirm(self):
        for args in (["--check-limits", "path"], ["--arbitrary"], ["--child", "unknown"],
                     ["--publish-workspace", "path"], ["--publish-workspace"], ["--audit-workspace"], []):
            result = self.invoke(*args)
            self.assertEqual((result.returncode, result.stdout, result.stderr), (1, b"", b""))

    def test_limit_probe_never_opens_ledger(self):
        with patch.object(startup.output_ledger, "_policy") as policy, \
                patch.object(startup.output_ledger, "configured_binding", side_effect=AssertionError):
            startup.verify(True)
            policy.return_value.writer_limits.assert_called_once_with()
            policy.return_value.writer_limits.side_effect = OSError
            with self.assertRaises(OSError):
                startup.verify(False)

    def test_platform_launch(self):
        if sys.platform != "win32":
            with patch.object(startup, "linux_launch", side_effect=OSError), \
                    patch.object(startup.sys, "flags") as flags:
                flags.isolated = flags.no_site = flags.dont_write_bytecode = True
                self.assertEqual(startup.main(["--check-limits"]), 1)
            return
        result = self.invoke("--check-workspace-plan")
        self.assertEqual((result.returncode, result.stdout, result.stderr), (0, b"", b""))
        result = self.invoke("--check-limits")
        self.assertEqual((result.returncode, result.stdout, result.stderr), (0, b"", b""))


class WorkspaceStartupTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        home = Path(temporary.name).resolve()
        self.root = home / "reports"
        self.root.mkdir(mode=0o700)
        self.folder = self.root / workspace.FOLDER
        self.file = home / "biolab-quota-v1.blq"
        self.file.touch(mode=0o600)
        self.header = ledger.Installation(self.file, self.root).snapshot()[1]
        self.set_balance(0)
        profile = home / "profile"
        self.enterContext(patch.object(ledger, "_PROFILE", profile))
        self.enterContext(patch.object(ledger, "_pinned", None))
        self.policy = self.enterContext(patch.object(ledger, "_policy")).return_value
        self.policy.native_volume.return_value = ("synthetic", 7, 41943040)
        profile.write_bytes(ledger.prepare_profile(self.file, self.root, physical=True))

    def set_balance(self, used):
        self.file.write_bytes(self.header + b"\xa5" * used + b"Z" * (640 - used))

    def copy_inputs(self, names):
        paths = []
        for name in names:
            path = self.file.parent / name
            path.write_bytes((Path(__file__).parent / "fixtures" / name).read_bytes())
            paths.append(path)
        return paths

    def test_direct_debit_cannot_reuse_retained_units_after_restart(self):
        startup.execute("publish-workspace")
        direct = self.root / "other.json"
        direct.write_bytes(b"x" * (ledger.UNIT + 1))
        minimum = workspace.units(workspace.plan()) + 2
        self.set_balance(minimum - 1)
        ledger._pinned = None
        before = self.file.read_bytes()
        domain = ledger.configured_binding()
        with self.assertRaises(OSError):
            domain.debit(ledger.UNIT)
        self.assertEqual(self.file.read_bytes(), before)
        self.set_balance(minimum)
        self.assertEqual(domain.debit(ledger.UNIT), 1)
        domain.confirm(1)

    def test_hardware_batch_debit_and_retained_catalog(self):
        from scripts import catalog_verify, hardware_summary

        paths = self.copy_inputs(workspace.hardware_startup.INPUTS)
        self.copy_inputs(workspace.queue_startup.INPUTS)
        startup.execute("check-hardware-plan")
        startup.execute("publish-workspace")
        startup.execute("publish-queue")
        startup.execute("publish-hardware")
        folder = self.root / "hardware-reports"
        summary = hardware_summary.parse_report(paths[1].read_bytes(), output_format="json", process_limits=True)
        self.assertEqual((folder / "resumo-processo.json").read_bytes(), summary.encode())
        self.assertIs(catalog_verify.verify((folder / "alteracoes-catalogo.zip").read_bytes())["synthetic"], True)
        count = sum(workspace.units(workspace._plan(name)) for name in workspace.FOLDERS.values())
        self.assertEqual(self.file.read_bytes().count(b"\xa5"), count)
        ledger._pinned = None
        startup.execute("audit-hardware")
        self.set_balance(count - 1)
        ledger._pinned = None
        with self.assertRaises(OSError):
            startup.execute("audit-queue")
        self.set_balance(count)
        (folder / "catalogo.json").write_bytes(b"{}")
        with self.assertRaises(OSError):
            startup.execute("audit-workspace")

    def test_changed_hardware_input_before_debit_refuses_publication(self):
        from scripts import catalog_verify

        paths = self.copy_inputs(workspace.hardware_startup.INPUTS)
        original = catalog_verify.verify

        def change(payload):
            result = original(payload)
            paths[0].write_bytes(paths[1].read_bytes())
            return result

        before = self.file.read_bytes()
        with patch.object(catalog_verify, "verify", side_effect=change), self.assertRaises(OSError):
            startup.execute("publish-hardware")
        self.assertEqual(self.file.read_bytes(), before)
        self.assertFalse((self.root / "hardware-reports").exists())

    def test_aggregate_debt_and_queue_reopening(self):
        paths = self.copy_inputs(workspace.queue_startup.INPUTS)
        startup.execute("check-queue-plan")
        startup.execute("publish-queue")
        startup.execute("publish-workspace")
        folder = self.root / "queue-reports"
        self.assertEqual(len(list(folder.iterdir())), 4)
        report = json.loads((folder / "recuperacao.json").read_bytes())
        self.assertEqual(report["outcome"], "consistent")
        self.assertIs(report["synthetic"], True)
        comparison = workspace.queue_startup.queue_compare.parse_comparison(*(p.read_bytes() for p in paths))
        self.assertEqual(json.loads((folder / "comparacao.json").read_bytes()), comparison)
        total = workspace.units(workspace.plan()) + workspace.units(workspace.queue_startup.plan())
        self.assertEqual(self.file.read_bytes().count(b"\xa5"), total)
        ledger._pinned = None
        startup.execute("audit-queue")
        self.set_balance(total - 1)
        ledger._pinned = None
        for action in ("verify", "audit-queue", "audit-workspace"):
            with self.assertRaises(OSError):
                startup.execute(action)
        self.set_balance(total)
        paths[1].unlink()
        with self.assertRaises(FileNotFoundError):
            startup.execute("audit-workspace")

    def test_invalid_or_divergent_queue_never_debits(self):
        before, after = self.copy_inputs(workspace.queue_startup.INPUTS)
        original = self.file.read_bytes()
        for data in (b"{}", before.read_bytes()):
            after.write_bytes(data)
            with self.assertRaises((OSError, ValueError)):
                startup.execute("publish-queue")
            self.assertEqual(self.file.read_bytes(), original)
            self.assertFalse((self.root / "queue-reports").exists())

    def test_batch_survives_restart_and_audit_refuses_rollback_or_changes(self):
        startup.execute("publish-workspace")
        plan = workspace.plan()
        self.assertEqual({p.name: p.read_bytes() for p in self.folder.iterdir()}, plan)
        charge = workspace.units(plan)
        self.assertEqual(self.file.read_bytes(), self.header + b"\xa5" * charge + b"Z" * (640 - charge))
        ledger._pinned = None
        startup.execute("audit-workspace")
        with self.assertRaises(FileExistsError):
            startup.execute("publish-workspace")
        self.set_balance(charge - 1)
        with self.assertRaises(OSError):
            startup.execute("verify")
        self.set_balance(640)
        startup.execute("audit-workspace")
        with self.assertRaises(OSError):
            startup.execute("verify")
        extra = self.folder / "extra"
        extra.write_bytes(b"keep")
        with self.assertRaises(OSError):
            startup.execute("audit-workspace")
        self.assertEqual(extra.read_bytes(), b"keep")
        extra.unlink()
        item = self.folder / "caderno-exemplo.json"
        item.write_bytes(b"x" * len(item.read_bytes()))
        with self.assertRaises(OSError):
            startup.execute("audit-workspace")

    def test_missing_batch_or_insufficient_quota_never_creates_anything(self):
        with self.assertRaises(OSError):
            startup.execute("audit-workspace")
        self.set_balance(641 - workspace.units(workspace.plan()))
        before = self.file.read_bytes()
        with self.assertRaises(OSError):
            startup.execute("publish-workspace")
        self.assertEqual(self.file.read_bytes(), before)
        self.assertFalse(self.folder.exists())

    def test_late_allocation_failure_denies_confirmation_and_preserves_batch(self):
        plan = workspace.plan()
        original = workspace.retained
        with patch.object(workspace, "retained") as audit:

            def check(root, used, *, required, expected=None):
                if not required:
                    return original(root, used, required=None)
                with patch.object(workspace.output_quota.Reservation, "_occupied", return_value=0):
                    original(root, used, required=required, expected=expected)

            audit.side_effect = check
            with self.assertRaises(OSError):
                startup.execute("publish-workspace")
        self.assertEqual({p.name: p.read_bytes() for p in self.folder.iterdir()}, plan)
        self.assertEqual(self.file.read_bytes().count(b"\xa5"), workspace.units(plan))
        startup.execute("audit-workspace")

    def test_failure_after_debit_keeps_charge_and_cleans_owned_files(self):
        original = workspace.workspace_output._publish_reserved
        calls = 0

        def fail_second(*args, **kwargs):
            nonlocal calls
            calls += 1
            if calls == 2:
                raise OSError
            return original(*args, **kwargs)

        with patch.object(workspace.workspace_output, "_publish_reserved", side_effect=fail_second), \
                self.assertRaises(OSError):
            startup.execute("publish-workspace")
        self.assertEqual(calls, 2)
        self.assertFalse(self.folder.exists())
        self.assertEqual(self.file.read_bytes().count(b"\xa5"), workspace.units(workspace.plan()))
