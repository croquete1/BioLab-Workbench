"""Verificar duas instalações de produção com um único saldo sintético."""

import json
import os
from pathlib import Path
import shutil
import subprocess
import tempfile

from .output_quota import Reservation, UNIT, reserve


def require(condition, message):
    if not condition:
        raise RuntimeError(message)


def verify(root):
    from .output_ledger import _header_id, _build_environment, Installation

    approved = root / "approved"
    approved.mkdir(mode=0o700)
    ledger = root / "biolab-quota-v1.blq"
    target = root / "target"
    # Fixar o objeto existente antes de compilar as duas instalações.
    def provision(path):
        subprocess.run(
            ["cargo", "run", "--quiet", "--offline", "--locked", "--bin", "biolab-core",
             "--", "init-quota-ledger", path],
            env=dict(os.environ, CARGO_TARGET_DIR=str(target)), check=True, timeout=300,
        )

    provision(ledger)
    original = root / "held-ledger"
    env = dict(os.environ, CARGO_TARGET_DIR=str(target),
               **_build_environment(Installation(ledger, approved)))

    def build_queue(extra: list[str]) -> dict[str, Path]:
        build = subprocess.run(
            ["cargo", "test", "--offline", "--locked", "--release", "--lib", "--test",
             "queue", "--no-run", "--message-format=json", *extra],
            env=env, stdout=subprocess.PIPE, timeout=600, check=True,
        )
        binaries = {}
        for line in build.stdout.splitlines():
            item = json.loads(line)
            if item.get("executable"):
                binaries[item["target"]["name"]] = Path(item["executable"])

        return binaries

    # A compilação integral de produção tem de recusar o perfil de ensaio.
    strict = build_queue([])
    before = ledger.read_bytes()
    result = subprocess.run(
        [strict["queue"], "--ignored", "--exact", "abrupt_queue_child"],
        env=dict(env, BIOLAB_QUEUE_ABRUPT_TEST_CHILD="strict-denied"),
        cwd=approved, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, timeout=45,
    )
    require(result.returncode == 37 and before == ledger.read_bytes()
            and not any(approved.iterdir()), "Perfil sintético em produção")
    print("PASS recusa do perfil sintético pela biblioteca nativa de produção")
    fixture = ["--config", "profile.release.package.biolab-native-quota.debug-assertions=true"]
    # Fixar uma unidade de dívida numa instalação descartável parada e depois
    # simular a reposição dos bytes anteriores mantendo a identidade do ficheiro.
    ledger.write_bytes(before[:-640] + b"\xa5" + before[-639:])
    env.update(_build_environment(Installation(ledger, approved)))
    require(env["BIOLAB_QUOTA_MINIMUM"] == "1", "Dívida inicial não fixada")
    pinned = build_queue(fixture)
    ledger.write_bytes(before)
    result = subprocess.run(
        [pinned["queue"], "--ignored", "--exact", "abrupt_queue_child"],
        env=dict(env, BIOLAB_QUEUE_ABRUPT_TEST_CHILD="strict-denied", BIOLAB_QUOTA_MINIMUM="0"),
        cwd=approved, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, timeout=45,
    )
    require(result.returncode == 37 and before == ledger.read_bytes()
            and not any(approved.iterdir()), "Recuo de dívida aceite")
    print("PASS recusa da reposição do saldo abaixo do mínimo compilado")
    env.update(_build_environment(Installation(ledger, approved)))
    binaries = build_queue(fixture)

    forbidden = approved / ledger.name
    result = subprocess.run(
        [binaries["biolab-core"], "init-quota-ledger", forbidden],
        stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=20,
    )
    require(result.returncode == 1 and not forbidden.exists(), "Inicialização operacional")

    first, second = approved / "first", approved / "second"
    for folder in (first, second):
        folder.mkdir(mode=0o700)
        shutil.copy2(binaries["queue"], folder)
    provision(first / ledger.name)

    def attempt(folder, name, mode, accepted, parent=None):
        cwd = (parent or folder) / name
        cwd.mkdir(mode=0o700)
        # Uma variável em execução não pode escolher outro registo.
        result = subprocess.run(
            [folder / binaries["queue"].name, "--ignored", "--exact", "abrupt_queue_child"],
            env=dict(env, BIOLAB_QUEUE_ABRUPT_TEST_CHILD=mode,
                     BIOLAB_QUOTA_ROOT_PATH=str(cwd),
                     BIOLAB_QUOTA_ROOT_ID=_header_id(cwd.stat()),
                     BIOLAB_QUOTA_LEDGER_PATH=str(first / ledger.name)),
            cwd=cwd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, timeout=45,
        )
        require(result.returncode == (37 if accepted else 101),
                f"{name}: {result.returncode} {result.stdout[-1024:]!r}")
        if not accepted:
            require(not any(cwd.iterdir()), "Escrita após recusa")
        require(not (folder / ".biolab-state-v1").exists(), "Saldo portátil")

    ledger.rename(original)
    attempt(second, "missing-strict", "strict-denied", True)
    attempt(second, "missing", "1", False)
    require(not ledger.exists(), "Criação sem provisão")
    provision(ledger)
    replacement = ledger.read_bytes()
    attempt(first, "fresh-replacement", "strict-denied", True)
    require(ledger.read_bytes() == replacement, "Débito noutro registo")
    ledger.rename(root / "replacement-ledger")
    original.rename(ledger)
    empty = ledger.read_bytes()
    require(empty.endswith(b"Z" * 640), "Formato inesperado")

    def balance(used: int) -> bytes:
        return empty[:-640] + bytes([165]) * used + b"Z" * (640 - used)

    attempt(first, "outside", "strict-denied", True, root)
    attempt(second, "outside-archive", "archive-full", True, root)
    attempt(first, "outside-work", "outside-work", True, root)
    attempt(second, "approved-other", "strict-denied", True, root)
    if os.name == "posix":
        shared = approved / "shared"
        shared.mkdir()
        shared.chmod(0o770)
        attempt(first, "shared-root", "strict-denied", True, shared)
        shared.chmod(0o700)
    saved = root / "held"
    approved.rename(saved)
    approved.mkdir(mode=0o700)
    attempt(saved / "first", "swapped", "strict-denied", True, approved)
    (approved / "swapped").rmdir()
    approved.rmdir()
    saved.rename(approved)
    require(ledger.read_bytes() == empty, "Recusa fora da raiz alterou o saldo")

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
    from .output_ledger import prepare_profile
    import sys

    def install(folder):
        output = folder / "reports"
        output.mkdir(mode=0o700)
        for module in ("workspace_output", "cli_exit", "output_quota", "output_ledger", "release_source"):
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
    require((first / ledger.name).read_bytes().endswith(balance(5)[-640:]),
            "Dívida parcial perdida no registo adicional")
    attempt(first, "extra", "scratch-debit", True)
    require(ledger.read_bytes() == balance(24), "Saldo principal não debitado")
    require((first / ledger.name).read_bytes().endswith(balance(8)[-640:]),
            "Saldo adicional não debitado")
    def package(folder, expected):
        child = """import sys
from pathlib import Path
sys.path.insert(0,sys.argv[1])
from release_source import write_release
try:
    write_release({"item-fonte.zip":bytes(65537),"item.cdx.json":b"{}","SHA256SUMS":b"test"},
                  Path(sys.argv[2]))
except OSError:
    sys.exit(41)
"""
        path = folder / "reports" / "package"
        result = subprocess.run(
            [sys.executable, "-I", "-S", "-B", "-c", child, folder, path],
            cwd=root, env=dict(env, BIOLAB_QUOTA_LEDGER_PATH=str(first / ledger.name)),
            stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=20,
        )
        require(result.returncode == expected and not result.stdout and not result.stderr,
                "Resultado inesperado na publicação do lote")
        if expected:
            require(not path.exists(), "Pasta criada sem saldo")
        else:
            require({p.name: p.read_bytes() for p in path.iterdir()} == {
                "item-fonte.zip": bytes(UNIT + 1), "item.cdx.json": b"{}", "SHA256SUMS": b"test",
            }, "Lote incompleto ou com resíduos")

    package(first, 0)
    require(ledger.read_bytes() == balance(29), "Lote sem débito integral")
    def inputs(folder, interrupt):
        child = """import os,sys
from pathlib import Path
sys.path.insert(0,sys.argv[1])
from workspace_output import temporary_inputs
with temporary_inputs({"previous": bytes(65537), "current": b"b"}) as area:
    if area.parent != Path(sys.argv[1]) / "reports":
        sys.exit(42)
    if sys.argv[2] == "True":
        os._exit(37)
"""
        root_path = folder / "reports"
        before = set(root_path.iterdir())
        result = subprocess.run(
            [sys.executable, "-I", "-S", "-B", "-c", child, folder, str(interrupt)],
            cwd=root, env=dict(env, TMPDIR=str(root), TEMP=str(root), TMP=str(root)),
            stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=20,
        )
        require(result.returncode == (37 if interrupt else 0) and not result.stdout
                and not result.stderr, "Ensaio de entradas privadas")
        after = set(root_path.iterdir())
        if interrupt:
            require(before < after and len(after - before) == 1, "Pasta da interrupção")
            area, = after - before
            require({p.name: p.read_bytes() for p in area.iterdir()} == {
                "previous": bytes(UNIT + 1), "current": b"b",
            }, "Perda das entradas após interrupção")
        else:
            require(before == after, "Resíduos após medição")

    inputs(first, True)
    require(ledger.read_bytes() == balance(33), "Perda do débito após interrupção")
    inputs(second, False)
    require(ledger.read_bytes() == balance(37), "Perda do débito após limpeza")
    full = balance(640)

    # Chegar ao limite sem editar as células, atravessando saídas reais
    # de processos distintos. As provas de fronteira com saldos preparados
    # continuam abaixo e não substituem esta medição.
    def retained(folder, name, units):
        path = folder / "reports" / name
        length = units * UNIT
        with path.open("rb", buffering=0) as source:
            before = os.fstat(source.fileno())
            charge = Reservation(length)
            require(before.st_nlink == 1 and before.st_size == length
                    and charge._physical_size(source.fileno(), before) == length,
                    "Atribuição física incompleta")
            block = bytes(UNIT)
            for _ in range(units):
                require(source.read(UNIT) == block, "Bloco anterior alterado")
            require(not source.read(1) and os.path.samestat(before, path.lstat()),
                    "Objeto retido alterado")
            charge.verify(source.fileno())
            return before

    publish(first, "capacity-a", 512 * UNIT, 0)
    require(ledger.read_bytes() == balance(549), "Primeiro produtor sem débito físico")
    attempt(second, "capacity-rust", "archive", True)
    require(ledger.read_bytes() == balance(552), "Arquivo Rust sem débito")
    publish(second, "capacity-b", 88 * UNIT, 0)
    require(ledger.read_bytes() == full, "Saldo completo não confirmado")
    items = ((first, "capacity-a", 512), (second, "capacity-b", 88))
    original_files = [retained(*item) for item in items]
    publish(first, "refused-after-restart", 1, 1)
    attempt(second, "refused-archive", "archive-full", True)
    require(ledger.read_bytes() == full, "Recusa alterou a dívida")
    for item, before in zip(items, original_files, strict=True):
        require(os.path.samestat(before, retained(*item)), "Substituição após recusa")
    print("PASS 640 débitos reais, 600 unidades físicas conferidas e recusas Rust/Python")

    # Um marcador e duas extensões. Com apenas duas livres a segunda
    # reserva tem de falhar, e a primeira é restituída ao sair.
    slot = "reservations_require_the_original_volume_directory_and_distinct_objects"
    for free in (3, 2):
        before = full[:-free] + b"Z" * free
        ledger.write_bytes(before)
        result = subprocess.run(
            [binaries["biolab_core"], slot],
            env=dict(env, TMPDIR=str(second), TEMP=str(second), TMP=str(second)), cwd=second,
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
    package(second, 41)
    require(ledger.read_bytes() == balance(637), "Lote recusado consumiu saldo")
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
