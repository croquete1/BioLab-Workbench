import hashlib
import io
import json
import unittest
from unittest.mock import patch

from scripts import f01_esm as esm
from scripts import f01_npm_tools as tools
from scripts import f01_viewer as viewer
from tests.test_f01_viewer import sample


def synthetic(reference):
    data = sample()
    inputs = data["inputs"]
    for path, item in reference["files"].items():
        inputs[esm.PREFIX + path] = {
            "bytes": 10,
            "imports": [{"path": esm.PREFIX + target, "kind": "import-statement"}
                        for target in item["imports"]],
        }
    for root in reference["roots"]:
        inputs[viewer.ENTRY]["imports"].append(
            {"path": esm.PREFIX + root, "kind": "import-statement"})
    return data


class EsmTests(unittest.TestCase):
    def test_shared_source_paths_and_rejection(self):
        first, second = [esm.source_paths(esm.profile(name)["files"]) for name in esm.PROFILES]
        self.assertEqual(first, second)
        self.assertEqual(len(first), 237)
        self.assertEqual(first["fp-ts/src/Either.ts"], "fp-ts/es6/Either.js")
        with self.assertRaises(ValueError):
            esm.source_paths({"rxjs/dist/esm/a.js": {}, "rxjs/dist/esm5/a.js": {}})
        with self.assertRaises(ValueError):
            esm.compare_sources(io.BytesIO(b""), first)

    def test_population_and_map(self):
        for name in esm.PROFILES:
            ref = esm.profile(name)
            files = ref["files"]
            self.assertEqual(len(files), 240)
            folder = "esm" if name == "es2015" else "esm5"
            for key, row in tools.index()["mapped"].items():
                path = key.removeprefix(esm.PREFIX)
                if path.startswith("rxjs/"):
                    path = path.replace("rxjs/src/", f"rxjs/dist/{folder}/").removesuffix(".ts")
                    self.assertIn(path + ".js", files)
                else:
                    self.assertEqual(files[path]["sha256"], row["mapped_sha256"])
            data = json.dumps(synthetic(ref)).encode()
            self.assertEqual(esm.compare_graph(data, ref), hashlib.sha256(data).hexdigest())
        with patch.object(esm, "SHA256", "0" * 64), self.assertRaises(ValueError):
            esm.profile("default")

    def test_graph_changes(self):
        ref = esm.profile("default")
        for change in ("extra", "missing", "dynamic", "variant", "edge"):
            data = synthetic(ref)
            inputs = data["inputs"]
            edges = inputs[viewer.ENTRY]["imports"]
            root = esm.PREFIX + ref["roots"][0]
            if change == "extra":
                path = "node_modules/fp-ts/es6/unexpected.js"
                inputs[path] = {"imports": [], "bytes": 2}
                edges.append({"path": path, "kind": "import-statement"})
            elif change == "missing":
                del inputs[root]
            elif change == "dynamic":
                edges[-1]["kind"] = "dynamic-import"
            elif change == "variant":
                data = synthetic(esm.profile("es2015"))
            else:
                inputs[root]["imports"].append({"path": viewer.ENTRY, "kind": "import-statement"})
            with self.subTest(change=change), self.assertRaises(ValueError):
                esm.compare_graph(json.dumps(data).encode(), ref)

    def test_stream_requires_exact_order_bytes_and_end(self):
        def frame(data):
            return len(data).to_bytes(8, "big") + data

        files = {path: {"sha256": hashlib.sha256(b"x").hexdigest()} for path in ("a", "b")}
        a = frame(b"a") + frame(b"x")
        b = frame(b"b") + frame(b"x")
        self.assertEqual(esm.compare_modules(io.BytesIO(a + b), files), 2)
        for data in (b + a, a, a + a, a + b + b"x", a + b[:-1], a + b[:-1] + b"y"):
            with self.assertRaises(ValueError):
                esm.compare_modules(io.BytesIO(data), files)
