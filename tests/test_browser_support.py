"""Provas da limpeza partilhada, sem abrir browsers nem processos externos."""
import errno
from pathlib import Path
import tempfile
import unittest
from unittest import mock

from tests import browser_support as support


class BrowserDirectoryTests(unittest.TestCase):
    def test_context_manager_removes_nested_profile(self):
        with support.BrowserDirectory() as directory:
            root = Path(directory)
            (root / 'profile').mkdir()
            (root / 'profile' / 'fixture').write_bytes(b'data')
        self.assertFalse(root.exists())

    def test_context_manager_retries_all_supported_transient_errors(self):
        original = tempfile.TemporaryDirectory.cleanup
        for number in (errno.ENOTEMPTY, errno.EACCES, errno.EBUSY):
            with self.subTest(errno=number):
                folder = support.BrowserDirectory()
                try:
                    with (mock.patch.object(tempfile.TemporaryDirectory, 'cleanup',
                                            side_effect=[OSError(number, 'fixture'), None]) as clean,
                          mock.patch.object(support.time, 'sleep') as sleep,
                          mock.patch.object(support.time, 'monotonic', side_effect=[0, 0])):
                        with folder:
                            pass
                        self.assertEqual(clean.call_count, 2)
                        sleep.assert_called_once_with(0.1)
                finally:
                    original(folder)
                self.assertFalse(Path(folder.name).exists())

    def test_deadline_bounds_last_sleep_and_propagates_error(self):
        error = OSError(errno.ENOTEMPTY, 'fixture')
        folder = support.BrowserDirectory()
        try:
            with (mock.patch.object(tempfile.TemporaryDirectory, 'cleanup', side_effect=error) as clean,
                  mock.patch.object(support.time, 'monotonic', side_effect=[0, 4.95, 5]),
                  mock.patch.object(support.time, 'sleep') as sleep):
                with self.assertRaises(OSError) as caught:
                    folder.cleanup()
                self.assertIs(caught.exception, error)
                self.assertEqual(clean.call_count, 2)
                self.assertAlmostEqual(sleep.call_args.args[0], 0.05)
        finally:
            folder.cleanup()

    def test_unexpected_error_is_not_retried(self):
        folder = support.BrowserDirectory()
        error = OSError(errno.EIO, 'fixture')
        try:
            with (mock.patch.object(tempfile.TemporaryDirectory, 'cleanup', side_effect=error) as clean,
                  mock.patch.object(support.time, 'sleep') as sleep):
                with self.assertRaises(OSError) as caught:
                    folder.cleanup()
                self.assertIs(caught.exception, error)
                clean.assert_called_once_with()
                sleep.assert_not_called()
        finally:
            folder.cleanup()

    def test_cleanup_is_idempotent(self):
        folder = support.BrowserDirectory()
        root = Path(folder.name)
        folder.cleanup()
        folder.cleanup()
        self.assertFalse(root.exists())

    def test_context_manager_preserves_body_exception(self):
        error = RuntimeError('fixture')
        with self.assertRaises(RuntimeError) as caught:
            with support.BrowserDirectory() as directory:
                raise error
        self.assertIs(caught.exception, error)
        self.assertFalse(Path(directory).exists())
