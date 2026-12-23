import hashlib
import unittest

from scripts import f01_rdkit_matrix as matrix


class MatrixTests(unittest.TestCase):
    def test_exact_name_and_digest(self):
        digest = hashlib.sha256(b"archive").hexdigest()
        log = (b"tZ win-64\\lib.conda\r\ntZ ---\r\ntZ -- Size: 7\r\ntZ -- SHA256: "
               + digest.encode() + b"\r\n")
        row = ("win-64/lib.conda", "116", hashlib.sha256(log).hexdigest(), digest)
        self.assertEqual(matrix.verify(row, log, b"archive")["sha256"], digest)
        for data in (log + log, log.replace(b"lib.", b"xlib."), log.replace(b"Size", b"Note")):
            with self.assertRaises(ValueError):
                matrix.inspection(data, row[0])
        for data, package in ((log + b" ", b"archive"), (log, b"other")):
            with self.assertRaises(ValueError):
                matrix.verify(row, data, package)
