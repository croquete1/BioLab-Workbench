import base64
import hashlib
import io
import unittest
import zipfile
from dataclasses import replace
from unittest.mock import patch

from scripts import f01_wheel_closure as closure


def fixture(name: str, *, corrupt: bool = False) -> bytes:
    version = closure.VERSIONS[name]
    prefix = f"{name}-{version}.dist-info/"
    data = f"Name: {name}\nVersion: {version}\n"
    if name == "rdkit":
        data += "Requires-Dist: numpy\nRequires-Dist: Pillow\n"
    if name == "pillow":
        data += 'Requires-Dist: furo; extra == "docs"\n'
    digest = base64.urlsafe_b64encode(hashlib.sha256(data.encode()).digest()).decode().rstrip("=")
    stream = io.BytesIO()
    with zipfile.ZipFile(stream, "w") as archive:
        archive.writestr(prefix + "METADATA", data + ("x" if corrupt else ""))
        archive.writestr(
            prefix + "RECORD",
            f"{prefix}METADATA,sha256={digest},{len(data)}\n{prefix}RECORD,,\n",
        )
    return stream.getvalue()


class WheelClosureTests(unittest.TestCase):
    def test_inventory_does_not_authorize_execution(self) -> None:
        archives = {name: fixture(name) for name in closure.VERSIONS}
        pins = {k: hashlib.sha256(v).hexdigest() for k, v in archives.items() if k != "rdkit"}
        spec = closure.RDKIT_WHEELS["linux"]
        candidate = replace(spec, sha256=hashlib.sha256(archives["rdkit"]).hexdigest())
        with patch.dict(closure.DEPENDENCIES, linux=pins), patch.dict(
            closure.RDKIT_WHEELS, linux=candidate
        ):
            report = closure.inventory("linux", archives)
            self.assertFalse(report["execution_authorized"])
            self.assertEqual(report["missing_from_scope"], ["numpy", "pillow"])
            self.assertEqual(report["requirements"], {
                "rdkit": ["numpy", "pillow"], "numpy": [], "pillow": [],
            })
            with self.assertRaisesRegex(ValueError, "SHA-256"):
                closure.inventory("windows", archives)

    def test_wrong_set_or_digest_rejected_before_parsing(self) -> None:
        for archives in ({}, dict.fromkeys(closure.VERSIONS, b"wrong")):
            with self.assertRaises(ValueError):
                closure.inventory("windows", archives)

    def test_corrupt_record(self) -> None:
        with zipfile.ZipFile(io.BytesIO(fixture("numpy", corrupt=True))) as bundle:
            with self.assertRaisesRegex(ValueError, "RECORD"):
                list(closure._members(bundle, "numpy-2.5.5.dist-info/"))

    def test_no_arbitrary_markers(self) -> None:
        metadata = b"Name: pillow\nVersion: 13.0.0\nRequires-Dist: other"
        for suffix in (b"", b'; python_version > "3" or extra == "docs"'):
            with self.assertRaisesRegex(ValueError, "Depend"):
                closure._requirements(metadata + suffix, "pillow")
