import io
import tarfile
import unittest

from scripts import f01_openmm_boundary as audit


class BoundaryTests(unittest.TestCase):
    def test_pins(self):
        manifest = audit.pinned("f01-openmm-boundary.json", audit.BOUNDARY_SHA256)
        self.assertEqual(manifest["commit"], audit.inventory()["commit"])
        self.assertEqual([len(c) for c in manifest["changes"].values()], [26, 1, 3, 1])
        self.assertEqual(len(manifest["cmake"]), 6)
        with self.assertRaises(ValueError):
            audit.verify(io.BytesIO())

    def test_history(self):
        changes = {"import": {"a": audit.blob(b"old")}, "edit": {"a": audit.blob(b"new")}}
        self.assertEqual(audit.compare({"a": b"old"}, {"a": b"new"}, changes), ["a"])
        for old, new in ((b"x", b"new"), (b"old", b"x")):
            with self.assertRaises(ValueError):
                audit.compare({"a": old}, {"a": new}, changes)

    def test_members(self):
        for count in (0, 1, 2):
            stream = io.BytesIO()
            with tarfile.open(fileobj=stream, mode="w") as archive:
                for _ in range(count):
                    info = tarfile.TarInfo("file")
                    info.size = 1
                    archive.addfile(info, io.BytesIO(b"x"))
            if count == 1:
                self.assertEqual(audit.members(stream.getvalue(), {"file"}), {"file": b"x"})
            else:
                with self.assertRaises(ValueError):
                    audit.members(stream.getvalue(), {"file"})

    def test_partition(self):
        for system, prefix, ext in (("windows-x64", "", ".dll"), ("linux-x64", "lib", ".so")):
            paths = [folder + prefix + name + ext for folder, name in (
                ("lib/", "OpenMM"), ("lib/plugins/", "OpenMMCPU"), ("lib/plugins/", "OpenMMPME"))]
            self.assertEqual(audit.partition(system, paths[::-1]),
                             {"core_cpu": paths[:2], "separate_plugin": paths[2:]})
            for bad in (paths[:2], paths + ["test"], paths[:2] + [paths[0]],
                        paths[:2] + ["../" + paths[2]], paths[:2] + [paths[2] + ".a"]):
                with self.assertRaises(ValueError):
                    audit.partition(system, bad)
            options = audit.plan("openmm", system)["recipe"]["configure"]
            audit.check_recipe(options)
            for flag in ("OPENMM_BUILD_PME_PLUGIN=OFF", "OPENMM_BUILD_CPU_TESTS:BOOL=OFF",
                         "OPENMM_BUILD_STATIC_LIB=ON"):
                with self.assertRaises(ValueError):
                    audit.check_recipe(options + ["-D" + flag])
