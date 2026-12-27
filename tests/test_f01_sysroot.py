import hashlib
import io
import json
from pathlib import Path
import sys
import unittest
from unittest.mock import patch

from scripts import f01_sysroot as linux


class SysrootTests(unittest.TestCase):
    def setUp(self):
        path = Path(__file__).resolve().parents[1] / "docs" / "f01" / "data" / "f01-sysroot.json"
        self.data = path.read_bytes().replace(b"\r\n", b"\n")
        self.rows = json.loads(self.data)["packages"]

    def test_build_record_pairs(self):
        def frame(raw):
            return len(raw).to_bytes(8, "big") + raw

        def verify(files):
            pins = {k: (len(v), hashlib.sha256(v).hexdigest()) for k, v in files.items()}
            data = b"".join(frame(k.encode()) + frame(files[k]) for k in sorted(files))
            with patch.object(linux, "BUILD_RECORDS", pins):
                return linux.compare_records(io.BytesIO(data), members)

        members = {"pool/main/a/alpha/a.deb": (12, "a" * 64)}
        info = b"Checksums-Sha256:\n " + b"a" * 64 + b" 12 a.deb\n"
        link = f" {hashlib.sha256(info).hexdigest()} {len(info)} alpha_1.buildinfo\n".encode()
        pair = {"alpha_1.buildinfo": info, "alpha_1.changes": info + link}
        self.assertEqual(verify(pair), 2 * len(info) + len(link))
        for bad in (info, info + link + link, info.replace(b"12", b"13") + link,
                    info + link.replace(b"alpha", b"other"), info.replace(b"Sha256", b"Sha1") + link):
            with self.assertRaises(ValueError):
                verify({**pair, "alpha_1.changes": bad})
        with self.assertRaises(ValueError):
            verify({"alpha_1.buildinfo": info})
        members["pool/main/b/beta/b.deb"] = (1, "b" * 64)
        with self.assertRaises(ValueError):
            verify(pair)

    def test_pinned_build_record_inventory(self):
        self.assertEqual(len(linux.BUILD_RECORDS), 14)
        self.assertEqual(sum(size for size, _ in linux.BUILD_RECORDS.values()), 345179)
        with self.assertRaises(ValueError):
            linux.compare_records(io.BytesIO(b""), linux.reference(io.BytesIO(self.data)))

    def test_pinned_ranges(self):
        if sys.platform == "linux":
            linux.reference(io.BytesIO(self.data), versions=True)
            self.rows["libc-dev-bin"]["depends"] = "libc6 (<< 2.39)"
            with self.assertRaises(ValueError):
                linux.check_packages(self.rows, versions=True)
        else:
            with self.assertRaises(ValueError):
                linux.reference(io.BytesIO(self.data), versions=True)

    def test_unavailable_comparator(self):
        with patch.object(sys, "platform", "linux"), patch.object(
                linux.subprocess, "run", side_effect=FileNotFoundError) as run:
            with self.assertRaises(ValueError):
                linux.check_version("--help", "=", "1")
            run.assert_not_called()
            with self.assertRaises(ValueError):
                linux.check_version("2.39", ">>", "2.38")
            run.assert_called_once()

    def test_unknown_constraint(self):
        self.rows["libc-dev-bin"]["depends"] = "libc6 (!= 2.39)"
        with self.assertRaises(ValueError):
            linux.check_packages(self.rows)

    def test_reject_unsupported_dependency_syntax(self):
        for field in ("depends", "pre"):
            for value in ("libc6:arm64", "libc6 | libc6:arm64", "libc6 |", ",libc6",
                          "libc6,,libc6", "libc6 (>= )", "libc6 (>= bad)", "libc6 (<= 3)"):
                with self.subTest(field=field, value=value), self.assertRaises(ValueError):
                    row = self.rows["libc-dev-bin"].copy()
                    row[field] = value
                    linux.check_packages({**self.rows, "libc-dev-bin": row})

    def test_first_alternative_and_epoch(self):
        self.assertEqual(linux.selected_dependencies("libc6-dev | libc-dev,libcrypt1 (= 1:4.4)"),
                         [("libc6-dev", "", ""), ("libcrypt1", "=", "1:4.4")])

    def test_notice_cannot_use_unselected_alternative(self):
        row = self.rows["libasan8"]
        row["depends"] = "libc6 | " + row["depends"]
        with self.assertRaises(ValueError):
            linux.check_packages(self.rows)

    def test_inventory(self):
        members = linux.reference(io.BytesIO(self.data.replace(b"\n", b"\r\n")))
        self.assertEqual(len(members), 30)
        self.assertEqual(sum(v[0] for k, v in members.items() if k.startswith("pool/")), 24622378)
        with self.assertRaises(ValueError):
            linux.reference(io.BytesIO(self.data + b" "))
        with self.assertRaises(ValueError):
            linux.compare_members(io.BytesIO(b""), members)

    def test_missing_dependency(self):
        del self.rows["linux-libc-dev"]
        with self.assertRaises(ValueError):
            linux.check_packages(self.rows)

    def test_unrelated_package(self):
        self.rows["other"] = self.rows["libc6"]
        with self.assertRaises(ValueError):
            linux.check_packages(self.rows)

    def test_exact_version(self):
        self.rows["libc6"]["version"] = "0"
        with self.assertRaises(ValueError):
            linux.check_packages(self.rows)

    def test_notice_redirect(self):
        self.rows["libasan8"]["copyright"] = {"alias:./usr/share/doc/libasan8": "../other"}
        with self.assertRaises(ValueError):
            linux.check_packages(self.rows)

    def test_notice_requires_matching_gcc_base(self):
        for target in ("libc6", "gcc-13-base"):
            with self.subTest(target=target), self.assertRaises(ValueError):
                self.rows["libasan8"]["copyright"] = {"alias:./usr/share/doc/libasan8": target}
                linux.check_packages(self.rows)

    def test_notice_requires_exact_dependency(self):
        row = self.rows["libasan8"]
        row["depends"] = row["depends"].replace("(=", "(>=")
        with self.assertRaises(ValueError):
            linux.check_packages(self.rows)

    def test_notice_digest_and_alias_are_exclusive(self):
        notices = self.rows["gcc-14-base"]["copyright"]
        notices["alias:./usr/share/doc/gcc-14-base"] = "gcc-14-base"
        with self.assertRaises(ValueError):
            linux.check_packages(self.rows)

    def test_invalid_notice_digest(self):
        self.rows["gcc-14-base"]["copyright"] = {"./usr/share/doc/gcc-14-base/copyright": "invalid"}
        with self.assertRaises(ValueError):
            linux.check_packages(self.rows)

    def test_architecture(self):
        self.rows["libc6"]["arch"] = "arm64"
        with self.assertRaises(ValueError):
            linux.check_packages(self.rows)
