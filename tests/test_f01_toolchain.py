import hashlib
import io
import json
import unittest
from unittest.mock import patch

from scripts import f01_build_plan as build
from scripts import f01_toolchain as tools


def frame(data):
    return len(data).to_bytes(8, "big") + data


class ToolchainTests(unittest.TestCase):
    def test_native_cache_and_discovery(self):
        for system in tools.SYSTEMS:
            root = "C:/f01/tools/" if system == "windows-x64" else "/f01/tools/"
            for candidate in tools.CANDIDATES:
                spec = build.recipe(candidate, system)
                command = spec["configure"]
                self.assertEqual(command[0], spec["build"][0])
                fields = dict(arg[2:].split("=", 1) for arg in command if arg.startswith("-D"))
                fields.update(CMAKE_COMMAND=command[0], CMAKE_CTEST_COMMAND=spec["expected_ctest"],
                              CMAKE_GENERATOR="Ninja")
                for key, path in tools.reference(candidate, system)["selection"].items():
                    self.assertEqual(fields[key], root + path)
                for key in ("CMAKE_C_COMPILER", "CMAKE_CXX_COMPILER"):
                    self.assertTrue(fields[key].startswith(root + "llvm/bin/"))
                disabled = ("TBB", "Eigen3") if candidate == "rdkit" else ("CUDAToolkit", "HIP", "OpenCL")
                for name in disabled:
                    self.assertEqual(fields["CMAKE_DISABLE_FIND_PACKAGE_" + name], "TRUE")
                cache = "".join(f"{key}:STRING={value}\r\n" for key, value in fields.items()).encode()
                self.assertEqual(tools.check_cache(cache, candidate, system), len(fields))
                generated = (b"CMAKE_FIND_PACKAGE_REDIRECTS_DIR:STATIC=/tmp/out/CMakeFiles/pkgRedirects\n"
                             b"CMAKE_CACHEFILE_DIR:INTERNAL=/tmp/out\n")
                if system == "windows-x64":
                    generated = generated.replace(b"/tmp", b"C:/tmp")
                self.assertEqual(tools.check_cache(cache + generated, candidate, system), len(fields))
                for key in ("CMAKE_MODULE_PATH", "CMAKE_FRAMEWORK_PATH", "CMAKE_APPBUNDLE_PATH",
                            "CMAKE_USER_MAKE_RULES_OVERRIDE", "CMAKE_USER_MAKE_RULES_OVERRIDE_C",
                            "CMAKE_USER_MAKE_RULES_OVERRIDE_CXX", "CMAKE_C_COMPILER_TARGET",
                            "CMAKE_CXX_CLANG_TIDY", "CMAKE_C_CPPCHECK", "CMAKE_CXX_CPPLINT",
                            "CMAKE_C_INCLUDE_WHAT_YOU_USE", "CMAKE_FIND_PACKAGE_REDIRECTS_DIR"):
                    with self.subTest(candidate=candidate, system=system, key=key):
                        entry = f'"{key}":STRING='.encode()
                        self.assertEqual(tools.check_cache(cache + entry, candidate, system), len(fields))
                        with self.assertRaises(ValueError):
                            tools.check_cache(cache + entry + b"/host/tool", candidate, system)
                for invalid in (
                    cache + generated.replace(b"/tmp/out/", b"/host/out/"),
                    cache + generated.splitlines()[0],
                    cache + generated.replace(b"/tmp", b"/tmp/.."),
                    cache + generated.replace(b"/out", b"/other"),
                    cache + generated.replace(b"/tmp", b"/tmp;/external"),
                    cache.replace(root.encode(), b"/host/", 1),
                    cache.replace(b"=TRUE", b"=FALSE", 1),
                    cache.replace(b"CMAKE_GENERATOR:", b"OTHER:"),
                    cache + b'"CMAKE_COMMAND":INTERNAL=/host/cmake\n',
                    cache + b"_Python_EXECUTABLE:INTERNAL=/host/python\n",
                    cache + b"CMAKE_C_COMPILER_AR:FILEPATH=/host/ar\n",
                    cache + b"CMAKE_CXX_COMPILER_RANLIB:FILEPATH=/host/ranlib\n",
                    cache + b"CMAKE_PROJECT_Test_INCLUDE_BEFORE:STRING=/host/setup\n",
                    cache + b"CMAKE_SYSROOT:PATH=/host\n",
                    cache + b"CMAKE_SYSROOT_LINK:PATH=/host\n",
                    cache + b"CMAKE_WINDOWS_KITS_10_DIR:PATH=C:/host\n",
                    cache + b"CMAKE_CXX_COMPILER_EXTERNAL_TOOLCHAIN:PATH=/host\n",
                    cache + b"CMAKE_C_LINKER_LAUNCHER:STRING=host\n",
                    cache + b"CMAKE_PREFIX_PATH:STRING=/host\n",
                    cache + b"CMAKE_TOOLCHAIN_FILE:FILEPATH=/host/toolchain.cmake\n",
                    cache + b"CMAKE_C_COMPILER_LAUNCHER:STRING=wrapper\n",
                    cache + b"\x00",
                ):
                    with self.assertRaises(ValueError):
                        tools.check_cache(invalid, candidate, system)

    def test_platform_and_candidate(self):
        for system in tools.SYSTEMS:
            rd = tools.reference("rdkit", system)
            mm = tools.reference("openmm", system)
            self.assertNotEqual(rd["plan_sha256"], mm["plan_sha256"])
            self.assertEqual(len(rd["members"]), 664 if system == "linux-x64" else 660)
            self.assertIn("Python_NumPy_INCLUDE_DIR", rd["selection"])
            self.assertNotIn("Python_NumPy_INCLUDE_DIR", mm["selection"])
            self.assertEqual(rd["selection"]["Python_EXECUTABLE"],
                             mm["selection"]["PYTHON_EXECUTABLE"])
            for ref in (rd, mm):
                for key, path in ref["selection"].items():
                    if key.endswith("_DIR"):
                        self.assertTrue(any(p.startswith(path + "/") for p in ref["members"]))
                    else:
                        self.assertIn(path, ref["members"])
            self.assertNotIn("python/bin/python3", rd["members"])
            self.assertNotIn("python/libs/python3t.lib", rd["members"])
            self.assertFalse(any(row[0] == "numpy" for row in mm["members"].values()))

    def test_binding_and_framing(self):
        header = {"plan_sha256": "1" * 64, "selection": {"Python_EXECUTABLE": "python/python.exe"}}
        ref = dict(header, members={"python/python.exe": ["cpython", 1, hashlib.sha256(b"x").hexdigest()]})
        payload = frame(b"python/python.exe") + frame(b"x")
        valid = frame(json.dumps(header).encode()) + payload
        self.assertEqual(tools.compare(io.BytesIO(valid), ref), 1)
        for data in (valid + b"x", valid[:-1], valid[:-1] + b"y", valid.replace(b"python.exe", b"Python.exe"),
                     valid.replace(b"1" * 64, b"2" * 64), valid[:-9] + frame(b"xx"),
                     frame(b'{"selection":{},"selection":{}}') + payload):
            with self.assertRaises(ValueError):
                tools.compare(io.BytesIO(data), ref)
        for path in ("C:/host/python.exe", "../python.exe", "python/python3t.exe"):
            invalid = dict(header, selection={"Python_EXECUTABLE": path})
            with self.assertRaises(ValueError):
                tools.compare(io.BytesIO(frame(json.dumps(invalid).encode()) + payload), ref)

    def test_pin_drift(self):
        with patch.object(build, "TOOLCHAIN_SHA256", "0" * 64), self.assertRaises(ValueError):
            tools.reference("rdkit", "windows-x64")
        with patch.dict(build.TOOLS, {"linux-x64": {}}), self.assertRaises(ValueError):
            tools.reference("openmm", "linux-x64")
        with self.assertRaises(ValueError):
            tools.reference("molstar", "linux-x64")
