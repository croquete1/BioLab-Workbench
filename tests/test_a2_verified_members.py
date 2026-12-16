"""Provas da reutilização de membros depois da conferência integral."""
from io import BytesIO
import json
import unittest
from unittest.mock import patch
from zipfile import ZipFile

from scripts import a2_verify, benchmark_a2_verify as bench, package_verify
from scripts.package_format import build_stored_package, MAX_PACKAGE_BYTES


class VerifiedMembersTests(unittest.TestCase):
    def test_views_are_exact_readonly_and_backed_by_original(self):
        for size in bench.SIZES:
            payload = bench.fixture(size)
            expected = bench.baseline_verify(payload)
            with ZipFile(BytesIO(payload)) as archive:
                members = {name: archive.read(name) for name in archive.namelist()}
            views = package_verify.verified_members(payload, 'metadata')
            self.assertEqual(views.keys(), members.keys())
            for name, view in views.items():
                self.assertIs(view.obj, payload)
                self.assertTrue(view.readonly)
                self.assertEqual(view, members[name])
            self.assertIsNone(package_verify.verify_package(payload, 'metadata'))
            with (patch.object(ZipFile, 'open', side_effect=AssertionError('abertura')),
                  patch.object(ZipFile, 'read', side_effect=AssertionError('leitura'))):
                self.assertEqual(a2_verify.verified_zip_model(payload), expected)

    def test_exact_member_comparison_not_prefix_or_neighbour(self):
        payload = bench.fixture(bench.SIZES[-1])
        verified = package_verify.verified_package(payload, 'metadata')
        with ZipFile(BytesIO(payload)) as archive:
            for name in archive.namelist():
                expected = archive.read(name)
                self.assertEqual(verified.read(name), expected)
                self.assertTrue(verified.equals(name, expected))
                self.assertFalse(verified.equals(name, expected[:-1]))
                self.assertFalse(verified.equals(name, expected + b'X'))
                for offset in (0, len(expected) // 2, len(expected) - 1):
                    mutated = bytearray(expected)
                    mutated[offset] ^= 1
                    self.assertFalse(verified.equals(name, bytes(mutated)))
                # Mesmo um prefixo seguido pelos bytes físicos do membro
                # seguinte não é igualdade do membro validado.
                start = payload.index(expected)
                self.assertFalse(verified.equals(name, payload[start:start + len(expected) + 1]))
        with self.assertRaises(KeyError):
            verified.read('missing')
        with self.assertRaises(KeyError):
            verified.equals('missing', b'')
        # O consumidor não precisa de materializar vistas dos quatro membros.
        with patch.object(package_verify._VerifiedMembers, 'views',
                          side_effect=AssertionError('vistas desnecessárias')):
            self.assertEqual(a2_verify.verified_zip_model(payload), bench.baseline_verify(payload))

    def test_mutable_input_frozen_and_borrower_rejects_it(self):
        payload = bench.fixture(1)
        expected = bench.baseline_verify(payload)
        for mutable in (bytearray(payload), memoryview(bytearray(payload))):
            with self.assertRaises(ValueError):
                package_verify.verified_members(mutable, 'metadata')
            with self.assertRaises(ValueError):
                package_verify.verified_package(mutable, 'metadata')
            self.assertEqual(a2_verify.verified_zip_model(mutable), expected)
        with self.assertRaises(ValueError):
            a2_verify.verified_zip_model(bytearray(MAX_PACKAGE_BYTES + 1))

    def test_invalid_packages_never_reach_model_or_render(self):
        payload = bench.fixture(32)
        views = package_verify.verified_members(payload, 'metadata')
        corrupted = bytearray(payload)
        # O conteúdo HTML é único no pacote. Alterá-lo sem recalcular CRC/hash.
        offset = payload.index(bytes(views['relatorio.html']))
        corrupted[offset] ^= 1
        for bad in (bytes(corrupted), payload[:-1], payload + b'X', b'not-zip'):
            with (patch.object(a2_verify, 'verify_json') as decode,
                  patch.object(a2_verify, 'render_report') as render):
                with self.assertRaises(ValueError):
                    a2_verify.verified_zip_model(bad)
                decode.assert_not_called()
                render.assert_not_called()

    def test_recalculated_hashes_do_not_bypass_consistency(self):
        payload = bench.fixture(1)
        members = package_verify.verified_members(payload, 'metadata')
        contents = {name: bytes(value) for name, value in members.items()
                    if name != 'SHA256SUMS'}
        for name in ('LEIA-ME.txt', 'relatorio.html', 'relatorio.json'):
            bad = dict(contents)
            bad[name] += b' '
            rebuilt = build_stored_package('metadata', bad)
            package_verify.verify_package(rebuilt, 'metadata')
            with self.assertRaises(ValueError):
                a2_verify.verified_zip_model(rebuilt)

    def test_benchmark_and_divergence(self):
        for size in bench.SIZES:
            result = bench.benchmark_case(size, samples=31)
            self.assertEqual(set(result['operations']), {'baseline', 'borrowed'})
            for metric in result['operations'].values():
                self.assertGreaterEqual(metric['p95_ns'], metric['median_ns'])
                self.assertGreaterEqual(metric['peak_traced_bytes'], 0)
            print('A2_VERIFY_BENCHMARK ' + json.dumps(result, sort_keys=True))
        with patch.object(a2_verify, 'verified_zip_model', return_value={}):
            with self.assertRaises(RuntimeError):
                bench.benchmark_case(1, 1)
        for args in ((0, 1), (257, 1), (1, 0), (1, 32)):
            with self.assertRaises(ValueError):
                bench.benchmark_case(*args)
