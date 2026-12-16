"""Provas da conferência direta e da correspondência exata da fixture A1."""
import copy
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

from scripts import (demo_package, demo_panel, metadata_verify, package_verify,
                     panel_contract)
from scripts.package_format import build_stored_package

ROOT = Path(__file__).resolve().parents[1]
FIXTURES = ROOT / 'tests' / 'fixtures'


def encode(value):
    return json.dumps(value, ensure_ascii=False).encode('utf-8')


def documents():
    references = json.loads((FIXTURES / 'a2-current-v1.json').read_text(encoding='utf-8'))
    comparison = json.loads((FIXTURES / 'panel-comparison-v1.json').read_text(encoding='utf-8'))
    adapter = json.loads((FIXTURES / 'adapter-describe-v1.json').read_text(encoding='utf-8'))
    summary = {'schema_version': 1, 'format_valid': True, 'pair_count': 2,
               'ok': 1, 'rejected': 1, 'request_payload_bytes': 3,
               'response_payload_bytes': 2, 'transport_verified': False,
               'artifact_verified': False, 'execution_authorized': False,
               'review_verified': False}
    return {'references': references, 'comparison': comparison,
            'pair': {'schema_version': 1, 'references': references, 'comparison': comparison},
            'adapter': adapter, 'exchange-summary': summary}


class MetadataVerifyTests(unittest.TestCase):
    def test_existing_contracts_and_no_inference(self):
        for kind, data in documents().items():
            with self.subTest(kind=kind):
                self.assertIsNone(metadata_verify.verify(encode(data), kind))
                for other in metadata_verify.VALIDATORS:
                    if kind != other:
                        with self.assertRaises(ValueError):
                            metadata_verify.verify(encode(data), other)
                for bad in (b'null', b'{"a":1,"a":2}', b'{"a":NaN}', b'\xff'):
                    with self.assertRaises(ValueError):
                        metadata_verify.verify(bad, kind)
        for kind, limit in metadata_verify.LIMITS.items():
            with self.assertRaises(ValueError):
                metadata_verify.verify(b' ' * (limit + 1), kind)

    def test_pair_consistency_and_order(self):
        pair = documents()['pair']
        pair['references']['references'].reverse()
        metadata_verify.verify(encode(pair), 'pair')
        for change in (
                lambda x: x.update(schema_version=True),
                lambda x: x.update(inventory={}),
                lambda x: x['references']['references'][0].update(sha256='c' * 64),
                lambda x: x['references']['references'][0].update(identifier='private-other')):
            altered = copy.deepcopy(pair)
            change(altered)
            with self.assertRaises(ValueError):
                metadata_verify.verify(encode(altered), 'pair')
        # A alteração de digest continua válida isoladamente, mas não no par.
        altered = copy.deepcopy(pair)
        altered['references']['references'][0]['sha256'] = 'c' * 64
        metadata_verify.verify(encode(altered['references']), 'references')
        with self.assertRaises(ValueError):
            metadata_verify.verify(encode(altered), 'pair')

    def test_maximum_union_and_pair_with_long_identifiers(self):
        current = [{'identifier': 'n-' + f'{i:062d}', 'sha256': 'b' * 64}
                   for i in range(256)]
        entries = [{'identifier': row['identifier'], 'state': 'added',
                    'previous_sha256': None, 'current_sha256': row['sha256']} for row in current]
        entries += [{'identifier': 'p-' + f'{i:062d}', 'state': 'removed',
                     'previous_sha256': 'a' * 64, 'current_sha256': None} for i in range(256)]
        common = {'schema_version': 1, 'format_valid': True, 'content_verified': False,
                  'review_verified': False}
        pair = {'schema_version': 1,
                'references': dict(common, reference_count=256, references=current),
                'comparison': dict(common, added=256, removed=256, changed=0, unchanged=0,
                                   entries=entries)}
        for kind, data in (('pair', pair), ('references', pair['references']),
                           ('comparison', pair['comparison'])):
            self.assertLessEqual(len(encode(data)), metadata_verify.LIMITS[kind])
            self.assertIsNone(metadata_verify.verify(encode(data), kind))

    def test_a1_exact_even_when_checksums_recalculated(self):
        original = demo_package.build_package()
        self.assertIsNone(metadata_verify.verify(original, 'a1-fixture'))
        members = package_verify.verified_members(original, 'demo')
        contents = {name: bytes(value) for name, value in members.items()
                    if name != 'SHA256SUMS'}
        for name in contents:
            changed = dict(contents)
            changed[name] += b' '
            rebuilt = build_stored_package('demo', changed)
            # O contrato físico não autentica conteúdo.
            package_verify.verify_package(rebuilt, 'demo')
            with self.assertRaises(ValueError):
                metadata_verify.verify(rebuilt, 'a1-fixture')
        with patch.object(demo_panel, 'render_panel') as renderer:
            with self.assertRaises(ValueError):
                metadata_verify.verify(original[:-1], 'a1-fixture')
            renderer.assert_not_called()

    def test_cli_and_diagnostics_do_not_repeat_inputs(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / 'private-document'
            for kind, payload in [(k, encode(v)) for k, v in documents().items()] + [
                    ('a1-fixture', demo_package.build_package())]:
                path.write_bytes(payload)
                command = [sys.executable, '-m', 'scripts.metadata_verify', kind, str(path)]
                good = subprocess.run(command, cwd=ROOT, capture_output=True, timeout=30)
                self.assertEqual(good.returncode, 0, good.stderr)
                self.assertEqual(good.stderr, b'')
                self.assertNotIn(b'private-', good.stdout)
                self.assertNotIn(b'a' * 64, good.stdout)
                path.write_bytes(b'{"private-value":true}')
                bad = subprocess.run(command, cwd=ROOT, capture_output=True, timeout=30)
                self.assertEqual(bad.returncode, 2)
                self.assertEqual(bad.stdout, b'')
                self.assertNotIn(b'private-', bad.stderr)
                path.unlink()
                missing = subprocess.run(command, cwd=ROOT, capture_output=True, timeout=30)
                self.assertEqual(missing.returncode, 1)
                self.assertEqual(missing.stdout, b'')
                self.assertNotIn(b'private-', missing.stderr)
