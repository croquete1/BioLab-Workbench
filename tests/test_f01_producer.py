"""Synthetic exports exercise consistency only. No signatures are generated."""

import base64
import hashlib
import io
import json
import unittest
from unittest.mock import patch

from scripts import f01_producer as producer
from scripts import f01_preflight as prep
from tests.test_f01_openmm_delivery import frame, sample, statements_for
from tests.test_f01_staging import example as staging_example
from tests.test_f01_viewer_pair import package as viewer_package
from tests.test_f01_artifact_smoke import _wheel_bytes

REF = producer.Reference(producer.PROJECT, "1487464566", "16768315", "refs/heads/main",
                         "example.yml", "a" * 40)


def export(statement):
    cert = REF.fields()
    cert["runInvocationURI"] = statement["predicate"]["runDetails"]["metadata"]["invocationId"]
    cert["buildTrigger"] = "workflow_dispatch"
    envelope = {"payloadType": "application/vnd.in-toto+json", "signatures": [{"sig": "dGVzdA=="}],
                "payload": base64.b64encode(json.dumps(statement).encode()).decode()}
    return {"attestation": {"bundle": {"dsseEnvelope": envelope}},
            "verificationResult": {"verifiedTimestamps": [{"timestamp": "2026-01-01T10:03:00Z"}],
                                   "verifiedIdentity": {"runnerEnvironment": "github-hosted"},
                                   "signature": {"certificate": cert}, "statement": statement}}


def encoded(record):
    return json.dumps([record]).encode()


def attempt(number, system):
    repo = {"id": int(REF.repository_id), "full_name": REF.repository, "owner": {"id": int(REF.owner_id)}}
    shared = {"head_sha": REF.revision, "status": "completed", "conclusion": "success", "run_attempt": 1}
    run = {**shared, "actor": {"id": 701}, "triggering_actor": {"id": 702},
           "id": number, "repository": repo, "head_repository": repo,
           "path": ".github/workflows/" + REF.workflow, "head_branch": "main",
           "event": "workflow_dispatch", "run_started_at": "2026-01-01T10:00:00Z",
           "updated_at": "2026-01-01T10:05:00Z"}
    jobs = []
    for index, name in enumerate(("build", "sign")):
        jobs.append({**shared, "id": number * 10 + index, "name": name, "run_id": number,
                     "runner_id": number * 100 + index, "runner_group_name": "GitHub Actions",
                     "labels": ["ubuntu-24.04" if index == 1 or system == "linux-x64" else "windows-2025"],
                     "started_at": f"2026-01-01T10:0{index*2}:00Z",
                     "completed_at": f"2026-01-01T10:0{index*2+2}:00Z"})
    windows = (("02:00", "02:05"), ("02:05", "02:40"), ("02:40", "03:50"), ("03:50", "04:00"))
    names = ("Set up job", "Verify immutable delivery", "Sign SLSA provenance", "Complete job")
    jobs[1]["steps"] = [
        {"name": step, "number": i, "status": "completed", "conclusion": "success",
         "started_at": f"2026-01-01T10:{start}Z", "completed_at": f"2026-01-01T10:{end}Z"}
        for i, (step, (start, end)) in enumerate(zip(names, windows, strict=True), 1)]
    return run, {"total_count": 2, "jobs": jobs}


def artifact_record(n, artifact):
    return {
        "id": n, "name": "artifact", "size_in_bytes": len(artifact),
        "digest": "sha256:" + hashlib.sha256(artifact).hexdigest(),
        "url": f"https://api.github.com/repos/{REF.repository}/actions/artifacts/{n}",
        "expired": False, "created_at": "2026-01-01T10:01:00Z",
        "expires_at": "2026-01-02T10:01:00Z",
        "workflow_run": {
            "id": n, "head_sha": REF.revision, "head_branch": "main",
            "repository_id": int(REF.repository_id),
            "head_repository_id": int(REF.repository_id),
        },
    }


class ProducerTests(unittest.TestCase):
    def _exercise_handoff(self, contract, raw, artifact):
        config = contract["producer"]
        origin = producer.Origin(**config["origin"])
        ref = origin.reference(config["workflow"], config["revision"])
        measured = producer.build.measure(io.BytesIO(artifact), config["plan_sha256"])

        def delivery(n, **changes):
            limits = contract["requirements"]
            metrics = {"elapsed_ms": 1000, "cpu_usage_usec": 1234, "memory_peak_bytes": 1000000,
                       "scratch_peak_bytes": 999999, "processes_peak": 2, "gpu_count": 0}
            restrictions = {k: limits[k] for k in ("network", "secrets", "source", "workspace", "privileged", "limits")}
            report = {"schema": "f01-isolation-v1", "contract_sha256": producer.build.fingerprint(contract),
                      "artifact_sha256": measured["sha256"], "run_id": n, "run_attempt": 1,
                      "build_job": n*10, "runner_id": n*100, "restrictions": restrictions,
                      "metrics": {**metrics, **changes}}
            return raw.replace(frame(b"isolation-report"), frame(json.dumps(report).encode()))

        first, other = delivery(1), delivery(2)

        metadata, exports = [], []
        for n, statement in enumerate(statements_for(contract["system"], artifact), 1):
            run, jobs = attempt(n, contract["system"])
            repo = {"id": int(origin.repository_id), "full_name": origin.repository, "private": True,
                    "owner": {"id": int(origin.owner_id)}}
            run.update(repository=repo, head_repository=repo, path=".github/workflows/" + ref.workflow)
            upload = artifact_record(n, artifact)
            upload["url"] = upload["url"].replace(producer.PROJECT, origin.repository)
            upload["workflow_run"].update(repository_id=repo["id"], head_repository_id=repo["id"])
            metadata.extend((run, jobs, upload))
            definition = statement["predicate"]["buildDefinition"]
            definition["externalParameters"] = {"plan_sha256": config["plan_sha256"]}
            definition["resolvedDependencies"] = contract["materials"]
            details = statement["predicate"]["runDetails"]
            details["metadata"]["invocationId"] = details["metadata"]["invocationId"].replace(
                producer.PROJECT, origin.repository)
            signed = prep.measure_delivery(io.BytesIO((first, other)[n-1]), contract, jobs["jobs"][0])
            details["byproducts"] = [producer.receipt(signed, n, 1, n*10, n*10+1, n,
                                                     "2026-01-01T10:02:30Z", repository=origin.repository)]
            row = export(statement)
            row["verificationResult"]["signature"]["certificate"].update(ref.fields())
            exports.append(row)

        def prefix():
            return b"".join(frame(json.dumps(doc).encode()) for doc in (exports[::-1], *metadata))

        proof = prefix() + first + other
        result = prep.handoff(io.BytesIO(proof), contract)
        with self.assertRaises(ValueError):
            prep.measure_delivery(io.BytesIO(first), contract, {})
        for jobs in (metadata[1], metadata[4]):
            signer = jobs["jobs"][1]
            steps = signer["steps"]
            checkout = dict(steps[1], name="Run actions/checkout")
            for invalid in (None, [], [checkout], steps[:2] + [checkout] + steps[2:],
                            [steps[0], checkout, *steps[2:]], steps[:2] + steps[3:], steps[::-1]):
                with patch.dict(signer, steps=invalid), self.assertRaises(ValueError):
                    prep.handoff(io.BytesIO(prefix() + first + other), contract)
            for index, change in (
                    (0, {"number": True}), (1, {"number": 1}), (2, {"number": 4}),
                    (1, {"status": "in_progress"}), (2, {"conclusion": "skipped"}),
                    (3, {"conclusion": "failure"}), (0, {"started_at": "2026-01-01T10:01:59Z"}),
                    (1, {"completed_at": "2026-01-01T10:02:29Z"}),
                    (2, {"started_at": "2026-01-01T10:02:39Z"}),
                    (2, {"started_at": "2026-01-01T10:03:01Z"}),
                    (3, {"completed_at": "2026-01-01T10:04:01Z"})):
                with patch.dict(steps[index], change), self.assertRaises(ValueError):
                    prep.handoff(io.BytesIO(prefix() + first + other), contract)
            with patch.dict(signer), self.assertRaises(ValueError):
                del signer["steps"]
                prep.handoff(io.BytesIO(prefix() + first + other), contract)
        original = exports[0]
        legacy = json.loads(json.dumps(original["verificationResult"]["statement"]))
        legacy["predicate"]["runDetails"]["byproducts"] = [
            producer.receipt(measured, 1, 1, 10, 11, 1, "2026-01-01T10:02:30Z", repository=origin.repository)]
        exports[0] = export(legacy)
        exports[0]["verificationResult"]["signature"]["certificate"].update(ref.fields())
        with self.assertRaises(ValueError):
            prep.handoff(io.BytesIO(prefix() + first + other), contract)
        exports[0] = original
        for altered in (first + delivery(2, elapsed_ms=1100),
                        (first + other).replace(frame(b"sbom"), frame(b"other-sbom"))):
            with self.assertRaises(ValueError):
                prep.handoff(io.BytesIO(prefix() + altered), contract)
        with self.assertRaises(ValueError):
            prep.measure_delivery(io.BytesIO(first + b"x"), contract, metadata[1]["jobs"][0])
        for change in ({"elapsed_ms": 1, "cpu_usage_usec": 3600000000}, {"elapsed_ms": 120001}):
            with self.assertRaisesRegex(ValueError, "window"):
                prep.measure_delivery(io.BytesIO(delivery(1, **change)), contract, metadata[1]["jobs"][0])
        with patch.object(producer, "receipt", wraps=producer.receipt) as make:
            prep.handoff(io.BytesIO(proof), contract)
            self.assertEqual([call.args[0]["manifest_sha256"] for call in make.call_args_list],
                             result["manifest_sha256"])
        self.assertTrue(result["measurements_match"] and result["receipt_fields_match"])
        self.assertEqual(len(set(result["manifest_sha256"])), 2)
        self.assertEqual(result["measurement"], measured)
        self.assertEqual(result["binding"]["evidence_sha256"], hashlib.sha256(proof).hexdigest())
        for key in ("producer_qualified", "rights_confirmed", "attestation_verified",
                    "execution_authorized", "independent_signer_verified", "pinned_countersignature_verified"):
            self.assertIs(result[key], False)
        root = b"fixture trust root"
        if contract["private_required"]:
            fixture = {"mediaType": "application/vnd.dev.sigstore.trustedroot+json;version=0.1",
                       "certificateAuthorities": [{"uri": "fulcio.githubapp.com"}],
                       "timestampAuthorities": [{"fixture": True}]}
            root = json.dumps(fixture).encode()
            public = root.replace(b"fulcio.githubapp.com", b"https://fulcio.sigstore.dev")
            mixed = dict(fixture, certificateAuthorities=[*fixture["certificateAuthorities"],
                                                         {"uri": "https://fulcio.sigstore.dev"}])
            for bad in (public, root + b"\n" + public, json.dumps(mixed).encode(),
                        root.replace(b"fulcio.githubapp.com", b"fulcio.githubapp.com.example"),
                        json.dumps(dict(fixture, tlogs=[{"fixture": True}])).encode(),
                        json.dumps(dict(fixture, mediaType="unknown")).encode(),
                        json.dumps(dict(fixture, certificateAuthorities=[])).encode(),
                        json.dumps(dict(fixture, timestampAuthorities=[])).encode()):
                with self.assertRaisesRegex(ValueError, "private"), patch.object(prep.sigstore, "verify_one") as verify:
                    prep.handoff(io.BytesIO(frame(bad) + proof), contract, sigstore_root=hashlib.sha256(bad).hexdigest())
                verify.assert_not_called()
        pin = hashlib.sha256(root).hexdigest()
        with patch.object(prep.sigstore, "verify_one", side_effect=["a"*64, "b"*64]) as verify_one:
            checked = prep.handoff(io.BytesIO(frame(root) + proof), contract, sigstore_root=pin)
        self.assertEqual(verify_one.call_count, 2)
        self.assertEqual(checked["sigstore"]["subject_sha256"], measured["sha256"])
        self.assertEqual(checked["binding"]["schema"], "f01-handoff-sigstore-v1")
        self.assertNotEqual(result["binding_sha256"], checked["binding_sha256"])
        self.assertFalse(checked["producer_qualified"] or checked["execution_authorized"])
        self.assertFalse(verify_one.call_args.args[0].exists())
        with patch.object(prep.sigstore, "verify_one", side_effect=["a"*64, ValueError]) as verify_one:
            with self.assertRaises(ValueError):
                prep.handoff(io.BytesIO(frame(root) + proof), contract, sigstore_root=pin)
            self.assertFalse(verify_one.call_args.args[0].exists())
        for bad in (proof + b"x", proof[:-1], prefix() + first + first, prefix() + other + first,
                    prefix() + first + other.replace(frame(b"sbom"), frame(b"different-sbom"))):
            with self.assertRaises(ValueError):
                prep.handoff(io.BytesIO(bad), contract)
        for change in ({"processes_peak": True}, {"scratch_peak_bytes": 10*1024**3+1},
                       {"elapsed_ms": 3600001}, {"memory_peak_bytes": 0}, {"gpu_count": 1}):
            with self.assertRaises(ValueError):
                prep.handoff(io.BytesIO(prefix() + first + delivery(2, **change)), contract)
        with patch.dict(metadata[2], size_in_bytes=len(artifact) + 1), self.assertRaises(ValueError):
            prep.handoff(io.BytesIO(prefix() + first + other), contract)
        for uid in ("701", "702"):
            with self.assertRaisesRegex(ValueError, "Signatário"):
                prep.handoff(io.BytesIO(proof), contract, witness=(uid, "a"*64))
        if contract["private_required"]:
            with patch.dict(repo, private=False), self.assertRaises(ValueError):
                prep.handoff(io.BytesIO(prefix() + first + other), contract)
        witness = frame(b'{"public_key":"fixture","signature":"fixture"}')
        with self.assertRaises(ValueError):
            prep.handoff(io.BytesIO(proof + witness), contract, witness=(origin.owner_id, "a"*64))
        with patch("scripts.f01_receipts.verify") as verify:
            signed = prep.handoff(io.BytesIO(proof + witness), contract, witness=("999", "a"*64))
            verify.assert_called_once_with(
                f"f01-handoff-witness-v1 999 {'a'*64} {result['binding_sha256']}\n".encode(),
                "fixture", "fixture", pin="a"*64)
            self.assertTrue(signed["pinned_countersignature_verified"])
            self.assertFalse(signed["producer_qualified"] or signed["execution_authorized"])

    def _exercise_contract(self, candidate, system):
        origin = producer.Origin("independent/external", "102", "103")
        contract = prep.contract(candidate, system, REF.revision, origin)
        self.assertFalse(contract["producer"]["producer_qualified"])
        self.assertEqual(contract["producer"]["jobs"]["build"], contract["requirements"]["runner"])
        self.assertEqual(contract["producer"]["plan_sha256"], producer.build.fingerprint(contract["profile"]))
        payloads = [name.encode() for name in contract["frames"]]
        if candidate == "openmm":
            payloads[0] = b"".join(map(frame, sample(system)))
        elif candidate == "molstar":
            payloads[0] = viewer_package()
        else:
            platform = system.removesuffix("-x64")
            binary, link_map = sample(system)[:2]
            path = "rdkit/module." + ("pyd" if platform == "windows" else "so")
            payloads[0] = _wheel_bytes(extra=(path, binary, 0o100644), platform=platform)
            payloads[1] = frame(link_map)
            payloads[3] = json.dumps(staging_example(system)).encode()
        root = hashlib.sha256(payloads[0]).hexdigest()
        documents = {hashlib.sha256(data).hexdigest(): data for data in (b"license", b"notice", b"rights")}
        child = "b" * 64
        node = {"license": list(documents)[0], "notice": list(documents)[1],
                "rights": list(documents)[2], "dependencies": [child],
                "materials": [row["uri"] for row in contract["materials"]]}
        record = {"contract_sha256": producer.build.fingerprint(contract), "root": root,
                  "components": {root: node, child: {**node, "dependencies": []}}}
        if candidate == "molstar":
            index = prep.viewer.viewer.index()
            react = index["node_modules/react"]
            react["notices"] = {"package/LICENSE": node["notice"]}
            mocked = patch.object(prep.viewer.viewer, "index", return_value=index)
            mocked.start()
            self.addCleanup(mocked.stop)
            component = producer.build.fingerprint(react)
            record["components"][component] = {**node, "dependencies": []}
            node["dependencies"].append(component)
        if candidate == "openmm":
            _, reports = prep.native.delivery(io.BytesIO(frame(payloads[0])), system, "a" * 64)
            for role, report in reports.items():
                deps = [child] if role == "core" else [reports["core"]["sha256"]]
                record["components"][report["sha256"]] = {**node, "dependencies": deps}
                node["dependencies"].append(report["sha256"])
        if candidate == "rdkit":
            image = hashlib.sha256(binary).hexdigest()
            record["components"][image] = {**node, "dependencies": [child]}
            node["dependencies"] = [image]
            imports = prep.wheel_inventory(payloads[0], system)[path]["imports"]
            objects = prep.native.link_objects(system, link_map, binary)
            row = {"sha256": image, "map_sha256": hashlib.sha256(link_map).hexdigest(),
                   "imports": dict.fromkeys(imports, child), "objects": dict.fromkeys(objects, child)}
            payloads[2] = json.dumps({path: row}).encode()
            for key, wrong in (("imports", {}), ("objects", {}), ("map_sha256", child), ("sha256", child)):
                invalid = json.dumps({path: {**row, key: wrong}}).encode()
                with self.assertRaises(ValueError):
                    prep.rdkit_frames(io.BytesIO(frame(payloads[0]) + frame(payloads[1]) + frame(invalid)),
                                      contract, record)
        previous = frame(json.dumps(record).encode()) + b"".join(
            frame(data) for data in payloads + [documents[k] for k in sorted(documents)])
        with self.assertRaises(ValueError):
            prep.inspect(io.BytesIO(previous), contract)
        for key in record["components"]:
            binding = prep.rights_record(record, key)
            documents[producer.build.fingerprint(binding)] = json.dumps(
                binding, sort_keys=True, separators=(",", ":")).encode("ascii")
        body = b"".join(frame(data) for data in payloads + [documents[k] for k in sorted(documents)])
        raw = frame(json.dumps(record).encode()) + body
        report = prep.inspect(io.BytesIO(raw), contract)
        self.assertEqual(report["primary_bytes"], len(payloads[0]))
        self._exercise_handoff(contract, raw, payloads[0])
        with patch.dict(record["components"][child], rights=node["notice"]), self.assertRaises(ValueError):
            prep.inspect_graph(record, contract)
        node["rights"], original_rights = node["notice"], node["rights"]
        with self.assertRaises(ValueError):
            prep.inspect(io.BytesIO(frame(json.dumps(record).encode()) + body), contract)
        node["rights"] = original_rights
        self.assertEqual(report["manifest_sha256"], producer.build.fingerprint(report["manifest"]))
        if candidate == "molstar":
            record["components"][component]["notice"] = node["license"]
            with self.assertRaisesRegex(ValueError, "aviso"):
                prep.inspect(io.BytesIO(frame(json.dumps(record).encode()) + body), contract)
            record["components"][component]["notice"] = node["notice"]
            mocked.stop()
        if candidate == "openmm":
            plugin = record["components"][reports["cpu"]["sha256"]]
            plugin["dependencies"] = [child]
            with self.assertRaisesRegex(ValueError, "OpenMM"):
                prep.inspect(io.BytesIO(frame(json.dumps(record).encode()) + body), contract)
            plugin["dependencies"] = [reports["core"]["sha256"]]
        for field in ("rights_confirmed", "attestation_verified", "composition_verified",
                      "producer_qualified", "execution_authorized", "redistribution_authorized"):
            self.assertIs(report[field], False)
        for bad in (raw[:-1], raw + b"x", raw[:-1] + b"!", raw.replace(payloads[0], b"x" * len(payloads[0]), 1)):
            with self.assertRaises(ValueError):
                prep.inspect(io.BytesIO(bad), contract)
        other = next(s for s in producer.build.SYSTEMS if s != system)
        with self.assertRaises(ValueError):
            prep.inspect(io.BytesIO(raw), prep.contract(candidate, other, REF.revision, origin))
        for key, value in (("dependencies", []), ("dependencies", ["c"*64]), ("license", None),
                           ("materials", ["unknown"]), ("materials", [])):
            original = node[key]
            node[key] = value
            with self.assertRaises(ValueError):
                prep.inspect_graph(record, contract)
            node[key] = original

    def test_receipt_manifest_and_clock(self):
        measured = {"plan_sha256": "a"*64, "sha256": "b"*64, "bytes": 100}
        ids = (1, 1, 10, 11, 1, "2026-01-01T10:02:30Z")
        v1 = producer.receipt(measured, *ids)
        v2 = producer.receipt(dict(measured, manifest_sha256="c"*64), *ids)
        self.assertNotEqual(v1, v2)
        self.assertNotEqual(v2, producer.receipt(dict(measured, manifest_sha256="d"*64), *ids))
        self.assertEqual(json.loads(base64.b64decode(v2["content"]))["schema"], "f01-signer-receipt-v2")
        for invalid in ("", None, "A"*64, "b"*63):
            with self.assertRaises(ValueError):
                producer.receipt(dict(measured, manifest_sha256=invalid), *ids)
        job = attempt(1, "linux-x64")[1]["jobs"][0]
        producer.check_cpu_window(120000, 240000000, 2, job)
        for elapsed, cpu in ((1, 3600000000), (1, 2001), (120001, 1), (True, 1), (1, False)):
            with self.assertRaises(ValueError):
                producer.check_cpu_window(elapsed, cpu, 2, job)

    def test_own_inventory_requires_exact_tree_and_origin(self):
        expected = prep.contract("rdkit", "linux-x64", REF.revision, producer.LOCAL)
        repo = {"full_name": producer.PROJECT, "id": 1487464566, "owner": {"id": 16768315},
                "default_branch": "main"}
        commit = {"sha": REF.revision, "commit": {"tree": {"sha": "c" * 40}}}
        branch = {"protected": True, "name": "main", "commit": commit}
        tree = {"sha": "c" * 40, "truncated": False, "tree": []}
        snapshot = {"repository": repo, "branch": branch, "tree": tree}
        report = prep.own_inventory(expected, snapshot)
        self.assertIsNone(report["workflow_blob"])
        entry = {"path": report["path"], "type": "blob", "mode": "100644", "sha": "d" * 40}
        tree["tree"].append(entry)
        report = prep.own_inventory(expected, snapshot)
        self.assertEqual(report["workflow_blob"], entry["sha"])
        self.assertFalse(report["producer_qualified"] or report["execution_authorized"])
        for obj, key, wrong in ((tree, "truncated", True), (tree, "sha", "b"*40), (repo, "id", 1),
                                (branch, "protected", False), (commit, "sha", "e"*40),
                                (entry, "mode", "120000"), (tree, "tree", [entry, entry])):
            original = obj[key]
            obj[key] = wrong
            with self.assertRaises(ValueError):
                prep.own_inventory(expected, snapshot)
            obj[key] = original

    def test_synthetic_exports_cannot_qualify(self):
        for system in producer.build.SYSTEMS:
            for candidate in prep.EVIDENCE:
                with self.subTest(candidate=candidate, system=system):
                    self._exercise_contract(candidate, system)
            artifact = b"".join(map(frame, sample(system)))
            a, b = [frame(encoded(export(row))) for row in statements_for(system, artifact)]
            pair = frame(artifact) * 2
            data = a + b + pair

            def check(value):
                return producer.compare(io.BytesIO(value), system, REF.workflow, REF.revision)

            result = check(data)
            self.assertTrue(result["exported_identity_fields_match"])
            for field in ("execution_authorized", "attestation_verified", "producer_qualified",
                          "final_linkage_verified", "redistribution_authorized"):
                self.assertIs(result[field], False)
            for wrong in (a + a + pair, data[:-1], data + b"x", data[:-1] + b"!",
                          a + b + frame(artifact.replace(b"out", b"alt")) * 2):
                with self.assertRaises(ValueError):
                    check(wrong)

    def test_attempt_binding(self):
        for system in producer.build.SYSTEMS:
            artifact = b"".join(map(frame, sample(system)))
            prefix = b"".join(frame(encoded(export(s))) for s in statements_for(system, artifact))

            def check(records):
                metadata = b"".join(frame(json.dumps(row).encode()) for row in records)
                stream = io.BytesIO(prefix + metadata + frame(artifact) * 2)
                return producer.compare(stream, system, REF.workflow, REF.revision, ("build", "sign"))

            records = [*attempt(1, system), *attempt(2, system)]
            self.assertTrue(check(records)["run_records_match"])
            for index, key, value in (
                (0, "run_attempt", 2), (0, "head_sha", "b" * 40), (0, "event", "pull_request"),
                (1, "total_count", 3), (2, "head_branch", "other"), (2, "id", True),
                (4, "labels", ["self-hosted"]), (4, "completed_at", "2026-01-01T10:04:00Z"),
                (4, "labels", [producer.build.plan("openmm", system)["requirements"]["runner"], "self-hosted"]),
                (5, "labels", ["ubuntu-24.04", "self-hosted"]), (5, "labels", ["windows-2025"]),
                (5, "runner_id", 100), (5, "runner_id", 201), (5, "conclusion", "failure"),
                (5, "started_at", "2026-01-01T10:03:01Z"), (5, "name", "build"),
            ):
                rows = [*attempt(1, system), *attempt(2, system)]
                [*rows, *rows[1]["jobs"]][index][key] = value
                with self.subTest(key=key, value=value), self.assertRaises(ValueError):
                    check(rows)

    def test_raw_artifacts_must_match_each_attempt_and_signed_bytes(self):
        for system in producer.build.SYSTEMS:
            artifact = b"".join(map(frame, sample(system)))
            prefix = b"".join(frame(encoded(export(s))) for s in statements_for(system, artifact))

            def upload(n):
                run, jobs = attempt(n, system)
                record = artifact_record(n, artifact)
                return run, jobs, record

            def check(second):
                rows = [*upload(1), *second]
                metadata = b"".join(frame(json.dumps(row).encode()) for row in rows)
                stream = io.BytesIO(prefix + metadata + frame(artifact) * 2)
                return producer.compare(stream, system, REF.workflow, REF.revision,
                                        ("build", "sign"), transfers=True)

            result = check(upload(2))
            self.assertEqual(result["artifact_ids"], [1, 2])
            self.assertTrue(result["transfer_records_match"])
            for field in ("immutable_transfer_verified", "attestation_verified",
                          "execution_authorized", "producer_qualified"):
                self.assertIs(result[field], False)
            for field, value in (("name", "artifact.zip"), ("expired", True), ("expired", 0),
                                 ("digest", "sha256:" + "0" * 64), ("size_in_bytes", True),
                                 ("created_at", "2026-01-01T10:02:01Z"),
                                 ("expires_at", "2026-01-01T10:04:59Z"), ("url", "other"),
                                 ("workflow_run", upload(1)[2]["workflow_run"])):
                second = upload(2)
                second[2][field] = value
                with self.subTest(field=field), self.assertRaises(ValueError):
                    check(second)
            repeated = upload(2)
            repeated[2].update(id=1, url=upload(1)[2]["url"])
            with self.assertRaises(ValueError):
                check(repeated)

    def test_receipt_requires_the_actual_signer_job_and_measured_bytes(self):
        for system in producer.build.SYSTEMS:
            raw = b"".join(map(frame, sample(system)))
            statements = statements_for(system, raw)
            metadata = []
            for n, statement in enumerate(statements, 1):
                run, jobs = attempt(n, system)
                record = artifact_record(n, raw)
                metadata.extend((run, jobs, record))
                measured = producer.build.measure(io.BytesIO(raw),
                    producer.build.fingerprint(producer.delivery.proposal(system)))
                item = producer.receipt(measured, n, 1, n*10, n*10+1, n, "2026-01-01T10:02:30Z")
                statement["predicate"]["runDetails"]["byproducts"] = [item]

            def check():
                prefix = b"".join(frame(encoded(export(s))) for s in statements)
                info = b"".join(frame(json.dumps(row).encode()) for row in metadata)
                stream = io.BytesIO(prefix + info + frame(raw) * 2)
                return producer.compare(stream, system, REF.workflow, REF.revision,
                                        ("build", "sign"), transfers=True, receipts=True)

            result = check()
            self.assertTrue(result["receipt_fields_match"])
            self.assertFalse(result["immutable_transfer_verified"])
            self.assertFalse(result["producer_qualified"])
            second = statements[1]["predicate"]["runDetails"]
            wrong = producer.build.measure(io.BytesIO(raw + b"!"), measured["plan_sha256"])
            for invalid in ([], [item, item], [{"content": "!"}], [dict(item, digest={})],
                            statements[0]["predicate"]["runDetails"]["byproducts"],
                            [producer.receipt(wrong, 2, 1, 20, 21, 2, "2026-01-01T10:02:30Z")]):
                second["byproducts"] = invalid
                with self.assertRaises(ValueError):
                    check()
            for ids in ((3, 1, 20, 21, 2), (2, 2, 20, 21, 2), (2, 1, 11, 21, 2),
                        (2, 1, 20, 11, 2), (2, 1, 20, 21, 1)):
                second["byproducts"] = [producer.receipt(measured, *ids, "2026-01-01T10:02:30Z")]
                with self.assertRaises(ValueError):
                    check()
            signer = next(job for job in metadata[4]["jobs"] if job["id"] == 21)
            signer["id"] = 11
            second["byproducts"] = [producer.receipt(measured, 2, 1, 20, 11, 2, "2026-01-01T10:02:30Z")]
            with self.assertRaises(ValueError):
                check()
            signer["id"] = 21
            for moment in ("10:01:59", "10:03:01"):
                second["byproducts"] = [producer.receipt(measured, 2, 1, 20, 21, 2,
                                                        f"2026-01-01T{moment}Z")]
                with self.assertRaises(ValueError):
                    check()

    def test_joint_registry_response(self):
        for system in producer.build.SYSTEMS:
            config = producer.profile(system, REF.revision)
            self.assertFalse(config["producer_qualified"])
            self.assertIn("--deny-self-hosted-runners", config["verify_args"])
            raw = b"".join(map(frame, sample(system)))
            measured = producer.build.measure(io.BytesIO(raw), config["plan_sha256"])
            records, metadata = [], []
            for n, statement in enumerate(statements_for(system, raw), 1):
                run, jobs = attempt(n, system)
                run["path"] = ".github/workflows/" + config["workflow"]
                jobs["jobs"][1]["labels"] = [config["jobs"]["sign"]]
                metadata.extend((run, jobs, artifact_record(n, raw)))
                item = producer.receipt(measured, n, 1, n*10, n*10+1, n, "2026-01-01T10:02:30Z")
                statement["predicate"]["runDetails"]["byproducts"] = [item]
                record = export(statement)
                cert = record["verificationResult"]["signature"]["certificate"]
                for key in ("subjectAlternativeName", "buildSignerURI", "buildConfigURI"):
                    cert[key] = cert[key].replace(REF.workflow, config["workflow"])
                records.append(record)

            def check(rows):
                info = b"".join(frame(json.dumps(row).encode()) for row in [rows, *metadata])
                return producer.compare(io.BytesIO(info + frame(raw)*2), system, config["workflow"],
                                        REF.revision, ("build", "sign"), transfers=True, receipts=True,
                                        joint=True)

            result = check(records[::-1])
            self.assertEqual(result["artifact_ids"], [1, 2])
            self.assertTrue(result["receipt_fields_match"])
            self.assertFalse(result["attestation_verified"])
            for bad in (records[:1], records * 2, records[:1] * 2):
                with self.assertRaises(ValueError):
                    check(bad)
            metadata[0]["run_attempt"] = 2
            with self.assertRaises(ValueError):
                check(records)
            metadata[0]["run_attempt"] = 1
            jobs["jobs"][1]["labels"] = ["other"]
            with self.assertRaises(ValueError):
                check(records)

    def external_records(self, origin, system, first=1, revision=REF.revision):
        config = producer.profile(system, revision, origin)
        self.assertIn(origin.repository, config["verify_args"])
        reference = origin.reference(config["workflow"], revision)
        raw = b"".join(map(frame, sample(system)))
        measured = producer.build.measure(io.BytesIO(raw), config["plan_sha256"])
        records, metadata = [], []
        for n, statement in enumerate(statements_for(system, raw), first):
            run, jobs = attempt(n, system)
            run["repository"].update(id=int(origin.repository_id), full_name=origin.repository,
                                     private=True, owner={"id": int(origin.owner_id)})
            run["head_sha"] = revision
            for job in jobs["jobs"]:
                job["head_sha"] = revision
            run["path"] = ".github/workflows/" + config["workflow"]
            jobs["jobs"][1]["labels"] = [config["jobs"]["sign"]]
            artifact = artifact_record(n, raw)
            artifact["workflow_run"].update(repository_id=int(origin.repository_id),
                                            head_repository_id=int(origin.repository_id), head_sha=revision)
            artifact["url"] = artifact["url"].replace(REF.repository, origin.repository)
            metadata.extend((run, jobs, artifact))
            details = statement["predicate"]["runDetails"]
            details["metadata"]["invocationId"] = (
                f"https://github.com/{origin.repository}/actions/runs/{n}/attempts/1")
            item = producer.receipt(measured, n, 1, n*10, n*10+1, n,
                                    "2026-01-01T10:02:30Z", repository=origin.repository)
            details["byproducts"] = [item]
            record = export(statement)
            record["verificationResult"]["signature"]["certificate"].update(reference.fields())
            records.append(record)

        return config, reference, raw, measured, records, metadata

    def test_four_external_builds(self):
        origin = producer.Origin("independent/binaries", "101", "102")

        def pair(system, first, collision=None):
            _, _, raw, _, records, metadata = self.external_records(origin, system, first)
            if collision:
                metadata[1]["jobs"][0]["runner_id"] = 100
            return b"".join(frame(json.dumps(row).encode()) for row in [records, *metadata]) + frame(raw)*2

        linux = pair("linux-x64", 1)
        windows = pair("windows-x64", 3)
        data = linux + windows
        result = producer.four_builds(io.BytesIO(data), REF.revision, origin)
        self.assertEqual(result["review_sha256"], hashlib.sha256(data).hexdigest())
        self.assertEqual(result["distinct_run_records"], 4)
        self.assertFalse(result["independent_review_verified"])
        self.assertFalse(result["attestation_verified"])
        for report in result["pairs"].values():
            self.assertTrue(report["images"]["cpu"]["mapped_objects"])
        for bad in (linux, windows + linux, data[:-1], data + b"x",
                    linux + pair("windows-x64", 1), linux + pair("windows-x64", 3, True)):
            with self.assertRaises(ValueError):
                producer.four_builds(io.BytesIO(bad), REF.revision, origin)

    def test_split_suppliers(self):
        linux = producer.Origin("linux-team/builds", "101", "102")
        windows = producer.Origin("windows-team/builds", "201", "202")
        sha = "b" * 40

        def pair(origin, system, first, commit):
            _, _, raw, _, records, metadata = self.external_records(origin, system, first, commit)
            return b"".join(frame(json.dumps(row).encode()) for row in [records, *metadata]) + frame(raw)*2

        first = pair(linux, "linux-x64", 1, REF.revision)
        second = pair(windows, "windows-x64", 3, sha)
        data = first + second
        result = producer.four_builds(io.BytesIO(data), REF.revision, linux, windows=(windows, sha))
        args = ["cli", "--split-suppliers", linux.repository, "101", "102", REF.revision,
                windows.repository, "201", "202", sha]
        with patch.object(producer.sys, "argv", args), patch.object(producer.sys, "stdin") as stdin, \
                patch.object(producer, "write_inventory_json", return_value=0) as write:
            stdin.buffer = io.BytesIO(data)
            self.assertEqual(producer.main(), 0)
            write.assert_called_once_with(result)
        self.assertIsNone(result["revision"])
        self.assertEqual(result["pairs"]["windows-x64"]["revision"], sha)
        self.assertEqual(result["pairs"]["linux-x64"]["origin"]["repository"], linux.repository)
        self.assertEqual(result["review_sha256"], hashlib.sha256(data).hexdigest())
        self.assertFalse(result["independent_producers_verified"])
        self.assertFalse(result["producer_qualified"])
        for invalid, expected in ((data, None), (data, (windows, REF.revision)),
                                  (second + first, (windows, sha)),
                                  (first + pair(windows, "windows-x64", 1, sha), (windows, sha))):
            with self.assertRaises(ValueError):
                producer.four_builds(io.BytesIO(invalid), REF.revision, linux, windows=expected)
        for other in (producer.Origin("Linux-Team/other", "201", "202"),
                      producer.Origin("other/build", "101", "202"),
                      producer.Origin("other/build", "201", "102"), linux):
            with self.assertRaises(ValueError):
                other.require_separate_owner(linux)
        with self.assertRaises(ValueError):
            producer.four_builds(io.BytesIO(data), REF.revision, linux, windows=(producer.LOCAL, sha))

    def test_incomplete_dispatch_evidence(self):
        run, _ = attempt(1, "linux-x64")
        with self.assertRaises(ValueError):
            producer.dispatch_actors(run, private=True)
        for field in ("actor", "triggering_actor"):
            with patch.dict(run, {field: None}), self.assertRaises(ValueError):
                producer.dispatch_actors(run, private=False)

    def test_external_pair(self):
        origin = producer.Origin("independent/binaries", "101", "102")
        for system in producer.build.SYSTEMS:
            config, reference, raw, measured, records, metadata = self.external_records(origin, system)
            statement = records[-1]["verificationResult"]["statement"]
            details = statement["predicate"]["runDetails"]

            def check(expected):
                info = b"".join(frame(json.dumps(row).encode()) for row in [records, *metadata])
                return producer.compare(io.BytesIO(info + frame(raw)*2), system, config["workflow"],
                                        REF.revision, ("build", "sign"), transfers=True, receipts=True,
                                        joint=True, origin=expected)

            result = check(origin)
            self.assertEqual(result["initiator_ids"], [701, 702])
            for run in (metadata[0], metadata[3]):
                for field in ("repository", "head_repository"):
                    for invalid in (False, 1, None):
                        with patch.dict(run, {field: dict(run[field], private=invalid)}), self.assertRaises(ValueError):
                            check(origin)
                with patch.dict(run, triggering_actor={"id": True}), self.assertRaises(ValueError):
                    check(origin)
            self.assertTrue(result["receipt_fields_match"])
            self.assertFalse(result["producer_qualified"])
            for other in (producer.LOCAL, producer.Origin(origin.repository, "101", "103"),
                          producer.Origin(origin.repository, "104", "102")):
                with self.assertRaises(ValueError):
                    check(other)
            details["byproducts"] = [producer.receipt(measured, 2, 1, 20, 21, 2, "2026-01-01T10:02:30Z")]
            records[-1] = export(statement)
            records[-1]["verificationResult"]["signature"]["certificate"].update(reference.fields())
            with self.assertRaises(ValueError):
                check(origin)

    def test_external_cli_rejects_local_or_malformed_identity(self):
        for repo, rid, oid in (("croquete1/other", "1", "2"), ("other/repo", REF.repository_id, "2"),
                               ("other/repo", "1", REF.owner_id), ("other/..", "1", "2"),
                               ("other/repo", "01", "2"), ("other/repo", "1", "0")):
            args = ["cli", "--external", repo, rid, oid, "--profile", "linux-x64", REF.revision]
            with patch.object(producer.sys, "argv", args), self.assertRaises(ValueError):
                producer.main()

    def test_measurement_is_over_the_raw_subject(self):
        system = "linux-x64"
        data = b"".join(map(frame, sample(system)))
        result = producer.measure_receipt(io.BytesIO(data), system, [1, 1, 10, 11, 15])
        item = result["byproduct"]
        content = base64.b64decode(item["content"], validate=True)
        self.assertEqual(hashlib.sha256(content).hexdigest(), item["digest"]["sha256"])
        body = json.loads(content)
        self.assertEqual(body["sha256"], hashlib.sha256(data).hexdigest())
        self.assertEqual(body["bytes"], len(data))
        self.assertEqual(result["subject"]["digest"]["sha256"], body["sha256"])
        with self.assertRaises(ValueError):
            producer.measure_receipt(io.BytesIO(), system, [1, 1, 10, 11, 15])
        with self.assertRaises(ValueError):
            producer.measure_receipt(io.BytesIO(data), system, [1, 1, 10, 10, 15])

    def test_malformed_evidence(self):
        record = export(statements_for("linux-x64", b"fixture")[0])
        envelope = record["attestation"]["bundle"]["dsseEnvelope"]
        for bad in (["fixture"], [{"sig": "!"}], [{"sig": ""}], {}):
            envelope["signatures"] = bad
            with self.assertRaises(ValueError):
                producer.extract(encoded(record), REF)
        envelope["signatures"] = [{"sig": "dGVzdA=="}]
        for bad in (["fixture"], [{}], [{"timestamp": "2026-02-31T10:00:00Z"}]):
            record["verificationResult"]["verifiedTimestamps"] = bad
            with self.assertRaises(ValueError):
                producer.extract(encoded(record), REF)

    def test_identity_and_payload(self):
        statement = statements_for("linux-x64", b"fixture")[0]
        for field in [*REF.fields(), "runInvocationURI"]:
            record = export(statement)
            record["verificationResult"]["signature"]["certificate"][field] = "different"
            with self.subTest(field=field), self.assertRaises(ValueError):
                producer.extract(encoded(record), REF)
        record = export(statement)
        statement["subject"][0]["name"] = "changed"
        with self.assertRaises(ValueError):
            producer.extract(encoded(record), REF)
        for data in (b"[]", b"[{},{}]", b"null", b"[null]", b'[{"a":1,"a":2}]'):
            with self.assertRaises(ValueError):
                producer.extract(data, REF)
