"""Cross-check exported gh verification results. No exported JSON is a trust anchor."""

import base64
import hashlib
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
import json
import re
import struct
import sys
from typing import BinaryIO, Callable

from scripts import f01_build_plan as build
from scripts import f01_openmm_delivery as delivery
from scripts.cli_exit import exit_cli, report_error, write_inventory_json

PROJECT = "croquete1/BioLab-Workbench"
ISSUER = "https://token.actions.githubusercontent.com"
PREDICATE = "https://slsa.dev/provenance/v1"


@dataclass(frozen=True)
class Origin:
    repository: str
    repository_id: str
    owner_id: str

    def __post_init__(self) -> None:
        if (not re.fullmatch(r"[a-zA-Z0-9][a-zA-Z0-9-]{0,38}/[a-zA-Z0-9_][a-zA-Z0-9_.-]{0,99}",
                             self.repository)
                or any(not re.fullmatch("[1-9][0-9]{0,19}", value)
                       for value in (self.repository_id, self.owner_id))):
            raise ValueError

    def require_separate_owner(self, other: "Origin") -> None:
        if (self.repository_id == other.repository_id or self.owner_id == other.owner_id
                or self.repository.split("/")[0].lower() == other.repository.split("/")[0].lower()):
            raise ValueError

    def reference(self, workflow: str, revision: str) -> "Reference":
        return Reference(self.repository, self.repository_id, self.owner_id,
                         "refs/heads/main", workflow, revision)


LOCAL = Origin(PROJECT, "1487464566", "16768315")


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

    def verify_args(self) -> list[str]:
        fields = self.fields()
        return ["attestation", "verify", "artifact", "--repo", self.repository,
                "--deny-self-hosted-runners", "--cert-oidc-issuer", ISSUER,
                "--cert-identity", fields["subjectAlternativeName"],
                "--signer-digest", self.revision, "--source-ref", self.ref,
                "--source-digest", self.revision, "--predicate-type", PREDICATE,
                "--format", "json"]


def decode(data: bytes) -> object:
    return json.loads(data.decode("utf-8"), object_pairs_hook=build.unique_fields)


def timestamp(value: str) -> datetime:
    if not isinstance(value, str) or not re.fullmatch(
            r"[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}(?:\.[0-9]{1,6})?Z", value):
        raise ValueError
    return datetime.fromisoformat(value[:-1] + "+00:00")


def evidence(envelope: dict, result: dict) -> list[datetime]:
    signatures = envelope["signatures"]
    times = result["verifiedTimestamps"]
    if not isinstance(signatures, list) or not signatures or not isinstance(times, list) or not times:
        raise ValueError
    for signature in signatures:
        value = signature["sig"]
        if not isinstance(value, str) or not base64.b64decode(value, validate=True):
            raise ValueError
    return [timestamp(item["timestamp"]) for item in times]


def read_export(data: bytes, reference: Reference) -> tuple[dict, list[datetime], dict]:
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
                or result["verifiedIdentity"]["runnerEnvironment"] != "github-hosted"
                or any(cert.get(k) != v for k, v in reference.fields().items())):
            raise ValueError
        times = evidence(envelope, result)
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
    return statement, times, cert


def extract(data: bytes, reference: Reference) -> dict:
    return read_export(data, reference)[0]


def identifier(value: object) -> int:
    if type(value) is not int or value <= 0:
        raise ValueError
    return value


def selected_job(rows: list[dict], name: str, run_id: int, attempt: int, revision: str) -> dict:
    job, = [row for row in rows if row["name"] == name]
    if (identifier(job["run_id"]) != run_id or identifier(job["run_attempt"]) != attempt
            or job["head_sha"] != revision or job["status"] != "completed"
            or job["conclusion"] != "success" or job["runner_group_name"] != "GitHub Actions"):
        raise ValueError
    return job


SIGNER_STEPS = ("Set up job", "Verify immutable delivery", "Sign SLSA provenance", "Complete job")


def check_signer_steps(job: dict, times: list[datetime], received: datetime | None = None) -> None:
    """Check declared steps only. Names cannot authenticate commands or permissions."""
    steps = job.get("steps")
    if not isinstance(steps, list) or len(steps) != len(SIGNER_STEPS) or not times:
        raise ValueError("Incomplete signing sequence")
    previous = timestamp(job["started_at"])
    for number, (step, name) in enumerate(zip(steps, SIGNER_STEPS, strict=True), 1):
        if (not isinstance(step, dict) or identifier(step.get("number")) != number
                or step.get("name") != name or step.get("status") != "completed"
                or step.get("conclusion") != "success"):
            raise ValueError("Unexpected signing step")
        start, end = timestamp(step.get("started_at")), timestamp(step.get("completed_at"))
        if not previous <= start <= end <= timestamp(job["completed_at"]):
            raise ValueError("Invalid signing step window")
        if name == "Verify immutable delivery" and received is not None and not start <= received <= end:
            raise ValueError("Receipt outside delivery verification")
        if name == "Sign SLSA provenance" and not start <= min(times) <= max(times) <= end:
            raise ValueError("Attestation outside signing step")
        previous = end


def check_run(reference: Reference, cert: dict, times: list[datetime], run: dict, jobs: dict,
              names: tuple[str, str], runner_label: str) -> tuple[int, int]:
    """Cross-check a single attempt against its full jobs response, including chronology."""
    try:
        run_id = identifier(run["id"])
        attempt = identifier(run["run_attempt"])
        expected = f"https://github.com/{reference.repository}/actions/runs/{run_id}/attempts/{attempt}"
        if (not times or not all(names) or cert["runInvocationURI"] != expected or run["head_sha"] != reference.revision
                or run["path"] != ".github/workflows/" + reference.workflow
                or "refs/heads/" + run["head_branch"] != reference.ref
                or run["event"] != cert["buildTrigger"]
                or run["status"] != "completed" or run["conclusion"] != "success"):
            raise ValueError
        for repo in (run["repository"], run["head_repository"]):
            if (repo["full_name"] != reference.repository
                    or str(identifier(repo["id"])) != reference.repository_id
                    or str(identifier(repo["owner"]["id"])) != reference.owner_id):
                raise ValueError
        rows = jobs["jobs"]
        if (not isinstance(rows, list) or len(rows) != identifier(jobs["total_count"])
                or len({identifier(row["id"]) for row in rows}) != len(rows)):
            raise ValueError
        build_job, signer = (selected_job(rows, name, run_id, attempt, reference.revision)
                             for name in names)
        runners = identifier(build_job["runner_id"]), identifier(signer["runner_id"])
        if (runners[0] == runners[1] or build_job["labels"] != [runner_label]
                or signer["labels"] != ["ubuntu-24.04"]):
            raise ValueError
        check_signer_steps(signer, times)
        chronology = [timestamp(run["run_started_at"]), timestamp(build_job["started_at"]),
                      timestamp(build_job["completed_at"]), timestamp(signer["started_at"]),
                      min(times), max(times), timestamp(signer["completed_at"]),
                      timestamp(run["updated_at"])]
        if chronology != sorted(chronology):
            raise ValueError
        return runners
    except (TypeError, KeyError, IndexError) as error:
        raise ValueError from error


def check_transfer(record: dict, run: dict, job: dict, observed: dict,
                   name: str = "artifact") -> int:
    """Compare the raw artifact to the selected build window, never infer job ownership."""
    try:
        artifact_id = identifier(record["id"])
        source = record["workflow_run"]
        repo = run["repository"]
        url = f"https://api.github.com/repos/{repo['full_name']}/actions/artifacts/{artifact_id}"
        created = timestamp(record["created_at"])
        if (record["name"] != name or record["url"] != url or record["expired"] is not False
                or identifier(source["id"]) != run["id"]
                or identifier(source["repository_id"]) != repo["id"]
                or identifier(source["head_repository_id"]) != run["head_repository"]["id"]
                or source["head_sha"] != run["head_sha"] or source["head_branch"] != run["head_branch"]
                or identifier(record["size_in_bytes"]) != observed["bytes"]
                or record["digest"] != "sha256:" + observed["sha256"]
                or not timestamp(job["started_at"]) <= created <= timestamp(job["completed_at"])
                or timestamp(record["expires_at"]) <= timestamp(run["updated_at"])):
            raise ValueError
        return artifact_id
    except (TypeError, KeyError) as error:
        raise ValueError from error


def receipt(measured: dict, run_id: int, attempt: int, build_job: int, signer_job: int,
            artifact_id: int, received_at: str, *, repository: str = PROJECT) -> dict:
    """Bind the byte measurement to one handoff, not just to a shared digest."""
    for value in (run_id, attempt, build_job, signer_job, artifact_id):
        identifier(value)
    if build_job == signer_job:
        raise ValueError
    timestamp(received_at)
    body = {
        "schema": "f01-signer-receipt-v1", "repository": repository,
        "run_id": run_id, "attempt": attempt, "build_job": build_job, "signer_job": signer_job,
        "artifact_id": artifact_id, "received_at": received_at,
        "plan_sha256": measured["plan_sha256"], "sha256": measured["sha256"],
        "bytes": measured["bytes"],
    }
    if "manifest_sha256" in measured:
        digest = measured["manifest_sha256"]
        if not isinstance(digest, str) or not re.fullmatch("[0-9a-f]{64}", digest):
            raise ValueError("Invalid manifest digest")
        body.update(schema="f01-signer-receipt-v2", manifest_sha256=digest)
    encoded = json.dumps(body, sort_keys=True, separators=(",", ":")).encode("ascii")
    return {"name": "signer-receipt.json", "digest": {"sha256": build.fingerprint(body)},
            "content": base64.b64encode(encoded).decode("ascii")}


def measure_receipt(stream: BinaryIO, system: str, ids: list[int], *, origin: Origin = LOCAL) -> dict:
    # Never reopen a mutable path, accept a caller's digest or parse untrusted executables here.
    if len(ids) != 5:
        raise ValueError
    key = build.fingerprint(delivery.proposal(system))
    measured = build.measure(stream, key)
    now = datetime.now(timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z")
    return {"subject": {"name": "artifact", "digest": {"sha256": measured["sha256"]}},
            "byproduct": receipt(measured, *ids, received_at=now, repository=origin.repository),
            "attestation_verified": False, "producer_qualified": False,
            "immutable_transfer_verified": False,
            "execution_authorized": False, "redistribution_authorized": False}


def check_receipt(statement: dict, times: list[datetime], measured: dict, artifact_id: int,
                  run: dict, job: dict, signer: dict) -> None:
    try:
        byproducts = statement["predicate"]["runDetails"]["byproducts"]
        if not isinstance(byproducts, list) or len(byproducts) != 1:
            raise ValueError
        item = byproducts[0]
        body = decode(base64.b64decode(item["content"], validate=True))
        received = body["received_at"]
        check_signer_steps(signer, times, timestamp(received))
        expected = receipt(measured, run["id"], run["run_attempt"], job["id"],
                           signer["id"], artifact_id, received, repository=run["repository"]["full_name"])
        if item != expected:
            raise ValueError
    except (TypeError, KeyError) as error:
        raise ValueError from error


def profile(system: str, revision: str, origin: Origin = LOCAL) -> dict:
    return producer_profile("openmm", system, revision, origin, build.fingerprint(delivery.proposal(system)))


def producer_profile(candidate: str, system: str, revision: str, origin: Origin, plan_digest: str) -> dict:
    if system not in build.SYSTEMS:
        raise ValueError
    workflow = f"f01-{candidate}-{system}.yml"
    ref = origin.reference(workflow, revision)
    requirements = build.plan(candidate, system)["requirements"]
    return {"origin": vars(origin).copy(), "workflow": workflow, "revision": revision, "trigger": "workflow_dispatch",
            "jobs": {"build": requirements["runner"], "sign": "ubuntu-24.04"},
            "limits": requirements["limits"], "runs": 2,
            "plan_sha256": plan_digest,
            "verify_args": ref.verify_args(),
            "producer_qualified": False, "execution_authorized": False,
            "redistribution_authorized": False}


def compare(stream: BinaryIO, system: str, workflow: str, revision: str,
            names: tuple[str, str] | None = None, *, transfers: bool = False,
            receipts: bool = False, joint: bool = False, origin: Origin = LOCAL) -> dict:
    result = _read_pair(stream, system, workflow, revision, names, transfers=transfers,
                        receipts=receipts, joint=joint, origin=origin)
    if stream.read(1):
        raise ValueError
    return result


class ReviewStream:
    """Hash the original framing and payloads in the same pass as the parser."""

    def __init__(self, stream: BinaryIO):
        self.stream = stream
        self.digest = hashlib.sha256()

    def read(self, size: int) -> bytes:
        data = self.stream.read(size)
        self.digest.update(data)
        return data


@dataclass(frozen=True)
class Handoff:
    """Prepared internally from the pinned candidate contract."""
    candidate: str
    plan_sha256: str
    materials: list[dict]
    exports: list[dict]
    read: Callable[[BinaryIO, dict], dict]

    def observe(self, stream: BinaryIO, jobs: list[dict]) -> tuple[list[dict], list[str]]:
        if len(jobs) != 2:
            raise ValueError("Two build jobs required")
        measurements, manifests, comparable, isolation = [], [], [], set()
        for job in jobs:
            report = self.read(stream, job)
            manifest = report["manifest"]
            frames = manifest["frames"].copy()
            isolation.add(frames.pop("isolation-report"))
            comparable.append({**manifest, "frames": frames})
            manifests.append(build.fingerprint(manifest))
            measurements.append({"plan_sha256": self.plan_sha256, "sha256": next(iter(frames.values())),
                                 "bytes": report["primary_bytes"]})
        if comparable[0] != comparable[1] or len(isolation) != 2:
            raise ValueError("Inconsistent manifests or reused isolation evidence")
        return measurements, manifests


def check_cpu_window(elapsed_ms: int, cpu_usec: int, cpus: int, job: dict) -> None:
    """Conservative admission bound, not an estimate of instantaneous scheduler usage."""
    elapsed = identifier(elapsed_ms)
    if identifier(cpu_usec) > elapsed * 1000 * identifier(cpus):
        raise ValueError("CPU time exceeds measured window")
    duration = timestamp(job["completed_at"]) - timestamp(job["started_at"])
    if duration < timedelta(milliseconds=elapsed):
        raise ValueError("Measurement exceeds build job window")


def dispatch_actors(run: dict, *, private: bool) -> set[int]:
    try:
        if private and any(run[field]["private"] is not True for field in ("repository", "head_repository")):
            raise ValueError("Private OpenMM producer required")
        return {identifier(run[field]["id"]) for field in ("actor", "triggering_actor")}
    except (KeyError, TypeError) as exc:
        raise ValueError("Missing producer identity or visibility") from exc


def _read_pair(stream: BinaryIO | ReviewStream, system: str, workflow: str, revision: str,
            names: tuple[str, str] | None = None, *, transfers: bool = False,
            receipts: bool = False, joint: bool = False,
            origin: Origin = LOCAL, handoff: Handoff | None = None) -> dict:
    if (origin != LOCAL or handoff is not None) and not joint:
        raise ValueError
    if origin != LOCAL:
        origin.require_separate_owner(LOCAL)
    candidate = handoff.candidate if handoff else "openmm"
    key = handoff.plan_sha256 if handoff else build.fingerprint(delivery.proposal(system))
    if joint:
        config = producer_profile(candidate, system, revision, origin, key)
        if workflow != config["workflow"] or names != ("build", "sign") or not receipts:
            raise ValueError
    if receipts and not transfers:
        raise ValueError
    initiators: set[int] = set()
    signers = []
    if transfers and names is None:
        raise ValueError
    uploads = []
    reference = origin.reference(workflow, revision)
    if joint:
        records = handoff.exports if handoff else decode(build.metadata_frame(stream))
        if not isinstance(records, list) or len(records) != 2:
            raise ValueError
        exports = [read_export(json.dumps([row], allow_nan=False).encode(), reference) for row in records]
        # The registry returns attestations by digest, in no guaranteed run order.
        pending = {row[2]["runInvocationURI"]: row for row in exports}
        if len(pending) != 2:
            raise ValueError
        exports = []
    else:
        exports = [read_export(build.metadata_frame(stream), reference) for _ in range(2)]
    if names is not None:
        label = build.plan(candidate, system)["requirements"]["runner"]
        runners = set()
        for index in range(2):
            run = decode(build.metadata_frame(stream))
            jobs = decode(build.metadata_frame(stream))
            if joint:
                if not isinstance(run, dict) or run.get("event") != config["trigger"]:
                    raise ValueError
                if handoff or origin != LOCAL:
                    initiators.update(dispatch_actors(run, private=candidate == "openmm"))
                run_id, attempt = identifier(run.get("id")), identifier(run.get("run_attempt"))
                uri = f"https://github.com/{origin.repository}/actions/runs/{run_id}/attempts/{attempt}"
                if uri not in pending:
                    raise ValueError
                exports.append(pending.pop(uri))
            _, times, cert = exports[index]
            runners.update(check_run(reference, cert, times, run, jobs, names, label))
            if transfers:
                job = selected_job(jobs["jobs"], names[0], run["id"], run["run_attempt"], revision)
                if receipts:
                    signers.append(selected_job(jobs["jobs"], names[1], run["id"], run["run_attempt"], revision))
                if joint and len(jobs["jobs"]) != 2:
                    raise ValueError
                uploads.append((decode(build.metadata_frame(stream)), run, job))
        if len(runners) != 4:
            raise ValueError
    if handoff:
        observations, manifests = handoff.observe(stream, [job for _, _, job in uploads])
        details = {"manifest_sha256": manifests}
        materials = handoff.materials
    else:
        first, images = delivery.delivery(stream, system, key)
        second, _ = delivery.delivery(stream, system, key)
        observations = [first, second]
        details = {"images": images}
        materials = delivery.materials(system)
    ids = []
    if transfers:
        ids = [check_transfer(*upload, measured)
               for upload, measured in zip(uploads, observations, strict=True)]
        if len(set(ids)) != 2:
            raise ValueError
    if receipts:
        job_ids = {job["id"] for _, _, job in uploads} | {job["id"] for job in signers}
        if len(job_ids) != 4:
            raise ValueError
        for i, (statement, times, _) in enumerate(exports):
            _, run, job = uploads[i]
            measurement = observations[i]
            if handoff is not None:
                measurement = {**measurement, "manifest_sha256": manifests[i]}
            check_receipt(statement, times, measurement, ids[i], run, job, signers[i])
    statements = [row[0] for row in exports]
    result = build.check_pair(statements, observations, key, materials,
                              run_repository=origin.repository, with_receipt=receipts)
    return {**result, "origin": vars(origin).copy(), "transfer_records_match": transfers, "artifact_ids": ids,
            **details, "receipt_fields_match": receipts, "initiator_ids": sorted(initiators),
            "run_ids": [run["id"] for _, run, _ in uploads],
            "job_ids": sorted(job_ids) if receipts else [],
            "runner_ids": sorted(runners) if names is not None else [],
            "immutable_transfer_verified": False, "run_records_match": names is not None,
            "exported_identity_fields_match": True, "producer_qualified": False,
            "independent_producers_verified": False, "final_linkage_verified": False,
            "redistribution_authorized": False}


def four_builds(stream: BinaryIO, revision: str, origin: Origin, *,
                windows: tuple[Origin, str] | None = None) -> dict:
    """Check two fixed-order pairs against identities supplied outside the evidence."""
    origin.require_separate_owner(LOCAL)
    if windows is not None:
        windows[0].require_separate_owner(LOCAL)
        windows[0].require_separate_owner(origin)
    suppliers = {"linux-x64": (origin, revision), "windows-x64": windows or (origin, revision)}
    evidence = ReviewStream(stream)
    pairs = {}
    for system, (supplier, commit) in suppliers.items():
        workflow = profile(system, commit, supplier)["workflow"]
        pairs[system] = _read_pair(evidence, system, workflow, commit, ("build", "sign"),
                                   transfers=True, receipts=True, joint=True, origin=supplier)
        pairs[system]["revision"] = commit
    if stream.read(1):
        raise ValueError
    for field, count in (("run_ids", 4), ("artifact_ids", 4), ("job_ids", 8), ("runner_ids", 8)):
        if len({value for pair in pairs.values() for value in pair[field]}) != count:
            raise ValueError
    return {"review_sha256": evidence.digest.hexdigest(),
            "revision": revision if windows is None else None,
            "separate_supplier_records": windows is not None,
            "independent_producers_verified": False,
            "pairs": pairs, "distinct_run_records": 4,
            "attestation_verified": False, "final_linkage_verified": False,
            "independent_review_verified": False, "producer_qualified": False,
            "immutable_transfer_verified": False, "execution_authorized": False,
            "redistribution_authorized": False}


def main() -> int:
    args = sys.argv
    origin = LOCAL
    if args[1:2] == ["--split-suppliers"]:
        if len(args) != 10:
            raise ValueError
        linux = Origin(*args[2:5])
        windows = Origin(*args[6:9])
        return write_inventory_json(four_builds(sys.stdin.buffer, args[5], linux,
                                                windows=(windows, args[9])))
    if args[1:2] == ["--external"]:
        if len(args) < 6 or args[5] not in ("--profile", "--joint-receipts", "--measure-receipt", "--four-builds"):
            raise ValueError
        origin = Origin(*args[2:5])
        origin.require_separate_owner(LOCAL)
        args = [args[0], *args[5:]]
    if len(args) == 3 and args[1] == "--four-builds":
        return write_inventory_json(four_builds(sys.stdin.buffer, args[2], origin))
    if len(args) == 4 and args[1] in ("--profile", "--joint-receipts"):
        system, revision = args[2:]
        config = profile(system, revision, origin)
        if args[1] == "--profile":
            return write_inventory_json(config)
        return write_inventory_json(compare(sys.stdin.buffer, system, config["workflow"], revision,
                                            ("build", "sign"), transfers=True, receipts=True, joint=True, origin=origin))
    if args[1:2] == ["--measure-receipt"]:
        if len(args) != 8 or any(not re.fullmatch(r"[1-9][0-9]{0,19}", v) for v in args[3:]):
            raise ValueError
        return write_inventory_json(measure_receipt(sys.stdin.buffer, args[2],
                                                    [int(v) for v in args[3:]], origin=origin))
    if origin != LOCAL:
        raise ValueError
    names = None
    receipts = len(sys.argv) == 7 and sys.argv[4] == "--receipts"
    transfers = receipts or (len(sys.argv) == 7 and sys.argv[4] == "--transfers")
    if len(sys.argv) == 7 and sys.argv[4] in ("--runs", "--transfers", "--receipts"):
        names = (sys.argv[5], sys.argv[6])
    elif len(sys.argv) != 4:
        raise ValueError
    return write_inventory_json(compare(sys.stdin.buffer, *sys.argv[1:4], names=names,
                                        transfers=transfers, receipts=receipts))


if __name__ == "__main__":
    try:
        exit_cli(main())
    except (OSError, ValueError, RecursionError, OverflowError, struct.error):
        exit_cli(report_error("Identidade, declaração ou entrega divergente.", 1))
