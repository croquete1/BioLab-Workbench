"""O verificador não recebe comandos, caminhos ou qualquer decisão de escrita."""
from pathlib import Path
import subprocess
import sys
import unittest
from unittest.mock import patch

from scripts import quota_startup as startup


class QuotaStartupTests(unittest.TestCase):
    def invoke(self, *args):
        return subprocess.run([sys.executable, "-I", "-S", "-B", "-X", "utf8", "-W", "error",
                               str(Path(startup.__file__).resolve()), *args],
                              capture_output=True, timeout=25)

    def test_invalid_args_and_development_never_confirm(self):
        for args in (["--check-limits", "path"], ["--arbitrary"], []):
            result = self.invoke(*args)
            self.assertEqual((result.returncode, result.stdout, result.stderr), (1, b"", b""))

    def test_limit_probe_never_opens_ledger(self):
        with patch.object(startup.output_ledger, "_policy") as policy, \
                patch.object(startup.output_ledger, "configured_binding", side_effect=AssertionError):
            startup.verify(True)
            policy.return_value.writer_limits.assert_called_once_with()
            policy.return_value.writer_limits.side_effect = OSError
            with self.assertRaises(OSError):
                startup.verify(False)

    def test_platform_launch(self):
        if sys.platform != "win32":
            with patch.object(startup, "linux_launch", side_effect=OSError), \
                    patch.object(startup.sys, "flags") as flags:
                flags.isolated = flags.no_site = flags.dont_write_bytecode = True
                self.assertEqual(startup.main(["--check-limits"]), 1)
            return
        result = self.invoke("--check-limits")
        self.assertEqual((result.returncode, result.stdout, result.stderr), (0, b"", b""))
