import hashlib
import io
import json
import unittest
from unittest.mock import patch

from scripts import f01_platform as platform


def frame(data):
    return len(data).to_bytes(8, "big") + data


class PlatformTests(unittest.TestCase):
    def setUp(self):
        self.payload = b"fixture"
        self.package = {"id": "tool", "version": "1", "payloads": [
            {"fileName": "tools\\x", "size": len(self.payload),
             "sha256": hashlib.sha256(self.payload).hexdigest()}]}
        self.raw = json.dumps({"packages": [self.package]}).encode()
        self.body = frame(b"tool/tools/x") + frame(self.payload)
        self.enterContext(patch.multiple(
            platform, PACKAGES={"tool": ("1", 1)}, CATALOG_BYTES=len(self.raw),
            CATALOG_SHA256=hashlib.sha256(self.raw).hexdigest()))

    def test_channel_reports_both_mismatches_and_rejects_unpinned_input(self):
        digest = hashlib.sha256(self.raw).hexdigest()
        for size_ok, hash_ok in ((True, True), (False, True), (True, False), (False, False)):
            payload = {"fileName": "VisualStudio.vsman", "size": len(self.raw) + int(not size_ok),
                       "sha256": digest if hash_ok else "0" * 64}
            item = {"id": "Microsoft.VisualStudio.Manifests.VisualStudio", "type": "Manifest",
                    "version": "17.14.38010.16", "payloads": [payload]}
            channel = json.dumps({"channelItems": [item]}).encode()
            pair = channel + self.raw
            with patch.multiple(platform, CHANNEL_BYTES=len(channel),
                                CHANNEL_SHA256=hashlib.sha256(channel).hexdigest(),
                                ALTERNATIVE_BYTES=len(self.raw), ALTERNATIVE_SHA256=digest,
                                ALTERNATIVE_PACKAGES=platform.PACKAGES):
                report = platform.channel_report(io.BytesIO(pair))
                self.assertEqual(report["size_matches"], size_ok)
                self.assertEqual(report["sha256_matches"], hash_ok)
                for bad in (b"", b"x" + pair[1:], pair[:-1], pair + b"x", pair[:-1] + b"x"):
                    with self.assertRaises(ValueError):
                        platform.channel_report(io.BytesIO(bad))

    def test_separate_catalogs(self):
        alternative = self.raw + b" "
        with patch.multiple(platform, ALTERNATIVE_BYTES=len(alternative),
                            ALTERNATIVE_SHA256=hashlib.sha256(alternative).hexdigest(),
                            ALTERNATIVE_PACKAGES={"tool": ("1", 1)}):
            with self.assertRaises(ValueError):
                platform.catalog(io.BytesIO(self.raw), alternative=True)
            with self.assertRaises(ValueError):
                platform.catalog(io.BytesIO(alternative))
            rows = platform.catalog(io.BytesIO(alternative), alternative=True)
            self.assertEqual(platform.compare_members(io.BytesIO(self.body), rows), len(self.payload))
            with self.assertRaises(ValueError):
                platform.catalog(io.BytesIO(alternative + b"x"), alternative=True)

    def test_sdk_pair_only(self):
        members = platform.NUGET_SDK
        self.assertEqual(len(members), 2)
        self.assertEqual(sum(v[0] for v in members.values()), 213632055)
        wrong = frame(sorted(members)[1].encode()) + frame(b"x")
        for data in (self.raw, self.body, wrong, b""):
            with self.assertRaises(ValueError):
                platform.compare_members(io.BytesIO(data), members)

    def test_compare_packages(self):
        source = io.BytesIO(self.raw + self.body)
        rows = platform.catalog(source, framed=True)
        self.assertEqual(platform.compare_members(source, rows), len(self.payload))
        for bad in (b"", self.body[:-1], self.body + b"x", self.body * 2,
                    self.body.replace(b"tools/x", b"tools/y"), self.body[:-1] + b"z"):
            with self.assertRaises(ValueError):
                platform.compare_members(io.BytesIO(bad), rows)

    def test_catalog_size_is_not_always_download_length(self):
        digest = hashlib.sha256(self.payload).hexdigest()
        self.package["payloads"][0]["size"] += 1
        raw = json.dumps({"packages": [self.package]}).encode()
        with patch.multiple(platform, CATALOG_BYTES=len(raw),
                            CATALOG_SHA256=hashlib.sha256(raw).hexdigest(),
                            VSIX_BYTES={digest: len(self.payload)}):
            rows = platform.catalog(io.BytesIO(raw))
            self.assertEqual(platform.compare_members(io.BytesIO(self.body), rows), len(self.payload))
            for bad in (self.body + b"x", self.body[:-1] + b"z"):
                with self.assertRaises(ValueError):
                    platform.compare_members(io.BytesIO(bad), rows)

    def test_catalog_binding_before_parse(self):
        with patch.object(json, "loads", side_effect=AssertionError):
            for bad in (self.raw[:-1], self.raw + b"x", self.raw[:-1] + b"x"):
                with self.assertRaises(ValueError):
                    platform.catalog(io.BytesIO(bad))

    def test_package_identity(self):
        for packages in ([], [self.package] * 2, [dict(self.package, version="2")],
                         [dict(self.package, payloads=[])]):
            raw = json.dumps({"packages": packages}).encode()
            with patch.multiple(platform, CATALOG_BYTES=len(raw),
                                CATALOG_SHA256=hashlib.sha256(raw).hexdigest()):
                with self.assertRaises(ValueError):
                    platform.catalog(io.BytesIO(raw))
