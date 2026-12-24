"""Replay six synthetic receipts offline. An extra pinned signature grants no authority."""
import argparse
import base64
import hashlib
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile

from scripts import f01_qualification as q, f01_posix as posix, f01_posix_disk as disk
from scripts.f01_posix_image import APPLIANCE_SHA256

producer = q.prep.producer
build = q.prep.build
OWNER = producer.LOCAL.owner_id
ED25519_SPKI = bytes.fromhex("302a300506032b6570032100")
OPENSSL = Path("C:/Program Files/Git/usr/bin/openssl.exe" if os.name == "nt" else "/usr/bin/openssl")


def binary(value: str, length: int) -> bytes:
    data = base64.b64decode(value, validate=True)
    if len(data) != length or base64.b64encode(data).decode("ascii") != value:
        raise ValueError("Non-canonical field")
    return data


def verify(message: bytes, public: str, signature: str, *, pin: str | None = None) -> str:
    key = binary(public, 44)
    sig = binary(signature, 64)
    digest = hashlib.sha256(key).hexdigest()
    if not key.startswith(ED25519_SPKI) or (pin is not None and digest != pin):
        raise ValueError("Unexpected signing key")
    env = {"LC_ALL": "C"}
    if os.name == "nt":
        env["SystemRoot"] = os.environ["SystemRoot"]
    with tempfile.TemporaryDirectory(prefix="f01-verify-") as directory:
        for name, data in (("public", key), ("message", message), ("signature", sig)):
            with (Path(directory) / name).open("xb") as target:
                target.write(data)
        subprocess.run(
            [str(OPENSSL), "pkeyutl", "-verify", "-pubin", "-keyform", "DER", "-inkey", "public",
             "-rawin", "-in", "message", "-sigfile", "signature"],
            env=env, cwd=directory, check=True, timeout=10, stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
        )
    return digest


def verify_witness(proof: dict, witness: tuple[str, str], digest: str, *,
                   production_owner: str | None = None) -> dict[str, str]:
    owner, pin = witness
    if (not re.fullmatch("[1-9][0-9]{0,19}", owner) or owner in (OWNER, production_owner)
            or not re.fullmatch("[0-9a-f]{64}", pin) or set(proof) != {"public_key", "signature"}):
        raise ValueError("Invalid witness")
    domain = "f01-handoff-witness-v1" if production_owner else "f01-witness-v1"
    message = f"{domain} {owner} {pin} {digest}\n".encode("ascii")
    try:
        verify(message, proof["public_key"], proof["signature"], pin=pin)
    except subprocess.SubprocessError as exc:
        raise ValueError("Witness signature unavailable or invalid") from exc
    return {"domain": domain, "declared_owner_id": owner, "spki_sha256": pin}


def metrics(report: dict, system: str) -> None:
    observed = report["observed"]
    stream = report["runner_storage"]
    total = q.sandbox.BUILD_SCRATCH
    if (observed["cancellation_verified"] is not True or producer.identifier(observed["load_seconds_min"]) != 20
            or producer.identifier(observed["passes"]) < 20
            or producer.identifier(stream["isolated_stream_bytes"]) != total
            or producer.identifier(stream["verified_runner_bytes"]) != total
            or stream["sandbox_access"] is not False or stream["filesystem_capacity_verified"] is not False):
        raise ValueError("Incomplete load or stream")
    if system == "windows-x64":
        if (observed["job_limits_read_back"] is not True or observed["disk_capacity_verified"] is not True
                or observed["overflow_rejected"] is not True or observed["compiler"] != "cpython"
                or producer.identifier(observed["quota_verified_bytes"]) != total or "posix_storage" in report):
            raise ValueError("Incomplete Windows report")
        return
    tree = stream["mediated_tree"]
    data = report["posix_storage"]
    if (observed["cgroup_verified"] is not True or observed["disk_capacity_verified"] is not False
            or tree["output_sha256"] != posix.OUTPUT or tree["native_mount"] is not False
            or data["schema"] != "f01-posix-v2" or data["docker_bind"] is not False
            or data["execution_authorized"] is not False or data["compiler"] != "mawk-dump"
            or data["compiler_sha256"] != posix.OUTPUT or producer.identifier(data["virtual_disk_bytes"]) != disk.SIZE
            or data["cxx_compiler"] != "g++-13" or data["cxx_manifest_sha256"] != posix.CXX
            or producer.identifier(data["cxx_passes"]) != 2
            or producer.identifier(data["usable_bytes"]) != total or producer.identifier(data["recovered_bytes"]) != total
            or not all(data[key] is True for key in ("ext4_in_guest", "remount_verified", "enospc_verified"))
            or not total <= producer.identifier(data["distinct_blocks_verified_bytes"]) <= disk.SIZE
            or not all(total <= producer.identifier(data[k]) <= 2 * disk.SIZE for k in ("read_bytes", "written_bytes"))
            or not producer.identifier(data["flushes"]) <= producer.identifier(data["requests"]) <= disk.MAX_REQUESTS
            or producer.identifier(data["pipe_payload_bytes"]) > (
                data["read_bytes"] + data["written_bytes"] + disk.wire.LENGTH.size * data["requests"])
            or producer.identifier(data["elapsed_ms"]) > 3_600_000
            or producer.identifier(data["transfer_ms"]) > min(data["elapsed_ms"], posix.TIMEOUT * 1000)
            or producer.identifier(data["cpu_usage_usec"]) > 3_600_000_000 * q.sandbox.BUILD_CPUS
            or producer.identifier(data["memory_peak_bytes"]) > q.sandbox.BUILD_MEMORY
            or data["appliance_sha256"] != APPLIANCE_SHA256):
        raise ValueError("Incomplete Linux report")


def check(item: dict, pr: int, base: str, head: str, merge: str) -> dict:
    run, jobs, report = item["run"], item["jobs"], item["report"]
    candidate, system = item["candidate"], item["system"]
    runners = q.check_probe_pair(candidate, system, head, run, jobs)
    pull, = run["pull_requests"]
    if (producer.identifier(pull["number"]) != pr or pull["base"]["sha"] != base or pull["head"]["sha"] != head
            or pull["base"]["ref"] != "main" or run["head_branch"] != pull["head"]["ref"]):
        raise ValueError("Unexpected pull request")
    profile = q.prep.contract(candidate, system, merge, producer.LOCAL)
    if (report["revision"] != merge or report["contract_sha256"] != build.fingerprint(profile)
            or report["workflow"] != profile["producer"]["workflow"]
            or build.fingerprint(report["limits_required"]) != build.fingerprint(profile["requirements"]["limits"])
            or report["private_required"] is not profile["private_required"]
            or report["producer_owner_id"] != OWNER or report["receipt_owner_id"] != OWNER
            or any(report[k] is not False for k in ("execution_authorized", "producer_qualified",
                                                   "independent_signer_verified"))):
        raise ValueError("Unexpected probe contract or claim")
    metrics(report, system)
    ordered = [producer.selected_job(jobs["jobs"], name, run["id"], 1, head) for name in ("probe", "receipt")]
    times = [run["run_started_at"], *(job[k] for job in ordered for k in ("started_at", "completed_at")),
             run["updated_at"]]
    timestamps = [producer.timestamp(t) for t in times]
    if timestamps != sorted(timestamps):
        raise ValueError("Invalid job chronology")
    digest = build.fingerprint(report)
    message = f"f01-synthetic-v1 {producer.LOCAL.repository_id} {merge} {run['id']} 1 {digest}\n"
    key = verify(message.encode("ascii"), item["public_key"], item["signature"])
    return {"candidate": candidate, "system": system, "report_sha256": digest, "run_id": run["id"],
            "job_ids": [producer.identifier(job["id"]) for job in ordered], "runner_ids": list(runners),
            "key_sha256": key}


def audit(document: dict, pr: int, base: str, head: str, merge: str, *, witness: tuple[str, str] | None = None) -> dict:
    producer.identifier(pr)
    revisions = (base, head, merge)
    if len(set(revisions)) != 3 or not all(re.fullmatch("[0-9a-f]{40}", sha) for sha in revisions):
        raise ValueError("Invalid revisions")
    expected = {(c, s) for c in q.prep.EVIDENCE for s in build.SYSTEMS}
    commit, entries = document["commit"], document["entries"]
    if (commit["sha"] != merge or [p["sha"] for p in commit["parents"]] != [base, head]
            or not isinstance(entries, list) or len(entries) != len(expected)
            or {(row["candidate"], row["system"]) for row in entries} != expected):
        raise ValueError("Incomplete profile matrix or unexpected integration")
    results = [check(entry, pr, base, head, merge) for entry in entries]
    keys = {row["key_sha256"] for row in results}
    if (len(keys) != len(expected)
            or len({row["run_id"] for row in results}) != len(expected)
            or any(len({v for row in results for v in row[field]}) != 2 * len(expected)
                   for field in ("job_ids", "runner_ids"))):
        raise ValueError("Repeated key, run, job, runner or inconsistent appliance")
    bundle = {"schema": "f01-synthetic-matrix-v1", "repository": vars(producer.LOCAL).copy(),
              "pull_request": pr, "base": base, "head": head, "integration": merge,
              "records": sorted(results, key=lambda row: (row["candidate"], row["system"]))}
    digest = build.fingerprint(bundle)
    countersigner = None
    if witness is not None:
        if witness[1] in keys:
            raise ValueError("Reused receipt key")
        countersigner = verify_witness(document["witness"], witness, digest)
    elif "witness" in document:
        raise ValueError("Witness anchor required outside bundle")
    return {"bundle": bundle, "bundle_sha256": digest, "receipt_signatures_verified": len(results),
            "countersigner": countersigner, "pinned_countersignature_verified": countersigner is not None,
            "independent_signer_verified": False,
            "producer_qualified": False, "attestation_verified": False, "execution_authorized": False}


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("pr", type=int)
    for field in ("base", "head", "merge"):
        parser.add_argument(field)
    parser.add_argument("--witness", nargs=2, metavar=("OWNER_ID", "SPKI_SHA256"))
    args = parser.parse_args()
    try:
        record = producer.decode(build.read_small(sys.stdin.buffer))
        result = audit(record, args.pr, args.base, args.head, args.merge,
                       witness=tuple(args.witness) if args.witness else None)
        print(json.dumps(result, sort_keys=True))
    except (ValueError, KeyError, TypeError, RecursionError, OSError, subprocess.SubprocessError):
        parser.error("Recibos, perfil, assinatura ou verificador inválidos")


if __name__ == "__main__":
    main()
