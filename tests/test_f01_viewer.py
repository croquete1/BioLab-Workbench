"""Synthetic viewer reports only. No packages installed or executed."""

import hashlib
import io
import json
import subprocess
import sys
import unittest
from unittest.mock import patch

from scripts import f01_viewer as viewer

REACT = "node_modules/react/index.js"
STYLE = "src/mol-plugin-ui/skin/light.scss"


def sample():
    return {
        "inputs": {
            viewer.ENTRY: {"bytes": 42, "imports": [
                {"path": target, "kind": "import-statement"} for target in (REACT, STYLE)
            ]},
            REACT: {"bytes": 99, "imports": []},
            STYLE: {"bytes": 88, "imports": []},
        },
        "outputs": {
            viewer.JS: {"inputs": {REACT: {"bytesInOutput": 80}, viewer.ENTRY: {"bytesInOutput": 3}},
                        "bytes": 100, "entryPoint": viewer.ENTRY, "imports": [], "cssBundle": viewer.CSS},
            viewer.CSS: {"inputs": {STYLE: {"bytesInOutput": 14}}, "bytes": 19, "imports": []},
        },
    }


def analyze(doc):
    return viewer.contributions(json.dumps(doc).encode())


class ViewerTests(unittest.TestCase):
    def test_accounting_per_output(self):
        doc = sample()
        coverage = analyze(doc)["coverage"]
        self.assertEqual(coverage[viewer.JS], {
            "bytes": 100, "source_bytes": 3, "dependency_bytes": 80, "unattributed_bytes": 17,
        })
        self.assertEqual(coverage[viewer.CSS], {
            "bytes": 19, "source_bytes": 14, "dependency_bytes": 0, "unattributed_bytes": 5,
        })
        doc["outputs"][viewer.CSS]["inputs"][STYLE]["bytesInOutput"] = 0
        with self.assertRaisesRegex(ValueError, "por saída"):
            analyze(doc)

    def test_style_exclusion_never_reproduces_asset(self):
        prefix = b"before\n"
        line = b"background-image: url(data:image/png;base64,private-marker);\n"
        data = prefix + line + b"after"
        path = next(iter(viewer.STYLE_PINS))
        pins = tuple(hashlib.sha256(item).hexdigest() for item in (data, prefix + b"after"))
        with patch.dict(viewer.STYLE_PINS, {path: pins}):
            report = viewer.style_exclusion(path, data)
            self.assertEqual((report["offset"], report["delete_bytes"]), (len(prefix), len(line)))
            self.assertNotIn("private-marker", json.dumps(report))
            self.assertFalse(report["execution_authorized"])
            with self.assertRaises(ValueError):
                viewer.style_exclusion(path, data + b"x")
        with patch.dict(viewer.STYLE_PINS, {path: (pins[0], "0" * 64)}), self.assertRaises(ValueError):
            viewer.style_exclusion(path, data)

    def test_direct_sass_removes_only_the_plugin_root(self):
        from scripts import f01_materials as materials
        roots = set(materials.viewer_roots(False))
        self.assertIn("sass", roots)
        self.assertEqual(set(materials.viewer_roots(True)), roots - {"esbuild-sass-plugin"})
        with self.assertRaises(ValueError):
            viewer.direct_inputs(b"{}")
        with self.assertRaises(ValueError):
            viewer.direct_patch(b"untrusted")

    def test_direct_sass_rejects_lost_mapped_package(self):
        rows = viewer.index()
        packages = {key: {} for key, row in rows.items() if row["mapped"]}
        doc = {"package-lock.json": {"packages": packages}}
        with patch.object(viewer, "viewer_lock", return_value=doc):
            self.assertEqual(viewer.direct_inputs(b""), doc)
            packages["node_modules/varint"] = {}
            with self.assertRaises(ValueError):
                viewer.direct_inputs(b"")
            del packages["node_modules/varint"], packages["node_modules/react"]
            with self.assertRaises(ValueError):
                viewer.direct_inputs(b"")

    def test_disconnected_cycles_and_transitive_imports(self):
        doc = sample()
        entry = doc["inputs"][viewer.ENTRY]
        style = entry["imports"].pop()
        doc["inputs"][STYLE]["imports"].append({"path": REACT, "kind": "import-statement"})
        doc["inputs"][REACT]["imports"].append(style)
        self.assertIn("node_modules/react", analyze(doc)["contributors"])
        entry["imports"].clear()
        with self.assertRaises(ValueError):
            analyze(doc)

    def test_output_frames(self):
        meta = json.dumps(sample()).encode()
        js, css = b"x" * 100, b"y" * 19

        def frame(data):
            return len(data).to_bytes(8, "big") + data

        body = frame(js) + frame(css)
        for bad in (body[:-1], body + b"x", frame(css) + frame(js),
                    frame(js[:-1]) + frame(css + b"x"), frame(js) + b"\x00" * 7):
            with self.assertRaises(ValueError):
                viewer.contributions(meta, io.BytesIO(bad))
        result = subprocess.run(
            [sys.executable, "-m", "scripts.f01_viewer", "--outputs"],
            input=frame(meta) + body, capture_output=True, timeout=15, check=True,
        )
        report = json.loads(result.stdout)["observation"]
        self.assertFalse(report["bundle_verified"])
        for name, data in ((viewer.JS, js), (viewer.CSS, css)):
            self.assertEqual(report["outputs"][name], {
                "bytes": len(data), "sha256": hashlib.sha256(data).hexdigest(),
            })

    def test_inventory_matches_pinned_population(self):
        rows = viewer.index()
        self.assertEqual(len(rows), 198)
        self.assertEqual(sum(not row["notices"] for row in rows.values()), 30)
        mapped = [r for r in rows.values() if r["mapped"]]
        self.assertEqual(len(mapped), 78)
        self.assertTrue(all(r["notices"] for r in mapped))
        self.assertNotIn("node_modules/h264-mp4-encoder", rows)

    def test_tampered_index(self):
        with patch.object(viewer, "NOTICES_SHA256", "0" * 64), self.assertRaises(ValueError):
            viewer.index()

    def test_report_is_not_bundle_verification(self):
        result = analyze(sample())
        self.assertFalse(result["bundle_verified"])
        self.assertEqual(set(result["contributors"]), {"node_modules/react"})
        react = result["contributors"]["node_modules/react"]
        self.assertEqual(react["bytes_in_output"], 80)
        self.assertEqual(react["archive"]["bytes"], 81751)

    def test_mapped_nested_and_scoped_packages(self):
        for name in ("node_modules/mdast-util-find-and-replace/node_modules/escape-string-regexp",
                     "node_modules/@ungap/structured-clone"):
            self.assertEqual(viewer.package_path(name + "/index.js"), name)
            self.assertTrue(viewer.index()[name]["mapped"])

    def test_reject_undeclared_components_assets_and_paths(self):
        for bad in ("src/extensions/mp4-export/encoder.ts", "src/extensions/Backgrounds/index.ts",
                    "src/apps/viewer/favicon.ico", "src/node_modules/other/index.js",
                    "node_modules/h264-mp4-encoder/index.js", "node_modules/varint/index.js",
                    "node_modules/react/node_modules/unknown/index.js", "../bad.js",
                    "src/./file.ts", "src/foo//bar.ts", r"src\unsafe.ts", "src/file.ts:stream",
                    "node_modules/react/img.png", "src/../other.js"):
            doc = sample()
            doc["inputs"][bad] = {"imports": [], "bytes": 1}
            with self.subTest(path=bad), self.assertRaises(ValueError):
                analyze(doc)

    def test_unknown_output_and_unresolved_imports(self):
        for case in ("map", "external", "missing", "unknown", "entry", "css", "output"):
            doc = sample()
            js = doc["outputs"][viewer.JS]
            if case == "map":
                doc["outputs"][viewer.JS + ".map"] = {}
            elif case == "external":
                doc["inputs"][viewer.ENTRY]["imports"][0]["external"] = True
            elif case == "missing":
                del doc["inputs"][REACT]
            elif case == "unknown":
                js["inputs"]["src/missing.ts"] = {"bytesInOutput": 1}
            elif case == "entry":
                js["entryPoint"] = "src/apps/other/index.ts"
            elif case == "css":
                del js["cssBundle"]
            else:
                js["imports"].append({"path": "external.js"})
            with self.subTest(case=case), self.assertRaises(ValueError):
                analyze(doc)

    def test_invalid_byte_counts_and_empty_contributions(self):
        for size in (True, -1, 0, 98, 1.0, "4", None):
            doc = sample()
            doc["outputs"][viewer.JS]["inputs"][REACT]["bytesInOutput"] = size
            with self.subTest(size=size), self.assertRaises(ValueError):
                analyze(doc)

    def test_input_key_collisions(self):
        data = json.dumps(sample()).replace('{"inputs":', '{"inputs":{}, "inputs":', 1)
        with self.assertRaises(ValueError):
            viewer.contributions(data.encode())

    def test_patch_checks_original_and_result(self):
        src = ("\n".join(viewer.REMOVE[viewer.ENTRY]) + "\nkeep\n").encode()
        with self.assertRaises(ValueError):
            viewer.profile_patch(viewer.ENTRY, src)
        with patch.dict(viewer.VIEWER_ORIGINALS, {viewer.ENTRY: hashlib.sha256(src).hexdigest()}):
            with self.assertRaises(ValueError):
                viewer.profile_patch(viewer.ENTRY, src)
            with patch.dict(viewer.VIEWER_DERIVED, {viewer.ENTRY: hashlib.sha256(b"keep\n").hexdigest()}):
                result = viewer.profile_patch(viewer.ENTRY, src)
                self.assertIn(b"-import './favicon.ico';", result)
                self.assertNotIn(b"-keep", result)

    def test_cli_rejects_untrusted_inputs_without_echoing(self):
        for mode in (["--notice", "node_modules/react"], ["--lock"], ["--metafile"],
                     ["--outputs"], ["--patch", viewer.ENTRY]):
            result = subprocess.run(
                [sys.executable, "-m", "scripts.f01_viewer", *mode],
                input=b"private-marker", capture_output=True, timeout=15, check=False,
            )
            self.assertEqual(result.returncode, 1)
            self.assertFalse(result.stdout)
            self.assertNotIn(b"private-marker", result.stderr)
