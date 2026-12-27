import hashlib
import io
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
import zipfile
from unittest.mock import patch

from scripts import f01_platform as platform
from scripts import f01_windows_providers as providers


def frame(data):
    return len(data).to_bytes(8, "big") + data


class WindowsProviderTests(unittest.TestCase):
    def setUp(self):
        self.names = sorted(providers.DIRECT | providers.CRT | {providers.SYNCH})
        self.symbols = {name: ["Example"] for name in self.names}

    def test_platform_probe(self):
        result = subprocess.run([sys.executable, "-m", "scripts.f01_windows_providers"],
                                cwd=Path(__file__).resolve().parents[1], capture_output=True, timeout=30)
        if sys.platform != "win32":
            self.assertEqual((result.returncode, result.stdout), (1, b""))
            return
        self.assertEqual(result.returncode, 0)
        report = json.loads(result.stdout)
        self.assertEqual(report["providers"], providers.expected_providers(self.names))
        self.assertEqual(len(report["providers"]), 22)
        self.assertEqual(len(report["files"]), 10)
        self.assertEqual(report["symbol_pairs"], 447)
        self.assertEqual(set(report["files"]), set(report["providers"].values()))
        self.assertEqual(report["files_sha256"], platform.fingerprint(report["files"]))
        for flag in ("execution_authorized", "image_approved", "compatibility_verified",
                     "isolation_verified", "signature_verified"):
            self.assertIs(report[flag], False)
        with self.assertRaises(OSError):
            providers.system_module_path("kernel32.dll", ["BioLabMissingSymbolForTest"])
        print("F01_WINDOWS_PROVIDERS", report["windows_build"], report["files_sha256"], flush=True)

    def test_symbol_inventory(self):
        path = Path(__file__).resolve().parents[1] / "docs" / "f01" / "data" / "f01-windows-symbols.json"
        with path.open("rb") as source:
            symbols = platform.pinned_document(source, providers.SYMBOLS_SHA256)
        self.assertEqual(sorted(symbols), self.names)
        self.assertEqual(sum(map(len, symbols.values())), 447)
        for group in ([], ["duplicate", "duplicate"], ["bad\x00name"]):
            with self.assertRaises(ValueError):
                providers.observe(self.names, Path.cwd(), {**symbols, "kernel32.dll": group})

    def test_unknown_or_incomplete_contract_fails_before_load(self):
        for name in ("../kernel32.dll", "api-ms-win-crt-other-l1-1-0.dll", "host.dll"):
            with self.assertRaises(ValueError):
                providers.system_module_path(name, [])
        with patch.object(providers, "system_module_path") as load:
            for names in (self.names[:-1], self.names + ["host.dll"], self.names * 2):
                with self.assertRaises(ValueError):
                    providers.observe(names, Path.cwd(), self.symbols)
            load.assert_not_called()

    def test_every_contract_is_checked_even_for_shared_providers(self):
        mapping = providers.expected_providers(self.names)
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / "system"
            root.mkdir()
            for name in set(mapping.values()):
                (root / name).write_bytes(name.encode())
            paths = {key: root / name for key, name in mapping.items()}
            with patch.object(providers, "system_module_path", side_effect=lambda key, _: paths[key]) as load:
                report = providers.observe(self.names, root, self.symbols)
                self.assertEqual(load.call_count, 22)
                self.assertEqual(len(report["files"]), 10)
                last = sorted(providers.CRT)[-1]
                outside = Path(tmp) / "ucrtbase.dll"
                outside.write_bytes(b"fixture")
                for bad in (outside, root / "kernel32.dll", root / "missing.dll"):
                    paths[last] = bad
                    with self.assertRaises((ValueError, OSError)):
                        providers.observe(self.names, root, self.symbols)


class Clang64Tests(unittest.TestCase):
    def setUp(self):
        path = Path(__file__).resolve().parents[1] / "docs" / "f01" / "data" / "f01-clang64.json"
        self.raw = path.read_bytes().replace(b"\r\n", b"\n")
        self.rows = json.loads(self.raw)["packages"]
        self.selection = path.with_name("f01-clang64-members.json").read_bytes()

    def test_selected_members(self):
        members = platform.clang64_reference(io.BytesIO(self.raw), io.BytesIO(self.selection))
        self.assertEqual(len(members), 55)
        self.assertEqual(sum(size for size, _ in members.values()), 246830955)
        self.assertEqual(sum("/share/licenses/" in name for name in members), 28)
        with self.assertRaises(ValueError):
            platform.clang64_reference(io.BytesIO(self.raw), io.BytesIO(self.selection + b" "))

    def test_missing_dll_or_notice(self):
        for path in ("clang64/bin/libz-1.dll", "clang64/bin/zlib1.dll", "clang64/bin/libLLVM-23.dll",
                     "clang64/bin/clang.exe"):
            doc = json.loads(self.selection)
            del doc["members"][path]
            with self.subTest(path=path), self.assertRaises(ValueError):
                platform.check_clang64_members(doc, set(self.rows))
        doc = json.loads(self.selection)
        doc["members"] = {k: v for k, v in doc["members"].items()
                          if not (v["package"] == "clang" and "/share/licenses/" in k)}
        with self.assertRaises(ValueError):
            platform.check_clang64_members(doc, set(self.rows))

    def test_clang64_import_boundaries(self):
        for dependency in ("unlisted.dll", "msvcp140.dll"):
            doc = json.loads(self.selection)
            doc["members"]["clang64/bin/clang.exe"]["imports"].append(dependency)
            with self.subTest(dependency=dependency), self.assertRaises(ValueError):
                platform.check_clang64_members(doc, set(self.rows))
        for name in ("extra.dll", "LIBZ-1.DLL"):
            doc = json.loads(self.selection)
            doc["members"]["clang64/bin/" + name] = doc["members"]["clang64/bin/libz-1.dll"]
            with self.subTest(name=name), self.assertRaises(ValueError):
                platform.check_clang64_members(doc, set(self.rows))

    def test_inventory_and_signature_pairs(self):
        members = platform.clang64_reference(io.BytesIO(self.raw.replace(b"\n", b"\r\n")))
        self.assertEqual(len(members), 45)
        self.assertEqual(sum(size for size, _ in members.values()), 297964419)
        for row in self.rows.values():
            self.assertIn(row["file"] + ".sig", members)
        with self.assertRaises(ValueError):
            platform.clang64_reference(io.BytesIO(self.raw + b" "))
        with self.assertRaises(ValueError):
            platform.compare_members(io.BytesIO(frame(b"clang64.db") + frame(b"x")), members)

    def test_incomplete_or_unrelated_snapshot(self):
        for missing in ("headers", "libc++-runtime", "llvm-openmp"):
            with self.subTest(missing=missing), self.assertRaises(ValueError):
                platform.check_clang64_dependencies({k: v for k, v in self.rows.items() if k != missing})
        with self.assertRaises(ValueError):
            platform.check_clang64_dependencies({**self.rows, "extra": self.rows["clang"]})

    def test_signer_provider_and_versions(self):
        for name, field, value in (("libc++-runtime", "provides", []), ("clang", "signer", "other"),
                                   ("llvm-libs", "version", "22.1.0-1"),
                                   ("libc++-runtime", "version", "23.1.8-2")):
            with self.subTest(name=name, field=field), self.assertRaises(ValueError):
                platform.check_clang64_dependencies({**self.rows, name: {**self.rows[name], field: value}})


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
                if size_ok and hash_ok:
                    with patch.object(platform, "read_catalog", side_effect=AssertionError):
                        self.assertTrue(platform.declared_catalog(io.BytesIO(pair))["declaration_matches"])
                else:
                    with self.assertRaises(ValueError):
                        platform.declared_catalog(io.BytesIO(pair))
                for bad in (b"", b"x" + pair[1:], pair[:-1], pair + b"x", pair[:-1] + b"x"):
                    with self.assertRaises(ValueError):
                        platform.channel_report(io.BytesIO(bad))
                    with self.assertRaises(ValueError):
                        platform.declared_catalog(io.BytesIO(bad))

    def test_channel_msvc_separates_declared_sizes_and_pinned_bytes(self):
        digest = hashlib.sha256(self.payload).hexdigest()
        name = "tool.vsix"
        data = frame(name.encode()) + frame(self.payload)
        payload = self.package["payloads"][0]
        payload["fileName"] = name
        self.package["type"] = "Vsix"
        with patch.multiple(platform, TOOLS_ID="tool", MSVC_PACKAGES={},
                            ALTERNATIVE_TOOLS_SHA=digest, VSIX_BYTES={digest: len(self.payload)}):
            def compare(raw=data):
                return platform.compare_vsix(io.BytesIO(raw), [self.package])[name]

            self.assertTrue(compare()["size_matches"])
            payload["size"] += 1
            self.assertFalse(compare()["size_matches"])
            self.assertTrue(compare()["sha256_matches"])
            payload["sha256"] = "0" * 64
            self.assertFalse(compare()["sha256_matches"])
            for bad in (data[:-1], data + b"x", data[:-1] + b"x", data.replace(b"tool", b"host")):
                with self.assertRaises(ValueError):
                    compare(bad)
            with self.assertRaises(ValueError):
                platform.compare_vsix(io.BytesIO(data), [self.package, self.package])

    def test_extended_channel_requires_every_check(self):
        checks = ("size_matches", "sha256_matches", "build_matches", "vsix_matches")
        for failed in (*checks, None):
            result = {key: key != failed for key in checks}
            with patch.object(platform.sys, "argv", ["platform", "channel-msvc"]), patch.object(
                    platform, "channel_report", return_value=result), patch.object(
                    platform, "write_inventory_json", return_value=0) as write:
                self.assertEqual(platform.main(), int(failed is not None))
                for flag in ("execution_authorized", "signature_verified", "provenance_verified"):
                    self.assertFalse(write.call_args.args[0][flag])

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

    def test_msvc_binds_exact_paths_and_package_roles(self):
        digest = hashlib.sha256(b"x").hexdigest()
        sample = {f"msvc/lib/x64/{i}.lib": {"bytes": 1, "sha256": digest} for i in range(7)}
        dlls = {platform.CRT_ROOT + f"{i}.dll": (1, digest) for i in range(10)}

        def verify(lib_dir="lib/x64/", role="lib/x64/", change=False):
            pins = {}
            data = bytearray()
            for label, kind in (("a", role), ("b", "runtime")):
                buf = io.BytesIO()
                with zipfile.ZipFile(buf, "w") as archive:
                    if label == "a":
                        for i in range(7):
                            archive.writestr(platform.MSVC_ROOT + lib_dir + f"{i}.lib", b"x")
                    else:
                        archive.writestr("Contents/VC/Redist/debug_nonredist/test.dll", b"x")
                        for name in dlls:
                            archive.writestr(name, b"y" if change else b"x")
                raw = buf.getvalue()
                pins[label] = (len(raw), hashlib.sha256(raw).hexdigest(), kind)
                data.extend(frame(label.encode()) + frame(raw))
            with patch.multiple(platform, MSVC_PACKAGES=pins, CRT_TOTAL=10,
                                CRT_SELECTION=platform.fingerprint(dlls)), patch.object(
                    platform, "llvm_reference", return_value={"sdk_observation": sample}):
                return platform.msvc_inventory(io.BytesIO(data))

        self.assertEqual(verify()["runtime_dlls"], 10)
        for options in ({"lib_dir": "lib/x64/uwp/"}, {"role": "include/"}, {"change": True}):
            with self.subTest(options=options), self.assertRaises(ValueError):
                verify(**options)

    def test_msvc_rejects_mixed_tools_before_reading_zip(self):
        first = min(platform.MSVC_PACKAGES)
        other = b"Microsoft.VC.14.44.17.14.CRT.x64.Desktop.base.vsix"
        with patch.object(zipfile, "ZipFile", side_effect=AssertionError):
            for data in (frame(other), frame(first.encode()) + frame(b"invalid")):
                with self.assertRaises(ValueError):
                    platform.msvc_inventory(io.BytesIO(data))

    def test_inventory_rejects_unknown_package_before_zip(self):
        with patch.object(platform, "NUGET_SDK", {"pkg": (3, "0" * 64)}), patch.object(
                zipfile, "ZipFile", side_effect=AssertionError):
            with self.assertRaises(ValueError):
                platform.sdk_inventory(io.BytesIO(frame(b"pkg") + frame(b"bad")))

    def test_separate_sdk_inventory(self):
        def package(entries):
            buf = io.BytesIO()
            with zipfile.ZipFile(buf, "w") as archive:
                for name, data in entries:
                    archive.writestr(name, data)
            return buf.getvalue()

        def identity(data):
            return len(data), hashlib.sha256(data).hexdigest()

        header = "c/Include/10.0.26100.0/um/Windows.h"
        library = "c/um/x64/kernel32.Lib"
        tool = "c/bin/10.0.26100.0/x64/rc.exe"
        selected = {header: identity(b"h"), library: identity(b"l"), tool: identity(b"t")}
        first = package([(header, b"h"), (tool, b"t"), ("c/bin/10.0.26100.0/x86/rc.exe", b"x")])
        second = package([(library, b"l")])
        data = frame(b"a") + frame(first) + frame(b"b") + frame(second)
        with patch.multiple(platform, NUGET_SDK={"a": identity(first), "b": identity(second)},
                            SDK_TOTAL=3, SDK_SELECTION=platform.fingerprint(selected)):
            result = platform.sdk_inventory(io.BytesIO(data))
            self.assertEqual(result["members"], 3)
            self.assertFalse(result["compatibility_verified"])
            for bad in (data[:-1], data + b"x", frame(b"b") + frame(second), data[:-1] + b"!"):
                with self.assertRaises(ValueError):
                    platform.sdk_inventory(io.BytesIO(bad))
            with patch.object(platform, "SDK_SELECTION", "0" * 64), self.assertRaises(ValueError):
                platform.sdk_inventory(io.BytesIO(data))
            with patch.object(platform, "SDK_TOTAL", 2), self.assertRaises(ValueError):
                platform.sdk_inventory(io.BytesIO(data))

        duplicate = package([(library, b"a"), (library.lower(), b"b")])
        with patch.multiple(platform, NUGET_SDK={"a": identity(duplicate)}, SDK_TOTAL=2,
                            SDK_SELECTION=platform.fingerprint({library: identity(b"a"),
                                                                library.lower(): identity(b"b")})):
            with self.assertRaises(ValueError):
                platform.sdk_inventory(io.BytesIO(frame(b"a") + frame(duplicate)))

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
