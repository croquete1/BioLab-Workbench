"""Regressões do validador de artefactos F01; apenas wheels sintéticas."""

import base64
import csv
import hashlib
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import io
import json
import os
from pathlib import Path
import shutil
import stat
import subprocess
import tarfile
import tempfile
import threading
import unittest
from unittest import mock
import zipfile

from scripts import f01_artifact_smoke


def _wheel_bytes(*, extra: tuple[str, bytes, int] | None = None,
                 corrupt_record: bool = False) -> bytes:
    files = {
        "rdkit/__init__.py": b"# synthetic package\n",
        "rdkit/Chem/__init__.py": b"# synthetic chemistry package\n",
        "rdkit/Chem/rdMolDescriptors.py": b"# synthetic descriptors\n",
        "rdkit-2026.9.3.dist-info/METADATA": (
            b"Metadata-Version: 2.1\nName: rdkit\nVersion: 2026.9.3\n"
        ),
        "rdkit-2026.9.3.dist-info/WHEEL": (
            b"Wheel-Version: 1.0\nRoot-Is-Purelib: false\n"
            b"Tag: cp315-cp315-manylinux_2_28_x86_64\n"
        ),
    }
    modes: dict[str, int] = {}
    if extra is not None:
        name, content, mode = extra
        files[name] = content
        modes[name] = mode
    record_name = "rdkit-2026.9.3.dist-info/RECORD"
    record = io.StringIO(newline="")
    writer = csv.writer(record, lineterminator="\n")
    for name, content in files.items():
        digest = base64.urlsafe_b64encode(hashlib.sha256(content).digest()).decode("ascii").rstrip("=")
        if corrupt_record and name == "rdkit/__init__.py":
            digest = "A" * len(digest)
        writer.writerow((name, "sha256=" + digest, str(len(content))))
    writer.writerow((record_name, "", ""))
    files[record_name] = record.getvalue().encode("utf-8")

    stream = io.BytesIO()
    with zipfile.ZipFile(stream, "w", compression=zipfile.ZIP_DEFLATED) as archive:
        for name, content in files.items():
            info = zipfile.ZipInfo(name)
            info.compress_type = zipfile.ZIP_DEFLATED
            mode = modes.get(name, stat.S_IFREG | 0o644)
            info.external_attr = mode << 16
            archive.writestr(info, content)
    return stream.getvalue()


def _spec(filename: str, content: bytes) -> f01_artifact_smoke.WheelSpec:
    return f01_artifact_smoke.WheelSpec(
        platform="linux",
        filename=filename,
        sha256=hashlib.sha256(content).hexdigest(),
        url="https://files.pythonhosted.org/example.whl",
        python_tag="cp315-cp315-manylinux_2_28_x86_64",
    )


class F01ArtifactSmokeTests(unittest.TestCase):
    def test_fixed_rdkit_wheels_are_hash_and_platform_pinned(self):
        self.assertEqual(set(f01_artifact_smoke.RDKIT_WHEELS), {"linux", "windows"})
        self.assertEqual(
            f01_artifact_smoke.RDKIT_WHEELS["linux"].sha256,
            "fe1be414fb8fe5854e073f9a79898fcae69cca53f5e832f645e193cdee3b75e5",
        )
        self.assertEqual(
            f01_artifact_smoke.RDKIT_WHEELS["windows"].sha256,
            "7cfd04e1a7460bd74e83f9cce2f2e3f50512f2975a4c76c9c706abc2c6830871",
        )
        self.assertTrue(f01_artifact_smoke.LINUX_IMAGE_DIGEST.startswith("sha256:"))
        self.assertEqual(
            f01_artifact_smoke.LINUX_IMAGE,
            "python@" + f01_artifact_smoke.LINUX_IMAGE_DIGEST,
        )

    def test_synthetic_wheel_verifies_and_extracts_once(self):
        content = _wheel_bytes()
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            artifact = root / "fixture.whl"
            spec = _spec(artifact.name, content)
            download = root / "download.whl"

            class FakeDownloadResponse(io.BytesIO):
                def __init__(self, value: bytes):
                    super().__init__(value)
                    self.headers = {"Content-Length": str(len(value))}

                def geturl(self):
                    return spec.url

            with mock.patch.object(
                f01_artifact_smoke,
                "_open_without_redirects",
                return_value=FakeDownloadResponse(content),
            ) as open_download:
                self.assertEqual(
                    f01_artifact_smoke._download_wheel(spec, download), len(content),
                )
            open_download.assert_called_once()
            self.assertEqual(open_download.call_args.args[0].full_url, spec.url)
            self.assertEqual(open_download.call_args.kwargs["timeout"], 30)
            self.assertEqual(download.read_bytes(), content)

            artifact.write_bytes(content)
            extracted = root / "candidate"
            with mock.patch.object(
                f01_artifact_smoke, "inspect_wheel",
                wraps=f01_artifact_smoke.inspect_wheel,
            ) as inspect:
                compressed, expanded = f01_artifact_smoke.extract_wheel(
                    artifact, extracted, spec,
                )
            inspect.assert_called_once_with(artifact, spec)
            self.assertEqual(compressed, len(content))
            self.assertGreater(expanded, 0)
            self.assertEqual(
                (extracted / "rdkit" / "__init__.py").read_bytes(),
                b"# synthetic package\n",
            )
            with self.assertRaisesRegex(f01_artifact_smoke.ArtifactError, "destino"):
                f01_artifact_smoke.extract_wheel(artifact, extracted, spec)

    def test_digest_and_filename_are_both_required(self):
        content = _wheel_bytes()
        with tempfile.TemporaryDirectory() as temporary:
            artifact = Path(temporary) / "fixture.whl"
            artifact.write_bytes(content)
            spec = _spec(artifact.name, content)
            wrong_digest = f01_artifact_smoke.WheelSpec(
                **{**spec.__dict__, "sha256": "0" * 64}
            )
            with self.assertRaisesRegex(f01_artifact_smoke.ArtifactError, "SHA-256"):
                f01_artifact_smoke.inspect_wheel(artifact, wrong_digest)
            wrong_name = f01_artifact_smoke.WheelSpec(
                **{**spec.__dict__, "filename": "other.whl"}
            )
            with self.assertRaisesRegex(f01_artifact_smoke.ArtifactError, "nome"):
                f01_artifact_smoke.inspect_wheel(artifact, wrong_name)

    def test_unsafe_member_paths_are_rejected(self):
        for name in (
            "../escape.txt", "/absolute.txt", "C:/drive.txt", "rdkit\\escape.py",
            "rdkit/NUL.txt", "rdkit/CONIN$", "rdkit/COM¹.txt",
            "rdkit/trailing.", "rdkit/control\x01.py",
        ):
            with self.subTest(name=name):
                content = _wheel_bytes(extra=(name, b"x", stat.S_IFREG | 0o644))
                with tempfile.TemporaryDirectory() as temporary:
                    artifact = Path(temporary) / "fixture.whl"
                    artifact.write_bytes(content)
                    with self.assertRaises(f01_artifact_smoke.ArtifactError):
                        f01_artifact_smoke.inspect_wheel(artifact, _spec(artifact.name, content))

    def test_symlink_members_and_record_tampering_are_rejected(self):
        for content in (
            _wheel_bytes(extra=("rdkit/link", b"target", stat.S_IFLNK | 0o777)),
            _wheel_bytes(corrupt_record=True),
        ):
            with tempfile.TemporaryDirectory() as temporary:
                artifact = Path(temporary) / "fixture.whl"
                artifact.write_bytes(content)
                with self.assertRaises(f01_artifact_smoke.ArtifactError):
                    f01_artifact_smoke.inspect_wheel(artifact, _spec(artifact.name, content))

    def test_probe_is_fixed_synthetic_and_compiles(self):
        source = f01_artifact_smoke.rdkit_probe_code("C:\\sandbox\\candidate")
        compile(source, "<f01-rdkit-probe>", "exec")
        self.assertIn('MolFromSmiles("CCO")', source)
        self.assertIn('CalcMolFormula(mol)', source)
        self.assertIn('"C2H6O"', source)
        self.assertNotIn("subprocess", source)
        with self.assertRaises(f01_artifact_smoke.ArtifactError):
            f01_artifact_smoke.rdkit_probe_code("/candidate\nimport os")

    def test_upstream_gate_fails_closed_outside_approved_dispatch(self):
        with self.assertRaisesRegex(f01_artifact_smoke.ArtifactError, "aprovação"):
            f01_artifact_smoke._require_github_smoke_gate({})
        approved = {
            "GITHUB_ACTIONS": "true",
            "GITHUB_EVENT_NAME": "workflow_dispatch",
            "GITHUB_ACTOR": "croquete1",
            "GITHUB_TRIGGERING_ACTOR": "croquete1",
            "GITHUB_REPOSITORY": "croquete1/BioLab-Workbench",
            "GITHUB_REF": "refs/heads/main",
            "GITHUB_WORKFLOW_REF": (
                "croquete1/BioLab-Workbench/.github/workflows/docs.yml@refs/heads/main"
            ),
            "GITHUB_JOB": "upstream-smoke",
            "F01_RUNNER_ENVIRONMENT": "github-hosted",
            "GITHUB_SHA": "a" * 40,
        }
        f01_artifact_smoke._require_github_smoke_gate(approved)
        for key in approved:
            with self.subTest(key=key):
                changed = dict(approved)
                changed[key] = (
                    "contributor"
                    if key == "GITHUB_TRIGGERING_ACTOR"
                    else "false"
                )
                with self.assertRaises(f01_artifact_smoke.ArtifactError):
                    f01_artifact_smoke._require_github_smoke_gate(changed)

    def test_scope_and_exact_owner_approval_are_bound_to_comment(self):
        sha = "a" * 40
        environment = {
            "GITHUB_ACTIONS": "true",
            "GITHUB_EVENT_NAME": "workflow_dispatch",
            "GITHUB_ACTOR": "croquete1",
            "GITHUB_TRIGGERING_ACTOR": "croquete1",
            "GITHUB_REPOSITORY": "croquete1/BioLab-Workbench",
            "GITHUB_REF": "refs/heads/main",
            "GITHUB_WORKFLOW_REF": (
                "croquete1/BioLab-Workbench/.github/workflows/docs.yml@refs/heads/main"
            ),
            "GITHUB_JOB": "upstream-smoke",
            "F01_RUNNER_ENVIRONMENT": "github-hosted",
            "GITHUB_SHA": sha,
            "GITHUB_TOKEN": "read-only-test-token",
        }
        api_url = "https://api.github.com/repos/croquete1/BioLab-Workbench/issues/comments/123"

        class FakeResponse(io.BytesIO):
            def geturl(self):
                return api_url

        for platform in f01_artifact_smoke.RDKIT_WHEELS:
            with self.subTest(platform=platform):
                body = f01_artifact_smoke.owner_approval_body(sha, platform)
                approval = {
                    "id": 123,
                    "user": {"type": "User", "login": "croquete1"},
                    "author_association": "OWNER",
                    "issue_url": "https://api.github.com/repos/croquete1/BioLab-Workbench/issues/7",
                    "body": body,
                }
                with mock.patch.object(
                    f01_artifact_smoke,
                    "_open_without_redirects",
                    return_value=FakeResponse(json.dumps(approval).encode("utf-8")),
                ) as open_approval:
                    self.assertEqual(
                        f01_artifact_smoke._verify_owner_approval(
                            "123", platform, environment,
                        ),
                        sha,
                    )
                    request = open_approval.call_args.args[0]
                    self.assertEqual(
                        request.unredirected_hdrs.get("Authorization"),
                        "Bearer read-only-test-token",
                    )
                    if platform == "linux":
                        with mock.patch.object(
                            f01_artifact_smoke,
                            "_open_without_redirects",
                            return_value=FakeResponse(
                                json.dumps(approval).encode("utf-8"),
                            ),
                        ):
                            with self.assertRaises(f01_artifact_smoke.ArtifactError):
                                f01_artifact_smoke._verify_owner_approval(
                                    "123", "windows", environment,
                                )

                for field, value in (
                    ("body", body + " altered"),
                    ("issue_url", "https://api.github.com/repos/croquete1/BioLab-Workbench/issues/8"),
                    ("author_association", "CONTRIBUTOR"),
                ):
                    with self.subTest(field=field):
                        changed = dict(approval)
                        changed[field] = value
                        response = FakeResponse(json.dumps(changed).encode("utf-8"))
                        with mock.patch.object(
                            f01_artifact_smoke,
                            "_open_without_redirects",
                            return_value=response,
                        ):
                            with self.assertRaises(f01_artifact_smoke.ArtifactError):
                                f01_artifact_smoke._verify_owner_approval(
                                    "123", platform, environment,
                                )

                if platform == "linux":
                    class RedirectHandler(BaseHTTPRequestHandler):
                        requests: list[tuple[str, str | None]] = []

                        def do_GET(self) -> None:
                            self.requests.append(
                                (self.path, self.headers.get("Authorization")),
                            )
                            self.send_response(302)
                            self.send_header(
                                "Location",
                                f"http://127.0.0.1:{self.server.server_port}/collect",
                            )
                            self.end_headers()

                        def log_message(self, format: str, *args: object) -> None:
                            del format, args

                    RedirectHandler.requests.clear()
                    with ThreadingHTTPServer(
                        ("127.0.0.1", 0), RedirectHandler,
                    ) as server:
                        server_thread = threading.Thread(
                            target=server.serve_forever,
                            daemon=True,
                        )
                        server_thread.start()
                        request = f01_artifact_smoke.urllib.request.Request(
                            f"http://127.0.0.1:{server.server_port}/redirect",
                        )
                        request.add_unredirected_header(
                            "Authorization", "Bearer read-only-test-token",
                        )
                        try:
                            with self.assertRaisesRegex(
                                f01_artifact_smoke.ArtifactError,
                                "redirecionamento HTTP não permitido",
                            ):
                                f01_artifact_smoke._open_without_redirects(
                                    request, 15,
                                )
                        finally:
                            server.shutdown()
                            server.server_close()
                            server_thread.join(timeout=5)
                        self.assertFalse(server_thread.is_alive())
                    self.assertEqual(
                        RedirectHandler.requests,
                        [("/redirect", "Bearer read-only-test-token")],
                    )

    def test_smoke_plan_is_documentary_and_does_not_download(self):
        output = io.StringIO()
        with mock.patch("sys.stdout", output), mock.patch.object(
            f01_artifact_smoke, "_download_wheel",
        ) as download:
            self.assertEqual(f01_artifact_smoke.main(["--plan"]), 0)
        plan = json.loads(output.getvalue())
        self.assertEqual(plan["execution"], "not_run")
        # Elegível pela limitação aceite, mas ainda sem execução nem aprovação.
        self.assertTrue(plan["eligibility"]["smoke_enabled"])
        self.assertEqual(plan["eligibility"]["provenance_gate"], "owner-accepted-unattested")
        self.assertIn("sem atestação", plan["eligibility"]["provenance_limitation"])
        self.assertIn("aprovação exata do proprietário por SO e SHA no issue #7 em falta",
                      plan["blockers"])
        self.assertNotIn("proveniência verificável do artefacto RDKit ainda não disponível",
                         plan["blockers"])
        self.assertEqual(
            set(plan["platform_scopes"]), set(f01_artifact_smoke.RDKIT_WHEELS),
        )
        for platform, item in plan["platform_scopes"].items():
            self.assertEqual(item["scope_sha256"], f01_artifact_smoke.scope_sha256(platform))
            self.assertIn(f"PLATFORM={platform}", item["approval_template"])
            self.assertIn("SCOPE_SHA256=", item["approval_template"])
        download.assert_not_called()

    def test_run_requires_exact_approval_before_any_download(self):
        platform = "windows" if os.name == "nt" else "linux"
        # Com o gate fechado, recusa antes de consultar a aprovação ou descarregar.
        with mock.patch.object(
            f01_artifact_smoke, "RDKIT_PROVENANCE_GATE", "blocked-no-pypi-attestation",
        ), mock.patch.object(
            f01_artifact_smoke, "_require_github_smoke_gate",
        ) as runner_gate, mock.patch.object(
            f01_artifact_smoke, "_verify_owner_approval",
        ) as verify_approval, mock.patch.object(
            f01_artifact_smoke, "_download_wheel",
        ) as download:
            with self.assertRaisesRegex(f01_artifact_smoke.ArtifactError, "proveniência"):
                f01_artifact_smoke._run_smoke(platform, "123")
            runner_gate.assert_called_once_with()
            verify_approval.assert_not_called()
            download.assert_not_called()

        # Com a limitação aceite (valor atual) ou atestação real, a aprovação exata
        # continua a ser exigida antes de qualquer descarga.
        for gate in ("owner-accepted-unattested", "verified"):
            with self.subTest(gate=gate), mock.patch.object(
                f01_artifact_smoke, "RDKIT_PROVENANCE_GATE", gate,
            ), mock.patch.object(
                f01_artifact_smoke, "_require_github_smoke_gate",
            ), mock.patch.object(
                f01_artifact_smoke, "_verify_owner_approval",
                side_effect=f01_artifact_smoke.ArtifactError("not approved"),
            ) as verify_approval, mock.patch.object(
                f01_artifact_smoke, "_download_wheel",
            ) as download:
                with self.assertRaisesRegex(f01_artifact_smoke.ArtifactError, "not approved"):
                    f01_artifact_smoke._run_smoke(platform, "123")
                verify_approval.assert_called_once_with("123", platform, candidate="rdkit")
                download.assert_not_called()

    def test_verify_only_rejects_platform_outside_allowlist(self):
        errors = io.StringIO()
        with mock.patch("sys.stderr", errors):
            self.assertEqual(
                f01_artifact_smoke.main(["--verify-only", "macos", "missing.whl"]), 1,
            )
        self.assertIn("plataforma", errors.getvalue())

    def test_tree_digest_detects_changes_and_refuses_symlinks(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary) / "candidate"
            root.mkdir()
            candidate_file = root / "module.py"
            candidate_file.write_bytes(b"first")
            initial = f01_artifact_smoke.tree_digest(root)
            self.assertEqual(initial[1], 5)
            expected = hashlib.sha256(
                b"F\0module.py\0" + (5).to_bytes(8, "big") + b"first",
            ).hexdigest()
            self.assertEqual(initial[0], expected)
            candidate_file.write_bytes(b"second")
            self.assertNotEqual(initial[0], f01_artifact_smoke.tree_digest(root)[0])
            link = root / "alias.py"
            link.write_bytes(b"synthetic symlink target")
            path_type = type(root)
            original_is_symlink = path_type.is_symlink

            def synthetic_is_symlink(path):
                return path == link or original_is_symlink(path)

            with mock.patch.object(
                path_type, "is_symlink", autospec=True, side_effect=synthetic_is_symlink,
            ), self.assertRaisesRegex(f01_artifact_smoke.ArtifactError, "symlink"):
                f01_artifact_smoke.tree_digest(root)

    def test_result_schema_requires_exact_synthetic_case_and_python(self):
        spec = f01_artifact_smoke.RDKIT_WHEELS["windows"]
        result = {
            "candidate": "rdkit",
            "version": f01_artifact_smoke.RDKIT_RUNTIME_VERSION,
            "python_version": "3.15.3",
            "synthetic_atoms": 3,
            "synthetic_formula": "C2H6O",
            "network_blocked": True,
            "candidate_tree_bytes": 200,
            "elapsed_ms": 120,
            "cpu_seconds": 0.1,
            "peak_working_set_bytes": 128 * 1024 * 1024,
            "peak_commit_bytes": 160 * 1024 * 1024,
        }
        parsed = f01_artifact_smoke._parse_result(json.dumps(result).encode("ascii"), spec, 200)
        self.assertEqual(parsed["synthetic_formula"], "C2H6O")
        # rdBase devolve 2026.09.3; a versão PyPI 2026.9.3 nunca aparece no resultado.
        with self.assertRaisesRegex(f01_artifact_smoke.ArtifactError, "diverge"):
            f01_artifact_smoke._parse_result(
                json.dumps({**result, "version": spec.version}).encode("ascii"), spec, 200,
            )
        result["python_version"] = "3.14.11"
        with self.assertRaisesRegex(f01_artifact_smoke.ArtifactError, "diverge"):
            f01_artifact_smoke._parse_result(json.dumps(result).encode("ascii"), spec, 200)

    def test_docker_cli_does_not_inherit_github_secrets(self):
        completed = subprocess.CompletedProcess(["docker", "info"], 0, "linux\n", "")
        # Restoring os.environ in place can delete empty Git config values on Windows.
        environment = {**os.environ, "GITHUB_TOKEN": "must-not-leak"}
        with mock.patch.object(os, "environ", environment), \
                mock.patch.object(f01_artifact_smoke.subprocess, "run", return_value=completed) as run:
            self.assertEqual(f01_artifact_smoke._docker_run(["docker", "info"]).returncode, 0)
        child_environment = run.call_args.kwargs["env"]
        self.assertNotIn("GITHUB_TOKEN", child_environment)
        self.assertEqual(child_environment.get("PATH"), os.environ.get("PATH"))

    def test_linux_image_manifest_digest_is_distinct_from_config_id(self):
        config_id = "sha256:" + "a" * 64
        image = {
            "Id": config_id,
            "RepoDigests": ["python@" + f01_artifact_smoke.LINUX_IMAGE_DIGEST],
            "Os": "linux",
            "Architecture": "amd64",
        }
        completed = subprocess.CompletedProcess([], 0, json.dumps([image]), "")
        with mock.patch.object(f01_artifact_smoke, "_docker_run", return_value=completed):
            self.assertEqual(f01_artifact_smoke._fixed_linux_image_config_id(), config_id)
        image["RepoDigests"] = ["python@sha256:" + "0" * 64]
        completed = subprocess.CompletedProcess([], 0, json.dumps([image]), "")
        with mock.patch.object(f01_artifact_smoke, "_docker_run", return_value=completed):
            with self.assertRaisesRegex(f01_artifact_smoke.ArtifactError, "diverge"):
                f01_artifact_smoke._fixed_linux_image_config_id()

    def test_linux_container_inspect_requires_exact_image_and_read_only_mount(self):
        with tempfile.TemporaryDirectory() as temporary:
            candidate = Path(temporary) / "candidate"
            candidate.mkdir()
            config_id = "sha256:" + "b" * 64
            document = {
                "Image": config_id,
                "HostConfig": {
                    "NetworkMode": "none",
                    "NanoCpus": 1_000_000_000,
                    "Memory": f01_artifact_smoke.MEMORY_LIMIT_BYTES,
                    "MemorySwap": f01_artifact_smoke.MEMORY_LIMIT_BYTES,
                    "PidsLimit": f01_artifact_smoke.PROCESS_LIMIT,
                    "ShmSize": 4096,
                    "ReadonlyRootfs": True,
                    "CapDrop": ["ALL"],
                    "CapAdd": [],
                    "SecurityOpt": ["no-new-privileges:true"],
                    "Privileged": False,
                    "Binds": [],
                    "Devices": [],
                    "DeviceRequests": [],
                    "LogConfig": {
                        "Type": "json-file", "Config": {"max-size": "65536", "max-file": "1"},
                    },
                    "Tmpfs": {
                        "/tmp": "rw,noexec,nosuid,nodev,size=33554432,uid=65534,gid=65534",
                    },
                },
                "Config": {
                    "User": "65534:65534",
                    "Entrypoint": ["/usr/local/bin/python3.15"],
                    "Env": ["PATH=/usr/local/bin"],
                },
                "State": {"Status": "created"},
                "Mounts": [{
                    "Type": "bind", "Source": str(candidate.resolve()),
                    "Destination": "/opt/candidate", "RW": False,
                }],
            }
            f01_artifact_smoke._validate_linux_candidate_inspect(
                document, candidate, config_id,
            )
            for log_config in ({"Type": "none", "Config": {}},
                               {"Type": "json-file", "Config": {"max-size": "100m"}}):
                changed = {**document, "HostConfig": {**document["HostConfig"], "LogConfig": log_config}}
                with self.assertRaisesRegex(f01_artifact_smoke.ArtifactError, "log limitado"):
                    f01_artifact_smoke._validate_linux_candidate_inspect(
                        changed, candidate, config_id,
                    )
            document["Mounts"][0]["RW"] = True
            with self.assertRaisesRegex(f01_artifact_smoke.ArtifactError, "mount"):
                f01_artifact_smoke._validate_linux_candidate_inspect(
                    document, candidate, config_id,
                )

    def test_invalid_create_never_removes_by_name(self):
        with tempfile.TemporaryDirectory() as temporary:
            candidate = Path(temporary) / "candidate"
            candidate.mkdir()
            (candidate / "module.py").write_bytes(b"rdkit")
            results = [
                subprocess.CompletedProcess([], 0, "linux\n", ""),
                subprocess.CompletedProcess([], 0, json.dumps([{
                    "Id": "sha256:" + "a" * 64,
                    "RepoDigests": ["python@" + f01_artifact_smoke.LINUX_IMAGE_DIGEST],
                    "Os": "linux", "Architecture": "amd64",
                }]), ""),
                subprocess.CompletedProcess([], 0, "invalid id\n", ""),
                subprocess.CompletedProcess([], 0, "", ""),
            ]
            with mock.patch.object(f01_artifact_smoke.shutil, "which", return_value="docker"), \
                    mock.patch.object(f01_artifact_smoke, "_docker_run", side_effect=results) as run:
                with self.assertRaisesRegex(f01_artifact_smoke.ArtifactError, "create"):
                    f01_artifact_smoke._run_linux_candidate(
                        candidate, f01_artifact_smoke.RDKIT_WHEELS["linux"], 10, 5,
                    )
            self.assertEqual(run.call_count, 4)

    def test_candidate_identity_and_cleanup_only_retry(self):
        api = f01_artifact_smoke
        cid = "a" * 64
        valid = {"Id": cid, "Name": "/candidate"}
        with mock.patch.object(api, "_docker_inspect") as inspect, \
                mock.patch.object(api, "_remove_candidate") as remove:
            for doc in (dict(valid, Id="b" * 64), dict(valid, Name="/other")):
                inspect.return_value = doc
                with self.assertRaisesRegex(api.ArtifactError, "identidade"):
                    api._identify_candidate(cid, "candidate")
            inspect.return_value = valid
            self.assertEqual(api._identify_candidate(cid, "candidate"), valid)
            remove.assert_not_called()
            inspect.side_effect = [api.ArtifactError("timeout"), valid]
            self.assertEqual(api._identify_candidate(cid, "candidate"), valid)
            remove.assert_not_called()
        unlabelled = {
            "Id": cid,
            "Name": "/candidate",
            "Config": {"Labels": {api.CANDIDATE_LABEL: "different-marker"}},
        }
        completed = subprocess.CompletedProcess([], 0, cid + "\n", "")
        with mock.patch.object(api, "_docker_run", return_value=completed), \
                mock.patch.object(api, "_docker_inspect", return_value=unlabelled):
            with self.assertRaisesRegex(api.ArtifactError, "etiqueta"):
                api._find_candidate_by_label("candidate", "expected-marker")

    def test_candidate_with_unavailable_identity_is_removed_by_cidfile(self):
        api = f01_artifact_smoke
        cid = "a" * 64
        with tempfile.TemporaryDirectory() as temporary:
            candidate = Path(temporary) / "candidate"
            candidate.mkdir()
            (candidate / "module.py").write_bytes(b"rdkit")
            commands = []

            def fake_run(command, **_kwargs):
                commands.append(command)
                if command[:3] == ["docker", "info", "--format"]:
                    return subprocess.CompletedProcess(command, 0, "linux\n", "")
                if command[:2] == ["docker", "create"]:
                    cidfile = Path(command[command.index("--cidfile") + 1])
                    cidfile.write_text(cid + "\n", encoding="ascii")
                    return subprocess.CompletedProcess(command, 0, cid + "\n", "")
                if command[:2] == ["docker", "inspect"]:
                    return subprocess.CompletedProcess(command, 1, "", "daemon unavailable")
                if command[:3] == ["docker", "rm", "--force"]:
                    return subprocess.CompletedProcess(command, 0, cid + "\n", "")
                if command[:5] == ["docker", "container", "ls", "--all", "--quiet"]:
                    return subprocess.CompletedProcess(command, 0, "", "")
                raise AssertionError(command)

            with mock.patch.object(api.shutil, "which", return_value="docker"), \
                    mock.patch.object(api, "_fixed_linux_image_config_id", return_value="sha256:" + "b" * 64), \
                    mock.patch.object(api, "_docker_run", side_effect=fake_run):
                with self.assertRaisesRegex(api.ArtifactError, "limpeza não confirmada"):
                    api._run_linux_candidate(
                        candidate, api.RDKIT_WHEELS["linux"], 10, api.tree_digest(candidate)[1],
                    )

        removal = next(command for command in commands if command[:3] == ["docker", "rm", "--force"])
        self.assertEqual(removal[-1], cid)

    def test_invalid_create_output_still_cleans_id_from_cidfile(self):
        api = f01_artifact_smoke
        cid = "a" * 64
        with tempfile.TemporaryDirectory() as temporary:
            candidate = Path(temporary) / "candidate"
            candidate.mkdir()
            (candidate / "module.py").write_bytes(b"rdkit")
            commands = []

            def fake_run(command, **_kwargs):
                commands.append(command)
                if command[:3] == ["docker", "info", "--format"]:
                    return subprocess.CompletedProcess(command, 0, "linux\n", "")
                if command[:2] == ["docker", "create"]:
                    Path(command[command.index("--cidfile") + 1]).write_text(
                        cid + "\n", encoding="ascii",
                    )
                    return subprocess.CompletedProcess(command, 0, "malformed\n", "")
                if command[:3] == ["docker", "rm", "--force"]:
                    return subprocess.CompletedProcess(command, 0, cid + "\n", "")
                if command[:5] == ["docker", "container", "ls", "--all", "--quiet"]:
                    return subprocess.CompletedProcess(command, 0, "", "")
                raise AssertionError(command)

            with mock.patch.object(api.shutil, "which", return_value="docker"), \
                    mock.patch.object(api, "_fixed_linux_image_config_id", return_value="sha256:" + "b" * 64), \
                    mock.patch.object(api, "_docker_run", side_effect=fake_run):
                with self.assertRaisesRegex(api.ArtifactError, "identidade inválida"):
                    api._run_linux_candidate(
                        candidate, api.RDKIT_WHEELS["linux"], 10, api.tree_digest(candidate)[1],
                    )

        removal = next(command for command in commands if command[:3] == ["docker", "rm", "--force"])
        self.assertEqual(removal[-1], cid)

    def test_create_timeout_still_cleans_id_from_cidfile(self):
        api = f01_artifact_smoke
        cid = "a" * 64
        with tempfile.TemporaryDirectory() as temporary:
            candidate = Path(temporary) / "candidate"
            candidate.mkdir()
            (candidate / "module.py").write_bytes(b"rdkit")
            commands = []

            def fake_run(command, **_kwargs):
                commands.append(command)
                if command[:3] == ["docker", "info", "--format"]:
                    return subprocess.CompletedProcess(command, 0, "linux\n", "")
                if command[:2] == ["docker", "create"]:
                    Path(command[command.index("--cidfile") + 1]).write_text(
                        cid + "\n", encoding="ascii",
                    )
                    raise api.ArtifactError("timeout")
                if command[:3] == ["docker", "rm", "--force"]:
                    return subprocess.CompletedProcess(command, 0, cid + "\n", "")
                if command[:5] == ["docker", "container", "ls", "--all", "--quiet"]:
                    return subprocess.CompletedProcess(command, 0, "", "")
                raise AssertionError(command)

            with mock.patch.object(api.shutil, "which", return_value="docker"), \
                    mock.patch.object(api, "_fixed_linux_image_config_id", return_value="sha256:" + "b" * 64), \
                    mock.patch.object(api, "_docker_run", side_effect=fake_run):
                with self.assertRaisesRegex(api.ArtifactError, "timeout"):
                    api._run_linux_candidate(
                        candidate, api.RDKIT_WHEELS["linux"], 10, api.tree_digest(candidate)[1],
                    )

        removal = next(command for command in commands if command[:3] == ["docker", "rm", "--force"])
        self.assertEqual(removal[-1], cid)

    def test_create_timeout_without_cidfile_recovers_only_labelled_id(self):
        api = f01_artifact_smoke
        cid = "a" * 64
        with tempfile.TemporaryDirectory() as temporary:
            candidate = Path(temporary) / "candidate"
            candidate.mkdir()
            (candidate / "module.py").write_bytes(b"rdkit")
            commands = []
            marker = None
            container_name = None

            def fake_run(command, **_kwargs):
                nonlocal marker, container_name
                commands.append(command)
                if command[:3] == ["docker", "info", "--format"]:
                    return subprocess.CompletedProcess(command, 0, "linux\n", "")
                if command[:2] == ["docker", "create"]:
                    label = command[command.index("--label") + 1]
                    self.assertRegex(label, r"^org\.biolab\.f01\.smoke=[0-9a-f]{32}$")
                    marker = label.partition("=")[2]
                    container_name = command[command.index("--name") + 1]
                    raise api.ArtifactError("timeout")
                if command[:6] == ["docker", "container", "ls", "--all", "--quiet", "--no-trunc"]:
                    if any(argument.startswith("label=") for argument in command):
                        return subprocess.CompletedProcess(command, 0, cid + "\n", "")
                    return subprocess.CompletedProcess(command, 0, "", "")
                if command[:2] == ["docker", "inspect"]:
                    self.assertIsNotNone(marker)
                    self.assertIsNotNone(container_name)
                    return subprocess.CompletedProcess(command, 0, json.dumps([{
                        "Id": cid,
                        "Name": "/" + container_name,
                        "Config": {"Labels": {api.CANDIDATE_LABEL: marker}},
                    }]), "")
                if command[:3] == ["docker", "rm", "--force"]:
                    return subprocess.CompletedProcess(command, 0, cid + "\n", "")
                if command[:5] == ["docker", "container", "ls", "--all", "--quiet"]:
                    return subprocess.CompletedProcess(command, 0, "", "")
                raise AssertionError(command)

            with mock.patch.object(api.shutil, "which", return_value="docker"), \
                    mock.patch.object(api, "_fixed_linux_image_config_id", return_value="sha256:" + "b" * 64), \
                    mock.patch.object(api, "_docker_run", side_effect=fake_run):
                with self.assertRaisesRegex(api.ArtifactError, "timeout"):
                    api._run_linux_candidate(
                        candidate, api.RDKIT_WHEELS["linux"], 10, api.tree_digest(candidate)[1],
                    )

        lookup = next(
            command for command in commands
            if command[:3] == ["docker", "container", "ls"]
            and any(argument.startswith("label=") for argument in command)
        )
        self.assertTrue(any(
            argument.startswith("label=" + api.CANDIDATE_LABEL + "=")
            for argument in lookup
        ))
        removal = next(command for command in commands if command[:3] == ["docker", "rm", "--force"])
        self.assertEqual(removal[-1], cid)

    def test_removal_requires_confirmation_and_absence(self):
        api = f01_artifact_smoke
        cid = "a" * 64
        success = subprocess.CompletedProcess([], 0, cid, "")
        empty = subprocess.CompletedProcess([], 0, "", "")
        failure = subprocess.CompletedProcess([], 1, "", "error")
        for replies in ([failure], [empty], [success, failure], [success, success]):
            with mock.patch.object(api, "_docker_run", side_effect=replies):
                with self.assertRaises(api.ArtifactError):
                    api._remove_candidate(cid)
        with mock.patch.object(api, "_docker_run", side_effect=[success, empty]) as run:
            api._remove_candidate(cid)
            self.assertEqual(run.call_args_list[0].args[0], ["docker", "rm", "--force", cid])
            self.assertIn("id=" + cid, run.call_args.args[0])



class F01NumpyDependencyTests(unittest.TestCase):
    def test_failure_tail_is_short_printable_and_last_line_only(self):
        tail = f01_artifact_smoke._failure_tail("primeira\nImportError: x\x1b[31m" + "y" * 500 + "\n\n")
        self.assertTrue(tail.startswith(" (último erro: ImportError: x?[31m"))
        self.assertLessEqual(len(tail), 320)
        self.assertNotIn("primeira", tail)
        self.assertEqual(f01_artifact_smoke._failure_tail(""), "")

    def test_numpy_dependency_is_pinned_per_platform_and_bound_to_scope(self):
        from scripts import f01_wheel_closure

        self.assertEqual(set(f01_artifact_smoke.NUMPY_WHEELS), {"linux", "windows"})
        for platform, spec in f01_artifact_smoke.NUMPY_WHEELS.items():
            self.assertEqual((spec.package, spec.version, spec.platform), ("numpy", "2.5.5", platform))
            self.assertEqual(spec.sha256, f01_wheel_closure.DEPENDENCIES[platform]["numpy"])
            self.assertTrue(spec.url.startswith("https://files.pythonhosted.org/packages/"))
            self.assertTrue(spec.url.endswith("/" + spec.filename))
            scope = f01_artifact_smoke.scope_document(platform)
            self.assertEqual(set(scope["dependencies"]), {platform})
            self.assertEqual(scope["dependencies"][platform]["sha256"], spec.sha256)
        self.assertNotIn("pillow", json.dumps(f01_artifact_smoke.scope_document()).lower())
        source = f01_artifact_smoke.rdkit_probe_code("/opt/candidate")
        self.assertLess(source.index("import numpy"), source.index("from rdkit import"))
        self.assertIn('numpy.__version__ != "2.5.5"', source)

    def test_dependency_merges_into_candidate_without_overwriting(self):
        content = _wheel_bytes()
        spec = _spec("rdkit-2026.9.3-cp315-cp315-manylinux_2_28_x86_64.whl", content)

        def fake_download(wheel, destination):
            destination.write_bytes(content)
            return len(content)

        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            candidate = root / "candidate"
            (candidate / "other").mkdir(parents=True)
            with mock.patch.object(f01_artifact_smoke, "_download_wheel", side_effect=fake_download):
                added = f01_artifact_smoke._add_dependency(root, candidate, spec)
            self.assertEqual(f01_artifact_smoke.tree_digest(candidate)[1], added)
            self.assertTrue((candidate / "rdkit" / "__init__.py").is_file())
            self.assertFalse((root / "dependency").exists())

            clash = root / "clash"
            (clash / "RDKIT").mkdir(parents=True)
            (root / spec.filename).unlink()
            with (mock.patch.object(f01_artifact_smoke, "_download_wheel", side_effect=fake_download),
                  self.assertRaisesRegex(f01_artifact_smoke.ArtifactError, "colide")):
                f01_artifact_smoke._add_dependency(root, clash, spec)
            self.assertEqual(list((clash / "RDKIT").iterdir()), [])

    def test_module_entrypoint_delegates_to_the_imported_module(self):
        # Com duas cópias do módulo, WheelSpec deixava de ser comparável no f01_sandbox.
        code = (
            "import runpy, sys\n"
            "import scripts.f01_artifact_smoke as module\n"
            "module.main = lambda: print('DELEGATED') or 0\n"
            "sys.argv = ['f01', '--plan']\n"
            "runpy.run_module('scripts.f01_artifact_smoke', run_name='__main__')\n"
        )
        result = subprocess.run(
            [os.sys.executable, "-c", code], cwd=Path(__file__).resolve().parents[1],
            capture_output=True, text=True, timeout=60, check=False,
        )
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("DELEGATED", result.stdout)


class F01OpenmmProfileTests(unittest.TestCase):
    api = f01_artifact_smoke

    def test_openmm_profile_is_pinned_to_reviewed_cp314_wheels(self):
        profile = self.api.PROFILES["openmm"]
        docs = (Path(__file__).resolve().parents[1] / "docs" / "f01" / "DISTRIBUTIONS.md").read_text(
            encoding="utf-8")
        for platform, spec in profile.wheels.items():
            self.assertEqual((spec.platform, spec.package, spec.version), (platform, "OpenMM", "8.6.1"))
            self.assertIn(spec.sha256, docs)
            self.assertIn(spec.filename, docs)
            self.assertTrue(spec.url.endswith("/" + spec.filename))
            self.assertIn("cp314-cp314", spec.python_tag)
            dependency = profile.dependencies[platform]
            self.assertEqual((dependency.package, dependency.version), ("numpy", "2.5.5"))
            self.assertIn("cp314-cp314", dependency.python_tag)
        self.assertEqual(profile.runtime_version, "3.14.11")
        self.assertEqual(profile.entrypoint, "/usr/local/bin/python3.14")
        self.assertNotEqual(profile.linux_image_digest, self.api.LINUX_IMAGE_DIGEST)

    def test_openmm_scope_and_approval_are_distinct_from_rdkit(self):
        for platform in ("linux", "windows"):
            rdkit = self.api.owner_approval_body("a" * 40, platform)
            openmm = self.api.owner_approval_body("a" * 40, platform, "openmm")
            self.assertIn("CANDIDATE=openmm-8.6.1 ", openmm)
            self.assertNotEqual(rdkit.split("SCOPE_SHA256=")[1], openmm.split("SCOPE_SHA256=")[1])
            scope = self.api.scope_document(platform, "openmm")
            self.assertEqual(scope["candidate"], "openmm==8.6.1")
            self.assertEqual(scope["python_runtime"], "CPython 3.14.11 final")
            self.assertEqual(set(scope["platforms"]), {platform})
        with self.assertRaises(self.api.ArtifactError):
            self.api.owner_approval_body("a" * 40, "linux", "pymol")

    def test_openmm_probe_is_synthetic_reference_only_and_compiles(self):
        source = self.api.smoke_probe_code("/opt/candidate", "openmm")
        compile(source, "<f01-openmm-probe>", "exec")
        self.assertIn('getPlatformByName("Reference")', source)
        self.assertIn("openmm-8.6.1.dist-info", source)
        self.assertLess(source.index("network was reachable"), source.index("import openmm"))
        for forbidden in ("rdkit", "subprocess", "CUDA", "OpenCL", "app.", "PDBFile", "ForceField"):
            self.assertNotIn(forbidden, source)
        self.assertEqual(
            self.api.rdkit_probe_code("/opt/candidate"),
            self.api.smoke_probe_code("/opt/candidate", "rdkit"),
        )

    def test_openmm_result_schema_is_exact(self):
        spec = self.api.OPENMM_WHEELS["linux"]
        result = {
            "candidate": "openmm", "version": "8.6.1", "python_version": "3.14.11",
            "platform": "Reference", "synthetic_particles": 2,
            "synthetic_potential_kj_mol": 0.2, "synthetic_steps": 10,
            "network_blocked": True, "candidate_tree_bytes": 300, "elapsed_ms": 50,
            "cpu_seconds": 0.2, "peak_working_set_bytes": 80 * 1024 * 1024,
        }
        parsed = self.api._parse_result(json.dumps(result).encode("ascii"), spec, 300)
        self.assertEqual(parsed["platform"], "Reference")
        for key, value in (("platform", "OpenCL"), ("python_version", "3.15.3"),
                           ("synthetic_potential_kj_mol", 0.21), ("synthetic_steps", 10.0)):
            with self.subTest(key=key), self.assertRaisesRegex(self.api.ArtifactError, "diverge"):
                self.api._parse_result(json.dumps({**result, key: value}).encode("ascii"), spec, 300)
        rdkit_shaped = {**result, "synthetic_atoms": 3}
        with self.assertRaisesRegex(self.api.ArtifactError, "esquema"):
            self.api._parse_result(json.dumps(rdkit_shaped).encode("ascii"), spec, 300)

    def test_openmm_gate_records_the_owner_accepted_limitation(self):
        self.assertEqual(self.api.OPENMM_PROVENANCE_GATE, "owner-accepted-unattested")
        eligibility = self.api.scope_document("linux", "openmm")["eligibility"]
        self.assertTrue(eligibility["smoke_enabled"])
        self.assertEqual(eligibility["provenance_limitation"], self.api.UNATTESTED_LIMITATION)

    def test_blocked_openmm_gate_refuses_before_approval_and_download(self):
        with mock.patch.object(self.api, "OPENMM_PROVENANCE_GATE", "blocked-unattested"), \
                mock.patch.object(self.api, "_require_github_smoke_gate"), \
                mock.patch.object(self.api, "_verify_owner_approval") as approval, \
                mock.patch.object(self.api, "_download_wheel") as download:
            platform = "windows" if os.name == "nt" else "linux"
            with self.assertRaisesRegex(self.api.ArtifactError, "proveniência"):
                self.api._run_smoke(platform, "123", "openmm")
            approval.assert_not_called()
            download.assert_not_called()

    def test_runtime_mismatch_is_refused_after_approval_and_before_download(self):
        with mock.patch.object(self.api, "OPENMM_PROVENANCE_GATE", "owner-accepted-unattested"), \
                mock.patch.object(self.api, "_require_github_smoke_gate"), \
                mock.patch.object(self.api, "_verify_owner_approval") as approval, \
                mock.patch.object(self.api, "_download_wheel") as download, \
                mock.patch.object(self.api.sys, "version_info", (3, 15, 3, "final", 0)):
            platform = "windows" if os.name == "nt" else "linux"
            with self.assertRaisesRegex(self.api.ArtifactError, "runtime"):
                self.api._run_smoke(platform, "123", "openmm")
            approval.assert_called_once_with("123", platform, candidate="openmm")
            download.assert_not_called()

    def test_linux_inspect_requires_the_candidate_entrypoint(self):
        with tempfile.TemporaryDirectory() as temporary:
            candidate = Path(temporary) / "candidate"
            candidate.mkdir()
            config_id = "sha256:" + "c" * 64
            document = {
                "Image": config_id,
                "HostConfig": {
                    "NetworkMode": "none", "NanoCpus": 1_000_000_000,
                    "Memory": self.api.MEMORY_LIMIT_BYTES, "MemorySwap": self.api.MEMORY_LIMIT_BYTES,
                    "PidsLimit": self.api.PROCESS_LIMIT, "ShmSize": 4096, "ReadonlyRootfs": True,
                    "CapDrop": ["ALL"], "CapAdd": [], "SecurityOpt": ["no-new-privileges:true"],
                    "Privileged": False, "Binds": [], "Devices": [], "DeviceRequests": [],
                    "LogConfig": {"Type": "json-file", "Config": {"max-size": "65536", "max-file": "1"}},
                    "Tmpfs": {"/tmp": "rw,noexec,nosuid,nodev,size=33554432,uid=65534,gid=65534"},
                },
                "Config": {"User": "65534:65534", "Entrypoint": ["/usr/local/bin/python3.14"],
                           "Env": ["PATH=/usr/local/bin"]},
                "State": {"Status": "created"},
                "Mounts": [{"Type": "bind", "Source": str(candidate.resolve()),
                            "Destination": "/opt/candidate", "RW": False}],
            }
            self.api._validate_linux_candidate_inspect(document, candidate, config_id, "openmm")
            with self.assertRaisesRegex(self.api.ArtifactError, "entrypoint"):
                self.api._validate_linux_candidate_inspect(document, candidate, config_id)

    def test_spec_resolves_to_exactly_one_profile(self):
        self.assertEqual(self.api._profile_for_spec(self.api.OPENMM_WHEELS["windows"]).key, "openmm")
        self.assertEqual(self.api._profile_for_spec(self.api.RDKIT_WHEELS["linux"]).key, "rdkit")
        with self.assertRaises(self.api.ArtifactError):
            self.api._profile_for_spec(self.api.NUMPY_CP314_WHEELS["linux"])



def _npm_tarball(files: dict[str, bytes], *, symlink: str | None = None) -> bytes:
    buffer = io.BytesIO()
    with tarfile.open(fileobj=buffer, mode="w:gz") as archive:
        for name, content in files.items():
            info = tarfile.TarInfo(name)
            info.size = len(content)
            info.mode = 0o644
            archive.addfile(info, io.BytesIO(content))
        if symlink is not None:
            info = tarfile.TarInfo(symlink)
            info.type = tarfile.SYMTYPE
            info.linkname = "/etc/passwd"
            archive.addfile(info)
    return buffer.getvalue()


def _npm_spec_for(content: bytes, package: str = "molstar", version: str = "5.13.1"):
    integrity = "sha512-" + base64.b64encode(hashlib.sha512(content).digest()).decode("ascii")
    return f01_artifact_smoke._npm_spec(
        "linux", package, version, hashlib.sha256(content).hexdigest(), integrity,
    )


class F01MolstarProfileTests(unittest.TestCase):
    api = f01_artifact_smoke
    manifest = json.dumps({"name": "molstar", "version": "5.13.1"}).encode("ascii")

    def _write(self, directory: Path, content: bytes, spec) -> Path:
        path = directory / spec.filename
        path.write_bytes(content)
        return path

    def test_molstar_profile_is_pinned_to_reviewed_tarballs(self):
        profile = self.api.PROFILES["molstar"]
        docs = (Path(__file__).resolve().parents[1] / "docs" / "f01" / "DISTRIBUTIONS.md").read_text(
            encoding="utf-8")
        for platform in ("linux", "windows"):
            spec = profile.wheels[platform]
            dependency = profile.dependencies[platform]
            self.assertEqual((spec.package, spec.version), ("molstar", "5.13.1"))
            self.assertEqual((dependency.package, dependency.version), ("tslib", "2.8.1"))
            for item in (spec, dependency):
                self.assertTrue(item.url.startswith("https://registry.npmjs.org/"))
                self.assertTrue(item.integrity.startswith("sha512-"))
                self.assertIn(item.sha256, docs)
        self.assertEqual(profile.linux_image, "node@" + self.api.MOLSTAR_LINUX_IMAGE_DIGEST)
        self.assertEqual(profile.guard_relative, "node_modules/molstar/package.json")
        self.assertEqual(self.api.PROFILES["rdkit"].guard_relative,
                         "rdkit-2026.9.3.dist-info/METADATA")
        self.assertIn(self.api.MOLSTAR_SUBSET_SHA256, docs)

    def test_scope_records_node_subset_and_integrity(self):
        for platform in ("linux", "windows"):
            scope = self.api.scope_document(platform, "molstar")
            self.assertEqual(scope["candidate"], "molstar@5.13.1")
            self.assertEqual(scope["node_runtime"]["version"], "v22.24.0")
            self.assertEqual(scope["installed_subset"]["molstar"]["files"], 299)
            self.assertIn("integrity", scope["platforms"][platform])
            self.assertEqual(scope["dependencies"][platform]["package"], "tslib@2.8.1")
            self.assertTrue(scope["eligibility"]["smoke_enabled"])
            self.assertEqual(scope["eligibility"]["provenance_limitation"],
                             self.api.NPM_UNATTESTED_LIMITATION)
            body = self.api.owner_approval_body("a" * 40, platform, "molstar")
            self.assertIn("CANDIDATE=molstar-5.13.1 ", body)
        self.assertNotIn("node_runtime", self.api.scope_document("linux", "rdkit"))

    def test_tarball_inspection_checks_hashes_prefix_and_manifest(self):
        good = _npm_tarball({"package/package.json": self.manifest, "package/LICENSE": b"MIT"})
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            spec = _npm_spec_for(good)
            archive = self._write(root, good, spec)
            self.assertEqual(self.api.inspect_tarball(archive, spec), (len(good), len(self.manifest) + 3))
            self.api.extract_tarball(archive, root / "out", spec)
            self.assertEqual((root / "out" / "LICENSE").read_bytes(), b"MIT")
            self.assertFalse(os.access(root / "out" / "LICENSE", os.W_OK) and os.name != "nt"
                             and os.geteuid() != 0)
            with self.assertRaisesRegex(self.api.ArtifactError, "SHA-256"):
                self.api.inspect_tarball(archive, spec.__class__(**{**spec.__dict__, "sha256": "0" * 64}))
            with self.assertRaisesRegex(self.api.ArtifactError, "sha512"):
                self.api.inspect_tarball(archive, spec.__class__(
                    **{**spec.__dict__, "integrity": "sha512-" + base64.b64encode(b"0" * 64).decode()}))
        cases = {
            "symlink": (_npm_tarball({"package/package.json": self.manifest},
                                     symlink="package/link"), "nem diretório"),
            "prefixo": (_npm_tarball({"package/package.json": self.manifest, "other/x.js": b""}),
                        "package/"),
            "manifesto": (_npm_tarball({"package/package.json": b'{"name":"molstar","version":"5.13.0"}'}),
                          "diverge"),
            "duplicado": (_npm_tarball({"package/package.json": self.manifest,
                                        "package/A.js": b"", "package/a.js": b""}), "duplicados"),
            "travessia": (_npm_tarball({"package/package.json": self.manifest,
                                        "package/../x.js": b""}), "inválidos"),
        }
        for name, (content, message) in cases.items():
            with self.subTest(name=name), tempfile.TemporaryDirectory() as temporary:
                spec = _npm_spec_for(content)
                archive = self._write(Path(temporary), content, spec)
                with self.assertRaisesRegex(self.api.ArtifactError, message):
                    self.api.inspect_tarball(archive, spec)

    def test_subset_follows_literal_relative_requires_only(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            files = {
                "package.json": b"{}", "LICENSE": b"MIT",
                "lib/commonjs/mol-io/reader/cif.js": b'require("tslib"); require("./cif/text")',
                "lib/commonjs/mol-io/reader/cif/text.js": b"",
                "lib/commonjs/mol-model-formats/structure/mmcif.js": b'require("../../mol-task")',
                "lib/commonjs/mol-task/index.js": b"",
                "lib/commonjs/mol-model/structure.js": b"",
                "lib/commonjs/mol-gl/unused.js": b"",
            }
            for name, content in files.items():
                (root / name).parent.mkdir(parents=True, exist_ok=True)
                (root / name).write_bytes(content)
            expected = sorted(set(files) - {"lib/commonjs/mol-gl/unused.js"})
            digest = hashlib.sha256("\n".join(expected).encode()).hexdigest()
            with mock.patch.object(self.api, "MOLSTAR_SUBSET_FILES", len(expected)), \
                    mock.patch.object(self.api, "MOLSTAR_SUBSET_SHA256", digest):
                self.assertEqual(self.api.molstar_subset(root), expected)
                (root / "lib/commonjs/mol-task/index.js").write_bytes(b'require("react")')
                with self.assertRaisesRegex(self.api.ArtifactError, "externa"):
                    self.api.molstar_subset(root)
                (root / "lib/commonjs/mol-task/index.js").write_bytes(b'require("./missing")')
                with self.assertRaisesRegex(self.api.ArtifactError, "sem ficheiro"):
                    self.api.molstar_subset(root)
            (root / "lib/commonjs/mol-task/index.js").write_bytes(b"")
            with self.assertRaisesRegex(self.api.ArtifactError, "diverge"):
                self.api.molstar_subset(root)

    def test_node_probe_is_synthetic_and_offline(self):
        source = self.api.molstar_node_probe("/opt/candidate")
        self.assertLess(source.index("network was reachable"), source.index("require(path.join(lib"))
        self.assertIn("HETATM 3 O O1 UNL", source)
        for forbidden in ("child_process", "http", "fetch(", "WebGL", "document.", "eval(", "/build/"):
            self.assertNotIn(forbidden, source)
        node = shutil.which("node")
        if node:
            with tempfile.TemporaryDirectory() as temporary:
                script = Path(temporary) / "probe.js"
                script.write_text(source, encoding="utf-8")
                subprocess.run([node, "--check", str(script)], check=True, timeout=30)
        wrapper = self.api.smoke_probe_code("C:\\volume\\candidate", "molstar")
        compile(wrapper, "<f01-molstar-wrapper>", "exec")
        self.assertIn('"runtime" / "node.exe"', wrapper)
        self.assertIn("'--disable-wasm-trap-handler', '--preserve-symlinks'", wrapper)
        arguments = self.api._linux_probe_arguments(self.api.PROFILES["molstar"])
        self.assertEqual(arguments[:3], ["--disable-wasm-trap-handler", "--preserve-symlinks", "-e"])
        self.assertEqual(self.api._linux_probe_arguments(self.api.PROFILES["rdkit"])[:3],
                         ["-I", "-S", "-B"])
        with self.assertRaises(self.api.ArtifactError):
            self.api.molstar_node_probe("/opt/x\nrequire('child_process')")

    def test_molstar_result_schema_is_exact(self):
        result = {
            "candidate": "molstar", "version": "5.13.1", "node_version": "v22.24.0",
            "synthetic_atoms": 3, "synthetic_elements": "C,C,O", "structure_elements": 3,
            "network_blocked": True, "candidate_tree_bytes": 300, "elapsed_ms": 40,
            "cpu_seconds": 0.3, "peak_working_set_bytes": 70 * 1024 * 1024,
        }
        for platform in ("linux", "windows"):
            spec = self.api.MOLSTAR_TARBALLS[platform]
            self.assertEqual(
                self.api._parse_result(json.dumps(result).encode(), spec, 300)["structure_elements"], 3)
            for key, value in (("node_version", "v24.0.0"), ("synthetic_elements", "C,O,C"),
                               ("candidate_tree_bytes", 301)):
                with self.subTest(platform=platform, key=key), \
                        self.assertRaisesRegex(self.api.ArtifactError, "diverge"):
                    self.api._parse_result(json.dumps({**result, key: value}).encode(), spec, 300)
            with self.assertRaisesRegex(self.api.ArtifactError, "esquema"):
                self.api._parse_result(
                    json.dumps({**result, "python_version": "3.15.3"}).encode(), spec, 300)

    def test_node_image_digest_must_come_from_the_node_repository(self):
        config_id = "sha256:" + "a" * 64
        image = {"Id": config_id, "Os": "linux", "Architecture": "amd64",
                 "RepoDigests": ["node@" + self.api.MOLSTAR_LINUX_IMAGE_DIGEST]}
        completed = subprocess.CompletedProcess([], 0, json.dumps([image]), "")
        with mock.patch.object(self.api, "_docker_run", return_value=completed):
            self.assertEqual(self.api._fixed_linux_image_config_id("molstar"), config_id)
        image["RepoDigests"] = ["python@" + self.api.MOLSTAR_LINUX_IMAGE_DIGEST]
        completed = subprocess.CompletedProcess([], 0, json.dumps([image]), "")
        with mock.patch.object(self.api, "_docker_run", return_value=completed), \
                self.assertRaisesRegex(self.api.ArtifactError, "diverge"):
            self.api._fixed_linux_image_config_id("molstar")

    def test_read_only_staging_tree_is_removed_after_clearing_the_flag(self):
        with tempfile.TemporaryDirectory() as temporary:
            staging = Path(temporary) / "molstar-full"
            (staging / "build").mkdir(parents=True)
            target = staging / "build" / "favicon.ico"
            target.write_bytes(b"ico")
            target.chmod(0o444)
            removed = []
            # Simula o Windows: o primeiro unlink de um ficheiro só de leitura é negado.
            self.api._clear_read_only_and_retry(
                removed.append, str(target), PermissionError(13, "Access is denied"))
            self.assertEqual(removed, [str(target)])
            self.assertTrue(target.stat().st_mode & stat.S_IWRITE)
            with self.assertRaises(FileNotFoundError):
                self.api._clear_read_only_and_retry(
                    removed.append, str(target), FileNotFoundError(2, "missing"))
            target.chmod(0o444)
            self.api._remove_read_only_tree(staging)
            self.assertFalse(staging.exists())

    def test_npm_download_only_accepts_the_registry_host(self):
        spec = self.api.MOLSTAR_TARBALLS["linux"]

        class Response(io.BytesIO):
            headers: dict = {}

            def geturl(self):
                return "https://files.pythonhosted.org/x.tgz"

            def __enter__(self):
                return self

            def __exit__(self, *args):
                return False

        with tempfile.TemporaryDirectory() as temporary, \
                mock.patch.object(self.api, "_open_without_redirects", return_value=Response(b"x")), \
                self.assertRaisesRegex(self.api.ArtifactError, "host"):
            self.api._download_wheel(spec, Path(temporary) / spec.filename)


if __name__ == "__main__":
    unittest.main()
