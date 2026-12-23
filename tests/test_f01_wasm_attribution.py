import hashlib
import os
import unittest

from scripts import f01_wasm_attribution as attribution
from scripts import f01_wasm_host as host


class AttributionTests(unittest.TestCase):
    def test_instruction_boundaries(self):
        # O valor f32 contém bytes que parecem uma chamada e uma constante.
        body = bytes.fromhex("00 43 10 01 41 07 1a 41 07 10 02 11 04 00 0b")
        self.assertEqual(attribution.scan(body, {7: "file"}),
                         dict(calls=[2], path_constants=["file"], indirect_types=[4]))

    def test_signed_and_delegate(self):
        body = bytes.fromhex("00 06 40 41 7f 1a 18 00 0b")
        self.assertEqual(attribution.scan(body, {127: "file"})["path_constants"], [])

    def test_reject_incomplete_unknown_or_trailing(self):
        for body in ("00 10", "00 41 80", "00 ff 0b", "00 0b 0b", "00 11 01 01 0b"):
            with self.assertRaises(ValueError):
                attribution.scan(bytes.fromhex(body), {})

    def test_signatures(self):
        data = bytes.fromhex("02 60 02 7f 7e 00 60 00 01 7c")
        self.assertEqual(attribution.signatures(data), ["vij", "d"])
        for bad in (data[:-1], data + b"x", data[:-1] + b"\x01"):
            with self.assertRaises(ValueError):
                attribution.signatures(bad)

    def test_host_shapes(self):
        if os.environ.get("GITHUB_ACTIONS") == "true":
            shapes = host.probe()["shapes"]
            self.assertEqual(len(shapes), 49)
            self.assertEqual(len(set(shapes)), 23)
            self.assertEqual(hashlib.sha256(",".join(shapes).encode()).hexdigest(),
                             "d432789fbc70a99956e7cc661b341ba582bb037a725263f8c23696e4b588cc91")
