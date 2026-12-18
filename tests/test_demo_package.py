"""Provas de distribuição local da demonstração estática, sem rede."""
from hashlib import sha256
from io import BytesIO, StringIO
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch
from zipfile import ZIP_STORED, ZipFile

from scripts import demo_package, demo_panel, package_format, package_verify

ROOT = Path(__file__).resolve().parents[1]
NAMES = ['LEIA-ME.txt', 'LICENSE.txt', 'SHA256SUMS', 'painel.html']


class DemoPackageTests(unittest.TestCase):
    def test_package_is_reproducible_and_contains_only_fixed_members(self):
        first = demo_package.build_package()
        self.assertEqual(first, demo_package.build_package())
        with ZipFile(BytesIO(first)) as archive:
            self.assertEqual(archive.namelist(), NAMES)
            self.assertIsNone(archive.testzip())
            for info in archive.infolist():
                self.assertEqual(info.date_time, demo_package.FIXED_DATE)
                self.assertEqual(info.compress_type, ZIP_STORED)
                self.assertEqual(info.create_system, 3)
                self.assertEqual(info.external_attr, 0o100644 << 16)
                self.assertFalse(info.is_dir())

    def test_every_content_member_is_covered_by_digest(self):
        with ZipFile(BytesIO(demo_package.build_package())) as archive:
            manifest = archive.read('SHA256SUMS').decode('ascii').splitlines()
            expected = [
                sha256(archive.read(name)).hexdigest() + '  ' + name
                for name in NAMES if name != 'SHA256SUMS'
            ]
            self.assertEqual(manifest, expected)
            self.assertEqual(archive.read('LICENSE.txt'),
                             (ROOT / 'LICENSE').read_text(encoding='utf-8').encode('utf-8'))
            self.assertEqual(archive.read('painel.html'),
                             demo_panel.render_panel().encode('utf-8'))

    def test_extracted_demo_has_identical_bytes_and_explicit_limitations(self):
        with tempfile.TemporaryDirectory() as directory:
            with ZipFile(BytesIO(demo_package.build_package())) as archive:
                archive.extractall(directory)
            root = Path(directory)
            self.assertEqual(sorted(path.name for path in root.iterdir()), NAMES)
            self.assertEqual((root / 'painel.html').read_bytes(),
                             demo_panel.render_panel().encode('utf-8'))
            instructions = (root / 'LEIA-ME.txt').read_text(encoding='utf-8')
            self.assertIn('Não é uma release instalável', instructions)
            self.assertIn('apenas dados fictícios', instructions)

    def test_real_process_and_module_emit_same_bytes(self):
        for command in ([str(ROOT / 'scripts/demo_package.py')],
                        ['-m', 'scripts.demo_package']):
            with self.subTest(command=command):
                result = subprocess.run([sys.executable, *command], cwd=ROOT,
                                        capture_output=True, timeout=15)
                self.assertEqual(result.returncode, 0, result.stderr)
                self.assertEqual(result.stdout, demo_package.build_package())
                self.assertEqual(result.stderr, b'')

    def test_invalid_fixture_and_missing_license_do_not_publish_package(self):
        for target, error, expected in [
            ('render_panel', ValueError('fixture'), 2),
            ('LICENSE_PATH', None, 1),
        ]:
            with self.subTest(target=target), tempfile.TemporaryDirectory() as directory:
                replacement = (patch.object(demo_package, target, side_effect=error)
                               if error else patch.object(demo_package, target,
                                                          Path(directory) / 'missing'))
                with replacement, patch.object(sys, 'argv', ['demo_package.py']), \
                     patch.object(sys, 'stdout') as output, \
                     patch.object(sys, 'stderr', StringIO()) as errors:
                    self.assertEqual(demo_package.main(), expected)
                    output.buffer.write.assert_not_called()
                    self.assertTrue(errors.getvalue().strip())

    def test_output_size_boundary_and_preflight(self):
        with patch.object(demo_package, 'render_panel', return_value=''):
            overhead = len(demo_package.build_package())
        size = package_verify.MAX_PACKAGE_BYTES - overhead
        with patch.object(demo_package, 'render_panel', return_value='x' * size):
            exact = demo_package.build_package()
        self.assertEqual(len(exact), package_verify.MAX_PACKAGE_BYTES)
        package_verify.verify_package(exact, 'demo')
        with (patch.object(demo_package, 'render_panel', return_value='x' * (size + 1)),
              patch.object(package_format, 'sha256', side_effect=AssertionError('hash')),
              patch.object(package_format, 'ZipFile', side_effect=AssertionError('ZIP')),
              self.assertRaises(ValueError)):
            demo_package.build_package()

    def test_real_process_rejects_unknown_argument(self):
        result = subprocess.run(
            [sys.executable, str(ROOT / 'scripts/demo_package.py'), '--run'],
            capture_output=True, timeout=15,
        )
        self.assertEqual(result.returncode, 2)
        self.assertEqual(result.stdout, b'')



    def test_explicit_publication_preserves_existing_files(self):
        for module, expected, suffix in (
                ('demo_panel', demo_panel.render_panel().encode('utf-8'), '.html'),
                ('demo_package', demo_package.build_package(), '.zip')):
            for prefix in ([str(ROOT / 'scripts' / (module + '.py'))],
                           ['-m', 'scripts.' + module]):
                with self.subTest(module=module, prefix=prefix), tempfile.TemporaryDirectory() as directory:
                    root = Path(directory)
                    target = root / ('resultado' + suffix)
                    command = [sys.executable, *prefix, '--output', str(target)]
                    result = subprocess.run(command, cwd=ROOT, capture_output=True, timeout=15)
                    self.assertEqual((result.returncode, result.stdout, result.stderr), (0, b'', b''))
                    self.assertEqual(target.read_bytes(), expected)
                    target.write_bytes(b'ficheiro preexistente')
                    result = subprocess.run(command, cwd=ROOT, capture_output=True, timeout=15)
                    self.assertEqual((result.returncode, result.stdout), (1, b''))
                    self.assertTrue(result.stderr)
                    self.assertEqual(target.read_bytes(), b'ficheiro preexistente')
                    self.assertEqual(list(root.iterdir()), [target])

    def test_explicit_output_preparation_failure_leaves_no_file(self):
        for module, function in ((demo_panel, 'render_panel'), (demo_package, 'build_package')):
            with self.subTest(module=module.__name__), tempfile.TemporaryDirectory() as directory:
                root = Path(directory)
                target = root / 'resultado'
                with patch.object(module, function, side_effect=ValueError('fixture')), \
                     patch.object(sys, 'argv', [module.__name__, '--output', str(target)]), \
                     patch.object(sys, 'stdout') as output, \
                     patch.object(sys, 'stderr', StringIO()):
                    self.assertEqual(module.main(), 2)
                    output.buffer.write.assert_not_called()
                self.assertEqual(list(root.iterdir()), [])


if __name__ == '__main__':
    unittest.main()
