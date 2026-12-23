"""Compare a pinned LLVM archive on stdin without extracting files."""

import argparse
import hashlib
import sys
import tarfile
import tempfile
from typing import BinaryIO

from scripts.cli_exit import exit_cli, report_error, write_inventory_json
from scripts.f01_build_plan import MAX_TOOL, SYSTEMS, llvm_reference


def compare_members(archive: tarfile.TarFile, doc: dict) -> int:
    prefix = doc["archive"].removesuffix(".tar.zst") + "/"
    aliases = doc["aliases"]
    pending = set(aliases)
    expected = {}
    for path, row in doc["members"].items():
        name = path.removeprefix("llvm/")
        while name in aliases:
            name = "bin/" + aliases[name]
        if expected.setdefault(name, row) != row:
            raise ValueError
    seen = set()
    total = 0
    for entry in archive:
        total += entry.size
        if not entry.name.startswith(prefix):
            continue
        name = entry.name[len(prefix):]
        if name in aliases:
            if name not in pending or not entry.issym() or entry.linkname != aliases[name]:
                raise ValueError
            pending.remove(name)
        elif name in expected:
            size, digest = expected[name]
            if name in seen or not entry.isfile() or entry.size != size:
                raise ValueError
            stream = archive.extractfile(entry)
            if stream is None:
                raise ValueError
            with stream:
                if hashlib.file_digest(stream, "sha256").hexdigest() != digest:
                    raise ValueError
            seen.add(name)
    if pending or seen != expected.keys() or total != doc["expanded_bytes"]:
        raise ValueError
    return len(seen)


def verify(stream: BinaryIO, doc: dict) -> int:
    with tempfile.TemporaryFile() as tmp:
        digest = hashlib.sha256()
        while chunk := stream.read(1024 * 1024):
            if tmp.tell() + len(chunk) > MAX_TOOL:
                raise ValueError
            digest.update(chunk)
            tmp.write(chunk)
        if digest.hexdigest() != doc["sha256"]:
            raise ValueError
        from compression import zstd

        tmp.seek(0)
        options = {zstd.DecompressionParameter.window_log_max: 30}
        try:
            with zstd.ZstdFile(tmp, options=options) as reader:
                with tarfile.open(fileobj=reader, mode="r|", bufsize=1024 * 1024) as archive:
                    return compare_members(archive, doc)
        except (zstd.ZstdError, tarfile.TarError, EOFError) as error:
            raise ValueError from error


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("system", choices=SYSTEMS)
    args = parser.parse_args()
    doc = llvm_reference(args.system)
    count = verify(sys.stdin.buffer, doc)
    return write_inventory_json({
        "archive_sha256": doc["sha256"], "regular_sources": count,
        "selected_bytes": sum(row[0] for row in doc["members"].values()),
        "execution_authorized": False, "isolation_verified": False,
        "attestation_verified": False,
    })


if __name__ == "__main__":
    try:
        exit_cli(main())
    except (ValueError, OSError, ImportError):
        exit_cli(report_error("Arquivo LLVM divergente ou leitura indisponível.", 1))
