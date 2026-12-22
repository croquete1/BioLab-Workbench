import hashlib
import io
import json
import unittest
import zipfile
from unittest.mock import patch

from scripts import f01_package_evidence as evidence


def mapping(paths: list[str], texts: list[str]) -> bytes:
    return json.dumps({"sources": paths, "sourcesContent": texts}).encode()


class PackageEvidenceTests(unittest.TestCase):
    def test_inactive_replacements(self) -> None:
        python = b"find_package(Python COMPONENTS Interpreter Development.Module Development.Embed NumPy)"
        locker = b"struct RecursiveLocker {"
        setup = python + b"\n" + locker
        header = b"struct RDKIT_SUBSTRUCTMATCH_EXPORT RecursiveLocker {"
        evidence._check_replacements(setup, b"", header)
        for cmake, source in ((python, header), (b"", locker), (b"", b"")):
            with self.assertRaises(ValueError):
                evidence._check_replacements(setup, cmake, source)

    def test_compare_published_bytes(self) -> None:
        stream = io.BytesIO()
        with zipfile.ZipFile(stream, "w") as archive:
            archive.writestr("a.whl", b"ci")
        data = stream.getvalue()
        for published in (b"ci", b"other"):
            pin = evidence.Wheel(
                "a.whl",
                hashlib.sha256(data).hexdigest(),
                hashlib.sha256(published).hexdigest(),
            )
            with patch.object(evidence, "WINDOWS", pin):
                if published == b"ci":
                    evidence.verify_rdkit(data, published, windows=True)
                else:
                    with self.assertRaisesRegex(ValueError, "CI e PyPI"):
                        evidence.verify_rdkit(data, published, windows=True)

    def test_reject_before_parsing(self) -> None:
        with self.assertRaisesRegex(ValueError, "SHA-256"):
            evidence.verify_rdkit(b"invalid", b"", windows=False)
        with self.assertRaisesRegex(ValueError, "SHA-256"):
            evidence.verify_molstar(b"invalid")

    def test_index_uses_image_bytes_and_sorted_paths(self) -> None:
        doc = mapping(
            ["../../src/b.jpg", "../../node_modules/c", "../../src/a.ts"],
            ["images/b.jpg", "external", ""],
        )
        self.assertEqual(
            evidence._source_index(doc, {"images/b.jpg": b"hello\n"}.__getitem__),
            b"e69de29bb2d1d6434b8b29ae775ad8c2e48c5391  src/a.ts\n"
            b"ce013625030ba8dba906f756967f9e9ca394464a  src/b.jpg\n",
        )

    def test_invalid_maps(self) -> None:
        path = "../../src/b.jpg"
        for doc in (
            mapping([path], []),
            mapping([path], ["images/a.jpg"]),
            mapping(["../../src/a.ts"] * 2, ["a", "a"]),
        ):
            with self.subTest(doc=doc), self.assertRaises(ValueError):
                evidence._source_index(doc, bytes.fromhex)
