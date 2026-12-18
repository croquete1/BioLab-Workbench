"""Contrato cruzado e fusão de cadernos: provas sem dependências externas."""
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

from scripts import workspace_notebook as book

ROOT = Path(__file__).resolve().parents[1]


def record(identifier=1, title='Fixture 🙂', objective='  Objetivo\n  ', notes=''):
    return {'id': identifier, 'title': title, 'state': 'rascunho',
            'objective': objective, 'notes': notes}


def encode(*records):
    return json.dumps({'schema_version': 1, 'records': records},
                      ensure_ascii=True).encode('utf-8')


class WorkspaceNotebookBatchTests(unittest.TestCase):
    def test_strict_contract_and_text_preservation(self):
        for raw in (b'{"schema_version":1,"schema_versi\\u006fn":1,"records":[]}',
                    b'{"schema_version":1.0,"records":[]}',
                    encode(record()).replace(b'"id": 1', b'"id": 1e0'),
                    encode(record(title='\ud800')), encode(record(title='linha\nseguinte')),
                    encode(record(objective='linha\rseguinte')), encode(record(title='\ufeff'))):
            with self.subTest(raw=raw[:90]), self.assertRaises(ValueError):
                book.decode_notebook(raw)
        row = record(title='  Título  ', notes='Chave ":" e emoji 🙂')
        raw = encode(row)
        self.assertEqual(book.decode_notebook(raw), [row])
        canonical = book.encode_records([row])
        self.assertEqual(book.encode_records(book.decode_notebook(canonical)), canonical)

    def test_merge_remaps_in_input_order(self):
        first = encode(record(2), record(10))
        second = encode(record(1, 'A'), record(10, 'B'))
        third = encode(record(3, 'C'))
        merged = book.decode_notebook(book.merge([first, second, third]))
        self.assertEqual([row['id'] for row in merged], [2, 10, 1, 3, 4])
        self.assertEqual([row['title'] for row in merged], ['Fixture 🙂', 'Fixture 🙂', 'A', 'B', 'C'])
        self.assertEqual(book.merge([first, second, third]), book.merge(iter([first, second, third])))

    def test_limits_and_no_partial_merge(self):
        full = encode(*(record(i) for i in range(1, 101)))
        for payloads in ([full, encode(record())], [encode()] * 33,
                         [encode(record())], [encode(record()), b'null']):
            with self.subTest(length=len(payloads)), self.assertRaises(ValueError):
                book.merge(payloads)
        # As entradas escapadas podem exceder o limite; usar bytes canónicos.
        first = book.encode_records([record(i, '🙂' * 50, '🙂' * 250, '🙂' * 250)
                                     for i in range(1, 30)])
        second = book.encode_records([record(i, '🙂' * 50, '🙂' * 250, '🙂' * 250)
                                      for i in range(1, 32)])
        with self.assertRaises(ValueError):
            book.merge([first, second])

    def test_cli_batch_preserves_originals_and_exit_codes(self):
        with tempfile.TemporaryDirectory() as directory:
            first, second = (Path(directory) / name for name in ('um.json', 'dois.json'))
            one, two = encode(record(7)), encode(record(7, 'Segundo'))
            first.write_bytes(one)
            second.write_bytes(two)
            prefix = [sys.executable, '-m', 'scripts.workspace_notebook']
            cmd = prefix + ['merge', '--input', str(first), '--input', str(second)]
            result = subprocess.run(cmd, cwd=ROOT, capture_output=True, timeout=30)
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertEqual(result.stdout, book.merge([one, two]))
            self.assertEqual(first.read_bytes(), one)
            self.assertEqual(second.read_bytes(), two)
            valid = subprocess.run(prefix + ['validate', '--input', str(first)], cwd=ROOT,
                                   capture_output=True, timeout=30)
            self.assertEqual(valid.returncode, 0, valid.stderr)
            self.assertEqual(valid.stdout, book.encode_records(book.decode_notebook(one)))
            second.write_bytes(b'null')
            invalid = subprocess.run(cmd, cwd=ROOT, capture_output=True, timeout=30)
            self.assertEqual((invalid.returncode, invalid.stdout), (2, b''))
            second.unlink()
            missing = subprocess.run(cmd, cwd=ROOT, capture_output=True, timeout=30)
            self.assertEqual((missing.returncode, missing.stdout), (1, b''))
            self.assertEqual(first.read_bytes(), one)


if __name__ == '__main__':
    unittest.main()
