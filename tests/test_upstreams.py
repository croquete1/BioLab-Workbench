import unittest
from pathlib import Path
from scripts.check_upstreams import HEADER, REPOS, TABLE_HEADER, validate


def fixture():
    rows = [HEADER, '', TABLE_HEADER, '|---|---|---|']
    for name, repo in REPOS.items():
        sha = 'a' * 40
        path = {'RDKit': 'license.txt', 'GROMACS': 'COPYING',
                'OpenMM': 'docs-source/licenses/Licenses.txt'}.get(name, 'LICENSE')
        rows.append(f'| {name} | `{sha}` | [Licença](https://github.com/{repo}/blob/{sha}/{path}) |')
    return '\n'.join(rows)


class UpstreamTests(unittest.TestCase):
    def test_repository_snapshot(self):
        root = Path(__file__).resolve().parents[1]
        self.assertEqual(validate((root / "docs/UPSTREAMS.md").read_text(encoding="utf-8")), 11)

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
            validate(fixture().replace('/blob/' + 'a' * 40, '/blob/' + 'b' * 40, 1))

    def test_wrong_repository(self):
        with self.assertRaises(ValueError):
            validate(fixture().replace('DrugClaw/DrugClaw/blob/', 'other/project/blob/', 1))

    def test_floating_source(self):
        with self.assertRaises(ValueError):
            validate(fixture().replace('/blob/' + 'a' * 40, '/blob/main', 1))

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
        self.assertEqual(validate(fixture().replace('/LICENSE) |', '/LICENSE); dados não aprovados |')), 11)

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
