import importlib.util
import io
from pathlib import Path
import platform
import sys
import struct
import unittest

from scripts import f01_openmm_composition as audit


def pe(name: bytes, role: str = "core") -> bytes:
    data = bytearray(1024)
    data[:2] = b"MZ"
    struct.pack_into("<I", data, 60, 64)
    struct.pack_into("<4sHHIIIHH", data, 64, b"PE\0\0", 0x8664, 1, 0, 0, 0, 240, 0x2000)
    struct.pack_into("<H", data, 88, 0x20b)
    struct.pack_into("<I", data, 196, 16)
    struct.pack_into("<II", data, 208, 4096, 40)
    struct.pack_into("<III", data, 340, 4096, 512, 512)
    struct.pack_into("<I", data, 524, 4160)
    data[576:576+len(name)] = name
    struct.pack_into("<II", data, 200, 4224, 96)
    struct.pack_into("<I", data, 652, 4264)
    library = (audit.TARGETS[role] + ".dll").encode()
    data[680:680+len(library)] = library
    return bytes(data)


def elf(name: bytes, role: str = "core") -> bytes:
    data = bytearray(512)
    data[:7] = b"\x7fELF\x02\x01\x01"
    struct.pack_into("<HH", data, 16, 3, 62)
    struct.pack_into("<Q", data, 32, 64)
    struct.pack_into("<HH", data, 54, 56, 2)
    struct.pack_into("<IIQQQQ", data, 64, 1, 0, 0, 4096, 0, 512)
    struct.pack_into("<IIQQQQ", data, 120, 2, 0, 192, 4288, 0, 80)
    struct.pack_into("<QQQQQQ", data, 192, 1, 1, 5, 4416, 10, 64)
    struct.pack_into("<QQ", data, 240, 14, 32)
    library = ("lib" + audit.TARGETS[role] + ".so").encode()
    data[352:352+len(library)] = library
    data[321:321+len(name)] = name
    return bytes(data)


class CompositionTests(unittest.TestCase):
    def test_pins(self):
        records = audit.pinned("f01-openmm-contributions.json", audit.CONTRIBUTIONS)
        self.assertEqual({row["pr"] for row in records.values()}, {1582, 2626, 4870})
        with self.assertRaises(ValueError):
            audit.sources(io.BytesIO())

    def test_indirect_and_cycle(self):
        a, b, c = [audit.PREFIX + name for name in ("a.h", "b.h", "c.h")]
        files = {a: b'#include "b.h"', b: b'# include <a.h>', c: b"",
                 "cpu.cpp": b'#include "jama/a.h"\n#include <a.h>'}
        self.assertEqual(audit.consumers(files, {b, c}), {b: ["cpu.cpp"], c: []})

    def test_direct_imports(self):
        for system, sample, core, plugin in (
            ("windows-x64", pe, b"OpenMM.dll", b"OPENMMPME.dll"),
            ("linux-x64", elf, b"libOpenMM.so", b"libOpenMMPME.so"),
        ):
            for role in ("cpu", "pme"):
                result = audit.image(sample(core, role), system, role)
                self.assertEqual(result["direct_dependencies"], [core.decode()])
            for data, role in ((sample(core), "core"), (sample(plugin, "cpu"), "cpu"),
                               (sample(plugin), "core"), (sample(b"other", "cpu"), "cpu"),
                               (sample(b"../OpenMM.dll"), "core"), (sample(core, "cpu")[:-1], "cpu")):
                with self.assertRaises(ValueError):
                    audit.image(data, system, role)
            self.assertEqual(audit.image(sample(b"other"), system, "core")["bytes"],
                             len(sample(b"other")))

    @unittest.skipUnless(sys.platform in ("win32", "linux")
                         and platform.machine().lower() in ("amd64", "x86_64"), "x64 only")
    def test_native_extension_as_data(self):
        spec = importlib.util.find_spec("_ssl")
        if not spec or not spec.origin or spec.origin == "built-in":
            self.skipTest("No separate Python SSL extension")
        reader = audit.pe_imports if sys.platform == "win32" else audit.elf_imports
        self.assertTrue(reader(Path(spec.origin).read_bytes()))

    def test_bad_library_names(self):
        for system, sample, field, invalid in (
            ("windows-x64", pe, 652, (0, 4224, 4319, 4320)),
            ("linux-x64", elf, 248, (0, 63, 64)),
            ("linux-x64", elf, 240, (0, 5, 10)),
        ):
            for value in invalid:
                data = bytearray(sample(b"other"))
                struct.pack_into("<I", data, field, value)
                with self.subTest(system=system, value=value), self.assertRaises(ValueError):
                    audit.image(bytes(data), system, "core")

    def test_ranges(self):
        with self.assertRaises(ValueError):
            audit.offset([(1, 0, 30), (10, 2, 40)], 15, 2)
        delayed = bytearray(pe(b"OpenMM.dll"))
        delayed[304] = 1
        with self.assertRaises(ValueError):
            audit.pe_imports(delayed)
        out_of_bounds = bytearray(elf(b"libOpenMM.so"))
        struct.pack_into("<Q", out_of_bounds, 200, 64)
        with self.assertRaises(ValueError):
            audit.elf_imports(out_of_bounds)
