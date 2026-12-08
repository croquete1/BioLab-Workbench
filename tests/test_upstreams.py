import unittest
from pathlib import Path
from scripts.check_upstreams import (
    EXPECTED_LICENSE_BLOBS, EXPECTED_SHAS, HEADER, LICENSE_BLOB_HEADER,
    LICENSE_BLOB_SECTION, REPOS, TABLE_HEADER, SUMMARY_HEADER, SUMMARY_NAMES,
    SUMMARY_LABELS, validate, validate_document,
)


def fixture():
    rows = [HEADER, '', TABLE_HEADER, '|---|---|---|']
    for name, repo in REPOS.items():
        sha = EXPECTED_SHAS[name]
        path = {'RDKit': 'license.txt', 'GROMACS': 'COPYING',
                'OpenMM': 'docs-source/licenses/Licenses.txt'}.get(name, 'LICENSE')
        label = {'DeepMol': 'BSD-2-Clause', 'Mol*': 'MIT',
                 'RDKit': 'BSD-3-Clause', 'GROMACS': 'LGPL-2.1 (texto COPYING)',
                 'OpenMM': 'Licenciamento misto, MIT/LGPL e componentes',
                 'TDC (código)': 'MIT'}.get(name, 'Apache-2.0')
        caveat = {'MedGemma (código)': '; não abrange automaticamente pesos',
                  'TDC (código)': '; não abrange automaticamente datasets'}.get(name, '')
        rows.append(f'| {name} | `{sha}` | [{label}](https://github.com/{repo}/blob/{sha}/{path}){caveat} |')
    return '\n'.join(rows)


class UpstreamTests(unittest.TestCase):
    def test_repository_snapshot(self):
        root = Path(__file__).resolve().parents[1]
        self.assertEqual(validate_document((root / "docs/UPSTREAMS.md").read_text(encoding="utf-8")), 11)

    def test_complete(self):
        self.assertEqual(validate(fixture()), 11)

    def test_missing(self):
        with self.assertRaises(ValueError):
            validate(fixture().rsplit('\n', 1)[0])

    def test_duplicate(self):
        data = fixture()
        with self.assertRaises(ValueError):
            validate(data + '\n' + data.splitlines()[-1])

    def test_mismatched_sha(self):
        with self.assertRaises(ValueError):
            validate(fixture().replace('/blob/' + EXPECTED_SHAS['DrugClaw'], '/blob/' + 'b' * 40, 1))

    def test_coordinated_sha_change_rejected_for_every_candidate(self):
        # Alterar a coluna e a ligação em conjunto não autoriza uma nova fotografia.
        for name, sha in EXPECTED_SHAS.items():
            with self.subTest(candidate=name), self.assertRaises(ValueError):
                validate(fixture().replace(sha, 'b' * 40))

    def test_swapped_reviewed_commits_rejected(self):
        first = EXPECTED_SHAS['DrugClaw']
        second = EXPECTED_SHAS['ToolUniverse']
        data = fixture().replace(first, 'z' * 40).replace(second, first)
        with self.assertRaises(ValueError):
            validate(data.replace('z' * 40, second))

    def test_wrong_repository(self):
        with self.assertRaises(ValueError):
            validate(fixture().replace('DrugClaw/DrugClaw/blob/', 'other/project/blob/', 1))

    def test_floating_source(self):
        with self.assertRaises(ValueError):
            validate(fixture().replace('/blob/' + EXPECTED_SHAS['DrugClaw'], '/blob/main', 1))

    def test_unknown_candidate(self):
        with self.assertRaises(ValueError):
            validate(fixture().replace('| DrugClaw |', '| Unknown |', 1))

    def test_duplicate_section(self):
        with self.assertRaises(ValueError):
            validate(fixture() + '\n' + HEADER)

    def test_malformed_row(self):
        with self.assertRaises(ValueError):
            validate(fixture() + '\n| invalid |')

    def test_parent_path(self):
        with self.assertRaises(ValueError):
            validate(fixture().replace('/LICENSE)', '/../LICENSE)', 1))

    def test_license_caveat(self):
        self.assertEqual(validate(fixture()), 11)

    def test_non_license_path_rejected(self):
        with self.assertRaises(ValueError):
            validate(fixture().replace('/LICENSE)', '/README.md)', 1))

    def test_encoded_traversal_rejected(self):
        with self.assertRaises(ValueError):
            validate(fixture().replace('/LICENSE)', '/%2e%2e/LICENSE)', 1))

    def test_wrong_component_license_rejected(self):
        with self.assertRaises(ValueError):
            validate(fixture().replace('/docs-source/licenses/Licenses.txt)', '/LICENSE)', 1))

    def test_url_suffix_rejected(self):
        with self.assertRaises(ValueError):
            validate(fixture().replace('/LICENSE)', '/LICENSE?raw=true)', 1))

    def test_false_license_label_rejected(self):
        with self.assertRaises(ValueError):
            validate(fixture().replace('[Apache-2.0]', '[GPL-3.0]', 1))

    def test_missing_weights_caveat_rejected(self):
        with self.assertRaises(ValueError):
            validate(fixture().replace('; não abrange automaticamente pesos', '', 1))

    def test_missing_dataset_caveat_rejected(self):
        with self.assertRaises(ValueError):
            validate(fixture().replace('; não abrange automaticamente datasets', '', 1))

    def test_unreviewed_claim_rejected(self):
        with self.assertRaises(ValueError):
            validate(fixture().replace('/LICENSE) |', '/LICENSE); dados aprovados |', 1))

    def test_hidden_snapshot_rejected(self):
        for start, end in (('<!--', '-->'), ('```markdown', '```'),
                           ('~~~', '~~~'), ('<pre>', '</pre>'),
                           ('<details>', '</details>')):
            with self.subTest(start=start), self.assertRaises(ValueError):
                validate(start + '\n' + fixture() + '\n' + end)

    def test_discontinuous_table_rejected(self):
        rows = fixture().splitlines()
        for index in (4, 5, len(rows) - 1):
            with self.subTest(index=index), self.assertRaises(ValueError):
                validate('\n'.join(rows[:index] + [''] + rows[index:]))

    def test_table_requires_blank_line_before_header(self):
        with self.assertRaises(ValueError):
            validate(fixture().replace(HEADER + '\n\n', HEADER + '\n'))

    def test_invalid_heading_cannot_hide_extra_row(self):
        data = fixture()
        with self.assertRaises(ValueError):
            validate(data + '\n#not-a-heading\n' + data.splitlines()[-1])

    def test_real_heading_and_trailing_blank_lines_accepted(self):
        self.assertEqual(validate(fixture() + '\n\n### Pendências\nTexto'), 11)


def full_fixture():
    rows = ['# Inventário', '', SUMMARY_HEADER, '|---|---|---|---|']
    for name, repo in REPOS.items():
        rows.append(f'| [{SUMMARY_NAMES[name]}](https://github.com/{repo}) | {SUMMARY_LABELS[name]} | Proposta | Gate |')
    rows.extend(['', fixture(), '', LICENSE_BLOB_SECTION, '', LICENSE_BLOB_HEADER, '|---|---|---|'])
    for name, blob in EXPECTED_LICENSE_BLOBS.items():
        rows.append(f'| {name} | `{blob}` | Documento observado. |')
    return '\n'.join(rows)


class LicenseBlobTests(unittest.TestCase):
    def test_complete_document_accepts_shared_license_blob(self):
        self.assertEqual(validate_document(full_fixture()), 11)

    def test_missing_blob_table_rejected(self):
        with self.assertRaises(ValueError):
            validate_document(fixture())

    def test_each_changed_blob_rejected(self):
        for name, blob in EXPECTED_LICENSE_BLOBS.items():
            with self.subTest(candidate=name), self.assertRaises(ValueError):
                validate_document(full_fixture().replace(f'| {name} | `{blob}` |',
                                                         f'| {name} | `{"0" * 40}` |'))

    def test_missing_and_duplicate_candidate_rejected(self):
        data = full_fixture()
        lines = data.splitlines()
        for changed in ('\n'.join(lines[:-1]), data + '\n' + lines[-1],
                        data + '\n\n' + lines[-1]):
            with self.subTest(length=len(changed)), self.assertRaises(ValueError):
                validate_document(changed)

    def test_discontinuous_blob_table_rejected(self):
        lines = full_fixture().splitlines()
        with self.assertRaises(ValueError):
            validate_document('\n'.join(lines[:-1] + [''] + lines[-1:]))

    def test_duplicate_and_misplaced_headers_rejected(self):
        data = full_fixture()
        for changed in (data + '\n' + LICENSE_BLOB_HEADER,
                        data + '\n' + LICENSE_BLOB_SECTION,
                        data.replace(LICENSE_BLOB_HEADER, '## Outra secção\n\n' + LICENSE_BLOB_HEADER)):
            with self.subTest(length=len(changed)), self.assertRaises(ValueError):
                validate_document(changed)

    def test_valid_table_followed_by_prose_accepted(self):
        self.assertEqual(validate_document(full_fixture() + '\n\nTexto de contexto.'), 11)


class MarkdownLineTests(unittest.TestCase):
    def test_artificial_lines_rejected_in_both_tables(self):
        data = full_fixture()
        for separator in ('\x0b', '\x0c', '\x1c', '\x1d', '\x1e', '\x85', '\u2028', '\u2029'):
            for row in ('| DrugClaw | `' + EXPECTED_SHAS['DrugClaw'],
                        '| DrugClaw | `' + EXPECTED_LICENSE_BLOBS['DrugClaw']):
                with self.subTest(separator=repr(separator), row=row):
                    changed = data.replace('\n' + row, separator + row, 1)
                    self.assertNotEqual(data, changed)
                    with self.assertRaises(ValueError):
                        validate_document(changed)

    def test_conventional_line_endings_accepted(self):
        for separator in ('\n', '\r\n', '\r'):
            with self.subTest(separator=repr(separator)):
                self.assertEqual(validate_document(full_fixture().replace('\n', separator)), 11)


class SummaryTests(unittest.TestCase):
    def test_summary_cannot_disagree_with_reviewed_license(self):
        for name, label in SUMMARY_LABELS.items():
            with self.subTest(candidate=name):
                row = f'| [{SUMMARY_NAMES[name]}](https://github.com/{REPOS[name]}) | {label} |'
                changed = full_fixture().replace(row, row.replace(f' | {label} |', ' | Desconhecida |'), 1)
                self.assertNotEqual(changed, full_fixture())
                with self.assertRaises(ValueError):
                    validate_document(changed)

    def test_wrong_repository_and_missing_caveat_rejected(self):
        data = full_fixture()
        for changed in (
                data.replace('https://github.com/DrugClaw/DrugClaw)', 'https://github.com/other/project)', 1),
                data.replace('Apache-2.0 (código); pesos por rever', 'Apache-2.0', 1),
                data.replace('MIT (código); datasets por rever', 'MIT', 1)):
            self.assertNotEqual(changed, data)
            with self.assertRaises(ValueError):
                validate_document(changed)

    def test_unicode_case_aliases_rejected_in_summary_identity(self):
        data = full_fixture()
        for original, altered in (
                ('https://github.com/molstar/molstar)', 'https://github.com/molſtar/molstar)'),
                ('https://github.com/rdkit/rdkit)', 'https://github.com/rdkit/rdKit)'),
                ('https://github.com/snap-stanford/Biomni)', 'https://github.com/ſnap-stanford/Biomni)'),
                ('[RDKit](https://github.com/rdkit/rdkit)', '[RDKit](https://github.com/rdkit/rdkit)')):
            with self.subTest(altered=altered):
                self.assertEqual(original.casefold(), altered.casefold())
                changed = data.replace(original, altered, 1)
                self.assertNotEqual(changed, data)
                with self.assertRaises(ValueError):
                    validate_document(changed)

    def test_ascii_case_variations_preserved_in_summary(self):
        data = full_fixture()
        for name, repo in REPOS.items():
            project = f'[{SUMMARY_NAMES[name]}](https://github.com/{repo})'
            with self.subTest(candidate=name):
                changed = data.replace(project, project.swapcase(), 1)
                self.assertNotEqual(changed, data)
                self.assertEqual(validate_document(changed), 11)

    def test_summary_rows_and_header_required(self):
        lines = full_fixture().splitlines()
        index = lines.index(SUMMARY_HEADER)
        first = index + 2
        for changed in (
                lines[:index] + lines[index + 1:],
                lines[:first] + lines[first + 1:],
                lines[:first] + [lines[first]] + lines[first:],
                lines[:first + 1] + [''] + lines[first + 1:]):
            with self.assertRaises(ValueError):
                validate_document('\n'.join(changed))

    def test_extra_columns_rejected(self):
        data = full_fixture()
        for changed in (data.replace(' | Proposta | Gate |', ' | Proposta | Gate | Extra |', 1),
                        data.replace(' | Documento observado. |', ' | Documento observado. | Extra |', 1)):
            self.assertNotEqual(changed, data)
            with self.assertRaises(ValueError):
                validate_document(changed)


class DetachedTableRowsTests(unittest.TestCase):
    def test_detached_summary_rows_rejected(self):
        data = full_fixture()
        lines = data.splitlines()
        index = lines.index(SUMMARY_HEADER)
        row = lines[index + 2]
        end = index + 2 + len(REPOS)
        for extra in ('  ' + row, '\t' + row, row[2:-2],
                      '| Projeto | Licença divergente |'):
            with self.subTest(extra=extra), self.assertRaises(ValueError):
                validate_document('\n'.join(lines[:end] + ['', extra] + lines[end:]))

    def test_detached_blob_rows_rejected_even_when_malformed(self):
        data = full_fixture()
        row = data.splitlines()[-1]
        for extra in ('  ' + row, '\t' + row, row[2:-2],
                      '| DrugClaw | blob inválido | Observação |',
                      'DrugClaw | blob inválido | Observação'):
            with self.subTest(extra=extra), self.assertRaises(ValueError):
                validate_document(data + '\n\n' + extra)

    def test_prose_and_separate_section_remain_allowed(self):
        data = full_fixture()
        lines = data.splitlines()
        end = lines.index(SUMMARY_HEADER) + 2 + len(REPOS)
        lines[end:end] = ['', 'Contexto com um único | separador.',
                          '', '## Contexto complementar', '', '| A | B |', '|---|---|', '| a | b |']
        changed = '\n'.join(lines) + '\n\nTexto de contexto.\n\n## Outra secção\n\n| A | B |\n|---|---|\n| a | b |'
        self.assertEqual(validate_document(changed), 11)
