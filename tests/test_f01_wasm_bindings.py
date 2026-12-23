import unittest

from scripts.f01_wasm_bindings import boundary, registrations


HEADER = bytes.fromhex("01 01 7f")
END = b"\x0b"


class BindingTests(unittest.TestCase):
    def test_registration_with_guard(self):
        guard = bytes.fromhex("41 02 2d 00 00 45 04 40 41 02 41 01 3a 00 00")
        free = b"\x41\x01" * 8 + b"\x10\x05"
        self.assertEqual(registrations(HEADER + guard + free + END * 2),
                         [(len(HEADER + guard), 5, [1] * 8)])
        with self.assertRaises(ValueError):
            registrations(HEADER + guard.replace(b"\x02\x2d", b"\x03\x2d") + free + END * 2)

    def test_method_zero_adjustment(self):
        allocation = bytes.fromhex("41 08 10 33 22 00 41 00 36 02 04 20 00 41 09 36 02 00")
        tail = b"\x41\x01" * 6 + bytes.fromhex("20 00 41 00 41 00 41 00 10 00")
        body = HEADER + allocation + tail + END
        self.assertEqual(registrations(body), [(3, 0, [1] * 6 + [9])])
        for bad in (body[:-1], body + END, body.replace(b"\x41\0\x36", b"\x41\1\x36"),
                    HEADER + b"\x10\x05" + END, HEADER + b"\xff" + END):
            with self.assertRaises(ValueError):
                registrations(bad)

    def test_shortest_direct_path_does_not_follow_indirect_calls(self):
        graph = {
            4: dict(calls=[5, 6], indirect_types=[2]),
            5: dict(calls=[4, 6], indirect_types=[]),
            6: dict(calls=[0], indirect_types=[]),
        }
        self.assertEqual(boundary(4, graph, {0: "a", 1: "b"}),
                         dict(import_paths={"a": [4, 6, 0]}, indirect_callers=[4]))
