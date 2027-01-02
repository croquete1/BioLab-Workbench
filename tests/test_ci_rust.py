"""Provas da validação de relatórios Cargo, sem exigir Rust nos jobs Python."""
from io import BytesIO, RawIOBase, StringIO, TextIOWrapper
from pathlib import Path
import os
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import MagicMock, patch

from scripts import run_ci_rust as ci

QUEUE_PASSED = ci.MIN_PASSED['tests/queue.rs']
QUEUE_HEADER = f"running {QUEUE_PASSED + len(ci.IGNORED['tests/queue.rs'])} tests"


def fixture(platform='linux', *, grow=False):
    floors = ci.MIN_PASSED | (ci.WINDOWS_FLOORS if platform == 'win32' else {})
    required = ci.required_successes(platform)
    lines = []
    for target, floor in floors.items():
        skips = ci.IGNORED.get(target, {})
        path = target.replace('/', '\\') if platform == 'win32' else target
        header = ('Doc-tests ' + target[4:] if target.startswith('doc:') else
                  'Running ' + ('unittests ' if target.startswith('src/') else '') + path + ' (target/fixture)')
        passed = floor + int(grow and target == 'src/lib.rs')
        total = passed + len(skips)
        lines.extend([header, f'running {total} tests'])
        names = sorted(required[target])
        if grow and target == 'src/lib.rs':
            names.append('new_test_fixture')
        lines.extend(f'test {name} ... ok' for name in names)
        for name, reason in skips.items():
            lines.append(f'test {name} ... ignored, {reason}')
        lines.append(f'test result: ok. {passed} passed; 0 failed; {len(skips)} ignored; 0 measured; 0 filtered out; finished in 0.01s')
    return '\n'.join(lines) + '\n'


class RustCITests(unittest.TestCase):
    def test_cli_checks_linux_identity_before_cargo(self):
        # A bateria de confinamento exige IDs Linux não privilegiados e estáveis.
        cases = (
            ((0, 0, 0), (1000, 1000, 1000), False),
            ((1000, 1000, 1000), (0, 0, 0), False),
            ((1000, 1000, 0), (1000, 1000, 1000), False),
            ((1000, 1000, 1000), (1000, 1000, 1001), False),
            ((1000, 1000, 1000), (1000, 1000, 1000), True),
        )
        for uid, gid, allowed in cases:
            with (self.subTest(uid=uid, gid=gid),
                  patch.object(ci.sys, 'platform', 'linux'),
                  patch.object(os, 'getresuid', return_value=uid, create=True),
                  patch.object(os, 'getresgid', return_value=gid, create=True),
                  patch.object(ci.sys, 'stdout', StringIO()) as output,
                  patch.object(ci, 'run_cargo', return_value=0) as cargo):
                self.assertEqual(ci.main(['--toolchain', '1.100.1']), int(not allowed))
                if allowed:
                    cargo.assert_called_once_with('1.100.1')
                    self.assertEqual(output.getvalue(), '')
                else:
                    cargo.assert_not_called()
                    self.assertIn('utilizador Linux sem privilégios', output.getvalue())
                    self.assertNotIn('alvos=', output.getvalue())

        with (patch.object(ci.sys, 'platform', 'linux'),
              patch.object(os, 'getresuid', side_effect=OSError('identity unavailable'), create=True),
              patch.object(ci.sys, 'stdout', StringIO()) as output,
              patch.object(ci, 'run_cargo') as cargo):
            self.assertEqual(ci.main([]), 1)
            cargo.assert_not_called()
            self.assertIn('Cargo não iniciado', output.getvalue())

        with (patch.object(ci.sys, 'platform', 'win32'),
              patch.object(ci, 'run_cargo', return_value=0) as cargo):
            self.assertEqual(ci.main([]), 0)
            cargo.assert_called_once_with(None)

    def test_baselines_and_growth(self):
        for platform in ('linux', 'win32'):
            for grow in (False, True):
                totals = ci.verify_output(fixture(platform, grow=grow), platform)
                self.assertEqual(len(totals), 19)
                self.assertEqual(sum(value[1] for value in totals.values()), 8)
                self.assertEqual(totals['src/lib.rs'][0], (169 if platform == 'linux' else 171) + int(grow))
                self.assertEqual(totals['src/main.rs'], (33, 0))
                self.assertEqual(totals['tests/queue.rs'][0], 63 if platform == 'linux' else 61)
                self.assertEqual(totals['tests/exchange_process.rs'], (58, 0))
                self.assertEqual(totals['tests/exchange_disposable.rs'], (75, 0))
                self.assertEqual(totals['tests/queue_cli.rs'], (84, 0))
                self.assertEqual(totals['tests/scratch_limit.rs'], (1, 0))
                self.assertEqual(totals['tests/recovery.rs'], (54, 0))
                self.assertEqual(totals['tests/recovery_scratch.rs'], (34, 0))
                self.assertEqual(totals['tests/recovery_tracked.rs'], (57 if platform == 'linux' else 56, 0))
                self.assertEqual(totals['tests/workspace.rs'][0], 31 if platform == 'linux' else 29)

    def test_transferred_cases_cannot_be_swapped_between_installations(self):
        for platform in ('linux', 'win32'):
            required = ci.required_successes(platform)
            for original, moved in (('recovery', 'recovery_scratch'),
                                    ('recovery', 'recovery_tracked'),
                                    ('exchange_process', 'exchange_disposable')):
                with self.subTest(platform=platform, moved=moved):
                    first, second = (f"test {min(required['tests/' + key + '.rs'])} ... ok"
                                     for key in (original, moved))
                    report = fixture(platform)
                    self.assertEqual((report.count(first), report.count(second)), (1, 1))
                    swapped = report.replace(first, 'SWAP').replace(second, first).replace('SWAP', second)
                    with self.assertRaisesRegex(ValueError, 'Identidades Rust ausentes'):
                        ci.verify_output(swapped, platform)

    def test_missing_or_reduced_target_cannot_be_compensated(self):
        data = fixture(grow=True)
        names = sorted(ci.required_successes('linux')['src/main.rs'])
        floor = len(names)
        start = data.index('Running unittests src/main.rs')
        end = data.index('Running ', start + 1)
        block = data[start:end].replace(f'test {names[0]} ... ok\n', '').replace(
            f'running {floor} tests', f'running {floor - 1} tests', 1).replace(
            f'{floor} passed;', f'{floor - 1} passed;', 1)
        reduced = data[:start] + block + data[end:]
        with self.assertRaisesRegex(ValueError, 'piso'):
            ci.verify_output(reduced, 'linux')
        start = data.index('Running tests/adapter_cli.rs')
        end = data.index('Running tests/canonical_properties.rs')
        with self.assertRaisesRegex(ValueError, 'ausentes'):
            ci.verify_output(data[:start] + data[end:], 'linux')

    def test_ignored_identity_reason_and_count(self):
        data = fixture()
        missing_queue_benchmark = (
            'test queue_transition_batch_baseline_manual ... ignored, '
            'benchmark manual opt-in, inclui sincronizações reais\n'
        )
        for altered in (data.replace('exchange_log_baseline_manual', 'unexpected'),
                        data.replace('medição manual opt-in', 'outra razão', 1),
                        data.replace('test exchange_log_baseline_manual ... ignored, medição manual opt-in, sem limite temporal em CI partilhado\n', ''),
                        data.replace(missing_queue_benchmark, '')):
            with self.assertRaises(ValueError):
                ci.verify_output(altered, 'linux')

    def test_reject_filtered_or_interleaved_subprocess_reports(self):
        data = fixture()
        for altered in (data.replace('0 filtered out;', '1 filtered out;', 1),
                        data.replace(QUEUE_HEADER, QUEUE_HEADER + '\nrunning 1 test'),
                        data.replace(f'{QUEUE_PASSED} passed;', f'{QUEUE_PASSED} passed; 1 filtered out;'),
                        data.replace(f'test result: ok. {QUEUE_PASSED} passed;',
                                     'test result: oktest second_open_is_refused ... . 1 passed;')):
            self.assertNotEqual(altered, data)
            with self.assertRaises(ValueError):
                ci.verify_output(altered, 'linux')

    def test_malformed_duplicate_and_missing_results(self):
        data = fixture()
        count = ci.MIN_PASSED['src/lib.rs']
        for altered in (data.replace(f'{count} passed;', f'{count - 1} passed;', 1),
                        data.replace('test result: ok.', 'test result: unfamiliar.', 1),
                        data.replace('Running unittests src/main.rs', 'Running unittests src/lib.rs'),
                        data.rsplit('test result:', 1)[0], ''):
            self.assertNotEqual(altered, data)
            with self.assertRaises(ValueError):
                ci.verify_output(altered, 'linux')

    def test_cargo_command_and_failure_propagation(self):
        import tomllib
        from scripts import ci_rust_target
        with patch.object(ci_rust_target.sys, "platform", "linux"):
            for name in ("biolab_core", "queue", "recovery", "recovery_scratch", "recovery_tracked",
                         "exchange_process"):
                binary = f"{name}-0123456789abcdef"
                self.assertEqual(ci_rust_target.test_args(binary, []), ["--test-threads=1"])
                explicit = ["--test-threads=8"]
                self.assertEqual(ci_rust_target.test_args(binary, explicit), explicit)
            for name in ("queue_cli", "exchange_disposable", "scratch_limit", "workspace"):
                self.assertEqual(ci_rust_target.test_args(f"{name}-0123456789abcdef", []), [])
        with patch.object(ci_rust_target.sys, "platform", "win32"):
            self.assertEqual(ci_rust_target.test_args("queue-0123456789abcdef.exe", []), [])
            binary = "exchange_disposable-0123456789abcdef.exe"
            self.assertEqual(ci_rust_target.test_args(binary, []), ["--test-threads=1"])
            self.assertEqual(ci_rust_target.test_args(binary, explicit), explicit)
            self.assertEqual(ci_rust_target.test_args("exchange_process-0123456789abcdef.exe", []), [])
        runner = tomllib.loads(ci.target_runner())['target']['cfg(all())']['runner']
        self.assertEqual(runner, [sys.executable, '-I', '-S', '-B',
                                  str(Path(ci_rust_target.__file__).resolve())])
        with tempfile.TemporaryDirectory() as tmp:
            deps = Path(tmp) / 'build com espaços' / 'deps'
            deps.mkdir(parents=True)
            source = deps / 'recovery-0123456789abcdef'
            source.write_bytes(b'fixture')
            state = deps / '.biolab-state-v1'
            state.mkdir()
            ledger = state / 'biolab-quota-v1.blq'
            ledger.write_bytes(bytes([165]) * 640)
            seen = []

            def execute(command, *, check):
                self.assertFalse(check)
                binary = Path(command[0])
                self.assertEqual(command[1:], ['--exact', 'case'])
                self.assertEqual(binary.read_bytes(), source.read_bytes())
                self.assertEqual(binary.parent.parent, deps)
                self.assertNotIn(binary.parent, seen)
                seen.append(binary.parent)
                (binary.parent / state.name).mkdir()
                return subprocess.CompletedProcess(command, 101)

            with patch.object(ci_rust_target.subprocess, 'run', side_effect=execute):
                for _ in range(2):
                    self.assertEqual(ci_rust_target.run(source, ['--exact', 'case']), 101)
                    self.assertFalse(seen[-1].exists())
                    self.assertEqual(ledger.read_bytes(), bytes([165]) * 640)
                with self.assertRaises(ValueError):
                    ci_rust_target.run(ledger, [])
                deps = Path(tmp) / 'biolab-core' / '0123456789abcdef' / 'out'
                deps.mkdir(parents=True)
                source = deps / source.name
                source.write_bytes(b'fixture')
                self.assertEqual(ci_rust_target.run(source, ['--exact', 'case']), 101)
            self.assertEqual(len(seen), 3)

        for status, output, expected in ((0, fixture(), 0), (0, '', 1), (101, fixture(), 1)):
            stream = StringIO()
            process = MagicMock()
            process.stdout = StringIO(output)
            process.wait.return_value = status
            process.__enter__.return_value = process
            with patch.object(ci.subprocess, 'Popen', return_value=process) as run:
                self.assertEqual(ci.run_cargo('1.89.0', platform='linux', stream=stream), expected)
                run.assert_called_once_with(['cargo', '+1.89.0', 'test', '--locked', '--offline', '--color', 'never',
                                             '--config', ci.target_runner()],
                                            stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                                            encoding='utf-8', errors='replace', bufsize=1)
                process.wait.assert_called_once_with()
                process.kill.assert_not_called()
            self.assertTrue(stream.getvalue().startswith(output))
            if status:
                self.assertIn('CI Rust: versão=1.89.0 cargo=101 teste não identificado', stream.getvalue())
        target = 'tests/scratch_limit.rs'
        name, = ci.required_successes('linux')[target]
        header = f'Running {target} (target/fixture)\n'
        failed = f'test {name} ... FAILED'
        summary = ci._failure_summary(header + failed, 'linux', '1.89.0', 101)
        self.assertEqual(summary, f'CI Rust: versão=1.89.0 cargo=101 alvo={target} teste={name}')
        for log in (failed, header + 'test PRIVATE ... FAILED', header + 'PRIVATE\x85' + failed,
                    header + 'Running tests/PRIVATE.rs (target/fixture)\n' + failed):
            self.assertEqual(ci._failure_summary(log, 'linux', 'PRIVATE', -9),
                             'CI Rust: versão=local cargo=-9 teste não identificado')
        with patch.object(ci.subprocess, 'Popen', side_effect=OSError):
            self.assertEqual(ci.run_cargo(platform='linux', stream=StringIO()), 1)

    def test_unsupported_platform_never_runs_cargo(self):
        with patch.object(ci.subprocess, 'Popen') as run:
            self.assertEqual(ci.run_cargo(platform='darwin', stream=StringIO()), 1)
            run.assert_not_called()

    def test_success_identity_baselines_and_platform_differences(self):
        for platform, expected in (('linux', 713), ('win32', 710)):
            required = ci.required_successes(platform)
            self.assertEqual(set(required), set(ci.MIN_PASSED))
            self.assertEqual(sum(map(len, required.values())), expected)
            floors = ci.MIN_PASSED | (ci.WINDOWS_FLOORS if platform == 'win32' else {})
            self.assertEqual({target: len(names) for target, names in required.items()}, floors)
        self.assertNotEqual(ci.required_successes('linux')['src/lib.rs'],
                            ci.required_successes('win32')['src/lib.rs'])
        ci.validate_baseline()
        common = dict(ci.ci_rust_baseline.COMMON)
        common['src/lib.rs'] = frozenset()
        extra = dict(ci.ci_rust_baseline.LINUX_ONLY)
        extra['tests/unknown.rs'] = frozenset({'test_unknown'})
        overlap = dict(ci.ci_rust_baseline.WINDOWS_ONLY)
        overlap['src/lib.rs'] = ci.ci_rust_baseline.LINUX_ONLY['src/lib.rs']
        skips = {name: dict(values) for name, values in ci.IGNORED.items()}
        skips['tests/queue.rs']['abrupt_queue_child'] = ''
        ignored_success = {name: dict(values) for name, values in ci.IGNORED.items()}
        ignored_success['tests/queue.rs'][next(iter(
            ci.required_successes('linux')['tests/queue.rs']))] = 'fixture'
        for owner, attribute, value in (
                (ci, 'MIN_PASSED', dict(ci.MIN_PASSED, **{'src/lib.rs': 76})),
                (ci, 'WINDOWS_FLOORS', dict(ci.WINDOWS_FLOORS, **{'tests/queue.rs': 37})),
                (ci.ci_rust_baseline, 'COMMON', common),
                (ci.ci_rust_baseline, 'LINUX_ONLY', extra),
                (ci.ci_rust_baseline, 'WINDOWS_ONLY', overlap),
                (ci, 'IGNORED', skips), (ci, 'IGNORED', ignored_success)):
            with (self.subTest(attribute=attribute), patch.object(owner, attribute, value),
                  patch.object(ci.subprocess, 'Popen') as run):
                stream = StringIO()
                self.assertEqual(ci.run_cargo(platform='linux', stream=stream), 1)
                run.assert_not_called()
                self.assertIn('referência de cobertura incoerente', stream.getvalue())
                with self.assertRaises(ValueError):
                    ci.verify_output('', 'win32')

    def test_missing_duplicate_or_replaced_success(self):
        data = fixture()
        first, second = sorted(ci.required_successes('linux')['src/lib.rs'])[:2]
        for altered in (data.replace(f'test {first} ... ok\n', '', 1),
                        data.replace(f'test {first} ... ok', f'test {second} ... ok', 1),
                        data.replace(f'test {first} ... ok', 'test replacement ... ok', 1)):
            with self.assertRaises(ValueError):
                ci.verify_output(altered, 'linux')
        for platform in ('linux', 'win32'):
            reference = fixture(platform)
            for name in ('integrated_queue_observes_quota_and_original_processes_before_publication',
                         'contracts::disposable::shared::live::stops::input::local_input_needs_the_original_owner_attempt_request_and_publication',
                         'contracts::disposable::shared::live::stops::input::a_later_publication_cannot_move_a_local_prefix_to_another_decision',
                         'scratch::review::reopening_checks_the_whole_publication_including_a_nonvisible_record',
                         'retry_waits_for_both_real_process_exit_and_declared_workspace_removal',
                         'contracts::disposable::shared::continuity::a_competing_delivery_lease_blocks_reopening_before_the_first_write',
                         'contracts::disposable::shared::continuity::a_consistent_pair_with_a_replaced_waiting_key_cannot_use_an_old_native_exit',
                         'contracts::disposable::shared::continuity::a_real_submission_after_readiness_survives_the_interruption_and_resume',
                         'contracts::disposable::shared::continuity::a_residual_delivery_blocks_even_the_first_interruption_of_the_watched_batch',
                         'contracts::disposable::shared::continuity::capture::neither_text_nor_a_substituted_copy_can_authorize_the_first_write',
                         'contracts::disposable::shared::continuity::capture::the_original_exit_is_required_both_for_the_copy_and_to_resume_the_remaining_step',
                         'contracts::disposable::shared::continuity::reopening_before_retry_still_requires_the_siblings_observed_at_readiness',
                         'contracts::disposable::shared::live::reconcile::a_new_tree_reading_cannot_extend_the_original_delivery_deadline',
                         'contracts::disposable::shared::live::reconcile::an_exit_witness_without_a_reply_may_end_the_interruption_but_cannot_supply_a_retry',
                         'contracts::disposable::shared::live::reconcile::losing_exclusion_after_exit_does_not_reopen_the_publication_or_spend_the_other_slot',
                         'contracts::disposable::shared::live::reconcile::the_same_exit_number_does_not_transfer_cancellation_to_another_owner_or_attempt',
                         'contracts::disposable::shared::live::reconcile::the_terminated_supervisor_never_accepts_a_second_decision_even_during_cleanup',
                         'queue::scratch::echo::watch::progress::tests::a_new_tail_must_follow_the_existing_ids_and_cannot_create_exhausted_waiting_jobs',
                         'queue::scratch::echo::watch::progress::tests::continuity_matches_the_queue_graph_up_to_the_last_attempt',
                         'queue::storage::checkpoint::tests::creation::a_crash_at_each_creation_boundary_never_exposes_an_unconfirmed_queue',
                         'queue::storage::checkpoint::tests::creation::the_creator_never_upgrades_a_divergent_marker_or_resumes_it_after_reopening',
                         'queue::storage::replacement::initial::tests::changing_the_private_identity_or_bytes_never_publishes_or_removes_them',
                         'queue::storage::replacement::initial::tests::the_initial_name_is_never_overwritten_even_when_it_appears_after_staging',
                         'queue::storage::replacement::initial::tests::the_two_name_interval_is_never_a_readable_file_or_authority_to_delete_other_content',
                         'queue::storage::replacement::tests::a_failed_strict_creation_cannot_be_reinterpreted_as_an_empty_legacy_queue',
                         'contracts::disposable::shared::live::after_loss::a_direct_confirmation_after_loss_does_not_invent_a_second_tree_reading',
                         'contracts::disposable::shared::live::after_loss::after_loss_a_competing_publication_or_foreign_entry_blocks_the_entire_decision',
                         'contracts::disposable::shared::live::after_loss::identical_messages_on_different_channels_cannot_account_for_an_interruption',
                         'contracts::disposable::shared::live::after_loss::replacing_a_reviewed_original_by_the_same_bytes_invalidates_the_exit',
                         'contracts::disposable::shared::live::after_loss::the_final_echo_survives_as_an_observation_but_never_as_a_capture_or_a_retry',
                         'contracts::disposable::shared::live::after_loss::the_original_response_and_the_unchanged_publication_are_both_required_after_loss',
                         'contracts::disposable::shared::live::a_full_echo_with_a_zero_exit_and_no_native_receipt_cannot_free_the_attempt',
                         'contracts::disposable::shared::live::abrupt_witness_loss_at_capacity_reaps_the_entire_tree_without_confirming_delivery',
                         'contracts::limits::the_same_memory_request_fits_alone_but_is_denied_across_the_two_live_processes',
                         'queue::scratch::echo::watch::native::tests::a_valid_receipt_for_another_end_or_another_delivery_never_confirms_the_tree',
                         'queue::scratch::echo::watch::native::tests::tree_receipts_require_the_exact_scope_platform_and_both_resource_readings',
                         'contracts::disposable::shared::live::an_unaccounted_entry_during_the_prefix_stops_delivery_and_preserves_every_reservation',
                         'contracts::disposable::shared::live::stops::losing_both_the_storage_owner_and_the_last_witness_during_a_stop_confirms_no_attempt',
                         'queue::scratch::allocation::tests::the_active_delivery_counts_once_and_cannot_reuse_an_identity_or_another_volume',
                         'queue::scratch::echo::watch::native::tests::a_ready_extent_needs_the_original_volume_a_distinct_index_and_exact_allocation',
                         'contracts::disposable::shared::live::losing_the_armed_witness_before_the_first_byte_leaves_no_descendants_or_confirmation',
                         'a_guard_does_not_authorize_an_identical_queue_with_a_new_lock',
                         'batch::a_divergent_queue_blocks_both_removals_after_observation',
                         'continuity::a_changed_last_record_stops_a_stale_first_outcome',
                         'continuity::a_detached_owner_cannot_overwrite_a_second_owners_recovery',
                         'continuity::a_missing_or_copied_document_is_not_recreated_over_the_original',
                         'continuity::a_new_document_is_not_replaced_by_a_previously_empty_queue',
                         'continuity::a_review_cannot_create_or_repair_missing_files',
                         'continuity::a_review_rejects_replaced_files_and_late_changes_before_interrupting',
                         'continuity::a_separate_legacy_marker_requires_its_exact_contents',
                         'continuity::an_outdated_queue_cannot_confirm_cancellation_or_idempotence',
                         'continuity::an_unexpected_checkpoint_stops_the_simple_owner_and_a_prior_review',
                         'continuity::concurrent_creators_have_one_winner_even_after_it_has_closed',
                         'continuity::empty_fifo_and_interruption_receipts_require_the_current_queue',
                         'continuity::hard_links_never_inherit_recovery_or_a_lock',
                         'continuity::reviewing_a_running_queue_neither_interrupts_nor_keeps_the_lock',
                         'continuity::strict_creation_persists_an_empty_queue_and_preserves_partial_initializations',
                         'queue::tests::a_divergent_candidate_is_preserved_instead_of_confirming_its_original_bytes',
                         'queue::tests::a_replaced_candidate_is_never_published_or_removed_on_failure',
                         'queue::tests::guarded_attempts_share_the_marker_without_retaining_the_lock',
                         'queue::tests::simple_publication_detects_changes_during_sync_and_requires_reopening',
                         'queue::storage::checkpoint::tests::an_impossible_hidden_image_is_preserved_instead_of_settled_on_reopen',
                         'scratch::publication_excludes_file_aliases_and_cross_volume_replacements_in_both_images',
                         'scratch::v2_publication_refuses_impossible_fifo_histories_without_blocking_legacy_diagnosis',
                         'queue::storage::checkpoint::tests::interrupted_retry_and_abandon_report_only_selected_tasks_without_acting_on_them',
                         'scratch::publication_review::append_reports_only_the_new_interval_up_to_ten_thousand_jobs',
                         'scratch::publication_review::both_sides_report_the_same_nonconsecutive_jobs_and_distinct_attempts',
                         'scratch::publication_review::local_publication_observes_one_locked_pair_without_replaying_or_repairing_it',
                         'scratch::publication_review::transitions_preserve_attempts_and_reject_mixed_or_partial_updates',
                         'queue::scratch::echo::shared::a_changed_shared_binding_before_prepare_cannot_be_used_even_after_restoration',
                         'queue::scratch::echo::shared::changed_delivery_during_sync_preserves_both_images_until_a_fresh_reopening',
                         'queue::scratch::echo::shared::reopening_rechecks_the_shared_delivery_directory_after_claiming_slots',
                         'queue::scratch::tests::a_late_directory_entry_stops_reopening_before_interrupting',
                         'queue::scratch::slot::tests::a_shorter_neighbour_blocks_every_delivery_until_reopening',
                         'queue::scratch::slot::tests::exact_delivery_also_requires_an_intact_unused_tail_and_position',
                         'queue::scratch::slot::tests::reservations_require_the_original_volume_directory_and_distinct_objects',
                         'queue::storage::checkpoint::tests::a_changed_hidden_submission_invalidates_a_review_even_when_reports_are_identical',
                         'scratch::review::a_second_owner_can_recover_but_an_older_review_cannot_interrupt_the_new_attempt',
                         'scratch::review::echo_review_keeps_the_profile_and_requires_unchanged_shared_observations',
                         'scratch::review::equal_counts_and_pending_attempts_do_not_cover_a_changed_key_or_slot_listing',
                         'scratch::review::shared_layout_change_stops_a_batch_but_metadata_remains_available_during_delivery',
                         'scratch::review::shared_metadata_loses_its_opening_when_delivery_is_replaced',
                         'queue::storage::replacement::tests::a_rejected_candidate_with_unexpected_bytes_is_preserved_and_stops_selection',
                         'queue::storage::replacement::tests::occupied_names_and_recycled_ids_share_the_original_budget_without_replay',
                         'queue::storage::replacement::tests::recycled_objects_are_held_empty_until_a_distinct_publication_is_ready',
                         'queue::tracked::identities::a_new_batch_cannot_claim_an_existing_object_or_any_part_of_its_storage',
                         'queue::tracked::identities::both_images_reserve_objects_until_release_has_been_published',
                         'tracked::storage::observed_queue_objects_cannot_double_as_retained_folders_or_markers',
                         'history::chain::a_chain_review_requires_two_complete_files_and_never_opens_a_destination',
                         'history::chain::an_exact_extension_and_its_reverse_keep_interruption_cancellation_and_release_steps',
                         'history::chain::equal_final_snapshots_do_not_conceal_reordered_cancellations',
                         'history::chain::ten_thousand_attempts_are_paginated_only_after_both_histories_are_verified',
                         'history::chain::the_complete_original_bytes_matter_even_when_step_counts_and_jobs_match',
                         'hold::impossible_attempts_are_invalid_before_reading_any_archive_or_queue',
                         'tracked::changes::a_pending_review_does_not_prevent_the_owner_from_finishing_an_area',
                         'tracked::changes::an_in_place_marker_timestamp_change_invalidates_the_decision',
                         'tracked::changes::recycling_an_empty_directory_without_a_marker_invalidates_review',
                         'tracked::changes::replacing_a_removed_document_lock_or_marker_abandons_the_pending_decision',
                         'tracked::history::recreating_the_capture_or_destination_after_removal_requires_a_new_decision',
                         'bindings::a_released_object_can_be_reused_in_a_later_snapshot_but_not_while_retained',
                         'bindings::an_ambiguous_live_document_is_never_rewritten_as_an_interruption',
                         'bindings::different_names_cannot_cover_the_same_directory_marker_or_crossed_roles',
                         'bindings::every_page_checks_the_last_claim_and_keeps_stable_groups_at_capacity',
                         'bindings::history_checks_storage_roles_at_each_step_and_distinguishes_devices',
                         'bindings::local_inspection_requires_the_original_lock_and_actual_root_without_opening_areas',
                         'bindings::the_diagnostic_groups_roles_without_returning_object_values_or_authority',
                         'contracts::disposable::shared::loss_decisions_require_the_same_shared_directories_as_the_interrupted_batch',
                         'scratch::review::replacing_any_original_with_equal_bytes_requires_a_fresh_local_review',
                         'scratch::losing_the_scratch_document_does_not_make_its_name_a_new_simple_queue',
                         'simple::missing_busy_incompatible_and_invalid_inputs_leave_no_new_files',
                         'simple::paged_review_still_checks_the_last_of_ten_thousand_jobs',
                         'simple::preview_reports_the_real_fifo_and_interruptions_without_disclosing_keys',
                         'stream::a_changed_simple_queue_preserves_the_last_confirmed_prefix',
                         'custody::cancellation_and_foreign_paths_block_a_batch_after_renewal',
                         'custody::writes_count_each_shared_directory_once_and_never_overwrite',
                         'guarded_release_rejects_a_copied_marker_and_a_repopulated_destination',
                         'stream::invalid_frame_does_not_write_a_prefix_and_permanently_stops_the_stream',
                         'stream::simultaneous_streams_on_one_queue_isolate_cancellation_and_quota',
                         'queue::tests::uncertain_queue_sync_blocks_a_writer_even_when_its_job_did_not_change',
                         'change_cli::scratch::tests::confirming_the_visible_image_is_separate_from_cancelling_attempts',
                         'change_cli::scratch::tests::dropping_the_terminal_before_or_after_confirmation_preserves_the_correct_receipt_status',
                         'change_cli::scratch::tests::operator_reviews_every_page_and_can_abandon_a_subset_after_interruption',
                         'change_cli::scratch::tests::two_writes_are_visible_and_losing_the_race_does_not_repeat_the_change',
                         'contracts::disposable::supervised_recovery::resume_once_after_loss_of_the_storage_process',
                         'queue::storage::checkpoint::tests::decision::a_crash_at_either_write_never_replays_the_decision',
                         'queue::storage::checkpoint::tests::decision::a_refused_second_rename_reports_the_committed_interruption',
                         'scratch::decision::no_text_can_request_retry_or_silently_change_a_different_version',
                         'scratch::decision::the_cli_reviews_a_lost_receipt_without_accepting_the_report_as_a_decision',
                         'scratch::decision::waiting_pages_address_the_initial_and_requeued_versions_without_moving_the_fifo',
                         'scratch::review::session::a_shared_queue_can_be_cancelled_but_a_record_never_supplies_a_witness',
                         'scratch::review::session::losing_the_owner_then_abandoning_a_batch_preserves_other_work_and_counters',
                         'scratch::review::session::refused_or_obsolete_selections_never_interrupt_an_unselected_task',
                         'contracts::custodian::a_full_custodian_can_reconcile_and_reuse_all_slots_but_never_adopt_an_old_key',
                         'contracts::custodian::foreign_return_with_identical_identifiers_refuses_the_whole_publication',
                         'contracts::custodian::incomplete_observation_in_the_last_return_blocks_all_effects_then_allows_cancellation',
                         'contracts::custodian::independent_readers_can_release_frames_and_return_results_in_reverse_order',
                         'contracts::custodian::live_echo_across_reopening_cannot_finish_or_repeat_the_old_delivery',
                         'contracts::custodian::losing_the_custodian_preserves_the_original_area_and_forbids_adoption',
                         'contracts::custodian::unobserved_request_does_not_consume_a_sibling_or_another_owners_files',
                         'contracts::custodian::witness_after_observer_and_supervisor_loss_must_confirm_both_processes',
                         'queue::fixture::custodian::tests::keep_all_originals_until_each_uncertain_publication_is_reopened',
                         'refusal::custodian::refused_publication_after_capture_cannot_replay_or_drop_the_echo',
                         'refusal::custodian::refused_second_removal_keeps_both_guards_for_explicit_continuation',
                         'change_cli::scratch::tests::batch::continuing_a_partial_decision_confirms_only_pending_versions_and_rechecks_the_private_pair',
                         'queue::storage::checkpoint::tests::decision::batch::a_recycled_baseline_is_not_proof_of_replacement_and_a_stale_continuation_never_applies',
                         'scratch::decision::batch::a_continuation_requires_partial_progress_and_rejects_divergence_without_writing',
                         'change_cli::scratch::tests::batch::all_batch_confirmations_precede_the_first_write_and_each_names_the_affected_versions',
                         'change_cli::scratch::tests::batch::interrupted_and_waiting_cancellations_are_confirmed_independently_on_an_idle_queue',
                         'contracts::disposable::shared::batch::cancelled_waiting_prefix_keeps_only_the_watched_retry_for_a_new_review',
                         'contracts::disposable::shared::batch::one_live_witness_settles_only_its_attempt_after_losing_all_shared_reservations',
                         'contracts::disposable::shared::batch::shared_retry_requires_the_original_parent_even_when_both_subdirectories_move_together',
                         'queue::scratch::recovery::comparison::model::forward_model_accepts_only_complete_publication_prefixes_for_every_mixed_decision',
                         'queue::storage::checkpoint::tests::decision::batch::crash_before_or_after_each_phase_only_exposes_a_valid_prefix',
                         'queue::storage::checkpoint::tests::decision::batch::failed_third_write_reports_confirmed_phases_and_preserves_the_remaining_version',
                         'scratch::decision::batch::a_mixed_batch_cannot_smuggle_a_retry_or_omit_a_running_job',
                         'scratch::decision::batch::out_of_order_or_partial_cancellations_never_match_a_confirmed_prefix',
                         'scratch::decision::batch::the_operator_can_identify_remaining_work_without_disclosing_keys_or_replaying_a_phase',
                         'scratch::review::batch::full_selection_rejects_stale_versions_duplicates_and_unrelated_publications',
                         'scratch::review::batch::replacing_a_reviewed_directory_blocks_all_phases_including_the_interruption',
                         'contracts::disposable::shared::outcomes::a_consistent_last_echo_still_requires_the_fixed_input_version_and_compiled_contract',
                         'contracts::disposable::shared::outcomes::a_shared_queue_rejects_an_ok_pair_after_cancellation_or_failed_launch',
                         'contracts::disposable::shared::outcomes::equal_ids_and_payloads_do_not_let_another_queue_supply_a_delivery',
                         'contracts::disposable::shared::outcomes::observed_echo_and_cancellation_reach_the_inventory_with_distinct_native_results',
                         'contracts::disposable::shared::outcomes::reading_external_pairs_does_not_lock_the_owner_or_mix_two_publications',
                         'contracts::disposable::shared::outcomes::rejected_reply_and_valid_echo_with_late_exit_failure_both_keep_the_terminal_failure',
                         'contracts::disposable::shared::outcomes::saved_native_pairs_match_the_cli_without_inventing_a_supervisor_exit_or_duration',
                         'contracts::disposable::shared::live::stops::a_foreign_review_with_the_same_versions_cannot_control_either_child',
                         'contracts::disposable::shared::live::stops::a_live_decision_cannot_be_resent_after_the_owner_disappears',
                         'contracts::disposable::shared::live::stops::a_new_tree_observation_does_not_extend_the_deadline_of_the_first_decision',
                         'contracts::disposable::shared::live::stops::a_proposal_for_another_attempt_or_an_extra_action_never_yields_a_command',
                         'contracts::disposable::shared::live::stops::confirmation_after_owner_loss_requires_cancel_and_the_exact_publication_at_readiness',
                         'contracts::disposable::shared::live::stops::exit_without_the_expected_decision_or_tree_confirmation_never_publishes_any_phase',
                         'contracts::disposable::shared::live::stops::input::the_guard_never_releases_input_after_the_original_deadline',
                         'contracts::disposable::shared::live::stops::input::missing_input_a_foreign_channel_or_a_different_frame_cannot_be_repaired_by_resending',
                         'contracts::disposable::shared::live::stops::input::the_exact_request_does_not_replace_the_missing_running_publication',
                         'contracts::disposable::shared::live::stops::input::a_new_publication_after_input_cannot_replace_the_one_observed_before_the_first_byte',
                         'contracts::disposable::shared::live::stops::identical_exit_codes_from_two_live_supervisors_are_not_exchangeable',
                         'contracts::disposable::shared::live::stops::losing_the_queue_after_the_cancel_signal_can_settle_the_original_exit_without_a_second_command',
                         'contracts::disposable::shared::live::stops::loss_before_deciding_uses_the_same_channels_and_cannot_extend_the_cancellation',
                         'contracts::disposable::shared::live::stops::publication_by_a_different_owner_during_exit_never_supplies_a_stop_receipt',
                         'contracts::disposable::shared::live::stops::the_original_supervisor_stops_after_abrupt_storage_loss_and_preserves_every_sibling',
                         'contracts::disposable::shared::live::stops::the_tree_can_be_observed_again_without_resending_or_republishing_the_stop',
                         'contracts::disposable::shared::live::stops::unrelated_content_in_the_released_delivery_blocks_the_first_write_and_survives',
                         'contracts::disposable::shared::live::stops::the_guard_reviews_a_full_queue_without_recreating_ten_thousand_attempts',
                         'queue::tests::custodied_batch_sync_failure_requires_reopening_without_replaying',
                         'live_second_child_blocks_disposal_of_both_custodied_areas',
                         'batch::a_late_sibling_or_a_replaced_output_preserves_the_other_area',
                         'batch::all_trees_must_be_confirmed_before_any_removal',
                         'loss::supervisor_loss_never_restarts_or_adopts_unclaimed_areas',
                         'batch::cancellation_or_a_new_attempt_blocks_removal_of_the_entire_batch',
                         'batch::failed_publication_after_disposal_requires_fresh_observations',
                         'batch::mixed_openings_never_consume_the_live_prefix',
                         'batch::renewed_absence_is_required_before_deleting_a_pending_sibling',
                         'workspace::writing::tests::failed_sync_after_last_chunk_cannot_complete_or_recover',
                         'partial_output_survives_while_the_process_tree_is_alive_and_never_grants_a_retry',
                         'workspace::writing::tests::short_write_or_sync_failure_only_allows_checked_discard',
                         'workspace::creation::tests::exclusive_open_failure_never_unlinks_a_foreign_marker',
                         'workspace::creation::tests::failed_marker_write_only_discards_a_verified_prefix',
                         'workspace::creation::tests::unexpected_bytes_or_siblings_block_marker_rollback',
                         'workspace::retention::tests::another_process_cannot_reserve_the_root_until_the_last_owner_leaves',
                         'workspace::retention::tests::concurrent_batches_share_one_root_until_each_reservation_is_released',
                         'workspace::tests::original_marker_identity_is_required_even_before_handover',
                         'workspace::removal::tests::unpublished_cleanup_keeps_unexpected_entries_and_copied_markers',
                         'external_custody_survives_supervisor_death_without_exposing_the_output_directory',
                         'interrupted_publication_requires_a_new_observation_of_the_retained_child',
                         'forced_owner_death_preserves_orphan_during_sibling_cleanup',
                         'failed_reopening_does_not_remove_a_live_tree_workspace',
                         'planned_collection_enforces_each_quota_and_refuses_hard_links',
                         'relocated_or_substituted_workspace_never_produces_a_receipt'):
                with self.subTest(platform=platform, name=name):
                    success = f'test {name} ... ok'
                    self.assertEqual(reference.count(success), 1)
                    replaced = reference.replace(success, 'test replacement ... ok')
                    with self.assertRaises(ValueError):
                        ci.verify_output(replaced, platform)

    def test_child_success_must_not_appear_in_outer_report(self):
        data = fixture()
        for name in (
            'relative_queue_child', 'wrong_child', 'abrupt_queue_child', 'queue_kill_child',
            'queue_transition_batch_baseline_manual',
        ):
            altered = data.replace(QUEUE_HEADER, f'{QUEUE_HEADER}\ntest {name} ... ok')
            self.assertNotEqual(altered, data)
            with self.assertRaises(ValueError):
                ci.verify_output(altered, 'linux')

    def test_unexpected_terminal_and_conflicting_ignore(self):
        data = fixture()
        name = sorted(ci.required_successes('linux')['tests/queue.rs'])[0]
        for altered in (data.replace(f'test {name} ... ok', f'test {name} ... FAILED'),
                        data.replace(f'test {name} ... ok', 'test abrupt_queue_child ... ok'),
                        data + 'test stray ... ok\n'):
            with self.assertRaises(ValueError):
                ci.verify_output(altered, 'linux')

    def test_live_output_before_process_exit(self):
        # O filho só termina se o flush do pai publicar a primeira linha.
        child = (
            'import pathlib, sys, time; '
            'ack = pathlib.Path(sys.argv[1]); print("início", flush=True); '
            'deadline = time.monotonic() + 5\n'
            'while not ack.exists() and time.monotonic() < deadline:\n'
            '    time.sleep(0.01)\n'
            'if not ack.exists(): sys.exit(9)\n'
            'print("erro de teste", file=sys.stderr, flush=True)\n'
            'sys.exit(7)\n')
        with tempfile.TemporaryDirectory() as directory:
            ack = Path(directory) / 'ack'

            class AcknowledgingStream(StringIO):
                def flush(self):
                    if self.getvalue().startswith('início\n'):
                        ack.touch()
                    super().flush()

            stream = AcknowledgingStream()
            status, output = ci._run_logged(
                [sys.executable, '-X', 'utf8', '-u', '-c', child, str(ack)], stream)
            self.assertEqual(status, 7)
            self.assertTrue(ack.exists())
            self.assertEqual(output, 'início\nerro de teste\n')
            self.assertEqual(stream.getvalue(), output)

    def test_log_write_failure_stops_direct_child_without_retry(self):
        for failure in ('short', 'write', 'flush'):
            with self.subTest(failure=failure):
                process = MagicMock()
                process.__enter__.return_value = process
                process.stdout = StringIO('primeira linha\nsegunda linha\n')
                process.poll.return_value = None
                stream = MagicMock(spec=StringIO)
                stream.write.return_value = 15 if failure == 'flush' else 1
                if failure == 'write':
                    stream.write.side_effect = OSError('fixture')
                if failure == 'flush':
                    stream.flush.side_effect = OSError('fixture')
                with patch.object(ci.subprocess, 'Popen', return_value=process):
                    self.assertEqual(ci.run_cargo(platform='linux', stream=stream), 1)
                process.kill.assert_called_once_with()
                stream.write.assert_called_once_with('primeira linha\n')

        # Reprodução da escrita binária curta escondida pelo wrapper textual.
        class ShortRaw(RawIOBase):
            def __init__(self):
                self.writes = []
            def writable(self):
                return True
            def write(self, payload):
                self.writes.append(bytes(payload))
                return len(payload) - 1

        raw = ShortRaw()
        wrapper = TextIOWrapper(raw, encoding='utf-8', newline='\n', write_through=True)
        try:
            self.assertEqual(wrapper.write('ação\n'), len('ação\n'))
            raw.writes.clear()
            process = MagicMock()
            process.__enter__.return_value = process
            process.stdout = StringIO('ação\nsegunda linha\n')
            process.poll.return_value = None
            with patch.object(ci.subprocess, 'Popen', return_value=process):
                self.assertEqual(ci.run_cargo(platform='linux', stream=wrapper), 1)
            process.kill.assert_called_once_with()
            process.wait.assert_not_called()
            self.assertEqual(raw.writes, ['ação\n'.encode('utf-8')])
        finally:
            wrapper.detach()
            raw.close()

        with (patch.object(ci.sys, 'stdout', None),
              patch.object(ci.subprocess, 'Popen') as run):
            self.assertEqual(ci.run_cargo(platform='linux'), 1)
            run.assert_not_called()

        # Um wrapper com encoding diferente não altera UTF-8/LF do log.
        binary = BytesIO()
        wrapper = TextIOWrapper(binary, encoding='ascii', newline='\r\n', write_through=True)
        try:
            ci._publish(wrapper, 'ação\n')
            self.assertEqual(binary.getvalue(), 'ação\n'.encode('utf-8'))
        finally:
            wrapper.detach()
            binary.close()

    def test_log_limits_reject_excess_without_accepting_prefix(self):
        # Limites inclusivos de linha e de relatório; margem de um carácter.
        for output, good, published in (
                ('1234567\n123\n', True, '1234567\n123\n'),
                ('12345678', True, '12345678'),
                ('123456789', False, ''),
                ('1234567\n1234\n', False, '1234567\n'),
                ('1234567\n123\nx', False, '1234567\n123\n')):
            with (self.subTest(output=output),
                  patch.object(ci, 'MAX_LINE_CHARS', 8),
                  patch.object(ci, 'MAX_LOG_CHARS', 12)):
                process = MagicMock()
                process.__enter__.return_value = process
                process.stdout = StringIO(output)
                process.poll.return_value = None
                process.wait.return_value = 0
                stream = StringIO()
                with patch.object(ci.subprocess, 'Popen', return_value=process):
                    if good:
                        self.assertEqual(ci._run_logged(['fixture'], stream), (0, output))
                        process.kill.assert_not_called()
                        process.wait.assert_called_once_with()
                    else:
                        self.assertEqual(ci.run_cargo(platform='linux', stream=stream), 1)
                        process.kill.assert_called_once_with()
                        process.wait.assert_not_called()
                        self.assertEqual(stream.getvalue(), published +
                                         'CI Rust: relatório acima dos limites de caracteres.\n')
                        self.assertNotIn('alvos=', stream.getvalue())
                if good:
                    self.assertEqual(stream.getvalue(), published)

        report = fixture()
        self.assertEqual(ci.verify_output(report.replace('\n', '\r\n'), 'linux'),
                         ci.verify_output(report, 'linux'))
        for separator in ('\r', '\v', '\f', '\x1c', '\x1d', '\x1e',
                          '\x85', '\u2028', '\u2029'):
            with self.subTest(separator=repr(separator)), self.assertRaisesRegex(
                    ValueError, 'Separador de linha'):
                ci.verify_output(report.replace('\n', separator, 1), 'linux')
        line_limit = max(map(len, report.splitlines(keepends=True)))
        with (patch.object(ci, 'MAX_LOG_CHARS', len(report)),
              patch.object(ci, 'MAX_LINE_CHARS', line_limit)):
            self.assertEqual(len(ci.verify_output(report, 'linux')), 19)
            with self.assertRaises(ci.LogLimitError):
                ci.verify_output(report + 'x', 'linux')
            with patch.object(ci, 'MAX_LINE_CHARS', line_limit - 1):
                with self.assertRaises(ci.LogLimitError):
                    ci.verify_output(report, 'linux')
            # Nem um relatório válido seguido de excesso pode produzir PASS.
            process = MagicMock()
            process.__enter__.return_value = process
            process.stdout = StringIO(report + 'x')
            process.poll.return_value = None
            stream = StringIO()
            with patch.object(ci.subprocess, 'Popen', return_value=process):
                self.assertEqual(ci.run_cargo(platform='linux', stream=stream), 1)
            process.kill.assert_called_once_with()
            self.assertTrue(stream.getvalue().startswith(report))
            self.assertNotIn('CI Rust: alvos=', stream.getvalue())

        # Filho real, saída sem LF; não esperar um relatório completo para recusar.
        command = [sys.executable, '-u', '-c',
                   'import sys; sys.stdout.write("x" * 4096); sys.stdout.flush()']
        stream = StringIO()
        with (patch.object(ci, 'MAX_LINE_CHARS', 128),
              patch.object(ci, 'MAX_LOG_CHARS', 1024), self.assertRaises(ci.LogLimitError)):
            ci._run_logged(command, stream)
        self.assertEqual(stream.getvalue(), '')

    def test_log_failure_after_exit_does_not_report_success(self):
        process = MagicMock()
        process.__enter__.return_value = process
        process.stdout = StringIO(fixture())
        process.wait.return_value = 0
        stream = StringIO()
        original_write = stream.write

        def write(text):
            if text.startswith('CI Rust: alvos='):
                raise OSError('fixture')
            return original_write(text)

        with (patch.object(ci.subprocess, 'Popen', return_value=process),
              patch.object(stream, 'write', side_effect=write)):
            self.assertEqual(ci.run_cargo(platform='linux', stream=stream), 1)
        process.kill.assert_not_called()
        self.assertNotIn('CI Rust: alvos=', stream.getvalue())
