"""Cross-check exported gh verification results. No exported JSON is a trust anchor."""

import base64
from dataclasses import dataclass
import json
import re
import struct
import sys
from typing import BinaryIO

from scripts import f01_build_plan as build
from scripts import f01_openmm_delivery as delivery
from scripts.cli_exit import exit_cli, report_error, write_inventory_json

PROJECT = "croquete1/BioLab-Workbench"
ISSUER = "https://token.actions.githubusercontent.com"
PREDICATE = "https://slsa.dev/provenance/v1"


@dataclass(frozen=True)
class Reference:
    repository: str
    repository_id: str
    owner_id: str
    ref: str
    workflow: str
    revision: str

    def fields(self) -> dict[str, str]:
        if (not re.fullmatch(r"[a-zA-Z0-9_-]+\.ya?ml", self.workflow)
                or not re.fullmatch("[0-9a-f]{40}", self.revision)):
            raise ValueError
        url = "https://github.com/" + self.repository
        identity = f"{url}/.github/workflows/{self.workflow}@{self.ref}"
        return {
            "issuer": ISSUER, "runnerEnvironment": "github-hosted",
            "sourceRepositoryURI": url, "sourceRepositoryIdentifier": self.repository_id,
            "sourceRepositoryOwnerIdentifier": self.owner_id,
            "sourceRepositoryOwnerURI": url.rsplit("/", 1)[0],
            "sourceRepositoryRef": self.ref, "sourceRepositoryDigest": self.revision,
            "buildConfigURI": identity, "buildConfigDigest": self.revision,
            "subjectAlternativeName": identity, "buildSignerURI": identity,
            "buildSignerDigest": self.revision,
        }


def decode(data: bytes) -> object:
    return json.loads(data.decode("utf-8"), object_pairs_hook=build.unique_fields)


def extract(data: bytes, reference: Reference) -> dict:
    entries = decode(data)
    if not isinstance(entries, list) or len(entries) != 1:
        raise ValueError
    try:
        record = entries[0]
        result = record["verificationResult"]
        cert = result["signature"]["certificate"]
        statement = result["statement"]
        envelope = record["attestation"]["bundle"]["dsseEnvelope"]
        if (not isinstance(cert, dict) or not isinstance(statement, dict)
                or envelope["payloadType"] != "application/vnd.in-toto+json"
                or not envelope["signatures"] or not result["verifiedTimestamps"]
                or result["verifiedIdentity"]["runnerEnvironment"] != "github-hosted"
                or any(cert.get(k) != v for k, v in reference.fields().items())):
            raise ValueError
        payload = decode(base64.b64decode(envelope["payload"], validate=True))
        run = statement["predicate"]["runDetails"]["metadata"]["invocationId"]
        prefix = f"https://github.com/{reference.repository}/actions/runs/"
        if (not isinstance(payload, dict) or build.fingerprint(payload) != build.fingerprint(statement)
                or statement["_type"] != "https://in-toto.io/Statement/v1"
                or statement["predicateType"] != PREDICATE
                or not isinstance(run, str) or not run.startswith(prefix)
                or not re.fullmatch(r"[1-9][0-9]*/attempts/[1-9][0-9]*", run[len(prefix):])
                or cert["runInvocationURI"] != run):
            raise ValueError
    except (TypeError, KeyError, IndexError) as error:
        raise ValueError from error
    return statement


def compare(stream: BinaryIO, system: str, workflow: str, revision: str) -> dict:
    reference = Reference(PROJECT, "1487464566", "16768315", "refs/heads/main", workflow, revision)
    key = build.fingerprint(delivery.proposal(system))
    statements = [extract(build.metadata_frame(stream), reference) for _ in range(2)]
    observations = [delivery.delivery(stream, system, key)[0] for _ in range(2)]
    if stream.read(1):
        raise ValueError
    result = build.check_pair(statements, observations, key, delivery.materials(system))
    return {**result, "exported_identity_fields_match": True, "producer_qualified": False,
            "independent_producers_verified": False, "final_linkage_verified": False,
            "redistribution_authorized": False}


def main() -> int:
    if len(sys.argv) != 4:
        raise ValueError
    return write_inventory_json(compare(sys.stdin.buffer, *sys.argv[1:]))


if __name__ == "__main__":
    try:
        exit_cli(main())
    except (OSError, ValueError, RecursionError, OverflowError, struct.error):
        exit_cli(report_error("Identidade, declaração ou entrega divergente.", 1))
