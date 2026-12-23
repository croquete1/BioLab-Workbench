import hashlib
import io
import json
import unittest
from unittest.mock import patch

from scripts import f01_viewer_pair as pair
from tests.test_f01_viewer import sample


def frame(data):
    return len(data).to_bytes(8, "big") + data


def package(js=b"j" * 100):
    return frame(json.dumps(sample()).encode()) + frame(js) + frame(b"c" * 19)


def evidence(system, raw):
    plan = pair.profile(system)
    required = pair.builds.required_materials("molstar", system)
    for item in required:
        name = item["uri"].removeprefix("file:")
        if name in plan["input_sha256"]:
            item["digest"]["sha256"] = plan["input_sha256"][name]
    return [{
        "_type": "https://in-toto.io/Statement/v1",
        "predicateType": "https://slsa.dev/provenance/v1",
        "subject": [{"name": "artifact", "digest": {"sha256": hashlib.sha256(raw).hexdigest()}}],
        "predicate": {
            "buildDefinition": {
                "buildType": "https://github.com/croquete1/BioLab-Workbench/build/f01/v1",
                "externalParameters": {"plan_sha256": pair.builds.fingerprint(plan)},
                "resolvedDependencies": required,
            },
            "runDetails": {
                "builder": {"id": "https://github.com/actions/runner/github-hosted"},
                "metadata": {"invocationId":
                             f"https://github.com/croquete1/BioLab-Workbench/actions/runs/{run}/attempts/1"},
            },
        },
    } for run in (1, 2)]


class PairTests(unittest.TestCase):
    def test_measurements_do_not_verify_signatures(self):
        raw = package()
        for system in pair.builds.SYSTEMS:
            records = evidence(system, raw)
            meta = frame(json.dumps(records).encode())
            result = pair.compare(io.BytesIO(meta + raw * 2), system)
            self.assertTrue(result["statement_fields_match"])
            composition = result["composition"]
            self.assertFalse(composition["bundle_verified"])
            self.assertEqual(composition["coverage"][pair.viewer.CSS]["unattributed_bytes"], 5)
            for key in ("execution_authorized", "attestation_verified", "codec_absence_proven"):
                self.assertFalse(result[key])
            for bad in (raw[:-1], raw + b"x", package(b"x" * 100)):
                with self.assertRaises(ValueError):
                    pair.compare(io.BytesIO(meta + raw + bad), system)
            for record in ([records[0]] * 2, records[:1]):
                with self.assertRaises(ValueError):
                    pair.compare(io.BytesIO(frame(json.dumps(record).encode()) + raw * 2), system)

    def test_marker_crosses_chunks(self):
        with patch.object(pair, "CHUNK", 5):
            for marker in (b"H264-mp4-encoder", b"AGFzbQEAAAA", b"\0asm", b"WebAssembly"):
                with self.assertRaisesRegex(ValueError, "codec"):
                    pair.measure(io.BytesIO(package((b"1234" + marker).ljust(100))), "k")
