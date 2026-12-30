"""Conferir duas capturas locais do eco sintético sem executar produtores."""
import hashlib
import json
from pathlib import Path
import re
import stat
import sys

if __package__:
    from .cli_exit import exit_cli, report_error, write_output
    from .local_input import read_regular_file
else:
    from cli_exit import exit_cli, report_error, write_output
    from local_input import read_regular_file


# Referência independente do produtor. Uma alteração do protocolo exige revisão.
CASES = (
    "sucesso", "cancelamento", "perda-da-fila", "perda-da-testemunha",
    "perda-do-controlador", "sem-confirmação", "perda-antes-da-publicação",
    "perda-da-testemunha-e-da-fila",
)
PROFILES = {
    "standard": ("aplicação-Windows", "reservas"),
    "physical": ("NTFS", "tmpfs"),
}
LIMITS = {"commit": 42, "exit": 3, "stdout": 2048, "stderr": 0}


def _identity(path, directory=False):
    info = path.lstat()
    if (not info.st_ino or getattr(info, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT
            or not (stat.S_ISDIR(info.st_mode) if directory else stat.S_ISREG(info.st_mode))):
        raise ValueError("entrada não regular")
    return info.st_dev, info.st_ino, info.st_size, info.st_mtime_ns


def _snapshot(folder):
    root = _identity(folder, directory=True)
    entries = {name: _identity(folder / name) for name in LIMITS}
    if len({key[:2] for key in entries.values()}) != len(entries):
        raise ValueError("entradas repetidas")
    data = {name: read_regular_file(folder / name, limit) for name, limit in LIMITS.items()}
    if root != _identity(folder, directory=True) or any(
            entries[name] != _identity(folder / name) for name in LIMITS):
        raise ValueError("captura alterada")
    return root, entries, data


def _capture(folder):
    return _snapshot(folder)[2]


def _verify(data, sha, quota, process):
    if (data["commit"] not in (sha + b"\n", sha + b"\r\n")
            or data["exit"] not in (b"0\n", b"0\r\n") or data["stderr"]):
        raise ValueError("execução não confirmada")
    expected = "".join(
        f"F02 integração {case} {quota}=2097152 {process} reabertura=ok\n" for case in CASES
    ).encode("utf-8")
    raw = data["stdout"]
    if raw not in (expected, expected.replace(b"\n", b"\r\n")):
        raise ValueError("relatório divergente")
    return {"quota": quota, "cases": len(CASES), "stdout_sha256": hashlib.sha256(raw).hexdigest()}


def check(profile, commit, windows, linux):
    if profile not in PROFILES or not re.fullmatch("[0-9a-f]{40}", commit) or commit == "0" * 40:
        raise ValueError("referência inválida")
    sha = commit.encode("ascii")
    win_quota, linux_quota = PROFILES[profile]
    win, lin = _snapshot(windows), _snapshot(linux)
    result = dict(schema_version=1, scope="declared_delivery_reports", commit=commit, profile=profile,
                  windows=_verify(win[2], sha, win_quota, "Job=0"),
                  linux=_verify(lin[2], sha, linux_quota, "waitpid=ECHILD"),
                  origin_verified=False, execution_authorized=False, phase_approved=False)
    if _snapshot(windows) != win or _snapshot(linux) != lin:
        raise ValueError("capturas instáveis")
    return result


def main(args):
    if len(args) != 4:
        return report_error("Uso: check_delivery_evidence standard|physical SHA WINDOWS LINUX", 64)
    try:
        result = check(args[0], args[1], Path(args[2]), Path(args[3]))
    except OSError:
        return report_error("Não foi possível ler ambas as capturas.", 1)
    except ValueError:
        return report_error("Capturas incompletas, instáveis ou incompatíveis com a referência.", 2)
    return write_output((json.dumps(result, sort_keys=True, ensure_ascii=False) + "\n").encode("utf-8"))


if __name__ == "__main__":
    exit_cli(main(sys.argv[1:]))
