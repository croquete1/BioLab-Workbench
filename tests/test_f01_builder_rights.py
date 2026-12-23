"""Regression tests for the 106 pinned builder packages."""

from collections import Counter
import io
import tarfile
import unittest

from scripts import f01_builder_rights as audit


class BuilderRightsTests(unittest.TestCase):
    def test_exact_scope_and_source_links(self):
        doc = audit.pinned("f01-builder-rights.json", audit.RIGHTS_SHA256)
        pins = audit.pinned("f01-source-recovery.json", audit.RECOVERY_SHA256)
        rows = doc["packages"]
        self.assertEqual(set(rows), {k for k, v in pins["payloads"].items() if not v["notices"]})
        self.assertEqual(len(rows), 106)
        self.assertEqual(len(doc["sources"]), 99)
        self.assertEqual(set(doc["sources"]), {r["source"] for r in rows.values()})
        self.assertEqual(Counter(r["evidence"] for r in rows.values()), {
            "empty_payload": 2, "embedded_review": 8, "source_notice": 94, "declaration_only": 2,
        })
        for row in rows.values():
            self.assertEqual(row["review"], audit.review_flags(row))
            self.assertEqual(row["evidence"], audit.classify(row, doc["sources"][row["source"]]))
        self.assertIn("agpl_review", rows["libdb-6.2.32-6-x86_64"]["review"])
        self.assertIn("repository_license_differs", rows["pacman-mirrors-20261201-1-any"]["review"])
        self.assertIn("embedded_public_suffix_list", rows["perl-io-socket-ssl-2.099-2-any"]["review"])

    def test_embedded_is_not_a_license_file(self):
        data = io.BytesIO()
        with tarfile.open(fileobj=data, mode="w") as archive:
            for name in ("a/lib/A/B.pm", "a/AUTHORS", "a/go-licenses.bash", "a/README"):
                raw = b"same terms" if name.endswith(".pm") else b"example"
                member = tarfile.TarInfo(name)
                member.size = len(raw)
                archive.addfile(member, io.BytesIO(raw))
            link = tarfile.TarInfo("a/LICENSE")
            link.type = tarfile.SYMTYPE
            link.linkname = "a/AUTHORS"
            archive.addfile(link)
        data.seek(0)
        texts = audit.scan_texts(data, perl_module=True)
        self.assertEqual(set(texts), {"a/lib/A/B.pm", "a/AUTHORS"})
        self.assertEqual(audit.classify({"installed_bytes": 1}, {"texts": {"a": texts}}),
                         "embedded_review")

    def test_attribution_alone_is_insufficient(self):
        evidence = {"texts": {"tree": {"AUTHORS": {"kind": "attribution"}}}}
        self.assertEqual(audit.classify({"installed_bytes": 2}, evidence), "declaration_only")

    def test_incomplete_stream_is_rejected(self):
        with self.assertRaises(ValueError):
            audit.verify(io.BytesIO(b"partial"))
