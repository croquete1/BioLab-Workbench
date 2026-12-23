"""Conferir duas amostras fixadas de OpenMM sem abrir a carga instalável."""

from dataclasses import dataclass
import hashlib
import io
import json
import sys
import tarfile
from typing import BinaryIO
import zipfile

from scripts.cli_exit import exit_cli, report_error, write_inventory_json
from scripts.f01_build_plan import unique_fields

MAX_INFO = 8 * 1024 * 1024


@dataclass(frozen=True)
class Sample:
    name: str
    size: int
    sha256: str
    inventory_sha256: str


SAMPLES = {
    "linux-x64": Sample(
        "linux-64/openmm-8.6.1-py312h5a97af1_0.conda", 14233152,
        "c07b936e74f972c47f143691b1a575bff683741882e9d4abf85bb306b4bbce8d",
        "b5c36b56705654966939afbe454592402d14d4caebf0558f5a9a6449060c7b07"),
    "windows-x64": Sample(
        "win-64/openmm-8.6.1-py312h6844119_0.conda", 12422377,
        "9804556f6ac64cb82b32362397d5948d69213962204feed4c1c344fff9cca2b8",
        "e922f5ee8754fb9ad710b66523b687507d55f65fe9a7c4dcecc84aed91984841"),
}


def inventory(info: bytes, sample: Sample) -> dict:
    if len(info) > MAX_INFO:
        raise ValueError
    with tarfile.open(fileobj=io.BytesIO(info), mode="r:") as archive:
        def read(name: str) -> bytes:
            member, = [entry for entry in archive if entry.name == name]
            if not member.isfile() or not 0 < member.size <= MAX_INFO:
                raise ValueError
            with archive.extractfile(member) as source:
                return source.read()

        files = read("info/files")
        if hashlib.sha256(files).hexdigest() != sample.inventory_sha256:
            raise ValueError
        index = json.loads(read("info/index.json"), object_pairs_hook=unique_fields)
    paths = files.decode("utf-8").splitlines()
    return {"package": sample.name, "bytes": sample.size, "sha256": sample.sha256,
            "inventory_sha256": sample.inventory_sha256, "entries": len(paths),
            "maps": [path for path in paths if path.lower().endswith(".map")],
            "pme": [path for path in paths if "OpenMMPME" in path],
            "cuda": [dep for dep in index["depends"] if dep.startswith("cuda-version ")],
            "producer_qualified": False, "attestation_verified": False,
            "immutable_transfer_verified": False, "execution_authorized": False,
            "redistribution_authorized": False}


def inspect(stream: BinaryIO, system: str) -> dict:
    sample = SAMPLES[system]
    data = stream.read(sample.size + 1)
    if len(data) != sample.size or hashlib.sha256(data).hexdigest() != sample.sha256:
        raise ValueError
    # Só interpretar metadados após conferir a totalidade dos bytes fixados.
    from compression import zstd

    stem = sample.name.split("/")[1].removesuffix(".conda")
    try:
        with zipfile.ZipFile(io.BytesIO(data)) as package:
            with package.open(f"info-{stem}.tar.zst") as compressed:
                with zstd.ZstdFile(compressed) as source:
                    return inventory(source.read(MAX_INFO + 1), sample)
    except zstd.ZstdError as error:
        raise ValueError from error


if __name__ == "__main__":
    try:
        system, = sys.argv[1:]
        exit_cli(write_inventory_json(inspect(sys.stdin.buffer, system)))
    except ImportError:
        exit_cli(report_error("É necessário Python com compression.zstd.", 1))
    except (ValueError, KeyError, OSError, EOFError, tarfile.TarError, zipfile.BadZipFile):
        exit_cli(report_error("Amostra ou inventário divergente.", 1))
