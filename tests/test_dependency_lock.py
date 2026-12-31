"""Contrato da resolução Rust revista; não é uma auditoria de vulnerabilidades."""
import copy
from pathlib import Path
import tomllib
import unittest


ROOT = Path(__file__).resolve().parents[1]
REGISTRY = 'registry+https://github.com/rust-lang/crates.io-index'
# Atualizar deliberadamente no mesmo PR que revê Cargo.toml/Cargo.lock.
PACKAGES = [
    dict(name='biolab-core', version='0.1.0', dependencies=['biolab-native-quota', 'winapi-util']),
    dict(name='biolab-native-quota', version='0.1.0'),
    dict(name='winapi-util', version='0.1.11', source=REGISTRY,
         checksum='c2a7b1c03c876122aa43f3020e6c3c3ee5c05081c9a00739faf7503aeba10d22',
         dependencies=['windows-sys']),
    dict(name='windows-link', version='0.2.1', source=REGISTRY,
         checksum='f0805222e57f7521d6a62e36fa9163bc891acd422f971defe97d64e70d0a4fe5'),
    dict(name='windows-sys', version='0.61.2', source=REGISTRY,
         checksum='ae137229bcbd6cdf0f7b80a31df61766145077ddf49416a728b02cb3921ff3fc',
         dependencies=['windows-link']),
]
TARGET = {'cfg(windows)': {'dependencies': {'winapi-util': '=0.1.11'}}}


class DependencyLockTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        with (ROOT / 'Cargo.toml').open('rb') as stream:
            cls.manifest = tomllib.load(stream)
        with (ROOT / 'Cargo.lock').open('rb') as stream:
            cls.lock = tomllib.load(stream)

    def assert_lock_contract(self, lock):
        self.assertEqual(set(lock), {'version', 'package'})
        self.assertEqual(lock['version'], 4)
        # Compara blocos completos e multiplicidade, sem depender da ordem.
        self.assertCountEqual(lock['package'], PACKAGES)

    def assert_manifest_contract(self, manifest):
        self.assertEqual(set(manifest), {'package', 'dependencies', 'target'})
        package = manifest['package']
        self.assertEqual(package['rust-version'], '1.89')
        self.assertEqual(package['edition'], '2021')
        self.assertIs(package['publish'], False)
        self.assertNotIn('build', package)
        self.assertEqual(package['name'], 'biolab-core')
        self.assertEqual(package['version'], '0.1.0')
        self.assertEqual(manifest.get('target'), TARGET)
        self.assertEqual(manifest['dependencies'], {'biolab-native-quota': {'path': 'src/native-quota', 'version': '=0.1.0'}})

    def test_reviewed_lock_and_manifest(self):
        self.assert_lock_contract(self.lock)
        self.assert_manifest_contract(self.manifest)
        with (ROOT / 'rust-toolchain.toml').open('rb') as stream:
            self.assertEqual(tomllib.load(stream), {
                'toolchain': {'channel': '1.100.1', 'profile': 'minimal',
                              'components': ['rustfmt', 'clippy']},
            })

    def test_lock_rejects_graph_source_checksum_and_extra_packages(self):
        for field, value in (
            ('dependencies', ['windows-link']),
            ('source', 'registry+https://example.invalid/index'),
            ('checksum', '0' * 64),
        ):
            with self.subTest(field=field):
                changed = copy.deepcopy(self.lock)
                package = next(p for p in changed['package'] if p['name'] == 'winapi-util')
                package[field] = value
                with self.assertRaises(AssertionError):
                    self.assert_lock_contract(changed)
        changed = copy.deepcopy(self.lock)
        changed['package'].append(copy.deepcopy(changed['package'][0]))
        with self.assertRaises(AssertionError):
            self.assert_lock_contract(changed)

    def test_manifest_rejects_unreviewed_dependency_scopes(self):
        for key, value in (('rust-version', '1.90'), ('edition', '2024'),
                           ('publish', True), ('build', 'other.rs')):
            with self.subTest(key=key):
                changed = copy.deepcopy(self.manifest)
                changed['package'][key] = value
                with self.assertRaises(AssertionError):
                    self.assert_manifest_contract(changed)
        for key in ('dependencies', 'dev-dependencies', 'build-dependencies', 'patch',
                    'workspace', 'replace', 'features', 'cargo-features'):
            with self.subTest(key=key):
                changed = copy.deepcopy(self.manifest)
                changed[key] = {'unexpected': '1'}
                with self.assertRaises(AssertionError):
                    self.assert_manifest_contract(changed)
        changed = copy.deepcopy(self.manifest)
        changed['target']['cfg(unix)'] = copy.deepcopy(TARGET['cfg(windows)'])
        with self.assertRaises(AssertionError):
            self.assert_manifest_contract(changed)
        changed = copy.deepcopy(self.manifest)
        changed['target']['cfg(windows)']['dependencies']['winapi-util'] = '0.1.11'
        with self.assertRaises(AssertionError):
            self.assert_manifest_contract(changed)


if __name__ == '__main__':
    unittest.main()
