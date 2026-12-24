"""Assemble an ephemeral, allowlisted TCG appliance. No installation, build or registry push."""
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
import hashlib
import io
import json
import lzma
import os
import re
import subprocess
import sys
import tarfile
from typing import Iterator
import urllib.error
import urllib.request
import uuid

from scripts import f01_xfs as ubuntu
from scripts.f01_posix_guest import initramfs
from scripts.f01_posix_pins import PINS

SNAPSHOT = "https://snapshot.ubuntu.com/ubuntu/20261223T180000Z/"
UPDATES = ("dists/noble-updates/InRelease", 126125,
           "565eea2bbc7292091ca3d5d39bb588976dbce23a1e98e4e334ce066820dff4fa")
INDEX = ("dists/noble-updates/main/binary-amd64/Packages.xz", 1596724,
         "feb0861ac1bb2a8a7c36349f272133773211d7e0ffdc9bd04be60970c222fac9")
GUEST = ("bin/busybox", "bin/mawk", "setpriv", "lib64/ld-linux-x86-64.so.2",
         "lib/libc.so.6", "lib/libm.so.6", "lib/libcap-ng.so.0")
APPLIANCE_SHA256 = "0b6d11e60fc633d18db012b26c5bfc89d7ea23ae8556c78b9643ab89e143aae9"
Pin = tuple[str, int, str]


def fetch(pin: Pin, *, snapshot: bool) -> bytes:
    path, size, digest = pin
    if not 0 < size <= 16 * 1024**2:
        raise ValueError("Unexpected archive size")
    for base in ((SNAPSHOT,) if snapshot else (ubuntu.ARCHIVE, SNAPSHOT)):
        try:
            opener = urllib.request.build_opener(ubuntu.NoRedirect())
            with opener.open(base + path, timeout=30) as response:
                data = response.read(size + 1)
        except (urllib.error.URLError, TimeoutError):
            if base == SNAPSHOT:
                raise
            continue
        if len(data) != size or hashlib.sha256(data).hexdigest() != digest:
            raise ValueError("Ubuntu archive mismatch")
        return data
    raise ValueError("Ubuntu archive unavailable")


def index(release: Pin, packages: Pin, *, snapshot: bool) -> dict[str, Pin]:
    signed = fetch(release, snapshot=snapshot)
    subprocess.run(["/usr/bin/gpgv", "--keyring", "/usr/share/keyrings/ubuntu-archive-keyring.gpg", "-"],
                   input=signed, check=True, timeout=10)
    path, length, digest = packages
    suffix = path.split("/", 2)[2]
    if not re.search(rf"^ {digest} +{length} {re.escape(suffix)}$", signed.decode(), re.MULTILINE):
        raise ValueError("Unsigned package index")
    result = {}
    for entry in lzma.decompress(fetch(packages, snapshot=snapshot)).decode().split("\n\n"):
        name = entry.partition("\n")[0].removeprefix("Package: ")
        if name not in PINS:
            continue
        fields = dict(line.split(": ", 1) for line in entry.splitlines() if ": " in line and not line.startswith(" "))
        if fields["SHA256"] != PINS[name][0]:
            continue
        filename = fields["Filename"]
        if (name in result or not re.fullmatch(r"pool/main/[a-z0-9+.-]+/[a-z0-9+.-]+/[a-zA-Z0-9.+_~-]+\.deb", filename)
                or ".." in filename or fields["Architecture"] not in ("all", "amd64")):
            raise ValueError("Unexpected package record")
        result[name] = filename, int(fields["Size"]), fields["SHA256"]
    return result


def payload(archive: bytes) -> bytes:
    """Read the three Debian ar members without running maintainer code."""
    if not archive.startswith(b"!<arch>\n"):
        raise ValueError("Invalid archive")
    start = 8
    for expected in (b"debian-binary", b"control.tar", b"data.tar"):
        header = archive[start:start+60]
        name = header[:16].rstrip()
        allowed = (expected,) if expected == b"debian-binary" else (expected, expected + b".xz", expected + b".zst", expected + b".gz")
        if (len(header) != 60 or header[-2:] != b"\x60\n" or name not in allowed
                or not header[48:58].strip().isdigit()):
            raise ValueError("Invalid archive header")
        size = int(header[48:58])
        start += 60
        content = archive[start:start+size]
        if len(content) != size or (expected == b"debian-binary" and content != b"2.0\n"):
            raise ValueError("Incomplete member")
        start += size + size % 2
    if start != len(archive):
        raise ValueError("Unexpected member")
    return content


def selected(name: str, archive: bytes) -> dict[str, bytes]:
    digest, copyright_digest, paths = PINS[name]
    if hashlib.sha256(archive).hexdigest() != digest:
        raise ValueError("Unpinned package")
    wanted = {"./" + src: target for src, target in paths}
    doc = f"./usr/share/doc/{name}"
    result = {}
    checked = False
    with tarfile.open(fileobj=io.BytesIO(payload(archive)), mode="r:*") as stream:
        for entry in stream:
            if entry.name == doc and name == "qemu-system-x86":
                if not entry.issym() or entry.linkname != "qemu-system-common" or checked:
                    raise ValueError("Unrecognised copyright reference")
                checked = True
                continue
            if entry.name not in wanted and entry.name != doc + "/copyright":
                continue
            if not entry.isfile() or not 0 < entry.size <= 32 * 1024**2:
                raise ValueError("Invalid package member")
            with stream.extractfile(entry) as source:
                data = source.read(entry.size + 1)
            if len(data) != entry.size:
                raise ValueError("Truncated package member")
            if entry.name in wanted:
                target = wanted[entry.name]
                if target in result:
                    raise ValueError("Repeated file")
                result[target] = data
            elif checked or hashlib.sha256(data).hexdigest() != copyright_digest:
                raise ValueError("Copyright file mismatch")
            else:
                checked = True
    if not checked or len(result) != len(paths):
        raise ValueError("Missing selected member")
    return result


def filesystem() -> bytes:
    pins = index(ubuntu.RELEASE, ubuntu.INDEX, snapshot=False)
    updates = index(UPDATES, INDEX, snapshot=True)
    if pins.keys() | updates.keys() != PINS.keys():
        raise ValueError("Incomplete Ubuntu closure")
    pins.update(updates)
    files: dict[str, bytes] = {}

    def package(name: str) -> dict[str, bytes]:
        return selected(name, fetch(pins[name], snapshot=False))

    with ThreadPoolExecutor(max_workers=4) as pool:
        for members in pool.map(package, sorted(pins)):
            if files.keys() & members.keys():
                raise ValueError("Duplicate appliance path")
            files.update(members)
    files["initrd"] = initramfs({key: files[key] for key in GUEST})
    files["bin/sleep"] = files["bin/busybox"]
    for path in ("setpriv", "bin/mawk"):
        del files[path]
    out = io.BytesIO()
    with tarfile.open(fileobj=out, mode="w") as tar:
        for path, content in sorted(files.items()):
            if not re.fullmatch(r"[a-zA-Z0-9_+-][a-zA-Z0-9_+./-]*", path) or ".." in path:
                raise ValueError("Invalid appliance path")
            item = tarfile.TarInfo(path)
            item.size = len(content)
            item.mode = 0o555
            tar.addfile(item, io.BytesIO(content))
    data = out.getvalue()
    if hashlib.sha256(data).hexdigest() != APPLIANCE_SHA256:
        raise ValueError("Unexpected appliance filesystem")
    return data


@contextmanager
def appliance() -> Iterator[tuple[str, str]]:
    if (sys.platform != "linux" or os.geteuid() == 0
            or os.environ.get("F01_RUNNER_ENVIRONMENT") != "github-hosted"):
        raise ValueError("Non-root disposable Linux runner required")
    data = filesystem()
    marker = uuid.uuid4().hex
    tag = "biolab-f01-posix:" + marker
    label = "org.biolab.f01.appliance"
    try:
        result = subprocess.run(["docker", "image", "import", "--change", f"LABEL {label}={marker}", "-", tag],
                                input=data, capture_output=True, timeout=45, check=True)
        identity = result.stdout.decode("ascii").strip()
        if not re.fullmatch(r"sha256:[0-9a-f]{64}", identity):
            raise ValueError("Unconfirmed image")
        yield identity, APPLIANCE_SHA256
    finally:
        result = subprocess.run(["docker", "image", "inspect", tag], capture_output=True, timeout=15, check=True)
        record, = json.loads(result.stdout)
        if record["Config"]["Labels"].get(label) != marker or tag not in record["RepoTags"]:
            raise ValueError("Cannot confirm image ownership")
        subprocess.run(["docker", "image", "rm", tag], capture_output=True, check=True, timeout=30)
        remaining = subprocess.check_output(["docker", "image", "ls", "--quiet", tag], timeout=15)
        if remaining.strip():
            raise ValueError("Ephemeral image still tagged")
