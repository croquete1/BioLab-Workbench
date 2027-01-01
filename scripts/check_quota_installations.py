"""Verificar duas instalações de produção com um único saldo sintético."""

import json
import os
from pathlib import Path
import shutil
import subprocess
import tempfile

from .output_quota import UNIT, reserve


def require(condition, message):
    if not condition:
        raise RuntimeError(message)


def verify(root):
    ledger = root / "biolab-quota-v1.blq"
    target = root / "target"
    env = dict(os.environ, BIOLAB_QUOTA_LEDGER_PATH=str(ledger),
               CARGO_TARGET_DIR=str(target))
    build = subprocess.run(
        ["cargo", "test", "--offline", "--locked", "--release", "--lib", "--test",
         "queue", "--no-run", "--message-format=json"],
        env=env, stdout=subprocess.PIPE, timeout=600, check=True,
    )
    binaries = {}
    for line in build.stdout.splitlines():
        item = json.loads(line)
        if item.get("executable"):
            binaries[item["target"]["name"]] = Path(item["executable"])

    def provision(path):
        subprocess.run([binaries["biolab-core"], "init-quota-ledger", path],
                       check=True, timeout=20)

    first, second = root / "first", root / "second"
    for folder in (first, second):
        folder.mkdir()
        shutil.copy2(binaries["queue"], folder)
    provision(first / ledger.name)

    def attempt(folder, name, mode, accepted):
        cwd = folder / name
        cwd.mkdir()
        # Uma variável em execução não pode escolher outro registo.
        result = subprocess.run(
            [folder / binaries["queue"].name, "--ignored", "--exact", "abrupt_queue_child"],
            env=dict(env, BIOLAB_QUEUE_ABRUPT_TEST_CHILD=mode,
                     BIOLAB_QUOTA_LEDGER_PATH=str(first / ledger.name)),
            cwd=cwd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, timeout=45,
        )
        require(result.returncode == (37 if accepted else 101),
                f"{name}: {result.returncode} {result.stdout[-1024:]!r}")
        if not accepted:
            require(not any(cwd.iterdir()), "Escrita após recusa")
        require(not (folder / ".biolab-state-v1").exists(), "Saldo portátil")

    attempt(second, "missing-strict", "strict-denied", True)
    attempt(second, "missing", "1", False)
    require(not ledger.exists(), "Criação sem provisão")
    provision(ledger)
    empty = ledger.read_bytes()
    require(empty.endswith(b"Z" * 640), "Formato inesperado")

    def balance(used: int) -> bytes:
        return empty[:-640] + bytes([165]) * used + b"Z" * (640 - used)

    # Domínio de ensaio sem outros escritores. O Rust tem saldo persistente
    # livre, mas o Python ocupa todas as posições nativas antes da criação.
    with reserve(512 * UNIT), reserve(128 * UNIT):
        attempt(second, "native-full", "strict-denied", True)
        require(ledger.read_bytes() == empty, "Recusa nativa alterou o saldo")
    attempt(first, "protected", "protected", True)
    require(ledger.read_bytes() == balance(2), "Marcador e documento sem duplicação após reabertura")
    attempt(first, "partial", "partial", True)
    require(ledger.read_bytes() == balance(7), "Dívida da saída parcial, dos marcadores e documentos")
    attempt(second, "restart", "1", True)
    require(ledger.read_bytes() == balance(9), "Dívida anterior e nova fila")
    attempt(second, "rename", "moved", True)
    require(ledger.read_bytes() == balance(10), "A ausência do nome não prova remoção")
    require((second / "rename" / "moved").is_dir(), "Área deslocada removida")
    attempt(first, "archive", "archive", True)
    require(ledger.read_bytes() == balance(13), "Débito do arquivo e relatório publicado")
    attempt(second, "after-archive", "1", True)
    require(ledger.read_bytes() == balance(15), "Publicações esquecidas após reinício")
    # Cópias privadas do publicador, sem importar módulos do checkout no filho.
    from .output_ledger import Installation, prepare_profile
    import sys

    def install(folder):
        output = folder / "reports"
        output.mkdir(mode=0o700)
        for module in ("workspace_output", "cli_exit", "output_quota", "output_ledger"):
            shutil.copyfile(Path(__file__).with_name(module + ".py"), folder / (module + ".py"))
        (folder / "output_profile.json").write_bytes(prepare_profile(ledger, output))

    def publish(folder, name, size, expected, interrupt=False):
        child = """import os,sys
sys.path.insert(0,sys.argv[1])
from workspace_output import publish
if sys.argv[4] == "True":
    os.link = lambda *args: os._exit(37)
sys.exit(publish(bytes(int(sys.argv[3])),sys.argv[2]))
"""
        path = folder / "reports" / name
        result = subprocess.run(
            [sys.executable, "-I", "-S", "-B", "-c", child, folder, path, str(size), str(interrupt)],
            cwd=root, env=dict(env, BIOLAB_QUOTA_LEDGER_PATH=str(first / ledger.name)),
            stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=20,
        )
        require(result.returncode == expected and not result.stdout,
                f"Publicação {name}: {result.returncode} {result.stderr[-256:]!r}")
        require(path.read_bytes() == bytes(size) if not expected else not path.exists(),
                "Destino Python inesperado")

    install(first)
    install(second)
    publish(first, "one", UNIT + 1, 0)
    require(ledger.read_bytes() == balance(17), "Publicação Python sem débito")
    publish(second, "lost", 1, 37, True)
    require(ledger.read_bytes() == balance(18), "Perda do processo apagou a dívida")
    residual, = (second / "reports").iterdir()
    require(residual.read_bytes() == bytes(1), "Temporário interrompido inesperado")
    attempt(first, "after-python", "1", True)
    require(ledger.read_bytes() == balance(20), "Rust perdeu a dívida Python")
    with Installation(ledger, first / "reports").locked(
            (first / "output_profile.json").read_bytes()):
        publish(second, "busy", 1, 1)
        attempt(second, "locked-domain", "strict-denied", True)
    require(ledger.read_bytes() == balance(20), "Contenção alterou o saldo")
    publish(second, "after-lock", 0, 0)
    require(ledger.read_bytes() == balance(21), "Saída vazia sem débito")
    full = balance(640)
    # Um marcador e duas extensões. Com apenas duas livres a segunda
    # reserva tem de falhar, e a primeira é restituída ao sair.
    slot = "reservations_require_the_original_volume_directory_and_distinct_objects"
    for free in (3, 2):
        before = full[:-free] + b"Z" * free
        ledger.write_bytes(before)
        result = subprocess.run(
            [binaries["biolab_core"], slot], env=env, cwd=second,
            stdout=subprocess.PIPE, stderr=subprocess.STDOUT, timeout=45,
        )
        if free == 3:
            require(result.returncode == 0 and b"1 passed" in result.stdout,
                    f"Falha com três parcelas: {result.stdout[-1024:]!r}")
        else:
            require(result.returncode == 101 and b"QuotaExceeded" in result.stdout,
                    "Segunda extensão sem capacidade")
        require(ledger.read_bytes() == before, "Restituição das extensões")
    # Um produtor mantém o último débito enquanto o outro tenta publicar.
    ledger.write_bytes(balance(639))
    holder = """import os,sys
sys.path.insert(0,sys.argv[1])
from workspace_output import publish
link = os.link
def wait_for_peer(*args):
    sys.stdout.buffer.write(b"R")
    sys.stdout.buffer.flush()
    if sys.stdin.buffer.read(1) != b"G":
        os._exit(38)
    link(*args)
os.link = wait_for_peer
sys.exit(publish(b"x", sys.argv[2]))
"""
    from threading import Event, Thread

    destination = first / "reports" / "last-python"
    with subprocess.Popen(
            [sys.executable, "-I", "-S", "-B", "-c", holder, first, destination],
            cwd=root, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
    ) as owner:
        ready = Event()

        def signal_ready():
            if owner.stdout.read(1) == b"R":
                ready.set()

        reader = Thread(target=signal_ready, daemon=True)
        reader.start()
        try:
            require(ready.wait(15), "Produtor sem reserva")
            require(not destination.exists() and ledger.read_bytes() == full, "Último débito")
            publish(second, "no-room", 1, 1)
            attempt(second, "no-room-rust", "strict-denied", True)
            owner.stdin.write(b"G")
            owner.stdin.flush()
            require(owner.wait(timeout=15) == 0, "Última publicação recusada")
        finally:
            if owner.poll() is None:
                owner.kill()
                owner.wait(timeout=10)
            reader.join(timeout=5)
        require(not reader.is_alive(), "Leitor de controlo pendente")
    require(destination.read_bytes() == b"x" and ledger.read_bytes() == full,
            "Dívida perdida na saída")
    ledger.write_bytes(balance(637))
    attempt(second, "no-growth", "growth-denied", True)
    require(ledger.read_bytes() == balance(639), "Crescimento recusado alterou o saldo")
    attempt(first, "last", "strict-last", True)
    require(ledger.read_bytes() == full, "Inicialização interrompida sem débito")
    publish(first, "full-python", 1, 1)
    attempt(second, "full-archive", "archive-full", True)
    attempt(second, "full-strict", "strict-denied", True)
    attempt(second, "full", "1", False)
    require(ledger.read_bytes() == full, "Saldo alterado na recusa")
    print("PASS quota entre duas instalações, reinício e recusas")


if __name__ == "__main__":
    with tempfile.TemporaryDirectory(prefix="biolab-install-") as directory:
        verify(Path(directory).resolve())
