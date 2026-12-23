"""Provas de integridade local com pacotes próprios, sem extração ou rede."""
from hashlib import sha256
from io import BytesIO
from pathlib import Path
import json
import struct
import subprocess
import sys
import tempfile
import unittest
import warnings
from unittest.mock import patch
from zipfile import ZIP_DEFLATED, ZIP_STORED, ZipFile, ZipInfo

from scripts import demo_package, demo_panel, metadata_report, package_verify, workspace_package

ROOT = Path(__file__).resolve().parents[1]


def packages():
    fixtures = ROOT / 'tests' / 'fixtures'
    data = {
        'schema_version': 1,
        'references': json.loads((fixtures / 'a2-current-v1.json').read_text(encoding='utf-8')),
        'comparison': json.loads((fixtures / 'panel-comparison-v1.json').read_text(encoding='utf-8')),
        'inventory': demo_panel.fixture_inventory(),
    }
    return (
        ('demo', demo_package.build_package()),
        ('metadata', metadata_report.parse_report(json.dumps(data).encode('utf-8'), output_format='zip')),
        ('workspace', workspace_package.build_package()),
    )


def members(payload):
    with ZipFile(BytesIO(payload)) as archive:
        return [(name, archive.read(name)) for name in archive.namelist()]


def repack(entries, *, compressed=False):
    """Reempacotar com os mesmos atributos dos produtores (ficheiro regular 0644, Unix)."""
    output = BytesIO()
    with ZipFile(output, 'w') as archive:
        for name, data in entries:
            info = ZipInfo(name, date_time=(1980, 1, 1, 0, 0, 0))
            info.create_system = package_verify.CREATE_SYSTEM
            info.external_attr = package_verify.EXTERNAL_ATTR
            archive.writestr(info, data, compress_type=ZIP_DEFLATED if compressed else ZIP_STORED)
    return output.getvalue()


class PackageVerifyTests(unittest.TestCase):
    def test_accepts_both_real_packages_and_rejects_wrong_kind(self):
        for kind, payload in packages():
            with self.subTest(kind=kind):
                package_verify.verify_package(payload, kind)
                for other in package_verify.MEMBERS:
                    if other != kind:
                        with self.assertRaises(ValueError):
                            package_verify.verify_package(payload, other)

    def test_rejects_incoherent_content_and_manifest_with_valid_crc(self):
        for kind, payload in packages():
            entries = members(payload)
            for target in ('SHA256SUMS', entries[-1][0]):
                changed = [(name, data + b'alterado' if name == target else data)
                           for name, data in entries]
                with self.subTest(kind=kind, target=target), self.assertRaises(ValueError):
                    package_verify.verify_package(repack(changed), kind)

    def test_recalculated_manifest_is_not_authentication(self):
        for kind, payload in packages():
            entries = members(payload)
            updated = [(name, data + b'alterado' if name == entries[-1][0] else data)
                       for name, data in entries]
            checksums = ''.join(
                f'{sha256(data).hexdigest()}  {name}\n'
                for name, data in updated if name != 'SHA256SUMS'
            ).encode('ascii')
            rewritten = [(name, checksums if name == 'SHA256SUMS' else data)
                         for name, data in updated]
            # Coerência interna não prova que o conteúdo veio do produtor original.
            package_verify.verify_package(repack(rewritten), kind)

    def test_borrows_empty_and_large_members_and_rejects_tail_damage(self):
        for kind, names in package_verify.MEMBERS.items():
            data = {name: b'' for name in names if name != 'SHA256SUMS'}
            data[names[-1]] = b'x' * (2 * 65536 + 17)
            data['SHA256SUMS'] = ''.join(
                f'{sha256(value).hexdigest()}  {name}\n'
                for name, value in data.items()
            ).encode('ascii')
            payload = repack([(name, data[name]) for name in names])
            def borrowed_hash(data):
                self.assertIsInstance(data, memoryview)
                self.assertIs(data.obj, payload)
                return sha256(data)

            with (self.subTest(kind=kind),
                  patch.object(ZipFile, 'open', side_effect=AssertionError('abertura de membro')),
                  patch.object(ZipFile, 'read', side_effect=AssertionError('cópia de membro')),
                  patch.object(package_verify, 'sha256', side_effect=borrowed_hash)):
                package_verify.verify_package(payload, kind)

            # A corrupção está no último bloco, não no prefixo já processado.
            with ZipFile(BytesIO(payload)) as archive:
                info = archive.getinfo(names[-1])
                offset = info.header_offset + 30 + len(info.filename.encode('ascii'))
            damaged = bytearray(payload)
            damaged[offset + info.file_size - 1] ^= 1
            with self.subTest(kind=kind, case='tail'), self.assertRaises(ValueError):
                package_verify.verify_package(bytes(damaged), kind)

    def test_rejects_oversized_manifest_without_materialising_it(self):
        for kind, payload in packages():
            changed = [(name, data + b'x' * 65536 if name == 'SHA256SUMS' else data)
                       for name, data in members(payload)]
            with (self.subTest(kind=kind),
                  patch.object(package_verify, 'crc32', side_effect=AssertionError('CRC antes do limite')),
                  self.assertRaises(ValueError)):
                package_verify.verify_package(repack(changed), kind)

    def test_rejects_matching_but_wrong_crc_for_empty_data_and_manifest(self):
        for kind, names in package_verify.MEMBERS.items():
            data = {name: b'' for name in names if name != 'SHA256SUMS'}
            data['SHA256SUMS'] = ''.join(
                f'{sha256(value).hexdigest()}  {name}\n'
                for name, value in data.items()
            ).encode('ascii')
            payload = repack([(name, data[name]) for name in names])
            with ZipFile(BytesIO(payload)) as archive:
                infos = archive.infolist()
                central = archive.start_dir
            for info in infos:
                # Alterar ambos os cabeçalhos, não os bytes nem o manifesto.
                # A concordância dos cabeçalhos não demonstra CRC correto.
                changed = bytearray(payload)
                struct.pack_into('<I', changed, info.header_offset + 14, info.CRC ^ 1)
                struct.pack_into('<I', changed, central + 16, info.CRC ^ 1)
                with self.subTest(kind=kind, member=info.filename), self.assertRaises(ValueError):
                    package_verify.verify_package(bytes(changed), kind)
                central += package_verify.CENTRAL_HEADER.size + len(info.filename)

    def test_rejects_unexpected_members_duplicates_and_compression(self):
        for kind, payload in packages():
            entries = members(payload)
            with warnings.catch_warnings():
                warnings.filterwarnings('ignore', message='Duplicate name:.*',
                                        category=UserWarning)
                duplicate = repack(entries + [entries[0]])
            for variant in (repack(entries[:-1]), duplicate,
                            repack(entries + [('extra.txt', b'fixture')]),
                            repack(list(reversed(entries))),
                            repack(entries, compressed=True)):
                with self.subTest(kind=kind, length=len(variant)), self.assertRaises(ValueError):
                    package_verify.verify_package(variant, kind)

            # Um índice grande pode declarar só quatro entradas no EOCD.
            # Recusar antes de ZipFile alocar qualquer lista de membros.
            large = repack(entries + [(f'extra-{i:04}.txt', b'') for i in range(2048)])
            self.assertLessEqual(len(large), package_verify.MAX_PACKAGE_BYTES)
            forged = bytearray(large)
            struct.pack_into('<HH', forged, len(forged) - 14, len(entries), len(entries))
            with ZipFile(BytesIO(payload)) as archive:
                central = archive.start_dir
            wrong_name = bytearray(payload)
            wrong_name[central + package_verify.CENTRAL_HEADER.size] ^= 1
            wrong_length = bytearray(payload)
            struct.pack_into('<H', wrong_length, central + 28, 1)
            wrong_extra = bytearray(payload)
            struct.pack_into('<H', wrong_extra, central + 30, 1)
            for variant in (large, bytes(forged), bytes(wrong_name),
                            bytes(wrong_length), bytes(wrong_extra), payload[:-1]):
                with (self.subTest(kind=kind, preflight=len(variant)),
                      patch.object(package_verify, 'ZipFile') as opened,
                      self.assertRaises(ValueError)):
                    package_verify.verify_package(variant, kind)
                opened.assert_not_called()
            self.assertEqual(package_verify.preflight_index(payload, tuple(name for name, _ in entries)),
                             central)
            package_verify.verify_package(payload, kind)

    def test_rejects_crc_damage_truncation_and_size_limit(self):
        for kind, payload in packages():
            # Alterar um byte do conteúdo armazenado sem atualizar CRC ou SHA.
            with ZipFile(BytesIO(payload)) as archive:
                info = archive.infolist()[0]
                offset = info.header_offset + 30 + len(info.filename.encode('ascii'))
                self.assertEqual(info.extra, b'')
            damaged = bytearray(payload)
            damaged[offset] ^= 1
            for variant in (bytes(damaged), payload[:-10], b'not a zip',
                            b'x' * (package_verify.MAX_PACKAGE_BYTES + 1)):
                with self.subTest(kind=kind, length=len(variant)), self.assertRaises(ValueError):
                    package_verify.verify_package(variant, kind)

    def test_rejects_local_headers_contradicting_central_directory(self):
        for kind, payload in packages():
            with ZipFile(BytesIO(payload)) as archive:
                infos = archive.infolist()
            for info in (infos[0], infos[-1]):
                # Mudar apenas campos locais; conservar o índice central,
                # os dados e o manifesto para isolar a causa da rejeição.
                for field, position, fmt, value in (
                        ('signature', 0, '<I', 0),
                        ('version', 4, '<H', info.extract_version + 1),
                        ('flags', 6, '<H', 8),
                        ('method', 8, '<H', 8),
                        ('crc', 14, '<I', info.CRC ^ 1),
                        ('compressed', 18, '<I', info.compress_size + 1),
                        ('size', 22, '<I', info.file_size + 1),
                        ('name_length', 26, '<H', len(info.filename) + 1),
                        ('extra_length', 28, '<H', 1),
                        ('name', 30, '<B', ord('X'))):
                    damaged = bytearray(payload)
                    struct.pack_into(fmt, damaged, info.header_offset + position, value)
                    with (self.subTest(kind=kind, member=info.filename, field=field),
                          self.assertRaises(ValueError)):
                        package_verify.verify_package(bytes(damaged), kind)

    def test_rejects_bytes_outside_checksummed_members(self):
        # Antes destas verificações, o lixo final, os comentários e quase todos
        # os campos abaixo eram aceites, fora da cobertura de CRC e SHA256SUMS.
        for kind, payload in packages():
            with ZipFile(BytesIO(payload)) as archive:
                infos = archive.infolist()
                directory_start = archive.start_dir
            end_start = len(payload) - 22
            commented = bytearray(payload)
            struct.pack_into('<H', commented, end_start + 20, 4)
            cases = {
                'lixo depois do registo final': payload + b'GARBAGE',
                'comentário no registo final': bytes(commented) + b'NOTE',
                'lixo antes do pacote': b'X' * 64 + payload,
                'lixo entre membros e índice': (payload[:directory_start] + b'JUNK'
                                                + payload[directory_start:]),
            }
            # Campos do índice central da primeira entrada, mantendo tudo o resto.
            for field, position, fmt, value in (
                    ('sistema de origem', 5, '<B', 0),
                    ('extra_length', 30, '<H', 4),
                    ('comment_length', 32, '<H', 4),
                    ('disco', 34, '<H', 1),
                    ('atributos internos', 36, '<H', 1),
                    ('ligação simbólica', 38, '<I', 0o120777 << 16),
                    ('executável', 38, '<I', 0o100755 << 16),
                    ('posição do cabeçalho', 42, '<I', infos[0].header_offset + 1),
                    ('versão de criação', 4, '<B', 63),
                    ('versão de extração', 6, '<B', 45),
                    ('byte reservado', 7, '<B', 1),
                    ('hora DOS', 12, '<H', 1),
                    ('data DOS', 14, '<H', 34)):
                damaged = bytearray(payload)
                struct.pack_into(fmt, damaged, directory_start + position, value)
                cases[f'índice central: {field}'] = bytes(damaged)
            # Data/hora do cabeçalho local divergentes do índice e dos produtores.
            for field, position, value in (('hora DOS', 10, 1), ('data DOS', 12, 34)):
                damaged = bytearray(payload)
                struct.pack_into('<H', damaged, infos[0].header_offset + position, value)
                cases[f'cabeçalho local: {field}'] = bytes(damaged)
            for name, data in cases.items():
                with self.subTest(kind=kind, case=name), self.assertRaises(ValueError):
                    package_verify.verify_package(data, kind)

    def test_accepts_maximum_metadata_union(self):
        old = [{'identifier': f'old-{i:060}', 'sha256': 'a' * 64}
               for i in range(256)]
        current = [{'identifier': f'new-{i:060}', 'sha256': 'b' * 64}
                   for i in range(256)]
        entries = [
            {'identifier': ref['identifier'], 'state': 'added',
             'previous_sha256': None, 'current_sha256': ref['sha256']}
            for ref in current
        ] + [
            {'identifier': ref['identifier'], 'state': 'removed',
             'previous_sha256': ref['sha256'], 'current_sha256': None}
            for ref in old
        ]
        references = demo_panel.fixture_references()
        references.update(reference_count=256, references=current)
        comparison = demo_panel.fixture_comparison()
        comparison.update(added=256, removed=256, changed=0, unchanged=0, entries=entries)
        data = {'schema_version': 1, 'references': references,
                'comparison': comparison, 'inventory': demo_panel.fixture_inventory()}
        payload = metadata_report.parse_report(json.dumps(data).encode('utf-8'), output_format='zip')
        self.assertLessEqual(len(payload), package_verify.MAX_PACKAGE_BYTES)
        package_verify.verify_package(payload, 'metadata')

    def test_real_process_reports_success_or_failure_without_extraction(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            path = root / 'pacote — local.zip'
            for kind, payload in packages():
                path.write_bytes(payload)
                for command in ([str(ROOT / 'scripts/package_verify.py')],
                                ['-m', 'scripts.package_verify']):
                    for target, code in ((path, 0), (root, 2), (root / 'missing', 1)):
                        result = subprocess.run(
                            [sys.executable, *command, kind, str(target)],
                            cwd=ROOT, capture_output=True, timeout=15)
                        self.assertEqual(result.returncode, code, result.stderr)
                        if code == 0:
                            self.assertIn(b'Checksums e membros coerentes', result.stdout)
                            self.assertEqual(result.stderr, b'')
                        else:
                            self.assertEqual(result.stdout, b'')
                    path.write_bytes(b'bad')
                    invalid = subprocess.run(
                        [sys.executable, *command, kind, str(path)],
                        cwd=ROOT, capture_output=True, timeout=15)
                    self.assertEqual(invalid.returncode, 2, invalid.stderr)
                    self.assertEqual(invalid.stdout, b'')
                    path.write_bytes(payload)
                self.assertEqual(list(root.iterdir()), [path])
                self.assertEqual(path.read_bytes(), payload)


if __name__ == '__main__':
    unittest.main()
