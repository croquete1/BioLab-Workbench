"""Comparação sem downloads ou executáveis."""

import hashlib
import io
import tarfile
import unittest
from unittest.mock import patch

from scripts import f01_conda_receipt as receipt


class ReceiptTests(unittest.TestCase):
    def test_inventory(self):
        files = b"lib/OpenMMPME.dll\nlib/demo.MAP\n"
        sample = receipt.Sample("fixture", 1, "0" * 64, hashlib.sha256(files).hexdigest())
        data = io.BytesIO()
        with tarfile.open(fileobj=data, mode="w") as archive:
            for name, body in (("info/files", files),
                               ("info/index.json", b'{"depends":["cuda-version 12","other"]}')):
                entry = tarfile.TarInfo(name)
                entry.size = len(body)
                archive.addfile(entry, io.BytesIO(body))
        info = data.getvalue()
        report = receipt.inventory(info, sample)
        self.assertEqual(report["maps"], ["lib/demo.MAP"])
        self.assertEqual(report["pme"], ["lib/OpenMMPME.dll"])
        self.assertEqual(report["cuda"], ["cuda-version 12"])
        for flag in ("producer_qualified", "attestation_verified", "immutable_transfer_verified",
                     "execution_authorized", "redistribution_authorized"):
            self.assertIs(report[flag], False)
        with self.assertRaises(ValueError):
            receipt.inventory(info.replace(b"demo", b"test"), sample)

    def test_reject_before_parsing(self):
        sample = receipt.Sample("fixture", 3, hashlib.sha256(b"abc").hexdigest(), "0" * 64)
        with patch.dict(receipt.SAMPLES, {"fixture": sample}), patch.object(receipt.zipfile, "ZipFile") as reader:
            for data in (b"", b"ab", b"abd", b"abcd"):
                with self.assertRaises(ValueError):
                    receipt.inspect(io.BytesIO(data), "fixture")
            reader.assert_not_called()
