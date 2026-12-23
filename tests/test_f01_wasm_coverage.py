import json
import os
import unittest
from unittest.mock import patch

from scripts import f01_wasm_coverage as coverage
from scripts import f01_wasm_host as host


class CoverageTests(unittest.TestCase):
    def test_offsets(self):
        rows = coverage.bodies(b"\2\0\1", b"\2\2\0\x0b\1x", 100, 49)
        self.assertEqual([(r["offset"], r["index"], r["type_index"]) for r in rows],
                         [(102, 49, 0), (105, 50, 1)])

    def test_invalid_framing(self):
        for code in (b"\0", b"\1\0", b"\1\2x", b"\1\1xx"):
            with self.assertRaises(ValueError):
                coverage.bodies(b"\1\0", code, 0, 0)

    def test_index(self):
        refs = json.loads(coverage.INDEX.read_bytes())["references"]
        memory = b"\0".join(p.encode() for p in refs)
        lines = []
        for _, name, _, target in refs.values():
            if target:
                folder, file = name.rsplit("/", 1)
                lines.append(f"Building CXX object {folder}/CMakeFiles/{target}.dir/{file}.o")
        log = "\n".join(lines).encode()
        self.assertEqual(len(lines), 111)
        self.assertEqual(coverage.references(memory, log), refs)
        for data, build in ((memory, b""), (memory + b"\0/src/extra", log)):
            with self.assertRaises(ValueError):
                coverage.references(data, build)

    def test_unknown_package(self):
        with self.assertRaises(ValueError):
            coverage.inventory(b"", b"")

    @patch.object(host.shutil, "which", return_value=None)
    def test_missing_node(self, _which):
        with self.assertRaises(FileNotFoundError):
            host.probe()

    def test_ci_host(self):
        if os.environ.get("GITHUB_ACTIONS") == "true":
            result = host.probe()
            self.assertEqual(result["initial"], 16 * 1024 * 1024)
            self.assertFalse(result["isolation_verified"])
            print("F01_WASM_HOST=" + json.dumps(result))
