"""Synthetic exports exercise consistency only. No signatures are generated."""

import base64
import io
import json
import unittest

from scripts import f01_producer as producer
from tests.test_f01_openmm_delivery import frame, sample, statements_for

REF = producer.Reference(producer.PROJECT, "1487464566", "16768315", "refs/heads/main",
                         "example.yml", "a" * 40)


def export(statement):
    cert = REF.fields()
    cert["runInvocationURI"] = statement["predicate"]["runDetails"]["metadata"]["invocationId"]
    envelope = {"payloadType": "application/vnd.in-toto+json", "signatures": ["fixture"],
                "payload": base64.b64encode(json.dumps(statement).encode()).decode()}
    return {"attestation": {"bundle": {"dsseEnvelope": envelope}},
            "verificationResult": {"verifiedTimestamps": ["fixture"],
                                   "verifiedIdentity": {"runnerEnvironment": "github-hosted"},
                                   "signature": {"certificate": cert}, "statement": statement}}


def encoded(record):
    return json.dumps([record]).encode()


class ProducerTests(unittest.TestCase):
    def test_synthetic_exports_cannot_qualify(self):
        for system in producer.build.SYSTEMS:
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
                          a + b + frame(artifact.replace(b"out/", b"alt/")) * 2):
                with self.assertRaises(ValueError):
                    check(wrong)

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
