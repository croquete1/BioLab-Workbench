"""Provas de reconstrução, privacidade e limites da comparação portátil."""
from contextlib import redirect_stderr
from io import StringIO
import json
from pathlib import Path
import tempfile
import unittest

from scripts import catalog_changes as app, catalog_html, catalog_verify
from scripts.catalog_model import encode
from scripts.package_format import MAX_PACKAGE_BYTES, build_stored_package
from scripts.package_verify import verified_package
from tests.test_catalog_changes import side
from tests.test_catalog_process_limits import descriptors, saved_graphics

FIXTURES = Path(__file__).parent / 'fixtures'


def example():
    return descriptors(), {**side(), **saved_graphics()}, side('Windows')


def members(raw):
    package = verified_package(raw, 'catalog')
    return {name: package.read(name) for name in
            ('LEIA-ME.txt', 'entradas.json', 'comparacao.json', 'relatorio.html')}


class CatalogPackageTests(unittest.TestCase):
    def test_exact_outputs_and_private_fields(self):
        items, old, new = example()
        old['inventory']['inventory']['unused'] = 'private-hostname'
        raw = catalog_verify.build(items, old, new, synthetic=True)
        self.assertNotIn(b'private-hostname', raw)
        result = catalog_verify.verify(raw)
        self.assertEqual(result['descriptor_count'], len(items['descriptors']))
        self.assertIs(result['consistent'], True)
        self.assertIs(result['synthetic'], True)
        for key in ('execution_authorized', 'review_verified', 'resources_reserved',
                    'artifact_verified', 'origin_verified', 'same_host_verified', 'chronology_verified'):
            self.assertIs(result[key], False)
        data = members(raw)
        model = app.compare(items, old, new)
        self.assertEqual(data['comparacao.json'], encode(model))
        self.assertEqual(data['relatorio.html'], app.render_html(model, synthetic=True).encode())
        projections = json.loads(data['entradas.json'])
        self.assertEqual(projections['previous']['inventory_kind'], 'process-summary')
        self.assertIsNone(projections['current']['nvidia'])
        self.assertEqual(raw, catalog_verify.build(items, projections['previous'],
                                                  projections['current'], synthetic=True))

    def test_preserves_missing_limits_and_unlimited(self):
        items, old, new = example()
        old['inventory'] = old['inventory']['inventory']
        old['inventory_kind'] = 'inventory'
        new = side()
        new['inventory']['limits']['values']['memory_max_bytes'] = 'max'
        raw = catalog_verify.build(items, old, new)
        self.assertIs(catalog_verify.verify(raw)['synthetic'], False)
        data = members(raw)
        self.assertIn(b'Sem teto', data['relatorio.html'])
        self.assertIn(b'Sem dados', data['relatorio.html'])
        self.assertEqual(json.loads(data['entradas.json'])['previous']['inventory_kind'], 'summary')

    def test_all_members_recomputed_even_with_new_manifest(self):
        data = members(catalog_verify.build(*example()))
        for name in data:
            with self.subTest(name=name), self.assertRaises(ValueError):
                catalog_verify.verify(build_stored_package('catalog', {**data, name: data[name] + b' '}))
        for name, old, new in (('comparacao.json', b'"execution_authorized":false',
                               b'"execution_authorized":true'),
                              ('relatorio.html', b'</main>', b'<script></script></main>'),
                              ('entradas.json', b'"synthetic":false', b'"synthetic":true'),
                              ('entradas.json', b'"schema_version":1', b'"schema_version":true'),
                              ('entradas.json', b'"catalog":', b'"catalog":null,"catalog":'),
                              ('entradas.json', b'"process-summary"', b'"process"'),
                              ('entradas.json', b'"memory_mib":2048', b'"memory_mib":2049')):
            changed = data[name].replace(old, new, 1)
            self.assertNotEqual(data[name], changed)
            with self.subTest(name=name, old=old), self.assertRaises(ValueError):
                catalog_verify.verify(build_stored_package('catalog', {**data, name: changed}))

    def test_invalid_or_unknown_inputs_refused(self):
        data = members(catalog_verify.build(*example()))
        for field, value in (('schema_version', 1.0), ('synthetic', 0), ('scope', 'other'),
                             ('private', 'private-hostname'), ('current', [])):
            contents = json.loads(data['entradas.json'])
            contents[field] = value
            changed = {**data, 'entradas.json': encode(contents)}
            with self.subTest(field=field), self.assertRaises(ValueError):
                catalog_verify.verify(build_stored_package('catalog', changed))
        raw = catalog_verify.build(*example())
        for malformed in (raw[:-1], raw + b'0', b'0' * (MAX_PACKAGE_BYTES + 1), bytearray(raw)):
            with self.assertRaises(ValueError):
                catalog_verify.verify(malformed)

    def test_maximum_descriptor_count_and_excessive_graphics(self):
        items, old, new = example()
        first = items['descriptors'][0]
        items.update(descriptor_count=32, descriptors=[dict(first, adapter_id=f'item-{i:02d}')
                                                     for i in range(32)])
        raw = catalog_verify.build(items, old, new)
        self.assertEqual(catalog_verify.verify(raw)['descriptor_count'], 32)
        html = members(raw)['relatorio.html'].decode('utf-8')
        self.assertIn('<details><summary>Índice dos 32 descritores</summary>', html)
        self.assertEqual(html.count('<a href="#item-'), 32)
        self.assertEqual(html.count('<table>'), 32)
        old.update(saved_graphics(256))
        with self.assertRaises(ValueError):
            catalog_verify.build(items, old, new)

    def test_explicit_output_roundtrip_and_no_overwrite(self):
        args = ['--catalog', str(FIXTURES / 'adapter-catalog-v1.json'), '--format', 'zip', '--synthetic']
        for field, index in (('previous', 1), ('current', 2)):
            args.extend(['--' + field, str(FIXTURES / f'catalog-observation-{index}.json'),
                         '--' + field + '-kind', 'process'])
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp) / 'comparação.zip'
            args.extend(['--output', str(out)])
            self.assertEqual(app.main(args), 0)
            raw = out.read_bytes()
            self.assertTrue(catalog_verify.verify(raw)['consistent'])
            with redirect_stderr(StringIO()):
                self.assertEqual(app.main(args), 1)
            self.assertEqual(raw, out.read_bytes())
            out.write_bytes(raw[:-1])
            with redirect_stderr(StringIO()) as errors:
                self.assertEqual(catalog_verify.main([str(out)]), 2)
            self.assertNotIn(str(out), errors.getvalue())

    def test_binary_units_are_exact_over_the_entire_row(self):
        self.assertEqual(catalog_html._scale('bytes', (2**30, 2**31, None, 0)), (2**30, 'GiB'))
        self.assertEqual(catalog_html._scale('bytes', (2**30, -2**29, 'max')), (2**20, 'MiB'))
        self.assertEqual(catalog_html._scale('bytes', (2**30, 1, None)), (1, 'bytes'))
        self.assertEqual(catalog_html._scale('threads', (2**30,)), (1, 'threads'))
        self.assertEqual(catalog_html.amount(0, signed=True), '0')
