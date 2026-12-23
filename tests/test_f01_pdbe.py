import hashlib
import io
import unittest
from unittest.mock import patch
import zipfile

from scripts import f01_pdbe as pdbe


class PdbeTests(unittest.TestCase):
    def test_exact_ci_set_and_bytes(self):
        buffer = io.BytesIO()
        with zipfile.ZipFile(buffer, "w") as archive:
            archive.writestr("a.js", b"fixture")
        raw = buffer.getvalue()
        with patch.dict(pdbe.ARCHIVES, build=hashlib.sha256(raw).hexdigest()):
            files = {"build/a.js": b"fixture", "lib/b.js": b"other"}
            self.assertEqual(pdbe.compare(files, "build", raw), 1)
            for different in ({}, {"build/a.js": b"x"}, dict(files, **{"build/b.js": b""})):
                with self.assertRaises(ValueError):
                    pdbe.compare(different, "build", raw)
            with self.assertRaises(ValueError):
                pdbe.compare(files, "build", raw + b"x")

    def test_inline_payload_requires_single_exact_match(self):
        sample = b"data:application/octet-stream;base64,YQ=="
        digest = hashlib.sha256(b"a").hexdigest()
        with patch.object(pdbe, "ENCODER", digest):
            self.assertEqual(pdbe.embedded_encoder(sample), digest)
            for bad in (b"", sample + b" " + sample, sample[:-4] + b"Yg=="):
                with self.assertRaises(ValueError):
                    pdbe.embedded_encoder(bad)

    def test_attestation_identity_and_duplicate_keys(self):
        for bad in (b"{}", b'{"a":1,"a":2}'):
            with self.assertRaises(ValueError):
                pdbe.statements(bad, b"")
        with self.assertRaises(ValueError):
            pdbe.review(b"unknown", b"", b"", b"", b"", b"")
