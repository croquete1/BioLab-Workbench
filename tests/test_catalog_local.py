"""CLI do catálogo com inventário local explícito e mensagens por pipe."""
import io
import json
from contextlib import redirect_stderr
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from scripts import adapter_catalog as catalog, hardware_inventory, process_limits
from scripts.exchange_summary import MAX_DESCRIPTION_INPUT
from tests.test_a2_process_limits import FIXTURES, encoded, sample
from tests.test_catalog_process_limits import descriptors
from tests.test_exchange_resources import attempts_doc, description


class Fragments(io.RawIOBase):
    def __init__(self, chunks):
        super().__init__()
        self.chunks = iter(chunks)
        self.pending = b''

    def readable(self):
        return True

    def readinto(self, view):
        chunk = self.pending or next(self.chunks, b'')
        if chunk is None:
            return None
        size = min(len(chunk), len(view))
        view[:size] = chunk[:size]
        self.pending = chunk[size:]
        return size


class CatalogInvocation:
    base = ['--catalog', str(FIXTURES / 'adapter-catalog-v1.json')]
    saved = ['--inventory', str(FIXTURES / 'catalog-observation-1.json'),
             '--inventory-kind', 'process']

    def invoke(self, args, chunks=(), *, text=False):
        errors = io.StringIO()
        with (io.BufferedReader(Fragments(chunks)) as stream, redirect_stderr(errors),
              patch('sys.stdin', SimpleNamespace(buffer=stream)),
              patch.object(catalog, 'publish', return_value=0) as publish):
            code = catalog.main(self.base + args + ([] if text else ['--format', 'json']))
        if code:
            publish.assert_not_called()
            self.assertTrue(errors.getvalue().strip())
            return code
        publish.assert_called_once()
        self.assertEqual(errors.getvalue(), '')
        data, path = publish.call_args.args
        self.assertIsNone(path)
        return data.decode('utf-8') if text else json.loads(data)


class LocalCatalogTests(CatalogInvocation, unittest.TestCase):
    def test_partial_read_needs_confirmed_eof_before_publishing(self):
        raw = encoded(attempts_doc())
        args = self.saved + ['--attempts', '-']
        self.assertEqual(self.invoke(args, [raw, None, None, b'{}']), 1)
        self.assertEqual(self.invoke(args, [None]), 1)
        self.assertEqual(self.invoke(args, [raw, b'{}']), 2)
        complete = raw.ljust(MAX_DESCRIPTION_INPUT)
        self.assertEqual(self.invoke(args, [complete, b' ']), 2)
        self.assertEqual(self.invoke(args, [complete]), self.invoke(args, [bytes([v]) for v in raw]))

    def test_each_local_mode_uses_one_observation_and_the_saved_contract(self):
        for os_name in ('Windows', 'Linux'):
            inventory = sample(os_name)
            for args, chunks, expected in (
                ([], [], catalog.build(descriptors(), inventory, inventory_kind='process')),
                (['--exchange', '-'], [encoded(description())],
                 catalog.compare_exchange(descriptors(), description(), inventory, inventory_kind='process')),
                (['--attempts', '-'], [encoded(attempts_doc())],
                 catalog.compare_attempts(descriptors(), attempts_doc(), inventory, inventory_kind='process')),
            ):
                with (self.subTest(os=os_name, args=args),
                      patch.object(process_limits, 'collect', return_value=inventory) as probe):
                    actual = self.invoke(['--observe-local', *args], chunks)
                    probe.assert_called_once_with(hardware_inventory.inventory)
                    self.assertEqual(actual, expected)
                    self.assertNotIn(b'private-hostname', encoded(actual))
                    self.assertFalse(actual['same_host_verified'] or actual['backend_verified']
                                     or actual['resources_reserved'] or actual['execution_authorized'])

    def test_local_view_marks_limits_of_the_diagnostic_process(self):
        with patch.object(process_limits, 'collect', return_value=sample()):
            for args, chunks in (([], []), (['--attempts', '-'], [encoded(attempts_doc())])):
                view = self.invoke(['--observe-local', *args], chunks, text=True)
                self.assertIn('processo de diagnóstico', view)
                self.assertNotIn('mesma observação guardada', view)
                self.assertNotIn('private-hostname', view)
        with patch.object(process_limits, 'collect') as probe:
            saved = self.invoke(self.saved, text=True)
            self.assertIn('mesma observação guardada', saved)
            self.assertNotIn('processo de diagnóstico', saved)
            probe.assert_not_called()

    def test_invalid_or_incompatible_documents_never_trigger_a_local_probe(self):
        bad = attempts_doc()
        bad['exchange']['descriptor']['artifact_sha256'] = 'f' * 64
        with patch.object(process_limits, 'collect') as probe:
            for chunks, code in (([b'null'], 2), ([encoded(description())], 2),
                                 ([encoded(bad)], 2), ([encoded(attempts_doc()), None, None], 1)):
                self.assertEqual(self.invoke(['--observe-local', '--attempts', '-'], chunks), code)
            self.assertEqual(self.invoke(['--observe-local', '--exchange', '-'], [b'null']), 2)
            probe.assert_not_called()

    def test_conflicting_or_abbreviated_options_never_trigger_a_local_probe(self):
        with patch.object(process_limits, 'collect') as probe:
            for args in ([], self.saved + ['--observe-local'], ['--observe-l'],
                         ['--observe-local', '--inventory-kind', 'summary']):
                with self.subTest(args=args), self.assertRaises(SystemExit) as failure:
                    self.invoke(args)
                self.assertEqual(failure.exception.code, 2)
            probe.assert_not_called()

    def test_unavailable_or_inconsistent_local_data_never_implies_unlimited_capacity(self):
        observation = sample()
        observation['limits'].update(status='unavailable', values=None)
        with patch.object(process_limits, 'collect', return_value=observation):
            report = self.invoke(['--observe-local'])
            for row in report['entries']:
                limits = row['comparison']['process_limits']
                self.assertEqual(limits['limits']['status'], 'unavailable')
                self.assertFalse(limits['effective_capacity_verified'])
            observation['execution_authorized'] = True
            self.assertEqual(self.invoke(['--observe-local']), 2)
        with patch.object(process_limits, 'collect', side_effect=OSError):
            self.assertEqual(self.invoke(['--observe-local']), 1)
