"""Conferir os arquivos conda publicados com os jobs da matriz RDKit."""
import argparse
import hashlib
import json
from pathlib import Path
import re

# Ordem no lote: núcleo comum (cp313) seguido pelo binding cp315 por sistema.
ROWS = (
    ("linux-64/librdkit-2026.09.3-h61648e3_0.conda", "140307052525",
     "25ade50557eaf2f08e89072a96798a1a860543ebc2328658118be564fde8257d",
     "edd93f470fcdcb947fa0ed0a6b5290619cf40abe432804dfafcc90ac406641ea"),
    ("linux-64/rdkit-2026.09.3-py315h3591770_0.conda", "140307052651",
     "52fbcbb87a1081a24e16e4953d21eec8897fbdda54656514528492cb446cf250",
     "1b0330428475c1a05f137508428f9c4d1ea624a6b07a0e1ff5dc8e68bafc22e4"),
    ("win-64/librdkit-2026.09.3-h1f2d52e_0.conda", "116",
     "09b514c5b583494a3c3681e914387d05323ce67b39d44fb59365b18cc5845a4e",
     "0181a801ebe152f3c42af25c6fcaa62107f5ace82195788df3a75d22f272b256"),
    ("win-64/rdkit-2026.09.3-py315h5b87cfc_0.conda", "148",
     "04b2e843829d730638e55c4f757b915195cb3f316de00b15004b134b03b94003",
     "69beeca9592937ddba64151787da0eeaac358f74b76656167e489fdba349dddb"),
)


def inspection(log: bytes, path: str) -> str:
    lines = [line.partition(b"Z ")[2].replace(b"\\", b"/") for line in log.splitlines()]
    matches = []
    for i, line in enumerate(lines):
        if line != path.encode() or i + 3 >= len(lines):
            continue
        if not re.fullmatch(rb"-+", lines[i + 1]) or not lines[i + 2].startswith(b"-- Size: "):
            continue
        match = re.fullmatch(rb"-- SHA256: ([0-9a-f]{64})", lines[i + 3])
        if match:
            matches.append(match[1].decode())
    if len(matches) != 1:
        raise ValueError("Inspeção ausente ou ambígua")
    return matches[0]


def verify(row: tuple[str, str, str, str], log: bytes, archive: bytes) -> dict:
    path, job, pinned_log, digest = row
    if (hashlib.sha256(log).hexdigest() != pinned_log
            or hashlib.sha256(archive).hexdigest() != digest or inspection(log, path) != digest):
        raise ValueError("Arquivo ou log divergente")
    return {"path": path, "job_or_log": job, "sha256": digest, "bytes": len(archive)}


def read(path: Path, limit: int) -> bytes:
    with path.open("rb") as stream:
        data = stream.read(limit + 1)
    if len(data) > limit:
        raise ValueError("Entrada excessiva")
    return data


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory", type=Path)
    folder = parser.parse_args().directory
    matched = [verify(row, read(folder / (row[1] + ".log"), 2_000_000),
                      read(folder / row[0], 24_000_000)) for row in ROWS]
    print(json.dumps(dict(matched=matched, attestation_verified=False, execution="NOT_RUN")))
