"""Compare Windows platform observations offline without opening paths from input."""

import argparse
import hashlib
import io
import json
import sys
from typing import BinaryIO
import zipfile

from scripts.cli_exit import exit_cli, report_error, write_inventory_json
from scripts.f01_build_plan import digest_stream, fingerprint, frame_length, llvm_reference, unique_fields
from scripts.f01_toolchain import check_member_header, compare_members

CATALOG_BYTES = 17_954_732
CATALOG_SHA256 = "f0a50ea157222c29abd5ea6ff01bfc3c33b04e011c5e45ee2ca38ef0778e5643"
# The catalog size fields differ from the hashed VSIX downloads.
VSIX_BYTES = {
    "fb0eb9097fcac86ae264917fa543aecb6ab88c6656f29d912de56bfde802c541": 26_606_933,
    "852382a9aa73502b7849c1bcadfb603ba7175c4e8b60e6aba03c7de711d4ece5": 2_116_223,
    "f01f701a7bcd9587a340898c851424f6a52bb913a70c185ff0d5bf0288c5831a": 50_776_097,
    "f4ad3cee4ef18e9f36382399261de27be6910ab3467178d7e687377ec841306d": 26_607_271,
}
PACKAGES = {
    "Microsoft.VC.14.44.17.14.CRT.Headers.base": ("14.44.35220", 1),
    "Microsoft.VC.14.44.17.14.CRT.x64.Desktop.base": ("14.44.35226", 1),
    "Microsoft.VC.14.44.17.14.Tools.HostX64.TargetX64.base": ("14.44.35229", 1),
    "Win11SDK_10.0.26100": ("10.0.26100.15", 229),
}


# Separate candidate distribution, never a supplement to a VS catalog.
NUGET_SDK = {
    "Microsoft.Windows.SDK.CPP.10.0.26100.9457.nupkg": (
        160_635_998, "1c8b332abba402808880ddba4d70e663f834ded44cf4771a2c191e9485e7cdcd"),
    "Microsoft.Windows.SDK.CPP.x64.10.0.26100.9457.nupkg": (
        52_996_057, "52bd17c63d3b6d268f385c358f34d0eb595b9c1deb3273855abd2ec5c095d132"),
}

ALTERNATIVE_BYTES = 17_957_851
ALTERNATIVE_SHA256 = "bd78f6c7cb9edc1e9247ef071a42c47fb0a5fe5c5636a118744c8388d801dae1"
ALTERNATIVE_PACKAGES = {
    **PACKAGES,
    "Microsoft.VC.14.44.17.14.Tools.HostX64.TargetX64.base": ("14.44.35230", 1),
    "Win11SDK_10.0.26100": ("10.0.26100.18", 224),
}


CHANNEL_BYTES = 91_703
CHANNEL_SHA256 = "14ccdd4929aa08b2a381f35cb19b2fd65242db2fa2a7dd387c595b817a7ed99b"


SDK_PREFIXES = (
    "c/Include/10.0.26100.0/um/", "c/Include/10.0.26100.0/shared/",
    "c/Include/10.0.26100.0/ucrt/", "c/um/x64/", "c/ucrt/x64/",
)
SDK_TOOLS = {"c/bin/10.0.26100.0/x64/" + tool
             for tool in ("mt.exe", "mt.exe.config", "rc.exe", "rcdll.dll")}
SDK_SELECTION = "b8c2859d1181563e21df1343b7a45f6f950d1b415f1fd91cc4ba916d42e3496f"
SDK_TOTAL = 345_134_816
SDK_MAX_MEMBER = 44_217_734


def pinned_archive(stream: BinaryIO, package: str, size: int, digest: str) -> zipfile.ZipFile:
    check_member_header(stream, package, size)
    raw = stream.read(size)
    if len(raw) != size or hashlib.sha256(raw).hexdigest() != digest:
        raise ValueError
    return zipfile.ZipFile(io.BytesIO(raw))


MSVC_PACKAGES = {
    "Microsoft.VC.14.44.17.14.CRT.Headers.base.vsix": (
        2_116_223, "852382a9aa73502b7849c1bcadfb603ba7175c4e8b60e6aba03c7de711d4ece5", "include/"),
    "Microsoft.VC.14.44.17.14.CRT.Redist.X64.base.vsix": (
        3_224_191, "4aaf54db0bfc9435f7c3660e1a00237a4b556042bfeea64bde44c2e0194e6ee5", "runtime"),
    "Microsoft.VC.14.44.17.14.CRT.x64.Store.base.vsix": (
        27_596_908, "9135b03c0df53c7a0aa9bef7230a1c2ff4263a0ee7baa7e419d034f484f6bb56", "lib/x64/"),
    "Microsoft.VC.14.44.17.14.Tools.HostX64.TargetX64.base.vsix": (
        26_607_271, "f4ad3cee4ef18e9f36382399261de27be6910ab3467178d7e687377ec841306d", "bin/Hostx64/x64/"),
}
MSVC_ROOT = "Contents/VC/Tools/MSVC/14.44.35207/"
CRT_ROOT = "Contents/VC/Redist/MSVC/14.44.35112/x64/Microsoft.VC143.CRT/"
CRT_TOTAL = 1_845_512
CRT_SELECTION = "4f75f43a273a1b8e1f899d15a5b9996c830a39d8990c6677408d31dc148433c8"


def msvc_inventory(stream: BinaryIO) -> dict[str, object]:
    sample = llvm_reference("windows-x64")["sdk_observation"]
    expected = {MSVC_ROOT + k[5:]: v for k, v in sample.items() if k.startswith("msvc/")}
    runtime: dict[str, object] = {}
    seen = set()
    total = 0
    for package, (size, digest, role) in sorted(MSVC_PACKAGES.items()):
        with pinned_archive(stream, package, size, digest) as archive:
            for entry in archive.infolist():
                name = entry.filename
                if role == "runtime":
                    if not name.startswith(CRT_ROOT):
                        continue
                    if not name.endswith(".dll") or total + entry.file_size > CRT_TOTAL:
                        raise ValueError
                elif name not in expected or not name.startswith(MSVC_ROOT + role):
                    continue
                elif entry.file_size != expected[name]["bytes"]:
                    raise ValueError
                if name.casefold() in seen:
                    raise ValueError
                seen.add(name.casefold())
                with archive.open(entry) as member:
                    sha, length = digest_stream(member, entry.file_size)
                if length != entry.file_size:
                    raise ValueError
                if role == "runtime":
                    runtime[name] = (length, sha)
                    total += length
                elif sha != expected[name]["sha256"]:
                    raise ValueError
    if (stream.read(1) or len(expected) != 7 or len(seen) != 17 or len(runtime) != 10
            or total != CRT_TOTAL or fingerprint(runtime) != CRT_SELECTION):
        raise ValueError
    return {"sample_matches": len(expected), "runtime_dlls": len(runtime),
            "runtime_bytes": total, "runtime_sha256": CRT_SELECTION, "compatibility_verified": False}


def sdk_inventory(stream: BinaryIO) -> dict[str, object]:
    rows: dict[str, object] = {}
    seen = set()
    total = 0
    for package, (size, digest) in sorted(NUGET_SDK.items()):
        # Only parse pinned packages. Never extract paths or load their binaries.
        with pinned_archive(stream, package, size, digest) as archive:
            for entry in archive.infolist():
                name = entry.filename
                if not name.startswith(SDK_PREFIXES) and name not in SDK_TOOLS:
                    continue
                if (name.casefold() in seen or not 0 < entry.file_size <= SDK_MAX_MEMBER
                        or total + entry.file_size > SDK_TOTAL):
                    raise ValueError
                seen.add(name.casefold())
                with archive.open(entry) as member:
                    sha, length = digest_stream(member, entry.file_size)
                if length != entry.file_size:
                    raise ValueError
                rows[name] = (length, sha)
                total += length
    if stream.read(1) or total != SDK_TOTAL or fingerprint(rows) != SDK_SELECTION:
        raise ValueError
    return {"members": len(rows), "selected_bytes": total, "selection_sha256": SDK_SELECTION,
            "compatibility_verified": False}


def channel_report(stream: BinaryIO) -> dict[str, object]:
    """Compare the pinned VS 17.14.38010.16 channel and observed catalog offline."""
    raw = stream.read(CHANNEL_BYTES)
    if len(raw) != CHANNEL_BYTES or hashlib.sha256(raw).hexdigest() != CHANNEL_SHA256:
        raise ValueError
    doc = json.loads(raw, object_pairs_hook=unique_fields)
    item, = (entry for entry in doc["channelItems"]
             if entry["id"] == "Microsoft.VisualStudio.Manifests.VisualStudio")
    payload, = item["payloads"]
    if (item["version"] != "17.14.38010.16" or item["type"] != "Manifest"
            or payload["fileName"] != "VisualStudio.vsman"):
        raise ValueError
    members = catalog(stream, alternative=True)
    return {
        "channel_sha256": CHANNEL_SHA256, "version": item["version"],
        "declared_bytes": payload["size"], "observed_bytes": ALTERNATIVE_BYTES,
        "declared_sha256": payload["sha256"], "observed_sha256": ALTERNATIVE_SHA256,
        "size_matches": payload["size"] == ALTERNATIVE_BYTES,
        "sha256_matches": payload["sha256"] == ALTERNATIVE_SHA256,
        "members": len(members),
    }


def catalog(stream: BinaryIO, *, framed: bool = False,
            alternative: bool = False) -> dict[str, tuple[int, str]]:
    length = ALTERNATIVE_BYTES if alternative else CATALOG_BYTES
    expected = ALTERNATIVE_SHA256 if alternative else CATALOG_SHA256
    packages = ALTERNATIVE_PACKAGES if alternative else PACKAGES
    raw = stream.read(length if framed else length + 1)
    if len(raw) != length or hashlib.sha256(raw).hexdigest() != expected:
        raise ValueError
    doc = json.loads(raw, object_pairs_hook=unique_fields)
    result = {}
    seen = set()
    for package in doc["packages"]:
        name = package["id"]
        if name not in packages:
            continue
        if name in seen or (package["version"], len(package["payloads"])) != packages[name]:
            raise ValueError
        seen.add(name)
        for payload in package["payloads"]:
            label = name + "/" + payload["fileName"].replace("\\", "/")
            if label in result:
                raise ValueError
            digest = payload["sha256"].lower()
            result[label] = (VSIX_BYTES.get(digest, payload["size"]), digest)
    if seen != packages.keys():
        raise ValueError
    return result


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("mode", choices=("channel", "catalog", "packages", "sample", "nuget-sdk",
                                         "nuget-inventory", "msvc-inventory"))
    parser.add_argument("--alternative", action="store_true", help="VS 17.14.38010.16 only")
    args = parser.parse_args()
    if args.alternative and args.mode not in ("catalog", "packages"):
        raise ValueError
    stream = sys.stdin.buffer
    result: dict[str, object] = {
        "mode": args.mode, "execution_authorized": False, "signature_verified": False,
        "provenance_verified": False, "rights_verified": False, "isolation_verified": False,
    }
    if args.mode == "msvc-inventory":
        result.update(msvc_inventory(stream))
        return write_inventory_json(result)
    if args.mode == "nuget-inventory":
        result.update(sdk_inventory(stream))
        return write_inventory_json(result)
    if args.mode == "channel":
        result.update(channel_report(stream))
        status = write_inventory_json(result)
        if status:
            return status
        return 0 if result["size_matches"] and result["sha256_matches"] else 1
    if args.mode == "nuget-sdk":
        members = NUGET_SDK
    elif args.mode == "sample":
        sample = llvm_reference("windows-x64")["sdk_observation"]
        members = {k: (v["bytes"], v["sha256"]) for k, v in sample.items()}
    else:
        length = ALTERNATIVE_BYTES if args.alternative else CATALOG_BYTES
        result["catalog_sha256"] = ALTERNATIVE_SHA256 if args.alternative else CATALOG_SHA256
        if args.mode == "packages" and frame_length(stream, length) != length:
            raise ValueError
        members = catalog(stream, framed=args.mode == "packages", alternative=args.alternative)
    if args.mode == "catalog":
        result["expected_payloads"] = members
    else:
        result["compared_bytes"] = compare_members(stream, members)
    result["members"] = len(members)
    return write_inventory_json(result)


if __name__ == "__main__":
    try:
        exit_cli(main())
    except (ValueError, OSError, zipfile.BadZipFile):
        exit_cli(report_error("Observação de plataforma divergente ou indisponível.", 1))
