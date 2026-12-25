import os
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from scripts.check_roadmap import git_evidence_verifier, validate
from tests.probe_environment import probe_environment


class FixtureEnvironmentTests(unittest.TestCase):
    def test_simulation_never_rewrites_the_native_environment(self):
        original = os.environ
        with patch.object(os, 'putenv') as put, patch.object(os, 'unsetenv') as unset:
            with self.assertRaisesRegex(ValueError, 'fixture'):
                with probe_environment(GIT_CONFIG_VALUE_0='', GIT_DIR='fixture'):
                    self.assertIsNot(os.environ, original)
                    self.assertEqual(os.getenv('GIT_CONFIG_VALUE_0'), '')
                    self.assertEqual(os.getenv('GIT_DIR'), 'fixture')
                    raise ValueError('fixture')
            self.assertIs(os.environ, original)
            put.assert_not_called()
            unset.assert_not_called()


def fixture():
    return '\n'.join(
        f'## F{phase:02} — Fase\n' + '\n'.join(
            f'- [ ] F{phase:02}.{i} Critério' for i in range(1, 9 if phase == 13 else 4)
        ) for phase in range(14)
    )


class RoadmapTests(unittest.TestCase):
    def setUp(self):
        self.text = fixture()

    def test_repository_structure(self):
        text = (Path(__file__).resolve().parents[1] / 'docs/ROADMAP.md').read_text(encoding='utf-8')
        root = Path(__file__).resolve().parents[1]
        # O teste estrutural usa HEAD; a CLI no CI verifica origin/main.
        closed, total = validate(text, git_evidence_verifier(root, 'HEAD'),
                                 require_summary=True)
        self.assertEqual(total, 47)
        self.assertIn(closed, range(total + 1))

    def test_summary_requires_exact_counts_and_closed_phases(self):
        evidence = 'Evidência: https://github.com/croquete1/BioLab-Workbench/commit/' + 'a' * 40
        text = self.text
        for index in range(1, 4):
            text = text.replace(f'[ ] F00.{index} Critério', f'[x] F00.{index} Critério ' + evidence)
        text = text.replace('[ ] F13.8 Critério', '[x] F13.8 Critério ' + evidence)
        summary = 'Estado desta checklist: **4/47 critérios encerrados; 1/14 fases encerradas (F00)**.'
        seen = []
        self.assertEqual(validate(summary + '\n\n' + text, seen.append, require_summary=True),
                         (4, 47))
        self.assertEqual(seen, ['a' * 40] * 4)
        for changed in (
            summary.replace('4/47', '3/47'),
            summary.replace('4/47', '4/39'),
            summary.replace('1/14', '2/14'),
            summary.replace('1/14', '1/13'),
            summary.replace('(F00)', '(F13)'),
            summary.replace('(F00)', '(F00, F13)'),
            summary + ' texto posterior',
            ' ' + summary,
            summary + '\n' + summary,
            '',
        ):
            with self.subTest(changed=changed):
                seen = []
                with self.assertRaisesRegex(ValueError, 'Resumo de progresso'):
                    validate(changed + '\n\n' + text, seen.append, require_summary=True)
                self.assertEqual(seen, [])
        with self.assertRaisesRegex(ValueError, 'Resumo de progresso'):
            validate(text + '\n' + summary, require_summary=True)
        with self.assertRaisesRegex(ValueError, 'Resumo de progresso'):
            validate(summary.replace('4/47', '3/47') + '\n' + text)

    def test_summary_empty_and_multiple_closed_phases(self):
        summary = 'Estado desta checklist: **0/47 critérios encerrados; 0/14 fases encerradas (nenhuma)**.'
        self.assertEqual(validate(summary + '\n' + self.text, require_summary=True), (0, 47))
        evidence = 'Evidência: https://github.com/croquete1/BioLab-Workbench/commit/' + 'a' * 40
        text = self.text
        for phase in ('F00', 'F13'):
            for index in range(1, 9 if phase == 'F13' else 4):
                text = text.replace(f'[ ] {phase}.{index} Critério',
                                    f'[x] {phase}.{index} Critério ' + evidence)
        summary = 'Estado desta checklist: **11/47 critérios encerrados; 2/14 fases encerradas (F00, F13)**.'
        self.assertEqual(validate(summary + '\n' + text, lambda sha: None, require_summary=True),
                         (11, 47))

    def test_non_markdown_line_separators_rejected(self):
        for separator in ('\x0b', '\x0c', '\x1c', '\x1d', '\x1e', '\x85', '\u2028', '\u2029'):
            with self.subTest(separator=repr(separator)):
                text = self.text.replace('\n- [ ] F00.1', separator + '- [ ] F00.1', 1)
                with self.assertRaises(ValueError):
                    validate(text)

    def test_conventional_line_endings_accepted(self):
        for separator in ('\n', '\r\n', '\r'):
            with self.subTest(separator=repr(separator)):
                self.assertEqual(validate(self.text.replace('\n', separator)), (0, 47))

    def test_initial_structure(self):
        self.assertEqual(validate(self.text), (0, 47))

    def test_f13_requires_all_eight_criteria_in_order(self):
        for changed in (
            self.text.replace('- [ ] F13.8 Critério', ''),
            self.text.replace('F13.8 Critério', 'F13.7 Critério'),
            self.text.replace('F13.8 Critério', 'F13.9 Critério'),
            self.text.replace('F13.7 Critério', 'F13.8 Critério', 1)
                     .replace('- [ ] F13.8 Critério\n- [ ] F13.8 Critério',
                              '- [ ] F13.8 Critério\n- [ ] F13.7 Critério'),
            self.text.split('## F13 — Fase')[0],
        ):
            with self.subTest(changed=changed[-100:]), self.assertRaises(ValueError):
                validate(changed)

    def test_f13_closed_requires_evidence(self):
        with self.assertRaises(ValueError):
            validate(self.text.replace('[ ] F13.8', '[x] F13.8'))
        evidence = 'Evidência: https://github.com/croquete1/BioLab-Workbench/commit/' + 'a' * 40
        seen = []
        text = self.text.replace('[ ] F13.8 Critério', '[x] F13.8 Critério ' + evidence)
        self.assertEqual(validate(text, seen.append), (1, 47))
        self.assertEqual(seen, ['a' * 40])

    def test_checklist_fields_reject_markup_and_invisible_text_before_git(self):
        token = 'Evidência: https://github.com/croquete1/BioLab-Workbench/commit/' + 'a' * 40
        for invalid in (
            '', ' ', '.', '###', '\u034f\ufe0f', '\u115f', '\u200b',
            '&nbsp;', '&#x200B;', '**&nbsp;**', '[&nbsp;][ref]',
            '[&nbsp;](#f01 "ver )")', '[[&nbsp;](#f01)](#f01)',
            '[Guia](<docs/a b.md>)', '`Guia`', '_Guia_', 'Guia **útil**',
        ):
            for original, prefix, suffix in (
                ('F01 — Fase', 'F01 — ', ''),
                ('F01.1 Critério', 'F01.1 ', ''),
                ('[ ] F01.1 Critério', '[x] F01.1 ', ' ' + token),
            ):
                with self.subTest(invalid=invalid, prefix=prefix):
                    checked = []
                    with self.assertRaises(ValueError):
                        validate(self.text.replace(original, prefix + invalid + suffix)
                                 + '\n\n[ref]:\n  #f01', checked.append)
                    self.assertEqual(checked, [])

    def test_plain_fields_keep_product_names_and_notes_keep_markdown(self):
        description = 'Mol*, C# e R & D — revisão 2 (50%).'
        notes = '\n\n**Notas:** [Guia](docs/guia.md) e `código`.\n\n[ref]:\n  #f01'
        text = self.text.replace('F01 — Fase', 'F01 — ' + description)
        text = text.replace('F01.1 Critério', 'F01.1 ' + description)
        self.assertEqual(validate(text + notes), (0, 47))

    def test_visible_plain_description_keeps_canonical_evidence(self):
        proof = 'a' * 40
        text = self.text.replace('[ ] F01.1 Critério',
                                 '[x] F01.1 Mol* aprovado. Evidência: '
                                 'https://github.com/croquete1/BioLab-Workbench/commit/' + proof)
        seen = []
        self.assertEqual(validate(text, seen.append), (1, 47))
        self.assertEqual(seen, [proof])

    def test_plain_fields_keep_unicode_punctuation_and_identifiers(self):
        for visible in (
            'Medição «em vazio»', 'Temperatura de 40 °C', 'Latência ≤ 50 ms',
            'Desvio ± 1 ms', 'Atraso… se necessário', 'Campo task_id',
            'Medição de 40\u00a0ms', 'cafe\u0301_id', '30\u202f°C',
        ):
            with self.subTest(visible=visible):
                text = self.text.replace('F01 — Fase', 'F01 — ' + visible)
                text = text.replace('F01.1 Critério', 'F01.1 ' + visible)
                self.assertEqual(validate(text), (0, 47))

    def test_literal_symbols_do_not_admit_markdown_or_invisible_fillers(self):
        for invalid in (
            'Campo __privado__', 'Campo task__id', 'Campo _id', 'Campo id_',
            'Temperatura \u2800atual', 'Temperatura \u202e40 °C', 'Ação $x$',
            'Campo [Guia](#f01)', 'Medida &deg;C', '± … «»',
        ):
            with self.subTest(invalid=invalid):
                text = self.text.replace('F01.1 Critério', 'F01.1 ' + invalid)
                with self.assertRaises(ValueError):
                    validate(text)

    def test_addresses_belong_in_notes_not_checklist_fields(self):
        token = 'Evidência: https://github.com/croquete1/BioLab-Workbench/commit/' + 'a' * 40
        for address in ('https://example.com/guia', 'http://example.com/docs',
                        'www.example.com/guia', 'docs@example.com',
                        '(docs+qa@exemplo.pt)', 'HTTPS://example.com',
                        'mailto:docs@example.com', 'ftp://example.com/guia',
                        '+qa@example.com', '-qa@example.com'):
            for original, prefix, suffix in (
                ('F01 — Fase', 'F01 — Ver ', ''),
                ('F01.1 Critério', 'F01.1 Ver ', ''),
                ('[ ] F01.1 Critério', '[x] F01.1 Ver ', ' ' + token),
            ):
                with self.subTest(address=address, field=original):
                    seen = []
                    with self.assertRaisesRegex(ValueError, 'endereço'):
                        validate(self.text.replace(original, prefix + address + suffix),
                                 seen.append)
                    self.assertEqual(seen, [])

    def test_ordinary_tokens_and_addresses_in_notes_are_preserved(self):
        text = self.text.replace('F01.1 Critério',
                                 'F01.1 Rever Folding@home, task_id e a versão 1.2.3.')
        for notes in ('\n\nVer https://example.com/guia ou docs@example.com.',
                      '\n\nVer [Guia](https://example.com/guia) ou www.example.com.'):
            with self.subTest(notes=notes):
                self.assertEqual(validate(text + notes), (0, 47))

    def test_duplicate_rejected(self):
        with self.assertRaises(ValueError):
            validate(self.text.replace('F00.2 Critério', 'F00.1 Critério'))

    def test_missing_rejected(self):
        with self.assertRaises(ValueError):
            validate(self.text.replace('- [ ] F00.3 ', '- F00.3 '))

    def test_wrong_phase_rejected(self):
        with self.assertRaises(ValueError):
            validate(self.text.replace('- [ ] F00.3 Critério\n## F01 — Fase', '## F01 — Fase\n- [ ] F00.3 Critério'))

    def test_closed_without_evidence_rejected(self):
        with self.assertRaises(ValueError):
            validate(self.text.replace('[ ] F00.1', '[x] F00.1'))

    def test_progress_with_synthetic_evidence(self):
        # O SHA sintético testa apenas a sintaxe, não constitui evidência.
        evidence = 'Evidência: https://github.com/croquete1/BioLab-Workbench/commit/' + 'a' * 40
        text = self.text.replace('[ ] F00.1 Critério', '[x] F00.1 Critério ' + evidence)
        seen = []
        self.assertEqual(validate(text, seen.append), (1, 47))
        self.assertEqual(seen, ['a' * 40])
        with self.assertRaises(ValueError):
            validate(text)

    def test_malformed_second_evidence_rejected(self):
        evidence = 'Evidência: https://github.com/croquete1/BioLab-Workbench/commit/' + 'a' * 40
        text = self.text.replace('[ ] F00.1 Critério', '[x] F00.1 Critério ' + evidence)
        for suffix in (' Evidência: inválida', ' Evidência : ausente'):
            with self.subTest(suffix=suffix), self.assertRaises(ValueError):
                validate(text.replace(evidence, evidence + suffix), lambda sha: None)

    def test_evidence_must_be_canonical_final_suffix(self):
        reference = ('Evidência: https://github.com/croquete1/BioLab-Workbench/commit/'
                     + 'a' * 40)
        for description in (
                'Critério ' + reference + ' texto posterior',
                'Critério ~~' + reference + ' ~~',
                'Critério `' + reference + ' `',
                'Critério [' + reference + ' ](outro.md)',
                'Critério ' + reference + '?query=1',
                'Critério ' + reference + '#fragmento',
                'Critério ' + reference + ' \\t',  # barra invertida literal, não tabulação
                'Critério ' + reference + '\u00a0',
                'Critério ' + reference + '0',
                'Critério\t' + reference,
                reference):
            seen = []
            with self.subTest(description=description), self.assertRaises(ValueError):
                validate(self.text.replace('[ ] F00.1 Critério',
                                           '[x] F00.1 ' + description), seen.append)
            self.assertEqual(seen, [])
        seen = []
        text = self.text.replace('[ ] F00.1 Critério',
                                 '[x] F00.1 Critério ' + reference + ' \t')
        self.assertEqual(validate(text, seen.append), (1, 47))
        self.assertEqual(seen, ['a' * 40])

    def test_open_criterion_cannot_have_closure_marker(self):
        reference = ('Evidência: https://github.com/croquete1/BioLab-Workbench/commit/'
                     + 'a' * 40)
        closed = self.text.replace('[ ] F00.1 Critério',
                                   '[x] F00.1 Critério ' + reference)
        for suffix in (reference, 'Evidência : pendente'):
            seen = []
            with self.subTest(suffix=suffix), self.assertRaises(ValueError):
                validate(closed.replace('F00.2 Critério', 'F00.2 Critério ' + suffix),
                         seen.append)
            self.assertEqual(seen, [])

    def test_hidden_closed_criterion_rejected(self):
        evidence = 'Evidência: https://github.com/croquete1/BioLab-Workbench/commit/' + 'a' * 40
        row = '- [x] F00.1 Critério ' + evidence
        for start, end in (('<!--', '-->'), ('```', '```'), ('~~~', '~~~'),
                           ('   ```text', '   ```')):
            with self.subTest(start=start):
                hidden = self.text.replace('- [ ] F00.1 Critério',
                                           start + '\n' + row + '\n' + end)
                seen = []
                with self.assertRaises(ValueError):
                    validate(hidden, seen.append)
                self.assertEqual(seen, [])

    def test_raw_html_block_rejected_before_evidence_verification(self):
        evidence = 'Evidência: https://github.com/croquete1/BioLab-Workbench/commit/' + 'a' * 40
        row = '- [x] F00.1 Critério ' + evidence
        # HTML bruto pode impedir que a linha seja apresentada como checkbox.
        for start, end in (('<pre>', '</pre>'), ('<details>', '</details>'),
                           ('<DIV class="example">', '</DIV>'), ('<pre\n>', '</pre>')):
            with self.subTest(start=start):
                hidden = self.text.replace('- [ ] F00.1 Critério',
                                           start + '\n' + row + '\n' + end)
                seen = []
                with self.assertRaises(ValueError):
                    validate(hidden, seen.append)
                self.assertEqual(seen, [])

    def test_inline_raw_html_rejected(self):
        text = self.text.replace('F00.1 Critério', 'F00.1 <span>Critério</span>')
        with self.assertRaises(ValueError):
            validate(text)

    def test_comment_on_evidence_row_rejected(self):
        evidence = 'Evidência: https://github.com/croquete1/BioLab-Workbench/commit/' + 'a' * 40
        hidden = self.text.replace('[ ] F00.1 Critério',
                                   '[x] F00.1 Critério <!-- ' + evidence + ' -->')
        seen = []
        with self.assertRaises(ValueError):
            validate(hidden, seen.append)
        self.assertEqual(seen, [])

    def test_noncanonical_task_rows_rejected(self):
        for row in ('* [x] F00.1 Critério', '+ [X] F00.1 Critério',
                    '  - [x] F00.1 Critério', '1. [x] F00.1 Critério',
                    '2) [ ] F00.1 Critério', '> - [x] F00.1 Critério',
                    '- [x]\tF00.1 Critério', '- [ ] Critério sem ID'):
            with self.subTest(row=row), self.assertRaises(ValueError):
                validate(self.text + '\n' + row)

    def test_malformed_criterion_variants_not_silently_ignored(self):
        reference = ('Evidência: https://github.com/croquete1/BioLab-Workbench/commit/'
                     + 'a' * 40)
        text = self.text.replace('[ ] F00.1 Critério',
                                 '[x] F00.1 Critério ' + reference)
        # Uma linha adicional malformada não pode desaparecer da contagem
        # nem provocar consultas de evidência antes da rejeição estrutural.
        for row in ('- [x]\u00a0F00.1 Critério', '- [x]] F00.1 Critério',
                    '- [x]\u2003F00.1 Critério'):
            seen = []
            with self.subTest(row=row), self.assertRaisesRegex(ValueError, 'Critério mal formatado'):
                validate(text + '\n' + row, seen.append)
            self.assertEqual(seen, [])
        seen = []
        self.assertEqual(validate(text, seen.append), (1, 47))
        self.assertEqual(seen, ['a' * 40])

    def test_invalid_structure_never_queries_evidence(self):
        reference = ('Evidência: https://github.com/croquete1/BioLab-Workbench/commit/'
                     + 'a' * 40)
        text = self.text.replace('[ ] F00.1 Critério',
                                 '[x] F00.1 Critério ' + reference)
        for changed in (text + '\n* [x] F00.1 Critério',
                        text.replace('- [ ] F12.3 Critério', ''),
                        text.replace('[ ] F12.3', '[x] F12.3')):
            seen = []
            with self.subTest(changed=changed[-80:]), self.assertRaises(ValueError):
                validate(changed, seen.append)
            self.assertEqual(seen, [])

    def test_valid_document_verifies_all_evidence_in_order(self):
        prefix = 'Evidência: https://github.com/croquete1/BioLab-Workbench/commit/'
        text = self.text.replace('[ ] F00.1 Critério',
                                 '[x] F00.1 Critério ' + prefix + 'a' * 40)
        text = text.replace('[ ] F12.3 Critério',
                            '[x] F12.3 Critério ' + prefix + 'b' * 40)
        seen = []
        self.assertEqual(validate(text, seen.append), (2, 47))
        self.assertEqual(seen, ['a' * 40, 'b' * 40])

    def test_invalid_checkbox_rejected(self):
        with self.assertRaises(ValueError):
            validate(self.text + '\n- [X] F00.1 Critério')


class GitEvidenceTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name)
        self.git('init', '-q')
        self.git('config', 'user.name', 'Fixture')
        self.git('config', 'user.email', 'fixture@example.invalid')
        self.git('config', 'commit.gpgsign', 'false')
        self.git('commit', '--allow-empty', '-qm', 'main evidence')
        self.main_sha = self.git('rev-parse', 'HEAD')
        self.git('update-ref', 'refs/remotes/origin/main', self.main_sha)
        self.git('checkout', '-qb', 'unmerged')
        self.git('commit', '--allow-empty', '-qm', 'unmerged evidence')
        self.unmerged_sha = self.git('rev-parse', 'HEAD')

    def git(self, *args):
        environment = {
            key: value for key, value in os.environ.items()
            if not key.upper().startswith('GIT_')
        }
        return subprocess.run(
            ['git', '-C', str(self.root), *args],
            check=True, capture_output=True, text=True, timeout=15,
            env=environment,
        ).stdout.strip()

    def roadmap(self, sha):
        return fixture().replace(
            '[ ] F00.1 Critério',
            '[x] F00.1 Critério Evidência: '
            'https://github.com/croquete1/BioLab-Workbench/commit/' + sha,
        )

    def test_existing_main_commit_accepted(self):
        self.assertEqual(validate(self.roadmap(self.main_sha),
                                  git_evidence_verifier(self.root)), (1, 47))

    def test_repeated_evidence_checks_only_cache_success_for_fixed_tip(self):
        verifier = git_evidence_verifier(self.root)
        with patch('scripts.check_roadmap.subprocess.run', wraps=subprocess.run) as run:
            verifier(self.main_sha)
            verifier(self.main_sha)
            self.assertEqual(run.call_count, 2)
            for _ in range(2):
                with self.assertRaises(ValueError):
                    verifier(self.unmerged_sha)
            self.assertEqual(run.call_count, 6)
        self.git('update-ref', 'refs/remotes/origin/main', self.unmerged_sha)
        with self.assertRaises(ValueError):
            verifier(self.unmerged_sha)
        git_evidence_verifier(self.root)(self.unmerged_sha)

    def test_nonexistent_commit_rejected(self):
        with self.assertRaises(ValueError):
            validate(self.roadmap('a' * 40), git_evidence_verifier(self.root))

    def test_partial_shallow_clone_does_not_fetch_missing_evidence(self):
        # O servidor e o clone são descartáveis e locais; a verificação nunca
        # deve contactar sequer o transporte file, ainda que o clone o permita.
        self.git('config', 'uploadpack.allowFilter', 'true')
        self.git('config', 'uploadpack.allowAnySHA1InWant', 'true')
        clone = self.root / 'partial-clone'
        self.git('clone', '-q', '--no-checkout', '--depth=1', '--filter=tree:0',
                 self.root.as_uri(), str(clone))
        self.git('-C', str(clone), 'config', 'protocol.file.allow', 'always')
        objects = clone / '.git' / 'objects'

        def snapshot():
            return {str(path.relative_to(objects)): path.read_bytes()
                    for path in objects.rglob('*') if path.is_file()}

        before = snapshot()
        inherited = {'GIT_ALLOW_PROTOCOL': 'file', 'GIT_NO_LAZY_FETCH': '0',
                     'GIT_TERMINAL_PROMPT': '1', 'GIT_ASKPASS': 'private-helper',
                     'SSH_ASKPASS': 'private-helper', 'SSH_ASKPASS_REQUIRE': 'force'}
        with probe_environment(**inherited), patch(
                'scripts.check_roadmap.subprocess.run', wraps=subprocess.run) as run:
            verifier = git_evidence_verifier(clone, 'HEAD')
            verifier(self.unmerged_sha)
            with self.assertRaises(ValueError):
                verifier(self.main_sha)
            self.assertGreaterEqual(run.call_count, 5)
            for call in run.call_args_list:
                command = call.args[0]
                environment = call.kwargs['env']
                self.assertIn('protocol.allow=never', command)
                self.assertIn('credential.helper=', command)
                self.assertIn('core.askPass=', command)
                self.assertEqual(environment['GIT_ALLOW_PROTOCOL'], '')
                self.assertEqual(environment['GIT_NO_LAZY_FETCH'], '1')
                self.assertEqual(environment['GIT_TERMINAL_PROMPT'], '0')
                self.assertEqual(environment['GIT_ASKPASS'], '')
                self.assertFalse(any(key.upper().startswith('SSH_ASKPASS')
                                     for key in environment))
        self.assertEqual(snapshot(), before)

    def test_unmerged_commit_rejected(self):
        with self.assertRaises(ValueError):
            validate(self.roadmap(self.unmerged_sha),
                     git_evidence_verifier(self.root))

    def test_non_commit_object_rejected(self):
        tree = self.git('rev-parse', 'HEAD^{tree}')
        with self.assertRaises(ValueError):
            validate(self.roadmap(tree), git_evidence_verifier(self.root))

    def test_missing_main_ref_rejected(self):
        with self.assertRaises(ValueError):
            git_evidence_verifier(self.root, 'refs/remotes/origin/missing')

    def test_replace_ref_cannot_authorize_unmerged_commit(self):
        # O commit substituto descende do commit não integrado; a ref main não mudou.
        self.git('commit', '--allow-empty', '-qm', 'replacement fixture')
        replacement = self.git('rev-parse', 'HEAD')
        self.git('replace', self.main_sha, replacement)
        self.assertEqual(self.git('rev-parse', 'refs/remotes/origin/main'), self.main_sha)
        with self.assertRaises(ValueError):
            validate(self.roadmap(self.unmerged_sha), git_evidence_verifier(self.root))
        self.assertEqual(validate(self.roadmap(self.main_sha),
                                  git_evidence_verifier(self.root)), (1, 47))

    def test_inherited_git_dir_cannot_redirect_repository(self):
        other = self.root / 'other'
        other.mkdir()
        self.git('-C', str(other), 'init', '-q')
        self.git('-C', str(other), 'config', 'user.name', 'Fixture')
        self.git('-C', str(other), 'config', 'user.email', 'fixture@example.invalid')
        self.git('-C', str(other), 'config', 'commit.gpgsign', 'false')
        self.git('-C', str(other), 'commit', '--allow-empty', '-qm', 'other evidence')
        foreign_sha = self.git('-C', str(other), 'rev-parse', 'HEAD')
        self.git('-C', str(other), 'update-ref', 'refs/remotes/origin/main', foreign_sha)
        with probe_environment(GIT_DIR=str(other / '.git'), GIT_WORK_TREE=str(other)):
            verifier = git_evidence_verifier(self.root)
            self.assertEqual(validate(self.roadmap(self.main_sha), verifier), (1, 47))
            with self.assertRaises(ValueError):
                validate(self.roadmap(foreign_sha), verifier)

    def test_graft_file_cannot_authorize_unrelated_commit(self):
        unrelated = self.git('commit-tree', 'HEAD^{tree}', '-m', 'independent fixture')
        graft = self.root / '.git' / 'info' / 'grafts'
        graft.parent.mkdir(exist_ok=True)
        graft.write_text(f'{self.main_sha} {unrelated}\n', encoding='ascii')
        verifier = git_evidence_verifier(self.root)
        with self.assertRaises(ValueError):
            validate(self.roadmap(unrelated), verifier)
        self.assertEqual(validate(self.roadmap(self.main_sha), verifier), (1, 47))

    def test_inherited_graft_path_is_ignored(self):
        unrelated = self.git('commit-tree', 'HEAD^{tree}', '-m', 'independent fixture')
        graft = self.root / 'custom-graft'
        graft.write_text(f'{self.main_sha} {unrelated}\n', encoding='ascii')
        with probe_environment(GIT_GRAFT_FILE=str(graft)):
            verifier = git_evidence_verifier(self.root)
            with self.assertRaises(ValueError):
                validate(self.roadmap(unrelated), verifier)
            self.assertEqual(validate(self.roadmap(self.main_sha), verifier), (1, 47))

    def test_parent_repository_discovery_rejected(self):
        child = self.root / 'nested'
        child.mkdir()
        with self.assertRaises(ValueError):
            git_evidence_verifier(child)

    def test_duplicate_reference_rejected(self):
        text = self.roadmap(self.main_sha).replace(
            self.main_sha + '\n', self.main_sha + ' Evidência: '
            'https://github.com/croquete1/BioLab-Workbench/commit/' +
            self.unmerged_sha + '\n', 1)
        with self.assertRaises(ValueError):
            validate(text, git_evidence_verifier(self.root))


if __name__ == '__main__':
    unittest.main()
