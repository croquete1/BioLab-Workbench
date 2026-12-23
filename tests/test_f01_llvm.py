import hashlib
import io
import sys
import tarfile
import unittest
from unittest.mock import patch

from scripts import f01_llvm as llvm


class LLVMTests(unittest.TestCase):
    def sample(self, entries):
        raw = io.BytesIO()
        with tarfile.open(fileobj=raw, mode="w") as archive:
            for name, value in entries:
                member = tarfile.TarInfo("test/bin/" + name)
                if isinstance(value, str):
                    member.type = tarfile.SYMTYPE
                    member.linkname = value
                    archive.addfile(member)
                else:
                    member.size = len(value)
                    archive.addfile(member, io.BytesIO(value))
        data = raw.getvalue()
        doc = {"archive": "test.tar.zst", "expanded_bytes": 1,
               "sha256": hashlib.sha256(data).hexdigest(),
               "aliases": {"bin/cc": "compiler"},
               "members": {"llvm/bin/cc": [1, hashlib.sha256(b"x").hexdigest()]}}
        return io.BytesIO(data), doc

    def compare(self, entries):
        stream, doc = self.sample(entries)
        with tarfile.open(fileobj=stream, mode="r|") as archive:
            count = llvm.compare_members(archive, doc)
        if sys.version_info >= (3, 14):
            from compression import zstd

            compressed = zstd.compress(stream.getvalue())
            doc["sha256"] = hashlib.sha256(compressed).hexdigest()
            self.assertEqual(llvm.verify(io.BytesIO(compressed), doc), count)
        else:
            stream.seek(0)
            with self.assertRaises(ImportError):
                llvm.verify(stream, doc)
        return count

    def test_selected_sources(self):
        link = ("cc", "compiler")
        regular = ("compiler", b"x")
        self.assertEqual(self.compare([link, regular]), 1)
        for entries in ([regular], [link], [link, regular, regular], [link, link, regular],
                        [link, ("compiler", b"y")], [link, ("compiler", "host")],
                        [("cc", "../compiler"), regular]):
            with self.subTest(entries=entries), self.assertRaises(ValueError):
                self.compare(entries)

    def test_reject_before_parsing(self):
        stream, doc = self.sample([])
        with patch.object(tarfile, "open", side_effect=AssertionError):
            with patch.object(llvm, "MAX_TOOL", 1), self.assertRaises(ValueError):
                llvm.verify(stream, doc)
            with self.assertRaises(ValueError):
                llvm.verify(io.BytesIO(b"wrong"), doc)
