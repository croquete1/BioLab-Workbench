"""Instalação portátil exclusiva de um alvo libtest e dos seus filhos."""

from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile


# Cada alvo tem um único registo persistente. Os cenários de morte do
# dono não podem concorrer com escritas de cenários alheios nesse registo.
CRASH_TARGETS = frozenset({
    "biolab_core", "queue", "recovery", "recovery_scratch", "recovery_tracked", "exchange_process",
})


def test_args(binary, args):
    target = binary.rsplit("-", 1)[0]
    if args:
        return args
    if sys.platform == "win32" and target == "exchange_disposable":
        return ["--test-threads=1"]
    if sys.platform == "linux" and target in CRASH_TARGETS:
        return ["--test-threads=1"]
    return args


def run(binary, args):
    source = Path(binary).absolute()
    name = re.fullmatch(r"[a-zA-Z0-9_]+-([0-9a-f]{16})(?:\.exe)?", source.name)
    folder = source.parent
    if (not name or source.is_symlink() or not source.is_file()
            or not (folder.name == "deps" or
                    (folder.name == "out" and folder.parent.name == name[1]
                     and folder.parent.parent.name == "biolab-core"))):
        raise ValueError("Alvo libtest inesperado.")
    # O diretório de build já permite executar o alvo. Não depender de /tmp
    # executável nem tocar no saldo de outras instalações, mesmo após falha.
    with tempfile.TemporaryDirectory(dir=source.parent, prefix="ci-") as home:
        target = Path(home) / source.name
        shutil.copy(source, target)
        result = subprocess.run([str(target), *test_args(source.name, args)], check=False)
        return result.returncode if result.returncode >= 0 else 128 - result.returncode


if __name__ == "__main__":
    sys.exit(run(sys.argv[1], sys.argv[2:]))
