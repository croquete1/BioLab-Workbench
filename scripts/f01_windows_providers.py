"""Observe only the pinned CLANG64 system imports in an AMD64 Windows process."""

import ctypes
from pathlib import Path
import sys
import sysconfig

from scripts.cli_exit import exit_cli, report_error, write_inventory_json
from scripts.f01_build_plan import digest_stream, fingerprint
from scripts.f01_platform import CLANG64_MEMBERS_SHA256, pinned_document
from scripts.graphics_inventory import windows_system_directory

SYSTEM32_ONLY = 0x00000800  # LOAD_LIBRARY_SEARCH_SYSTEM32
MAX_PROVIDER_BYTES = 64 * 1024 * 1024
SYMBOLS_SHA256 = "afc1918b36fe305272fee153c64e6fa516a0eb97da4d4e6a89a0d621fc694a66"
DIRECT = frozenset(("advapi32.dll", "bcrypt.dll", "kernel32.dll", "ntdll.dll",
                    "ole32.dll", "shell32.dll", "version.dll", "ws2_32.dll"))
SYNCH = "api-ms-win-core-synch-l1-2-0.dll"
CRT = frozenset(f"api-ms-win-crt-{part}-l1-1-0.dll" for part in (
    "convert", "environment", "filesystem", "heap", "locale", "math", "multibyte",
    "private", "runtime", "stdio", "string", "time", "utility"))


def expected_providers(names: list[str]) -> dict[str, str]:
    expected = {name: name for name in DIRECT}
    expected.update(dict.fromkeys(CRT, "ucrtbase.dll"))
    expected[SYNCH] = "kernelbase.dll"
    if names != sorted(expected):
        raise ValueError
    return expected


def system_module_path(name: str, symbols: list[str]) -> Path:
    if name not in DIRECT and name not in CRT and name != SYNCH:
        raise ValueError
    kernel = ctypes.WinDLL("kernel32.dll", winmode=SYSTEM32_ONLY)
    load = kernel.LoadLibraryExW
    load.argtypes = [ctypes.c_wchar_p, ctypes.c_void_p, ctypes.c_uint32]
    load.restype = ctypes.c_void_p
    query = kernel.GetModuleFileNameW
    query.argtypes = [ctypes.c_void_p, ctypes.c_wchar_p, ctypes.c_uint32]
    query.restype = ctypes.c_uint32
    lookup = kernel.GetProcAddress
    lookup.argtypes = [ctypes.c_void_p, ctypes.c_char_p]
    lookup.restype = ctypes.c_void_p
    release = kernel.FreeLibrary
    release.argtypes = [ctypes.c_void_p]
    release.restype = ctypes.c_int
    handle = load(name, None, SYSTEM32_ONLY)
    if not handle:
        raise OSError
    try:
        buffer = ctypes.create_unicode_buffer(32768)
        length = query(handle, buffer, len(buffer))
        if not 0 < length < len(buffer):
            raise OSError
        # Check export availability only. Never invoke or publish the addresses.
        for symbol in symbols:
            if not lookup(handle, symbol.encode("ascii")):
                raise OSError
        return Path(buffer.value)
    finally:
        if not release(handle):
            raise OSError


def observe(names: list[str], directory: Path, symbols: dict[str, list[str]]) -> dict[str, object]:
    providers = expected_providers(names)
    if symbols.keys() != providers.keys() or any(
            not group or group != sorted(set(group)) or any(not s or "\0" in s for s in group)
            for group in symbols.values()):
        raise ValueError
    root = directory.resolve(strict=True)
    files = {}
    for name, provider in providers.items():
        path = system_module_path(name, symbols[name]).resolve(strict=True)
        if path.parent != root or path.name.casefold() != provider:
            raise ValueError
        if provider not in files:
            with path.open("rb") as stream:
                digest, size = digest_stream(stream, MAX_PROVIDER_BYTES)
            files[provider] = {"sha256": digest, "bytes": size}
    return {"providers": providers, "files": files, "files_sha256": fingerprint(files),
            "symbol_pairs": sum(map(len, symbols.values()))}


def pinned_inputs() -> tuple[list[str], dict[str, list[str]]]:
    index = Path(__file__).resolve().parents[1] / "docs" / "f01" / "data" / "f01-clang64-members.json"
    with index.open("rb") as stream:
        names = pinned_document(stream, CLANG64_MEMBERS_SHA256)["external"]
    with index.with_name("f01-windows-symbols.json").open("rb") as stream:
        symbols = pinned_document(stream, SYMBOLS_SHA256)
    return names, symbols


def main() -> int:
    if len(sys.argv) != 1 or sys.platform != "win32" or sysconfig.get_platform() != "win-amd64":
        raise ValueError
    names, symbols = pinned_inputs()
    result = observe(names, windows_system_directory(), symbols)
    result.update(windows_build=sys.getwindowsversion().build, inventory_sha256=CLANG64_MEMBERS_SHA256,
                  symbols_sha256=SYMBOLS_SHA256,
                  execution_authorized=False, isolation_verified=False, compatibility_verified=False,
                  signature_verified=False, image_approved=False)
    return write_inventory_json(result)


if __name__ == "__main__":
    try:
        exit_cli(main())
    except (OSError, ValueError, RuntimeError):
        exit_cli(report_error("Fornecedores Windows indisponíveis ou divergentes.", 1))
