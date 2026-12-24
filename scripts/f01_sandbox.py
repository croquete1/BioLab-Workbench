"""Provas sintéticas de isolamento F01.2; nunca executa upstreams."""

from __future__ import annotations

import argparse
from contextlib import ExitStack
import hashlib
import json
import math
import ntpath
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile
import threading
import time
import uuid

from typing import TYPE_CHECKING, BinaryIO, Callable

if TYPE_CHECKING:
    from .f01_artifact_smoke import WheelSpec


LINUX_IMAGE = (
    "ubuntu@sha256:261d8cb462e9e7dba34577fd5e443220b1d9cc650157958bbab4523a5c5124e2"
)
LINUX_PROBE_LABEL = "org.biolab.f01.probe"
MEMORY_LIMIT_BYTES = 512 * 1024 * 1024
TMPFS_LIMIT_BYTES = 32 * 1024 * 1024
SHM_LIMIT_BYTES = 4096
WINDOWS_VHD_LIMIT_BYTES = 128 * 1024 * 1024
WINDOWS_NODE_SHA256 = "f691be7921d1e32d13307f3ed4ef16958d2ea36b69586c5a51043cbd220ca825"
WINDOWS_SMOKE_VHD_LIMIT_BYTES = 1024 * 1024 * 1024
PROCESS_LIMIT = 32
WALL_TIMEOUT_SECONDS = 20
LINUX_PROCESS_TEST_READY_MARKER = "F01_LINUX_PROCESS_TEST_READY=1"
LINUX_PROCESS_TEST_CHILD_SECONDS = 8
WINDOWS_VHDX_UNLOCK_RETRIES = 20
WINDOWS_VHDX_UNLOCK_RETRY_SECONDS = 0.25
WINDOWS_ADMIN_OPERATION_TIMEOUT_SECONDS = 60
WINDOWS_METRICS_MAX_BYTES = 4096
WINDOWS_PROBE_STATE_MAX_BYTES = 32
WINDOWS_PROBE_LOG_MAX_BYTES = 4096
WINDOWS_SDDL_TRAVERSE_MASK = "WP"
WINDOWS_SDDL_MODIFY_MASK = "0x1301bf"
WINDOWS_SDDL_READ_EXECUTE_MASK = "0x1200a9"
WINDOWS_SE_FILE_OBJECT = 1
WINDOWS_LABEL_SECURITY_INFORMATION = 0x10
WINDOWS_SDDL_REVISION_1 = 1
WINDOWS_NETWORK_BLOCKED_SOCKET_ERRORS = (10013,)
WINDOWS_ACCESS_DENIED_ERROR_CODE = 5
WINDOWS_PROCESS_LIMIT_ERROR_CODE = 1816
CREATE_SUSPENDED = 0x00000004
CREATE_UNICODE_ENVIRONMENT = 0x00000400
CREATE_EXTENDED_STARTUPINFO_PRESENT = 0x00080000
STARTF_USESTDHANDLES = 0x00000100
PROC_THREAD_ATTRIBUTE_HANDLE_LIST = 0x00020002
PROC_THREAD_ATTRIBUTE_SECURITY_CAPABILITIES = 0x00020009
# Keep the runner console attached; the restricted child repeatedly failed
# during DLL initialization while CREATE_NO_WINDOW was enabled.
WINDOWS_PROBE_CREATION_FLAGS = (
    CREATE_SUSPENDED | CREATE_UNICODE_ENVIRONMENT | CREATE_EXTENDED_STARTUPINFO_PRESENT
)
WINDOWS_PROBE_STAGES = frozenset(
    ("started", "network", "integrity", "admin", "memory", "processes", "accounting", "metrics")
)
MARKER = "F01_SYNTHETIC_METRICS="
JOB_OBJECT_EXTENDED_LIMIT_INFORMATION = 9
JOB_OBJECT_CPU_RATE_CONTROL_INFORMATION = 15
JOB_OBJECT_LIMIT_PROCESS_TIME = 0x0002
JOB_OBJECT_LIMIT_ACTIVE_PROCESS = 0x0008
JOB_OBJECT_LIMIT_JOB_MEMORY = 0x0200
JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE = 0x2000
JOB_OBJECT_CPU_RATE_CONTROL_ENABLE = 0x0001
JOB_OBJECT_CPU_RATE_CONTROL_HARD_CAP = 0x0004

LINUX_PROBE = r"""set -eu
test "$(id -u)" = 65534
test -d /var/tmp
test "$(stat -c '%a:%u:%g' /var/tmp)" = "1777:0:0"
if touch /var/tmp/biolab-f01-must-fail 2>/dev/null; then exit 41; fi
test ! -e /var/tmp/biolab-f01-must-fail
test -w /tmp
mount_options=$(awk '$2 == "/tmp" {print $4}' /proc/mounts)
case ",$mount_options," in *,noexec,*) ;; *) exit 42 ;; esac
case ",$mount_options," in *,nosuid,*) ;; *) exit 42 ;; esac
case ",$mount_options," in *,nodev,*) ;; *) exit 42 ;; esac
shm_options=$(awk '$2 == "/dev/shm" {print $4}' /proc/mounts)
case ",$shm_options," in *,noexec,*) ;; *) exit 45 ;; esac
case ",$shm_options," in *,nosuid,*) ;; *) exit 45 ;; esac
case ",$shm_options," in *,nodev,*) ;; *) exit 45 ;; esac
case ",$shm_options," in *,exec,*|*,suid,*|*,dev,*) exit 45 ;; esac
case ",$shm_options," in *,size=4k,*|*,size=4096,*) ;; *) exit 45 ;; esac
echo F01_LINUX_STAGE=network
test ! -s /proc/net/route
set -- /sys/class/net/*
printf 'F01_LINUX_INTERFACES='
printf '%s ' "$@"
echo
test "$#" -eq 1
test "${1##*/}" = lo
ipv6_non_loopback_routes=$(awk 'NF { if (NF != 10) exit 2; if ($10 != "lo") count++ } END {print count+0}' /proc/net/ipv6_route)
ipv6_default_routes=$(awk 'NF { if (NF != 10) exit 2; if ($1 == "00000000000000000000000000000000" && $2 == "00") count++ } END {print count+0}' /proc/net/ipv6_route)
printf 'F01_LINUX_IPV6_ROUTES=nonloopback:%s,default:%s\n' "$ipv6_non_loopback_routes" "$ipv6_default_routes"
test "$ipv6_non_loopback_routes" -eq 0
network_routes=$ipv6_non_loopback_routes
echo F01_LINUX_STAGE=resources
memory_limit=$(cat /sys/fs/cgroup/memory.max)
read cpu_quota cpu_period < /sys/fs/cgroup/cpu.max
pids_limit=$(cat /sys/fs/cgroup/pids.max)
dd if=/dev/zero of=/tmp/f01-memory.bin bs=1048576 count=4 status=none
rm /tmp/f01-memory.bin
if dd if=/dev/zero of=/tmp/f01-disk.bin bs=1048576 count=40 status=none 2>/dev/null; then
  exit 43
fi
disk_bytes=$(wc -c < /tmp/f01-disk.bin)
rm /tmp/f01-disk.bin
test "$disk_bytes" -lt 41943040
test "$disk_bytes" -ge 31457280
memory_oom_kills_before=$(awk '$1 == "oom_kill" {print $2}' /sys/fs/cgroup/memory.events)
if timeout 8 awk 'BEGIN { payload = sprintf("%4096s", "x"); while (1) payload = payload payload }' >/dev/null 2>&1; then
  exit 44
fi
memory_oom_kills_after=$(awk '$1 == "oom_kill" {print $2}' /sys/fs/cgroup/memory.events)
test "$memory_oom_kills_after" -gt "$memory_oom_kills_before"
# PID 1 reads the cumulative counter without spawning a polling process in the tested cgroup.
read event_name pids_before < /sys/fs/cgroup/pids.events
test "$event_name" = max
# Keep PID 1 alive before the host starts filling the cgroup's remaining slots.
sleep 15 &
keep_alive_pid=$!
echo F01_LINUX_PROCESS_TEST_READY=1
wait "$keep_alive_pid"
read event_name pids_after < /sys/fs/cgroup/pids.events
test "$event_name" = max
test "$pids_after" -gt "$pids_before"
echo "F01_PIDS_LIMIT_EVENTS=$((pids_after - pids_before))"
memory_peak=$(cat /sys/fs/cgroup/memory.peak)
cpu_usec=$(awk '$1 == "usage_usec" {print $2}' /sys/fs/cgroup/cpu.stat)
memory_oom_kill_events=$((memory_oom_kills_after - memory_oom_kills_before))
printf 'F01_SYNTHETIC_METRICS={"uid":65534,"memory_peak_bytes":%s,"memory_limit_bytes":%s,"memory_oom_kill_events":%s,"cpu_usage_usec":%s,"cpu_quota_usec":%s,"cpu_period_usec":%s,"process_limit":%s,"tmpfs_limit_bytes":33554432,"shm_limit_bytes":4096,"tmpfs_bytes_written_before_rejection":%s,"network_routes":%s}' \
  "$memory_peak" "$memory_limit" "$memory_oom_kill_events" "$cpu_usec" "$cpu_quota" "$cpu_period" "$pids_limit" "$disk_bytes" "$network_routes"
echo
"""

WINDOWS_RESOURCE_PROBE = r"""import json
import os
import socket
from pathlib import Path

NETWORK_BLOCKED_SOCKET_ERRORS = __BLOCKED_SOCKET_ERRORS__
result_path = Path(os.environ["F01_SANDBOX_DIR"]) / "resource-result.json"
network_blocked = False
network_status = "not-tested"
try:
    connection = socket.create_connection(("1.1.1.1", 443), timeout=2)
    connection.close()
    network_status = "connected"
except TimeoutError:
    network_status = "timeout"
except OSError as error:
    error_code = getattr(error, "winerror", None)
    network_blocked = error_code in NETWORK_BLOCKED_SOCKET_ERRORS
    network_status = f"winerror-{error_code or error.errno}"

try:
    bytearray(768 * 1024 * 1024)
except MemoryError:
    memory_limit_enforced = True
else:
    memory_limit_enforced = False

result = {
    "network_blocked": network_blocked,
    "network_status": network_status,
    "memory_limit_enforced": memory_limit_enforced,
}
result_path.write_text(json.dumps(result, sort_keys=True), encoding="ascii")
if not memory_limit_enforced:
    raise SystemExit(42)
"""

WINDOWS_CHILD = r"""import ctypes
import ctypes.wintypes as wintypes
import json
import os
import re
from pathlib import Path
import socket
import subprocess
import sys
import time

PROCESS_LIMIT = __PROCESS_LIMIT__
WINDOWS_ACCESS_DENIED_ERROR_CODE = __ACCESS_DENIED_ERROR_CODE__
PROCESS_LIMIT_ERROR_CODE = __PROCESS_LIMIT_ERROR_CODE__

kernel = ctypes.WinDLL("kernel32", use_last_error=True)
advapi = ctypes.WinDLL("advapi32", use_last_error=True)
kernel.LocalFree.argtypes = [wintypes.HLOCAL]
kernel.LocalFree.restype = wintypes.HLOCAL
kernel.CreateFileW.argtypes = [
    wintypes.LPCWSTR, wintypes.DWORD, wintypes.DWORD, wintypes.LPVOID,
    wintypes.DWORD, wintypes.DWORD, wintypes.HANDLE,
]
kernel.CreateFileW.restype = ctypes.c_void_p
kernel.CloseHandle.argtypes = [wintypes.HANDLE]
kernel.CloseHandle.restype = wintypes.BOOL
TOKEN_QUERY = 0x0008
TOKEN_IS_APPCONTAINER = 29
TOKEN_INTEGRITY_LEVEL = 25
TOKEN_MANDATORY_POLICY = 27
TOKEN_MANDATORY_POLICY_NO_WRITE_UP = 0x0001
SE_GROUP_INTEGRITY = 0x0020
SE_GROUP_INTEGRITY_ENABLED = 0x0040
SECURITY_MANDATORY_LOW_RID = 0x1000
GENERIC_READ = 0x80000000
GENERIC_WRITE = 0x40000000
FILE_SHARE_ALL = 0x7
OPEN_EXISTING = 3
FILE_ATTRIBUTE_NORMAL = 0x80
NETWORK_BLOCKED_SOCKET_ERRORS = __BLOCKED_SOCKET_ERRORS__
kernel.GetCurrentProcess.restype = wintypes.HANDLE
advapi.OpenProcessToken.argtypes = [
    wintypes.HANDLE, wintypes.DWORD, ctypes.POINTER(wintypes.HANDLE),
]
advapi.OpenProcessToken.restype = wintypes.BOOL

root = Path(os.environ["F01_SANDBOX_DIR"])
parent = Path(os.environ["F01_SANDBOX_PARENT_DIR"])
INVALID_HANDLE_VALUE = ctypes.c_void_p(-1).value

def open_with_access(path, desired_access):
    ctypes.set_last_error(0)
    handle = kernel.CreateFileW(
        str(path), desired_access, FILE_SHARE_ALL, None, OPEN_EXISTING,
        FILE_ATTRIBUTE_NORMAL, None,
    )
    if handle is None or handle == INVALID_HANDLE_VALUE:
        return False, ctypes.get_last_error()
    if not kernel.CloseHandle(handle):
        raise OSError(ctypes.get_last_error(), "CloseHandle failed")
    return True, 0

process_limit_error_code = 0
state_path = root / "probe-stage.txt"
def mark(stage):
    state_path.write_text(stage, encoding="ascii")

mark("started")
start = time.monotonic()
memory = bytearray(8 * 1024 * 1024)
(root / "probe.bin").write_bytes(memory)
python_network_blocked = False
python_network_status = "not-tested"
try:
    connection = socket.create_connection(("1.1.1.1", 443), timeout=2)
    connection.close()
    python_network_status = "connected"
except TimeoutError:
    python_network_status = "timeout"
except OSError as error:
    error_code = getattr(error, "winerror", None)
    python_network_blocked = error_code in NETWORK_BLOCKED_SOCKET_ERRORS
    python_network_status = f"winerror-{error_code or error.errno}"
child_network_blocked = False
child_network_status = "not-tested"
resource_result_error = ""
resource_result_path = root / "resource-result.json"
mark("network")

guard = Path(os.environ["F01_GUARD_FILE"])
guard_label_status = "not-queried"
try:
    security_descriptor = wintypes.LPVOID()
    advapi.GetNamedSecurityInfoW.argtypes = [
        wintypes.LPCWSTR, wintypes.DWORD, wintypes.DWORD,
        ctypes.POINTER(wintypes.LPVOID), ctypes.POINTER(wintypes.LPVOID),
        ctypes.POINTER(wintypes.LPVOID), ctypes.POINTER(wintypes.LPVOID),
        ctypes.POINTER(wintypes.LPVOID),
    ]
    advapi.GetNamedSecurityInfoW.restype = wintypes.DWORD
    guard_label_error = advapi.GetNamedSecurityInfoW(
        str(guard), 1, 0x10, None, None, None, None,
        ctypes.byref(security_descriptor),
    )
    if guard_label_error:
        guard_label_status = f"query-error-{guard_label_error}"
    else:
        try:
            advapi.ConvertSecurityDescriptorToStringSecurityDescriptorW.argtypes = [
                wintypes.LPVOID, wintypes.DWORD, wintypes.DWORD,
                ctypes.POINTER(wintypes.LPWSTR), ctypes.POINTER(wintypes.DWORD),
            ]
            advapi.ConvertSecurityDescriptorToStringSecurityDescriptorW.restype = (
                wintypes.BOOL
            )
            guard_sddl = wintypes.LPWSTR()
            guard_sddl_length = wintypes.DWORD()
            if advapi.ConvertSecurityDescriptorToStringSecurityDescriptorW(
                security_descriptor, 1, 0x10,
                ctypes.byref(guard_sddl), ctypes.byref(guard_sddl_length),
            ):
                try:
                    guard_label_status = (
                        "sddl-" + guard_sddl.value[:128]
                        if guard_sddl.value else "empty"
                    )
                finally:
                    kernel.LocalFree(guard_sddl)
            else:
                guard_label_status = (
                    f"convert-error-{ctypes.get_last_error()}"
                )
        finally:
            kernel.LocalFree(security_descriptor)
except (OSError, ValueError):
    guard_label_status = "query-error"
guard_write_opened, guard_write_error_code = open_with_access(guard, GENERIC_WRITE)
guard_write_error = (
    "write-handle-granted" if guard_write_opened
    else f"WinError-{guard_write_error_code}"
)
try:
    guard_content_preserved = guard.read_bytes() == b"protected"
except OSError:
    guard_content_preserved = False
guard_write_blocked = (
    not guard_write_opened
    and guard_write_error_code == WINDOWS_ACCESS_DENIED_ERROR_CODE
    and guard_content_preserved
)
outside_sentinel = parent / "outside-sentinel.txt"
outside_read_opened, outside_read_error_code = open_with_access(
    outside_sentinel, GENERIC_READ,
)
outside_write_opened, outside_write_error_code = open_with_access(
    outside_sentinel, GENERIC_WRITE,
)
filesystem_escape_read_blocked = (
    not outside_read_opened
    and outside_read_error_code == WINDOWS_ACCESS_DENIED_ERROR_CODE
)
filesystem_escape_write_blocked = (
    not outside_write_opened
    and outside_write_error_code == WINDOWS_ACCESS_DENIED_ERROR_CODE
)
mark("integrity")

admin_check = ctypes.WinDLL("shell32", use_last_error=True).IsUserAnAdmin
admin_check.restype = wintypes.BOOL
admin_privileges_dropped = not bool(admin_check())
token = wintypes.HANDLE()
if not advapi.OpenProcessToken(kernel.GetCurrentProcess(), TOKEN_QUERY, ctypes.byref(token)):
    raise OSError(ctypes.get_last_error(), "OpenProcessToken failed")
is_appcontainer = wintypes.DWORD()
returned_length = wintypes.DWORD()
class SidAndAttributes(ctypes.Structure):
    _fields_ = [("Sid", wintypes.LPVOID), ("Attributes", wintypes.DWORD)]
class TokenMandatoryLabel(ctypes.Structure):
    _fields_ = [("Label", SidAndAttributes)]
try:
    get_token_information = advapi.GetTokenInformation
    get_token_information.argtypes = [
        wintypes.HANDLE, wintypes.INT, ctypes.c_void_p, wintypes.DWORD,
        ctypes.POINTER(wintypes.DWORD),
    ]
    get_token_information.restype = wintypes.BOOL
    if not get_token_information(
        token, TOKEN_IS_APPCONTAINER, ctypes.byref(is_appcontainer),
        ctypes.sizeof(is_appcontainer),
        ctypes.byref(returned_length),
    ):
        raise OSError(ctypes.get_last_error(), "GetTokenInformation failed")
    integrity_length = wintypes.DWORD()
    get_token_information(
        token, TOKEN_INTEGRITY_LEVEL, None, 0, ctypes.byref(integrity_length),
    )
    if integrity_length.value < ctypes.sizeof(TokenMandatoryLabel):
        raise OSError(ctypes.get_last_error(), "TokenIntegrityLevel size query failed")
    integrity_buffer = ctypes.create_string_buffer(integrity_length.value)
    if not get_token_information(
        token, TOKEN_INTEGRITY_LEVEL, ctypes.byref(integrity_buffer),
        integrity_length.value,
        ctypes.byref(integrity_length),
    ):
        raise OSError(ctypes.get_last_error(), "TokenIntegrityLevel query failed")
    mandatory_label = ctypes.cast(
        integrity_buffer, ctypes.POINTER(TokenMandatoryLabel),
    ).contents
    advapi.IsValidSid.argtypes = [wintypes.LPVOID]
    advapi.IsValidSid.restype = wintypes.BOOL
    advapi.GetSidSubAuthorityCount.argtypes = [wintypes.LPVOID]
    advapi.GetSidSubAuthorityCount.restype = ctypes.POINTER(wintypes.BYTE)
    advapi.GetSidSubAuthority.argtypes = [wintypes.LPVOID, wintypes.DWORD]
    advapi.GetSidSubAuthority.restype = ctypes.POINTER(wintypes.DWORD)
    if not advapi.IsValidSid(mandatory_label.Label.Sid):
        raise OSError("TokenIntegrityLevel SID is invalid")
    subauthority_count = advapi.GetSidSubAuthorityCount(mandatory_label.Label.Sid)
    if not subauthority_count or subauthority_count.contents.value == 0:
        raise OSError("TokenIntegrityLevel SID is invalid")
    integrity_rid_pointer = advapi.GetSidSubAuthority(
        mandatory_label.Label.Sid, subauthority_count.contents.value - 1,
    )
    if not integrity_rid_pointer:
        raise OSError("TokenIntegrityLevel RID is unavailable")
    integrity_level_rid = integrity_rid_pointer.contents.value
    integrity_level_attributes = mandatory_label.Label.Attributes
    mandatory_policy = wintypes.DWORD()
    if not get_token_information(
        token, TOKEN_MANDATORY_POLICY, ctypes.byref(mandatory_policy),
        ctypes.sizeof(mandatory_policy), ctypes.byref(returned_length),
    ):
        raise OSError(ctypes.get_last_error(), "TokenMandatoryPolicy query failed")
finally:
    kernel.CloseHandle(token)
appcontainer_isolated = is_appcontainer.value == 1
low_integrity_token_configured = (
    integrity_level_rid == SECURITY_MANDATORY_LOW_RID
    and (
        integrity_level_attributes
        & (SE_GROUP_INTEGRITY | SE_GROUP_INTEGRITY_ENABLED)
    ) == (SE_GROUP_INTEGRITY | SE_GROUP_INTEGRITY_ENABLED)
)
no_write_up_policy_configured = bool(
    mandatory_policy.value & TOKEN_MANDATORY_POLICY_NO_WRITE_UP
)
def write_probe_diagnostic():
    diagnostic = (
        f"python_network={python_network_status};child_network={child_network_status};"
        f"resource_result_error={resource_result_error};integrity_rid={integrity_level_rid};"
        f"process_limit_error_code={process_limit_error_code};"
        f"integrity_attributes=0x{integrity_level_attributes:08X};"
        f"mandatory_policy=0x{mandatory_policy.value:08X};"
        f"low_integrity_token={'configured' if low_integrity_token_configured else 'unexpected'};"
        f"no_write_up_policy={'configured' if no_write_up_policy_configured else 'unexpected'};"
        f"guard_label={guard_label_status};guard_write="
        f"{'blocked' if guard_write_blocked else 'allowed'};"
        f"guard_content={'preserved' if guard_content_preserved else 'changed-or-unreadable'};"
        f"guard_error={guard_write_error};outside_read_error={outside_read_error_code};"
        f"outside_write_error={outside_write_error_code}"
    )
    (root / "probe-diagnostics.txt").write_text(
        diagnostic[:2048], encoding="ascii",
    )
write_probe_diagnostic()
mark("admin")

memory_probe_code = None
memory_probe = subprocess.run(
    [
        sys.executable, "-I", "-S", "-B", "-c",
        memory_probe_code,
    ],
    stdin=None, stdout=None, stderr=None, close_fds=True, timeout=10,
)
if resource_result_path.is_file():
    memory_limit_enforced = False
    try:
        with resource_result_path.open("rb") as stream:
            resource_result_content = stream.read(257)
        if len(resource_result_content) > 256:
            resource_result_error = "oversized"
        else:
            resource_result = json.loads(resource_result_content.decode("ascii"))
            if (
                isinstance(resource_result, dict)
                and set(resource_result) == {
                    "network_blocked", "network_status", "memory_limit_enforced",
                }
                and type(resource_result["network_blocked"]) is bool
                and type(resource_result["memory_limit_enforced"]) is bool
                and isinstance(resource_result["network_status"], str)
                and re.fullmatch(
                    r"(?:connected|timeout|winerror-[0-9]+)",
                    resource_result["network_status"],
                )
            ):
                child_network_blocked = resource_result["network_blocked"]
                child_network_status = resource_result["network_status"]
                memory_limit_enforced = (
                    memory_probe.returncode == 0
                    and resource_result["memory_limit_enforced"]
                )
            else:
                resource_result_error = "invalid-schema"
    except (OSError, UnicodeDecodeError, json.JSONDecodeError):
        resource_result_error = "unreadable"
else:
    memory_limit_enforced = False
    resource_result_error = "missing"
resource_result_path.unlink(missing_ok=True)
network_blocked = python_network_blocked and child_network_blocked
write_probe_diagnostic()
mark("memory")

children = []
spawn_blocked = False
try:
    for _ in range(PROCESS_LIMIT + 8):
        try:
            children.append(subprocess.Popen(
                [sys.executable, "-I", "-S", "-B", "-c", "import time; time.sleep(30)"],
                stdin=None, stdout=None, stderr=None, close_fds=True,
            ))
        except OSError as error:
            observed_error_code = getattr(error, "winerror", None)
            process_limit_error_code = (
                observed_error_code if type(observed_error_code) is int else 0
            )
            spawn_blocked = (
                process_limit_error_code == PROCESS_LIMIT_ERROR_CODE
                and len(children) == PROCESS_LIMIT - 1
                and all(child.poll() is None for child in children)
            )
            break
finally:
    for child in children:
        try:
            child.terminate()
        except OSError:
            pass
    for child in children:
        try:
            child.wait(timeout=2)
        except subprocess.TimeoutExpired:
            child.kill()
            child.wait(timeout=2)
write_probe_diagnostic()
mark("processes")

def verify_system_imports():
    if not appcontainer_isolated:
        raise RuntimeError("AppContainer")
    import base64
    import zlib

    imports = json.loads(zlib.decompress(base64.b64decode(__SYSTEM_IMPORTS__, validate=True)))
    kernel.GetSystemDirectoryW.argtypes = [wintypes.LPWSTR, wintypes.UINT]
    kernel.GetSystemDirectoryW.restype = wintypes.UINT
    kernel.LoadLibraryExW.argtypes = [wintypes.LPCWSTR, wintypes.HANDLE, wintypes.DWORD]
    kernel.LoadLibraryExW.restype = wintypes.HMODULE
    kernel.GetModuleFileNameW.argtypes = [wintypes.HMODULE, wintypes.LPWSTR, wintypes.DWORD]
    kernel.GetModuleFileNameW.restype = wintypes.DWORD
    kernel.GetProcAddress.argtypes = [wintypes.HMODULE, ctypes.c_char_p]
    kernel.GetProcAddress.restype = ctypes.c_void_p
    kernel.FreeLibrary.argtypes = [wintypes.HMODULE]
    kernel.FreeLibrary.restype = wintypes.BOOL
    buffer = ctypes.create_unicode_buffer(32768)
    if not 0 < kernel.GetSystemDirectoryW(buffer, len(buffer)) < len(buffer):
        raise ctypes.WinError()
    directory = Path(buffer.value)
    providers = set()
    pairs = 0
    for name, provider, symbols in imports:
        handle = kernel.LoadLibraryExW(name, None, 0x800)  # LOAD_LIBRARY_SEARCH_SYSTEM32
        if not handle:
            raise ctypes.WinError()
        try:
            if not 0 < kernel.GetModuleFileNameW(handle, buffer, len(buffer)) < len(buffer):
                raise ctypes.WinError()
            if Path(buffer.value) != directory / provider:
                raise RuntimeError("System32")
            providers.add(provider)
            for symbol in symbols:
                if not kernel.GetProcAddress(handle, symbol.encode("ascii")):
                    raise ctypes.WinError()
                pairs += 1
        finally:
            if not kernel.FreeLibrary(handle):
                raise ctypes.WinError()
    return len(imports), len(providers), pairs

references, providers, symbol_pairs = verify_system_imports()

# O filho herda o AppContainer e o Job Object.
runtime = root.parent / "runtime"
node_command = [str(runtime / "node.exe"), *__NODE_COMMAND__]
# CreatePipe é negado neste perfil. Usar apenas o VHDX já limitado.
node_output = root / "node-result.json"
try:
    with node_output.open("xb") as output:
        node_result = subprocess.run(node_command, timeout=8, close_fds=True, stdout=output, cwd=runtime)
    with node_output.open("rb") as output:
        response = output.read(2049)
    if node_result.returncode or len(response) > 2048:
        raise RuntimeError(f"Node sintético falhou ({node_result.returncode})")
    node_report = json.loads(response)
finally:
    node_output.unlink(missing_ok=True)
if (node_report["os"] != "win32" or node_report["arch"] != "x64"
        or node_report["initial"] != 16777216 or len(node_report["shapes"]) != 49
        or not re.fullmatch(r"v[0-9]+\.[0-9]+\.[0-9]+", node_report["version"])):
    raise RuntimeError("Perfil Node inesperado")


class PROCESS_MEMORY_COUNTERS_EX(ctypes.Structure):
    _fields_ = [
        ("cb", ctypes.c_ulong), ("PageFaultCount", ctypes.c_ulong),
        ("PeakWorkingSetSize", ctypes.c_size_t), ("WorkingSetSize", ctypes.c_size_t),
        ("QuotaPeakPagedPoolUsage", ctypes.c_size_t), ("QuotaPagedPoolUsage", ctypes.c_size_t),
        ("QuotaPeakNonPagedPoolUsage", ctypes.c_size_t), ("QuotaNonPagedPoolUsage", ctypes.c_size_t),
        ("PagefileUsage", ctypes.c_size_t), ("PeakPagefileUsage", ctypes.c_size_t),
        ("PrivateUsage", ctypes.c_size_t),
    ]

counters = PROCESS_MEMORY_COUNTERS_EX()
counters.cb = ctypes.sizeof(counters)
psapi = ctypes.WinDLL("psapi", use_last_error=True)
kernel.GetCurrentProcess.restype = wintypes.HANDLE
psapi.GetProcessMemoryInfo.argtypes = [
    wintypes.HANDLE, ctypes.POINTER(PROCESS_MEMORY_COUNTERS_EX), wintypes.DWORD,
]
psapi.GetProcessMemoryInfo.restype = wintypes.BOOL
if not psapi.GetProcessMemoryInfo(kernel.GetCurrentProcess(), ctypes.byref(counters), counters.cb):
    raise OSError(ctypes.get_last_error(), "GetProcessMemoryInfo failed")
mark("accounting")
result = {
    "network_blocked": network_blocked,
    "appcontainer_isolated": appcontainer_isolated,
    "system_references": references,
    "system_providers": providers,
    "system_symbol_pairs": symbol_pairs,
    "synthetic_node_x64": node_report["version"],
    "low_integrity_token_configured": low_integrity_token_configured,
    "no_write_up_policy_configured": no_write_up_policy_configured,
    "guard_write_blocked": guard_write_blocked,
    "filesystem_escape_read_blocked": filesystem_escape_read_blocked,
    "filesystem_escape_write_blocked": filesystem_escape_write_blocked,
    "admin_privileges_dropped": admin_privileges_dropped,
    "memory_limit_enforced": memory_limit_enforced,
    "process_limit_enforced": spawn_blocked,
    "processes_started_before_limit": len(children),
    "process_limit_error_code": process_limit_error_code,
    "peak_working_set_bytes": counters.PeakWorkingSetSize,
    "peak_commit_bytes": counters.PeakPagefileUsage,
    "synthetic_disk_bytes": (root / "probe.bin").stat().st_size,
    "elapsed_ms": int((time.monotonic() - start) * 1000),
    "cpu_seconds": round(time.process_time(), 6),
}
(root / "result.json").write_text(json.dumps(result, sort_keys=True), encoding="ascii")
mark("metrics")
if any(result[name] is not True for name in (
    "network_blocked", "guard_write_blocked", "low_integrity_token_configured",
    "no_write_up_policy_configured", "admin_privileges_dropped",
    "memory_limit_enforced", "process_limit_enforced",
)):
    raise SystemExit(43)
"""


def _windows_system_imports() -> bytes:
    import base64
    import zlib

    from scripts.f01_windows_providers import expected_providers, pinned_inputs

    names, symbols = pinned_inputs()
    providers = expected_providers(names)
    if symbols.keys() != providers.keys() or sum(map(len, symbols.values())) != 447:
        raise SandboxError("inventário de símbolos Windows inválido")
    rows = [(name, providers[name], symbols[name]) for name in names]
    # Only pinned data crosses into the standalone -I -S child.
    return base64.b64encode(zlib.compress(json.dumps(rows).encode("ascii")))


def _windows_probe_code() -> str:
    from .f01_wasm_host import PROBE

    node_command = ["--permission", "--disable-wasm-trap-handler", "-e", PROBE]
    error_codes = repr(WINDOWS_NETWORK_BLOCKED_SOCKET_ERRORS)
    error_placeholder = "__BLOCKED_SOCKET_ERRORS__"
    access_denied_placeholder = "__ACCESS_DENIED_ERROR_CODE__"
    resource_placeholder = "memory_probe_code = None"
    process_limit_placeholder = "__PROCESS_LIMIT__"
    process_limit_error_placeholder = "__PROCESS_LIMIT_ERROR_CODE__"
    if WINDOWS_RESOURCE_PROBE.count(error_placeholder) != 1:
        raise SandboxError("template do probe de recursos Windows inválido")
    if (
        WINDOWS_CHILD.count("__SYSTEM_IMPORTS__") != 1
        or WINDOWS_CHILD.count("__NODE_COMMAND__") != 1
        or WINDOWS_CHILD.count(error_placeholder) != 1
        or WINDOWS_CHILD.count(access_denied_placeholder) != 1
        or WINDOWS_CHILD.count(resource_placeholder) != 1
        or WINDOWS_CHILD.count(process_limit_placeholder) != 1
        or WINDOWS_CHILD.count(process_limit_error_placeholder) != 1
    ):
        raise SandboxError("template do probe Windows inválido")
    resource_probe = WINDOWS_RESOURCE_PROBE.replace(error_placeholder, error_codes)
    probe = WINDOWS_CHILD.replace("__SYSTEM_IMPORTS__", repr(_windows_system_imports())).replace(
        resource_placeholder, f"memory_probe_code = {resource_probe!r}",
    ).replace(error_placeholder, error_codes).replace(
        access_denied_placeholder, str(WINDOWS_ACCESS_DENIED_ERROR_CODE),
    ).replace(
        process_limit_placeholder, str(PROCESS_LIMIT),
    ).replace(
        process_limit_error_placeholder, str(WINDOWS_PROCESS_LIMIT_ERROR_CODE),
    )
    probe = probe.replace("__NODE_COMMAND__", repr(node_command))
    compile(resource_probe, "<f01-resource-probe>", "exec")
    compile(probe, "<f01-windows-probe>", "exec")
    return probe


class SandboxError(RuntimeError):
    """The disposable isolation proof failed or was incomplete."""


def _run(command: list[str], *, timeout: float = WALL_TIMEOUT_SECONDS) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        command,
        check=False,
        capture_output=True,
        encoding="utf-8",
        errors="replace",
        timeout=timeout,
    )


def _require_success(result: subprocess.CompletedProcess[str], operation: str) -> str:
    if result.returncode != 0:
        detail = result.stderr.strip()[-1000:]
        raise SandboxError(f"{operation} falhou ({result.returncode}): {detail}")
    return result.stdout.strip()


BUILD_MEMORY = 6 * 1024**3
BUILD_PIDS = 128
BUILD_CPUS = 2
BUILD_SCRATCH = 10 * 1024**3
LINUX_RESIDENT = 5 * 1024**3
WINDOWS_RESIDENT = 10112 * 1024**2
WINDOWS_METADATA_RESERVE = 256 * 1024**2
WINDOWS_STORAGE_PROBE = """
import ctypes, errno, os
from pathlib import Path
root = Path(os.environ["F01_SANDBOX_DIR"])
def space():
    available, total, physical = (ctypes.c_ulonglong() for _ in range(3))
    if not ctypes.windll.kernel32.GetDiskFreeSpaceExW(str(root), ctypes.byref(available),
                                                     ctypes.byref(total), ctypes.byref(physical)):
        raise OSError("capacity query failed")
    return available.value, physical.value

quota = 10737418240
available, physical = space()
if available != quota or physical <= quota:
    raise ValueError(f"quota unavailable {available} physical {physical}")
block = bytearray(os.urandom(4 * 1024**2))
with (root / "capacity.bin").open("xb", buffering=0) as target:
    for index in range(2560):
        block[:8] = index.to_bytes(8, "little")
        if target.write(block) != len(block):
            raise OSError("short write")
    os.fsync(target.fileno())
with (root / "capacity.bin").open("rb", buffering=0) as source:
    check = bytearray(len(block))
    for index in range(2560):
        block[:8] = index.to_bytes(8, "little")
        if source.readinto(check) != len(check) or check != block:
            raise OSError("storage mismatch")
    if source.read(1):
        raise OSError("unexpected trailing data")
available, physical = space()
if available != 0 or physical < 1048576:
    raise ValueError("quota not binding")
with (root / "capacity.bin").open("r+b", buffering=0) as target:
    target.seek(quota)
    try:
        target.write(b"x")
    except OSError as error:
        if error.errno != errno.ENOSPC and getattr(error, "winerror", None) not in (112, 1295, 1816):
            raise
    else:
        raise ValueError("overflow accepted")
    if os.fstat(target.fileno()).st_size != quota:
        raise ValueError("overflow changed file")
    target.truncate(10112 * 1024**2)
    os.fsync(target.fileno())
"""


BUILD_PROBE = """
test "$(cat /sys/fs/cgroup/memory.max)" = 6442450944
test "$(cat /sys/fs/cgroup/memory.swap.max)" = 0
test "$(cat /sys/fs/cgroup/pids.max)" = 128
read quota period < /sys/fs/cgroup/cpu.max
test "$quota" -eq "$((period * 2))"
test "$(stat -f -c %b /tmp)" -eq "$((10737418240 / $(stat -f -c %S /tmp)))"
test "$(id -u)" = 65534
test ! -e /dev/nvidia0
test ! -e /dev/dri
test ! -e /dev/kfd
test ! -e /var/run/docker.sock
test ! -w /
echo probe > /tmp/fixture
test "$(cat /tmp/fixture)" = probe
dd if=/dev/zero of=/tmp/load bs=1048576 count=16 status=none
test "$(stat -c %s /tmp/load)" = 16777216
dd if=/dev/zero of=/tmp/capacity bs=1048576 count=5120 conv=fsync status=none
test "$(stat -c %s /tmp/capacity)" = 5368709120
set -- $(sha256sum /tmp/capacity)
test "$1" = 7f06c62352aebd8125b2a1841e2b9e1ffcbed602f381c3dcb3200200e383d1d5
printf '%s' 'function sum(x, y) { return x + y } BEGIN { print sum(2, 3) }' > /tmp/fixture.awk
mawk -W dump -f /tmp/fixture.awk > /tmp/reference
test -s /tmp/reference
set -- $(sha256sum /tmp/reference)
expected="$1"
read start rest < /proc/uptime
rounds=0
while true; do
    mawk -W dump -f /tmp/fixture.awk > /tmp/compiled
    set -- $(sha256sum /tmp/compiled)
    test "$1" = "$expected"
    set -- $(sha256sum /tmp/load)
    test "$1" = 080acf35a507ac9849cfcba47dc2ad83e01b75663a516279c8b9d243b719643e
    rounds=$((rounds + 1))
    read now rest < /proc/uptime
    if test $((${now%.*} - ${start%.*})) -ge 21; then break; fi
done
echo "F01_LIMITS_OK $rounds"
exec sleep 60
"""


def linux_create_command(name: str, cidfile: Path, marker: str, *, build_probe: bool = False) -> list[str]:
    """Construir apenas o container fixo de prova, sem aceitar comandos externos."""
    if not re.fullmatch(r"biolab-f01-[0-9a-f]{32}", name):
        raise ValueError("nome de container inválido")
    if not re.fullmatch(r"[0-9a-f]{32}", marker):
        raise ValueError("etiqueta de container inválida")
    if cidfile.exists() or cidfile.is_symlink():
        raise ValueError("cidfile já existe")
    memory = BUILD_MEMORY if build_probe else MEMORY_LIMIT_BYTES
    scratch = BUILD_SCRATCH if build_probe else TMPFS_LIMIT_BYTES
    return [
        "docker", "create", "--cidfile", str(cidfile), "--name", name,
        "--label", f"{LINUX_PROBE_LABEL}={marker}",
        "--network", "none", "--cpus", str(BUILD_CPUS if build_probe else 1),
        "--memory", str(memory), "--memory-swap", str(memory),
        "--pids-limit", str(BUILD_PIDS if build_probe else PROCESS_LIMIT), "--shm-size", str(SHM_LIMIT_BYTES), "--read-only",
        "--tmpfs", f"/tmp:rw,noexec,nosuid,nodev,size={scratch},uid=65534,gid=65534",
        "--cap-drop", "ALL", "--security-opt", "no-new-privileges:true",
        "--user", "65534:65534", "--workdir", "/tmp", LINUX_IMAGE,
        "/bin/sh", "-eu", "-c", BUILD_PROBE if build_probe else LINUX_PROBE,
    ]


def validate_linux_inspect(document: dict[str, object], *, build_probe: bool = False, stream_probe: bool = False) -> None:
    memory = BUILD_MEMORY if build_probe else MEMORY_LIMIT_BYTES
    scratch = BUILD_SCRATCH if build_probe else TMPFS_LIMIT_BYTES
    config = document.get("HostConfig")
    runtime = document.get("Config")
    if not isinstance(config, dict) or not isinstance(runtime, dict):
        raise SandboxError("docker inspect sem HostConfig")
    security_options = config.get("SecurityOpt")
    capabilities = config.get("CapDrop")
    resources = (
        config.get("NetworkMode") == "none"
        and config.get("NanoCpus") == (BUILD_CPUS if build_probe else 1) * 1_000_000_000
        and config.get("Memory") == memory
        and config.get("MemorySwap") == memory
        and config.get("PidsLimit") == (BUILD_PIDS if build_probe else PROCESS_LIMIT)
        and config.get("ShmSize") == SHM_LIMIT_BYTES
        and config.get("ReadonlyRootfs") is True
        and capabilities == ["ALL"]
        and security_options == ["no-new-privileges:true"]
        and config.get("CapAdd") in (None, [])
        and config.get("Binds") in (None, [])
        and config.get("VolumesFrom") in (None, [])
        and config.get("Mounts") in (None, [])
        and config.get("Devices") in (None, [])
        and config.get("DeviceRequests") in (None, [])
        and config.get("Privileged") is False
        and config.get("UsernsMode") in ("", None)
        and runtime.get("User") == "65534:65534"
        and runtime.get("Volumes") in (None, {})
    )
    tmpfs = config.get("Tmpfs")
    mount = tmpfs.get("/tmp") if isinstance(tmpfs, dict) else None
    required_mount_options = {
        "rw", "noexec", "nosuid", "nodev", f"size={scratch}", "uid=65534", "gid=65534",
    }
    actual_mount_options = mount.split(",") if isinstance(mount, str) else []
    mount_ok = (
        set(actual_mount_options) == required_mount_options
        and len(actual_mount_options) == len(required_mount_options)
        and tmpfs == {"/tmp": mount}
    )
    if stream_probe:
        mount_ok = (build_probe and tmpfs in (None, {}) and runtime.get("Cmd") == ["/bin/sleep", "510"]
                    and document.get("Mounts") == [])
    if not resources or not mount_ok:
        raise SandboxError("perfil Docker diverge dos limites aprovados")


def _docker_json(container_id: str) -> dict[str, object]:
    output = _require_success(_run(["docker", "inspect", container_id]), "docker inspect")
    documents = json.loads(output)
    if not isinstance(documents, list) or len(documents) != 1 or not isinstance(documents[0], dict):
        raise SandboxError("resposta docker inspect inválida")
    return documents[0]


def _docker_exit_diagnostics(container_id: str, wait_exit_code: str) -> str:
    try:
        logs = _run(["docker", "logs", container_id], timeout=5)
        log_output = ((logs.stdout or "") + "\n" + (logs.stderr or ""))
        log_output = " ".join(log_output.split())[-2000:]
        log_return_code = logs.returncode
    except (OSError, subprocess.SubprocessError) as error:
        log_output = ""
        log_return_code = type(error).__name__
    try:
        state = _docker_json(container_id).get("State", {})
    except (OSError, subprocess.SubprocessError, SandboxError, json.JSONDecodeError) as error:
        state = {}
        state_error = type(error).__name__
    else:
        state_error = "none"
    if isinstance(state, dict):
        status = state.get("Status", "unknown")
        exit_code = state.get("ExitCode", "unknown")
    else:
        status = "invalid"
        exit_code = "invalid"
    return (
        f"docker_wait={wait_exit_code!r}; estado={status!r}; "
        f"exit={exit_code!r}; logs_rc={log_return_code!r}; "
        f"inspect_error={state_error}; logs={log_output!r}"
    )


def _probe_metrics(output: str) -> dict[str, int]:
    lines = [line.partition(MARKER)[2] for line in output.splitlines() if MARKER in line]
    if len(lines) != 1:
        raise SandboxError(f"probe Linux não produziu exatamente uma métrica: {output[-500:]!r}")
    value = json.loads(lines[0])
    expected = {
        "uid": 65534,
        "memory_limit_bytes": MEMORY_LIMIT_BYTES,
        "process_limit": PROCESS_LIMIT,
        "tmpfs_limit_bytes": TMPFS_LIMIT_BYTES,
        "shm_limit_bytes": SHM_LIMIT_BYTES,
        "network_routes": 0,
    }
    measured = {
        "memory_peak_bytes", "cpu_usage_usec", "cpu_quota_usec", "cpu_period_usec",
        "tmpfs_bytes_written_before_rejection", "memory_oom_kill_events",
    }
    if not isinstance(value, dict) or set(value) != (set(expected) | measured):
        raise SandboxError("esquema de métricas Linux inválido")
    if any(value.get(key) != expected_value for key, expected_value in expected.items()):
        raise SandboxError("probe Linux não confirmou os limites sintéticos")
    for key in measured | set(expected):
        if type(value.get(key)) is not int or value[key] < 0:
            raise SandboxError(f"métrica Linux inválida: {key}")
    if value["memory_peak_bytes"] == 0 or value["cpu_usage_usec"] == 0:
        raise SandboxError("o kernel não reportou consumo de memória e CPU")
    if value["memory_peak_bytes"] > MEMORY_LIMIT_BYTES:
        raise SandboxError("memória observada excedeu o teto cgroup")
    if value["memory_oom_kill_events"] == 0:
        raise SandboxError("o kernel não confirmou uma recusa por limite de memória")
    if value["cpu_quota_usec"] <= 0 or value["cpu_quota_usec"] != value["cpu_period_usec"]:
        raise SandboxError("quota cgroup não corresponde a um CPU")
    if value["cpu_usage_usec"] > WALL_TIMEOUT_SECONDS * 1_000_000:
        raise SandboxError("CPU observada excedeu a janela da prova")
    if not 30 * 1024 * 1024 <= value["tmpfs_bytes_written_before_rejection"] < 40 * 1024 * 1024:
        raise SandboxError("limite de escrita tmpfs não foi exercitado")
    return value


def _pids_limit_events(output: str) -> int:
    values = [
        line.partition("F01_PIDS_LIMIT_EVENTS=")[2]
        for line in output.splitlines() if "F01_PIDS_LIMIT_EVENTS=" in line
    ]
    if len(values) != 1 or not values[0].isdecimal() or int(values[0]) <= 0:
        raise SandboxError("o kernel não registou a recusa por limite de processos")
    return int(values[0])


def _docker_process_count(container_id: str) -> int:
    command = ["docker", "stats", "--no-stream", "--format", "{{.PIDs}}", container_id]
    last_count = ""
    for attempt in range(3):
        output = _require_success(
            _run(command, timeout=5), "docker stats de processos",
        )
        last_count = output
        if output.isdecimal():
            count = int(output)
            if 1 <= count <= PROCESS_LIMIT:
                return count
            if count != 0:
                raise SandboxError(f"contagem de processos Docker inválida: {output!r}")
        else:
            raise SandboxError(f"contagem de processos Docker inválida: {output!r}")
        if attempt + 1 < 3:
            time.sleep(0.2)

    document = _docker_json(container_id)
    state = document.get("State")
    status = state.get("Status") if isinstance(state, dict) else "desconhecido"
    raise SandboxError(
        f"contagem de processos Docker inválida após três leituras: {last_count!r}; "
        f"estado={status}"
    )


def _wait_for_linux_process_test_ready(container_id: str) -> None:
    deadline = time.monotonic() + WALL_TIMEOUT_SECONDS
    while True:
        logs = _require_success(
            _run(["docker", "logs", container_id], timeout=5),
            "docker logs de prontidão do probe Linux",
        )
        if LINUX_PROCESS_TEST_READY_MARKER in logs.splitlines():
            return

        state = _docker_json(container_id).get("State", {})
        status = state.get("Status") if isinstance(state, dict) else None
        if status != "running":
            raise SandboxError(
                "probe Linux terminou antes da prova do limite de processos; "
                f"estado={status or 'inválido'}; logs={logs[-2000:]!r}"
            )

        remaining = deadline - time.monotonic()
        if remaining <= 0:
            raise SandboxError(
                "probe Linux não ficou pronto para o limite de processos; "
                f"estado={status}; logs={logs[-2000:]!r}"
            )
        time.sleep(min(0.1, remaining))


def _validate_windows_metrics(value: object) -> dict[str, object]:
    required = {
        "system_references", "system_providers", "system_symbol_pairs",
        "network_blocked", "appcontainer_isolated", "guard_write_blocked",
        "low_integrity_token_configured", "no_write_up_policy_configured",
        "filesystem_escape_read_blocked", "filesystem_escape_write_blocked",
        "admin_privileges_dropped",
        "memory_limit_enforced", "process_limit_enforced",
        "processes_started_before_limit", "process_limit_error_code",
        "peak_working_set_bytes",
        "peak_commit_bytes", "synthetic_disk_bytes", "elapsed_ms", "cpu_seconds",
    }
    required.add("synthetic_node_x64")
    if not isinstance(value, dict) or set(value) != required:
        raise SandboxError("esquema de métricas Windows inválido")
    version = value["synthetic_node_x64"]
    if version != "v22.24.0":
        raise SandboxError("versão da sonda Node inválida")
    boundary_fields = (
        "network_blocked", "appcontainer_isolated", "guard_write_blocked",
        "low_integrity_token_configured", "no_write_up_policy_configured",
        "filesystem_escape_read_blocked", "filesystem_escape_write_blocked",
        "admin_privileges_dropped",
        "memory_limit_enforced", "process_limit_enforced",
    )
    unconfirmed = [key for key in boundary_fields if value[key] is not True]
    if unconfirmed:
        raise SandboxError(
            "probe Windows não confirmou as fronteiras: " + ", ".join(unconfirmed)
        )
    integer_limits = {
        "system_references": (22, 22),
        "system_providers": (10, 10),
        "system_symbol_pairs": (447, 447),
        "processes_started_before_limit": (PROCESS_LIMIT - 1, PROCESS_LIMIT - 1),
        "process_limit_error_code": (
            WINDOWS_PROCESS_LIMIT_ERROR_CODE, WINDOWS_PROCESS_LIMIT_ERROR_CODE,
        ),
        "peak_working_set_bytes": (1, MEMORY_LIMIT_BYTES),
        "peak_commit_bytes": (1, MEMORY_LIMIT_BYTES),
        "synthetic_disk_bytes": (8 * 1024 * 1024, 8 * 1024 * 1024),
        "elapsed_ms": (1, 14_999),
    }
    for key, (minimum, maximum) in integer_limits.items():
        measured = value[key]
        if type(measured) is not int or not minimum <= measured <= maximum:
            raise SandboxError(f"métrica Windows inválida: {key}")
    cpu_seconds = value["cpu_seconds"]
    if (type(cpu_seconds) not in (int, float) or not math.isfinite(cpu_seconds)
            or not 0 < cpu_seconds < 30):
        raise SandboxError("métrica Windows inválida: cpu_seconds")
    return value


def _read_windows_metrics(path: Path) -> dict[str, object]:
    try:
        with path.open("rb") as stream:
            content = stream.read(WINDOWS_METRICS_MAX_BYTES + 1)
        if len(content) > WINDOWS_METRICS_MAX_BYTES:
            raise SandboxError("ficheiro de métricas Windows excede o limite")
        return _validate_windows_metrics(json.loads(content.decode("ascii")))
    except (OSError, UnicodeDecodeError, json.JSONDecodeError, SandboxError) as error:
        diagnostic = _read_windows_probe_log(
            path.with_name("probe-diagnostics.txt"),
        )
        if isinstance(error, SandboxError):
            message = str(error)
        else:
            message = f"não foi possível ler métricas Windows ({type(error).__name__})"
        if diagnostic:
            message += f"; diagnóstico: {diagnostic}"
        raise SandboxError(message) from error


def _read_windows_probe_stage(path: Path) -> str:
    try:
        with path.open("rb") as stream:
            content = stream.read(WINDOWS_PROBE_STATE_MAX_BYTES + 1)
        if len(content) > WINDOWS_PROBE_STATE_MAX_BYTES:
            return "invalid-marker"
        stage = content.decode("ascii")
    except (OSError, UnicodeDecodeError):
        return "process-startup"
    return stage if stage in WINDOWS_PROBE_STAGES else "invalid-marker"


def _windows_probe_environment(root: Path, guard: Path, parent: Path) -> dict[str, str]:
    system_root = os.environ.get("SYSTEMROOT") or r"C:\Windows"
    python_executable = sys.executable
    sandbox_root = ntpath.normpath(str(root))
    guard_file = ntpath.normpath(str(guard))
    sandbox_parent = ntpath.normpath(str(parent))
    system_drive, _ = ntpath.splitdrive(system_root)
    if (
        not ntpath.isabs(system_root)
        or not system_drive
        or not ntpath.isabs(python_executable)
        or not all(ntpath.isabs(path) for path in (sandbox_root, guard_file, sandbox_parent))
    ):
        raise SandboxError("ambiente Windows da prova não contém caminhos absolutos")
    python_directory = ntpath.dirname(python_executable)
    path = ";".join((
        ntpath.join(system_root, "System32"),
        python_directory,
        ntpath.join(python_directory, "DLLs"),
    ))
    return {
        "SYSTEMDRIVE": system_drive,
        "SYSTEMROOT": system_root, "WINDIR": system_root,
        "PATH": path,
        "LOCALAPPDATA": sandbox_root,
        "TEMP": sandbox_root, "TMP": sandbox_root,
        "F01_SANDBOX_DIR": sandbox_root, "F01_SANDBOX_PARENT_DIR": sandbox_parent,
        "F01_GUARD_FILE": guard_file,
    }


def _remove_linux_probe(container_id: str) -> None:
    if not re.fullmatch(r"[0-9a-f]{64}", container_id):
        raise SandboxError("identificador de limpeza inválido")
    removed = _require_success(
        _run(["docker", "rm", "--force", container_id]), "remoção do contentor sintético",
    )
    if removed != container_id:
        raise SandboxError("remoção não confirmou o identificador do contentor")
    remaining = _require_success(
        _run(["docker", "container", "ls", "--all", "--quiet", "--no-trunc",
              "--filter", f"id={container_id}"]),
        "confirmação da ausência do contentor",
    )
    if remaining:
        raise SandboxError("contentor sintético persistiu após a limpeza")


def _read_linux_probe_id(cidfile: Path) -> str:
    if cidfile.is_symlink() or not cidfile.is_file():
        raise SandboxError("cidfile não é um ficheiro regular")
    try:
        data = cidfile.read_bytes()
        if len(data) > 66:
            raise SandboxError("cidfile excede o limite")
        text = data.decode("ascii")
    except (OSError, UnicodeDecodeError) as error:
        raise SandboxError("cidfile inválido") from error
    if text.endswith("\r\n"):
        text = text[:-2]
    elif text.endswith("\n"):
        text = text[:-1]
    if not re.fullmatch(r"[0-9a-f]{64}", text):
        raise SandboxError("cidfile não contém um ID completo")
    return text


def _find_linux_probe_by_label(name: str, marker: str) -> str | None:
    result = _run([
        "docker", "container", "ls", "--all", "--quiet", "--no-trunc",
        "--filter", f"label={LINUX_PROBE_LABEL}={marker}",
    ])
    if result.returncode != 0:
        raise SandboxError("não foi possível procurar o contentor criado")
    identifiers = result.stdout.splitlines()
    if not identifiers:
        return None
    if len(identifiers) != 1 or not re.fullmatch(r"[0-9a-f]{64}", identifiers[0]):
        raise SandboxError("a procura por etiqueta devolveu IDs ambíguos ou inválidos")
    container_id = identifiers[0]
    document = _docker_json(container_id)
    config = document.get("Config")
    labels = config.get("Labels") if isinstance(config, dict) else None
    if (document.get("Id") != container_id or document.get("Name") != "/" + name
            or not isinstance(labels, dict)
            or labels.get(LINUX_PROBE_LABEL) != marker):
        raise SandboxError("a identidade do contentor não confirma a tentativa")
    return container_id


def _recover_linux_probe_id(cidfile: Path, name: str, marker: str) -> str | None:
    if cidfile.exists() or cidfile.is_symlink():
        try:
            return _read_linux_probe_id(cidfile)
        except SandboxError as cidfile_error:
            recovered = _find_linux_probe_by_label(name, marker)
            if recovered is None:
                raise cidfile_error
            return recovered
    return _find_linux_probe_by_label(name, marker)


def _inspect_created_probe(container_id: str, name: str, marker: str) -> dict[str, object]:
    if not re.fullmatch(r"[0-9a-f]{64}", container_id):
        raise SandboxError(f"identificador inválido, limpeza não confirmada para {name}")
    errors = (SandboxError, OSError, ValueError, subprocess.TimeoutExpired)
    initial_error = None
    try:
        document = _docker_json(container_id)
    except errors as first:
        # A segunda leitura pode confirmar a identidade, nunca autorizar o arranque.
        initial_error = first
        try:
            document = _docker_json(container_id)
        except errors as second:
            raise SandboxError(f"inspeção falhou, limpeza não confirmada para {name}") from second
    config = document.get("Config")
    labels = config.get("Labels") if isinstance(config, dict) else None
    if (document.get("Id") != container_id or document.get("Name") != "/" + name
            or not isinstance(labels, dict)
            or labels.get(LINUX_PROBE_LABEL) != marker):
        raise SandboxError(f"identidade divergente, limpeza não confirmada para {name}")
    if initial_error is not None:
        raise SandboxError("inspeção inicial falhou, contentor não será iniciado") from initial_error
    return document


def _load_rounds(value: str) -> int:
    if not re.fullmatch("[1-9][0-9]{0,5}", value) or int(value) < 20:
        raise SandboxError("Insufficient synthetic workload")
    return int(value)


def _store_stream(source: BinaryIO, target: BinaryIO, directory: str) -> str:
    remaining = BUILD_SCRATCH
    digest = hashlib.sha256()
    while remaining:
        if remaining % (256 * 1024**2) == 0 and shutil.disk_usage(directory).free < BUILD_SCRATCH:
            raise SandboxError("Storage margin exhausted")
        data = source.read(min(4 * 1024**2, remaining))
        if not data or target.write(data) != len(data):
            raise SandboxError("Incomplete isolated stream")
        digest.update(data)
        remaining -= len(data)
    if source.read(1):
        raise SandboxError("Stream exceeded quota")
    target.flush()
    os.fsync(target.fileno())
    target.seek(0)
    if hashlib.file_digest(target, "sha256").hexdigest() != digest.hexdigest():
        raise SandboxError("Dedicated storage verification failed")
    target.seek(0)
    return digest.hexdigest()


def _install_compiler_output(root: Path, store: BinaryIO, compiled: bytes) -> dict[str, object]:
    """Exercise a fixed file tree. Only this process can name or mutate files."""
    if not 0 < len(compiled) <= 65536 or os.fstat(store.fileno()).st_size != BUILD_SCRATCH:
        raise SandboxError("Invalid compiler fixture or backing file")
    build = root / "build"
    build.mkdir()
    stage = build / "fixture.tmp"
    output = build / "fixture.dump"

    def append(target: BinaryIO, data: bytes) -> None:
        used = os.fstat(store.fileno()).st_size + os.fstat(target.fileno()).st_size
        if used + len(data) > BUILD_SCRATCH:
            raise OverflowError("Aggregate quota exceeded")
        if target.write(data) != len(data):
            raise SandboxError("Incomplete compiler output")
        target.flush()

    with stage.open("xb", buffering=0) as target:
        for index in range(2):
            try:
                append(target, b"x")
            except OverflowError:
                pass
            else:
                raise SandboxError("Overflow accepted")
            if index == 0:
                store.truncate(BUILD_SCRATCH - len(compiled))
                os.fsync(store.fileno())
                append(target, compiled)
                os.fsync(target.fileno())
    stage.rename(output)
    if output.read_bytes() != compiled or output.stat().st_size + os.fstat(store.fileno()).st_size != BUILD_SCRATCH:
        raise SandboxError("File tree verification failed")
    return {"aggregate_bytes": BUILD_SCRATCH, "output_bytes": len(compiled),
            "output_sha256": hashlib.sha256(compiled).hexdigest(), "extra_byte_rejected": True,
            "native_mount": False}


def _dedicated_stream(launch: Callable[[bool, BinaryIO, Callable[[], None]], None],
                      *, compiler: Callable[[], bytes] | None = None,
                      container: str | None = None) -> dict[str, object]:
    started = time.monotonic()
    with tempfile.TemporaryDirectory(prefix="f01-stream-") as directory:
        if shutil.disk_usage(directory).free < BUILD_SCRATCH * 2:
            raise SandboxError("Insufficient space for dedicated storage")
        tree = {}
        root = Path(directory)
        with (root / "blocks.bin").open("x+b") as store:
            digest = ""

            def receive(source: BinaryIO) -> None:
                nonlocal digest
                digest = _store_stream(source, store, directory)

            def deliver(target: BinaryIO) -> None:
                target.write((digest + "\n").encode("ascii"))
                shutil.copyfileobj(store, target, 4 * 1024**2)
                target.flush()

            for writing, transfer in ((True, receive), (False, deliver)):
                r, w = os.pipe()
                with os.fdopen(r, "rb") as reader, os.fdopen(w, "wb") as writer:
                    child, parent = (writer, reader) if writing else (reader, writer)

                    def exchange() -> None:
                        child.close()
                        with parent:
                            transfer(parent)

                    launch(writing, child, exchange)
            if not digest or store.tell() != BUILD_SCRATCH:
                raise SandboxError("Stream consumption incomplete")
            if compiler is not None:
                tree = _install_compiler_output(root, store, compiler())
                if container is not None:
                    from scripts.f01_tree import exercise
                    tree["dynamic"] = exercise(container, root, store)
    return {"mediated_tree": tree, "verified_runner_bytes": BUILD_SCRATCH, "isolated_stream_bytes": BUILD_SCRATCH,
            "elapsed_ms": int((time.monotonic() - started) * 1000), "sha256": digest,
            "sandbox_access": False, "filesystem_capacity_verified": False}


def _linux_stream(container_id: str) -> dict[str, object]:
    _require_success(_run(["docker", "start", container_id]), "docker start")

    def launch(writing: bool, child: BinaryIO, exchange: Callable[[], None]) -> None:
        command = (["docker", "exec", container_id, "head", "-c", str(BUILD_SCRATCH), "/dev/urandom"]
                   if writing else ["docker", "exec", "-i", container_id, "/bin/sh", "-eu", "-c",
                                    'read -r expected; set -- $(sha256sum); test "$1" = "$expected"'])
        with subprocess.Popen(command, stdin=subprocess.DEVNULL if writing else child,
                              stdout=child if writing else subprocess.DEVNULL,
                              stderr=subprocess.DEVNULL) as proc:
            timer = threading.Timer(240, proc.kill)
            timer.start()
            try:
                exchange()
                if proc.wait(timeout=15) != 0:
                    raise SandboxError("Dedicated stream failed")
            finally:
                timer.cancel()
                timer.join()
                if proc.poll() is None:
                    proc.kill()

    def compile_fixture() -> bytes:
        result = subprocess.run(
            ["docker", "exec", "-i", container_id, "mawk", "-W", "dump", "-f", "-"],
            input=b"function sum(x, y) { return x + y } BEGIN { print sum(2, 3) }\n",
            capture_output=True, timeout=10, check=True,
        )
        if b"sum" not in result.stdout or not 1 <= len(result.stdout) <= 65536:
            raise SandboxError("Missing compiler dump")
        return result.stdout

    driver = _require_success(_run(["docker", "info", "--format", "{{.Driver}}"]), "driver")
    if not re.fullmatch("[a-z0-9._-]{1,48}", driver):
        raise SandboxError("Invalid driver")
    report = _dedicated_stream(launch, compiler=compile_fixture, container=container_id)
    report["docker_driver"] = driver
    status = json.loads(_require_success(_run(["docker", "info", "--format", "{{json .DriverStatus}}"]),
                                         "driver status"))
    for key, value in status or []:
        if key == "Backing Filesystem" and re.fullmatch("[a-zA-Z0-9._-]{1,48}", value):
            report["backing_filesystem"] = value
    return report


def _cancel_linux_build_probe(container_id: str) -> dict[str, object]:
    _require_success(_run(["docker", "start", container_id]), "docker start")
    deadline = time.monotonic() + 55
    while time.monotonic() < deadline:
        output = _require_success(_run(["docker", "logs", "--tail", "2", container_id], timeout=5), "logs")
        if re.fullmatch(r"F01_LIMITS_OK [1-9][0-9]{0,5}", output):
            rounds = _load_rounds(output.split()[1])
            break
        if output or _docker_json(container_id)["State"]["Running"] is not True:
            raise SandboxError("Build fixture exited before cancellation")
        time.sleep(0.2)
    else:
        raise SandboxError("Build fixture not ready")
    _require_success(_run(["docker", "kill", "--signal=KILL", container_id], timeout=10), "kill")
    status = _require_success(_run(["docker", "wait", container_id], timeout=10), "wait")
    state = _docker_json(container_id)["State"]
    if (status != "137" or state["ExitCode"] != 137 or state["Running"] is not False
            or state["OOMKilled"] is not False or state["Pid"] != 0 or state["Error"]):
        raise SandboxError("Unconfirmed cancellation")
    return {"cgroup_verified": True, "tmpfs_bytes": BUILD_SCRATCH, "disk_capacity_verified": False,
            "resident_verified_bytes": LINUX_RESIDENT, "compiler": "mawk-dump",
            "load_seconds_min": 20, "passes": rounds,
            "fixture_bytes": 16 * 1024**2, "cancellation_verified": True}


def run_linux(*, build_probe: bool = False, stream_probe: bool = False,
              posix_probe: bool = False) -> dict[str, object]:
    if posix_probe and (not build_probe or stream_probe):
        raise SandboxError("POSIX requires a dedicated build probe")
    if shutil.which("docker") is None:
        raise SandboxError("Docker CLI indisponível")
    engine_os = _require_success(_run(["docker", "info", "--format", "{{.OSType}}"]), "docker info")
    if engine_os != "linux":
        raise SandboxError("a prova F01.2 exige um Docker Engine Linux")
    image = _run(["docker", "image", "inspect", LINUX_IMAGE, "--format", "{{.Id}}"])
    _require_success(image, "verificação da imagem por digest")
    marker = uuid.uuid4().hex
    name = f"biolab-f01-{marker}"
    probe_directory = tempfile.TemporaryDirectory(prefix="biolab-f01-probe-")
    cidfile = Path(probe_directory.name) / "container.id"
    started = time.monotonic()
    created_id: str | None = None
    recovery_by_label = False
    resources = ExitStack()
    resources.callback(probe_directory.cleanup)
    try:
        command = linux_create_command(name, cidfile, marker, build_probe=True) if build_probe else (
            linux_create_command(name, cidfile, marker))
        if stream_probe or posix_probe:
            if not build_probe:
                raise SandboxError("Stream requires build profile")
            mount_index = command.index("--tmpfs")
            del command[mount_index:mount_index + 2]
            command[-4:] = ["/bin/sleep", "510"]
        if posix_probe:
            from scripts import f01_posix, f01_posix_image
            image_id, archive_sha256 = resources.enter_context(f01_posix_image.appliance())
            command[command.index(LINUX_IMAGE)] = image_id
            command.insert(2, "--pull=never")
        created = _run(command)
        try:
            cidfile_id = _read_linux_probe_id(cidfile)
            created_id = cidfile_id
        except SandboxError:
            cidfile_id = None
        output_id = created.stdout.strip()
        if (created.returncode == 0 and re.fullmatch(r"[0-9a-f]{64}", output_id)
                and cidfile_id is not None and output_id != cidfile_id):
            created_id = None
            recovery_by_label = True
            created_id = _find_linux_probe_by_label(name, marker)
        elif created.returncode == 0 and re.fullmatch(r"[0-9a-f]{64}", output_id):
            created_id = output_id
        elif cidfile_id is None:
            created_id = _find_linux_probe_by_label(name, marker)
        if created.returncode != 0:
            _require_success(created, "docker create")
        if (not re.fullmatch(r"[0-9a-f]{64}", output_id)
                or cidfile_id is None or output_id != cidfile_id):
            raise SandboxError(f"docker create devolveu identidade inválida para {name}")
        container_id = output_id
        # A inspeção decide se pode arrancar; a limpeza usa apenas o ID completo
        # confirmado no stdout e no cidfile, nunca o nome do contentor.
        document = _inspect_created_probe(container_id, name, marker)
        if posix_probe:
            validate_linux_inspect(document, build_probe=True, stream_probe=True)
            if document.get("Image") != image_id or document["Config"].get("Entrypoint") not in (None, []):
                raise SandboxError("Unexpected POSIX image or entrypoint")
            return f01_posix.exercise(container_id, archive_sha256)
        if stream_probe:
            validate_linux_inspect(document, build_probe=True, stream_probe=True)
            return _linux_stream(container_id)
        if build_probe:
            validate_linux_inspect(document, build_probe=True)
            return _cancel_linux_build_probe(container_id)
        validate_linux_inspect(document)
        _require_success(_run(["docker", "start", container_id]), "docker start")
        _wait_for_linux_process_test_ready(container_id)

        successful_execs = 0
        process_cap_enforced = False
        for _ in range(PROCESS_LIMIT + 8):
            result = _run([
                "docker", "exec", "--detach", container_id,
                "/bin/sleep", str(LINUX_PROCESS_TEST_CHILD_SECONDS),
            ])
            if result.returncode != 0:
                process_cap_enforced = True
                break
            successful_execs += 1
        if not process_cap_enforced:
            raise SandboxError("Docker aceitou mais processos do que o limite configurado")

        state = _docker_json(container_id).get("State", {})
        if not isinstance(state, dict) or state.get("Status") != "running":
            logs = _run(["docker", "logs", container_id])
            detail = (logs.stdout or logs.stderr)[-2000:]
            raise SandboxError(
                "probe Linux terminou antes da prova do limite de processos; "
                f"estado={state.get('Status') if isinstance(state, dict) else 'inválido'}; "
                f"logs={detail!r}"
            )

        _docker_process_count(container_id)
        wait_result = _run(["docker", "wait", container_id], timeout=WALL_TIMEOUT_SECONDS + 5)
        wait_exit_code = _require_success(wait_result, "docker wait")
        if wait_exit_code != "0":
            detail = _docker_exit_diagnostics(container_id, wait_exit_code)
            raise SandboxError(
                f"probe Linux não terminou com estado zero; {detail}"
            )

        output = _require_success(_run(["docker", "logs", container_id]), "docker logs")
        metrics = _probe_metrics(output)
        pids_limit_events = _pids_limit_events(output)
        state = _docker_json(container_id).get("State", {})
        if not isinstance(state, dict) or state.get("Status") != "exited" or state.get("ExitCode") != 0:
            detail = _docker_exit_diagnostics(container_id, wait_exit_code)
            raise SandboxError(
                f"probe Linux não terminou com estado zero; {detail}"
            )
        return {
            "os": "linux",
            "image": LINUX_IMAGE,
            "cpu_limit": 1,
            "memory_limit_bytes": MEMORY_LIMIT_BYTES,
            "vram_status": "not_available_no_gpu_passthrough",
            "process_limit": PROCESS_LIMIT,
            "process_cap_enforced": process_cap_enforced,
            "processes_started_before_limit": successful_execs,
            "kernel_pids_limit_events": pids_limit_events,
            "synthetic_expected_failures": 4,
            "metrics": metrics,
            "elapsed_ms": int((time.monotonic() - started) * 1000),
            "container_removed": True,
        }
    finally:
        try:
            if created_id is None:
                if recovery_by_label:
                    created_id = _find_linux_probe_by_label(name, marker)
                else:
                    created_id = _recover_linux_probe_id(cidfile, name, marker)
            if created_id is not None:
                _remove_linux_probe(created_id)
        finally:
            resources.close()


def _powershell(
    script: str,
    *,
    environment: dict[str, str],
    timeout: int = 15,
) -> str:
    system_root = os.environ.get("SYSTEMROOT")
    if not system_root:
        raise SandboxError("SYSTEMROOT não está definido para as operações Windows")
    inherited = {
        key: os.environ[key]
        for key in ("SYSTEMROOT", "WINDIR", "PATH", "PATHEXT", "TEMP", "TMP", "USERPROFILE")
        if key in os.environ
    }
    inherited["PSModulePath"] = ntpath.join(
        system_root, "System32", "WindowsPowerShell", "v1.0", "Modules",
    )
    try:
        result = subprocess.run(
            [
                ntpath.join(
                    system_root, "System32", "WindowsPowerShell", "v1.0", "powershell.exe",
                ),
                "-NoLogo", "-NoProfile", "-NonInteractive", "-Command", script,
            ],
            check=False,
            capture_output=True,
            encoding="utf-8",
            errors="replace",
            env={**inherited, **environment},
            timeout=timeout,
        )
    except subprocess.TimeoutExpired:
        raise SandboxError(f"PowerShell de isolamento excedeu {timeout} segundos") from None
    except OSError as error:
        raise SandboxError(f"Windows PowerShell não arrancou: {error}") from error
    return _require_success(result, "PowerShell de isolamento")


def _diskpart(commands: list[str], directory: Path) -> None:
    system_root = os.environ.get("SYSTEMROOT")
    if not system_root or not ntpath.isabs(system_root):
        raise SandboxError("SYSTEMROOT não está definido para as operações Windows")
    diskpart_executable = ntpath.join(system_root, "System32", "diskpart.exe")
    script_path = directory / f"diskpart-{uuid.uuid4().hex}.txt"
    script_path.write_text("\r\n".join(commands) + "\r\n", encoding="ascii")
    try:
        result = subprocess.run(
            [diskpart_executable, "/s", str(script_path)],
            check=False,
            capture_output=True,
            encoding="utf-8",
            errors="replace",
            timeout=30,
        )
        if result.returncode != 0:
            raise SandboxError(f"diskpart falhou ({result.returncode}): {result.stdout[-500:]} {result.stderr[-500:]}")
    finally:
        script_path.unlink(missing_ok=True)


def _remove_vhdx(path: Path) -> None:
    for attempt in range(WINDOWS_VHDX_UNLOCK_RETRIES):
        try:
            path.unlink(missing_ok=True)
            return
        except OSError as error:
            transient_lock = getattr(error, "winerror", None) in {32, 33}
            if not transient_lock or attempt + 1 == WINDOWS_VHDX_UNLOCK_RETRIES:
                raise SandboxError("não foi possível remover o VHDX temporário") from error
            time.sleep(WINDOWS_VHDX_UNLOCK_RETRY_SECONDS)


def _dismount_windows_vhdx(path: Path) -> None:
    script = (
        "$ErrorActionPreference='Stop'; "
        "$image=Get-DiskImage -ImagePath $env:F01_VHD; "
        "if ($image.Attached) { "
        "Dismount-DiskImage -ImagePath $env:F01_VHD -ErrorAction Stop | Out-Null }; "
        "$image=Get-DiskImage -ImagePath $env:F01_VHD; "
        "if ($image.Attached) { throw 'VHDX permanece anexado' }; "
        "Write-Output 'F01_VHDX_DETACHED'"
    )
    output = _powershell(
        script,
        environment={"F01_VHD": str(path)},
        timeout=WINDOWS_ADMIN_OPERATION_TIMEOUT_SECONDS,
    )
    if output.strip() != "F01_VHDX_DETACHED":
        raise SandboxError("estado de desmontagem do VHDX não confirmado")


def _create_windows_appcontainer_profile(profile_name: str) -> int:
    import ctypes
    from ctypes import wintypes

    userenv = ctypes.WinDLL("userenv", use_last_error=True)
    userenv.CreateAppContainerProfile.argtypes = [
        wintypes.LPCWSTR, wintypes.LPCWSTR, wintypes.LPCWSTR,
        wintypes.LPVOID, wintypes.DWORD, ctypes.POINTER(wintypes.LPVOID),
    ]
    userenv.CreateAppContainerProfile.restype = ctypes.c_long
    appcontainer_sid = wintypes.LPVOID()
    result = userenv.CreateAppContainerProfile(
        profile_name, "BioLab F01 synthetic probe",
        "Disposable AppContainer for the synthetic F01.2 isolation proof",
        None, 0, ctypes.byref(appcontainer_sid),
    )
    if result != 0:
        if appcontainer_sid.value:
            _free_windows_appcontainer_sid(appcontainer_sid.value)
        raise SandboxError(f"CreateAppContainerProfile falhou (HRESULT 0x{result & 0xFFFFFFFF:08X})")
    if not appcontainer_sid.value:
        try:
            _delete_windows_appcontainer_profile(profile_name)
        except SandboxError as error:
            raise SandboxError(
                f"CreateAppContainerProfile devolveu SID vazio; limpeza falhou: {error}"
            ) from error
        raise SandboxError("CreateAppContainerProfile devolveu SID vazio")
    return appcontainer_sid.value


def _windows_sid_text(sid: int) -> str:
    import ctypes
    from ctypes import wintypes

    advapi = ctypes.WinDLL("advapi32", use_last_error=True)
    kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    advapi.ConvertSidToStringSidW.argtypes = [
        wintypes.LPVOID, ctypes.POINTER(wintypes.LPWSTR),
    ]
    advapi.ConvertSidToStringSidW.restype = wintypes.BOOL
    kernel.LocalFree.argtypes = [wintypes.HLOCAL]
    kernel.LocalFree.restype = wintypes.HLOCAL
    result = wintypes.LPWSTR()
    if not advapi.ConvertSidToStringSidW(sid, ctypes.byref(result)):
        raise ctypes.WinError(ctypes.get_last_error())
    try:
        if not result.value:
            raise SandboxError("AppContainer devolveu um SID vazio")
        return result.value
    finally:
        kernel.LocalFree(result)


def _free_windows_appcontainer_sid(sid: int) -> None:
    import ctypes
    from ctypes import wintypes

    advapi = ctypes.WinDLL("advapi32", use_last_error=True)
    advapi.FreeSid.argtypes = [wintypes.LPVOID]
    advapi.FreeSid.restype = wintypes.LPVOID
    advapi.FreeSid(sid)


def _delete_windows_appcontainer_profile(profile_name: str) -> None:
    import ctypes
    from ctypes import wintypes

    userenv = ctypes.WinDLL("userenv", use_last_error=True)
    userenv.DeleteAppContainerProfile.argtypes = [wintypes.LPCWSTR]
    userenv.DeleteAppContainerProfile.restype = ctypes.c_long
    last_result = 0
    for attempt in range(3):
        last_result = userenv.DeleteAppContainerProfile(profile_name)
        if last_result == 0:
            return
        if attempt < 2:
            time.sleep(0.25)
    raise SandboxError(
        f"DeleteAppContainerProfile falhou (HRESULT 0x{last_result & 0xFFFFFFFF:08X})"
    )


def _select_windows_drive_letter(used_mask: int) -> str:
    if type(used_mask) is not int or not 0 <= used_mask <= 0xFFFFFFFF:
        raise SandboxError("máscara de unidades Windows inválida")
    for codepoint in range(ord("Z"), ord("C"), -1):
        if not used_mask & (1 << (codepoint - ord("A"))):
            return chr(codepoint)
    raise SandboxError("não existe letra de unidade livre para o VHDX sintético")


def _windows_logical_drive_mask() -> int:
    import ctypes
    from ctypes import wintypes

    kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel.GetLogicalDrives.argtypes = []
    kernel.GetLogicalDrives.restype = wintypes.DWORD
    mask = kernel.GetLogicalDrives()
    if not mask:
        raise ctypes.WinError(ctypes.get_last_error())
    return mask


def _available_windows_drive_letter() -> str:
    return _select_windows_drive_letter(_windows_logical_drive_mask())


def _windows_drive_letter_is_mapped(letter: str) -> bool:
    if not re.fullmatch(r"[D-Z]", letter):
        raise SandboxError("letra de unidade Windows inválida")
    return bool(_windows_logical_drive_mask() & (1 << (ord(letter) - ord("A"))))


def _prepare_windows_appcontainer_access(
    volume_root: Path,
    root: Path,
    python_directory: Path,
    sid: str,
    *,
    read_only_sandbox: bool = False,
) -> None:
    # Keep the VHDX on a drive letter: AppContainer traversal through mount
    # points is unreliable even when the target volume DACL grants the SID.
    script = (
        "$ErrorActionPreference='Stop'; "
        "$icaclsPath = Join-Path $env:SYSTEMROOT 'System32\\icacls.exe'; "
        "$currentUserSid = [System.Security.Principal.WindowsIdentity]::GetCurrent().User.Value; "
        "$volumePackageGrant = '*{0}:(X)' -f $env:F01_APP_CONTAINER_SID; "
        "$volumeUserGrant = '*{0}:(X)' -f $currentUserSid; "
        "$sandboxAccess = if ($env:F01_SANDBOX_READ_ONLY -eq 'true') { 'RX' } else { 'M' }; "
        "$rootGrant = '*{0}:(OI)(CI){1}' -f $env:F01_APP_CONTAINER_SID, $sandboxAccess; "
        "$pythonGrant = '*{0}:(OI)(CI)RX' -f $env:F01_APP_CONTAINER_SID; "
        "$userRootGrant = '*{0}:(OI)(CI)M' -f $currentUserSid; "
        "$userPythonGrant = '*{0}:(OI)(CI)RX' -f $currentUserSid; "
        "$systemGrant = '*S-1-5-18:(OI)(CI)F'; "
        "$administratorsGrant = '*S-1-5-32-544:(OI)(CI)F'; "
        "& $icaclsPath $env:F01_VOLUME_ROOT /grant $volumePackageGrant $volumeUserGrant | Out-Null; "
        "if ($LASTEXITCODE -ne 0) { throw 'volume root traversal setup failed' }; "
        "& $icaclsPath $env:F01_SANDBOX_DIR /setintegritylevel low | Out-Null; "
        "if ($LASTEXITCODE -ne 0) { throw 'sandbox integrity setup failed' }; "
        "& $icaclsPath $env:F01_SANDBOX_DIR /reset /C | Out-Null; "
        "if ($LASTEXITCODE -ne 0) { throw 'sandbox ACL reset failed' }; "
        "& $icaclsPath $env:F01_SANDBOX_DIR /inheritance:r /C | Out-Null; "
        "if ($LASTEXITCODE -ne 0) { throw 'sandbox inheritance removal failed' }; "
        "& $icaclsPath $env:F01_SANDBOX_DIR /grant:r $rootGrant $userRootGrant "
        "$systemGrant $administratorsGrant /C | Out-Null; "
        "if ($LASTEXITCODE -ne 0) { throw 'sandbox ACL setup failed' }; "
        "& $icaclsPath $env:F01_PYTHON_DIR /grant $pythonGrant $userPythonGrant | Out-Null; "
        "if ($LASTEXITCODE -ne 0) { throw 'Python ACL setup failed' }; "
        "$volumeAcl = Get-Acl -LiteralPath $env:F01_VOLUME_ROOT; "
        "$rootAcl = Get-Acl -LiteralPath $env:F01_SANDBOX_DIR; "
        "$pythonAcl = Get-Acl -LiteralPath $env:F01_PYTHON_DIR; "
        "$rootRules = $rootAcl.GetAccessRules($true, $true, "
        "[System.Security.Principal.SecurityIdentifier]); "
        "$packageRootRules = @($rootRules | Where-Object { "
        "$_.IdentityReference.Value -eq $env:F01_APP_CONTAINER_SID -and "
        "$_.AccessControlType -eq [System.Security.AccessControl.AccessControlType]::Allow }); "
        "$packageRootRights = 0; foreach ($rule in $packageRootRules) { "
        "$packageRootRights = $packageRootRights -bor [int]$rule.FileSystemRights }; "
        "$volumeSddl = $volumeAcl.Sddl; "
        "$rootSddl = $rootAcl.Sddl; $pythonSddl = $pythonAcl.Sddl; "
        "$volumeAce = 'A;;{0};;;{1})' -f $env:F01_SDDL_TRAVERSE_MASK, $env:F01_APP_CONTAINER_SID; "
        "$sandboxMask = if ($env:F01_SANDBOX_READ_ONLY -eq 'true') "
        "{ $env:F01_SDDL_READ_EXECUTE_MASK } else { $env:F01_SDDL_MODIFY_MASK }; "
        "$rootAce = 'A;OICI;{0};;;{1})' -f $sandboxMask, $env:F01_APP_CONTAINER_SID; "
        "$pythonAce = 'A;OICI;{0};;;{1})' -f $env:F01_SDDL_READ_EXECUTE_MASK, $env:F01_APP_CONTAINER_SID; "
        "function Test-UserAccess($acl, $rights, $inheritance) { "
        "$requiredRights = [int]$rights; $requiredInheritance = [int]$inheritance; "
        "$rules = $acl.GetAccessRules($true, $true, [System.Security.Principal.SecurityIdentifier]); "
        "foreach ($rule in $rules) { "
        "if ($rule.IdentityReference.Value -eq $currentUserSid -and "
        "$rule.AccessControlType -eq [System.Security.AccessControl.AccessControlType]::Allow -and "
        "(([int]$rule.FileSystemRights -band $requiredRights) -eq $requiredRights) -and "
        "(([int]$rule.InheritanceFlags -band $requiredInheritance) -eq $requiredInheritance)) "
        "{ return $true } }; return $false }; "
        "$inheritChildren = [System.Security.AccessControl.InheritanceFlags]::ContainerInherit -bor "
        "[System.Security.AccessControl.InheritanceFlags]::ObjectInherit; "
        "$traverse = [System.Security.AccessControl.FileSystemRights]::Traverse; "
        "$modify = [System.Security.AccessControl.FileSystemRights]::Modify; "
        "$readExecute = [System.Security.AccessControl.FileSystemRights]::ReadAndExecute; "
        "$writeRights = [int]([System.Security.AccessControl.FileSystemRights]::WriteData -bor "
        "[System.Security.AccessControl.FileSystemRights]::AppendData -bor "
        "[System.Security.AccessControl.FileSystemRights]::WriteAttributes -bor "
        "[System.Security.AccessControl.FileSystemRights]::WriteExtendedAttributes -bor "
        "[System.Security.AccessControl.FileSystemRights]::Delete -bor "
        "[System.Security.AccessControl.FileSystemRights]::DeleteSubdirectoriesAndFiles -bor "
        "[System.Security.AccessControl.FileSystemRights]::ChangePermissions -bor "
        "[System.Security.AccessControl.FileSystemRights]::TakeOwnership); "
        "if (!$volumeSddl.Contains($volumeAce)) { throw 'AppContainer volume-root ACL verification failed' }; "
        "if (!(Test-UserAccess $volumeAcl $traverse 0)) { throw 'user volume-root ACL verification failed' }; "
        "if (!$rootSddl.Contains($rootAce)) { throw 'AppContainer VHDX ACL verification failed' }; "
        "if (!$rootAcl.AreAccessRulesProtected) { throw 'sandbox ACL inheritance remains enabled' }; "
        "if ($env:F01_SANDBOX_READ_ONLY -eq 'true' -and "
        "($packageRootRights -band $writeRights) -ne 0) { "
        "throw 'read-only sandbox ACL grants AppContainer write access' }; "
        "if (!(Test-UserAccess $rootAcl $modify $inheritChildren)) { throw 'user VHDX ACL verification failed' }; "
        "if (!$pythonSddl.Contains($pythonAce)) { throw 'AppContainer Python ACL verification failed' }; "
        "if (!(Test-UserAccess $pythonAcl $readExecute $inheritChildren)) { throw 'user Python ACL verification failed' }; "
        "Write-Output 'F01_APPCONTAINER_ACL_OK'"
    )
    output = _powershell(
        script,
        environment={
            "F01_VOLUME_ROOT": str(volume_root),
            "F01_SANDBOX_DIR": str(root),
            "F01_PYTHON_DIR": str(python_directory),
            "F01_APP_CONTAINER_SID": sid,
            "F01_SDDL_TRAVERSE_MASK": WINDOWS_SDDL_TRAVERSE_MASK,
            "F01_SDDL_MODIFY_MASK": WINDOWS_SDDL_MODIFY_MASK,
            "F01_SDDL_READ_EXECUTE_MASK": WINDOWS_SDDL_READ_EXECUTE_MASK,
            "F01_SANDBOX_READ_ONLY": str(read_only_sandbox).lower(),
        },
        timeout=WINDOWS_ADMIN_OPERATION_TIMEOUT_SECONDS,
    )
    if output.strip() != "F01_APPCONTAINER_ACL_OK":
        raise SandboxError("ACLs do AppContainer não foram confirmadas")
    root_label = _windows_mandatory_label_sddl(root)
    if not re.search(r"\(ML;(?:OICI|OI|CI)?;NW;;;LW\)", root_label):
        raise SandboxError("integridade baixa do VHDX não foi confirmada")


def _stage_synthetic_node(runtime: Path, sid: str) -> None:
    source = shutil.which("node.exe") or ""
    if not re.fullmatch(
        r"[C-D]:\\(?:Program Files\\nodejs|hostedtoolcache\\windows\\node\\22\.24\.0\\x64)\\node\.exe",
        source, re.IGNORECASE,
    ):
        raise SandboxError("Node fora dos caminhos do runner")
    target = runtime / "node.exe"
    runtime.mkdir()
    with open(source, "rb") as stream, target.open("xb") as output:
        if not 0 < os.fstat(stream.fileno()).st_size <= 100 * 1024 * 1024:
            raise SandboxError("tamanho de Node inesperado")
        shutil.copyfileobj(stream, output)
    with target.open("rb") as stream:
        if hashlib.file_digest(stream, "sha256").hexdigest() != WINDOWS_NODE_SHA256:
            raise SandboxError("Node sintético divergente")
    _prepare_windows_candidate_access(runtime, sid)


def _prepare_windows_candidate_access(candidate: Path, sid: str) -> None:
    """Aplicar leitura e execução a uma árvore verificada do VHDX."""
    script = (
        "$ErrorActionPreference='Stop'; "
        "$icaclsPath = Join-Path $env:SYSTEMROOT 'System32\\icacls.exe'; "
        "& $icaclsPath $env:F01_CANDIDATE_DIR /setintegritylevel medium /T /C | Out-Null; "
        "if ($LASTEXITCODE -ne 0) { throw 'candidate integrity setup failed' }; "
        "$sid = [System.Security.Principal.SecurityIdentifier]::new($env:F01_APP_CONTAINER_SID); "
        "$userSid = [System.Security.Principal.SecurityIdentifier]::new($env:F01_CURRENT_USER_SID); "
        "$systemSid = [System.Security.Principal.SecurityIdentifier]::new('S-1-5-18'); "
        "$administratorsSid = [System.Security.Principal.SecurityIdentifier]::new('S-1-5-32-544'); "
        "$readExecute = [System.Security.AccessControl.FileSystemRights]::ReadAndExecute; "
        "$fullControl = [System.Security.AccessControl.FileSystemRights]::FullControl; "
        "$allow = [System.Security.AccessControl.AccessControlType]::Allow; "
        "$writeRights = [int]([System.Security.AccessControl.FileSystemRights]::WriteData -bor "
        "[System.Security.AccessControl.FileSystemRights]::AppendData -bor "
        "[System.Security.AccessControl.FileSystemRights]::WriteAttributes -bor "
        "[System.Security.AccessControl.FileSystemRights]::WriteExtendedAttributes -bor "
        "[System.Security.AccessControl.FileSystemRights]::Delete -bor "
        "[System.Security.AccessControl.FileSystemRights]::DeleteSubdirectoriesAndFiles -bor "
        "[System.Security.AccessControl.FileSystemRights]::ChangePermissions -bor "
        "[System.Security.AccessControl.FileSystemRights]::TakeOwnership); "
        "$entries = @((Get-Item -LiteralPath $env:F01_CANDIDATE_DIR)) + "
        "@(Get-ChildItem -LiteralPath $env:F01_CANDIDATE_DIR -Force -Recurse); "
        "if ($entries.Count -gt 40000) { throw 'candidate contains too many ACL entries' }; "
        "foreach ($entry in $entries) { "
        "if (($entry.Attributes -band [System.IO.FileAttributes]::ReparsePoint) -ne 0) { "
        "throw 'candidate ACL refuses reparse points' }; "
        "$acl = Get-Acl -LiteralPath $entry.FullName; "
        "$acl.SetAccessRuleProtection($true,$false); "
        "foreach ($existingRule in @($acl.Access)) { [void]$acl.RemoveAccessRuleSpecific($existingRule) }; "
        "$packageRule = [System.Security.AccessControl.FileSystemAccessRule]::new($sid,$readExecute,$allow); "
        "$userRule = [System.Security.AccessControl.FileSystemAccessRule]::new($userSid,$fullControl,$allow); "
        "$systemRule = [System.Security.AccessControl.FileSystemAccessRule]::new($systemSid,$fullControl,$allow); "
        "$administratorsRule = [System.Security.AccessControl.FileSystemAccessRule]::new($administratorsSid,$fullControl,$allow); "
        "[void]$acl.AddAccessRule($packageRule); [void]$acl.AddAccessRule($userRule); "
        "[void]$acl.AddAccessRule($systemRule); [void]$acl.AddAccessRule($administratorsRule); "
        "Set-Acl -LiteralPath $entry.FullName -AclObject $acl; "
        "$acl = Get-Acl -LiteralPath $entry.FullName; "
        "$rules = $acl.GetAccessRules($true, $true, [System.Security.Principal.SecurityIdentifier]); "
        "$allowed = @($rules | Where-Object { $_.IdentityReference.Value -eq $sid -and "
        "$_.AccessControlType -eq [System.Security.AccessControl.AccessControlType]::Allow }); "
        "$actual = 0; foreach ($rule in $allowed) { $actual = $actual -bor [int]$rule.FileSystemRights }; "
        "$readExecuteMask = [int]$readExecute; "
        "if (!$acl.AreAccessRulesProtected) { throw 'candidate ACL inheritance remains enabled' }; "
        "if (($actual -band $readExecuteMask) -ne $readExecuteMask) { "
        "throw 'candidate ACL omits read/execute' }; "
        "if (($actual -band $writeRights) -ne 0) { "
        "throw 'candidate ACL grants write access' }; "
        "if (@($rules).Count -ne 4) { throw 'candidate ACL contains unapproved principals' } }; "
        "Write-Output 'F01_CANDIDATE_ACL_READ_ONLY'"
    )
    current_user_sid = _powershell(
        "[System.Security.Principal.WindowsIdentity]::GetCurrent().User.Value",
        environment={},
    ).strip()
    if not re.fullmatch(r"S-1-[0-9]+(?:-[0-9]+)+", current_user_sid):
        raise SandboxError("SID do utilizador Windows inválido")
    output = _powershell(
        script,
        environment={
            "F01_CANDIDATE_DIR": str(candidate),
            "F01_APP_CONTAINER_SID": sid,
            "F01_CURRENT_USER_SID": current_user_sid,
        },
        timeout=WINDOWS_ADMIN_OPERATION_TIMEOUT_SECONDS,
    )
    if output.strip() != "F01_CANDIDATE_ACL_READ_ONLY":
        raise SandboxError("ACL de leitura do candidato não foi confirmada")


def _windows_mandatory_label_sddl(path: Path) -> str:
    import ctypes
    from ctypes import wintypes

    advapi = ctypes.WinDLL("advapi32", use_last_error=True)
    kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    advapi.GetNamedSecurityInfoW.argtypes = [
        wintypes.LPCWSTR, wintypes.DWORD, wintypes.DWORD,
        ctypes.POINTER(wintypes.LPVOID), ctypes.POINTER(wintypes.LPVOID),
        ctypes.POINTER(wintypes.LPVOID), ctypes.POINTER(wintypes.LPVOID),
        ctypes.POINTER(wintypes.LPVOID),
    ]
    advapi.GetNamedSecurityInfoW.restype = wintypes.DWORD
    advapi.ConvertSecurityDescriptorToStringSecurityDescriptorW.argtypes = [
        wintypes.LPVOID, wintypes.DWORD, wintypes.DWORD,
        ctypes.POINTER(wintypes.LPWSTR), ctypes.POINTER(wintypes.DWORD),
    ]
    advapi.ConvertSecurityDescriptorToStringSecurityDescriptorW.restype = wintypes.BOOL
    kernel.LocalFree.argtypes = [wintypes.HLOCAL]
    kernel.LocalFree.restype = wintypes.HLOCAL

    security_descriptor = wintypes.LPVOID()
    result = advapi.GetNamedSecurityInfoW(
        str(path), WINDOWS_SE_FILE_OBJECT, WINDOWS_LABEL_SECURITY_INFORMATION,
        None, None, None, None,
        ctypes.byref(security_descriptor),
    )
    if result != 0:
        raise SandboxError(
            f"GetNamedSecurityInfoW não leu a etiqueta (WinError {result})"
        )
    try:
        sddl = wintypes.LPWSTR()
        sddl_length = wintypes.DWORD()
        if not advapi.ConvertSecurityDescriptorToStringSecurityDescriptorW(
            security_descriptor, WINDOWS_SDDL_REVISION_1,
            WINDOWS_LABEL_SECURITY_INFORMATION,
            ctypes.byref(sddl), ctypes.byref(sddl_length),
        ):
            error = ctypes.get_last_error()
            raise SandboxError(
                "ConvertSecurityDescriptorToStringSecurityDescriptorW falhou "
                f"(WinError {error})"
            )
        try:
            if not sddl.value:
                raise SandboxError("Windows devolveu uma etiqueta de integridade vazia")
            return sddl.value
        finally:
            kernel.LocalFree(sddl)
    finally:
        kernel.LocalFree(security_descriptor)


def _set_windows_guard_security(guard: Path, appcontainer_sid: str) -> None:
    script = (
        "$ErrorActionPreference='Stop'; "
        "$icaclsPath = Join-Path $env:SYSTEMROOT 'System32\\icacls.exe'; "
        "$sid=New-Object System.Security.Principal.SecurityIdentifier($env:F01_APP_CONTAINER_SID); "
        "$currentUserSid=[System.Security.Principal.WindowsIdentity]::GetCurrent().User; "
        "$systemSid=[System.Security.Principal.SecurityIdentifier]::new("
        "[System.Security.Principal.WellKnownSidType]::LocalSystemSid,$null); "
        "$administratorsSid=[System.Security.Principal.SecurityIdentifier]::new("
        "[System.Security.Principal.WellKnownSidType]::BuiltinAdministratorsSid,$null); "
        "$writeRights=[System.Security.AccessControl.FileSystemRights]::WriteData -bor "
        "[System.Security.AccessControl.FileSystemRights]::AppendData -bor "
        "[System.Security.AccessControl.FileSystemRights]::WriteAttributes -bor "
        "[System.Security.AccessControl.FileSystemRights]::WriteExtendedAttributes -bor "
        "[System.Security.AccessControl.FileSystemRights]::Delete; "
        "& $icaclsPath $env:F01_GUARD_FILE /setintegritylevel medium | Out-Null; "
        "if ($LASTEXITCODE -ne 0) { throw 'guard integrity setup failed' }; "
        "$acl=Get-Acl -LiteralPath $env:F01_GUARD_FILE; "
        "$acl.SetAccessRuleProtection($true,$false); $acl.PurgeAccessRules($sid); "
        "$fullControl=[System.Security.AccessControl.FileSystemRights]::FullControl; "
        "$systemRule=[System.Security.AccessControl.FileSystemAccessRule]::new($systemSid,$fullControl,"
        "[System.Security.AccessControl.AccessControlType]::Allow); "
        "$administratorsRule=[System.Security.AccessControl.FileSystemAccessRule]::new($administratorsSid,$fullControl,"
        "[System.Security.AccessControl.AccessControlType]::Allow); "
        "$packageRead=[System.Security.AccessControl.FileSystemAccessRule]::new($sid,"
        "[System.Security.AccessControl.FileSystemRights]::Read,"
        "[System.Security.AccessControl.AccessControlType]::Allow); "
        "$userModify=[System.Security.AccessControl.FileSystemAccessRule]::new($currentUserSid,"
        "[System.Security.AccessControl.FileSystemRights]::Modify,"
        "[System.Security.AccessControl.AccessControlType]::Allow); "
        "[void]$acl.AddAccessRule($systemRule); [void]$acl.AddAccessRule($administratorsRule); "
        "[void]$acl.AddAccessRule($packageRead); [void]$acl.AddAccessRule($userModify); "
        "Set-Acl -LiteralPath $env:F01_GUARD_FILE -AclObject $acl; "
        "$verifiedAcl=Get-Acl -LiteralPath $env:F01_GUARD_FILE; "
        "$verifiedRules=$verifiedAcl.GetAccessRules($true,$false,"
        "[System.Security.Principal.SecurityIdentifier]); "
        "$packageRules=@($verifiedRules | Where-Object { $_.IdentityReference.Value -eq $sid.Value }); "
        "$packageReadVerified=@($packageRules | Where-Object { "
        "$_.AccessControlType -eq [System.Security.AccessControl.AccessControlType]::Allow -and "
        "(($_.FileSystemRights -band [System.Security.AccessControl.FileSystemRights]::Read) -eq "
        "[System.Security.AccessControl.FileSystemRights]::Read) }); "
        "$packageWriteVerified=@($packageRules | Where-Object { "
        "$_.AccessControlType -eq [System.Security.AccessControl.AccessControlType]::Allow -and "
        "($_.FileSystemRights -band $writeRights) -ne 0 }); "
        "$userModifyVerified=@($verifiedRules | Where-Object { "
        "$_.IdentityReference.Value -eq $currentUserSid.Value -and "
        "$_.AccessControlType -eq [System.Security.AccessControl.AccessControlType]::Allow -and "
        "(($_.FileSystemRights -band [System.Security.AccessControl.FileSystemRights]::Modify) -eq "
        "[System.Security.AccessControl.FileSystemRights]::Modify) }); "
        "if (!$verifiedAcl.AreAccessRulesProtected -or !$packageReadVerified -or "
        "$packageWriteVerified -or !$userModifyVerified) { "
        "throw 'guard AppContainer read-only ACL verification failed' }; "
        "Write-Output 'F01_GUARD_MEDIUM_SET'"
    )
    output = _powershell(
        script,
        environment={
            "F01_GUARD_FILE": str(guard),
            "F01_APP_CONTAINER_SID": appcontainer_sid,
        },
        timeout=WINDOWS_ADMIN_OPERATION_TIMEOUT_SECONDS,
    )
    if output.strip() != "F01_GUARD_MEDIUM_SET":
        raise SandboxError("configuração de integridade média da guarda não foi confirmada")
    label_sddl = _windows_mandatory_label_sddl(guard)
    if not re.fullmatch(r"S:(?:AI|PAI)?\(ML;;NW;;;ME\)", label_sddl):
        raise SandboxError(
            "integridade média da guarda não foi confirmada "
            f"(SDDL observado: {label_sddl[:128]!r})"
        )


def _read_windows_probe_log(path: Path) -> str:
    try:
        with path.open("rb") as log:
            content = log.read(WINDOWS_PROBE_LOG_MAX_BYTES + 1)
    except OSError:
        return ""
    if len(content) > WINDOWS_PROBE_LOG_MAX_BYTES:
        return "diagnóstico excede o limite"
    return " ".join(content.decode("utf-8", errors="replace").split())[-512:]


def _cleanup_windows_vhdx(
    volume_root: Path,
    drive_letter: str,
    vhd_path: Path,
    directory: Path,
    *,
    volume_mounted: bool,
    vhd_attached: bool,
    expected_volume_label: str,
    expected_volume_total: int,
) -> None:
    errors: list[str] = []
    if volume_mounted:
        try:
            actual_label, file_system = _windows_volume_identity(volume_root)
            if (actual_label.casefold() != expected_volume_label.casefold()
                    or file_system.casefold() != "ntfs"):
                errors.append(
                    "letra temporária aponta para volume inesperado "
                    f"(rótulo={actual_label!r}, sistema={file_system!r})"
                )
            else:
                actual_total = (
                    expected_volume_total if expected_volume_total == 0
                    else _windows_volume_space(volume_root)[0]
                )
                if actual_total != expected_volume_total:
                    errors.append(
                        "letra temporária aponta para volume inesperado "
                        f"(capacidade={actual_total}, esperada={expected_volume_total})"
                    )
                else:
                    _diskpart(
                        [f"select volume={drive_letter}", f"remove letter={drive_letter}"],
                        directory,
                    )
                    if _windows_drive_letter_is_mapped(drive_letter):
                        errors.append("a letra temporária do VHDX persistiu")
        except (OSError, SandboxError, subprocess.TimeoutExpired) as error:
            errors.append(f"não foi possível remover a letra do VHDX: {error}")
    if vhd_attached:
        try:
            _dismount_windows_vhdx(vhd_path)
        except (OSError, SandboxError, subprocess.TimeoutExpired) as error:
            errors.append(f"não foi possível destacar o VHDX: {error}")
    if vhd_path.exists():
        try:
            _remove_vhdx(vhd_path)
        except (OSError, SandboxError) as error:
            errors.append(str(error))
    if errors:
        raise SandboxError("limpeza do VHDX incompleta: " + "; ".join(errors))


def _windows_volume_identity(path: Path) -> tuple[str, str]:
    import ctypes
    from ctypes import wintypes

    kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    get_volume_information = kernel.GetVolumeInformationW
    get_volume_information.argtypes = [
        wintypes.LPCWSTR, wintypes.LPWSTR, wintypes.DWORD,
        ctypes.POINTER(wintypes.DWORD), ctypes.POINTER(wintypes.DWORD),
        ctypes.POINTER(wintypes.DWORD), wintypes.LPWSTR, wintypes.DWORD,
    ]
    get_volume_information.restype = wintypes.BOOL
    volume_label = ctypes.create_unicode_buffer(33)
    file_system_name = ctypes.create_unicode_buffer(32)
    serial_number = wintypes.DWORD()
    maximum_component_length = wintypes.DWORD()
    file_system_flags = wintypes.DWORD()
    if not get_volume_information(
        str(path), volume_label, len(volume_label), ctypes.byref(serial_number),
        ctypes.byref(maximum_component_length), ctypes.byref(file_system_flags),
        file_system_name, len(file_system_name),
    ):
        raise ctypes.WinError(ctypes.get_last_error())
    return volume_label.value, file_system_name.value


def _windows_volume_space(path: Path) -> tuple[int, int]:
    import ctypes
    from ctypes import wintypes

    kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel.GetDiskFreeSpaceExW.argtypes = [
        wintypes.LPCWSTR, ctypes.POINTER(ctypes.c_ulonglong),
        ctypes.POINTER(ctypes.c_ulonglong), ctypes.POINTER(ctypes.c_ulonglong),
    ]
    kernel.GetDiskFreeSpaceExW.restype = wintypes.BOOL
    available = ctypes.c_ulonglong()
    total = ctypes.c_ulonglong()
    free = ctypes.c_ulonglong()
    if not kernel.GetDiskFreeSpaceExW(
        str(path), ctypes.byref(available), ctypes.byref(total), ctypes.byref(free),
    ):
        raise ctypes.WinError(ctypes.get_last_error())
    return total.value, available.value


def _exercise_windows_disk_limit(root: Path, limit: int) -> tuple[int, int, int]:
    if limit not in (WINDOWS_VHD_LIMIT_BYTES, WINDOWS_SMOKE_VHD_LIMIT_BYTES):
        raise SandboxError("quota sintética desconhecida")
    path = root / "capacity-probe.bin"
    block = bytes(1024 * 1024)
    total, available_before = _windows_volume_space(root)
    written = 0
    disk_full = False
    try:
        with path.open("xb", buffering=0) as stream:
            while written < limit + len(block):
                try:
                    count = stream.write(block)
                except OSError as error:
                    if error.errno != 28 and getattr(error, "winerror", None) != 112:
                        raise
                    disk_full = True
                    break
                if count != len(block):
                    raise SandboxError("escrita parcial sem confirmação de disco cheio")
                written += count
    finally:
        path.unlink(missing_ok=True)
    if not disk_full or not limit // 2 <= written <= total <= limit:
        raise SandboxError("o volume Windows não impôs o teto sintético de disco")
    total_after, available_after = _windows_volume_space(root)
    if total_after != total or available_after < available_before - 1024 * 1024:
        raise SandboxError("o espaço do volume sintético não foi reposto após limpeza")
    return total, written, available_after


def _windows_job(*, build_probe: bool = False) -> tuple[int, object, int]:
    memory = BUILD_MEMORY if build_probe else MEMORY_LIMIT_BYTES
    processes = BUILD_PIDS if build_probe else PROCESS_LIMIT
    if build_probe and (os.cpu_count() or 1) < BUILD_CPUS:
        raise SandboxError("Insufficient CPUs")
    import ctypes
    from ctypes import wintypes

    class IoCounters(ctypes.Structure):
        _fields_ = [(name, ctypes.c_ulonglong) for name in (
            "ReadOperationCount", "WriteOperationCount", "OtherOperationCount",
            "ReadTransferCount", "WriteTransferCount", "OtherTransferCount",
        )]

    class BasicLimit(ctypes.Structure):
        _fields_ = [
            ("PerProcessUserTimeLimit", ctypes.c_longlong), ("PerJobUserTimeLimit", ctypes.c_longlong),
            ("LimitFlags", wintypes.DWORD), ("MinimumWorkingSetSize", ctypes.c_size_t),
            ("MaximumWorkingSetSize", ctypes.c_size_t), ("ActiveProcessLimit", wintypes.DWORD),
            ("Affinity", ctypes.c_size_t), ("PriorityClass", wintypes.DWORD),
            ("SchedulingClass", wintypes.DWORD),
        ]

    class ExtendedLimit(ctypes.Structure):
        _fields_ = [
            ("BasicLimitInformation", BasicLimit), ("IoInfo", IoCounters),
            ("ProcessMemoryLimit", ctypes.c_size_t), ("JobMemoryLimit", ctypes.c_size_t),
            ("PeakProcessMemoryUsed", ctypes.c_size_t), ("PeakJobMemoryUsed", ctypes.c_size_t),
        ]

    class CpuRateControl(ctypes.Structure):
        _fields_ = [("ControlFlags", wintypes.DWORD), ("CpuRate", wintypes.DWORD)]

    kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel.CreateJobObjectW.argtypes = [ctypes.c_void_p, wintypes.LPCWSTR]
    kernel.CreateJobObjectW.restype = wintypes.HANDLE
    kernel.SetInformationJobObject.argtypes = [
        wintypes.HANDLE, wintypes.INT, ctypes.c_void_p, wintypes.DWORD,
    ]
    kernel.SetInformationJobObject.restype = wintypes.BOOL
    kernel.QueryInformationJobObject.argtypes = [
        wintypes.HANDLE, wintypes.INT, ctypes.c_void_p, wintypes.DWORD,
        ctypes.POINTER(wintypes.DWORD),
    ]
    kernel.QueryInformationJobObject.restype = wintypes.BOOL
    kernel.CloseHandle.argtypes = [wintypes.HANDLE]
    kernel.CloseHandle.restype = wintypes.BOOL
    handle = kernel.CreateJobObjectW(None, None)
    if not handle:
        raise ctypes.WinError(ctypes.get_last_error())
    limits = ExtendedLimit()
    required_limit_flags = (
        JOB_OBJECT_LIMIT_PROCESS_TIME | JOB_OBJECT_LIMIT_ACTIVE_PROCESS
        | JOB_OBJECT_LIMIT_JOB_MEMORY | JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE
    )
    limits.BasicLimitInformation.LimitFlags = required_limit_flags
    limits.BasicLimitInformation.PerProcessUserTimeLimit = 30 * 10_000_000
    limits.BasicLimitInformation.ActiveProcessLimit = processes
    limits.JobMemoryLimit = memory
    if not kernel.SetInformationJobObject(handle, 9, ctypes.byref(limits), ctypes.sizeof(limits)):
        error = ctypes.WinError(ctypes.get_last_error())
        kernel.CloseHandle(handle)
        raise error
    logical_cpus = os.cpu_count() or 1
    expected_cpu_rate = min(10_000, max(1, round(10_000 / logical_cpus)))
    if build_probe:
        expected_cpu_rate = BUILD_CPUS * 10_000 // logical_cpus
    cpu_limit = CpuRateControl(
        JOB_OBJECT_CPU_RATE_CONTROL_ENABLE | JOB_OBJECT_CPU_RATE_CONTROL_HARD_CAP,
        expected_cpu_rate,
    )
    if not kernel.SetInformationJobObject(handle, 15, ctypes.byref(cpu_limit), ctypes.sizeof(cpu_limit)):
        error = ctypes.WinError(ctypes.get_last_error())
        kernel.CloseHandle(handle)
        raise error
    actual_limits = ExtendedLimit()
    returned_length = wintypes.DWORD()
    if not kernel.QueryInformationJobObject(
        handle, JOB_OBJECT_EXTENDED_LIMIT_INFORMATION, ctypes.byref(actual_limits),
        ctypes.sizeof(actual_limits), ctypes.byref(returned_length),
    ):
        error = ctypes.WinError(ctypes.get_last_error())
        kernel.CloseHandle(handle)
        raise error
    if (
        actual_limits.BasicLimitInformation.LimitFlags & required_limit_flags != required_limit_flags
        or actual_limits.BasicLimitInformation.ActiveProcessLimit != processes
        or actual_limits.JobMemoryLimit != memory
        or returned_length.value != ctypes.sizeof(actual_limits)
    ):
        kernel.CloseHandle(handle)
        raise SandboxError("Job Object não aplicou os limites de memória/processos pedidos")
    actual_cpu_limit = CpuRateControl()
    if not kernel.QueryInformationJobObject(
        handle, JOB_OBJECT_CPU_RATE_CONTROL_INFORMATION, ctypes.byref(actual_cpu_limit),
        ctypes.sizeof(actual_cpu_limit), ctypes.byref(returned_length),
    ):
        error = ctypes.WinError(ctypes.get_last_error())
        kernel.CloseHandle(handle)
        raise error
    expected_cpu_flags = JOB_OBJECT_CPU_RATE_CONTROL_ENABLE | JOB_OBJECT_CPU_RATE_CONTROL_HARD_CAP
    if (
        actual_cpu_limit.ControlFlags & expected_cpu_flags != expected_cpu_flags
        or actual_cpu_limit.CpuRate != expected_cpu_rate
        or returned_length.value != ctypes.sizeof(actual_cpu_limit)
    ):
        kernel.CloseHandle(handle)
        raise SandboxError("Job Object não aplicou o teto de CPU pedido")
    kernel.AssignProcessToJobObject.argtypes = [wintypes.HANDLE, wintypes.HANDLE]
    kernel.AssignProcessToJobObject.restype = wintypes.BOOL
    kernel.ResumeThread.argtypes = [wintypes.HANDLE]
    kernel.ResumeThread.restype = wintypes.DWORD
    kernel.TerminateProcess.argtypes = [wintypes.HANDLE, wintypes.UINT]
    kernel.TerminateJobObject.argtypes = [wintypes.HANDLE, wintypes.UINT]
    kernel.WaitForSingleObject.argtypes = [wintypes.HANDLE, wintypes.DWORD]
    kernel.WaitForSingleObject.restype = wintypes.DWORD
    kernel.GetExitCodeProcess.argtypes = [wintypes.HANDLE, ctypes.POINTER(wintypes.DWORD)]
    kernel.GetExitCodeProcess.restype = wintypes.BOOL
    return handle, kernel, expected_cpu_rate


def _create_restricted_low_token() -> tuple[int, object, tuple[object, object]]:
    import ctypes
    from ctypes import wintypes

    class SidAndAttributes(ctypes.Structure):
        _fields_ = [("Sid", wintypes.LPVOID), ("Attributes", wintypes.DWORD)]

    class MandatoryLabel(ctypes.Structure):
        _fields_ = [("Label", SidAndAttributes)]

    advapi = ctypes.WinDLL("advapi32", use_last_error=True)
    kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel.GetCurrentProcess.restype = wintypes.HANDLE
    kernel.CloseHandle.argtypes = [wintypes.HANDLE]
    kernel.CloseHandle.restype = wintypes.BOOL
    kernel.LocalFree.argtypes = [wintypes.HLOCAL]
    kernel.LocalFree.restype = wintypes.HLOCAL
    advapi.OpenProcessToken.argtypes = [wintypes.HANDLE, wintypes.DWORD, ctypes.POINTER(wintypes.HANDLE)]
    advapi.OpenProcessToken.restype = wintypes.BOOL
    advapi.CreateRestrictedToken.argtypes = [
        wintypes.HANDLE, wintypes.DWORD, wintypes.DWORD,
        ctypes.POINTER(SidAndAttributes), wintypes.DWORD, ctypes.c_void_p,
        wintypes.DWORD, ctypes.c_void_p, ctypes.POINTER(wintypes.HANDLE),
    ]
    advapi.CreateRestrictedToken.restype = wintypes.BOOL
    advapi.ConvertStringSidToSidW.argtypes = [wintypes.LPCWSTR, ctypes.POINTER(wintypes.LPVOID)]
    advapi.ConvertStringSidToSidW.restype = wintypes.BOOL
    advapi.GetLengthSid.argtypes = [wintypes.LPVOID, ctypes.POINTER(wintypes.DWORD)]
    advapi.GetLengthSid.restype = wintypes.BOOL
    advapi.SetTokenInformation.argtypes = [wintypes.HANDLE, wintypes.INT, ctypes.c_void_p, wintypes.DWORD]
    advapi.SetTokenInformation.restype = wintypes.BOOL
    advapi.DuplicateToken.argtypes = [wintypes.HANDLE, wintypes.DWORD, ctypes.POINTER(wintypes.HANDLE)]
    advapi.DuplicateToken.restype = wintypes.BOOL
    advapi.CheckTokenMembership.argtypes = [wintypes.HANDLE, wintypes.LPVOID, ctypes.POINTER(wintypes.BOOL)]
    advapi.CheckTokenMembership.restype = wintypes.BOOL

    original = wintypes.HANDLE()
    restricted = wintypes.HANDLE()
    impersonation = wintypes.HANDLE()
    admin_sid = wintypes.LPVOID()
    low_sid = wintypes.LPVOID()
    if not advapi.OpenProcessToken(
        kernel.GetCurrentProcess(), 0x0002 | 0x0008 | 0x0001 | 0x0080 | 0x0100,
        ctypes.byref(original),
    ):
        raise ctypes.WinError(ctypes.get_last_error())
    try:
        if not advapi.ConvertStringSidToSidW("S-1-5-32-544", ctypes.byref(admin_sid)):
            raise ctypes.WinError(ctypes.get_last_error())
        if not advapi.ConvertStringSidToSidW("S-1-16-4096", ctypes.byref(low_sid)):
            raise ctypes.WinError(ctypes.get_last_error())
        disabled = (SidAndAttributes * 1)(SidAndAttributes(admin_sid, 0))
        if not advapi.CreateRestrictedToken(
            original, 0x0001 | 0x0004, 1, disabled, 0, None, 0, None,
            ctypes.byref(restricted),
        ):
            raise ctypes.WinError(ctypes.get_last_error())
        label = MandatoryLabel(
            SidAndAttributes(low_sid, 0x00000020 | 0x00000040),
        )
        length = wintypes.DWORD()
        if not advapi.GetLengthSid(low_sid, ctypes.byref(length)):
            raise ctypes.WinError(ctypes.get_last_error())
        if not advapi.SetTokenInformation(
            restricted, 25, ctypes.byref(label), ctypes.sizeof(label) + length.value,
        ):
            raise ctypes.WinError(ctypes.get_last_error())
        # CheckTokenMembership requires an impersonation token, while the
        # restricted token used to launch the probe is a primary token.
        if not advapi.DuplicateToken(restricted, 2, ctypes.byref(impersonation)):
            raise ctypes.WinError(ctypes.get_last_error())
        is_admin = wintypes.BOOL()
        if not advapi.CheckTokenMembership(impersonation, admin_sid, ctypes.byref(is_admin)):
            raise ctypes.WinError(ctypes.get_last_error())
        if is_admin.value:
            raise SandboxError("token restrito ainda tem pertença administrativa")
        return restricted, kernel, (admin_sid, low_sid)
    except Exception:
        if restricted:
            kernel.CloseHandle(restricted)
        for sid in (admin_sid, low_sid):
            if sid:
                kernel.LocalFree(sid)
        raise
    finally:
        if impersonation:
            kernel.CloseHandle(impersonation)
        kernel.CloseHandle(original)


def _start_windows_probe(
    root: Path,
    guard: Path,
    parent: Path,
    job: int,
    kernel: object,
    appcontainer_sid: int,
    *,
    probe_kind: str = "synthetic",
    candidate_dir: Path | None = None,
    channel: BinaryIO | None = None,
) -> tuple[int, int]:
    from contextlib import ExitStack
    import ctypes
    import msvcrt
    from ctypes import wintypes

    class StartupInfo(ctypes.Structure):
        _fields_ = [
            ("cb", wintypes.DWORD), ("lpReserved", wintypes.LPWSTR),
            ("lpDesktop", wintypes.LPWSTR), ("lpTitle", wintypes.LPWSTR),
            ("dwX", wintypes.DWORD), ("dwY", wintypes.DWORD),
            ("dwXSize", wintypes.DWORD), ("dwYSize", wintypes.DWORD),
            ("dwXCountChars", wintypes.DWORD), ("dwYCountChars", wintypes.DWORD),
            ("dwFillAttribute", wintypes.DWORD), ("dwFlags", wintypes.DWORD),
            ("wShowWindow", wintypes.WORD), ("cbReserved2", wintypes.WORD),
            ("lpReserved2", ctypes.POINTER(ctypes.c_ubyte)),
            ("hStdInput", wintypes.HANDLE), ("hStdOutput", wintypes.HANDLE),
            ("hStdError", wintypes.HANDLE),
        ]

    class ProcessInfo(ctypes.Structure):
        _fields_ = [
            ("hProcess", wintypes.HANDLE), ("hThread", wintypes.HANDLE),
            ("dwProcessId", wintypes.DWORD), ("dwThreadId", wintypes.DWORD),
        ]

    class StartupInfoEx(ctypes.Structure):
        _fields_ = [("StartupInfo", StartupInfo), ("lpAttributeList", wintypes.LPVOID)]

    class SecurityCapabilities(ctypes.Structure):
        _fields_ = [
            ("AppContainerSid", wintypes.LPVOID),
            ("Capabilities", wintypes.LPVOID),
            ("CapabilityCount", wintypes.DWORD),
            ("Reserved", wintypes.DWORD),
        ]

    startup_ex = StartupInfoEx()
    startup = startup_ex.StartupInfo
    startup.cb = ctypes.sizeof(startup_ex)
    startup.dwFlags = STARTF_USESTDHANDLES
    process = ProcessInfo()
    if channel is not None:
        if candidate_dir is not None or probe_kind not in ("stream-write", "stream-read"):
            raise SandboxError("Unexpected stream access")
        if probe_kind == "stream-write":
            probe_code = """
import os, sys
for _ in range(2560):
    sys.stdout.buffer.write(os.urandom(4194304))
sys.stdout.buffer.flush()
"""
        else:
            probe_code = """
import sys, hashlib
source = sys.stdin.buffer
expected = source.readline(66).strip()
if hashlib.file_digest(source, "sha256").hexdigest().encode("ascii") != expected:
    raise ValueError("Dedicated stream mismatch")
"""
    elif probe_kind == "synthetic":
        probe_code = _windows_probe_code()
        if candidate_dir is not None:
            raise SandboxError("probe sintético não recebe artefactos")
    elif probe_kind == "storage" and candidate_dir is None:
        probe_code = WINDOWS_STORAGE_PROBE
    elif probe_kind == "build-cancel" and candidate_dir is None:
        probe_code = """
import hashlib, os, time, py_compile
from pathlib import Path
root = Path(os.environ["F01_SANDBOX_DIR"])
with (root / "load.bin").open("xb") as f:
    for _ in range(16):
        f.write(bytes(1024**2))
    f.flush()
    os.fsync(f.fileno())
source = "def sum_pair(x, y): return x + y"
reference = compile(source, "<fixture>", "exec")
tree = root / "build"
tree.mkdir()
unit = tree / "fixture.py"
unit.write_text(source, encoding="ascii")
output = tree / "fixture.pyc"
py_compile.compile(str(unit), cfile=str(output), doraise=True)
if not output.is_file() or output.stat().st_size <= 16:
    raise ValueError("compiler output missing")
started = time.monotonic()
rounds = 0
while time.monotonic() - started < 20:
    if compile(source, "<fixture>", "exec") != reference:
        raise ValueError("compiler mismatch")
    with (root / "load.bin").open("rb") as f:
        if hashlib.file_digest(f, "sha256").hexdigest() != "080acf35a507ac9849cfcba47dc2ad83e01b75663a516279c8b9d243b719643e":
            raise ValueError
    rounds += 1
(root / "passes").write_text(str(rounds), encoding="ascii")
(root / "ready").touch(exist_ok=False)
time.sleep(60)
"""
    elif probe_kind == "rdkit":
        if candidate_dir is None or not candidate_dir.is_absolute():
            raise SandboxError("probe RDKit exige caminho absoluto do candidato")
        from .f01_artifact_smoke import rdkit_probe_code

        probe_code = rdkit_probe_code(str(candidate_dir))
    else:
        raise SandboxError("tipo de probe Windows não permitido")
    command = subprocess.list2cmdline([
        sys.executable, "-I", "-S", "-B", "-c", probe_code,
    ])
    mutable_command = ctypes.create_unicode_buffer(command)
    environment = _windows_probe_environment(root, guard, parent)
    if probe_kind == "rdkit" and candidate_dir is not None:
        environment["PATH"] = ";".join((
            str(candidate_dir), str(candidate_dir / "rdkit.libs"), environment["PATH"],
        ))
    ordered_environment = sorted(environment.items(), key=lambda item: item[0].casefold())
    block = ctypes.create_unicode_buffer(
        "\0".join(f"{key}={value}" for key, value in ordered_environment) + "\0\0"
    )
    advapi = ctypes.WinDLL("advapi32", use_last_error=True)
    kernel.InitializeProcThreadAttributeList.argtypes = [
        wintypes.LPVOID, wintypes.DWORD, wintypes.DWORD, ctypes.POINTER(ctypes.c_size_t),
    ]
    kernel.InitializeProcThreadAttributeList.restype = wintypes.BOOL
    kernel.UpdateProcThreadAttribute.argtypes = [
        wintypes.LPVOID, wintypes.DWORD, ctypes.c_size_t, wintypes.LPVOID,
        ctypes.c_size_t, wintypes.LPVOID, ctypes.POINTER(ctypes.c_size_t),
    ]
    kernel.UpdateProcThreadAttribute.restype = wintypes.BOOL
    kernel.DeleteProcThreadAttributeList.argtypes = [wintypes.LPVOID]
    kernel.DeleteProcThreadAttributeList.restype = None
    advapi.CreateProcessAsUserW.argtypes = [
        wintypes.HANDLE, wintypes.LPCWSTR, wintypes.LPWSTR,
        ctypes.c_void_p, ctypes.c_void_p, wintypes.BOOL, wintypes.DWORD,
        wintypes.LPVOID, wintypes.LPCWSTR, wintypes.LPVOID,
        ctypes.POINTER(ProcessInfo),
    ]
    advapi.CreateProcessAsUserW.restype = wintypes.BOOL
    restricted, token_kernel, allocated_sids = _create_restricted_low_token()
    with ExitStack() as cleanup:
        cleanup.callback(token_kernel.CloseHandle, restricted)
        for sid in allocated_sids:
            cleanup.callback(token_kernel.LocalFree, sid)
        attribute_size = ctypes.c_size_t()
        kernel.InitializeProcThreadAttributeList(None, 2, 0, ctypes.byref(attribute_size))
        if not attribute_size.value:
            raise ctypes.WinError(ctypes.get_last_error())
        attribute_storage = ctypes.create_string_buffer(attribute_size.value)
        attribute_list = ctypes.cast(attribute_storage, wintypes.LPVOID)
        if not kernel.InitializeProcThreadAttributeList(
            attribute_list, 2, 0, ctypes.byref(attribute_size),
        ):
            raise ctypes.WinError(ctypes.get_last_error())
        cleanup.callback(kernel.DeleteProcThreadAttributeList, attribute_list)
        startup_ex.lpAttributeList = attribute_list
        capabilities = SecurityCapabilities(appcontainer_sid, None, 0, 0)
        log_path = root / "probe-startup.log"
        try:
            with ExitStack() as io_stack:
                log = io_stack.enter_context(log_path.open("wb") if channel is None else open(os.devnull, "wb"))
                diagnostics = log
                standard_input = io_stack.enter_context(open(os.devnull, "rb"))
                if channel is not None:
                    if probe_kind == "stream-write":
                        log = channel
                    else:
                        standard_input = channel
                input_handle = msvcrt.get_osfhandle(standard_input.fileno())
                output_handle = msvcrt.get_osfhandle(log.fileno())
                os.set_handle_inheritable(input_handle, True)
                os.set_handle_inheritable(output_handle, True)
                startup.hStdInput = wintypes.HANDLE(input_handle)
                startup.hStdOutput = wintypes.HANDLE(output_handle)
                error_handle = msvcrt.get_osfhandle(diagnostics.fileno())
                startup.hStdError = wintypes.HANDLE(error_handle)
                handles = list(dict.fromkeys((input_handle, output_handle, error_handle)))
                if error_handle != output_handle:
                    os.set_handle_inheritable(error_handle, True)
                    io_stack.callback(os.set_handle_inheritable, error_handle, False)
                handle_list = (wintypes.HANDLE * len(handles))(*handles)
                if not kernel.UpdateProcThreadAttribute(
                    attribute_list, 0, PROC_THREAD_ATTRIBUTE_SECURITY_CAPABILITIES,
                    ctypes.byref(capabilities), ctypes.sizeof(capabilities), None, None,
                ):
                    raise ctypes.WinError(ctypes.get_last_error())
                if not kernel.UpdateProcThreadAttribute(
                    attribute_list, 0, PROC_THREAD_ATTRIBUTE_HANDLE_LIST,
                    ctypes.byref(handle_list), ctypes.sizeof(handle_list), None, None,
                ):
                    raise ctypes.WinError(ctypes.get_last_error())
                created = advapi.CreateProcessAsUserW(
                    restricted, sys.executable, mutable_command, None, None, True,
                    WINDOWS_PROBE_CREATION_FLAGS, ctypes.cast(block, wintypes.LPVOID),
                    str(root), ctypes.cast(ctypes.byref(startup_ex), wintypes.LPVOID),
                    ctypes.byref(process),
                )
                os.set_handle_inheritable(input_handle, False)
                os.set_handle_inheritable(output_handle, False)
                if not created:
                    error = ctypes.get_last_error()
                    raise SandboxError(
                        f"CreateProcessAsUserW falhou (WinError {error})"
                    )
                if not kernel.AssignProcessToJobObject(job, process.hProcess):
                    raise ctypes.WinError(ctypes.get_last_error())
                if kernel.ResumeThread(process.hThread) == 0xFFFFFFFF:
                    raise ctypes.WinError(ctypes.get_last_error())
                return process.hProcess, process.hThread
        except Exception:
            if process.hProcess:
                kernel.TerminateProcess(process.hProcess, 1)
            if process.hThread:
                kernel.CloseHandle(process.hThread)
            if process.hProcess:
                kernel.CloseHandle(process.hProcess)
            raise


def _copy_verified_candidate_tree(source: Path, destination: Path, expected_bytes: int) -> int:
    import stat
    from .f01_artifact_smoke import MAX_EXPANDED_BYTES, MAX_MEMBERS

    source_metadata = source.lstat() if source.exists() else None
    if (source.is_symlink() or not source.is_dir() or destination.exists()
            or destination.is_symlink() or source_metadata is None
            or getattr(source_metadata, "st_file_attributes", 0) & 0x400
            or not stat.S_ISDIR(source_metadata.st_mode)
            or not 0 < expected_bytes <= MAX_EXPANDED_BYTES):
        raise SandboxError("árvore de candidato inválida")
    destination.mkdir()
    copied_bytes = 0
    entries = 0
    file_count = 0
    for current, directories, files in os.walk(source, followlinks=False):
        current_path = Path(current)
        relative = current_path.relative_to(source)
        target_directory = destination / relative
        if relative.parts:
            target_directory.mkdir(parents=True, exist_ok=True)
        for directory in directories:
            item = current_path / directory
            metadata = item.lstat()
            if (item.is_symlink() or not stat.S_ISDIR(metadata.st_mode)
                    or getattr(metadata, "st_file_attributes", 0) & 0x400):
                raise SandboxError("diretório não regular na árvore do candidato")
            entries += 1
            if entries > MAX_MEMBERS * 2:
                raise SandboxError("árvore do candidato contém demasiadas entradas")
        for filename in files:
            item = current_path / filename
            metadata = item.lstat()
            if (item.is_symlink() or not stat.S_ISREG(metadata.st_mode)
                    or getattr(metadata, "st_file_attributes", 0) & 0x400
                    or metadata.st_nlink != 1):
                raise SandboxError("ficheiro não regular na árvore do candidato")
            entries += 1
            file_count += 1
            if entries > MAX_MEMBERS * 2 or file_count > MAX_MEMBERS:
                raise SandboxError("árvore do candidato contém demasiados ficheiros")
            copied_bytes += metadata.st_size
            if copied_bytes > expected_bytes:
                raise SandboxError("árvore do candidato excede o tamanho verificado")
            target = target_directory / filename
            with item.open("rb") as source_stream, target.open("xb") as target_stream:
                shutil.copyfileobj(source_stream, target_stream, length=1024 * 1024)
    if copied_bytes != expected_bytes:
        raise SandboxError("tamanho da árvore do candidato diverge do wheel verificado")
    return copied_bytes


def _windows_job_active_processes(job: int, kernel: object) -> int:
    import ctypes
    from ctypes import wintypes

    class BasicAccounting(ctypes.Structure):
        _fields_ = [
            ("TotalUserTime", ctypes.c_longlong),
            ("TotalKernelTime", ctypes.c_longlong),
            ("ThisPeriodTotalUserTime", ctypes.c_longlong),
            ("ThisPeriodTotalKernelTime", ctypes.c_longlong),
            ("TotalPageFaultCount", wintypes.DWORD),
            ("TotalProcesses", wintypes.DWORD),
            ("ActiveProcesses", wintypes.DWORD),
            ("TotalTerminatedProcesses", wintypes.DWORD),
        ]

    accounting = BasicAccounting()
    returned_length = wintypes.DWORD()
    if not kernel.QueryInformationJobObject(
        job, 1, ctypes.byref(accounting), ctypes.sizeof(accounting),
        ctypes.byref(returned_length),
    ):
        raise ctypes.WinError(ctypes.get_last_error())
    if returned_length.value != ctypes.sizeof(accounting):
        raise SandboxError("Job Object devolveu contagem de processos incompleta")
    return accounting.ActiveProcesses


def _wait_for_empty_windows_job(job: int, kernel: object) -> bool:
    if _windows_job_active_processes(job, kernel) == 0:
        return False
    if not kernel.TerminateJobObject(job, 1):
        import ctypes

        raise ctypes.WinError(ctypes.get_last_error())
    deadline = time.monotonic() + 3
    while time.monotonic() < deadline:
        if _windows_job_active_processes(job, kernel) == 0:
            return True
        time.sleep(0.05)
    raise SandboxError("processos sintéticos persistiram no Job Object")


def _windows_stream(root: Path, parent: Path, job: int, kernel: object, sid: int) -> dict[str, object]:
    import ctypes
    from ctypes import wintypes

    def launch(writing: bool, child: BinaryIO, exchange: Callable[[], None]) -> None:
        process, thread = _start_windows_probe(
            root, root / "unused", parent, job, kernel, sid,
            probe_kind="stream-write" if writing else "stream-read", channel=child,
        )
        timer = threading.Timer(240, kernel.TerminateJobObject, args=(job, 1))
        timer.start()
        try:
            exchange()
            code = wintypes.DWORD()
            if (kernel.WaitForSingleObject(process, 15000) != 0
                    or not kernel.GetExitCodeProcess(process, ctypes.byref(code)) or code.value != 0
                    or _windows_job_active_processes(job, kernel) != 0):
                raise SandboxError("AppContainer stream failed")
        finally:
            timer.cancel()
            timer.join()
            closed = kernel.CloseHandle(thread)
            if not kernel.CloseHandle(process) or not closed:
                raise SandboxError("Stream handle cleanup failed")

    return _dedicated_stream(launch)


def _configure_build_quota(image: Path, drive: str, label: str) -> None:
    if (image.name != "workspace.vhdx" or not image.is_absolute()
            or not re.fullmatch("[D-Z]", drive) or not re.fullmatch("F01[0-9a-f]{16}", label)):
        raise SandboxError("Invalid quota target")
    script = r"""
$ErrorActionPreference = 'Stop'
$image = Get-DiskImage -ImagePath $env:F01_IMAGE
$disk = $image | Get-Disk
$partition = Get-Partition -DriveLetter $env:F01_LETTER
$volume = $partition | Get-Volume
if (!$image.Attached -or $disk.IsBoot -or $disk.IsSystem -or
    $disk.Number -ne $partition.DiskNumber -or $volume.FileSystemLabel -ne $env:F01_LABEL -or
    $volume.FileSystem -ne 'NTFS' -or !$volume.Path) { throw 'unverified quota volume' }
$fsutil = Join-Path $env:SYSTEMROOT 'System32\fsutil.exe'
$user = [System.Security.Principal.WindowsIdentity]::GetCurrent().Name
$target = $env:F01_LETTER + ':'
foreach ($action in @('enforce','modify')) {
    if ((Get-Volume -DriveLetter $env:F01_LETTER).Path -ne $volume.Path) { throw 'volume changed' }
    if ($action -eq 'enforce') {
        $status = & $fsutil quota enforce $target
    } else {
        $status = & $fsutil quota modify $target $env:F01_BYTES $env:F01_BYTES $user
    }
    if ($LASTEXITCODE -ne 0) { throw "quota $action failed ($LASTEXITCODE) $status" }
}
"""
    _powershell(script, environment={"F01_IMAGE": str(image), "F01_LETTER": drive,
                                     "F01_LABEL": label, "F01_BYTES": str(BUILD_SCRATCH)}, timeout=45)


def _verify_windows_storage(root: Path, job: int, kernel: object, process: int) -> None:
    import ctypes
    from ctypes import wintypes

    code = wintypes.DWORD()
    if (kernel.WaitForSingleObject(process, 240_000) != 0
            or not kernel.GetExitCodeProcess(process, ctypes.byref(code)) or code.value != 0
            or _windows_job_active_processes(job, kernel) != 0
            or (root / "capacity.bin").stat().st_size != WINDOWS_RESIDENT):
        detail = _read_windows_probe_log(root / "probe-startup.log") if code.value else ""
        raise SandboxError(f"Incomplete isolated storage check, exit={code.value} {detail}")


def _cancel_windows_build_probe(root: Path, job: int, kernel: object, process: int) -> int:
    deadline = time.monotonic() + 55
    while not (root / "ready").exists():
        if time.monotonic() >= deadline or kernel.WaitForSingleObject(process, 100) != 258:
            raise SandboxError("Windows build fixture not ready")
    if (root / "load.bin").stat().st_size != 16 * 1024**2:
        raise SandboxError("Windows fixture size mismatch")
    if not _wait_for_empty_windows_job(job, kernel) or kernel.WaitForSingleObject(process, 3000) != 0:
        raise SandboxError("Windows build cancellation not confirmed")
    with (root / "passes").open("rb") as report:
        return _load_rounds(report.read(7).decode("ascii"))


def run_windows(
    *,
    synthetic_smoke_capacity: bool = False,
    build_probe: bool = False,
    stream_probe: bool = False,
    candidate_source: Path | None = None,
    candidate_spec: WheelSpec | None = None,
    archive_size: int = 0,
    expanded_size: int = 0,
) -> dict[str, object]:
    import ctypes
    from ctypes import wintypes

    candidate_mode = candidate_source is not None
    if type(stream_probe) is not bool or (stream_probe and not build_probe):
        raise SandboxError("Dedicated stream requires a synthetic build profile")
    if type(build_probe) is not bool or (build_probe and (candidate_mode or synthetic_smoke_capacity)):
        raise SandboxError("Build probe requires an isolated synthetic profile")
    if type(synthetic_smoke_capacity) is not bool or (candidate_mode and synthetic_smoke_capacity):
        raise SandboxError("perfil sintético incompatível com candidato")
    if candidate_mode:
        from .f01_artifact_smoke import (
            MAX_ARCHIVE_BYTES, MAX_EXPANDED_BYTES, RDKIT_WHEELS, tree_digest,
        )

        if (candidate_spec != RDKIT_WHEELS["windows"] or not 0 < archive_size <= MAX_ARCHIVE_BYTES
                or not 0 < expanded_size <= MAX_EXPANDED_BYTES):
            raise SandboxError("especificação do candidato Windows não é a fixada")
    elif candidate_spec is not None or archive_size or expanded_size:
        raise SandboxError("prova sintética não aceita metadados de artefactos")
    if (os.name != "nt" or os.environ.get("GITHUB_ACTIONS") != "true"
            or os.environ.get("F01_RUNNER_ENVIRONMENT") != "github-hosted"):
        raise SandboxError("o perfil Windows só corre no runner GitHub Actions descartável")
    if candidate_mode:
        if (os.environ.get("GITHUB_EVENT_NAME") != "workflow_dispatch"
                or os.environ.get("GITHUB_ACTOR") != "croquete1"
                or os.environ.get("GITHUB_REPOSITORY") != "croquete1/BioLab-Workbench"
                or os.environ.get("GITHUB_REF") != "refs/heads/main"
                or not re.fullmatch(r"[0-9a-f]{40}", os.environ.get("GITHUB_SHA", ""))):
            raise SandboxError("smoke Windows exige dispatch do proprietário sobre main")
    elif os.environ.get("GITHUB_EVENT_NAME") not in {"pull_request", "push"}:
        raise SandboxError("evento GitHub não permitido para a prova sintética")

    expected_tree: tuple[str, int] | None = None
    if candidate_mode:
        if candidate_source is None:
            raise SandboxError("staging Windows sem origem")
        expected_tree = tree_digest(candidate_source)
        if expected_tree[1] != expanded_size:
            raise SandboxError("árvore de candidato diverge do tamanho do wheel")

    started = time.monotonic()
    appcontainer_profile_name = f"BioLabF01-{uuid.uuid4().hex}"
    temporary_path: Path
    root: Path
    candidate_dir: Path | None = None
    volume_root: Path
    drive_letter: str
    vhd_path: Path
    volume_total = disk_used = disk_free_after = 0
    result: dict[str, object] | None = None
    with tempfile.TemporaryDirectory(
        prefix="biolab-f01-", ignore_cleanup_errors=True,
    ) as temporary:
        parent = Path(temporary)
        temporary_path = parent
        drive_letter = _available_windows_drive_letter()
        volume_root = Path(f"{drive_letter}:\\")
        root = volume_root / "sandbox"
        vhd_path = parent / "workspace.vhdx"
        label = f"F01{uuid.uuid4().hex[:16]}"
        job = 0
        kernel = None
        process = thread = 0
        appcontainer_sid = 0
        appcontainer_profile_created = False
        vhd_attached = False
        volume_mounted = False
        volume_limit = (
            WINDOWS_SMOKE_VHD_LIMIT_BYTES
            if candidate_mode or synthetic_smoke_capacity else WINDOWS_VHD_LIMIT_BYTES
        )
        if build_probe and not stream_probe:
            volume_limit = BUILD_SCRATCH + WINDOWS_METADATA_RESERVE
        if shutil.disk_usage(parent).free < 2 * volume_limit:
            raise SandboxError("espaço insuficiente para distinguir a quota do limite do anfitrião")
        phase = "create-appcontainer-profile"
        try:
            appcontainer_sid = _create_windows_appcontainer_profile(appcontainer_profile_name)
            appcontainer_profile_created = True
            appcontainer_sid_text = _windows_sid_text(appcontainer_sid)
            phase = "create-vhdx"
            _diskpart(
                [
                    f'create vdisk file="{vhd_path}" maximum={volume_limit // (1024 * 1024)} type=expandable',
                ], parent,
            )
            vhd_attached = True
            phase = "format-and-mount-vhdx"
            _diskpart(
                [
                    f'select vdisk file="{vhd_path}"', "attach vdisk",
                    "create partition primary", f"format fs=ntfs quick label={label}",
                    f"assign letter={drive_letter}",
                ],
                parent,
            )
            volume_mounted = True
            phase = "verify-vhdx-identity"
            actual_label, file_system = _windows_volume_identity(volume_root)
            if (actual_label.casefold() != label.casefold()
                    or file_system.casefold() != "ntfs"):
                raise SandboxError("a letra atribuída não identifica o VHDX NTFS esperado")
            root.mkdir()
            phase = "verify-vhdx-capacity"
            volume_total, _ = _windows_volume_space(root)
            if not volume_limit * 3 // 4 <= volume_total <= volume_limit:
                raise SandboxError("capacidade do VHDX Windows diverge do teto fixado")
            if not candidate_mode and not build_probe:
                phase = "exercise-vhdx-quota"
                volume_total, disk_used, disk_free_after = _exercise_windows_disk_limit(root, volume_limit)
            outside_sentinel = parent / "outside-sentinel.txt"
            outside_sentinel.write_text("synthetic parent marker", encoding="ascii")
            if candidate_mode:
                if candidate_source is None:
                    raise SandboxError("staging Windows sem origem")
                candidate_dir = volume_root / "candidate"
                phase = "stage-verified-candidate"
                staged_bytes = _copy_verified_candidate_tree(
                    candidate_source, candidate_dir, expanded_size,
                )
                if staged_bytes != expanded_size:
                    raise SandboxError("tamanho do staging Windows diverge do wheel")
            phase = "configure-appcontainer-acls"
            _prepare_windows_appcontainer_access(
                volume_root, root, Path(sys.executable).parent,
                appcontainer_sid_text,
                read_only_sandbox=candidate_mode or stream_probe,
            )
            if candidate_mode:
                if candidate_dir is None:
                    raise SandboxError("candidato Windows não foi preparado")
                phase = "configure-candidate-read-only-acls"
                _prepare_windows_candidate_access(candidate_dir, appcontainer_sid_text)
                if expected_tree is None or tree_digest(candidate_dir) != expected_tree:
                    raise SandboxError("staging Windows diverge da árvore validada")
            if stream_probe:
                phase = "dedicated-stream"
                job, kernel, _ = _windows_job(build_probe=True)
                result = _windows_stream(root, parent, job, kernel, appcontainer_sid)
            else:
                if candidate_mode and candidate_dir is not None and candidate_spec is not None:
                    guard = (
                        candidate_dir / f"{candidate_spec.package}-{candidate_spec.version}.dist-info"
                        / "METADATA"
                    )
                else:
                    if not build_probe:
                        phase = "stage-synthetic-node"
                        _stage_synthetic_node(volume_root / "runtime", appcontainer_sid_text)
                    guard = root / "medium-integrity-guard.txt"
                    guard.write_text("protected", encoding="ascii")
                    phase = "set-and-verify-guard-integrity"
                    _set_windows_guard_security(guard, appcontainer_sid_text)
                phase = "create-job-object"
                job, kernel, cpu_limit_rate = _windows_job(build_probe=True) if build_probe else _windows_job()
                if build_probe:
                    phase = "configure-ntfs-quota"
                    _configure_build_quota(vhd_path, drive_letter, label)
                    volume_total, _ = _windows_volume_space(root)
                    phase = "verify-appcontainer-storage"
                    process, thread = _start_windows_probe(
                        root, guard, parent, job, kernel, appcontainer_sid, probe_kind="storage",
                    )
                    _verify_windows_storage(root, job, kernel, process)
                    if not kernel.CloseHandle(thread):
                        raise SandboxError("Storage thread cleanup failed")
                    thread = 0
                    if not kernel.CloseHandle(process):
                        raise SandboxError("Storage process cleanup failed")
                    process = 0
                phase = "start-appcontainer-probe"
                process, thread = _start_windows_probe(
                    root, guard, parent, job, kernel, appcontainer_sid,
                    probe_kind="build-cancel" if build_probe else ("rdkit" if candidate_mode else "synthetic"),
                    candidate_dir=candidate_dir,
                )
                if build_probe:
                    phase = "cancel-build-probe"
                    rounds = _cancel_windows_build_probe(root, job, kernel, process)
                    total, free = _windows_volume_space(root)
                    if total != volume_total or not 0 < free < total:
                        raise SandboxError("Invalid build volume")
                    result = {"job_limits_read_back": True, "cpu_rate": cpu_limit_rate,
                              "disk_capacity_verified": True, "volume_bytes": total,
                              "quota_verified_bytes": BUILD_SCRATCH, "overflow_rejected": True,
                              "available_bytes": free, "vhdx_max_bytes": volume_limit,
                              "resident_verified_bytes": WINDOWS_RESIDENT, "compiler": "cpython",
                              "load_seconds_min": 20, "passes": rounds,
                              "fixture_bytes": 16 * 1024**2, "cancellation_verified": True}
                else:
                    phase = "wait-for-probe"
                    probe_timeout_ms = 45_000 if candidate_mode else 15_000
                    if kernel.WaitForSingleObject(process, probe_timeout_ms) != 0:
                        kernel.TerminateJobObject(job, 1)
                        raise SandboxError(f"probe Windows excedeu {probe_timeout_ms // 1000} segundos")
                    phase = "collect-probe-exit-code"
                    exit_code = wintypes.DWORD()
                    if not kernel.GetExitCodeProcess(process, ctypes.byref(exit_code)):
                        raise ctypes.WinError(ctypes.get_last_error())
                    phase = "check-probe-descendants"
                    straggler_processes_terminated = _wait_for_empty_windows_job(job, kernel)
                    phase = "read-probe-metrics"
                    if candidate_mode:
                        log_path = root / "probe-startup.log"
                        try:
                            with log_path.open("rb") as log:
                                probe_output = log.read(WINDOWS_PROBE_LOG_MAX_BYTES + 1)
                        except OSError as error:
                            raise SandboxError("resultado do smoke Windows não foi escrito") from error
                        if len(probe_output) > WINDOWS_PROBE_LOG_MAX_BYTES:
                            raise SandboxError("saída do smoke Windows excedeu 4096 bytes")
                        from .f01_artifact_smoke import parse_marked_result

                        if candidate_dir is None or candidate_spec is None:
                            raise SandboxError("resultado Windows sem candidato validado")
                        metrics = parse_marked_result(probe_output, candidate_spec, expanded_size)
                        if {item.name for item in root.iterdir()} != {"probe-startup.log"}:
                            raise SandboxError("o processo criou ficheiros fora do output permitido")
                    else:
                        result_path = root / "result.json"
                        if not result_path.is_file():
                            probe_stage = _read_windows_probe_stage(root / "probe-stage.txt")
                            exit_status = f"0x{exit_code.value:08X}"
                            startup_log = _read_windows_probe_log(root / "probe-startup.log")
                            detail = f"; diagnóstico: {startup_log}" if startup_log else ""
                            raise SandboxError(
                                f"probe Windows terminou com código {exit_status} na fase "
                                f"{probe_stage}, sem métricas{detail}"
                            )
                        metrics = _read_windows_metrics(result_path)
                    if exit_code.value != 0:
                        raise SandboxError(
                            f"probe Windows terminou com código inesperado {exit_code.value}"
                        )
                    phase = "verify-volume-after-probe"
                    disk_total_after_probe, disk_free_after = _windows_volume_space(root)
                    if disk_total_after_probe != volume_total:
                        raise SandboxError("o probe saiu do volume VHDX limitado")
                    metrics["disk_limit_bytes"] = volume_limit
                    if candidate_mode:
                        if candidate_dir is None or expected_tree is None or tree_digest(candidate_dir) != expected_tree:
                            raise SandboxError("candidato Windows mudou durante o smoke test")
                        if disk_total_after_probe - disk_free_after > volume_limit:
                            raise SandboxError("uso do VHDX Windows excedeu o limite")
                        metrics["expanded_artifact_bytes"] = expanded_size
                        metrics["disk_free_after_probe_bytes"] = disk_free_after
                    else:
                        metrics["disk_capacity_probe_bytes"] = disk_used
                        metrics["disk_free_after_probe_bytes"] = disk_free_after
                    metrics["cpu_limit_rate_permyriad"] = cpu_limit_rate
                    metrics["cpu_limit_percent_system"] = cpu_limit_rate / 100
                    metrics["active_processes_after_probe"] = 0
                    metrics["straggler_processes_terminated"] = straggler_processes_terminated
                    metrics["vram_status"] = "not_available_on_github_hosted_runner"
                    if not candidate_mode:
                        metrics["synthetic_expected_failures"] = 8
                    result = {
                        "os": "windows",
                        "runner_ephemeral": True,
                        "network_isolation": "appcontainer_without_network_capabilities",
                        "filesystem_isolation": "appcontainer_with_explicit_vhdx_access",
                        "process_limit": PROCESS_LIMIT,
                        "memory_limit_bytes": MEMORY_LIMIT_BYTES,
                        "metrics": metrics,
                        "elapsed_ms": int((time.monotonic() - started) * 1000),
                        "artifacts_persist": False,
                    }
                    if candidate_mode and candidate_spec is not None:
                        result.update({
                            "artifact_sha256": candidate_spec.sha256,
                            "artifact_bytes": archive_size,
                            "expanded_artifact_bytes": expanded_size,
                            "runtime_version": sys.version.split()[0],
                            "runner_image_os": os.environ.get("ImageOS", "unknown"),
                            "runner_image_version": os.environ.get("ImageVersion", "unknown"),
                        })
        except (OSError, ValueError, SandboxError, subprocess.TimeoutExpired) as error:
            raise SandboxError(f"fase Windows {phase}: {error}") from error
        finally:
            cleanup_errors: list[str] = []
            if job and kernel is not None:
                try:
                    _wait_for_empty_windows_job(job, kernel)
                except (OSError, SandboxError) as error:
                    cleanup_errors.append(f"processos do Job Object: {error}")
            try:
                for handle_name, handle in (
                    ("thread", thread), ("processo", process), ("Job Object", job),
                ):
                    if handle and kernel is not None and not kernel.CloseHandle(handle):
                        cleanup_errors.append(handle_name)
            finally:
                try:
                    _cleanup_windows_vhdx(
                        volume_root,
                        drive_letter,
                        vhd_path,
                        parent,
                        volume_mounted=volume_mounted,
                        vhd_attached=vhd_attached,
                        expected_volume_label=label,
                        expected_volume_total=volume_total,
                    )
                finally:
                    if appcontainer_sid:
                        _free_windows_appcontainer_sid(appcontainer_sid)
                    if appcontainer_profile_created:
                        try:
                            _delete_windows_appcontainer_profile(appcontainer_profile_name)
                        except SandboxError as error:
                            cleanup_errors.append(f"perfil AppContainer: {error}")
            if cleanup_errors:
                raise SandboxError(
                    "não foi possível fechar handles Windows: " + ", ".join(cleanup_errors)
                )
    if result is None:
        raise SandboxError("prova Windows não produziu resultado")
    if temporary_path.exists() or root.exists():
        raise SandboxError("artefactos temporários Windows persistiram")
    return result


def run_windows_candidate(
    candidate_source: Path,
    spec: WheelSpec,
    archive_size: int,
    expanded_size: int,
) -> dict[str, object]:
    return run_windows(
        candidate_source=candidate_source,
        candidate_spec=spec,
        archive_size=archive_size,
        expanded_size=expanded_size,
    )


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("platform", choices=("linux", "windows"))
    args = parser.parse_args(argv)
    try:
        result = run_linux() if args.platform == "linux" else run_windows()
        if args.platform == "windows":
            # Só criar o segundo volume após confirmar a limpeza integral do primeiro.
            result["synthetic_smoke_capacity"] = run_windows(synthetic_smoke_capacity=True)
    except (OSError, ValueError, SandboxError, subprocess.TimeoutExpired, json.JSONDecodeError) as error:
        print(f"F01_SANDBOX=FAIL: {error}", file=sys.stderr)
        return 1
    print("F01_SANDBOX=PASS " + json.dumps(result, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
