"""Provas da limpeza partilhada, sem abrir browsers nem processos externos."""
import errno
from contextlib import redirect_stderr
from io import StringIO
import os
from pathlib import Path
import stat
import tempfile
import unittest
from unittest import mock

from tests import browser_support as support
from tests import e2e_demo_browser as browser
from tests import e2e_keyboard as keyboard


class LinuxBundleTests(unittest.TestCase):
    """Seleção simulada de pacotes, sem lançar executáveis de teste."""

    def test_only_fixed_linux_destinations_after_existing_installations(self):
        for candidate in support.LINUX_BUNDLES:
            with self.subTest(candidate=candidate), mock.patch.object(
                    browser, 'verified_linux_bundle', return_value=True) as inspect:
                available = {candidate: candidate}
                for windows, linux in ((False, False), (True, True)):
                    with self.assertRaises(RuntimeError):
                        browser.browser_path(available.get, {}, windows, linux=linux)
                self.assertEqual(browser.browser_path(
                    {candidate: candidate, 'msedge': '/usr/bin/msedge'}.get, {}, False, linux=True),
                    '/usr/bin/msedge')
                with self.assertRaises(RuntimeError):
                    browser.browser_path({candidate: '/tmp/chrome'}.get, {}, False, linux=True)
                inspect.assert_not_called()
                self.assertEqual(browser.browser_path(available.get, {}, False, linux=True), candidate)
                inspect.assert_called_once_with(candidate)
                inspect.return_value = False
                with self.assertRaises(RuntimeError):
                    browser.browser_path(available.get, {}, False, linux=True)
        for untrusted in ('/tmp/chrome', '/home/a/.cache/chrome', '/opt/chrome-linux64/../chrome'):
            self.assertFalse(support.verified_linux_bundle(untrusted))

    @staticmethod
    def _stat(mode=stat.S_IFREG | 0o755, uid=0, inode=1, links=1, size=8192):
        return os.stat_result((mode, inode, 1, links, uid, 0, size, 0, 0, 0))

    @staticmethod
    def _header(machine=62, kind=3):
        data = bytearray(64)
        data[:7] = b'\x7fELF\x02\x01\x01'
        data[16:18] = kind.to_bytes(2, 'little')
        data[18:20] = machine.to_bytes(2, 'little')
        data[20] = 1
        data[52] = 64
        data[56] = 8
        return bytes(data)

    def setUp(self):
        self.target = support.LINUX_BUNDLES[0]
        self.host = mock.Mock(O_RDONLY=0, O_NOFOLLOW=1, O_NONBLOCK=2, O_CLOEXEC=4)
        self.host.path.samestat = os.path.samestat
        self.host.uname.return_value.machine = 'x86_64'
        self.host.open.return_value = 7
        self.host.read.return_value = self._header()
        self.host.fstat.return_value = self._stat()
        self.parent = self._stat(stat.S_IFDIR | 0o755)
        self.before = self.after = self._stat()
        self.host.lstat.side_effect = self._inspect
        self.last = False
        for module, replacement in (('os', self.host), ('sys', mock.Mock(platform='linux'))):
            patcher = mock.patch.object(support, module, replacement)
            patcher.start()
            self.addCleanup(patcher.stop)

    def _inspect(self, path):
        if str(path) != self.target:
            return self.parent
        reply = self.after if self.last else self.before
        self.last = True
        return reply

    def _accepts(self):
        self.last = False
        return support.verified_linux_bundle(self.target)

    def test_native_elf_is_read_through_the_verified_descriptor(self):
        for arch, machine, kind in [('x86_64', 62, 3), ('aarch64', 183, 2)]:
            self.host.uname.return_value.machine = arch
            self.host.read.return_value = self._header(machine, kind)
            self.assertTrue(self._accepts())
            self.host.open.assert_called_once_with(self.target, 7)
            self.host.read.assert_called_once_with(7, 64)
            self.host.close.assert_called_once_with(7)
            self.host.reset_mock()
        self.host.uname.return_value.machine = 'unknown'
        self.assertFalse(self._accepts())
        self.host.open.assert_not_called()

    def test_links_writable_or_unowned_paths_never_reach_open(self):
        parent = self.parent
        for unsafe in (self._stat(stat.S_IFDIR | 0o777), self._stat(stat.S_IFDIR | 0o775),
                       self._stat(stat.S_IFDIR | 0o755, uid=1), self._stat(stat.S_IFLNK | 0o755)):
            self.parent = unsafe
            self.assertFalse(self._accepts())
        self.parent = parent
        for unsafe in (self._stat(uid=1), self._stat(links=2), self._stat(size=0),
                       self._stat(stat.S_IFREG | 0o4755), self._stat(stat.S_IFREG | 0o2755),
                       self._stat(stat.S_IFREG | 0o775), self._stat(stat.S_IFREG | 0o644),
                       self._stat(stat.S_IFLNK | 0o777), self._stat(stat.S_IFIFO | 0o755)):
            self.before = unsafe
            self.assertFalse(self._accepts())
        self.host.open.assert_not_called()

    def test_swaps_non_native_formats_and_io_failures_close_the_descriptor(self):
        for header in (b'MZ' + bytes(62), self._header(183), self._header(kind=1),
                       self._header()[:-1], self._header()[:56] + bytes(8), b'#!/bin/sh\n'):
            self.host.read.return_value = header
            self.assertFalse(self._accepts())
        self.host.read.return_value = self._header()
        self.host.fstat.return_value = self._stat(inode=2)
        self.assertFalse(self._accepts())
        self.host.fstat.return_value = self._stat()
        for changed in (self._stat(inode=2), self._stat(uid=1), self._stat(size=1024)):
            self.after = changed
            self.assertFalse(self._accepts())
        self.after = self._stat()
        self.host.read.side_effect = OSError()
        self.assertFalse(self._accepts())
        self.assertEqual(self.host.close.call_count, self.host.open.call_count)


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

    def test_context_manager_preserves_body_exception_even_if_cleanup_fails(self):
        original = RuntimeError('falha original')
        # O erro de limpeza pode incluir um caminho local que não deve ir para o CI.
        cleanup_error = OSError(errno.EIO, 'fixture', 'perfil-privado')
        folder = support.BrowserDirectory()
        try:
            with mock.patch.object(tempfile.TemporaryDirectory, 'cleanup',
                                   side_effect=cleanup_error) as clean:
                with self.assertRaises(RuntimeError) as caught:
                    with folder:
                        raise original
            self.assertIs(caught.exception, original)
            notes = caught.exception.__notes__
            self.assertEqual(len(notes), 1)
            self.assertIn('limpeza do perfil Chromium', notes[0])
            self.assertNotIn('perfil-privado', notes[0])
            clean.assert_called_once_with()
        finally:
            folder.cleanup()

    def test_context_manager_propagates_cleanup_failure_without_body_error(self):
        cleanup_error = OSError(errno.EIO, 'fixture')
        folder = support.BrowserDirectory()
        try:
            with mock.patch.object(tempfile.TemporaryDirectory, 'cleanup',
                                   side_effect=cleanup_error) as clean:
                with self.assertRaises(OSError) as caught:
                    with folder:
                        pass
            self.assertIs(caught.exception, cleanup_error)
            clean.assert_called_once_with()
        finally:
            folder.cleanup()


class WorkspaceBrowserTests(unittest.TestCase):
    profile = 'temporary-profile-never-log'
    flags = ['chrome', *support.DEVTOOLS_FLAGS, f'--user-data-dir={profile}', 'about:blank']

    def test_platform_mismatch_and_untrusted_versions_are_refused(self):
        for host, platform in [('win32', 'Win32'), ('linux', 'Linux x86_64')]:
            evidence = support.workspace_browser_evidence(
                host, platform, 'Chrome/100.0.0.1', self.flags, self.profile)
            self.assertIn(f'system={host}', evidence)
            self.assertNotIn(self.profile, evidence)
            bad = 'Win32' if host == 'linux' else 'Linux x86_64'
            for renderer, version in [(bad, 'Chrome/100.0.0.1'), (None, 'Chrome/100.0.0.1'),
                                      (platform, None), (platform, 'Chrome/100.0.0.1\nsecret')]:
                with self.assertRaises(RuntimeError) as error:
                    support.workspace_browser_evidence(host, renderer, version, self.flags, self.profile)
                self.assertNotIn('secret', str(error.exception))

    def test_browser_refuses_sandbox_network_and_profile_overrides(self):
        for extra in ('--no-sandbox', '--NO-SANDBOX=0', '/no-sandbox', '--disable-web-security',
                      '--disable-seccomp-filter-sandbox', '--disable-setuid-sandbox',
                      '--disable-namespace-sandbox', '--single-process', '--no-proxy-server',
                      '--proxy-bypass-list=*', '--host-resolver-rules=MAP * 192.0.2.1',
                      '--remote-debugging-address=0.0.0.0', '--remote-debugging-port=0',
                      '--user-data-dir=somewhere-else'):
            with self.subTest(extra=extra), self.assertRaises(RuntimeError):
                support.workspace_browser_evidence('linux', 'Linux x86_64', 'Chromium/100.0.0.1',
                                                   [*self.flags, extra], self.profile)

    def test_debian_launcher_may_repeat_only_the_default_browser_check(self):
        def evidence(*extra):
            return support.workspace_browser_evidence(
                'linux', 'Linux x86_64', 'Chrome/156.0.8078.159', [*extra, *self.flags], self.profile)

        self.assertIn('flags=verified', evidence('--no-default-browser-check'))
        for flag in (*support.DEVTOOLS_FLAGS, '--no-default-browser-check=0'):
            if flag != '--no-default-browser-check':
                with self.subTest(flag=flag), self.assertRaises(RuntimeError):
                    evidence(flag)

    def test_browser_requires_complete_effective_arguments(self):
        for value in (None, [], 'flags', [*self.flags, 0], ['x'] * 513,
                      [*self.flags, 'x' * 32769], self.flags[:-2]):
            with self.assertRaises(RuntimeError):
                support.workspace_browser_evidence('win32', 'Win32', 'Edg/100.0.0.1', value, self.profile)
        for missing in support.DEVTOOLS_FLAGS:
            with self.subTest(missing=missing), self.assertRaises(RuntimeError):
                support.workspace_browser_evidence('win32', 'Win32', 'Edg/100.0.0.1',
                                                   [arg for arg in self.flags if arg != missing], self.profile)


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
                for call in launch.call_args_list:
                    flags = call.args[0][1:]
                    self.assertIn('--host-resolver-rules=MAP * ~NOTFOUND', flags)
                    self.assertIn('--proxy-server=http://127.0.0.1:0', flags)
                    self.assertIn('--remote-debugging-address=127.0.0.1', flags)
                    self.assertIn('--remote-debugging-port=0', flags)
                    self.assertIn('--disable-background-networking', flags)
                    self.assertIn('--disable-component-update', flags)
                    self.assertNotIn('--no-sandbox', flags)
                    self.assertNotIn('--disable-web-security', flags)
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



    def target_browser(self):
        browser = keyboard.Browser.__new__(keyboard.Browser)
        browser.port = 1234
        browser.process = mock.Mock()
        browser.process.poll.return_value = None
        return browser

    def test_target_readiness_recovers_only_transient_transport(self):
        browser = self.target_browser()
        clock = keyboard.FakeClock()
        url = 'ws://127.0.0.1:1234/devtools/page/fixture'
        replies = [ConnectionRefusedError(), keyboard.DevToolsDeadlineError('fixture'),
                   [], [{'type': 'page', 'webSocketDebuggerUrl': url}]]
        with (mock.patch.object(keyboard.time, 'monotonic', clock),
              mock.patch.object(keyboard.time, 'sleep',
                                side_effect=lambda duration: setattr(clock, 'now', clock.now + duration)),
              mock.patch.object(keyboard, 'http_json', side_effect=replies) as probe):
            self.assertEqual(browser._page_target(12), url)
            self.assertEqual(probe.call_count, 4)
            self.assertTrue(all(call.args[2] <= 12 for call in probe.call_args_list))

    def test_target_timeout_has_absolute_budget_and_rejects_late_reply(self):
        browser = self.target_browser()
        clock = keyboard.FakeClock()
        deadlines = []
        url = 'ws://127.0.0.1:1234/devtools/page/fixture'

        def late_reply(port, path, deadline, *, clock):
            deadlines.append(deadline)
            clock.now = deadline
            return [{'type': 'page', 'webSocketDebuggerUrl': url}]

        with (mock.patch.object(keyboard.time, 'monotonic', clock),
              mock.patch.object(keyboard.time, 'sleep',
                                side_effect=lambda duration: setattr(clock, 'now', clock.now + duration)),
              mock.patch.object(keyboard, 'http_json', side_effect=late_reply)):
            with self.assertRaises(keyboard.StartupTargetTimeout):
                browser._page_target(12)
        self.assertEqual(len(deadlines), 3)
        self.assertEqual(deadlines[0], 5)
        self.assertEqual(deadlines[-1], 12)
        self.assertEqual(clock.now, 12)

    def test_target_protocol_and_process_errors_are_fatal(self):
        browser = self.target_browser()
        for reply in ({}, [None], [{'type': 'page', 'webSocketDebuggerUrl': 1}],
                      [{'type': 'page', 'webSocketDebuggerUrl': 'ws://127.0.0.1:5678/page'}],
                      keyboard.DevToolsError('protocolo'), ValueError('JSON')):
            with self.subTest(reply=reply):
                kwargs = ({'side_effect': reply} if isinstance(reply, Exception)
                          else {'return_value': reply})
                with mock.patch.object(keyboard, 'http_json', **kwargs) as probe:
                    with self.assertRaises((keyboard.DevToolsError, ValueError)) as caught:
                        browser._page_target(12)
                    self.assertNotIsInstance(caught.exception, keyboard.StartupTargetTimeout)
                    probe.assert_called_once()
        browser.process.poll.return_value = 1
        with mock.patch.object(keyboard, 'http_json') as probe:
            with self.assertRaises(keyboard.DevToolsError) as caught:
                browser._page_target(12)
            self.assertNotIsInstance(caught.exception, keyboard.StartupTargetTimeout)
            probe.assert_not_called()

    def test_target_timeout_recovers_once_before_handshake(self):
        page = mock.Mock()
        for persistent in (False, True):
            with support.BrowserDirectory() as directory:
                with (mock.patch.object(keyboard, 'browser_path', return_value='browser'),
                      mock.patch.object(keyboard.subprocess, 'Popen') as launch,
                      mock.patch.object(keyboard.Browser, '_port', return_value=1234),
                      mock.patch.object(keyboard.Browser, '_page_target', side_effect=[
                          keyboard.StartupTargetTimeout('fixture'),
                          keyboard.StartupTargetTimeout('fixture') if persistent else 'fixture']),
                      mock.patch.object(keyboard, 'DevTools', return_value=page) as connect,
                      mock.patch.object(keyboard.Browser, 'close', autospec=True) as close,
                      redirect_stderr(StringIO()) as log):
                    if persistent:
                        with self.assertRaises(keyboard.StartupTargetTimeout):
                            keyboard.Browser(directory)
                        connect.assert_not_called()
                        self.assertEqual(close.call_count, 2)
                    else:
                        self.assertIs(keyboard.Browser(directory).page, page)
                        connect.assert_called_once_with('fixture')
                        close.assert_called_once()
                    self.assertEqual(launch.call_count, 2)
                    self.assertIn('target_timeout attempt=1 limit_s=20', log.getvalue())
                    self.assertEqual('recovered' in log.getvalue(), not persistent)
