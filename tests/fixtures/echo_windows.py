"""Eco fixo em AppContainer. Usado apenas pelo processo de teste no Windows."""
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager, ExitStack
import ctypes
from ctypes import wintypes as w
import msvcrt
import os
from pathlib import Path
import subprocess
import sys
import time

from scripts import f01_sandbox as sandbox
from tests.fixtures import echo_profile
from tests.fixtures.echo_frame import MAX_FRAME_BYTES
from tests.fixtures.echo_limits import ObservationError, require, _restrict_job, _windows_affinity

HANDLE_LIST = 0x00020002
SECURITY_CAPABILITIES = 0x00020009
JOB_LIST = 0x0002000D
CHILD_PROCESS_POLICY = 0x0002000E
ALL_APPLICATION_PACKAGES_POLICY = 0x0002000F
ALL_APPLICATION_PACKAGES_OPT_OUT = 1
CHILD_PROCESS_RESTRICTED = 1
CREATE_SUSPENDED = 0x00000004
CREATE_UNICODE_ENVIRONMENT = 0x00000400
EXTENDED_STARTUPINFO_PRESENT = 0x00080000
STARTF_USESHOWWINDOW = 1
STARTF_USESTDHANDLES = 0x00000100
TOKEN_QUERY = 0x0008
TOKEN_ELEVATION = 20
TOKEN_INTEGRITY_LEVEL = 25
TOKEN_DUPLICATE = 0x0002
TOKEN_IS_APP_CONTAINER = 29
TOKEN_CAPABILITIES = 30
TOKEN_APP_CONTAINER_SID = 31
WAIT_TIMEOUT = 258
SIZE = ctypes.c_size_t
P = ctypes.POINTER


class _Startup(ctypes.Structure):
    _fields_ = [
        ("cb", w.DWORD), ("reserved", w.LPWSTR), ("desktop", w.LPWSTR), ("title", w.LPWSTR),
        ("position_size_count_fill", w.DWORD * 7), ("flags", w.DWORD), ("show", w.WORD),
        ("reserved_length", w.WORD), ("reserved_bytes", w.LPVOID),
        ("input", w.HANDLE), ("output", w.HANDLE), ("error", w.HANDLE),
        ("attributes", w.LPVOID),
    ]


class _Process(ctypes.Structure):
    _fields_ = [("handle", w.HANDLE), ("thread", w.HANDLE), ("pid", w.DWORD), ("tid", w.DWORD)]


class _Capabilities(ctypes.Structure):
    _fields_ = [("sid", w.LPVOID), ("list", w.LPVOID), ("count", w.DWORD), ("reserved", w.DWORD)]


def _check(value) -> None:
    if not value:
        raise ctypes.WinError(ctypes.get_last_error())


def _bind(kernel, security) -> None:
    security.OpenProcessToken.argtypes = [w.HANDLE, w.DWORD, P(w.HANDLE)]
    security.GetTokenInformation.argtypes = [w.HANDLE, w.DWORD, w.LPVOID, w.DWORD, P(w.DWORD)]
    security.EqualSid.argtypes = [w.LPVOID, w.LPVOID]
    kernel.GetSystemDirectoryW.argtypes = [w.LPWSTR, w.UINT]
    kernel.GetSystemDirectoryW.restype = w.UINT
    kernel.InitializeProcThreadAttributeList.argtypes = [w.LPVOID, w.DWORD, w.DWORD, P(SIZE)]
    kernel.UpdateProcThreadAttribute.argtypes = [
        w.LPVOID, w.DWORD, SIZE, w.LPVOID, SIZE, w.LPVOID, P(SIZE),
    ]
    kernel.DeleteProcThreadAttributeList.argtypes = [w.LPVOID]
    kernel.DeleteProcThreadAttributeList.restype = None
    security.CreateProcessAsUserW.argtypes = [
        w.HANDLE, w.LPCWSTR, w.LPWSTR, w.LPVOID, w.LPVOID, w.BOOL, w.DWORD, w.LPVOID,
        w.LPCWSTR, P(_Startup), P(_Process),
    ]
    kernel.IsProcessInJob.argtypes = [w.HANDLE, w.HANDLE, P(w.BOOL)]


def _check_access(token, sid, kernel, security) -> None:
    """Três DACL apenas em memória. Não instalar permissões no anfitrião."""
    security.DuplicateToken.argtypes = [w.HANDLE, w.DWORD, P(w.HANDLE)]
    security.ConvertStringSecurityDescriptorToSecurityDescriptorW.argtypes = [
        w.LPCWSTR, w.DWORD, P(w.LPVOID), P(w.DWORD),
    ]
    security.AccessCheck.argtypes = [
        w.LPVOID, w.HANDLE, w.DWORD, w.LPVOID, w.LPVOID, P(w.DWORD), P(w.DWORD), P(w.BOOL),
    ]
    kernel.LocalFree.argtypes = [w.LPVOID]
    kernel.LocalFree.restype = w.LPVOID
    check = w.HANDLE()

    def verify(extra: str, expected: bool) -> None:
        descriptor = w.LPVOID()
        dacl = "O:SYG:SYD:(A;;0x1;;;WD)" + extra
        _check(security.ConvertStringSecurityDescriptorToSecurityDescriptorW(
            dacl, 1, ctypes.byref(descriptor), None,
        ))
        try:
            privileges = ctypes.create_string_buffer(1024)
            count = w.DWORD(ctypes.sizeof(privileges))
            granted, allowed = w.DWORD(), w.BOOL()
            mapping = (w.DWORD * 4)(1, 2, 4, 7)
            _check(security.AccessCheck(
                descriptor, check, 1, mapping, privileges, ctypes.byref(count),
                ctypes.byref(granted), ctypes.byref(allowed),
            ))
            require(bool(allowed.value) == expected and granted.value == int(expected))
        finally:
            require(not kernel.LocalFree(descriptor))

    # AccessCheck exige esta forma do token. Não o aplicar a uma thread.
    _check(security.DuplicateToken(token, 2, ctypes.byref(check)))
    try:
        verify("", False)
        verify("(A;;0x1;;;AC)", False)
        verify(f"(A;;0x1;;;{sandbox._windows_sid_text(sid.value)})", True)
    finally:
        _check(kernel.CloseHandle(check))


def _verify_token(process: int, expected, low, kernel, security) -> None:
    token = w.HANDLE()
    _check(security.OpenProcessToken(process, TOKEN_QUERY | TOKEN_DUPLICATE, ctypes.byref(token)))
    try:
        def read(kind: int, value, minimum: int):
            length = w.DWORD()
            _check(security.GetTokenInformation(token, kind, ctypes.byref(value),
                                                 ctypes.sizeof(value), ctypes.byref(length)))
            require(minimum <= length.value <= ctypes.sizeof(value))
            return value

        require(read(TOKEN_IS_APP_CONTAINER, w.DWORD(), 4).value == 1)
        require(read(TOKEN_ELEVATION, w.DWORD(), 4).value == 0)
        label = read(TOKEN_INTEGRITY_LEVEL, ctypes.create_string_buffer(256), 16)
        integrity = w.LPVOID.from_buffer(label).value
        require(integrity and security.EqualSid(integrity, low))
        capabilities = read(TOKEN_CAPABILITIES, ctypes.create_string_buffer(4096), 4)
        require(w.DWORD.from_buffer(capabilities).value == 0)
        identity = read(TOKEN_APP_CONTAINER_SID, ctypes.create_string_buffer(256), 8)
        actual = w.LPVOID.from_buffer(identity).value
        require(actual and security.EqualSid(actual, expected))
        _check_access(token, expected, kernel, security)
    finally:
        _check(kernel.CloseHandle(token))


def _fixed_image(kernel) -> Path:
    directory = ctypes.create_unicode_buffer(32768)
    require(0 < kernel.GetSystemDirectoryW(directory, len(directory)) < len(directory))
    folder = Path(directory.value)
    target = folder / "findstr.exe"
    require(folder.is_absolute() and folder.name.lower() == "system32")
    require(target.is_file() and target.resolve(strict=True) == target)
    return target


def _spawn(kernel, security, token, job: int, sid, folder: Path,
           ends: tuple[int, int, int]) -> _Process:
    image = _fixed_image(kernel)
    # Os argumentos são constantes. Nenhum texto do pedido chega à linha
    # de comandos, ao ambiente ou ao nome de ficheiro.
    command = ctypes.create_unicode_buffer(subprocess.list2cmdline(
        [str(image), "/B", "/L", "/C:F"]
    ))
    windows = image.parent.parent
    env = {"LOCALAPPDATA": folder, "PATH": image.parent, "SYSTEMDRIVE": windows.drive,
           "SYSTEMROOT": windows, "TEMP": folder, "TMP": folder, "WINDIR": windows}
    environment = ctypes.create_unicode_buffer("".join(f"{key}={value}\0" for key, value in env.items()))
    handles = (w.HANDLE * 3)(*(msvcrt.get_osfhandle(fd) for fd in ends))
    attrs = ((HANDLE_LIST, handles), (SECURITY_CAPABILITIES, _Capabilities(sid, None, 0, 0)),
             (JOB_LIST, (w.HANDLE * 1)(job)),
             (CHILD_PROCESS_POLICY, w.DWORD(CHILD_PROCESS_RESTRICTED)),
             (ALL_APPLICATION_PACKAGES_POLICY, w.DWORD(ALL_APPLICATION_PACKAGES_OPT_OUT)))
    size = SIZE()
    require(not kernel.InitializeProcThreadAttributeList(None, len(attrs), 0, ctypes.byref(size)))
    require(ctypes.get_last_error() == 122 and 0 < size.value <= 4096)
    buffer = ctypes.create_string_buffer(size.value)
    startup = _Startup()
    startup.cb = ctypes.sizeof(startup)
    startup.attributes = ctypes.addressof(buffer)
    startup.flags = STARTF_USESTDHANDLES | STARTF_USESHOWWINDOW
    startup.show = 0
    startup.input, startup.output, startup.error = handles
    process = _Process()
    _check(kernel.InitializeProcThreadAttributeList(buffer, len(attrs), 0, ctypes.byref(size)))
    try:
        for kind, value in attrs:
            _check(kernel.UpdateProcThreadAttribute(buffer, 0, kind, ctypes.byref(value),
                                                     ctypes.sizeof(value), None, None))
        # Como na prova F01, conservar a consola. CREATE_NO_WINDOW impediu
        # a inicialização das DLL. Apenas os três pipes são herdáveis.
        flags = EXTENDED_STARTUPINFO_PRESENT | CREATE_SUSPENDED | CREATE_UNICODE_ENVIRONMENT
        _check(security.CreateProcessAsUserW(
            token, str(image), command, None, None, True, flags,
            environment, str(image.parent), ctypes.byref(startup), ctypes.byref(process),
        ))
    finally:
        kernel.DeleteProcThreadAttributeList(buffer)
    return process


def _reap(process, job, kernel) -> None:
    try:
        if kernel.WaitForSingleObject(process.handle, 0) != 0:
            _check(kernel.TerminateJobObject(job, 1))
        require(kernel.WaitForSingleObject(process.handle, 3000) == 0)
        deadline = time.monotonic() + 2
        while sandbox._windows_job_active_processes(job, kernel):
            require(time.monotonic() < deadline)
            time.sleep(0.01)
    finally:
        try:
            _check(kernel.CloseHandle(process.thread))
        finally:
            _check(kernel.CloseHandle(process.handle))


def _pipes(outer: ExitStack, ends: ExitStack):
    def pair(to_worker: bool):
        source, target = os.pipe()
        child, parent = (source, target) if to_worker else (target, source)
        ends.callback(os.close, child)
        try:
            stream = os.fdopen(parent, "wb" if to_worker else "rb")
        except Exception:
            os.close(parent)
            raise
        outer.enter_context(stream)
        os.set_inheritable(child, True)
        return child, stream

    return tuple(zip(pair(True), pair(False), pair(False), strict=True))


@contextmanager
def _worker():
    require(sys.platform == "win32" and ctypes.sizeof(w.HANDLE) == 8)
    require(ctypes.sizeof(_Startup) == 112 and ctypes.sizeof(_Capabilities) == 24)
    security = ctypes.WinDLL("advapi32", use_last_error=True)
    job, kernel, rate = sandbox._windows_job()
    with ExitStack() as stack:
        stack.callback(lambda: _check(kernel.CloseHandle(job)))
        _bind(kernel, security)
        _restrict_job(job, kernel, rate)
        sid, folder, owner, nonce = stack.enter_context(echo_profile.disposable())
        token, token_kernel, (admin_sid, low_sid) = sandbox._create_restricted_low_token()
        stack.callback(token_kernel.LocalFree, admin_sid)
        stack.callback(token_kernel.LocalFree, low_sid)
        stack.callback(lambda: _check(token_kernel.CloseHandle(token)))
        # Associação atómica no nascimento. O Job não é herdado pelo filho.
        with ExitStack() as ends:
            inherited, streams = _pipes(stack, ends)
            process = _spawn(kernel, security, token, job, sid, folder, inherited)
            stack.callback(_reap, process, job, kernel)
        attached = w.BOOL()
        _check(kernel.IsProcessInJob(process.handle, job, ctypes.byref(attached)))
        require(attached.value and sandbox._windows_job_active_processes(job, kernel) == 1)
        require(kernel.WaitForSingleObject(process.handle, 0) == WAIT_TIMEOUT)
        _verify_token(process.handle, sid, low_sid, kernel, security)
        _windows_affinity(kernel, process.handle)
        require(kernel.ResumeThread(process.thread) == 1)
        yield kernel, process, streams, owner, nonce


def _send(stream, data: bytes) -> None:
    with stream:
        require(stream.write(data) == len(data))


def roundtrip(frame: bytes) -> bytes:
    require(0 < len(frame) <= MAX_FRAME_BYTES)
    # O utilitário do sistema só devolve linhas com o prefixo literal F.
    # A codificação não contém separadores, caminhos ou caracteres de controlo.
    expected = b"".join(b"F" + frame[i:i + 256].hex().encode("ascii") + b"\r\n"
                        for i in range(0, len(frame), 256))
    control = b"discard\r\n"
    with ThreadPoolExecutor(max_workers=3) as pool:
        with _worker() as (kernel, process, streams, _, _):
            send, out, err = streams
            writer = pool.submit(_send, send, control + expected)
            output = pool.submit(out.read, len(expected) + 1)
            errors = pool.submit(err.read, 1)
            if kernel.WaitForSingleObject(process.handle, 8000) != 0:
                raise ObservationError("incomplete AppContainer observation")
            status = w.DWORD()
            _check(kernel.GetExitCodeProcess(process.handle, ctypes.byref(status)))
            require(status.value == 0)
            writer.result(timeout=1)
            require(errors.result(timeout=1) == b"")
            reply = output.result(timeout=1)
            require(reply == expected)
    # Só se aceita o eco depois de fechar a guarda e confirmar o Job vazio.
    return bytes.fromhex(b"".join(line[1:] for line in reply.splitlines()).decode("ascii"))
