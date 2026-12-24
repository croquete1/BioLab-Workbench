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

from scripts import check_ci_protection as ci
from scripts import f01_qualification as q, f01_posix as posix, f01_posix_disk as disk
from scripts.f01_posix_image import APPLIANCE_SHA256

producer = q.prep.producer
build = q.prep.build
OWNER = producer.LOCAL.owner_id
ED25519_SPKI = bytes.fromhex("302a300506032b6570032100")
OPENSSL = Path("C:/Program Files/Git/usr/bin/openssl.exe" if os.name == "nt" else "/usr/bin/openssl")
ENVIRONMENTS_ID = 465863737
PROBE_IDS = {
    ("rdkit", "linux-x64"): 465931607, ("rdkit", "windows-x64"): 465931591,
    ("molstar", "linux-x64"): 465931593, ("molstar", "windows-x64"): 465931594,
    ("openmm", "linux-x64"): 465931595, ("openmm", "windows-x64"): 465931592,
}
RUST_VERSIONS = ("1.100.1", "1.90.0", "1.89.0")
CHECKOUT = "actions/checkout@" + ci.ACTION_PINS["checkout"]
SETUP = "actions/setup-python@" + ci.ACTION_PINS["setup-python"]
START = ["Set up job", "Run " + CHECKOUT, "Run " + SETUP]
END = ["Post Run " + SETUP, "Post Run " + CHECKOUT, "Complete job"]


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
            or producer.identifier(data["usable_bytes"]) != total
            or producer.identifier(data["recovered_bytes"]) != total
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
    if system == "linux-x64":
        data = report["posix_storage"]
        producer.check_cpu_window(data["elapsed_ms"], data["cpu_usage_usec"], q.sandbox.BUILD_CPUS, ordered[0])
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


def check_sequence(job: dict, names: list[str], *, skip: str | None = None) -> None:
    if not isinstance(job["steps"], list):
        raise ValueError("Missing steps")
    previous = 0
    for step, name in zip(job["steps"], names, strict=True):
        if (producer.identifier(step["number"]) <= previous or step["name"] != name
                or step["status"] != "completed" or step["conclusion"] != ("skipped" if name == skip else "success")):
            raise ValueError("Unexpected job step")
        previous = step["number"]


def check_profile_steps(entry: dict) -> None:
    candidate, system = entry["candidate"], entry["system"]
    platform = system.removesuffix("-x64")
    name = f"F01 probe {candidate} {system}"
    jobs = entry["jobs"]["jobs"]
    if (producer.identifier(entry["run"]["workflow_id"]) != PROBE_IDS[candidate, system]
            or entry["run"]["name"] != name or any(job["workflow_name"] != name for job in jobs)):
        raise ValueError("Unexpected profile workflow")
    command = f"Run python -m scripts.f01_qualification {candidate} {system}"
    steps = [*START, command, "Run python -m unittest tests.test_f01_qualification tests.test_f01_producer"]
    if platform == "linux":
        steps.append("Run " + q.PULL)
    steps.extend(["Run python -m scripts.f01_sandbox " + platform, command + " --limits", *END])
    for job in jobs:
        expected = steps if job["name"] == "probe" else ["Set up job", "Sign synthetic digest only", "Complete job"]
        check_sequence(job, expected)


def check_environments(record: dict, run_id: int, head: str, branch: str) -> None:
    run, jobs = record["run"], record["jobs"]
    if (producer.identifier(run["workflow_id"]) != ENVIRONMENTS_ID or run["name"] != "F01 synthetic environments"
            or run["path"] != ".github/workflows/f01-environments.yml"
            or producer.identifier(run["id"]) != run_id or producer.identifier(run["run_attempt"]) != 1
            or run["status"] != "completed" or run["conclusion"] != "success"
            or producer.identifier(jobs["total_count"]) != 2 or len(jobs["jobs"]) != 2):
        raise ValueError("Unexpected environment run")
    image = "Obter imagem Ubuntu da fixture"
    names = [*START, "Confirmar runtime e registar imagem", image, "Provar isolamento sintético", *END]
    for label in ("ubuntu-24.04", "windows-2025"):
        job = producer.selected_job(jobs["jobs"], f"synthetic ({label})", run_id, 1, head)
        if job["labels"] != [label] or job["workflow_name"] != run["name"] or job["head_branch"] != branch:
            raise ValueError("Unexpected environment job")
        check_sequence(job, names, skip=image if label == "windows-2025" else None)


def check_ci(snapshot: dict, ids: tuple[int, int], entries: list[dict],
             pr: int, base: str, head: str, merge: str) -> dict:
    validation, environments = snapshot["validation"], snapshot["environments"]
    branch = ci.check_branch(entries[0]["run"]["head_branch"])
    docs_id, env_id = map(producer.identifier, ids)
    ci.check_ruleset(snapshot["ruleset"])
    ci.check_run(validation["run"], head, docs_id, 1, expected_event="pull_request", expected_branch=branch)
    ci.check_jobs(validation["jobs"], head, docs_id, 1, expected_branch=branch, expected_versions=RUST_VERSIONS,
                  f01=True)
    check_environments(environments, env_id, head, branch)
    for entry in entries:
        check_profile_steps(entry)
    jobs = set()
    runs = set()
    runners = set()
    checkouts = set()
    origin = producer.LOCAL
    for record in [*entries, validation, environments]:
        run = record["run"]
        pull, = run["pull_requests"]
        if (run["id"] in runs or run["event"] != "pull_request" or run["head_sha"] != head
                or run["head_branch"] != branch or producer.identifier(pull["number"]) != pr):
            raise ValueError("Inconsistent CI run or branch")
        runs.add(run["id"])
        for side, repo, revision, ref in (("head", run["head_repository"], head, branch),
                                          ("base", run["repository"], base, "main")):
            if (pull[side]["sha"] != revision or pull[side]["ref"] != ref
                    or str(producer.identifier(pull[side]["repo"]["id"])) != origin.repository_id
                    or repo["full_name"] != origin.repository
                    or str(producer.identifier(repo["id"])) != origin.repository_id
                    or str(producer.identifier(repo["owner"]["id"])) != origin.owner_id):
                raise ValueError("Unexpected CI repository")
        for job in record["jobs"]["jobs"]:
            key = producer.identifier(job["id"])
            if key in jobs or job["head_branch"] != branch:
                raise ValueError("Repeated CI job or unexpected branch")
            jobs.add(key)
            if job["name"] == ci.SMOKE:
                continue
            runner = producer.identifier(job["runner_id"])
            if runner in runners or job["runner_group_name"] != "GitHub Actions":
                raise ValueError("Repeated or unexpected CI runner")
            runners.add(runner)
            if job["name"] != "receipt":
                checkouts.add(key)
    ci.check_observations(snapshot["checkout"], checkouts, merge)
    evidence = {"ci": snapshot, "entries": sorted(entries, key=lambda row: (row["candidate"], row["system"]))}
    return {"validation_id": docs_id, "environments_id": env_id, "checked_out_jobs": sorted(checkouts),
            "upstream_smoke": "skipped", "snapshot_sha256": build.fingerprint(evidence)}


def audit(document: dict, pr: int, base: str, head: str, merge: str, *, witness: tuple[str, str] | None = None,
          ci_runs: tuple[int, int] | None = None) -> dict:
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
    if ci_runs is not None:
        bundle["ci"] = check_ci(document["ci"], ci_runs, entries, pr, base, head, merge)
        bundle["schema"] = "f01-synthetic-matrix-ci-v1"
    elif "ci" in document:
        raise ValueError("CI run selection required outside bundle")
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
    parser.add_argument("--ci", nargs=2, type=int, metavar=("VALIDATION_RUN", "ENVIRONMENTS_RUN"))
    args = parser.parse_args()
    try:
        record = producer.decode(build.read_small(sys.stdin.buffer))
        result = audit(record, args.pr, args.base, args.head, args.merge,
                       witness=tuple(args.witness) if args.witness else None,
                       ci_runs=tuple(args.ci) if args.ci else None)
        print(json.dumps(result, sort_keys=True))
    except (ValueError, KeyError, TypeError, RecursionError, OSError, subprocess.SubprocessError):
        parser.error("Recibos, perfil, assinatura ou verificador inválidos")


if __name__ == "__main__":
    main()
