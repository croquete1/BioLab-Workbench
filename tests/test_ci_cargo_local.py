"""Limitar a configuração opcional de Cargo aos ajustes medidos no executor local."""
from pathlib import Path
import tomllib
import unittest


ROOT = Path(__file__).resolve().parents[1]


class LocalCargoConfigTests(unittest.TestCase):
    def test_only_disposable_build_limits_and_line_information_are_set(self):
        path = ROOT / 'scripts' / 'ci' / 'cargo-local-linux.toml'
        with path.open('rb') as source:
            config = tomllib.load(source)

        # Cargo também aceita comandos externos e flags de compilação neste ficheiro.
        self.assertEqual(set(config), {'build', 'profile'})
        self.assertIs(type(config['build']['jobs']), int)
        self.assertEqual(config['build'], {'jobs': 2})
        self.assertEqual(set(config['profile']), {'dev', 'test'})
        for profile in config['profile'].values():
            self.assertEqual(profile, {'debug': 'line-tables-only'})
