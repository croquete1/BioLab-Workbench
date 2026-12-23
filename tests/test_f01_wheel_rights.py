import hashlib
import io
import unittest
import zipfile
from unittest.mock import patch

from scripts import f01_wheel_rights as rights


class WheelRightsTests(unittest.TestCase):
    def test_only_complete_fonts_at_first_offset(self) -> None:
        fonts = {"a": b"abcdef", "b": b"xyz", "empty": b""}
        self.assertEqual(rights._hits(b"xyzabcxyz", fonts), {"b": 0})
        self.assertEqual(rights._hits(b"12abcdef", fonts), {"a": 2})
        self.assertEqual(rights._hits(b"abc-def", fonts), {})

    def test_reject_unknown_system_and_unpinned_inputs(self) -> None:
        for system in ("macos", "linux", "windows"):
            with self.subTest(system=system), self.assertRaises(ValueError):
                rights.compare(system, b"wrong", b"", b"", b"")

    def test_alternatives_cannot_cross_systems(self) -> None:
        def digest(data: bytes) -> str:
            return hashlib.sha256(data).hexdigest()

        with (
            patch.object(rights, "RDKIT_WHEELS") as specs,
            patch.dict(rights.NIGHTLY, linux=digest(b"pillow-linux")),
            patch.dict(rights.ABI3, linux=digest(b"abi3-linux")),
        ):
            specs["linux"].sha256 = digest(b"stable")
            for pillow, abi in ((b"pillow-win", b"abi3-linux"), (b"pillow-linux", b"abi3-win")):
                with self.assertRaisesRegex(ValueError, "Identidade"):
                    rights.compare("linux", b"stable", b"", pillow, abi)

    def test_header_and_font_pins(self) -> None:
        header = b"0x01,0x02,0xff"
        font = b"fixture"
        stream = io.BytesIO()
        with zipfile.ZipFile(stream, "w") as archive:
            archive.writestr("a.ttf", font)
        with (
            zipfile.ZipFile(stream) as archive,
            patch.object(rights, "ROBOTO_HEADER", hashlib.sha256(header).hexdigest()),
            patch.object(rights, "ROBOTO", hashlib.sha256(b"\x01\x02\xff").hexdigest()),
            patch.object(rights, "FONT_PINS", {"a.ttf": hashlib.sha256(font).hexdigest()}),
        ):
            self.assertEqual(rights._fonts(archive, header), {"a.ttf": font, "Roboto": b"\x01\x02\xff"})
            with self.assertRaises(ValueError):
                rights._fonts(archive, header + b"0x00")
            with patch.dict(rights.FONT_PINS, {"b.ttf": "missing"}), self.assertRaises(ValueError):
                rights._fonts(archive, header)
