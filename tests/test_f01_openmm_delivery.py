"""Synthetic delivery examples. No upstream tools or packages."""

import hashlib
import io
import json
import struct
import unittest

from scripts import f01_openmm_delivery as audit
from tests import test_f01_build_plan as plans
from tests.test_f01_openmm_composition import elf, pe

frame = plans.BuildPlanTests.frame


def dependency(owner, key):
    source, header = audit.SOURCES[key]
    files = audit.inventory()["files"]
    headers = {}
    if header:
        path = audit.PREFIX + header
        headers[path] = files[path]["sha256"]
    return json.dumps({"owner": owner, "source": source, "sha256": files[source]["sha256"],
                       "headers": headers}).encode() + b"\n"


def sample(system):
    parts = []
    for index, role in enumerate(audit.TARGETS):
        if system == "windows-x64":
            binary = bytearray(pe(b"OpenMM.dll" if index else b"kernel32.dll", role))
            struct.pack_into("<Q", binary, 112, 0x140000000)
            struct.pack_into("<I", binary, 336, 512)
            binary = bytes(binary)
        else:
            binary = bytearray(elf(b"libOpenMM.so" if index else b"libc.so.6", role))
            struct.pack_into("<Q", binary, 104, 512)
            binary = bytes(binary)
        windows = system == "windows-x64"
        names = [name.encode() + (b".cpp.obj" if windows else b".cpp.o") for name in audit.ANCHORS[role]]
        if windows:
            link_map = b"Address Publics by Value Rva+Base Lib:Object\r\n" + b"".join(
                b" 0001:00000010 symbol 0000000140001010 out:" + name + b"\r\n" for name in names)
        else:
            link_map = b"VMA LMA Size Align Out In Symbol\n" + b"".join(
                b" 1100 1100 2c 4 out/" + name + b":(.text)\n" for name in names)
        deps = b"".join(dependency(("out:" if windows else "out/") + name.decode(), key)
                        for name, key in zip(names, audit.ANCHORS[role], strict=True))
        parts.extend((binary + bytes([index]), link_map, deps))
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
                         prefix + frame(artifact.replace(b"out", b"alt")) * 2,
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

    def test_names_are_not_link_records(self):
        for system in audit.build.SYSTEMS:
            parts = sample(system)
            original = parts[1]
            header, rows = original.split(b"\n", 1)
            other = "linux-x64" if system == "windows-x64" else "windows-x64"
            with self.assertRaises(ValueError):
                audit.inspect_text(system, "core", original, sample(other)[2], parts[0])
            for invalid in (rows, header + b"\n" + parts[2], sample(other)[1],
                            original.replace(b"ReferenceRMSDForce", b"prefixReferenceRMSDForce"),
                            original.replace(b"0001:", b"0000:").replace(b" 2c ", b" 00 ")):
                with self.assertRaises(ValueError):
                    audit.inspect_text(system, "core", invalid, parts[2], parts[0])

    def test_map_must_fit_the_image_even_with_matching_digests(self):
        for system, substitutions in (
            ("windows-x64", [(b"0001:", b"0002:"), (b"140001010", b"140001011"),
                             (b"00000010", b"00000011")]),
            ("linux-x64", [(b"1100 1100", b"1200 1200"), (b"2c 4", b"101 4")]),
        ):
            for before, after in substitutions:
                parts = sample(system)
                self.assertIn(before, parts[1])
                parts[1] = parts[1].replace(before, after)
                artifact = b"".join(map(frame, parts))
                data = frame(json.dumps(statements_for(system, artifact)).encode()) + frame(artifact)*2
                with self.subTest(system=system, after=after), self.assertRaises(ValueError):
                    audit.verify(io.BytesIO(data), system)

    def test_image_bounds_cannot_be_extended_by_padding(self):
        for system, location in (("windows-x64", 336), ("linux-x64", 104)):
            parts = sample(system)
            image = bytearray(parts[0])
            struct.pack_into("<I", image, location, 16)
            with self.assertRaises(ValueError):
                audit.inspect_text(system, "core", parts[1], parts[2], bytes(image))

    def test_swapped_plugins_with_recomputed_hashes(self):
        for system in audit.build.SYSTEMS:
            parts = sample(system)
            parts[3], parts[6] = parts[6], parts[3]
            artifact = b"".join(map(frame, parts))
            data = frame(json.dumps(statements_for(system, artifact)).encode()) + frame(artifact)*2
            with self.assertRaises(ValueError):
                audit.verify(io.BytesIO(data), system)

    def test_archive_owners_are_preserved(self):
        for system, owner, row in (
            ("windows-x64", b"helper:extra.obj",
             b" 0001:00000010 extra 0000000140001010 helper:extra.obj\n"),
            ("linux-x64", b"out/libhelper.a(extra.o)",
             b" 1100 1100 2c 4 out/libhelper.a(extra.o):(.text)\n"),
        ):
            parts = sample(system)
            key = "ReferenceOrientationRestraintForce"
            owner = owner.replace(b"extra", key.encode())
            parts[1] += row.replace(b"extra", key.encode()) * 2
            with self.assertRaises(ValueError):
                audit.inspect_text(system, "core", parts[1], parts[2], parts[0])
            parts[2] += dependency(owner.decode(), key)
            raw = b"".join(map(frame, parts))
            _, reports = audit.delivery(io.BytesIO(frame(raw)), system, "test")
            self.assertEqual(reports["core"]["mapped_objects"].count(owner.decode()), 1)

    def test_per_object_evidence(self):
        for system in audit.build.SYSTEMS:
            parts = sample(system)
            a, b = map(json.loads, parts[2].splitlines())
            for wrong in (dict(a, owner=b["owner"]), dict(a, sha256="0"*64),
                          dict(a, source=b["source"], sha256=b["sha256"]),
                          dict(a, headers=b["headers"]),
                          dict(a, headers={path: "0"*64 for path in a["headers"]}),
                          dict(a, headers={**a["headers"], "jama_svd.h": "0"*64}),
                          dict(a, headers={**a["headers"], "../bad": "0"*64})):
                parts[2] = b"".join(json.dumps(row).encode() + b"\n" for row in (wrong, b))
                artifact = b"".join(map(frame, parts))
                data = frame(json.dumps(statements_for(system, artifact)).encode()) + frame(artifact)*2
                with self.assertRaises(ValueError):
                    audit.verify(io.BytesIO(data), system)

    def test_source_groups(self):
        files = audit.inventory()["files"]
        groups = {role: audit.target_sources(files, role) for role in audit.TARGETS}
        self.assertEqual({k: len(v) for k, v in groups.items()}, {"core": 287, "cpu": 27, "pme": 2})
        self.assertEqual(len(set.union(*groups.values())), 316)
        for system in audit.build.SYSTEMS:
            parts = sample(system)
            for path in ("plugins/cpupme/src/CpuPmeKernels.cpp", "plugins/cpupme/tests/TestCpuPme.cpp",
                         "platforms/cpu/src/CpuPlatform.cpp", "libraries/sfmt/test.c"):
                windows = system == "windows-x64"
                owner = (("out:" if windows else "out/") + path.split("/")[-1]
                         + (".obj" if windows else ".o"))
                row = (f" 0001:00000010 extra 0000000140001010 {owner}\n" if windows
                       else f" 1100 1100 2c 4 {owner}:(.text)\n")
                dep = json.dumps(dict(owner=owner, source=path, sha256=files[path]["sha256"],
                                      headers={})).encode()
                with self.subTest(path=path, system=system), self.assertRaises(ValueError):
                    audit.inspect_text(system, "core", parts[1]+row.encode(), parts[2]+dep, parts[0])

    def test_report_distinguishes_unobserved_sources_and_external_headers(self):
        parts = sample("linux-x64")
        row = json.loads(parts[8])
        row["headers"]["external/sdk.h"] = "1"*64
        result = audit.inspect_text("linux-x64", "pme", parts[7], json.dumps(row).encode(), parts[6])
        self.assertEqual(result["unobserved_sources"], ["plugins/cpupme/src/CpuPmeKernels.cpp"])
        self.assertEqual(result["unindexed_headers"], ["external/sdk.h"])
        self.assertEqual(result["object_sources"], {row["owner"]: row["source"]})
        self.assertFalse(result["composition_verified"])

    def test_conflicting_external_header(self):
        parts = sample("linux-x64")
        rows = [json.loads(line) for line in parts[2].splitlines()]
        for i, row in enumerate(rows):
            row["headers"]["external/sdk.h"] = str(i)*64
        deps = b"\n".join(json.dumps(row).encode() for row in rows)
        with self.assertRaises(ValueError):
            audit.inspect_text("linux-x64", "core", parts[1], deps, parts[0])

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
