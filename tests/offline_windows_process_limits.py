"""Diagnóstico Windows opt-in. O Job Object abrange apenas o novo leitor de teste."""
import ctypes
import json
from pathlib import Path
import subprocess
import sys
import unittest

from scripts import f01_sandbox as sandbox

READ_LIMITS = """
import os, sys, json
if sys.stdin.buffer.read(2) != b'1':
    sys.exit(2)
sys.path.append(os.getcwd())
from scripts import process_limits
print(json.dumps(process_limits.collect(lambda: {})))
"""


class WindowsJobTest(unittest.TestCase):
    def test_existing_job_limits_read_by_its_member(self):
        if sys.platform != 'win32' or ctypes.windll.shell32.IsUserAnAdmin():
            self.fail('Requer Windows x64 sem elevação.')
        handle, kernel, rate = sandbox._windows_job()
        try:
            # O filho só consulta os limites depois de pertencer ao grupo.
            with subprocess.Popen(
                [sys.executable, '-I', '-S', '-B', '-c', READ_LIMITS],
                cwd=Path(__file__).resolve().parents[1], creationflags=subprocess.CREATE_NO_WINDOW,
                stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
            ) as child:
                try:
                    if not kernel.AssignProcessToJobObject(handle, int(child._handle)):
                        raise ctypes.WinError(ctypes.get_last_error())
                    response, errors = child.communicate(b'1', timeout=15)
                    self.assertEqual((child.returncode, errors), (0, b''))
                finally:
                    if child.poll() is None:
                        child.kill()
            result = json.loads(response)
            self.assertEqual(result['limits'], dict(
                source='windows_job_current', status='observed',
                values=dict(active_process_limit=sandbox.PROCESS_LIMIT, process_memory_bytes=None,
                            job_memory_bytes=sandbox.MEMORY_LIMIT_BYTES,
                            cpu_mode='hard_cap', cpu_rate_per_10000=rate),
            ))
            self.assertIs(result['effective_capacity_verified'], False)
            self.assertIs(result['execution_authorized'], False)
        finally:
            if not kernel.CloseHandle(handle):
                raise ctypes.WinError(ctypes.get_last_error())
