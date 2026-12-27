"""Compare Windows platform observations offline without opening paths from input."""

import argparse
import hashlib
import io
import json
from pathlib import Path
import sys
from typing import BinaryIO
import zipfile

from scripts.cli_exit import exit_cli, report_error, write_inventory_json
from scripts.f01_build_plan import digest_stream, fingerprint, frame_length, llvm_reference, read_small, unique_fields
from scripts.f01_toolchain import check_member_header, compare_members

CATALOG_BYTES = 17_954_732
CATALOG_SHA256 = "f0a50ea157222c29abd5ea6ff01bfc3c33b04e011c5e45ee2ca38ef0778e5643"
TOOLS_ID = "Microsoft.VC.14.44.17.14.Tools.HostX64.TargetX64.base"
ALTERNATIVE_TOOLS_SHA = "fb0eb9097fcac86ae264917fa543aecb6ab88c6656f29d912de56bfde802c541"
# The catalog size fields differ from the hashed VSIX downloads.
VSIX_BYTES = {
    ALTERNATIVE_TOOLS_SHA: 26_606_933,
    "852382a9aa73502b7849c1bcadfb603ba7175c4e8b60e6aba03c7de711d4ece5": 2_116_223,
    "f01f701a7bcd9587a340898c851424f6a52bb913a70c185ff0d5bf0288c5831a": 50_776_097,
    "f4ad3cee4ef18e9f36382399261de27be6910ab3467178d7e687377ec841306d": 26_607_271,
}
PACKAGES = {
    "Microsoft.VC.14.44.17.14.CRT.Headers.base": ("14.44.35220", 1),
    "Microsoft.VC.14.44.17.14.CRT.x64.Desktop.base": ("14.44.35226", 1),
    TOOLS_ID: ("14.44.35229", 1),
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
    TOOLS_ID: ("14.44.35230", 1),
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
    TOOLS_ID + ".vsix": (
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


def compare_vsix(stream: BinaryIO, packages: list[dict]) -> dict[str, dict[str, object]]:
    # Keep the older Tools package in msvc-inventory. The channel uses a different build.
    pins = {name: (size, sha) for name, (size, sha, _) in MSVC_PACKAGES.items()}
    pins[TOOLS_ID + ".vsix"] = (VSIX_BYTES[ALTERNATIVE_TOOLS_SHA], ALTERNATIVE_TOOLS_SHA)
    report = {}
    for name, (size, sha) in sorted(pins.items()):
        package, = (row for row in packages if row["id"] == name.removesuffix(".vsix"))
        declared, = package["payloads"]
        if package["type"] != "Vsix" or declared["fileName"] != name:
            raise ValueError
        check_member_header(stream, name, size)
        digest, length = digest_stream(stream, size, framed=True)
        if (length, digest) != (size, sha):
            raise ValueError
        report[name] = {
            "version": package["version"], "declared_bytes": declared["size"],
            "observed_bytes": length, "size_matches": length == declared["size"],
            "declared_sha256": declared["sha256"], "observed_sha256": digest,
            "sha256_matches": digest == declared["sha256"],
        }
    if stream.read(1):
        raise ValueError
    return report


def read_channel(stream: BinaryIO) -> tuple[dict, dict, dict]:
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
    return doc, item, payload


def declared_catalog(stream: BinaryIO) -> dict[str, object]:
    """Test a fresh download against the signed declaration without parsing unknown bytes."""
    _, item, payload = read_channel(stream)
    digest, length = digest_stream(stream, payload["size"])
    if length != payload["size"] or digest != payload["sha256"]:
        raise ValueError
    return {"channel_sha256": CHANNEL_SHA256, "version": item["version"],
            "catalog_sha256": digest, "catalog_bytes": length, "declaration_matches": True}


def channel_report(stream: BinaryIO, *, with_msvc: bool = False) -> dict[str, object]:
    """Compare the pinned VS 17.14.38010.16 channel and observed catalog offline."""
    doc, item, payload = read_channel(stream)
    manifest = read_catalog(stream, framed=with_msvc, alternative=True)
    members = catalog_members(manifest, ALTERNATIVE_PACKAGES)
    result: dict[str, object] = {
        "channel_sha256": CHANNEL_SHA256, "version": item["version"],
        "declared_bytes": payload["size"], "observed_bytes": ALTERNATIVE_BYTES,
        "declared_sha256": payload["sha256"], "observed_sha256": ALTERNATIVE_SHA256,
        "size_matches": payload["size"] == ALTERNATIVE_BYTES,
        "sha256_matches": payload["sha256"] == ALTERNATIVE_SHA256,
        "members": len(members),
    }
    if with_msvc:
        info = manifest["info"]
        matches = (info["buildVersion"] == doc["info"]["buildVersion"] == item["version"]
                   and info["productDisplayVersion"] == doc["info"]["productDisplayVersion"])
        vsix = compare_vsix(stream, manifest["packages"])
        result.update(build_matches=matches, vsix=vsix,
                      vsix_matches=all(v["size_matches"] and v["sha256_matches"] for v in vsix.values()))
    return result


def read_catalog(stream: BinaryIO, *, framed: bool, alternative: bool) -> dict:
    length = ALTERNATIVE_BYTES if alternative else CATALOG_BYTES
    expected = ALTERNATIVE_SHA256 if alternative else CATALOG_SHA256
    raw = stream.read(length if framed else length + 1)
    if len(raw) != length or hashlib.sha256(raw).hexdigest() != expected:
        raise ValueError
    return json.loads(raw, object_pairs_hook=unique_fields)


def catalog(stream: BinaryIO, *, framed: bool = False,
            alternative: bool = False) -> dict[str, tuple[int, str]]:
    doc = read_catalog(stream, framed=framed, alternative=alternative)
    return catalog_members(doc, ALTERNATIVE_PACKAGES if alternative else PACKAGES)


def catalog_members(doc: dict, packages: dict[str, tuple[str, int]]) -> dict[str, tuple[int, str]]:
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


CLANG64_SHA256 = "02ae5927263dad44708750321c2933297e18eaaf5d94e5d0d44d04345b17a855"
CLANG64_MEMBERS_SHA256 = "d499157d1920b53c3f3ae9c43b6cff123e1886a11a1c69e7bf2444d826a109be"
CLANG64_SIGNER = "5F944B027F7FE2091985AA2EFA11531AA0AA7F57"


def check_clang64_dependencies(rows: dict) -> None:
    # Only the exact dependency syntax and single virtual provider in this snapshot.
    if rows.get("libc++-runtime", {}).get("provides") != ["cc-libs"]:
        raise ValueError
    pending = ["clang", "llvm", "llvm-openmp"]
    seen = set()
    while pending:
        name = pending.pop()
        if name in seen:
            continue
        if name not in rows or rows[name]["signer"] != CLANG64_SIGNER:
            raise ValueError
        seen.add(name)
        for constraint in rows[name]["depends"]:
            dep, sep, version = constraint.partition("=")
            if dep == "cc-libs":
                dep = "libc++-runtime"
            if dep not in rows:
                raise ValueError
            actual = rows[dep]["version"]
            if sep and version not in (actual, actual.rsplit("-", 1)[0]):
                raise ValueError
            pending.append(dep)
    if seen != rows.keys():
        raise ValueError


def pinned_document(stream: BinaryIO, expected: str) -> dict:
    raw = read_small(stream).replace(b"\r\n", b"\n")
    if hashlib.sha256(raw).hexdigest() != expected:
        raise ValueError
    return json.loads(raw, object_pairs_hook=unique_fields)


def check_clang64_members(doc: dict, packages: set[str]) -> None:
    binaries = {}
    notices = set()
    for path, row in doc["members"].items():
        if row["package"] not in packages:
            raise ValueError
        if path.startswith("clang64/share/licenses/"):
            notices.add(row["package"])
        if path.startswith("clang64/bin/"):
            name = path.removeprefix("clang64/bin/").casefold()
            if name in binaries or "/" in name or not row.get("imports"):
                raise ValueError
            binaries[name] = row["imports"]
    external = set(doc["external"])
    if notices != packages or external.intersection(binaries):
        raise ValueError
    pending = list(doc["roots"])
    visited = set()
    required = set()
    while pending:
        name = pending.pop()
        if name in visited:
            continue
        if name not in binaries:
            raise ValueError
        visited.add(name)
        for dependency in binaries[name]:
            if dependency in binaries:
                pending.append(dependency)
            else:
                required.add(dependency)
    if visited != binaries.keys() or required != external:
        raise ValueError


def clang64_reference(stream: BinaryIO, selection: BinaryIO | None = None) -> dict[str, tuple[int, str]]:
    doc = pinned_document(stream, CLANG64_SHA256)
    check_clang64_dependencies(doc["packages"])
    if selection is not None:
        inventory = pinned_document(selection, CLANG64_MEMBERS_SHA256)
        check_clang64_members(inventory, set(doc["packages"]))
        return {name: (row["bytes"], row["sha256"]) for name, row in inventory["members"].items()}
    members = {name: (doc[key][0], doc[key][1]) for name, key in (
        ("clang64.db", "index"), ("clang64.db.sig", "signature"), ("msys2.gpg", "keyring"),
        ("msys2-trusted", "msys2-trusted"), ("msys2-revoked", "msys2-revoked"))}
    for row in doc["packages"].values():
        name = row["file"]
        if name in members:
            raise ValueError
        members[name] = (row["bytes"], row["sha256"])
        members[name + ".sig"] = (row["signature_bytes"], row["signature_sha256"])
    return members


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("mode", choices=("channel", "channel-msvc", "channel-declared",
                                         "catalog", "packages", "sample", "nuget-sdk",
                                         "nuget-inventory", "msvc-inventory", "clang64", "clang64-members"))
    parser.add_argument("--alternative", action="store_true", help="VS 17.14.38010.16 only")
    args = parser.parse_args()
    if args.alternative and args.mode not in ("catalog", "packages"):
        raise ValueError
    stream = sys.stdin.buffer
    result: dict[str, object] = {
        "mode": args.mode, "execution_authorized": False, "signature_verified": False,
        "provenance_verified": False, "rights_verified": False, "isolation_verified": False,
    }
    if args.mode in ("clang64", "clang64-members"):
        path = Path(__file__).resolve().parents[1] / "docs" / "f01" / "data" / "f01-clang64.json"
        with path.open("rb") as source:
            if args.mode == "clang64-members":
                with path.with_name("f01-clang64-members.json").open("rb") as selection:
                    records = clang64_reference(source, selection)
                result.update(host_resolution_verified=False, package_origin_verified=False)
            else:
                records = clang64_reference(source)
        result.update(compared_bytes=compare_members(stream, records), members=len(records),
                      compatibility_verified=False, attestation_verified=False)
        return write_inventory_json(result)
    if args.mode == "channel-declared":
        result.update(declared_catalog(stream))
        return write_inventory_json(result)
    if args.mode == "msvc-inventory":
        result.update(msvc_inventory(stream))
        return write_inventory_json(result)
    if args.mode == "nuget-inventory":
        result.update(sdk_inventory(stream))
        return write_inventory_json(result)
    if args.mode in ("channel", "channel-msvc"):
        extended = args.mode == "channel-msvc"
        result.update(channel_report(stream, with_msvc=extended))
        status = write_inventory_json(result)
        if status:
            return status
        checks = ["size_matches", "sha256_matches"]
        if extended:
            checks.extend(("build_matches", "vsix_matches"))
        return 0 if all(result[key] is True for key in checks) else 1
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
