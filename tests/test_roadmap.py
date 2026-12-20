import os
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from scripts.check_roadmap import git_evidence_verifier, validate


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

    def test_titles_and_descriptions_cannot_be_blank(self):
        for blank in ('', ' ', '\t', '\u00a0', '\u200b', '\ufeff', ' \u2060 '):
            for original, prefix, reason in (
                ('## F01 — Fase', '## F01 — ', 'título'),
                ('- [ ] F01.1 Critério', '- [ ] F01.1 ', 'descrição'),
            ):
                with self.subTest(blank=repr(blank), field=reason):
                    evidence = ('Evidência: https://github.com/croquete1/BioLab-Workbench/commit/'
                                + 'a' * 40)
                    text = self.text.replace('[ ] F00.1 Critério', '[x] F00.1 Critério ' + evidence)
                    seen = []
                    with self.assertRaisesRegex(ValueError, reason):
                        validate(text.replace(original, prefix + blank), seen.append)
                    self.assertEqual(seen, [])

    def test_atx_closing_hashes_do_not_substitute_phase_titles(self):
        for suffix in ('###', ' \t## ', '\u200b ###'):
            with self.subTest(suffix=suffix), self.assertRaisesRegex(ValueError, 'título'):
                validate(self.text.replace('F01 — Fase', 'F01 — ' + suffix))
        for title in ('C#', 'C# ###', 'Classificação\u200d ###'):
            with self.subTest(title=title):
                self.assertEqual(validate(self.text.replace('F01 — Fase', 'F01 — ' + title)),
                                 (0, 47))

    def test_invisible_description_cannot_justify_a_closed_criterion(self):
        reference = ('Evidência: https://github.com/croquete1/BioLab-Workbench/commit/'
                     + 'a' * 40)
        seen = []
        text = self.text.replace('[ ] F00.1 Critério', '[x] F00.1 \u200b ' + reference)
        with self.assertRaisesRegex(ValueError, 'referência de evidência'):
            validate(text, seen.append)
        self.assertEqual(seen, [])

    def test_encoded_or_invisible_text_is_rejected_before_consulting_git(self):
        reference = ('Evidência: https://github.com/croquete1/BioLab-Workbench/commit/'
                     + 'a' * 40)
        for invisible in ('&nbsp;', '&#x200B;', '&#8203;', '&ZeroWidthSpace;',
                          '\u034f', '\ufe0f', '\U000e0100', '\u2800',
                          '\u115f', ' &nbsp;\u034f ', '&#xFE0F;'):
            for original, prefix, suffix, message in (
                ('F01 — Fase', 'F01 — ', '', 'título'),
                ('[ ] F01.1 Critério', '[ ] F01.1 ', '', 'descrição'),
                ('[ ] F01.1 Critério', '[x] F01.1 ', ' ' + reference, 'referência'),
            ):
                with self.subTest(invisible=repr(invisible), field=message):
                    seen = []
                    with self.assertRaisesRegex(ValueError, message):
                        validate(self.text.replace(original, prefix + invisible + suffix),
                                 seen.append)
                    self.assertEqual(seen, [])

    def test_entity_normalization_preserves_visible_text(self):
        for visible in ('&amp;nbsp;', '&nbsp', '&naoexiste;', '&#65;',
                        '&#35;', '&nbsp; Guia', 'A\u034f', 'C#'):
            with self.subTest(visible=visible):
                text = self.text.replace('F01 — Fase', 'F01 — ' + visible + ' ###')
                text = text.replace('F01.1 Critério', 'F01.1 ' + visible)
                self.assertEqual(validate(text), (0, 47))

    def test_empty_inline_markdown_does_not_count_as_text(self):
        reference = ('Evidência: https://github.com/croquete1/BioLab-Workbench/commit/'
                     + 'a' * 40)
        for blank in ('**&nbsp;**', '[&nbsp;](#f01)', '*&#x200B;*',
                      '__**[&nbsp;](guia(a(b)).md)**__',
                      '[**&#x200B;**](#f01 "Rótulo")',
                      '~~&nbsp;~~ ***&#x200B;***', '`\u00a0`',
                      '![&nbsp;](img.png)', '[![&nbsp;](img.png)](#f01)'):
            for original, prefix, suffix, message in (
                ('F01 — Fase', 'F01 — ', '', 'título'),
                ('[ ] F01.1 Critério', '[ ] F01.1 ', '', 'descrição'),
                ('[ ] F01.1 Critério', '[x] F01.1 ', ' ' + reference, 'referência'),
            ):
                with self.subTest(blank=blank, field=message):
                    seen = []
                    with self.assertRaisesRegex(ValueError, message):
                        validate(self.text.replace(original, prefix + blank + suffix),
                                 seen.append)
                    self.assertEqual(seen, [])

    def test_inline_markdown_with_text_or_literals_is_preserved(self):
        for visible in ('**Guia**', '[Guia](#f01)', '[**Guia**](guia(a(b)).md)',
                        '`&nbsp;`', '`**`', r'\*', r'\[&nbsp;](#f01)',
                        '**&nbsp;** com texto', 'C#', '&#42;'):
            with self.subTest(visible=visible):
                text = self.text.replace('F01 — Fase', 'F01 — ' + visible + ' ###')
                text = text.replace('F01.1 Critério', 'F01.1 ' + visible)
                self.assertEqual(validate(text), (0, 47))

    def test_link_titles_are_not_visible_text(self):
        reference = ('Evidência: https://github.com/croquete1/BioLab-Workbench/commit/'
                     + 'a' * 40)
        for link in ('[&nbsp;](#f01 "ver (")', '[&nbsp;](#f01 "ver )")',
                     "[&nbsp;](#f01 'ver )')",
                     r'[&nbsp;](#f01 "ver \" )")',
                     r'[&nbsp;](guia(a(b)).md (ver \)))',
                     r'[&nbsp;](guia\(a\).md "ver )")',
                     '![&nbsp;](img.png "ver )")',
                     '[![&nbsp;](img.png "ver )")](#f01 "ver (")'):
            for original, prefix, suffix, message in (
                ('F01 — Fase', 'F01 — ', '', 'título'),
                ('[ ] F01.1 Critério', '[ ] F01.1 ', '', 'descrição'),
                ('[ ] F01.1 Critério', '[x] F01.1 ', ' ' + reference, 'referência'),
            ):
                with self.subTest(link=link, field=message):
                    seen = []
                    with self.assertRaisesRegex(ValueError, message):
                        validate(self.text.replace(original, prefix + link + suffix),
                                 seen.append)
                    self.assertEqual(seen, [])

    def test_links_keep_visible_labels_and_malformed_markup_literal(self):
        for visible in ('[Guia](#f01 "ver )")', "[Guia](#f01 'ver (')",
                        r'[Guia](guia\(a\).md "ver (")',
                        '[&nbsp;](#f01 "sem fecho)', '[&nbsp;](#f01 "ok"extra)',
                        '[&nbsp;](url com espaços)', '[&nbsp;](#f01 "ver )") Guia'):
            with self.subTest(visible=visible):
                text = self.text.replace('F01 — Fase', 'F01 — ' + visible + ' ###')
                text = text.replace('F01.1 Critério', 'F01.1 ' + visible)
                self.assertEqual(validate(text), (0, 47))

    def test_defined_reference_links_need_a_visible_label(self):
        definitions = '\n\n[Guia Local]: #f01\n[&nbsp;]: #f01'
        for blank in ('[&nbsp;][guia  LOCAL]', '[&#x200B;][Guia Local]', '[&nbsp;][]',
                      '[&nbsp;]', '![&nbsp;][Guia Local]'):
            for original, prefix, reason in (
                ('F01 — Fase', 'F01 — ', 'título'),
                ('F01.1 Critério', 'F01.1 ', 'descrição'),
            ):
                with self.subTest(blank=blank, reason=reason):
                    with self.assertRaisesRegex(ValueError, reason):
                        validate(self.text.replace(original, prefix + blank) + definitions)
        for visible in ('[Guia][Guia Local]', '[&nbsp;][sem definição]'):
            self.assertEqual(validate(self.text.replace('F01.1 Critério', 'F01.1 ' + visible)
                                      + definitions), (0, 47))

    def test_nested_links_leave_outer_markup_as_literal_text(self):
        for visible in ('[[&nbsp;](#f01)](#f01)', '[[&#x200B;](#f01)](#f01)'):
            self.assertEqual(validate(self.text.replace('F01.1 Critério',
                                                        'F01.1 ' + visible)), (0, 47))
        with self.assertRaisesRegex(ValueError, 'descrição'):
            validate(self.text.replace('F01.1 Critério',
                                       'F01.1 [![&nbsp;](img.png)](#f01)'))

    def test_angle_destinations_do_not_disable_the_html_guard(self):
        for visible in ('[Guia](<docs/a b.md>)', '[Guia](<guia curto.md> "ver )")',
                        '[Guia](<docs/a b.md> "ver )"extra)'):
            self.assertEqual(validate(self.text.replace('F01.1 Critério',
                                                        'F01.1 ' + visible)), (0, 47))
        for raw in ('<pre>', '<script src=x>', '[Guia](<guia curto.md>) <pre>',
                    '[<pre>](<guia curto.md>)', '[Guia](<guia curto.md> "<pre>")'):
            with self.subTest(raw=raw), self.assertRaisesRegex(ValueError, 'HTML bruto'):
                validate(self.text.replace('F01.1 Critério', 'F01.1 ' + raw))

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
        return subprocess.run(
            ['git', '-C', str(self.root), *args],
            check=True, capture_output=True, text=True, timeout=15,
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
        with patch.dict(os.environ, inherited), patch(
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
        with patch.dict(os.environ, {'GIT_DIR': str(other / '.git'),
                                     'GIT_WORK_TREE': str(other)}):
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
        with patch.dict(os.environ, {'GIT_GRAFT_FILE': str(graft)}):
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
