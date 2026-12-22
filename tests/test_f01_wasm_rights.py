import hashlib
import io
import json
import unittest
from unittest.mock import patch

from scripts import f01_wasm_rights as report


class WasmRightsTests(unittest.TestCase):
    def test_fixed_formula_comparison(self) -> None:
        fixture = {"input": "CCO", "inchi": "InChI=1S/C2H6O/c1-2-3/h3H,2H2,1H3",
                   "python_formula": "C2H6O", "python_atoms": 3, "wasm_atoms": 3}
        data = json.dumps(fixture).encode()
        self.assertEqual(report.compare_fixture(data), {
            "fixture_match": True, "executed": False, "provenance_verified": False,
        })
        for change in ({"input": "COC"}, {"inchi": "InChI=1S/C2H6O/c1-3-2/h1-2H3"},
                       {"inchi": "InChI=1S/C2H6O"}, {"python_atoms": 3.0}, {"wasm_atoms": True},
                       {"wasm_atoms": 2}, {"python_formula": "C2H4O"}, {"executed": True}):
            with self.subTest(change=change), self.assertRaises(ValueError):
                report.compare_fixture(json.dumps(fixture | change).encode())
        for bad in (b"{}", b"null", b" " * 513, b'{"input":"CCO",' + data[1:]):
            with self.assertRaises(ValueError):
                report.compare_fixture(bad)

    def test_util_rejects_noncanonical_source(self) -> None:
        with self.assertRaises(ValueError):
            report._project_util(b"&& defined(__APPLE__)")

    def test_log_match_never_authenticates_or_proves_composition(self) -> None:
        targets = json.loads(report.LINK_INDEX.read_bytes())["targets"]
        log = "".join(f"Linking CXX static library libRDKit{name}.a\n" for name in targets).encode()
        with patch.object(report, "BUILD_LOG", hashlib.sha256(log).hexdigest()):
            result = report.inspect_link_log(log)
            for flag in ("log_authenticated", "original_link_map", "composition_verified"):
                self.assertFalse(result[flag])
            self.assertIsNone(result["inchi"])
        for bad in (log + log, log.split(b"\n", 1)[1]):
            with patch.object(report, "BUILD_LOG", hashlib.sha256(bad).hexdigest()):
                with self.assertRaisesRegex(ValueError, "Bibliotecas"):
                    report.inspect_link_log(bad)

    def test_graph_coverage(self) -> None:
        index = json.loads(report.LINK_INDEX.read_bytes())
        groups = report._link_groups(index["direct"], index["targets"])
        self.assertEqual(len(groups["direct"]), 20)
        self.assertEqual(len(groups["transitive"]), 18)
        self.assertIn("Inchi", groups["transitive"])
        self.assertFalse(index["original_link_map"])

    def test_missing_edges_and_targets(self) -> None:
        for graph in ({"a": ["b"]}, {"a": [], "b": []}):
            with self.assertRaises(ValueError):
                report._link_groups(["a"], graph)
        with self.assertRaises(ValueError):
            report._link_groups(["a", "a"], {"a": []})

    def test_unpinned_log_and_archive(self) -> None:
        with self.assertRaises(ValueError):
            report.inspect_link_log(b"Linking C static library libRDKitInchi.a")
        with self.assertRaises(ValueError):
            report._inchi_notices(b"", b"invalid")

    def test_import_kinds_and_limits(self) -> None:
        self.assertEqual(report._function_imports(b"\x01\x01a\x01b\x00\x02"), {"b": 2})
        with self.assertRaises(ValueError):
            report._function_imports(b"\x01\x01a\x01b\x02\x02")
        self.assertEqual(report._memory(b"\x01\x01\x80\x02\x80\x80\x04"), (2**24, 2**32))
        for invalid in (b"\x01\x00\x01", b"\x01\x01\x02\x01", b"\x01\x01\x01\x81\x80\x04"):
            with self.assertRaises(ValueError):
                report._memory(invalid)

    def test_loader_names_and_namespace(self) -> None:
        names = "abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVW"
        imports = dict.fromkeys(names, 0)
        source = ("var imports={a:wasmImports};var wasmImports={"
                  + ",".join(key + ":fn" for key in names)
                  + "};function applySignatureConversions").encode()
        groups = report._loader_groups(source, imports)
        self.assertEqual(groups["heap"], "G")
        self.assertEqual(groups["file_mapping"], "IJ")
        for bad in (source.replace(b"a:fn", b"b:fn"), source.replace(b"a:wasm", b"b:wasm"),
                    source.replace(b",W:fn", b"")):
            with self.assertRaises(ValueError):
                report._loader_groups(bad, imports)
        for data in (b"\x01a\x01b\x00\x00", b"\x01b\x01a\x00\x00"):
            with self.assertRaises(ValueError):
                report._function_imports(b"\x02" + data * 2)

    def test_scattered_data_and_overwrite(self) -> None:
        section = (b"\x03\x00\x41\x02\x0b\x02ab"
                   b"\x00\x41\x06\x0b\x01d"
                   b"\x00\x41\x03\x0b\x01c")
        self.assertEqual(report._prefix(section, 3), b"\0\0ac\0\0d")

    def test_reject_invalid_sections(self) -> None:
        for section in (
            b"\x00",
            b"\x01\x01\x41\x00\x0b\x00",
            b"\x01\x00\x41\x7f\x0b\x00",
            b"\x01\x00\x41\x00\x0c\x00",
            b"\x01\x00\x41\x00\x0b\x02a",
            b"\x01\x00\x41\x00\x0b\x00x",
            b"\x01\x00\x41\x80\x80\x80\x01\x0b\x01a",
        ):
            with self.subTest(section=section), self.assertRaises(ValueError):
                report._prefix(section, 1)

    def test_integer_limits(self) -> None:
        self.assertEqual(report._number(io.BytesIO(b"\xc0\x00"), signed=True), 64)
        self.assertEqual(report._number(io.BytesIO(b"\xff\xff\xff\xff\x0f")), 2**32 - 1)
        for raw in (b"", b"\x80", b"\xff" * 5, b"\xff\xff\xff\xff\x10"):
            with self.assertRaises(ValueError):
                report._number(io.BytesIO(raw))

    def test_unpinned_archives_rejected_before_parsing(self) -> None:
        for inspect in (report.inspect_npm, report.inspect_ubuntu):
            with self.assertRaisesRegex(ValueError, "Identidade"):
                inspect(b"invalid")
