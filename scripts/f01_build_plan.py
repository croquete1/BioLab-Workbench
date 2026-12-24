"""Prepare immutable F01 inputs. Never execute, sign or authorize a build."""

from __future__ import annotations

import argparse
from dataclasses import asdict, dataclass
import difflib
import hashlib
import json
from pathlib import Path
import re
import sys
from typing import BinaryIO

from scripts.f01_pins import (
    INDEX_SHA256, LLVM_SHA256, NOTICES_SHA256, RDKIT_ARCHIVES, TOOLCHAIN_SHA256, VIEWER_DERIVED,
    VIEWER_DIGESTS, VIEWER_ORIGINALS, VIEWER_SET_SHA256, staging_pins,
)
from scripts.cli_exit import exit_cli, report_error, write_inventory_json, write_output

BOUNDARY_SHA256 = "2fdb62964b1c2081359b28befc63438e25e60d26c944c53978f9cbd3667ee3b1"
EMBEDDED_SHA256 = "f234031fc93e7c2155646382882fbb1e21f20e7271f51e5f2021975317903a60"
MAX_INPUT = 2 * 1024 * 1024
MAX_ARTIFACT = 512 * 1024 * 1024
MAX_TOOL = 1_201_033_408  # Largest pinned tool is the Linux LLVM archive.
SYSTEMS = ("linux-x64", "windows-x64")
VIEWER_SCRIPT = "scripts/build.mjs"
PATCHED_SHA256 = "8aa1f77b9f9309c0cc67aa0114de06f5e8ffc45cc9b0959cdf188dee99d234cd"


@dataclass(frozen=True)
class Source:
    repository: str
    commit: str
    tree: str
    inventory_sha256: str
    epoch: int
    files: dict[str, str]


SOURCES = {
    "rdkit": Source(
        "rdkit/rdkit", "2b54009e0b381fa12447402412dd0701d16f8138",
        "d398ffdf984a24ac9cb2aee1640401487014cfb8",
        "271c3da2b0d23060088a3905351077d7b19ee323a6a38b556f262024c9c180c1",
        1795704514, {
            "CMakeLists.txt": "e2694f818adf87319dc319361904867c5c89b8f09f35e4ddaeb6fb857962eb35",
            "license.txt": "daeb8d194502cbcf34c05c39541a0d02be65bc9bada5b891c1974cd24e9fca30",
            "External/CMakeLists.txt": "9c8a13a02c0652924652d944c6c11fb3d62a26c2d6650c1ff7eb08febf34e028",
            "External/RingFamilies/CMakeLists.txt": "28ec4bdaf5d19f115bda08cc4836e23af229b9017ded928e307ab1edacd5eaa0",
            "External/pubchem_shape/CMakeLists.txt": "b88d7bb915e09fda5201c47ba9c61c4b1fde9c9a218928f54ae40e29fc041f0e",
            "Code/GraphMol/MolDraw2D/CMakeLists.txt": "0fd28bd2f2a8caf0e2bbaca87496192caeee72d3b7e9f7d2ddc56da6e034e12c",
            "Code/RDGeneral/CMakeLists.txt": "113ee049e6537e5b9c20264373f7a8624db0cbc4d09b5e4d03854eb5cf84c212",
            "External/Eigen/CMakeLists.txt": "73ff36eaf3eb465686d036e40fe4fa36baed537bc9e72efb1f9d0655b80bfa81",
            "Code/cmake/Modules/RDKitUtils.cmake": "6b7485dee598bd08b023a047c9faf5b397a63a038a242c4540cca756cbc94d05",
        },
    ),
    "molstar": Source(
        "molstar/molstar", "1c8f9006168ce7a4d0e4fa590a4d413ec13eead7",
        "213d3eca13c9d6551fdec2c2780388ea3b9db1e5",
        "ef5b5513e9b9435cc7ae5f52b030c96fef912947311d0a42a21a1925238ed2c0",
        1797060189, {
            **VIEWER_ORIGINALS,
            "package.json": "467b53a9900c1afbbd2a7a1c493dac81d1955cce49c28cb18e4eeae24fded617",
            "package-lock.json": "6e7f27c19f4b52471da210f545a8d77bf971d262c5c783ec22ad3cf30443cfed",
            "LICENSE": "aa42900c6ea7bfcf22d25a4c369025e01a526c66501fd9193f9a8aecee7a0753",
            VIEWER_SCRIPT: "2f03fcbe098076b03ece6c193d4c3fcc11d57f3184ba6794d25040c7990326fd",
        },
    ),
    "openmm": Source(
        "openmm/openmm", "b399af4725573963b46d6c1083fdcf7a37615857",
        "1e37cf7dbd4f4876fcb8299dfbf3d643cffb9ecd",
        "2c13ebe08e515ebb64db7e6c29b566f5ff99e47f639b076f967536c4331d7847",
        1788478374, {
            "CMakeLists.txt": "e1dd4a203460fff5c9cf4d9aaca0eb66acf7c59cb0b200cba3582ab14d9dc5c6",
            "docs-source/CMakeLists.txt": "55d2294a148c04da3dbee42b957cdcf239b6333b817651fca5d4e5dc1515573b",
            "libraries/pocketfft/include/pocketfft_hdronly.h": "95b1625640da48c8ccbdef1c4baf197c75681fbe61235d9b3f20ff96488cebc8",
            "platforms/cpu/CMakeLists.txt": "23451dce62b6bc44f739afec4da92eb2c9e10fb5480d985a4884ddc3e395bb4f",
            "platforms/cpu/sharedTarget/CMakeLists.txt": "42a4506458f6e33e18e54b2f8e80306146557cb7736d434434a755bca3964880",
            "platforms/cpu/tests/CMakeLists.txt": "d3bd77fca7528428d50a12b5a26e52ec8a776bf34441b5ad66e6cc16809e40f4",
            "platforms/reference/tests/CMakeLists.txt": "f235f9207f2c6badc73dbc1dfed77efa2cc2b725f622d4b69c855bea39f6d99e",
            "plugins/cpupme/CMakeLists.txt": "893b60244b4bfacdbbba57709ba2681e3c48ca0a4166b4f5d915c55c1beded13",
            "plugins/cpupme/tests/CMakeLists.txt": "f3a10da15a078a29ff6360c609fe49f02b37690ca25736892f8787e76fa745e1",
            "serialization/CMakeLists.txt": "48f2e727dbcc2954a3e26779d02486f90d0677de5e1b7e8a18fdbb157f8e99aa",
            "tests/CMakeLists.txt": "5e7260cf79f74db61d9b0852b8ef2d16b7dd3fc1bb5f32bfead302f9d30cfa85",
            "plugins/cpupme/src/CpuPmeKernelFactory.cpp": "0972800cea5b0258b817c3ff086b0a91563e3866de309b040c2cc7330ebf98e4",
            "docs-source/licenses/LGPL.txt": "9ccf26cfe845e0eb8bb58053e47366e7ab6b697ae010f7650978d4b71b7d1fc1",
            "docs-source/licenses/GPL.txt": "8ceb4b9ee5adedde47b31e975c1d90c73ad27b6b165a1dcd80c7c545eb65b903",
            "platforms/reference/include/ReferencePME.h": "a1f4ca638b93a2eba9eefce1e0ce4bdccad01657444e391eb50170d6af726ef5",
            "platforms/reference/src/SimTKReference/ReferencePME.cpp": "864d25f8b1d3f22fbb8ddae80d4f876797583e40dade6b09dea87c670e7d7b04",
            "serialization/src/dtoa.cpp": "41485b3b9c78cec1c01d307919367338c35c40884f6011e7360e5210c2a8acf3",
            "serialization/src/g_fmt.cpp": "fc4006dcebf37a6754c9f6ebec08e3938b4fca415f899d253edd0c351b7d2416",
            "libraries/asmjit/asmjit/LICENSE.md": "a80880a56c0f7f1e8cf838544ff193d30e66dd562c117e07acba58c9063c62f9",
            "libraries/sfmt/LICENSE.txt": "34a32f97ac258a2d8f9f7c9155504c2e3fb97f1ae4b577e18e08ea07eee1f4ed",
            "docs-source/licenses/Licenses.txt": "437b7168cc997abea3b5f2a9e0fb6894f96de77b9c69be428ccfcfe9bed58293",
            "wrappers/python/CMakeLists.txt": "80eb1332810201879f2bac88ac1a36f9c0e12ea2ea0d0a67732e80f477bad0cc",
        },
    ),
}


TOOLS = {
    "linux-x64": {
        "LLVM-23.1.7-Linux-X64.tar.zst":
            "bfee2ae6c504a25959214f4af7bfaa7e29b4aaef54f98f59daa3385449c5baf0",
        "cpython-3.15.3+20261215-x86_64-unknown-linux-gnu-install_only.tar.gz":
            "77d546b24ce1aa47a12680ce41ed6daab65f55777fe56de6592a1bab71dbe49f",
        "cmake-4.5.1-py3-none-manylinux2014_x86_64.manylinux_2_17_x86_64.whl":
            "05f9049726eea26e73392069898c454035e0e27b81a0b17bbaab92250e38fe08",
        "ninja-1.13.2-py3-none-manylinux2014_x86_64.manylinux_2_17_x86_64.whl":
            "65a24341b5ac09fcadcc37082660be40a94174e51a937fabf6e2cae26225fa2c",
        "numpy-2.5.5-cp315-cp315-manylinux_2_27_x86_64.manylinux_2_28_x86_64.whl":
            "9c3e1ac3cd5d3329f4d38709ff4c21f0621bbe8779c094d6de8ec8347246fcdc",
        "node-v24.22.3-linux-x64.tar.xz":
            "4f2b175a6d53a5c617a80dba2676238a0688cef28c6da4eba35c7d844e66fcfb",
    },
    "windows-x64": {
        "clang+llvm-23.1.7-x86_64-pc-windows-msvc.tar.zst":
            "525654af41500b4ead89a02f1657d23fc1351ffb3950a936155fd19bf77c5322",
        "cpython-3.15.3+20261215-x86_64-pc-windows-msvc-install_only.tar.gz":
            "99a8b2506ed3cf898e92b8eb1105dde2e86e22a22e107206c316edbe5082fa68",
        "cmake-4.5.1-py3-none-win_amd64.whl":
            "0ed06e4d5cee956328663a33ad6b76f0ec36a8df611dba8b212c282776263fdb",
        "ninja-1.13.2-py3-none-win_amd64.whl":
            "1293f4078278b70d0ee4b6cc8f3a9e030656c9b2f59909970343c4fe76070118",
        "numpy-2.5.5-cp315-cp315-win_amd64.whl":
            "ae9cfe4e985139c5f2db69d4310de7348bd0abc02cfdc06991c4419065f6fdca",
        "node-v24.22.3-win-x64.zip":
            "e612af99f626ab415ea225af6bce5c971feb448cb5cae250bb1c3fa50c5f7d9f",
    },
}


def tools_for(candidate: str, system: str) -> dict[str, str]:
    native = ("cmake-", "ninja-", "LLVM-", "clang+llvm-", "cpython-")
    prefixes = {
        "rdkit": native + ("numpy-",),
        "openmm": native,
        "molstar": ("node-",),
    }
    return {k: v for k, v in TOOLS[system].items() if k.startswith(prefixes[candidate])}


def inputs_for(candidate: str) -> dict[str, str]:
    if candidate == "molstar":
        return {
            **{"viewer-inputs/" + name: digest for name, digest in VIEWER_DIGESTS.items()},
            "viewer-inputs/archive-inventory": VIEWER_SET_SHA256,
            "viewer-inputs/patched-build.mjs": PATCHED_SHA256,
            "f01-viewer-notices.json": NOTICES_SHA256,
            **{"viewer-inputs/" + path: digest for path, digest in VIEWER_DERIVED.items()},
        }
    native = {"f01-llvm.json": LLVM_SHA256, "f01-toolchain.json": TOOLCHAIN_SHA256}
    if candidate == "openmm":
        return {**native, "f01-openmm-exclusions.json": INDEX_SHA256,
                "f01-embedded-rights.json": EMBEDDED_SHA256,
                "f01-openmm-boundary.json": BOUNDARY_SHA256}
    if candidate == "rdkit":
        return {**native, **RDKIT_ARCHIVES}
    raise ValueError


def llvm_reference(system: str) -> dict:
    if system not in SYSTEMS:
        raise ValueError
    path = Path(__file__).resolve().parents[1] / "docs" / "f01-llvm.json"
    with path.open("rb") as stream:
        raw = read_small(stream).replace(b"\r\n", b"\n")
    if hashlib.sha256(raw).hexdigest() != LLVM_SHA256:
        raise ValueError
    doc = json.loads(raw, object_pairs_hook=unique_fields)[system]
    if TOOLS[system].get(doc["archive"]) != doc["sha256"]:
        raise ValueError
    return doc


def native_reference(candidate: str, system: str) -> dict:
    if candidate not in ("rdkit", "openmm") or system not in SYSTEMS:
        raise ValueError
    path = Path(__file__).resolve().parents[1] / "docs" / "f01-toolchain.json"
    with path.open("rb") as stream:
        raw = read_small(stream).replace(b"\r\n", b"\n")
    if hashlib.sha256(raw).hexdigest() != TOOLCHAIN_SHA256:
        raise ValueError
    doc = json.loads(raw, object_pairs_hook=unique_fields)[system]
    if any(TOOLS[system].get(name) != digest for name, digest in doc["archives"].items()):
        raise ValueError
    selection = doc["selection"]
    if candidate == "rdkit":
        selection["Python_EXECUTABLE"] = selection.pop("PYTHON_EXECUTABLE")
    else:
        doc["selection"] = {k: v for k, v in selection.items() if not k.startswith("Python_")}
    llvm = llvm_reference(system)
    doc["selection"].update(llvm["selection"])
    doc["members"].update({key: ["llvm", *row] for key, row in llvm["members"].items()})
    return doc


def recipe(candidate: str, system: str) -> dict[str, object]:
    if candidate == "molstar":
        return {
            "patched_script_sha256": PATCHED_SHA256,
            "dependency_project": "viewer-inputs",
            "install": ["npm", "ci", "--offline", "--ignore-scripts", "--no-audit", "--no-fund"],
            "build": ["node", VIEWER_SCRIPT, "--prd", "--no-src-map", "--apps", "viewer"],
            "deliverables": ["molstar.js", "molstar.css"],
            "exclude": ["images", "favicon.ico", "source maps", "servers", "CLI",
                        "mp4-export", "h264-mp4-encoder", "backgrounds", "HTML"],
        }
    root = "C:/f01/tools/" if system == "windows-x64" else "/f01/tools/"
    paths = {k: root + v for k, v in native_reference(candidate, system)["selection"].items()}
    cmake = paths.pop("CMAKE_COMMAND")
    ctest = paths.pop("CMAKE_CTEST_COMMAND")
    flags = {
        **paths,
        "CMAKE_FIND_USE_CMAKE_ENVIRONMENT_PATH": "OFF",
        "CMAKE_FIND_USE_SYSTEM_ENVIRONMENT_PATH": "OFF",
        "CMAKE_FIND_USE_CMAKE_SYSTEM_PATH": "OFF",
        "CMAKE_BUILD_TYPE": "Release",
        "CMAKE_FIND_USE_PACKAGE_REGISTRY": "OFF",
        "CMAKE_FIND_USE_SYSTEM_PACKAGE_REGISTRY": "OFF",
        "FETCHCONTENT_FULLY_DISCONNECTED": "ON",
    }
    if candidate == "rdkit":
        flags.update(
            CMAKE_DISABLE_FIND_PACKAGE_Eigen3="TRUE", CMAKE_DISABLE_FIND_PACKAGE_TBB="TRUE",
            RDK_BUILD_PYTHON_WRAPPERS="ON", RDK_BUILD_BOOST_PYTHON_WRAPPERS="ON",
            RDK_BUILD_NANOBIND_WRAPPERS="OFF", RDK_BUILD_DESCRIPTORS3D="OFF",
            RDK_BUILD_CHEMDRAW_SUPPORT="OFF", RDK_BUILD_COORDGEN_SUPPORT="OFF",
            RDK_BUILD_MAEPARSER_SUPPORT="OFF", RDK_BUILD_INCHI_SUPPORT="OFF",
            RDK_BUILD_AVALON_SUPPORT="OFF", RDK_INSTALL_INTREE="OFF",
            RDK_BUILD_PUBCHEMSHAPE_SUPPORT="OFF", RDK_INSTALL_COMIC_FONTS="OFF",
            RDK_BUILD_FREETYPE_SUPPORT="OFF", RDK_BUILD_CAIRO_SUPPORT="OFF",
            RDK_BUILD_FREESASA_SUPPORT="OFF", RDK_BUILD_YAEHMOP_SUPPORT="OFF",
            RDK_BUILD_SWIG_WRAPPERS="OFF", RDK_BUILD_SWIG_JAVA_WRAPPER="OFF",
            RDK_OPTIMIZE_POPCNT="OFF", RDK_BUILD_CPP_TESTS="ON",
        )
        extra = {
            "python": "CPython 3.15.3 final",
            "boost": "1bed2b0712b2119f20d66c5053def9173c8462a5",
            "catch2": "6e79e682b726f524310d55dec8ddac4e9c52fb5f",
            "ring_decomposer": "7b1629781cfb7fda29716d1af14a6110bb553892",
            "ring_source": "src/External/RingFamilies/RingDecomposerLib",
            "staging_review": staging_pins(system),
            "better_enums": "c35576bed0295689540b39873126129adfa0b4c8",
            "exclude": ["unreviewed data", "fixtures", "fonts"],
        }
    elif candidate == "openmm":
        flags.update(
            CMAKE_DISABLE_FIND_PACKAGE_CUDAToolkit="TRUE",
            CMAKE_DISABLE_FIND_PACKAGE_OpenCL="TRUE", CMAKE_DISABLE_FIND_PACKAGE_HIP="TRUE",
            BUILD_TESTING="ON", OPENMM_BUILD_CPU_TESTS="ON", OPENMM_BUILD_PME_PLUGIN="ON",
            OPENMM_BUILD_COMMON="OFF",
            OPENMM_BUILD_SHARED_LIB="ON", OPENMM_BUILD_STATIC_LIB="OFF",
            OPENMM_BUILD_CPU_LIB="ON", OPENMM_BUILD_REFERENCE_TESTS="ON",
            OPENMM_BUILD_PYTHON_WRAPPERS="OFF", OPENMM_BUILD_EXAMPLES="OFF",
            OPENMM_BUILD_C_AND_FORTRAN_WRAPPERS="OFF",
        )
        for component in ("CUDA_LIB", "OPENCL_LIB", "HIP_LIB", "AMOEBA_PLUGIN",
                          "DRUDE_PLUGIN", "RPMD_PLUGIN"):
            flags["OPENMM_BUILD_" + component] = "OFF"
        extra = {"exclude": ["wrappers/python/openmm/app/data/", "symlinks", "examples"]}
    else:
        raise ValueError
    return {
        **extra,
        "expected_ctest": ctest,
        "configure": [cmake, "-S", "src", "-B", "out", "-G", "Ninja",
                      *(f"-D{k}={v}" for k, v in sorted(flags.items()))],
        "build": [cmake, "--build", "out", "--parallel", "1"],
    }


def plan(candidate: str, system: str) -> dict[str, object]:
    if candidate not in SOURCES or system not in SYSTEMS:
        raise ValueError
    source = SOURCES[candidate]
    return {
        "schema": "f01-build-plan-v2", "candidate": candidate, "system": system,
        "input_sha256": inputs_for(candidate),
        "tool_sha256": tools_for(candidate, system),
        "source": asdict(source), "recipe": recipe(candidate, system),
        "environment": {"SOURCE_DATE_EPOCH": str(source.epoch), "TZ": "UTC", "LC_ALL": "C"},
        "requirements": {
            "clean_builds": 2, "network": "none", "secrets": "none",
            "source": "read-only", "workspace": "disposable", "privileged": False,
            "runner": "ubuntu-24.04" if system == "linux-x64" else "windows-2025",
            "limits": {"cpu_count": 2, "ram_bytes": 6 * 1024**3, "scratch_bytes": 10 * 1024**3,
                       "processes": 128, "wall_seconds": 3600, "gpu_count": 0},
            "evidence": ["sbom", "notices", "resource-inventory", "isolation-report",
                         "signed-slsa-v1", "independent-byte-comparison"],
        },
        "execution_authorized": False,
        "pending": ["toolchain-and-dependency-lock", "resource-rights", "isolation-review",
                    "builder-identity", "owner-scope", "build-and-verification"],
    }


def fingerprint(document: dict[str, object]) -> str:
    encoded = json.dumps(document, sort_keys=True, separators=(",", ":")).encode("ascii")
    return hashlib.sha256(encoded).hexdigest()


def read_small(stream: BinaryIO) -> bytes:
    data = stream.read(MAX_INPUT + 1)
    if not data or len(data) > MAX_INPUT:
        raise ValueError
    return data


def check_material(source: Source, name: str, data: bytes) -> str:
    expected = source.inventory_sha256 if name == "git-tree" else source.files.get(name)
    if not expected or hashlib.sha256(data).hexdigest() != expected:
        raise ValueError
    return expected


def viewer_script(data: bytes) -> str:
    check_material(SOURCES["molstar"], VIEWER_SCRIPT, data)
    text = data.decode("utf-8")
    updated = text.replace("const TIMESTAMP = Date.now();", "const TIMESTAMP = 1797060189000;")
    updated = updated.replace("const ctx = await esbuild.context({\n",
                              "const ctx = await esbuild.context({\n        metafile: true,\n")
    updated = updated.replace("    await ctx.rebuild();", r"""    const result = await ctx.rebuild();
    const key = Object.keys(result.metafile.outputs).filter(name => name.endsWith('.js'));
    if (key.length !== 1 || !/^build\/viewer\/(molstar|theme\/(blue|dark|light))\.js$/.test(key[0])) throw new Error('Unexpected output');
    await fs.promises.writeFile(key[0] + '.meta.json', JSON.stringify(result.metafile), { flag: 'wx' });""")
    if hashlib.sha256(updated.encode()).hexdigest() != PATCHED_SHA256:
        raise ValueError
    return updated


def viewer_patch(data: bytes) -> bytes:
    updated = viewer_script(data)
    text = data.decode("utf-8")
    diff = difflib.unified_diff(text.splitlines(True), updated.splitlines(True),
                                "a/" + VIEWER_SCRIPT, "b/" + VIEWER_SCRIPT)
    return "".join(diff).encode()


def frame_length(stream: BinaryIO, limit: int) -> int:
    header = stream.read(8)
    length = int.from_bytes(header, "big")
    if len(header) != 8 or not 0 < length <= limit:
        raise ValueError
    return length


def metadata_frame(stream: BinaryIO) -> bytes:
    length = frame_length(stream, MAX_INPUT)
    data = stream.read(length)
    if len(data) != length:
        raise ValueError
    return data


def digest_stream(stream: BinaryIO, limit: int, *, framed: bool = False) -> tuple[str, int]:
    digest = hashlib.sha256()
    size = 0
    # Only an unframed stream permits reading one extra byte to detect overflow.
    budget = limit if framed else limit + 1
    while size < budget:
        chunk = stream.read(min(65536, budget - size))
        if not chunk:
            break
        size += len(chunk)
        if size > limit:
            raise ValueError
        digest.update(chunk)
    if not size or (framed and size != limit):
        raise ValueError
    return digest.hexdigest(), size


def measure(stream: BinaryIO, plan_sha256: str) -> dict[str, object]:
    digest, size = digest_stream(stream, MAX_ARTIFACT)
    return {"plan_sha256": plan_sha256, "sha256": digest, "bytes": size}


def npm_inventory(data: bytes) -> list[dict[str, str]]:
    check_material(SOURCES["molstar"], "package-lock.json", data)
    entries = json.loads(data)["packages"]
    inventory = []
    for path, item in sorted(entries.items()):
        if not path:
            continue
        if (not item["resolved"].startswith("https://registry.npmjs.org/")
                or not re.fullmatch(r"sha512-[A-Za-z0-9+/]{86}==", item["integrity"])):
            raise ValueError
        inventory.append({"path": path, "version": item["version"],
                          "integrity": item["integrity"], "url": item["resolved"]})
    return inventory


def unique_fields(pairs: list[tuple[str, object]]) -> dict[str, object]:
    fields = dict(pairs)
    if len(fields) != len(pairs):
        raise ValueError
    return fields


def compare(data: bytes, plan_sha256: str) -> dict[str, object]:
    pair = json.loads(data.decode("utf-8"), object_pairs_hook=unique_fields)
    if not isinstance(pair, list) or len(pair) != 2:
        raise ValueError
    for item in pair:
        if (not isinstance(item, dict) or set(item) != {"plan_sha256", "sha256", "bytes"}
                or item["plan_sha256"] != plan_sha256
                or type(item["bytes"]) is not int or not 0 < item["bytes"] <= MAX_ARTIFACT
                or not isinstance(item["sha256"], str)
                or not re.fullmatch("[0-9a-f]{64}", item["sha256"])):
            raise ValueError
    if pair[0] != pair[1]:
        raise ValueError
    # Equal measurements alone cannot establish independent runs or authenticity.
    return {"measurements_match": True, "attestation_verified": False,
            "execution_authorized": False, "measurement": pair[0]}


def required_materials(candidate: str, system: str) -> list[dict[str, object]]:
    source = SOURCES[candidate]
    files = {
        "git-tree": source.inventory_sha256,
        **{"src/" + path: digest for path, digest in source.files.items()},
        **tools_for(candidate, system),
        **inputs_for(candidate),
    }
    return [
        {"uri": f"git+https://github.com/{source.repository}@{source.commit}",
         "digest": {"gitCommit": source.commit}},
        *({"uri": "file:" + name, "digest": {"sha256": digest}}
          for name, digest in sorted(files.items())),
    ]


def check_statements(data: bytes, candidate: str, system: str) -> dict[str, object]:
    """Cross-check two decoded statements. Signature verification is external."""
    plan_sha256 = fingerprint(plan(candidate, system))
    required = required_materials(candidate, system)
    record = json.loads(data.decode("utf-8"), object_pairs_hook=unique_fields)
    if not isinstance(record, dict) or set(record) != {"measurements", "statements"}:
        raise ValueError
    return check_pair(record["statements"], record["measurements"], plan_sha256, required)


def check_observed(stream: BinaryIO, candidate: str, system: str) -> dict[str, object]:
    statements = json.loads(metadata_frame(stream).decode("utf-8"), object_pairs_hook=unique_fields)
    if not isinstance(statements, list) or len(statements) != 2:
        raise ValueError
    key = fingerprint(plan(candidate, system))
    measurements = []
    for _ in range(2):
        length = frame_length(stream, MAX_ARTIFACT)
        digest, size = digest_stream(stream, length, framed=True)
        measurements.append({"plan_sha256": key, "sha256": digest, "bytes": size})
    if stream.read(1):
        raise ValueError
    result = check_pair(statements, measurements, key, required_materials(candidate, system))
    return {**result, "artifacts_observed": 2}


def check_pair(statements: object, measurements: object, plan_sha256: str,
               required: list[dict[str, object]], *,
               run_repository: str = "croquete1/BioLab-Workbench",
               with_receipt: bool = False) -> dict[str, object]:
    result = compare(json.dumps(measurements).encode(), plan_sha256)
    if not isinstance(statements, list) or len(statements) != 2:
        raise ValueError
    measurement = result["measurement"]
    if not isinstance(measurement, dict):
        raise ValueError
    digest = measurement["sha256"]
    runs: set[str] = set()
    try:
        for statement in statements:
            predicate = statement["predicate"]
            definition = predicate["buildDefinition"]
            if (not isinstance(definition, dict)
                    or set(definition) != {"buildType", "externalParameters", "resolvedDependencies"}):
                raise ValueError
            details = predicate["runDetails"]
            # Só o perfil com recibo já conferido aceita o produto auxiliar.
            fields = {"builder", "metadata"}
            if with_receipt:
                fields.add("byproducts")
            if (set(statement) != {"_type", "predicateType", "subject", "predicate"}
                    or set(predicate) != {"buildDefinition", "runDetails"}
                    or set(details) != fields or set(details["metadata"]) != {"invocationId"}):
                raise ValueError
            run = details["metadata"]["invocationId"]
            materials = definition["resolvedDependencies"]
            # Both runs can contain the same undeclared dependency. Compare each to the plan.
            if (not isinstance(materials, list) or len(materials) != len(required)
                    or not all(item in materials for item in required)):
                raise ValueError
            if (statement["_type"] != "https://in-toto.io/Statement/v1"
                    or statement["predicateType"] != "https://slsa.dev/provenance/v1"
                    or statement["subject"] != [{"name": "artifact", "digest": {"sha256": digest}}]
                    or definition["buildType"] != "https://github.com/croquete1/BioLab-Workbench/build/f01/v1"
                    or definition["externalParameters"] != {"plan_sha256": plan_sha256}
                    or details["builder"] != {"id": "https://github.com/actions/runner/github-hosted"}
                    or not isinstance(run, str)):
                raise ValueError
            match = re.fullmatch(
                re.escape(f"https://github.com/{run_repository}") + r"/actions/runs/([1-9][0-9]*)/attempts/[1-9][0-9]*",
                run,
            )
            if not match:
                raise ValueError
            runs.add(match[1])
    except (KeyError, TypeError) as error:
        raise ValueError from error
    if (len(runs) != 2 or statements[0]["predicate"]["buildDefinition"]
            != statements[1]["predicate"]["buildDefinition"]):
        raise ValueError
    return {**result, "statement_fields_match": True}


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("candidate", choices=SOURCES)
    parser.add_argument("system", choices=SYSTEMS)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--plan", action="store_true")
    mode.add_argument("--check-material", metavar="NAME")
    mode.add_argument("--check-input", metavar="NAME")
    mode.add_argument("--check-tool", metavar="FILENAME")
    mode.add_argument("--npm-inventory", action="store_true")
    mode.add_argument("--viewer-patch", action="store_true")
    mode.add_argument("--measure", action="store_true")
    mode.add_argument("--compare", action="store_true")
    mode.add_argument("--required-materials", action="store_true")
    mode.add_argument("--check-observed", action="store_true")
    mode.add_argument("--check-statements", action="store_true")
    args = parser.parse_args()
    try:
        document = plan(args.candidate, args.system)
        key = fingerprint(document)
        if args.required_materials:
            return write_inventory_json({"plan_sha256": key, "execution_authorized": False,
                                         "materials": required_materials(args.candidate, args.system)})
        if args.plan:
            return write_inventory_json({"plan": document, "plan_sha256": key})
        stream = getattr(sys.stdin, "buffer", None)
        if stream is None:
            raise ValueError
        if args.check_input is not None or args.check_tool is not None:
            if args.check_input is not None:
                field, name, limit = "input_sha256", args.check_input, MAX_ARTIFACT
            else:
                field, name, limit = "tool_sha256", args.check_tool, MAX_TOOL
            pins = document[field]
            if not isinstance(pins, dict) or name not in pins:
                raise ValueError
            digest = digest_stream(stream, limit)[0]
            if digest != pins[name]:
                raise ValueError
            return write_inventory_json({field: digest, "plan_sha256": key,
                                         "execution_authorized": False})
        if args.check_observed:
            return write_inventory_json(check_observed(stream, args.candidate, args.system))
        if args.measure:
            return write_inventory_json(measure(stream, key))
        data = read_small(stream)
        if args.check_statements:
            return write_inventory_json(check_statements(data, args.candidate, args.system))
        if args.compare:
            return write_inventory_json(compare(data, key))
        if args.npm_inventory:
            if args.candidate != "molstar":
                raise ValueError
            return write_inventory_json({"materials": npm_inventory(data), "plan_sha256": key,
                                         "execution_authorized": False})
        if args.viewer_patch:
            if args.candidate != "molstar":
                raise ValueError
            return write_output(viewer_patch(data))
        digest = check_material(SOURCES[args.candidate], args.check_material, data)
        return write_inventory_json({"material_sha256": digest, "plan_sha256": key,
                                     "execution_authorized": False})
    except (ValueError, RecursionError, OSError):
        return report_error("Entrada inválida ou divergente do plano F01.", 1)


if __name__ == "__main__":
    exit_cli(main())
