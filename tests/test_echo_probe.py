"""Prova fixa da F02. O runner dos testes nunca recebe os limites do trabalhador."""
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

from tests.fixtures import echo_limits as limits, echo_probe as probe

DIRECTORY = Path(probe.__file__).resolve().parent
DESCRIPTOR = DIRECTORY / "adapter-bounded-v1.tsv"
FRAME = (b"contract\t1\nrequest_id\t17\nadapter_id\tfixture-adapter\nadapter_version\t1.2.3\n"
         b"operation\tfixture-echo\npayload_bytes\t3\n---\n\x00\xff\n")


class EchoProbeTests(unittest.TestCase):
    def invoke(self, mode, frame=FRAME):
        with tempfile.TemporaryDirectory() as root:
            env = {key: os.environ[key] for key in ("WINDIR", "SystemRoot") if key in os.environ}
            result = subprocess.run(
                [sys.executable, "-I", "-S", "-B", str(DIRECTORY / "echo_probe.py"), mode],
                env=env, input=frame, capture_output=True, cwd=root, timeout=25,
            )
            self.assertEqual(list(Path(root).iterdir()), [])
            self.assertEqual(result.stderr, b"")
            return result.returncode, result.stdout

    def test_bundle_is_pinned_and_content_changes_require_another_descriptor(self):
        current = DESCRIPTOR.read_bytes().replace(b"\r\n", b"\n")
        self.assertEqual(probe.fixture_descriptor(), current)
        probe.require_descriptor()
        for selected in probe.BUNDLE:
            def read(file, limit):
                data = file.read_bytes()
                self.assertLessEqual(len(data), limit)
                return data + b"\n" if file.name == selected else data

            with patch.object(probe, "read_regular_file", side_effect=read):
                with self.subTest(selected=selected), self.assertRaises(limits.ObservationError):
                    probe.require_descriptor()

    def test_resource_change_prevents_the_worker_from_starting(self):
        def read(file, _limit):
            return file.read_bytes().replace(b"memory_mib\t128", b"memory_mib\t129")

        with patch.object(probe, "read_regular_file", side_effect=read), \
                patch.object(probe.subprocess, "Popen") as start:
            with self.assertRaises(limits.ObservationError):
                probe.supervise("echo", FRAME)
            start.assert_not_called()

    def test_boundaries_and_unknown_modes_return_no_frame(self):
        for value in (b"", b"x" * (probe.MAX_FRAME + 1)):
            self.assertEqual(self.invoke("echo", value), (2, b""))
        self.assertEqual(self.invoke("--external"), (64, b""))

    def test_only_the_expected_binary_echo_can_complete(self):
        expected = FRAME.replace(b"payload_bytes\t", b"status\tok\npayload_bytes\t")
        self.assertEqual(self.invoke("echo"), (0, expected))
        for invalid in (
            FRAME.replace(b"fixture-echo", b"unrecognised"),
            FRAME.replace(b"request_id\t17", b"request_id\t01"),
            FRAME.replace(b"payload_bytes\t3", b"payload_bytes\t" + b"9" * 8000),
            FRAME + b"late",
        ):
            self.assertEqual(self.invoke("echo", invalid), (probe.FAILED, b""))

    def test_unconfirmed_workers_and_overflows_never_publish_the_prefix(self):
        for mode, code in (("overflow", probe.EXCEEDED), ("exit-nonzero", probe.FAILED),
                           ("lost", probe.INCOMPLETE), ("timeout", probe.TIMED_OUT)):
            with self.subTest(mode=mode):
                self.assertEqual(self.invoke(mode), (code, b""))

    def test_watchdog_also_interrupts_a_writer_with_a_full_pipe(self):
        large = FRAME.split(b"payload_bytes\t", 1)[0] + b"payload_bytes\t65536\n---\n" + bytes(65536)
        self.assertEqual(self.invoke("timeout", large), (probe.TIMED_OUT, b""))

    def test_control_frame_must_be_complete_and_have_no_early_stop(self):
        packet = len(FRAME).to_bytes(4, "big") + FRAME
        valid = b"C" + (17).to_bytes(4, "big")
        for invalid in (b"", bytes(4), (probe.MAX_FRAME + 1).to_bytes(4, "big"),
                        packet[:-1], packet + valid):
            with self.subTest(length=len(invalid)):
                self.assertEqual(self.invoke("cancel", invalid), (probe.REFUSED, b""))

    def test_partial_echo_requires_the_current_stop_and_final_eof(self):
        identifier = (17).to_bytes(4, "big")
        valid = b"C" + identifier
        for stop in (valid, b"", valid[:-1], valid + b"!", b"C" + (16).to_bytes(4, "big")):
            with self.subTest(stop=stop), tempfile.TemporaryDirectory() as root:
                env = {key: os.environ[key] for key in ("WINDIR", "SystemRoot") if key in os.environ}
                with subprocess.Popen(
                    [sys.executable, "-I", "-S", "-B", str(DIRECTORY / "echo_probe.py"), "cancel"],
                    env=env, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                    stderr=subprocess.PIPE, cwd=root,
                ) as child:
                    child.stdin.write(len(FRAME).to_bytes(4, "big") + FRAME)
                    child.stdin.flush()
                    self.assertEqual(child.stderr.read(5), b"R" + identifier)
                    self.assertIsNone(child.poll())
                    child.stdin.write(stop)
                    child.stdin.close()
                    expected = probe.CANCELLED if stop == valid else probe.REFUSED
                    self.assertEqual(child.wait(timeout=20), expected)
                    self.assertEqual(child.stdout.read(), b"")
                    self.assertEqual(child.stderr.read(), b"")
                self.assertEqual(list(Path(root).iterdir()), [])
