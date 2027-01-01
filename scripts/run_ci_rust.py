"""Executar Cargo test no CI e conferir cobertura dos alvos Rust observados."""
import argparse
import json
from pathlib import Path
import os
from io import StringIO
import re
import subprocess
import sys

from . import ci_rust_baseline
from .ci_rust_baseline import required_successes
from .cli_exit import exit_cli, write_complete

# CI #288 (49779560672) e delta de #218 (49770292981), três toolchains.
# Identidades exteriores esperadas após a separação de relatórios de filhos.
MIN_PASSED = {
    'src/lib.rs': 169, 'src/main.rs': 33, 'tests/adapter_cli.rs': 7,
    'tests/canonical_properties.rs': 7, 'tests/comparison_cli.rs': 11,
    'tests/evidence_cli.rs': 5, 'tests/exchange_log_cli.rs': 12,
    'tests/manifest_cli.rs': 11, 'tests/metadata_baseline.rs': 1,
    'tests/queue.rs': 63, 'tests/queue_cli.rs': 84, 'tests/workspace.rs': 31,
    'tests/exchange_process.rs': 58, 'tests/exchange_disposable.rs': 75, 'tests/recovery.rs': 54,
    'tests/recovery_scratch.rs': 34, 'tests/recovery_tracked.rs': 57,
    'tests/scratch_limit.rs': 1,
    'doc:biolab_core': 0,
}
WINDOWS_FLOORS = {
    'src/lib.rs': 171, 'tests/queue.rs': 61, 'tests/workspace.rs': 29, 'tests/recovery_tracked.rs': 56,
}
IGNORED = {
    'tests/exchange_log_cli.rs': {
        'exchange_log_baseline_manual': 'medição manual opt-in, sem limite temporal em CI partilhado',
    },
    'tests/metadata_baseline.rs': {
        'metadata_baseline_manual': 'medição manual opt-in, sem limite temporal em CI partilhado',
    },
    'tests/queue.rs': {
        'abrupt_queue_child': 'executado em subprocesso pelo teste de saída abrupta',
        'queue_baseline_manual': 'benchmark manual opt-in, inclui I/O e sincronização do disco',
        'queue_batch_baseline_manual': 'benchmark manual opt-in, inclui sincronizações reais',
        'queue_transition_batch_baseline_manual': 'benchmark manual opt-in, inclui sincronizações reais',
        'relative_queue_child': 'executado em subprocesso pelo teste de mudança de cwd',
        'queue_kill_child': 'executado em subprocesso pelo teste de morte forçada',
    },
}
MAX_LINE_CHARS = 65_536
MAX_LOG_CHARS = 4 * 1024 * 1024


class LogLimitError(ValueError):
    """Saída Cargo acima dos limites do runner, não um relatório parcial."""


def check_log_size(size, line):
    if len(line) > MAX_LINE_CHARS or size + len(line) > MAX_LOG_CHARS:
        raise LogLimitError('Relatório Cargo acima dos limites de caracteres.')
    return size + len(line)


TARGET = re.compile(r'Running (?:unittests )?((?:src|tests)[/\\][^ ]+\.rs) \(.+\)')
DOC = re.compile(r'Doc-tests (\w+)')
RUNNING = re.compile(r'running (\d+) tests?')
SUCCESS = re.compile(r'test (.+?) \.\.\. ok')
IGNORE = re.compile(r'test (.+?) \.\.\. ignored(?:, (.*))?')
RESULT = re.compile(r'test result: (ok|FAILED)\. (\d+) passed; (\d+) failed; '
                    r'(\d+) ignored; (\d+) measured; (\d+) filtered out; finished in [\d.]+s')


def validate_baseline():
    """Conferir as referências dos dois SO antes de iniciar Cargo."""
    def invalid():
        raise ValueError('Referência de cobertura Rust incoerente.')

    common = ci_rust_baseline.COMMON
    linux = ci_rust_baseline.LINUX_ONLY
    windows = ci_rust_baseline.WINDOWS_ONLY
    if (type(MIN_PASSED) is not dict or not MIN_PASSED
            or type(WINDOWS_FLOORS) is not dict or type(IGNORED) is not dict
            or type(common) is not dict or common.keys() != MIN_PASSED.keys()
            or not WINDOWS_FLOORS.keys() <= MIN_PASSED.keys()
            or not IGNORED.keys() <= MIN_PASSED.keys()):
        invalid()
    for floors in (MIN_PASSED, WINDOWS_FLOORS):
        if any(type(floor) is not int or floor < 0 for floor in floors.values()):
            invalid()
    for table in (common, linux, windows):
        if (type(table) is not dict or not table.keys() <= common.keys()
                or any(type(names) is not frozenset
                       or any(type(name) is not str or not name.strip()
                              or any(ch.isspace() for ch in name) for name in names)
                       for names in table.values())):
            invalid()
    for target, names in common.items():
        linux_names = linux.get(target, frozenset())
        windows_names = windows.get(target, frozenset())
        if names & (linux_names | windows_names) or linux_names & windows_names:
            invalid()
        skips = IGNORED.get(target, {})
        if (type(skips) is not dict
                or any(type(name) is not str or not name.strip()
                       or any(ch.isspace() for ch in name)
                       or type(reason) is not str or not reason.strip()
                       for name, reason in skips.items())
                or skips.keys() & (names | linux_names | windows_names)):
            invalid()
    for platform in ('linux', 'win32'):
        floors = MIN_PASSED | (WINDOWS_FLOORS if platform == 'win32' else {})
        if {target: len(names) for target, names in required_successes(platform).items()} != floors:
            invalid()


def physical_lines(output):
    """Percorrer linhas LF/CRLF, sem materializar uma lista de linhas."""
    start = 0
    while start < len(output):
        end = output.find('\n', start, start + MAX_LINE_CHARS + 1)
        if end == -1:
            if len(output) - start > MAX_LINE_CHARS:
                raise LogLimitError('Relatório Cargo acima dos limites de caracteres.')
            end = len(output)
        else:
            end += 1
        raw = output[start:end]
        check_log_size(0, raw)
        body = raw.removesuffix('\r\n') if raw.endswith('\r\n') else raw.removesuffix('\n')
        if any(ch in body for ch in '\r\v\f\x1c\x1d\x1e\x85\u2028\u2029'):
            raise ValueError('Separador de linha Rust inválido.')
        yield body
        start = end


def verify_output(output, platform):
    """Validar relatórios libtest de um único Cargo test, num pipe comum."""
    if platform not in ('linux', 'win32'):
        raise ValueError('Plataforma Rust CI não suportada.')
    if type(output) is not str or len(output) > MAX_LOG_CHARS:
        raise LogLimitError('Relatório Cargo acima dos limites de caracteres.')
    validate_baseline()
    floors = MIN_PASSED | (WINDOWS_FLOORS if platform == 'win32' else {})
    required = required_successes(platform)
    totals = {}
    target = None
    discovered = None
    skips = {}
    successes = set()
    for raw in physical_lines(output):
        line = raw.strip()
        match = TARGET.fullmatch(line)
        doc = DOC.fullmatch(line)
        if match or doc:
            if target is not None:
                raise ValueError('Alvo Rust anterior sem resultado final.')
            target = match[1].replace('\\', '/') if match else 'doc:' + doc[1]
            if target in totals:
                raise ValueError('Alvo Rust repetido.')
            discovered, skips, successes = None, {}, set()
            continue
        match = RUNNING.fullmatch(line)
        if match:
            if target is None:
                raise ValueError('Descoberta Rust sem alvo.')
            if discovered is None:
                discovered = int(match[1])
            else:
                raise ValueError('Descoberta Rust repetida ou inesperada.')
            continue
        match = SUCCESS.fullmatch(line)
        if match:
            name = match[1]
            if target is None or discovered is None:
                raise ValueError('Sucesso Rust sem descoberta.')
            if name in successes or name in skips:
                raise ValueError('Resultado Rust repetido.')
            else:
                successes.add(name)
            continue
        match = IGNORE.fullmatch(line)
        if match:
            if target is None or discovered is None or match[1] in skips or match[1] in successes:
                raise ValueError('Teste Rust ignorado sem alvo ou repetido.')
            skips[match[1]] = match[2]
            continue
        match = RESULT.fullmatch(line)
        if not match:
            if line.startswith('test result:') or (line.startswith('test ') and ' ... ' in line):
                raise ValueError('Resultado Rust não reconhecido.')
            continue
        if target is None or discovered is None:
            raise ValueError('Resultado Rust sem descoberta.')
        passed, failed, ignored, measured, filtered = map(int, match.groups()[1:])
        if match[1] != 'ok' or failed or measured:
            raise ValueError('Resultado Rust não aprovado.')
        if filtered:
            raise ValueError('Filtro Rust não autorizado no relatório exterior.')
        if (passed + ignored != discovered or ignored != len(skips)
                or passed != len(successes)):
            raise ValueError('Contagens Rust incoerentes.')
        if skips != IGNORED.get(target, {}):
            raise ValueError(f'Testes ignorados diferentes da revisão: {target}.')
        if passed < floors.get(target, 1):
            raise ValueError(f'Cobertura Rust abaixo do piso: {target}.')
        missing = required.get(target, frozenset()) - successes
        if missing:
            raise ValueError(f'Identidades Rust ausentes: {target}: {", ".join(sorted(missing))}.')
        totals[target] = (passed, ignored)
        target = None
    if target is not None or not floors.keys() <= totals.keys():
        raise ValueError('Alvos Rust ausentes ou incompletos.')
    return totals


class LogWriteError(OSError):
    """Falha de publicação: não tentar voltar a escrever no mesmo destino."""


def _publish(stream, text):
    try:
        if stream is None:
            raise OSError('Saída do runner Rust indisponível.')
        # TextIOWrapper pode ocultar escritas curtas do stream binário.
        binary = getattr(stream, 'buffer', None)
        if binary is None:
            write_complete(stream, text)
        else:
            write_complete(binary, text.encode('utf-8'))
    except (OSError, ValueError) as error:
        raise LogWriteError('Falha ao publicar log Rust.') from error


def _run_logged(command, stream):
    """Publicar linhas enquanto Cargo corre, mantendo um único pipe."""
    # A janela de leitura inclui só um carácter de margem. Mesmo uma linha
    # sem LF ou um fluxo contínuo não pode crescer sem limite em memória.
    output = StringIO()
    size = 0
    with subprocess.Popen(command, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                          encoding='utf-8', errors='replace', bufsize=1) as process:
        try:
            while True:
                line = process.stdout.readline(min(MAX_LINE_CHARS, MAX_LOG_CHARS - size) + 1)
                if not line:
                    break
                size = check_log_size(size, line)
                _publish(stream, line)
                output.write(line)
            status = process.wait()
        except BaseException:
            # Não esperar indefinidamente pelo filho direto se a leitura ou
            # publicação falhar. O runner CI gere a árvore de processos.
            if process.poll() is None:
                process.kill()
            raise
    return status, output.getvalue()


def target_runner():
    # O formato de lista preserva espaços e não usa uma shell.
    script = Path(__file__).resolve().with_name('ci_rust_target.py')
    args = [sys.executable, '-I', '-S', '-B', str(script)]
    return 'target."cfg(all())".runner = ' + json.dumps(args, ensure_ascii=False)


def _failure_summary(output, platform, toolchain, status):
    """Só identificar alvos e testes conhecidos. O código de saída continua decisivo."""
    version = toolchain if toolchain in ('1.89.0', '1.90.0', '1.100.1') else 'local'
    prefix = f'CI Rust: versão={version} cargo={status}'
    required = required_successes(platform)
    target = None
    try:
        for raw in physical_lines(output):
            line = raw.strip()
            match = TARGET.fullmatch(line)
            if match:
                target = match[1].replace('\\', '/')
            elif line.startswith(('Running ', 'Doc-tests ', 'test result:')):
                target = None
            elif target in required and line.startswith('test ') and line.endswith(' ... FAILED'):
                name = line[5:-len(' ... FAILED')]
                if name in required[target]:
                    return f'{prefix} alvo={target} teste={name}'
    except ValueError:
        pass
    return f'{prefix} teste não identificado'


def run_cargo(toolchain=None, *, platform=None, stream=None):
    platform = sys.platform if platform is None else platform
    stream = sys.stdout if stream is None else stream
    try:
        if stream is None:
            return 1
        if platform not in ('linux', 'win32'):
            _publish(stream, 'CI Rust: plataforma não suportada.\n')
            return 1
        try:
            validate_baseline()
        except ValueError:
            _publish(stream, 'CI Rust: referência de cobertura incoerente; Cargo não iniciado.\n')
            return 1
        command = ['cargo'] + (['+' + toolchain] if toolchain is not None else [])
        command += ['test', '--locked', '--offline', '--color', 'never',
                    '--config', target_runner()]
        status, output = _run_logged(command, stream)
        if status:
            _publish(stream, '\n' + _failure_summary(output, platform, toolchain, status) + '\n')
            return 1
        try:
            totals = verify_output(output, platform)
        except ValueError as error:
            _publish(stream, f'CI Rust: {error}\n')
            return 1
        _publish(stream, f'CI Rust: alvos={len(totals)}; aprovados={sum(x[0] for x in totals.values())}; '
                         f'ignorados={sum(x[1] for x in totals.values())}\n')
        return 0
    except LogWriteError:
        return 1
    except LogLimitError:
        try:
            _publish(stream, 'CI Rust: relatório acima dos limites de caracteres.\n')
        except LogWriteError:
            pass
        return 1
    except OSError:
        try:
            _publish(stream, 'CI Rust: falha ao executar ou ler Cargo.\n')
        except LogWriteError:
            pass
        return 1

def _linux_ci_identity_supported():
    """A prova nativa exige identidades reais, efetivas e guardadas iguais e não nulas."""
    try:
        uid, gid = os.getresuid(), os.getresgid()
    except (AttributeError, OSError):
        return False
    return all(values[0] > 0 and values == (values[0],) * 3 for values in (uid, gid))


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--toolchain')
    args = parser.parse_args(argv)
    if args.toolchain is not None and not re.fullmatch(r'\d+\.\d+\.\d+', args.toolchain):
        parser.error('Versão de toolchain inválida.')
    if sys.platform == 'linux' and not _linux_ci_identity_supported():
        try:
            _publish(sys.stdout, 'CI Rust: ambiente incompatível; é necessário um utilizador Linux sem privilégios '
                     '(UID e GID estáveis e não nulos). Cargo não iniciado.\n')
        except LogWriteError:
            pass
        return 1
    return run_cargo(args.toolchain)


if __name__ == '__main__':
    exit_cli(main())
