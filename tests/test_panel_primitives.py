"""Provas diferenciais dos validadores partilhados de metadados."""
import copy
import random
import re
import unittest
from unittest.mock import patch

from scripts import panel_contract as pc


class Text(str):
    pass


class Number(int):
    pass


class Mapping(dict):
    pass


class PanelPrimitiveTests(unittest.TestCase):
    def assert_contract(self, check, valid, *args):
        if valid:
            self.assertIsNone(check(*args))
        else:
            with self.assertRaisesRegex(ValueError, 'Metadados declarativos v1 incoerentes'):
                check(*args)

    def test_identifier_and_digest_differential(self):
        rng = random.Random(291)
        values = [None, True, 1, [], {}, '', 'a', '0', '-', '-a', 'a-',
                  'a' * 64, 'a' * 65, '0' * 64, 'A' * 64, 'f' * 64,
                  'é', 'a\n', Text('a'), Text('f' * 64)]
        values.extend(''.join(rng.choices('ab09-fZé\n', k=rng.randrange(90)))
                      for _ in range(5000))
        for value in values:
            identifier = (type(value) is str and
                          re.fullmatch(r'[a-z0-9](?:[a-z0-9-]{0,62}[a-z0-9])?', value) is not None)
            digest = (type(value) is str and re.fullmatch(r'[0-9a-f]{64}', value) is not None
                      and value != '0' * 64)
            self.assert_contract(pc.identity, identifier, value)
            self.assert_contract(pc.digest, digest, value)

    def test_fields_and_counts_strict_types(self):
        for value in ({'a': 1}, {'a': None}, {}, {'a': 1, 'b': 2},
                      Mapping(a=1), None, ['a'], True):
            self.assert_contract(pc.fields, type(value) is dict and value.keys() == {'a'},
                                 value, {'a'})
        for value in (True, False, None, Number(1), 0.0, 256.0, *range(-2, 259)):
            self.assert_contract(pc.count, type(value) is int and 0 <= value <= 256,
                                 value, 256)

    def test_valid_primitives_do_not_call_failure_helper(self):
        with patch.object(pc, 'require', wraps=pc.require) as failure:
            pc.fields({'a': 1}, {'a'})
            pc.identity('fixture-1')
            pc.digest('a' * 64)
            pc.count(0, 256)
            failure.assert_not_called()
            for check, args in ((pc.fields, ({}, {'a'})), (pc.identity, ('-',)),
                                (pc.digest, ('0' * 64,)), (pc.count, (True, 256))):
                with self.assertRaises(ValueError):
                    check(*args)
            self.assertEqual(failure.call_count, 4)

    def test_maximum_manifest_pair_and_preservation(self):
        common = {'schema_version': 1, 'format_valid': True,
                  'content_verified': False, 'review_verified': False}
        references = {**common, 'reference_count': 256, 'references': [
            {'identifier': f'added-{i:03}', 'sha256': f'{i + 1:064x}'} for i in range(256)]}
        comparison = {**common, 'added': 256, 'removed': 256, 'changed': 0, 'unchanged': 0,
                      'entries': [
                          {'identifier': entry['identifier'], 'state': 'added',
                           'previous_sha256': None, 'current_sha256': entry['sha256']}
                          for entry in references['references']] + [
                          {'identifier': f'removed-{i:03}', 'state': 'removed',
                           'previous_sha256': f'{i + 1:064x}', 'current_sha256': None}
                          for i in range(256)]}
        frozen = copy.deepcopy((references, comparison))
        self.assertIsNone(pc.validate_manifest_pair(references, comparison))
        self.assertEqual((references, comparison), frozen)
        for side, field, value in ((0, 'identifier', Text('added-000')),
                                   (0, 'sha256', '0' * 64),
                                   (1, 'state', 'removed'), (1, 'extra', True)):
            left, right = copy.deepcopy(frozen)
            entries = left['references'] if side == 0 else right['entries']
            entries[0][field] = value
            with self.assertRaises(ValueError):
                pc.validate_manifest_pair(left, right)
        left, right = copy.deepcopy(frozen)
        left['references'][0]['sha256'] = 'f' * 64
        with self.assertRaisesRegex(ValueError, 'não coincide'):
            pc.validate_manifest_pair(left, right)
