"""Matriz sintética fixa, com supervisor de escrita e leitor Linux separado."""
from contextlib import ExitStack
import codecs
import json
import os
from pathlib import Path
import re
import selectors
import subprocess
import sys
import time

if not __package__:
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from scripts import benchmark_suite as suite, benchmark_evidence_compare as comparison
from scripts import benchmark_inputs, output_ledger, workspace_output
from scripts import linux_confinement as policy
from scripts.cli_exit import exit_cli, report_error, write_output
from scripts.linux_confinement import require

TIMEOUT = 150
CASES = 28
READY = b"R"
GO = b"G"


def plan():
    queue = suite.comparison
    for name, _, args, *_ in suite.plan_for(suite.SUITE_V2):
        count = args[0]
        if name == "exchange":
            size = args[1]
            data = (bytes(range(256)) * ((size + 255) // 256))[:size]
            yield {"d": b"fixture", "q": data, "r": data[::-1]}
        elif name in ("queue_compare", "a2_export"):
            pair = {"previous": queue.canonical(queue.fixture(count, 0, False)),
                    "current": queue.canonical(queue.fixture(count, count // 4, True))}
            if name == "a2_export":
                pair["input"] = queue.canonical(suite.a2.envelope())
            yield pair
        elif name == "queue_pipeline":
            old, new = suite.matching.snapshots(*args)
            yield {"previous": queue.canonical(old), "current": queue.canonical(new)}
    for count in (1, 256):
        for _ in (False, True):
            yield {"previous.json": comparison.evidence.encode(comparison.fixture(count, 0)),
                   "current.json": comparison.evidence.encode(comparison.fixture(count, 2))}


def _worker(args):
    require(len(args) == 2 + CASES and suite.REVISION.fullmatch(args[1]))
    policy.bind_parent(int(args[0]))
    domain = output_ledger.configured_binding()
    require(domain is not None and len(set(args[2:])) == CASES)
    require(all(re.fullmatch(r"benchmark-[0-9a-f]{32}", item) for item in args[2:]))
    folders = tuple(domain.installation.root / item for item in args[2:])
    paths = [folder / name for folder, files in zip(folders, plan(), strict=True)
             for name in files]
    suite.environment()
    codecs.lookup("cp437")  # ZIP precisa desta tabela após fechar o acesso ao código.
    policy.confine(paths, domain.installation.ledger)
    require(os.write(1, READY) == 1 and os.read(0, 2) == GO and not os.read(0, 1))
    with benchmark_inputs.prepared(folders):
        report = suite.run_suite(args[1], 1, suite.SUITE_V2)
        for count in (1, 256):
            for distribution in (False, True):
                comparison.benchmark_case(count, distribution, 1)
    return write_output(suite.encode(report))


def _read(stream, deadline, limit):
    remaining = deadline - time.monotonic()
    require(remaining > 0)
    with selectors.DefaultSelector() as selector:
        selector.register(stream, selectors.EVENT_READ)
        require(selector.select(remaining))
    data = os.read(stream.fileno(), limit)
    require(time.monotonic() <= deadline)
    return data


def _validate(payload, revision):
    require(0 < len(payload) <= suite.MAX_REPORT)
    report = json.loads(payload.decode("utf8"), object_pairs_hook=suite.unique_object,
                        parse_constant=suite.reject_constant)
    suite.validate_report(report)
    require(report["revision_declared"] == revision and report["suite"] == suite.SUITE_V2
            and report["samples"] == 1 and report["environment"] == suite.environment()
            and suite.encode(report) == payload)
    return payload


def _run(folders, revision, confirm, errors):
    inherited = int(policy.status(os.getpid())[b"Seccomp_filters"][0])
    deadline = time.monotonic() + TIMEOUT
    command = [sys.executable, "-I", "-S", "-B", "-X", "utf8", "-W", "error",
               str(Path(__file__).resolve()), "--reader", str(os.getpid()), revision,
               *(folder.name for folder in folders)]
    with subprocess.Popen(command, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                          stderr=errors, env={}, close_fds=True,
                          cwd="/", bufsize=0) as child:
        try:
            require(_read(child.stdout, deadline, 1) == READY)
            policy.verify_child(child.pid, inherited)
            confirm()
            require(child.poll() is None)
            require(time.monotonic() < deadline and child.stdin.write(GO) == 1)
            child.stdin.close()
            result = bytearray()
            while True:
                block = _read(child.stdout, deadline, suite.MAX_REPORT + 1 - len(result))
                if not block:
                    break
                result.extend(block)
                require(len(result) <= suite.MAX_REPORT)
            require(child.wait(timeout=max(0, deadline - time.monotonic())) == 0
                    and time.monotonic() <= deadline)
        finally:
            if child.poll() is None:
                child.kill()
                child.wait(timeout=5)
    return _validate(bytes(result), revision)


def _supervise(revision, *, volatile):
    require(suite.REVISION.fullmatch(revision))
    domain = output_ledger.configured_binding()
    original = policy.volume(domain, volatile=volatile)
    require(volatile or domain.installation.physical)

    def confirm():
        require(output_ledger.configured_binding() == domain
                and policy.volume(domain, volatile=volatile) == original)

    with ExitStack() as stack:
        errors = stack.enter_context(open(os.devnull, "wb", buffering=0))
        policy.restrict_supervisor(domain.installation, errors.fileno())
        confirm()
        folders = []
        for files in plan():
            confirm()
            folders.append(stack.enter_context(workspace_output.temporary_inputs(files)))
        require(len(folders) == CASES)
        def confirm_prepared():
            confirm()
            # Cada pasta preparada requer pelo menos uma unidade. confirm
            # valida também a soma de todos os débitos próprios e o mínimo.
            domain.confirm(CASES)

        confirm_prepared()
        result = _run(folders, revision, confirm_prepared, errors)
    confirm_prepared()
    return result


def main(args):
    if sys.platform == "linux":
        try:
            policy.check_channels()
        except OSError:
            # Nem o diagnóstico pode escrever num ficheiro herdado.
            return 1
    try:
        require(sys.platform == "linux" and sys.flags.isolated and sys.flags.no_site
                and sys.flags.dont_write_bytecode)
        if args[:1] == ["--reader"]:
            return _worker(args[1:])
        require(len(args) == 1)
        payload = _supervise(args[0], volatile=False)
    except (OSError, ValueError, KeyError, TypeError, RuntimeError, subprocess.SubprocessError,
            OverflowError, MemoryError):
        return report_error("Medição confinada indisponível ou incompleta.", 1)
    return write_output(payload)


if __name__ == "__main__":
    exit_cli(main(sys.argv[1:]))
