"""Prepare an unmounted XFS image on a disposable Linux runner. No block devices."""
import hashlib
import lzma
import os
from pathlib import Path
import re
import shutil
import struct
import subprocess
import tempfile
import urllib.request

from scripts.f01_sandbox import BUILD_SCRATCH

ARCHIVE = "https://archive.ubuntu.com/ubuntu/"
IMAGE_BYTES = BUILD_SCRATCH + 1024**3
RELEASE = ("dists/noble/InRelease", 255850, "cdb2f31d809f589719a53c6ad15f255b27569c4059542ada282aaa21b8e164b0")
INDEX = ("dists/noble/main/binary-amd64/Packages.xz", 1401160,
         "2a6a199e1031a5c279cb346646d594993f35b1c03dd4a82aaa0323980dd92451")
PACKAGES = (
    ("pool/main/x/xfsprogs/xfsprogs_6.6.0-1ubuntu2_amd64.deb", 900534,
     "4563c96dd68af9bf23ce16ed4c91ecbf4644cd71e66145c95a7c43b8497faece"),
    ("pool/main/libi/libinih/libinih1_55-1ubuntu2_amd64.deb", 7062,
     "7afede2f1279e0c22ffec5d682de3a1f72bc3bea337a1bb94fe7006a840d1a9f"),
    ("pool/main/libu/liburcu/liburcu8t64_0.14.0-3.1build1_amd64.deb", 62984,
     "1e0545f27be0dd31bf017f277b13cac9a7857efef7324ca83527e3213e717181"),
)


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        raise ValueError("Unexpected archive redirect")


def fetch(pin: tuple[str, int, str]) -> bytes:
    path, size, digest = pin
    with urllib.request.build_opener(NoRedirect()).open(ARCHIVE + path, timeout=25) as response:
        data = response.read(size + 1)
    if len(data) != size or hashlib.sha256(data).hexdigest() != digest:
        raise ValueError("Unexpected platform package")
    return data


def tools(root: Path) -> Path:
    release = root / "InRelease"
    release.write_bytes(fetch(RELEASE))
    subprocess.run(["/usr/bin/gpgv", "--keyring", "/usr/share/keyrings/ubuntu-archive-keyring.gpg",
                    str(release)], check=True, timeout=10)
    if not re.search(r"^ " + INDEX[2] + r" +1401160 main/binary-amd64/Packages\.xz$",
                     release.read_text(encoding="utf-8"), re.MULTILINE):
        raise ValueError("Index not covered by release")
    entries = lzma.decompress(fetch(INDEX)).decode().split("\n\n")
    prefix = root / "tools"
    for pin in PACKAGES:
        path, size, digest = pin
        fields = {f"Filename: {path}", f"Size: {size}", f"SHA256: {digest}"}
        if sum(fields.issubset(record.splitlines()) for record in entries) != 1:
            raise ValueError("Package not covered by index")
        archive = root / Path(path).name
        archive.write_bytes(fetch(pin))
        subprocess.run(["/usr/bin/dpkg-deb", "--extract", str(archive), str(prefix)], check=True, timeout=15)
    return prefix


def mount_counts(lines: list[str]) -> dict[str, int]:
    xfs = enforced = 0
    for line in lines:
        before, after = line.split(" - ", 1)
        fs, _, options = after.split()
        if fs != "xfs":
            continue
        xfs += 1
        flags = set(options.split(",")) | set(before.split()[5].split(","))
        if (flags & {"pquota", "prjquota"} and "rw" in flags
                and not flags & {"ro", "noquota", "pqnoenforce"}):
            enforced += 1
    return {"xfs_mounts": xfs, "rw_project_quota_mounts": enforced}


def geometry(header: bytes) -> dict[str, int]:
    magic, block, count = struct.unpack_from(">4sIQ", header)
    log_blocks = struct.unpack_from(">I", header, 96)[0]
    if (magic != b"XFSB" or block != 4096 or block * count != IMAGE_BYTES
            or not 0 < log_blocks < count or (count - log_blocks) * block <= BUILD_SCRATCH):
        raise ValueError("Invalid XFS geometry")
    return {"image_bytes": block * count, "block_bytes": block, "log_bytes": block * log_blocks}


def prepare() -> dict:
    if os.geteuid() == 0 or os.environ.get("F01_RUNNER_ENVIRONMENT") != "github-hosted":
        raise ValueError("Disposable non-root runner required")
    mounts = mount_counts(Path("/proc/self/mountinfo").read_text(encoding="utf-8").splitlines())
    with tempfile.TemporaryDirectory(prefix="f01-xfs-") as directory:
        root = Path(directory)
        if shutil.disk_usage(root).free < 2 * IMAGE_BYTES:
            raise ValueError("Insufficient runner space")
        prefix = tools(root)
        env = {"PATH": "/usr/bin:/bin", "LC_ALL": "C", "HOME": directory,
               "LD_LIBRARY_PATH": str(prefix / "usr/lib/x86_64-linux-gnu")}
        image = root / "scratch.xfs"
        for name, args in (
            ("mkfs.xfs", ["-d", f"file=1,name=scratch.xfs,size={IMAGE_BYTES}", "-b", "size=4096",
                          "-n", "ftype=1", "-L", "F01SCRATCH"]),
            ("xfs_repair", ["-n", "-f", "-m", "256", "scratch.xfs"]),
        ):
            binary, = [p for p in prefix.rglob(name) if p.is_file() and not p.is_symlink()]
            if not binary.resolve().is_relative_to(prefix):
                raise ValueError("Unexpected tool location")
            subprocess.run([str(binary), *args], cwd=root, env=env, check=True, timeout=60)
        if not image.is_file() or image.is_symlink() or image.stat().st_size != IMAGE_BYTES:
            raise ValueError("Unexpected image")
        with image.open("rb") as stream:
            info = geometry(stream.read(512))
    return {**mounts, **info, "package_sha256": PACKAGES[0][2], "repair_read_only": True,
            "mounted": False, "project_limit_verified": False, "execution_authorized": False}
