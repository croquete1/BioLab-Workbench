"""Provas de transporte em processos reais, sem observar hardware."""
import json
import os
from pathlib import Path
import subprocess
import sys
import unittest

from scripts import demo_panel

ROOT = Path(__file__).resolve().parents[1]


def commands():
    return (
        ('hardware_summary.py', json.dumps(demo_panel.fixture_inventory()).encode('utf-8')),
        ('demo_panel.py', b''),
    )


class CliExitTests(unittest.TestCase):
    def assert_write_failure(self, name, payload, output):
        result = subprocess.run(
            [sys.executable, str(ROOT / 'scripts' / name)],
            input=payload, stdout=output, stderr=subprocess.PIPE, timeout=15,
        )
        self.assertEqual(result.returncode, 1, result.stderr)
        self.assertIn(b'Falha de escrita.', result.stderr)
        self.assertNotIn(b'Exception ignored', result.stderr)

    def test_real_process_with_no_pipe_reader(self):
        for name, payload in commands():
            with self.subTest(script=name):
                read_fd, write_fd = os.pipe()
                os.close(read_fd)
                with os.fdopen(write_fd, 'wb', buffering=0) as output:
                    self.assert_write_failure(name, payload, output)

    @unittest.skipUnless(os.name == 'posix' and Path('/dev/full').exists(),
                         'destino /dev/full indisponível neste sistema')
    def test_real_process_with_full_destination(self):
        for name, payload in commands():
            with self.subTest(script=name):
                with open('/dev/full', 'wb', buffering=0) as output:
                    self.assert_write_failure(name, payload, output)


if __name__ == '__main__':
    unittest.main()
