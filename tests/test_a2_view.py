"""Vista A2 derivada de JSON ou ZIP validado e ligada a descrições de fila."""
from base64 import b64encode
from contextlib import redirect_stderr, redirect_stdout
from hashlib import sha256
from io import BytesIO, StringIO, TextIOWrapper
import json
from pathlib import Path
import tempfile
import unittest

from scripts import a2_view as app, metadata_package, metadata_report, queue_recovery
from tests.test_a2_verify import inputs
from tests.test_queue_recovery import AFTER, BEFORE, swapped


class ReaderTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.envelope, self.options = inputs()
        self.options.update(queue_payload=AFTER.read_bytes(), previous_queue_payload=BEFORE.read_bytes())

    def export(self, kind, options=None):
        target = self.root / ('sample.' + kind)
        data = metadata_report.parse_report(
            self.envelope, output_format=kind, **(self.options if options is None else options))
        target.write_bytes(data)
        return target

    def test_export_v1_unchanged_and_reader_deterministic(self):
        package = self.export('zip')
        # Digest do pacote v1 gerado antes da introdução da nova vista.
        self.assertEqual(sha256(package.read_bytes()).hexdigest(),
                         'eb258694e7ef60f7511c8a2999a279744232b81ffc199b84cb01e0e3c3a0426b')
        options = dict(before=BEFORE, after=AFTER, synthetic=True)
        page, status = app.build(package, 'zip', **options)
        self.assertEqual(status, 0)
        self.assertEqual((page, status), app.build(self.export('json'), 'json', **options))
        self.assertIn(b'id="reabertura"', page)
        self.assertIn(b'class="consistent"', page)
        self.assertIn('Exemplo sintético'.encode(), page)
        self.assertIn(b'<span aria-hidden="true">SHA-256 anterior</span>', page)
        self.assertNotIn(b'tabindex="0"', page)
        for word in (b'sample-', b'other-adapter', b'9007199254740991', b'<script', b'http://'):
            self.assertNotIn(word, page)
        style = page.split(b'<style>')[1].split(b'</style>')[0]
        self.assertIn(b"style-src 'sha256-" + b64encode(sha256(style).digest()) + b"'", page)
        self.assertIn(b"default-src 'none'", page)

    def test_no_inference_from_aggregates_alone(self):
        for options in ({}, self.options):
            page, status = app.build(self.export('json', options), 'json')
            self.assertEqual(status, 0)
            self.assertNotIn(b'id="reabertura"', page)
            self.assertNotIn(b'Exemplo sint', page)
            self.assertNotIn(b'Os registos coincidem', page)

    def test_same_totals_but_wrong_comparison_is_refused(self):
        package = self.export('zip')
        changed = self.root / 'changed.json'
        changed.write_text(json.dumps(swapped(json.loads(AFTER.read_bytes()))), encoding='utf-8')
        for options in (dict(before=BEFORE, after=changed), dict(before=AFTER, after=BEFORE),
                        dict(before=BEFORE), dict(after=AFTER), dict(synthetic=1)):
            with self.assertRaises(ValueError):
                app.build(package, 'zip', **options)
        with self.assertRaises(ValueError):
            app.build(self.export('json', {}), 'json', before=BEFORE, after=AFTER)
        with self.assertRaises(ValueError):
            queue_recovery.read_diagnosis(BEFORE, None, synthetic=True, recorded={})
        invalid = self.root / 'out.html'
        with redirect_stderr(StringIO()) as errors:
            self.assertEqual(app.main(['zip', str(package), '--before', str(BEFORE), '--after',
                                       str(changed), '--output', str(invalid)]), 2)
        self.assertFalse(invalid.exists())
        self.assertNotIn(str(changed), errors.getvalue())

    def test_tampered_package_rejected_even_with_new_manifest(self):
        data = self.export('json').read_bytes()
        malicious = metadata_package.build_package(data, b'<script>1</script>')
        package = self.root / 'mismatch.zip'
        package.write_bytes(malicious)
        with self.assertRaises(ValueError):
            app.build(package, 'zip')
        with self.assertRaises(ValueError):
            app.build(package, 'json')

    def test_untrusted_text_in_valid_declaration_is_escaped(self):
        source = self.export('json', {})
        model = json.loads(source.read_bytes())
        model['inventory_summary'] = '</pre><script>alert(1)</script><img src=x>'
        source.write_bytes((json.dumps(model, sort_keys=True, ensure_ascii=False,
                                      separators=(',', ':')) + '\n').encode())
        page, _ = app.build(source, 'json')
        self.assertIn(b'&lt;script&gt;', page)
        self.assertNotIn(b'<script>', page)
        self.assertNotIn(b'<img ', page)

    def test_divergence_and_transport_precedence_on_write_and_check(self):
        changed = self.root / 'changed.json'
        changed.write_text(json.dumps(swapped(json.loads(AFTER.read_bytes()))), encoding='utf-8')
        self.options['queue_payload'] = changed.read_bytes()
        source = self.export('zip')
        args = ['zip', str(source), '--before', str(BEFORE), '--after', str(changed)]
        out = self.root / 'view.html'
        with redirect_stderr(StringIO()):
            self.assertEqual(app.main([*args, '--output', str(out)]), 3)
            self.assertIn(b'class="divergent"', out.read_bytes())
            with TextIOWrapper(BytesIO(), encoding='utf-8') as target, redirect_stdout(target):
                self.assertEqual(app.main([*args, '--verify', str(out)]), 3)
            self.assertEqual(app.main([*args, '--output', str(out)]), 1)
            out.write_bytes(out.read_bytes() + b' ')
            self.assertEqual(app.main([*args, '--verify', str(out)]), 2)
            self.assertEqual(app.main(['json', str(self.root / 'missing')]), 1)
