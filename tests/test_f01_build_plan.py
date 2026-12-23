"""Synthetic tests only. No upstream module is imported or executed."""

import hashlib
import io
import json
import subprocess
import sys
import unittest
from unittest.mock import patch

from scripts import f01_build_plan as build


class BuildPlanTests(unittest.TestCase):
    def setUp(self):
        self.key = build.fingerprint(build.plan("rdkit", "linux-x64"))
        self.sample = build.measure(io.BytesIO(b"fixture"), self.key)

    def test_six_deterministic_scopes_stay_blocked(self):
        seen = set()
        for candidate in build.SOURCES:
            for system in build.SYSTEMS:
                doc = build.plan(candidate, system)
                self.assertIs(doc["execution_authorized"], False)
                self.assertEqual(doc["requirements"]["network"], "none")
                self.assertEqual(doc["requirements"]["clean_builds"], 2)
                self.assertEqual(doc, build.plan(candidate, system))
                self.assertTrue(doc["pending"])
                seen.add(build.fingerprint(doc))
        self.assertEqual(len(seen), 6)

    def test_scope_cannot_be_extended_by_input(self):
        for args in (("other", "linux-x64"), ("rdkit", "windows"), ("", "")):
            with self.assertRaises(ValueError):
                build.plan(*args)

    def test_tools_do_not_cross_platform_or_candidate(self):
        linux = build.tools_for("rdkit", "linux-x64")
        windows = build.tools_for("rdkit", "windows-x64")
        self.assertTrue(set(linux).isdisjoint(windows))
        for system in build.SYSTEMS:
            self.assertEqual(len(build.tools_for("rdkit", system)), 5)
            self.assertEqual(len(build.tools_for("openmm", system)), 4)
            self.assertEqual(len(build.tools_for("molstar", system)), 1)
            for value in build.TOOLS[system].values():
                self.assertRegex(value, r"^[0-9a-f]{64}$")

    def test_openmm_cpu_tests_require_pme_and_pinned_sources(self):
        for system in build.SYSTEMS:
            args = build.recipe("openmm", system)["configure"]
            for key in ("BUILD_TESTING", "OPENMM_BUILD_REFERENCE_TESTS", "OPENMM_BUILD_CPU_LIB",
                        "OPENMM_BUILD_CPU_TESTS", "OPENMM_BUILD_PME_PLUGIN"):
                self.assertEqual([arg for arg in args if arg.startswith("-D" + key + "=")],
                                 ["-D" + key + "=ON"])
            materials = build.required_materials("openmm", system)
            self.assertEqual(len(materials), 33)
            for path in ("plugins/cpupme/CMakeLists.txt", "plugins/cpupme/tests/CMakeLists.txt",
                         "libraries/pocketfft/include/pocketfft_hdronly.h"):
                self.assertIn("file:src/" + path, {row["uri"] for row in materials})

    def test_profile_restrictions(self):
        for name in ("openmm", "rdkit"):
            self.assertIn("-DFETCHCONTENT_FULLY_DISCONNECTED=ON", build.recipe(name, "linux-x64")["configure"])
        self.assertIn("-DOPENMM_BUILD_CUDA_LIB=OFF", build.recipe("openmm", "linux-x64")["configure"])
        self.assertIn("-DRDK_BUILD_CPP_TESTS=ON", build.recipe("rdkit", "linux-x64")["configure"])
        for flag in ("--ignore-scripts", "--offline"):
            self.assertIn(flag, build.recipe("molstar", "linux-x64")["install"])

    def test_tree_and_file_have_separate_pins(self):
        digest = hashlib.sha256(b"test").hexdigest()
        source = build.Source("repo", "commit", "tree", digest, 1, {"name": "0" * 64})
        self.assertEqual(build.check_material(source, "git-tree", b"test"), digest)
        for key in ("name", "../name", "git-tree"):
            with self.assertRaises(ValueError):
                build.check_material(source, key, b"other" if key == "git-tree" else b"test")

    def test_viewer_rejects_replaced_sources_before_parsing(self):
        for action in (build.viewer_patch, build.npm_inventory):
            with self.assertRaises(ValueError):
                action(b"{}")

    def test_viewer_patch_requires_original_and_output_digest(self):
        data = b"const TIMESTAMP = Date.now();\n"
        files = {build.VIEWER_SCRIPT: hashlib.sha256(data).hexdigest()}
        expected = hashlib.sha256(b"const TIMESTAMP = 1797060189000;\n").hexdigest()
        with patch.dict(build.SOURCES["molstar"].files, files):
            with self.assertRaises(ValueError):
                build.viewer_patch(data)
            with patch.object(build, "PATCHED_SHA256", expected):
                self.assertIn(b"+const TIMESTAMP = 1797060189000;", build.viewer_patch(data))

    def test_input_size_and_empty_stream(self):
        for data in (b"", b"12345"):
            with patch.object(build, "MAX_INPUT", 4), self.assertRaises(ValueError):
                build.read_small(io.BytesIO(data))
            with patch.object(build, "MAX_ARTIFACT", 4), self.assertRaises(ValueError):
                build.measure(io.BytesIO(data), self.key)

    def test_matching_measurements_never_prove_attestation(self):
        pair = json.dumps([self.sample, self.sample]).encode()
        result = build.compare(pair, self.key)
        self.assertTrue(result["measurements_match"])
        self.assertFalse(result["attestation_verified"])
        self.assertFalse(result["execution_authorized"])

    def test_rejects_changes_to_either_measurement(self):
        for change in ({"sha256": "0" * 64}, {"bytes": 8}, {"plan_sha256": "1" * 64},
                       {"execution_authorized": True}):
            altered = self.sample | change
            for pair in ([self.sample, altered], [altered, self.sample]):
                with self.assertRaises(ValueError):
                    build.compare(json.dumps(pair).encode(), self.key)

    def test_matching_invalid_measurements_fail(self):
        for change in ({"sha256": "A" * 64}, {"bytes": True}, {"bytes": 1.0},
                       {"bytes": 0}, {"bytes": build.MAX_ARTIFACT + 1},
                       {"plan_sha256": "0" * 64}, {"sha256": None}):
            with self.assertRaises(ValueError):
                build.compare(json.dumps([self.sample | change] * 2).encode(), self.key)

    def test_malformed_pairs_and_duplicate_keys(self):
        valid = json.dumps(self.sample)
        duplicate = valid.replace("{", '{"bytes": 7, ', 1)
        for payload in ("[]", "{}", "[null,null]", f"[{valid},{duplicate}]", f"[{valid}]"):
            with self.assertRaises(ValueError):
                build.compare(payload.encode(), self.key)

    def test_cli_fails_closed_without_echoing_input(self):
        for mode in (["--compare"], ["--check-tool", "../tool"], ["--check-input", "../archive"],
                     ["--viewer-patch"],
                     ["--check-material", "git-tree"], ["--npm-inventory"]):
            result = subprocess.run(
                [sys.executable, "-m", "scripts.f01_build_plan", "rdkit", "linux-x64", *mode],
                input=b"private-marker", capture_output=True, timeout=15, check=False,
            )
            self.assertEqual(result.returncode, 1)
            self.assertEqual(result.stdout, b"")
            self.assertNotIn(b"private-marker", result.stderr)

    def statement_pair(self):
        src = build.SOURCES["rdkit"]
        materials = [
            {"uri": f"git+https://github.com/{src.repository}@{src.commit}",
             "digest": {"gitCommit": src.commit}},
            {"uri": "file:git-tree", "digest": {"sha256": src.inventory_sha256}},
            *({"uri": "file:src/" + k, "digest": {"sha256": v}} for k, v in src.files.items()),
            *({"uri": "file:" + k, "digest": {"sha256": v}}
              for k, v in build.inputs_for("rdkit").items()),
            *({"uri": "file:" + k, "digest": {"sha256": v}}
              for k, v in build.tools_for("rdkit", "linux-x64").items()),
        ]
        statements = []
        for run in (1, 2):
            statements.append({
                "_type": "https://in-toto.io/Statement/v1",
                "predicateType": "https://slsa.dev/provenance/v1",
                "subject": [{"name": "artifact", "digest": {"sha256": self.sample["sha256"]}}],
                "predicate": {
                    "buildDefinition": {
                        "buildType": "https://github.com/croquete1/BioLab-Workbench/build/f01/v1",
                        "externalParameters": {"plan_sha256": self.key},
                        "resolvedDependencies": list(materials),
                    },
                    "runDetails": {
                        "builder": {"id": "https://github.com/actions/runner/github-hosted"},
                        "metadata": {"invocationId":
                            f"https://github.com/croquete1/BioLab-Workbench/actions/runs/{run}/attempts/1"},
                    },
                },
            })
        return {"statements": statements, "measurements": [self.sample, self.sample]}

    @staticmethod
    def frame(data):
        return len(data).to_bytes(8, "big") + data

    def test_observed_all_plans(self):
        for candidate in build.SOURCES:
            for system in build.SYSTEMS:
                statements = self.statement_pair()["statements"]
                key = build.fingerprint(build.plan(candidate, system))
                for item in statements:
                    definition = item["predicate"]["buildDefinition"]
                    definition["externalParameters"] = {"plan_sha256": key}
                    definition["resolvedDependencies"] = build.required_materials(candidate, system)
                stream = self.frame(json.dumps(statements).encode()) + 2 * self.frame(b"fixture")
                result = build.check_observed(io.BytesIO(stream), candidate, system)
                self.assertEqual(result["artifacts_observed"], 2)
                self.assertEqual(result["measurement"], self.sample | {"plan_sha256": key})
                self.assertFalse(result["attestation_verified"])
                self.assertFalse(result["execution_authorized"])

    def test_observed_rejects_substitution_and_invalid_frames(self):
        record = self.statement_pair()
        header = self.frame(json.dumps(record["statements"]).encode())
        good = self.frame(b"fixture")
        bad = self.frame(b"fixturX")
        valid = header + good * 2
        for data in (header + good + bad, header + bad + good, header + bad * 2,
                     header + good, valid[:-1], valid + b"x", valid[:7],
                     self.frame(json.dumps(record).encode()) + good * 2,
                     header + (build.MAX_ARTIFACT + 1).to_bytes(8, "big")):
            with self.assertRaises(ValueError):
                build.check_observed(io.BytesIO(data), "rdkit", "linux-x64")
        cli = [sys.executable, "-m", "scripts.f01_build_plan", "rdkit", "linux-x64",
               "--check-observed"]
        result = subprocess.run(cli, input=valid, capture_output=True, timeout=15, check=True)
        self.assertEqual(json.loads(result.stdout)["artifacts_observed"], 2)

    def test_synthetic_statements_cannot_authorize(self):
        data = json.dumps(self.statement_pair()).encode()
        result = build.check_statements(data, "rdkit", "linux-x64")
        self.assertTrue(result["statement_fields_match"])
        self.assertFalse(result["attestation_verified"])
        self.assertFalse(result["execution_authorized"])
        with self.assertRaises(ValueError):
            build.check_statements(data, "rdkit", "windows-x64")

    def test_rejects_replayed_attempt_wrong_builder_or_changed_subject(self):
        original = json.dumps(self.statement_pair())
        for old, new in (("runs/2/attempts/1", "runs/1/attempts/2"),
                         ("github-hosted", "self-hosted"), ("github.com/", "github.com.evil/"),
                         ("artifact", "other"), ("provenance/v1", "provenance/v0.2"),
                         ("plan_sha256", "other"), ("gitCommit", "unknown")):
            with self.subTest(old=old), self.assertRaises(ValueError):
                build.check_statements(original.replace(old, new, 1).encode(), "rdkit", "linux-x64")

    def test_rejects_missing_duplicate_or_changed_materials(self):
        for change in ("missing", "duplicate", "changed"):
            record = self.statement_pair()
            items = record["statements"][0]["predicate"]["buildDefinition"]["resolvedDependencies"]
            if change == "missing":
                items.pop()
            elif change == "duplicate":
                items.append(items[1])
            else:
                items.append({"uri": "file:other", "digest": {"sha256": "1" * 64}})
            with self.assertRaises(ValueError):
                build.check_statements(json.dumps(record).encode(), "rdkit", "linux-x64")

    def test_identical_extras_in_both_runs_still_fail(self):
        record = self.statement_pair()
        for statement in record["statements"]:
            materials = statement["predicate"]["buildDefinition"]["resolvedDependencies"]
            materials.append({"uri": "file:undeclared", "digest": {"sha256": "a" * 64}})
        with self.assertRaises(ValueError):
            build.check_statements(json.dumps(record).encode(), "rdkit", "linux-x64")

    def test_identical_undeclared_parameters_are_rejected(self):
        for path, key in (((), "extra"), (("predicate",), "materials"),
                          (("predicate", "runDetails"), "byproducts"),
                          (("predicate", "runDetails", "metadata"), "parameters")):
            record = self.statement_pair()
            for item in record["statements"]:
                for part in path:
                    item = item[part]
                item[key] = [{"undeclared": True}]
            with self.subTest(key=key), self.assertRaises(ValueError):
                build.check_statements(json.dumps(record).encode(), "rdkit", "linux-x64")
        record = self.statement_pair()
        for statement in record["statements"]:
            definition = statement["predicate"]["buildDefinition"]
            definition["internalParameters"] = {"unreviewed": True}
        with self.assertRaises(ValueError):
            build.check_statements(json.dumps(record).encode(), "rdkit", "linux-x64")

    def test_each_scope_binds_the_candidate_inputs(self):
        for name, count in (("openmm", 5), ("rdkit", 6), ("molstar", 7)):
            for system in build.SYSTEMS:
                scope = build.plan(name, system)
                self.assertEqual(scope["schema"], "f01-build-plan-v2")
                self.assertEqual(len(scope["input_sha256"]), count)
                items = build.required_materials(name, system)
                self.assertEqual(len(items), len({m["uri"] for m in items}))
                for path, digest in scope["input_sha256"].items():
                    self.assertIn({"uri": "file:" + path, "digest": {"sha256": digest}}, items)
        self.assertIn("RingDecomposerLib.tar.gz", build.inputs_for("rdkit"))
        self.assertIn("viewer-inputs/package-lock.json", build.inputs_for("molstar"))
        self.assertIn("f01-openmm-exclusions.json", build.inputs_for("openmm"))
        self.assertIn("f01-embedded-rights.json", build.inputs_for("openmm"))

    def test_offline_profile_excludes_optional_downloads(self):
        options = build.recipe("rdkit", "windows-x64")["configure"]
        for key in ("RDK_INSTALL_COMIC_FONTS", "RDK_BUILD_PUBCHEMSHAPE_SUPPORT",
                    "RDK_BUILD_FREETYPE_SUPPORT", "RDK_BUILD_SWIG_JAVA_WRAPPER"):
            self.assertIn("-D" + key + "=OFF", options)
