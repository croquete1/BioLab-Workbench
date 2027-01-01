"""Recolher uma execução normal do eco sintético, sem prova de esgotamento."""
from contextlib import ExitStack
import os
import threading
import time
from pathlib import Path
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[1]
if not __package__:
    sys.path.insert(0, str(ROOT))

from scripts.benchmark_adapter_catalog import check_checkout
from scripts import check_delivery_evidence as evidence
from scripts.check_delivery_evidence import _identity, _read_entry, _stat_identity, _verify, LIMITS, PROFILES
from scripts.cli_exit import exit_cli, report_error
from scripts.local_input import read_bounded
from scripts.workspace_output import output_batch
from scripts.release_source import resolve_commit


def _checkout(sha):
    if resolve_commit("HEAD", ROOT) != sha:
        raise ValueError("revisão divergente")
    check_checkout(ROOT, sha)


PLATFORM = sys.platform
# Só para diagnóstico. A validação de sucesso continua a exigir stderr vazio.
_CAPTURE_LIMITS = {**LIMITS, "stderr": 4096, "exit": 16}
_TIMEOUT = 300


def _pipe(stack, limit):
    reader, writer = os.pipe()
    try:
        sink = stack.enter_context(os.fdopen(writer, "wb", buffering=0))
    except BaseException:
        os.close(reader)
        os.close(writer)
        raise
    try:
        source = os.fdopen(reader, "rb", buffering=0)
    except BaseException:
        os.close(reader)
        raise
    results = []

    def drain():
        try:
            with source:
                results.append(read_bounded(source, limit))
        except (OSError, ValueError):
            return

    try:
        thread = threading.Thread(target=drain, daemon=True)
        thread.start()
    except RuntimeError as exc:
        source.close()
        raise OSError("Leitor indisponível.") from exc

    def finish(deadline):
        thread.join(max(0, deadline - time.monotonic()))
        if thread.is_alive() or time.monotonic() > deadline:
            raise subprocess.TimeoutExpired("captura", _TIMEOUT)
        if not results or len(results[0]) > limit:
            raise ValueError("Canal incompleto ou excessivo.")
        return results[0]

    return sink, finish


def _collect(command, publish):
    # Os descritores de ficheiros e do registo nunca passam para o produtor.
    with ExitStack() as stack:
        out, stdout = _pipe(stack, _CAPTURE_LIMITS["stdout"])
        err, stderr = _pipe(stack, _CAPTURE_LIMITS["stderr"])
        deadline = time.monotonic() + _TIMEOUT
        try:
            result = subprocess.run(command, cwd=ROOT, stdin=subprocess.DEVNULL, stdout=out,
                                    stderr=err, timeout=_TIMEOUT, close_fds=True, check=False)
        finally:
            stack.close()
            # Só conservar canais delimitados por EOF dentro do prazo original.
            publish("stdout", stdout(deadline))
            publish("stderr", stderr(deadline))
    publish("exit", f"{result.returncode}\n".encode("ascii"))
    return result.returncode


def capture(sha, folder):
    if PLATFORM not in ("win32", "linux") or Path.cwd().resolve() != ROOT:
        raise ValueError("ambiente inesperado")
    if any(key.upper().startswith(("GIT_", "BIOLAB_TEST_ECHO_")) for key in os.environ):
        raise ValueError("ambiente alternativo")
    target = Path(os.environ.get("CARGO_TARGET_DIR", ""))
    if not target.is_absolute() or not target.is_dir() or target.drive.startswith("\\\\"):
        raise ValueError("pasta de compilação inválida")
    target = target.resolve(strict=True)
    if not folder.name or folder.name in (".", "..") or folder.drive.startswith("\\\\"):
        raise ValueError("destino inválido")
    folder = folder.parent.resolve(strict=True) / folder.name
    if (folder.is_relative_to(ROOT) or target.is_relative_to(ROOT)
            or folder.is_relative_to(target) or target.is_relative_to(folder)):
        raise ValueError("destinos sobrepostos")
    _checkout(sha)
    with output_batch(folder, _CAPTURE_LIMITS, rollback=False) as publish:
        identity = _identity(folder, directory=True)[:2]
        observed = {}

        def record(name, payload):
            if _identity(folder, directory=True)[:2] != identity:
                raise ValueError("Pasta substituída.")
            original = publish(name, payload)
            current = _identity(folder / name)
            if current[:3] != (*_stat_identity(original)[:2], len(payload)):
                raise ValueError("Saída substituída.")
            observed[name] = current

        command = [sys.executable, "-I", "-S", "-B", "-X", "utf8", "-W", "error",
                   str(ROOT / "scripts" / "verify_local_delivery.py")]
        if _collect(command, record):
            return 1
        _checkout(sha)
        commit = sha.encode("ascii")
        data = {"commit": commit + b"\n"}
        for name, expected in observed.items():
            data[name] = _read_entry(folder / name, LIMITS[name], expected)
        windows = PLATFORM == "win32"
        _verify(data, commit, PROFILES["standard"][0 if windows else 1],
                "Job=0" if windows else "waitpid=ECHILD")
        if any(_identity(folder / name) != expected for name, expected in observed.items()):
            raise ValueError("Captura alterada.")
        record("commit", data["commit"])
        final = evidence._snapshot(folder)
        if final[0][:2] != identity or final[1] != observed or final[2] != data:
            raise ValueError("Captura alterada.")
    return 0


def main(args):
    if len(args) != 2 or not (sys.flags.isolated and sys.flags.no_site and sys.dont_write_bytecode):
        return report_error("Uso: python -I -S -B scripts/capture_delivery_evidence.py SHA PASTA_NOVA", 64)
    try:
        return capture(args[0], Path(args[1]))
    except (OSError, subprocess.SubprocessError):
        return report_error("Recolha incompleta. Conferir os registos antes de repetir.", 1)
    except ValueError:
        return report_error("Ambiente, revisão, destino ou resultado incompatível.", 2)


if __name__ == "__main__":
    exit_cli(main(sys.argv[1:]))
