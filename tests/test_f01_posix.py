"""Negative controls for the fixed, synthetic Linux POSIX probe."""
from contextlib import contextmanager
import hashlib
import io
import json
import os
import tarfile
import unittest
from unittest.mock import Mock, patch
import zlib

from scripts import f01_posix as posix, f01_posix_disk as disk, f01_posix_guest as guest
from scripts import f01_posix_image as image, f01_posix_transport as wire, f01_sandbox as sandbox


def request(op: int, length: int = 0, offset: int = 0, flags: int = 0) -> bytes:
    return disk.REQUEST.pack(0x25609513, flags, op, 54321, offset, length)


class DiskTests(unittest.TestCase):
    def test_lossless_frames_and_exact_decompression_limit(self):
        samples = (bytes(4096), os.urandom(4096))
        for data in samples:
            encoded = wire.frame(data)
            self.assertEqual(wire.receive(io.BytesIO(encoded), len(data)), (data, len(encoded)))
            for short in (encoded[:3], encoded[:-1]):
                with self.assertRaises(ValueError):
                    wire.receive(io.BytesIO(short), len(data))
        raw = bytes(range(256)) * 2
        self.assertEqual(wire.receive(io.BytesIO(bytes(4) + raw), len(raw))[0], raw)
        for invalid in (b"bad", zlib.compress(bytes(4097)), zlib.compress(bytes(4095)),
                        zlib.compress(bytes(4096)) + b"x", zlib.compress(bytes(4096))[:-1], bytes(4096)):
            with self.assertRaises(ValueError):
                wire.receive(io.BytesIO(wire.LENGTH.pack(len(invalid)) + invalid), 4096)
        for size in (0, wire.MAX_IO + 1):
            with self.assertRaises(ValueError):
                wire.receive(io.BytesIO(), size)

    def test_bridge_validates_replies_and_preserves_every_byte(self):
        data = bytes(range(256)) * 16
        write = request(wire.WRITE, len(data))
        read = request(wire.READ, len(data))
        disconnect = request(wire.DISCONNECT)
        reply = wire.REPLY.pack(0x67446698, 0, 54321)
        responses = disk.GREETING + 2 * reply + wire.frame(data)
        peer = Mock()
        peer.recv.side_effect = [write, data, read, disconnect]
        outgoing = io.BytesIO()
        wire.bridge(peer, io.BytesIO(responses), outgoing)
        self.assertEqual(outgoing.getvalue(), write + wire.frame(data) + read + disconnect)
        self.assertEqual([call.args[0] for call in peer.sendall.call_args_list], [disk.GREETING, reply, reply, data])
        for bad in (b"", responses[:-1], responses + b"extra", responses.replace(reply, bytes(len(reply)))):
            peer.recv.side_effect = [write, data, read, disconnect]
            with self.assertRaises(ValueError):
                wire.bridge(peer, io.BytesIO(bad), io.BytesIO())
        peer.recv.side_effect = [write, data[:-1]]
        with self.assertRaises(ValueError):
            wire.bridge(peer, io.BytesIO(responses), io.BytesIO())

    def test_virtual_device_range_and_operations(self):
        for offset in (0, disk.SIZE - 512):
            self.assertEqual(disk.decode(request(disk.WRITE, 512, offset, disk.FUA)),
                             (disk.FUA, disk.WRITE, 54321, offset, 512))
        for bad in (b"", bytes(28), request(disk.READ), request(disk.WRITE, 513),
                    request(disk.WRITE, 512, 1), request(disk.READ, 512, disk.SIZE),
                    request(disk.READ, 1024, disk.SIZE - 512), request(disk.WRITE, disk.MAX_IO + 512),
                    request(disk.WRITE, 512, 2**64 - 512), request(disk.READ, 512, flags=disk.FUA),
                    request(disk.DISCONNECT, 512), request(disk.FLUSH, offset=512), request(4),
                    request(disk.WRITE, 512, flags=2)):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                disk.decode(bad)

    def test_no_double_counting_or_unwritten_reads(self):
        coverage = disk.Coverage(2)
        data = bytes(disk.BLOCK * 2)
        coverage.transfer(0, data, writing=False)
        self.assertEqual(sum(coverage.verified), 0)
        coverage.transfer(0, data, writing=True)
        with self.assertRaises(ValueError):
            coverage.transfer(0, b"x" + data[1:], writing=False)
        coverage.transfer(512, bytes(512), writing=True)
        for _ in range(2):
            coverage.transfer(0, data, writing=False)
        self.assertEqual(list(coverage.verified), [0, 1])

    def test_unique_full_block_readback_and_flush_are_required(self):
        data = bytes(disk.BLOCK)
        write = request(disk.WRITE, len(data)) + wire.frame(data)
        read = request(disk.READ, len(data))
        flush = request(disk.FLUSH)
        done = request(disk.DISCONNECT)
        output = io.BytesIO()
        with (patch.object(disk, "BUILD_SCRATCH", len(data)), patch.object(disk, "BLOCKS", 2),
              patch.object(disk, "check_disk"), patch.object(disk, "sync")):
            result = disk.serve(io.BytesIO(write + flush + read + done), output, io.BytesIO())
            self.assertEqual(result["distinct_blocks_verified_bytes"], len(data))
            reply = disk.REPLY.pack(0x67446698, 0, 54321)
            self.assertEqual(output.getvalue(), disk.GREETING + 3 * reply + wire.frame(data))
            self.assertEqual(result["pipe_payload_bytes"], 2 * len(wire.frame(data)))
            for bad in (write[:-1], write + flush + read, write + read + done,
                        read + write + flush + done, write + flush + done,
                        request(disk.WRITE, 512) + wire.frame(bytes(512)) + flush + read + done):
                with self.assertRaises(ValueError):
                    disk.serve(io.BytesIO(bad), io.BytesIO(), io.BytesIO(bytes(disk.BLOCK)))
            with patch.object(disk, "BUILD_SCRATCH", 2 * len(data)), self.assertRaises(ValueError):
                disk.serve(io.BytesIO((write + read) * 2 + flush + done), io.BytesIO(), io.BytesIO())

    def test_reject_short_write_and_reused_or_sparse_storage(self):
        with self.assertRaises(OSError):
            disk.send(Mock(write=Mock(return_value=1)), b"xx")
        info = dict(st_mode=0o100600, st_nlink=0, st_size=disk.SIZE, st_blocks=disk.SIZE // 512)
        for change in ({}, {"st_mode": 0o040700}, {"st_nlink": 1}, {"st_size": 0}, {"st_blocks": 1}):
            with patch.object(disk.os, "fstat", return_value=Mock(**{**info, **change})):
                if change:
                    with self.assertRaises(ValueError):
                        disk.check_disk(Mock())
                else:
                    disk.check_disk(Mock())


class ApplianceTests(unittest.TestCase):
    def test_pins_are_disjoint_and_include_copyright(self):
        targets = set()
        for name, (digest, notice, paths) in image.PINS.items():
            self.assertRegex(digest, r"^[0-9a-f]{64}$")
            if name in image.NOTICE_LINKS:
                self.assertIsNone(notice)
                self.assertIn(image.NOTICE_LINKS[name], image.PINS)
            else:
                self.assertRegex(notice, r"^[0-9a-f]{64}$")
            for src, dst in paths:
                self.assertNotIn(dst, targets)
                self.assertNotIn("..", src)
                targets.add(dst)
        self.assertTrue(set(image.GUEST) | {"kernel", "qemu", "usr/bin/python3.12"} <= targets)
        with self.assertRaises(ValueError):
            image.selected("busybox-static", b"untrusted")
        with self.assertRaises(ValueError):
            guest.initramfs({"../escape": b"data"})

    def test_notice_references_must_end_in_a_pinned_document(self):
        image.check_notices()
        self.assertEqual(image.NOTICE_LINKS["binutils-x86-64-linux-gnu"], "libbinutils")
        for bad in ({"libbinutils": "binutils-x86-64-linux-gnu"}, {"libbinutils": "missing"},
                    {"binutils-common": "gcc-13-base"}):
            with self.subTest(bad=bad), patch.dict(image.NOTICE_LINKS, bad), self.assertRaises(ValueError):
                image.check_notices()

    def test_security_index_is_mandatory_even_if_all_hashes_exist_elsewhere(self):
        def partial(release, packages, *, snapshot):
            return dict.fromkeys(image.PINS) if release != image.SECURITY else {}

        with (patch.object(image, "index", side_effect=partial), patch.object(image, "fetch") as fetch,
              self.assertRaisesRegex(ValueError, "Incomplete Ubuntu closure")):
            image.filesystem()
        fetch.assert_not_called()

    def test_snapshot_retries_transport_failure_but_not_modified_bytes(self):
        data = b"fixture"
        pin = ("fixture", len(data), hashlib.sha256(data).hexdigest())
        with patch.object(image.urllib.request, "build_opener") as build:
            opener = build.return_value.open
            opener.side_effect = [TimeoutError, io.BytesIO(data)]
            self.assertEqual(image.fetch(pin, snapshot=True), data)
            self.assertEqual(opener.call_count, 2)
            opener.reset_mock()
            opener.side_effect = [io.BytesIO(b"changed"), io.BytesIO(data)]
            with self.assertRaises(ValueError):
                image.fetch(pin, snapshot=True)
            self.assertEqual(opener.call_count, 1)

    def test_cleanup_refuses_replaced_appliance_even_with_an_identical_label(self):
        marker = "a"*32
        tag = "biolab-f01-posix:" + marker
        replaced = {"Id": "sha256:" + "b"*64, "RepoTags": [tag],
                    "Config": {"Labels": {"org.biolab.f01.appliance": marker}}}
        with (patch.object(image.sys, "platform", "linux"), patch.object(image.os, "geteuid", create=True, return_value=7),
              patch.object(image.os, "environ", {"F01_RUNNER_ENVIRONMENT": "github-hosted"}),
              patch.object(image.uuid, "uuid4", return_value=Mock(hex=marker)),
              patch.object(image, "filesystem", return_value=b"fixture"),
              patch.object(image.subprocess, "run", side_effect=[
                  Mock(stdout=b"sha256:" + b"a"*64), Mock(stdout=json.dumps([replaced]))]) as run):
            with self.assertRaisesRegex(ValueError, "image ownership"), image.appliance():
                pass
            self.assertEqual(run.call_count, 2)

    @staticmethod
    def package(*, link=False, duplicate=False) -> bytes:
        def ar(name: str, data: bytes) -> bytes:
            return (name.encode().ljust(48) + str(len(data)).encode().ljust(10) + b"\x60\n"
                    + data + b"\n" * (len(data) % 2))

        out = io.BytesIO()
        with tarfile.open(fileobj=out, mode="w") as archive:
            for path in ["./usr/share/doc/tool/copyright"] + ["./tool"] * (2 if duplicate else 1):
                item = tarfile.TarInfo(path)
                item.size = 1
                if link and path == "./tool":
                    item.type = tarfile.SYMTYPE
                    item.linkname = "/tmp"
                archive.addfile(item, io.BytesIO(b"x"))
        return b"!<arch>\n" + ar("debian-binary", b"2.0\n") + ar("control.tar", b"_") + ar("data.tar", out.getvalue())

    def test_only_pinned_regular_files_and_notices(self):
        for change in ({}, {"link": True}, {"duplicate": True}, {"notice": True}):
            package = self.package(link=change.get("link"), duplicate=change.get("duplicate"))
            with self.assertRaises(ValueError):
                image.payload(package + b"extra")
            notice = b"y" if change.get("notice") else b"x"
            pin = (hashlib.sha256(package).hexdigest(), hashlib.sha256(notice).hexdigest(), (("tool", "app"),))
            with patch.dict(image.PINS, {"tool": pin}):
                if change:
                    with self.assertRaises(ValueError):
                        image.selected("tool", package)
                else:
                    self.assertEqual(image.selected("tool", package), {"app": b"x"})

    def test_guest_must_report_exact_capacity_and_no_failed_shutdown(self):
        ending = "[    3.234567] reboot: Restarting system"
        output = "\r\n".join([*posix.MARKERS, ending]).encode() + b"\r\n"
        posix.confirm_console(output)
        for bad in (b"", output[:-50], output + b"extra", output.replace(b"10737418240", b"10737418239"),
                    output.replace(b"REREAD 80", b"REREAD 79"), output.replace(posix.OUTPUT.encode(), b"0"*64),
                    output.replace(posix.CXX.encode(), b"0"*64), output.replace(b"UNMOUNTED", b"FAILED"),
                    output + bytes(4096)):
            with self.assertRaises(ValueError):
                posix.confirm_console(bad)
        self.assertEqual(guest.QEMU[guest.QEMU.index("-nic")+1], "none")
        self.assertEqual(guest.QEMU[guest.QEMU.index("-accel")+1], "tcg,thread=single")
        self.assertNotIn("/dev/kvm", " ".join(guest.QEMU))
        self.assertIn("nbd+unix:///", " ".join(guest.QEMU))

    def test_refuse_privileged_and_incompatible_profiles_before_launch(self):
        with patch.object(sandbox, "_run") as run:
            for args in ({}, {"build_probe": True, "stream_probe": True}):
                with self.assertRaises(sandbox.SandboxError):
                    sandbox.run_linux(posix_probe=True, **args)
            run.assert_not_called()
        with patch.object(image.os, "geteuid", create=True, return_value=0), patch.object(image, "filesystem") as fs:
            with self.assertRaises(ValueError), image.appliance():
                self.fail("unexpected launch")
            fs.assert_not_called()

    def test_oom_swap_or_excessive_cpu_invalidates_guest(self):
        metrics = "6442450944\n0\n128\n200000 100000\n512\noom 0\noom_kill 0\nusage_usec 314"
        for old, new in (("", ""), ("200000", "300000"), ("oom 0", "oom 1"), ("\n0\n", "\n1\n"),
                         ("oom_kill 0", "oom_kill 1"), ("512", "6442450945")):
            with patch.object(sandbox, "_run", return_value=Mock(returncode=0, stdout=metrics.replace(old, new))):
                if old:
                    with self.assertRaises(ValueError):
                        posix.cgroup("a"*64)
                else:
                    self.assertEqual(posix.cgroup("a"*64)["cpu_usage_usec"], 314)

    def test_failure_closes_disk_transport_and_guest(self):
        stopped = []

        @contextmanager
        def child(container, *, bridge):
            proc = Mock()
            proc.poll.return_value = None
            try:
                yield proc
            finally:
                stopped.append(bridge)

        with (patch.object(posix, "process", side_effect=child),
              patch.object(sandbox, "_run", return_value=Mock(returncode=0)),
              patch.object(disk, "serve", side_effect=TimeoutError), self.assertRaises(TimeoutError)):
            posix.transfer("a"*64, io.BytesIO())
        self.assertEqual(stopped, [False, True])
