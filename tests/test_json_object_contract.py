"""Provas diferenciais do hook JSON partilhado pelos leitores offline."""
import json
import random
import unittest

from scripts.hardware_summary import reject_constant, unique_object


def baseline(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError('campo JSON repetido')
        result[key] = value
    return result


def decode(raw, hook=unique_object):
    return json.loads(raw, object_pairs_hook=hook, parse_constant=reject_constant)


class JsonObjectContractTests(unittest.TestCase):
    def test_order_and_types_preserved(self):
        raw = '{"z":null,"a":true,"":0,"ç":[{},{"b":false,"a":1.5}]}'
        data = decode(raw)
        self.assertEqual(list(data), ['z', 'a', '', 'ç'])
        self.assertIs(data['z'], None)
        self.assertIs(data['a'], True)
        self.assertIs(type(data['']), int)
        self.assertIs(data['ç'][1]['b'], False)
        self.assertEqual(list(data['ç'][1]), ['b', 'a'])
        self.assertEqual(data, decode(raw, baseline))

    def test_equivalent_duplicate_keys_rejected_even_with_equal_values(self):
        for raw in (
                '{"a":1,"a":1}', '{"a":null,"a":false}',
                '{"":0,"":0}', '{"a":{"b":1,"b":2}}',
                '[{"a":1},{"a":1,"a":2}]',
                r'{"a":1,"\u0061":2}',
                r'{"\u00e7":1,"ç":2}',
                r'{"\ud83d\ude00":1,"😀":2}'):
            with self.subTest(raw=raw):
                for hook in (unique_object, baseline):
                    with self.assertRaisesRegex(ValueError, '^campo JSON repetido$'):
                        decode(raw, hook)

    def test_distinct_unicode_keys_not_normalized(self):
        raw = '{"é":1,"é":2,"A":3,"a":4}'
        self.assertEqual(decode(raw), decode(raw, baseline))
        self.assertEqual(len(decode(raw)), 4)

    def test_nested_and_large_documents_match_baseline(self):
        rng = random.Random(277)
        docs = [{}, [], None, True, 17, 'texto',
                {f'key-{index}': index for index in range(10_000)},
                {'jobs': [{'id': index, 'key': f'job-{index}',
                           'adapter_id': 'adapter', 'state': 'queued', 'attempts': 0}
                          for index in range(10_000)]}]
        for _ in range(100):
            keys = rng.sample(range(1000), rng.randrange(50))
            docs.append({str(key): [None, True, {'x': key, 'y': -key}]
                         for key in keys})
        for document in docs:
            raw = json.dumps(document, ensure_ascii=False)
            expected = decode(raw, baseline)
            actual = decode(raw)
            self.assertEqual(actual, expected)
            self.assertEqual(json.dumps(actual, ensure_ascii=False),
                             json.dumps(expected, ensure_ascii=False))

    def test_duplicate_at_boundaries_of_wide_object(self):
        pairs = [f'"key-{index}":{index}' for index in range(10_000)]
        for position in (0, len(pairs) // 2, len(pairs)):
            altered = pairs[:position] + ['"key-0":0'] + pairs[position:]
            with self.assertRaisesRegex(ValueError, '^campo JSON repetido$'):
                decode('{' + ','.join(altered) + '}')

    def test_reject_constant_is_unchanged(self):
        for raw in ('NaN', 'Infinity', '-Infinity', '{"x":NaN}'):
            for hook in (unique_object, baseline):
                with self.assertRaisesRegex(ValueError, '^constante JSON inválida$'):
                    decode(raw, hook)
