"""Synthetic delivery examples. No upstream tools or packages."""

import hashlib
import io
import json
import unittest

from scripts import f01_openmm_delivery as audit
from tests import test_f01_build_plan as plans
from tests.test_f01_openmm_composition import elf, pe

frame = plans.BuildPlanTests.frame


def sample(system):
    parts = []
    for index, role in enumerate(audit.TARGETS):
        if system == "windows-x64":
            binary = pe(b"OpenMM.dll" if index else b"kernel32.dll")
        else:
            binary = elf(b"libOpenMM.so" if index else b"libc.so.6")
        objects = b" ".join(name.encode() + b".cpp.o" for name in audit.ANCHORS[role])
        headers = (b"jama_cholesky.h jama_eig.h", b"jama_cholesky.h", b"")[index]
        parts.extend((binary + bytes([index]), b"out/ " + objects, objects + b": " + headers))
    return parts


def statements_for(system, artifact):
    fixture = plans.BuildPlanTests()
    fixture.setUp()
    pair = fixture.statement_pair()["statements"]
    for row in pair:
        row["subject"][0]["digest"]["sha256"] = hashlib.sha256(artifact).hexdigest()
        definition = row["predicate"]["buildDefinition"]
        definition["externalParameters"]["plan_sha256"] = audit.build.fingerprint(audit.proposal(system))
        definition["resolvedDependencies"] = audit.materials(system)
    return pair


class DeliveryTests(unittest.TestCase):
    def test_delivery(self):
        for system in audit.build.SYSTEMS:
            parts = sample(system)
            artifact = b"".join(map(frame, parts))
            statements = statements_for(system, artifact)
            prefix = frame(json.dumps(statements).encode())
            stream = prefix + frame(artifact) * 2
            result = audit.verify(io.BytesIO(stream), system)
            self.assertEqual(len(result["images"]), 3)
            self.assertTrue(result["measurements_match"])
            for field in ("execution_authorized", "attestation_verified", "final_linkage_verified",
                          "independent_producers_verified"):
                self.assertIs(result[field], False)
            for data in (stream[:-1], stream + b"x", prefix + frame(artifact + b"x") * 2,
                         prefix + frame(artifact) + frame(artifact[:-1] + b"!"),
                         prefix + frame(artifact.replace(b"out/", b"alt/")) * 2,
                         prefix + frame(artifact.replace(b"libc", b"libx")
                                        .replace(b"kernel32", b"kernel33")) * 2):
                with self.assertRaises(ValueError):
                    audit.verify(io.BytesIO(data), system)
            for pair in ([statements[0]] * 2, statements):
                if pair is statements:
                    for row in pair:
                        row["predicate"]["buildDefinition"]["resolvedDependencies"].pop()
                data = frame(json.dumps(pair).encode()) + frame(artifact) * 2
                with self.assertRaises(ValueError):
                    audit.verify(io.BytesIO(data), system)

    def test_false_inventory_even_with_matching_digests(self):
        system = "linux-x64"
        for index, replacement in ((4, 1), (6, 3), (2, 5), (5, b" jama_svd.h"),
                                   (5, b" tnt_sparse_matrix_csr.h"), (1, b" CpuPmeKernelFactory.o")):
            parts = sample(system)
            if isinstance(replacement, int):
                parts[index] = parts[replacement]
            else:
                parts[index] += replacement
            artifact = b"".join(map(frame, parts))
            data = frame(json.dumps(statements_for(system, artifact)).encode()) + frame(artifact) * 2
            with self.assertRaises(ValueError):
                audit.verify(io.BytesIO(data), system)

    def test_scope(self):
        with self.assertRaises(ValueError):
            audit.debian(io.BytesIO(b"wrong notice"))
        with self.assertRaises(ValueError):
            audit.proposal("unknown")
        for system in audit.build.SYSTEMS:
            proposal = audit.proposal(system)
            self.assertEqual(len(audit.materials(system)), 34)
            self.assertFalse(proposal["execution_authorized"])
            self.assertNotEqual(proposal["base_plan_sha256"], audit.build.fingerprint(proposal))
