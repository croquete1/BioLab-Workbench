"""Recolher uma execução normal do eco sintético, sem prova de esgotamento."""
import os
from pathlib import Path
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[1]
if not __package__:
    sys.path.insert(0, str(ROOT))

from scripts.benchmark_adapter_catalog import check_checkout
from scripts.check_delivery_evidence import _capture, _identity, _verify, LIMITS, PROFILES
from scripts.cli_exit import exit_cli, report_error, write_complete
from scripts.local_input import read_regular_file
from scripts.release_source import resolve_commit


def _checkout(sha):
    if resolve_commit("HEAD", ROOT) != sha:
        raise ValueError("revisão divergente")
    check_checkout(ROOT, sha)


def capture(sha, folder):
    if sys.platform not in ("win32", "linux") or Path.cwd().resolve() != ROOT:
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
    folder.mkdir(mode=0o700)
    identity = _identity(folder, directory=True)[:2]

    def path(name):
        if _identity(folder, directory=True)[:2] != identity:
            raise ValueError("pasta substituída")
        return folder / name

    command = [sys.executable, "-I", "-S", "-B", "-X", "utf8", "-W", "error",
               str(ROOT / "scripts" / "verify_local_delivery.py")]
    with path("stdout").open("xb") as out, path("stderr").open("xb") as err:
        originals = [os.fstat(stream.fileno()) for stream in (out, err)]
        result = subprocess.run(command, cwd=ROOT, stdin=subprocess.DEVNULL, stdout=out,
                                stderr=err, timeout=300, close_fds=True, check=False)
    with path("exit").open("xb") as stream:
        write_complete(stream, f"{result.returncode}\n".encode("ascii"))
    if result.returncode:
        return 1
    _checkout(sha)
    # O SHA fica para o fim. Uma recolha interrompida não forma uma captura.
    commit = sha.encode("ascii")
    data = {"commit": commit + b"\n"}
    for name, original in zip(("stdout", "stderr"), originals, strict=True):
        entry = path(name)
        if not os.path.samestat(original, entry.lstat()):
            raise ValueError("saída substituída")
        data[name] = read_regular_file(entry, LIMITS[name])
    data["exit"] = read_regular_file(path("exit"), LIMITS["exit"])
    windows = sys.platform == "win32"
    _verify(data, commit, PROFILES["standard"][0 if windows else 1],
            "Job=0" if windows else "waitpid=ECHILD")
    with path("commit").open("xb") as stream:
        write_complete(stream, data["commit"])
    if _capture(folder) != data or _identity(folder, directory=True)[:2] != identity:
        raise ValueError("captura alterada")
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
