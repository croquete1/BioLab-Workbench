"""Validação sintética em tmpfs descartável. Sem autorização de produção."""
from pathlib import Path
import subprocess
import sys

if not __package__:
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from scripts import confined_benchmark as benchmark, output_ledger
from scripts.linux_confinement import MAX_VOLUME, require, volume

REVISION = "0" * 40


def verify():
    domain = output_ledger.configured_binding()
    identity = volume(domain, volatile=True)
    require(identity[2] == MAX_VOLUME)
    installation = domain.installation
    require(installation.root == Path("/scratch/reports")
            and installation.ledger == Path("/scratch/biolab-quota-v1.blq"))

    def check(count):
        require(volume(domain, volatile=True) == identity)
        with installation.locked(domain.profile) as (_, _, used):
            require(used == count)
        require(not any(installation.root.iterdir()))

    check(0)
    # O caminho persistente recusa tmpfs antes do primeiro débito.
    command = [sys.executable, "-I", "-S", "-B", "-X", "utf8", "-W", "error"]
    result = subprocess.run([*command, benchmark.__file__, REVISION], env={}, cwd="/",
                            stdin=subprocess.DEVNULL, capture_output=True, timeout=20)
    require(result.returncode == 1 and not result.stdout)
    check(0)
    # Um ficheiro regular, mesmo de diagnóstico, impede qualquer saída.
    with installation.ledger.open("rb") as inherited:
        result = subprocess.run([*command, benchmark.__file__, REVISION], env={}, cwd="/",
                                stdin=inherited, capture_output=True, timeout=20)
        require(result.returncode == 1 and not result.stdout and not result.stderr)
    check(0)
    for count in (306, 612):
        subprocess.run([*command, str(Path(__file__).resolve()), "--once"],
                       env={}, cwd="/", stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                       timeout=210, check=True)
        check(count)
    # O terceiro plano não cabe. Não iniciar o leitor, não produzir métricas.
    from unittest.mock import patch
    with patch.object(benchmark, "_run", side_effect=AssertionError):
        try:
            benchmark._supervise(REVISION, volatile=True)
        except OSError:
            pass
        else:
            raise RuntimeError("Quota excedida sem recusa.")
    check(640)
    print("PASS tmpfs descartável, dois supervisores e recusa antes do terceiro leitor")


if __name__ == "__main__":
    require(sys.flags.isolated and sys.flags.no_site and sys.flags.dont_write_bytecode)
    if sys.argv[1:] == ["--once"]:
        binding = output_ledger.configured_binding()
        require(volume(binding, volatile=True)[2] == MAX_VOLUME
                and binding.installation.root == Path("/scratch/reports"))
        benchmark._supervise(REVISION, volatile=True)
    else:
        require(len(sys.argv) == 1)
        verify()
