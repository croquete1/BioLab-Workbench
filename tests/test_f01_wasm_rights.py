import io
import unittest

from scripts import f01_wasm_rights as report


class WasmRightsTests(unittest.TestCase):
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
