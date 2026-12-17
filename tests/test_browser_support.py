"""Provas da limpeza partilhada, sem abrir browsers nem processos externos."""
import errno
from contextlib import redirect_stderr
from io import StringIO
from pathlib import Path
import tempfile
import unittest
from unittest import mock

from tests import browser_support as support
from tests import e2e_keyboard as keyboard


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



class BrowserStartupTests(unittest.TestCase):
    def test_marker_timeout_restarts_with_distinct_profile(self):
        processes = [mock.Mock(), mock.Mock()]
        page = mock.Mock()
        with support.BrowserDirectory() as directory:
            with (mock.patch.object(keyboard, 'browser_path', return_value='browser'),
                  mock.patch.object(keyboard.subprocess, 'Popen', side_effect=processes) as launch,
                  mock.patch.object(keyboard.Browser, '_port', side_effect=[
                      keyboard.StartupPortTimeout('fixture'), 1234]) as port,
                  mock.patch.object(keyboard.Browser, '_page_target', return_value='fixture'),
                  mock.patch.object(keyboard, 'DevTools', return_value=page),
                  mock.patch.object(keyboard.Browser, 'close', autospec=True) as close,
                  redirect_stderr(StringIO()) as log):
                browser = keyboard.Browser(directory)
                self.assertIs(browser.process, processes[1])
                self.assertIs(browser.page, page)
                self.assertEqual(port.call_args_list, [mock.call(20), mock.call(40)])
                close.assert_called_once_with(browser)
                profiles = [next(arg for arg in call.args[0]
                                 if arg.startswith('--user-data-dir='))
                            for call in launch.call_args_list]
                self.assertEqual(len(set(profiles)), 2)
                self.assertIn('marker_timeout attempt=1 limit_s=20', log.getvalue())
                self.assertIn('recovered attempt=2', log.getvalue())

    def test_persistent_marker_failure_is_not_accepted(self):
        with support.BrowserDirectory() as directory:
            with (mock.patch.object(keyboard, 'browser_path', return_value='browser'),
                  mock.patch.object(keyboard.subprocess, 'Popen') as launch,
                  mock.patch.object(keyboard.Browser, '_port',
                                    side_effect=keyboard.StartupPortTimeout('fixture')),
                  mock.patch.object(keyboard.Browser, 'close', autospec=True) as close,
                  mock.patch.object(keyboard.Browser, '_page_target') as target,
                  redirect_stderr(StringIO()) as log):
                with self.assertRaises(keyboard.StartupPortTimeout):
                    keyboard.Browser(directory)
                self.assertEqual(launch.call_count, 2)
                self.assertEqual(close.call_count, 2)
                target.assert_not_called()
                self.assertIn('marker_timeout attempt=2 limit_s=40', log.getvalue())
                self.assertNotIn('recovered', log.getvalue())

    def test_other_startup_errors_never_retry(self):
        for port_failure in (True, False):
            with support.BrowserDirectory() as directory:
                with (mock.patch.object(keyboard, 'browser_path', return_value='browser'),
                      mock.patch.object(keyboard.subprocess, 'Popen') as launch,
                      mock.patch.object(keyboard.Browser, '_port', return_value=1234) as port,
                      mock.patch.object(keyboard.Browser, '_page_target',
                                        side_effect=keyboard.DevToolsError('fixture')) as target,
                      mock.patch.object(keyboard.Browser, 'close', autospec=True) as close):
                    if port_failure:
                        port.side_effect = keyboard.DevToolsError('processo terminou')
                    with self.assertRaises(keyboard.DevToolsError):
                        keyboard.Browser(directory)
                    launch.assert_called_once()
                    close.assert_called_once()
                    if port_failure:
                        target.assert_not_called()

    def test_marker_acceptance_is_bounded_and_validates_port(self):
        browser = keyboard.Browser.__new__(keyboard.Browser)
        browser.profile = Path('fixture-profile')
        browser.process = mock.Mock()
        browser.process.poll.return_value = None
        clock = keyboard.FakeClock()
        with (mock.patch.object(keyboard.time, 'monotonic', clock),
              mock.patch.object(keyboard.time, 'sleep',
                                side_effect=lambda duration: setattr(clock, 'now', clock.now + duration)),
              mock.patch.object(Path, 'read_text', side_effect=['0', '65536', '1234'])):
            self.assertEqual(browser._port(1), 1234)
        clock.now = 0

        def late_read(*args, **kwargs):
            clock.now = 2
            return '1234'

        with (mock.patch.object(keyboard.time, 'monotonic', clock),
              mock.patch.object(keyboard.time, 'sleep') as sleep,
              mock.patch.object(Path, 'read_text', side_effect=late_read)):
            with self.assertRaises(keyboard.StartupPortTimeout):
                browser._port(1)
            sleep.assert_not_called()
