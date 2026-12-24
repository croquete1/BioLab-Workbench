"""Recheck exported DSSE bundles against measured bytes using a pinned, offline GitHub CLI."""
from contextlib import contextmanager
import hashlib
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile
from typing import BinaryIO, Iterator

from scripts import f01_build_plan as build, f01_producer as producer

# Executables in the signed cli/cli v2.108.0 amd64 archives, never supplied by a producer.
VERIFIERS = {
    "win32": (Path("C:/Program Files/GitHub CLI/gh.exe"),
              "0f91a3524706cd8dd4842ba269d972952683e5380dbf73c86330195e7a6e8cab"),
    "linux": (Path("/usr/bin/gh"),
              "2b97bfda7384af0f6015b4dbe90e5179e85d875e0f074d83b29a38c62ac11bba"),
}


class FirstFrame:
    """Copy the first payload as it is inspected. Exclude its length and all later frames."""

    def __init__(self, source: BinaryIO, output: BinaryIO):
        self.source = source
        self.output = output
        self.remaining: int | None = None

    def read(self, size: int) -> bytes:
        if self.remaining is None:
            if size != 8:
                raise ValueError("Missing subject frame")
            self.remaining = build.frame_length(self.source, build.MAX_ARTIFACT)
            return self.remaining.to_bytes(8, "big")
        if not 0 <= size <= build.MAX_ARTIFACT:
            raise ValueError("Unexpected read length")
        data = self.source.read(size)
        if self.remaining:
            if len(data) > self.remaining or self.output.write(data) != len(data):
                raise ValueError("Subject capture failed")
            self.remaining -= len(data)
        return data


def _check_file(path: Path, sha256: str, size: int | None = None) -> None:
    if path.is_symlink() or not path.is_file() or (size is not None and path.stat().st_size != size):
        raise ValueError("Unexpected verification file")
    with path.open("rb") as source:
        if hashlib.file_digest(source, "sha256").hexdigest() != sha256:
            raise ValueError("Verification digest mismatch")


def _environment(directory: Path) -> dict[str, str]:
    env = {"HOME": str(directory), "GH_CONFIG_DIR": str(directory / "config"),
           "GH_HOST": "github.com", "GH_NO_UPDATE_NOTIFIER": "1",
           "GH_NO_EXTENSION_UPDATE_NOTIFIER": "1", "GH_PROMPT_DISABLED": "1"}
    if os.name == "nt":
        env.update(SystemRoot=os.environ["SystemRoot"], USERPROFILE=str(directory))
    return env


def _verified_fields(row: dict) -> str:
    result = row["verificationResult"]
    return build.fingerprint({"envelope": row["attestation"]["bundle"]["dsseEnvelope"],
                              "statement": result["statement"], "certificate": result["signature"]["certificate"],
                              "timestamps": result["verifiedTimestamps"],
                              "runner": result["verifiedIdentity"]["runnerEnvironment"]})


def verify_one(directory: Path, reference: producer.Reference, row: dict, root_sha256: str) -> str:
    executable, expected = VERIFIERS[sys.platform]
    _check_file(executable, expected)
    _check_file(directory / "root.jsonl", root_sha256)
    bundle = row["attestation"]["bundle"]
    data = json.dumps(bundle, separators=(",", ":"), allow_nan=False).encode("ascii")
    if len(data) > build.MAX_INPUT or not isinstance(bundle, dict):
        raise ValueError("Invalid bundle")
    target = directory / "bundle.jsonl"
    with target.open("xb") as file:
        file.write(data + b"\n")
    command = [str(executable), *reference.verify_args(), "--bundle", target.name,
               "--custom-trusted-root", "root.jsonl"]
    try:
        result = subprocess.run(command, cwd=directory, env=_environment(directory), timeout=60, check=True,
                                stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)
    except subprocess.SubprocessError as exc:
        raise ValueError("Offline verification failed") from exc
    finally:
        target.unlink()
    if len(result.stdout) > 4 * build.MAX_INPUT:
        raise ValueError("Oversized verification result")
    producer.read_export(result.stdout, reference)
    actual, = producer.decode(result.stdout)
    digest = _verified_fields(actual)
    if _verified_fields(row) != digest:
        raise ValueError("Export does not match the verified bundle")
    return digest


def verify_pair(directory: Path, reference: producer.Reference, rows: list[dict],
                measured: dict, root_sha256: str) -> dict:
    if len(rows) != 2:
        raise ValueError("Two attestations required")
    subject = directory / "artifact"
    _check_file(subject, measured["sha256"], measured["bytes"])
    digests = [verify_one(directory, reference, row, root_sha256) for row in rows]
    _check_file(subject, measured["sha256"], measured["bytes"])
    runs = {row["verificationResult"]["signature"]["certificate"]["runInvocationURI"].split("/attempts/")[0]
            for row in rows}
    if len(set(digests)) != 2 or len(runs) != 2:
        raise ValueError("Duplicate run or attestation")
    return {"schema": "f01-offline-sigstore-v1", "verified_bundles": 2, "root_sha256": root_sha256,
            "verifier_sha256": VERIFIERS[sys.platform][1], "subject_sha256": measured["sha256"],
            "verified_fields_sha256": sorted(digests)}


def require_private_root(data: bytes) -> None:
    """Restrict the independently pinned file to GitHub's private Sigstore instance."""
    if len(data.splitlines()) != 1:
        raise ValueError("Expected one private root")
    root = producer.decode(data)
    if (not isinstance(root, dict) or set(root) != {"mediaType", "certificateAuthorities", "timestampAuthorities"}
            or root["mediaType"] != "application/vnd.dev.sigstore.trustedroot+json;version=0.1"
            or not isinstance(root["timestampAuthorities"], list) or not root["timestampAuthorities"]
            or not isinstance(root["certificateAuthorities"], list) or not root["certificateAuthorities"]
            or any(not isinstance(ca, dict) or ca.get("uri") != "fulcio.githubapp.com"
                   for ca in root["certificateAuthorities"])):
        raise ValueError("Expected GitHub private Sigstore root")


@contextmanager
def workspace(evidence: producer.ReviewStream, pin: str, *, private: bool = False) -> Iterator[Path]:
    if sys.platform not in VERIFIERS or not re.fullmatch("[0-9a-f]{64}", pin):
        raise ValueError("Unsupported verifier or root")
    data = build.metadata_frame(evidence)
    if hashlib.sha256(data).hexdigest() != pin or not data.strip():
        raise ValueError("Unknown trust root")
    if private:
        require_private_root(data)
    with tempfile.TemporaryDirectory(prefix="f01-verify-") as directory:
        path = Path(directory)
        with (path / "root.jsonl").open("xb") as file:
            file.write(data)
        yield path
