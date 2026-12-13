"""F12.2 (preparação): pacote de fonte reproduzível, SBOM e SHA256SUMS."""
from hashlib import sha256
from io import BytesIO
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from zipfile import ZIP_STORED, ZipFile

from scripts import release_source

ROOT = Path(__file__).resolve().parents[1]
LOCK = (ROOT / 'Cargo.lock').read_text(encoding='utf-8')


def head_blob(path):
    return subprocess.run(['git', 'show', f'HEAD:{path}'], cwd=ROOT, capture_output=True,
                          check=True).stdout


class ReleaseSourceTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.artifacts = release_source.build_release('HEAD')
        cls.commit = release_source.resolve_commit('HEAD')

    def archive(self):
        name = next(name for name in self.artifacts if name.endswith('-fonte.zip'))
        return name, ZipFile(BytesIO(self.artifacts[name]))

    def test_two_builds_are_byte_identical(self):
        self.assertEqual(release_source.build_release('HEAD'), self.artifacts)
        # Hashes no log para comparar Windows e Linux no mesmo SHA.
        print(f'RELEASE_SOURCE sys={sys.platform} commit={self.commit}\n'
              + self.artifacts['SHA256SUMS'].decode('ascii'), end='', flush=True)

    def test_archive_matches_commit_blobs_not_working_tree(self):
        name, archive = self.archive()
        prefix = name.removesuffix('-fonte.zip')
        tracked = subprocess.run(['git', 'ls-tree', '-r', '--name-only', '-z', 'HEAD'],
                                 cwd=ROOT, capture_output=True, check=True).stdout
        paths = sorted(path.decode('utf-8') for path in tracked.split(b'\0') if path)
        names = [info.filename for info in archive.infolist()]
        self.assertEqual(names, sorted(names, key=lambda item: item.encode('utf-8')))
        self.assertEqual(sorted(names), sorted([f'{prefix}/{path}' for path in paths]
                                               + [f'{prefix}/{release_source.COMMIT_FILE}']))
        for info in archive.infolist():
            self.assertEqual(info.compress_type, ZIP_STORED)
            self.assertEqual(info.date_time, release_source.FIXED_DATE)
            self.assertEqual(info.create_system, 3)
            self.assertIn(info.external_attr >> 16, (0o100644, 0o100755))
        for path in ('Cargo.toml', 'docs/ROADMAP.md', 'scripts/release_source.py'):
            self.assertEqual(archive.read(f'{prefix}/{path}'), head_blob(path))
        self.assertEqual(archive.read(f'{prefix}/{release_source.COMMIT_FILE}'),
                         f'{self.commit}\n'.encode('ascii'))
        self.assertIsNone(archive.testzip())

    def test_checksums_cover_the_other_two_artifacts(self):
        lines = self.artifacts['SHA256SUMS'].decode('ascii').splitlines()
        self.assertEqual(len(lines), 2)
        for line in lines:
            digest, name = line.split('  ')
            self.assertEqual(sha256(self.artifacts[name]).hexdigest(), digest)

    def test_sbom_lists_locked_dependencies_with_declared_licenses(self):
        sbom_name = next(name for name in self.artifacts if name.endswith('.cdx.json'))
        sbom = json.loads(self.artifacts[sbom_name])
        self.assertEqual((sbom['bomFormat'], sbom['specVersion']), ('CycloneDX', '1.6'))
        self.assertNotIn('timestamp', sbom['metadata'])
        self.assertNotIn('serialNumber', sbom)
        root = sbom['metadata']['component']
        self.assertEqual(root['licenses'], [{'license': {'id': 'Apache-2.0'}}])
        self.assertIn({'name': 'biolab:commit', 'value': self.commit}, root['properties'])
        found = {(item['name'], item['version']): item for item in sbom['components']}
        self.assertEqual(set(found), set(release_source.DEPENDENCIES))
        for key, item in found.items():
            self.assertEqual(item['licenses'], [{'expression': release_source.DEPENDENCIES[key][0]}])
            self.assertIn(f'checksum = "{item["hashes"][0]["content"]}"', LOCK)
        graph = {entry['ref']: entry['dependsOn'] for entry in sbom['dependencies']}
        self.assertEqual(graph['pkg:cargo/winapi-util@0.1.11'], ['pkg:cargo/windows-sys@0.61.2'])

    def test_unreviewed_lockfile_changes_are_refused(self):
        build = lambda text: release_source.build_sbom(text, 'biolab-core', '0.1.0',
                                                       'Apache-2.0', 'x' * 40)
        build(LOCK)
        extra = LOCK + ('\n[[package]]\nname = "novo"\nversion = "1.0.0"\nsource = "'
                        + release_source.CRATES_IO + '"\nchecksum = "' + '0' * 64 + '"\n')
        bumped = LOCK.replace('version = "0.1.11"', 'version = "0.1.12"')
        bad_checksum = LOCK.replace('c2a7b1c03c876122', 'zzzzzzzzzzzzzzzz')
        other_source = LOCK.replace(release_source.CRATES_IO, 'git+https://example.invalid/x', 1)
        for name, text in (('pacote novo', extra), ('versão alterada', bumped),
                           ('checksum inválido', bad_checksum), ('outra origem', other_source),
                           ('lockfile v3', LOCK.replace('version = 4', 'version = 3', 1))):
            with self.subTest(case=name), self.assertRaises(ValueError):
                build(text)

    def test_unsupported_tree_entries_are_refused(self):
        blob = '0' * 40
        ok = ('README.md', '100644', 'blob', blob)
        cases = {
            'ligação simbólica': ('link', '120000', 'blob', blob),
            'submódulo': ('sub', '160000', 'commit', blob),
            'espaço no nome': ('a b.md', '100644', 'blob', blob),
            'barra invertida': ('a\\b', '100644', 'blob', blob),
            'componente ..': ('a/../b', '100644', 'blob', blob),
            'não ASCII': ('é.md', '100644', 'blob', blob),
            'nome reservado': (release_source.COMMIT_FILE, '100644', 'blob', blob),
            'só capitalização': ('readme.md', '100644', 'blob', blob),
        }
        release_source.validate_entries([ok])
        for name, entry in cases.items():
            with self.subTest(case=name), self.assertRaises(ValueError):
                release_source.validate_entries([ok, entry])

    def test_invalid_revisions_are_refused_before_git(self):
        for revision in ('--output=x', '', 'a b', 'HEAD:Cargo.toml', 'x' * 200):
            with self.subTest(revision=revision), self.assertRaises(ValueError):
                release_source.resolve_commit(revision)

    def test_real_process_writes_new_directory_only(self):
        with tempfile.TemporaryDirectory(prefix='biolab-release-') as directory:
            output = Path(directory) / 'saida'
            command = [sys.executable, '-m', 'scripts.release_source', '--output', str(output)]
            first = subprocess.run(command, cwd=ROOT, capture_output=True, timeout=120)
            self.assertEqual((first.returncode, first.stderr), (0, b''))
            self.assertEqual(first.stdout, self.artifacts['SHA256SUMS'])
            self.assertEqual({path.name: path.read_bytes() for path in output.iterdir()},
                             self.artifacts)
            # Um diretório existente nunca é reutilizado nem substituído.
            second = subprocess.run(command, cwd=ROOT, capture_output=True, timeout=120)
            self.assertEqual(second.returncode, 1)
            self.assertEqual(second.stdout, b'')


if __name__ == '__main__':
    unittest.main()
