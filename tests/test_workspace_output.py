"""Provas de publicação exclusiva, sem alterar os documentos originais."""
from contextlib import contextmanager
from pathlib import Path
import os
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

from scripts import report_audit, report_audit_contract, workspace_dossier
from scripts import output_ledger, output_quota, workspace_notebook, workspace_output

ROOT = Path(__file__).resolve().parents[1]
EMPTY = b'{"schema_version":1,"records":[]}'


class InstalledOutputTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        base = Path(temporary.name).resolve()
        self.root = base / "reports"
        self.root.mkdir(mode=0o700)
        self.target = self.root / "example"
        self.profile = base / "output_profile.json"
        self.ledger = base / "biolab-quota-v1.blq"
        self.ledger.touch(mode=0o600)
        self.domain = output_ledger.Installation(self.ledger, self.root)
        _, header = self.domain.snapshot()
        self.initial = header + b"Z" * 640
        self.ledger.write_bytes(self.initial)
        self.profile.write_bytes(output_ledger.prepare_profile(self.ledger, self.root))
        pin = patch.object(output_ledger, "_pinned", None)
        pin.start()
        self.addCleanup(pin.stop)
        scope = patch.object(output_ledger, "_PROFILE", self.profile)
        scope.start()
        self.addCleanup(scope.stop)

    def test_minimum_survives_restart_and_includes_new_local_debt(self):
        from scripts import quota_startup
        with patch.object(output_ledger, "_policy") as select:
            policy = select.return_value
            policy.native_volume.return_value = ("fixed", 1, 41943040)
            prior = self.initial[:-640] + b"\xa5" + self.initial[-639:]
            self.ledger.write_bytes(prior)
            raw = output_ledger.prepare_profile(self.ledger, self.root, physical=True)
            self.profile.write_bytes(raw)
            quota_startup.verify(False)
            domain = output_ledger.configured_binding()
            self.assertEqual(domain.installation.minimum, 1)
            self.assertEqual(domain.debit(output_quota.UNIT), 1)
            self.ledger.write_bytes(prior)
            with self.assertRaises(OSError):
                domain.confirm(1)
            output_ledger._pinned = None
            self.ledger.write_bytes(self.initial)
            with self.assertRaises(OSError):
                quota_startup.verify(False)
            with self.assertRaises(OSError):
                workspace_output.publish_new(EMPTY, self.target)
            self.assertEqual(self.ledger.read_bytes(), self.initial)
            self.assertFalse(self.target.exists())

    def test_old_physical_profile_or_non_integer_minimum_refused(self):
        import json
        with patch.object(output_ledger, "_policy") as select:
            select.return_value.native_volume.return_value = ("fixed", 1, 41943040)
            data = json.loads(output_ledger.prepare_profile(self.ledger, self.root, physical=True))
            for invalid in [["quota-v2", *data[1:7]], *[data[:7] + [n] for n in (False, -1, 641)]]:
                output_ledger._pinned = None
                self.profile.write_text(json.dumps(invalid, separators=(",", ":")), encoding="ascii")
                with self.assertRaises(OSError):
                    output_ledger.configured_binding()

    def test_rust_build_requires_pinned_physical_measurement(self):
        with patch.object(output_ledger, "_policy") as select:
            policy = select.return_value
            policy.native_volume.return_value = (1, 2, 41943040, 77)
            if sys.platform == "win32":
                policy.native_volume.return_value = ("volume", 2, 41943040)
            pins = output_ledger.rust_build_environment(self.ledger, self.root)
            identity = "volume" if sys.platform == "win32" else "ext4:77"
            self.assertEqual(pins["BIOLAB_QUOTA_VOLUME"], identity + "|41943040")
            policy.native_volume.side_effect = OSError
            with self.assertRaises(OSError):
                output_ledger.rust_build_environment(self.ledger, self.root)
            self.assertEqual(self.ledger.read_bytes(), self.initial)

    def test_physical_profile_denies_changed_volume_or_missing_process_limits(self):
        with patch.object(output_ledger, "_policy") as select:
            policy = select.return_value
            policy.native_volume.return_value = ("fixed", 1, 41943040)
            raw = output_ledger.prepare_profile(self.ledger, self.root, physical=True)
            self.profile.write_bytes(raw)
            self.assertTrue(output_ledger.configured_binding().installation.physical)
            policy.native_volume.return_value = ("other", 1, 41943040)
            with self.assertRaises(OSError):
                workspace_output.publish_new(EMPTY, self.target)
            policy.native_volume.return_value = ("fixed", 1, 41943040)
            policy.writer_limits.side_effect = OSError
            with self.assertRaises(OSError):
                workspace_output.publish_new(EMPTY, self.target)
            self.assertEqual(self.ledger.read_bytes(), self.initial)
            self.assertEqual(list(self.root.iterdir()), [])
            policy.writer_limits.side_effect = None
            workspace_output.publish_new(EMPTY, self.target)
            self.assertEqual(self.target.read_bytes(), EMPTY)
            self.assertGreaterEqual(policy.writer_limits.call_count, 3)

    def test_physical_profile_checks_limits_again_before_link(self):
        with patch.object(output_ledger, "_policy") as select:
            policy = select.return_value
            policy.native_volume.return_value = ("fixed", 1, 41943040)
            self.profile.write_bytes(output_ledger.prepare_profile(self.ledger, self.root, physical=True))
            policy.writer_limits.side_effect = [None, OSError]
            with self.assertRaises(OSError):
                workspace_output.publish_new(EMPTY, self.target)
            self.assertNotEqual(self.ledger.read_bytes(), self.initial)
            self.assertEqual(list(self.root.iterdir()), [])

    def test_installed_benchmarks_use_only_the_bound_root_and_share_debits(self):
        from scripts import (benchmark_a2_export, benchmark_evidence_compare,
                             benchmark_exchange_log, benchmark_queue_compare,
                             benchmark_queue_matching)

        with patch.object(tempfile, "gettempdir", side_effect=AssertionError):
            benchmark_a2_export.benchmark_case(1, 1)
            benchmark_evidence_compare.benchmark_case(1, False, 1)
            benchmark_exchange_log.benchmark_case(1, 1, 1)
            benchmark_queue_compare.benchmark_case(1, 1)
            benchmark_queue_matching.benchmark_pipeline_case(1, "identical", 1)
        self.assertEqual(list(self.root.iterdir()), [])
        self.assertEqual(self.ledger.read_bytes(), self.initial[:-640] + b"\xa5" * 17 + b"Z" * 623)

    def test_private_inputs_cancel_without_refund_or_recursive_cleanup(self):
        inputs = {"previous": bytes(65537), "current": b""}
        with self.assertRaises(KeyboardInterrupt), workspace_output.temporary_inputs(inputs) as folder:
            self.assertEqual(folder.parent, self.root)
            self.assertEqual({p.name: p.read_bytes() for p in folder.iterdir()}, inputs)
            raise KeyboardInterrupt
        self.assertFalse(folder.exists())
        self.assertTrue(self.ledger.read_bytes().endswith(b"\xa5" * 4 + b"Z" * 636))
        with self.assertRaises(OSError), workspace_output.temporary_inputs(inputs) as folder:
            (folder / "current").rename(folder / "other")
            (folder / "current").write_bytes(b"")
        self.assertEqual({p.name for p in folder.iterdir()}, {"current", "other"})
        self.assertTrue(self.ledger.read_bytes().endswith(b"\xa5" * 8 + b"Z" * 632))

    def test_private_inputs_refuse_unknown_layout_collision_and_exhaustion(self):
        with self.assertRaises(ValueError), workspace_output.temporary_inputs({"other": b""}):
            self.fail()
        inputs = {"previous": b"a", "current": b"b"}
        existing = self.root / ("benchmark-" + "0" * 32)
        existing.mkdir()
        with patch.object(workspace_output.secrets, "token_hex", return_value="0" * 32), \
                self.assertRaises(FileExistsError), workspace_output.temporary_inputs(inputs):
            self.fail()
        self.assertEqual(self.ledger.read_bytes(), self.initial)
        low = self.initial[:-640] + b"\xa5" * 638 + b"Z" * 2
        self.ledger.write_bytes(low)
        with self.assertRaises(OSError), workspace_output.temporary_inputs(inputs):
            self.fail()
        self.assertEqual(list(self.root.iterdir()), [existing])
        self.assertEqual(self.ledger.read_bytes(), low)

    def test_private_cleanup_error_blocks_a_successful_measurement(self):
        with patch.object(Path, "unlink", autospec=True, side_effect=OSError), \
                self.assertRaises(OSError), workspace_output.temporary_inputs(
                    {"previous": b"a", "current": b"b"}):
            self.fail("Falha na preparação ignorada")
        with patch.object(Path, "rmdir", side_effect=OSError), self.assertRaises(OSError), \
                workspace_output.temporary_inputs({"previous": b"a", "current": b"b"}) as folder:
            self.assertTrue(folder.exists())
        self.assertEqual(list(folder.iterdir()), [])

    def test_oversized_member_is_refused_before_any_debit(self):
        plan = {"first": 0, "last": 32 * 1024 * 1024 + 1}
        with self.assertRaises(OSError), workspace_output.output_batch(
                self.target, plan, rollback=True):
            self.fail("Membro excessivo aceite")
        self.assertFalse(self.target.exists())
        self.assertEqual(self.ledger.read_bytes(), self.initial)

    def test_batch_debits_folder_and_whole_set_before_creation(self):
        plan = {"first": 65537, "last": 0}
        self.ledger.write_bytes(self.initial[:-640] + b"\xa5" * 637 + b"Z" * 3)
        with self.assertRaises(OSError), workspace_output.output_batch(
                self.target, plan, rollback=True):
            self.fail("Saldo insuficiente aceite")
        self.assertFalse(self.target.exists())
        self.ledger.write_bytes(self.initial[:-640] + b"\xa5" * 636 + b"Z" * 4)
        with workspace_output.output_batch(self.target, plan, rollback=True) as publish:
            self.assertTrue(self.ledger.read_bytes().endswith(b"\xa5" * 640))
            publish("first", bytes(65537))
            publish("last", b"")
        with self.assertRaises(ValueError):
            publish("first", b"")
        with self.assertRaises(OSError):
            workspace_output.publish_new(EMPTY, self.root / "other")

    def test_batch_refuses_substitution_and_preserves_uncertain_members(self):
        with self.assertRaises(OSError), workspace_output.output_batch(
                self.target, {"first": 3, "last": 1}, rollback=True) as publish:
            publish("first", b"abc")
            (self.target / "first").write_bytes(b"xyz")
            publish("last", b"!")
        self.assertEqual((self.target / "first").read_bytes(), b"xyz")
        self.assertFalse((self.target / "last").exists())
        self.assertTrue(self.ledger.read_bytes().endswith(b"\xa5" * 3 + b"Z" * 637))

    def test_batch_rejects_foreign_entries_and_escaped_destinations(self):
        with self.assertRaises(OSError), workspace_output.output_batch(
                self.root.parent / "other", {"one": 1}, rollback=True):
            self.fail("Pasta exterior")
        with self.assertRaises(OSError), workspace_output.output_batch(
                self.target, {"one": 1}, rollback=True) as publish:
            (self.target / "foreign").write_bytes(b"keep")
            publish("one", b"x")
        self.assertEqual(list(self.target.iterdir()), [self.target / "foreign"])

    def test_domain_restricts_directory_and_names_before_reservation(self):
        for target in (self.root.parent / "report", self.root / ".biolab-output-a.tmp",
                       self.root / "biolab-quota-v1.blq", self.root / "file.tmp-42"):
            with self.assertRaises(OSError):
                workspace_output.publish_new(EMPTY, target)
        moved = self.root.with_name("prior")
        self.root.rename(moved)
        self.root.mkdir(mode=0o700)
        with self.assertRaises(OSError):
            workspace_output.publish_new(EMPTY, self.target)
        self.assertEqual(self.ledger.read_bytes(), self.initial)
        self.assertFalse(self.target.exists())

    def test_profile_cannot_change_to_development_after_first_debit(self):
        workspace_output.publish_new(EMPTY, self.target)
        before = self.ledger.read_bytes()
        self.profile.write_bytes(b'"development-v1"')
        with self.assertRaises(OSError):
            workspace_output.publish_new(EMPTY, self.root / "next")
        self.assertEqual(self.ledger.read_bytes(), before)
        self.assertEqual(list(self.root.iterdir()), [self.target])

    def test_missing_invalid_profile_never_falls_back(self):
        self.profile.unlink()
        with self.assertRaises(OSError):
            workspace_output.publish_new(EMPTY, self.target)
        for raw in (b"", b"null", b'["quota-v1"]', b"[" * 17000):
            output_ledger._pinned = None
            self.profile.write_bytes(raw)
            with self.assertRaises((OSError, ValueError)):
                workspace_output.publish_new(EMPTY, self.target)
        self.assertEqual(self.ledger.read_bytes(), self.initial)
        self.assertFalse(self.target.exists())

    def test_corrupt_missing_or_replaced_balance_refused_before_staging(self):
        with patch.object(tempfile, "NamedTemporaryFile", side_effect=AssertionError):
            for raw in (self.initial[:-1], self.initial + b"Z", b"x" + self.initial[1:],
                        self.initial[:-1] + b"\xa5", self.initial[:-1] + b"\x00"):
                self.ledger.write_bytes(raw)
                with self.assertRaises(OSError):
                    workspace_output.publish_new(EMPTY, self.target)
                self.assertEqual(self.ledger.read_bytes(), raw)
            self.ledger.rename(self.ledger.with_name("old"))
            with self.assertRaises(OSError):
                workspace_output.publish_new(EMPTY, self.target)
            self.ledger.touch(mode=0o600)
            self.ledger.write_bytes(self.initial)
            with self.assertRaises(OSError):
                workspace_output.publish_new(EMPTY, self.target)
        self.assertFalse(self.target.exists())

    def test_debit_sync_failure_cannot_create_output_or_issue_credit(self):
        with patch.object(os, "fsync", side_effect=OSError), patch.object(
                tempfile, "NamedTemporaryFile", side_effect=AssertionError):
            with self.assertRaises(OSError):
                workspace_output.publish_new(EMPTY, self.target)
        self.assertEqual(self.ledger.read_bytes(), self.initial[:-640] + b"\xa5" + b"Z" * 639)
        self.assertEqual(list(self.root.iterdir()), [])

        with self.assertRaises(OSError):
            workspace_output.publish_new(EMPTY, self.target)
        self.assertFalse(self.target.exists())

    def test_combined_debits_survive_partial_balance_loss(self):
        workspace_output.publish_new(EMPTY, self.target)
        before = self.ledger.read_bytes()
        folder = self.root / "batch"
        with self.assertRaises(OSError), workspace_output.output_batch(
                folder, {"artifact": 1}, rollback=True) as publish:
            after = self.ledger.read_bytes()
            # Ainda há duas unidades, suficientes só para o lote.
            self.ledger.write_bytes(before[:-639] + b"\xa5" + b"Z" * 638)
            publish("artifact", b"x")
        self.assertFalse(folder.exists())
        self.ledger.write_bytes(after)
        with self.assertRaises(OSError):
            workspace_output.publish_new(EMPTY, self.root / "again")
        self.assertEqual(self.ledger.read_bytes(), after)
        self.assertEqual(self.target.read_bytes(), EMPTY)

    def test_other_writer_can_return_unrelated_units(self):
        self.ledger.write_bytes(self.initial[:-640] + b"\xa5" * 4 + b"Z" * 636)
        workspace_output.publish_new(EMPTY, self.target)
        self.ledger.write_bytes(self.initial[:-640] + b"\xa5" + b"Z" * 639)
        workspace_output.publish_new(EMPTY, self.root / "again")
        self.assertEqual(self.ledger.read_bytes(), self.initial[:-640] + b"\xa5" * 2 + b"Z" * 638)

    def test_loss_of_domain_before_link_blocks_publication(self):
        original = workspace_output.write_complete

        def change(stream, data):
            original(stream, data)
            self.profile.unlink()

        with patch.object(workspace_output, "write_complete", change):
            with self.assertRaises(OSError):
                workspace_output.publish_new(EMPTY, self.target)
        self.assertEqual(list(self.root.iterdir()), [])
        self.assertEqual(self.ledger.read_bytes(), self.initial[:-640] + b"\xa5" + b"Z" * 639)


class WorkspaceOutputTests(unittest.TestCase):
    def test_output_rejects_unreserved_content_before_creating_a_file(self):
        with tempfile.TemporaryDirectory() as directory:
            target = Path(directory) / "report"
            with patch.object(tempfile, "NamedTemporaryFile", side_effect=AssertionError):
                with self.assertRaises(ValueError):
                    workspace_output.publish_new(bytes(32 * 1024 * 1024 + 1), target)
            self.assertEqual(list(target.parent.iterdir()), [])

    def test_moved_directory_does_not_authorize_publication_or_cleanup(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            parent, saved = root / "dest", root / "saved"
            parent.mkdir()
            factory = tempfile.NamedTemporaryFile

            @contextmanager
            def relocate(**kwargs):
                with factory(**kwargs) as stream:
                    yield stream
                parent.rename(saved)
                parent.mkdir()
                (saved / Path(stream.name).name).rename(stream.name)

            with patch.object(tempfile, "NamedTemporaryFile", relocate):
                with self.assertRaises(OSError):
                    workspace_output.publish_new(EMPTY, parent / "report")
            self.assertFalse((parent / "report").exists())
            remaining, = parent.iterdir()
            self.assertEqual(remaining.read_bytes(), EMPTY)

    def test_native_quota_boundaries_and_partial_claim_rollback(self):
        for size, units in ((0, 1), (1, 1), (65536, 1), (65537, 2), (32 << 20, 512)):
            self.assertEqual(output_quota.Reservation(size).charge, units * 65536)
        for size in (True, -1, 1.5, (32 << 20) + 1):
            with self.assertRaises(ValueError):
                output_quota.Reservation(size)
        released = []

        def partial(stack, name):
            if name.endswith(".0"):
                stack.callback(released.append, name)
                return True
            return False

        with patch.object(output_quota, "_linux_claim", partial), patch.object(
                output_quota._Windows, "claim", staticmethod(partial)):
            with self.assertRaises(OSError), output_quota.reserve(65537):
                self.fail("Reserva parcial aceite")
        self.assertEqual(released, ["biolab.quota.v1.publication.0"])

    def test_residual_charges_and_growth_before_link(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            target = root / "report"
            residue = root / "data.tmp-42-0"
            residue.write_bytes(b"x")
            (root / ".biolab-history-x.tmp").write_bytes(b"")
            (root / ".biolab-output-y.tmp").write_bytes(b"x" * 65537)
            (root / "data.tmp-42-a").write_bytes(b"ignored")
            with output_quota.reserve(1, root) as lease:
                self.assertEqual(lease.previous, 4)
            sync = workspace_output.os.fsync

            def grow(fd):
                sync(fd)
                residue.write_bytes(b"y" * 65537)

            with patch.object(workspace_output.os, "fsync", grow):
                with self.assertRaises(OSError):
                    workspace_output.publish_new(EMPTY, target)
            self.assertFalse(target.exists())
            self.assertEqual(residue.read_bytes(), b"y" * 65537)
            self.assertEqual(len(list(root.iterdir())), 4)
            workspace_output.publish_new(EMPTY, target)
            self.assertEqual(target.read_bytes(), EMPTY)

    def test_quota_and_allocation_failures_never_publish(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            target = root / "report"
            for readings in ((0, 0), (0, 65536, 65537), (0, 65536, 65536, 65537)):
                with self.subTest(readings=readings):
                    with patch.object(output_quota.Reservation, '_physical_size',
                                      side_effect=readings), self.assertRaises(OSError):
                        workspace_output.publish_new(EMPTY, target)
                    self.assertEqual(list(root.iterdir()), [])
            with patch.object(output_quota, '_CAPACITY', 1):
                with self.assertRaises(OSError):
                    workspace_output.publish_new(b"x" * 65537, target)
                self.assertEqual(list(root.iterdir()), [])
            for size in (0, 65536, 65537):
                workspace_output.publish_new(bytes(size), target)
                self.assertEqual(target.read_bytes(), bytes(size))
                target.unlink()

    def test_excess_after_writer_close_prevents_link(self):
        with tempfile.TemporaryDirectory() as directory:
            target = Path(directory) / "report"
            unit = output_quota.UNIT
            with patch.object(output_quota.Reservation, "_physical_size",
                              side_effect=[0, unit, unit, unit, 2 * unit]):
                with self.assertRaises(OSError):
                    workspace_output.publish_new(EMPTY, target)
            self.assertEqual(list(target.parent.iterdir()), [])

    def test_changed_bytes_of_original_object_are_preserved(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            path = root / "report"
            foreign = b"!" * len(EMPTY)
            with patch.object(workspace_output, "write_complete",
                              lambda stream, _: (stream.write(foreign), stream.flush())):
                with self.assertRaises(OSError):
                    workspace_output.publish_new(EMPTY, path)
            self.assertFalse(path.exists())
            remaining, = root.iterdir()
            self.assertEqual(remaining.read_bytes(), foreign)

    def test_unknown_destination_never_prepares_a_publication(self):
        with patch.object(Path, 'lstat', side_effect=PermissionError), \
                patch.object(workspace_output.tempfile, 'NamedTemporaryFile') as create, \
                patch.object(workspace_output.os, 'link') as link:
            with self.assertRaises(PermissionError):
                workspace_output.publish_new(EMPTY, Path('unknown'))
            create.assert_not_called()
            link.assert_not_called()

    def test_existing_destination_and_racing_producer(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            path = root / 'resultado.json'
            path.write_bytes(b'original')
            with self.assertRaises(FileExistsError):
                workspace_output.publish_new(b'novo', path)
            self.assertEqual(path.read_bytes(), b'original')
            path.unlink()

            def racing_link(source, destination):
                self.assertEqual(Path(source).read_bytes(), b'novo')
                Path(destination).write_bytes(b'concorrente')
                raise FileExistsError('Corrida simulada')

            with patch.object(workspace_output.os, 'link', side_effect=racing_link):
                with self.assertRaises(FileExistsError):
                    workspace_output.publish_new(b'novo', path)
            self.assertEqual(path.read_bytes(), b'concorrente')
            self.assertEqual(list(root.iterdir()), [path])

    def test_write_sync_and_link_failure_leave_no_partial_destination(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            path = root / 'resultado.json'
            def short_write(stream, payload):
                stream.write(payload[:1])
                raise OSError('Escrita curta simulada')

            for target, attribute, effect in (
                    (workspace_output, 'write_complete', short_write),
                    (workspace_output.os, 'fsync', OSError('sync simulado')),
                    (workspace_output.os, 'link', OSError('link não suportado'))):
                with self.subTest(attribute=attribute):
                    with patch.object(target, attribute, side_effect=effect):
                        with self.assertRaises(OSError):
                            workspace_output.publish_new(b'novo', path)
                    self.assertFalse(path.exists())
                    self.assertEqual(list(root.iterdir()), [])

    def test_replaced_temporary_is_never_cleaned(self):
        factory = tempfile.NamedTemporaryFile
        for stage in ('before', 'during'):
            with self.subTest(stage=stage), tempfile.TemporaryDirectory() as directory:
                root = Path(directory)
                path = root / 'resultado'
                original = root / 'original'

                def swap(source):
                    source.rename(original)
                    source.write_bytes(b'externo')

                @contextmanager
                def create(**kwargs):
                    with factory(**kwargs) as stream:
                        yield stream
                    if stage == 'before':
                        swap(Path(stream.name))

                def fail(source, destination):
                    if stage == 'during':
                        swap(source)
                    raise OSError('Falha simulada')

                with patch.object(tempfile, 'NamedTemporaryFile', create), \
                        patch.object(workspace_output.os, 'link', side_effect=fail) as link:
                    with self.assertRaises(OSError):
                        workspace_output.publish_new(EMPTY, path)
                self.assertEqual(link.call_count, int(stage == 'during'))
                self.assertFalse(path.exists())
                self.assertEqual(original.read_bytes(), EMPTY)
                self.assertEqual([p.read_bytes() for p in root.glob('*.tmp')], [b'externo'])

    def test_missing_link_is_not_success(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            with patch.object(workspace_output.os, 'link', return_value=None):
                with self.assertRaises(OSError):
                    workspace_output.publish_new(EMPTY, root / 'resultado')
            self.assertEqual(list(root.iterdir()), [])

    def test_actual_publication_and_repeated_call(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            path = root / 'resultado — novo.json'
            workspace_output.publish_new(EMPTY, path)
            self.assertEqual(path.read_bytes(), EMPTY)
            self.assertEqual(list(root.iterdir()), [path])
            with self.assertRaises(FileExistsError):
                workspace_output.publish_new(b'outro', path)
            self.assertEqual(path.read_bytes(), EMPTY)

    def test_cleanup_failure_does_not_remove_published_result(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            path = root / 'resultado.json'
            with patch.object(Path, 'unlink', side_effect=OSError('limpeza simulada')):
                with self.assertRaises(OSError):
                    workspace_output.publish_new(EMPTY, path)
            self.assertEqual(path.read_bytes(), EMPTY)
            temporary = list(root.glob('.biolab-output-*.tmp'))
            self.assertEqual(len(temporary), 1)
            self.assertEqual(temporary[0].read_bytes(), EMPTY)

    def test_real_notebook_and_dossier_cli_do_not_overwrite(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            source, second = root / 'caderno.json', root / 'segundo.json'
            source.write_bytes(EMPTY)
            second.write_bytes(EMPTY)
            target = root / 'conjunto.json'
            cmd = [sys.executable, '-m', 'scripts.workspace_notebook',
                   'merge', '--input', str(source), '--input', str(second)]

            def run(command, path):
                return subprocess.run(command + ['--output', str(path)],
                                      cwd=ROOT, capture_output=True, timeout=30)

            result = run(cmd, target)
            self.assertEqual((result.returncode, result.stdout, result.stderr), (0, b'', b''))
            self.assertEqual(target.read_bytes(), workspace_notebook.merge([EMPTY, EMPTY]))
            for existing in (source, second, target):
                result = run(cmd, existing)
                self.assertEqual((result.returncode, result.stdout), (1, b''))
                self.assertEqual(existing.read_bytes(), EMPTY)
            second.write_bytes(b'null')
            missing = root / 'invalido.json'
            result = run(cmd, missing)
            self.assertEqual((result.returncode, result.stdout), (2, b''))
            self.assertFalse(missing.exists())

            audit = root / 'diagnostico.json'
            report = report_audit.audit([('a2-json', second)])
            audit.write_bytes(report_audit_contract.encode_report(report))
            original = audit.read_bytes()
            command = [sys.executable, '-m', 'scripts.workspace_dossier',
                       '--notebook', str(source), '--audit', str(audit)]
            html = root / 'dossier.html'
            result = run(command, html)
            self.assertEqual((result.returncode, result.stdout, result.stderr), (0, b'', b''))
            self.assertEqual(html.read_bytes(), workspace_dossier.build(EMPTY, audit=original))
            result = run(command, audit)
            self.assertEqual((result.returncode, result.stdout), (1, b''))
            self.assertEqual(audit.read_bytes(), original)
            self.assertEqual(source.read_bytes(), EMPTY)
            self.assertFalse(list(root.glob('.biolab-output-*.tmp')))


if __name__ == '__main__':
    unittest.main()
