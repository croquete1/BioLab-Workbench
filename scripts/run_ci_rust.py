"""Executar Cargo test no CI e conferir cobertura dos alvos Rust observados."""
import argparse
import re
import subprocess
import sys

# CI #288, 49779560672: três toolchains, Linux e Windows.
MIN_PASSED = {
    'src/lib.rs': 70, 'src/main.rs': 14, 'tests/adapter_cli.rs': 5,
    'tests/canonical_properties.rs': 7, 'tests/comparison_cli.rs': 11,
    'tests/evidence_cli.rs': 5, 'tests/exchange_log_cli.rs': 6,
    'tests/manifest_cli.rs': 11, 'tests/metadata_baseline.rs': 1,
    'tests/queue.rs': 34, 'tests/queue_cli.rs': 4, 'tests/workspace.rs': 28,
    'doc:biolab_core': 0,
}
WINDOWS_FLOORS = {'tests/queue.rs': 33, 'tests/workspace.rs': 26}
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
        'relative_queue_child': 'executado em subprocesso pelo teste de mudança de cwd',
    },
}
TARGET = re.compile(r'Running (?:unittests )?((?:src|tests)[/\\][^ ]+\.rs) \(.+\)')
DOC = re.compile(r'Doc-tests (\w+)')
RUNNING = re.compile(r'running (\d+) tests?')
IGNORE = re.compile(r'test (.+?) \.\.\. ignored(?:, (.*))?')
RESULT = re.compile(r'test result: (ok|FAILED)\. (\d+) passed; (\d+) failed; '
                    r'(\d+) ignored; (\d+) measured; (\d+) filtered out; finished in [\d.]+s')


def verify_output(output, platform):
    """Validar relatórios libtest de um único Cargo test, num pipe comum."""
    if platform not in ('linux', 'win32'):
        raise ValueError('Plataforma Rust CI não suportada.')
    floors = MIN_PASSED | (WINDOWS_FLOORS if platform == 'win32' else {})
    totals = {}
    target = None
    discovered = None
    skips = {}
    children = []
    child_starts = 0
    for raw in output.splitlines():
        line = raw.strip()
        match = TARGET.fullmatch(line)
        doc = DOC.fullmatch(line)
        if match or doc:
            if target is not None:
                raise ValueError('Alvo Rust anterior sem resultado final.')
            target = match[1].replace('\\', '/') if match else 'doc:' + doc[1]
            if target in totals:
                raise ValueError('Alvo Rust repetido.')
            discovered, skips, children, child_starts = None, {}, [], 0
            continue
        match = RUNNING.fullmatch(line)
        if match:
            if target is None:
                raise ValueError('Descoberta Rust sem alvo.')
            if discovered is None:
                discovered = int(match[1])
            elif target == 'tests/queue.rs' and int(match[1]) == 1:
                # Fixtures da fila iniciam o próprio binário com filtro exato.
                # Uma termina por exit sem resultado; outra devolve resultado.
                child_starts += 1
            else:
                raise ValueError('Descoberta Rust repetida ou inesperada.')
            continue
        match = IGNORE.fullmatch(line)
        if match:
            if target is None or match[1] in skips:
                raise ValueError('Teste Rust ignorado sem alvo ou repetido.')
            skips[match[1]] = match[2]
            continue
        match = RESULT.fullmatch(line)
        if not match:
            if line.startswith('test result:'):
                raise ValueError('Resultado Rust não reconhecido.')
            continue
        if target is None or discovered is None:
            raise ValueError('Resultado Rust sem descoberta.')
        passed, failed, ignored, measured, filtered = map(int, match.groups()[1:])
        if match[1] != 'ok' or failed or measured:
            raise ValueError('Resultado Rust não aprovado.')
        if filtered:
            if (target != 'tests/queue.rs' or passed != 1 or ignored
                    or filtered != discovered - 1):
                raise ValueError('Filtro Rust não autorizado.')
            children.append(filtered)
            continue
        if passed + ignored != discovered or ignored != len(skips):
            raise ValueError('Contagens Rust incoerentes.')
        if skips != IGNORED.get(target, {}):
            raise ValueError(f'Testes ignorados diferentes da revisão: {target}.')
        if target == 'tests/queue.rs' and (child_starts != 2 or len(children) != 1):
            raise ValueError('Provas de subprocessos da fila incompletas.')
        if passed < floors.get(target, 1):
            raise ValueError(f'Cobertura Rust abaixo do piso: {target}.')
        totals[target] = (passed, ignored)
        target = None
    if target is not None or not floors.keys() <= totals.keys():
        raise ValueError('Alvos Rust ausentes ou incompletos.')
    return totals


def run_cargo(toolchain=None, *, platform=None, stream=None):
    platform = sys.platform if platform is None else platform
    stream = sys.stdout if stream is None else stream
    if platform not in ('linux', 'win32'):
        print('CI Rust: plataforma não suportada.', file=stream)
        return 1
    command = ['cargo'] + (['+' + toolchain] if toolchain is not None else [])
    command += ['test', '--locked', '--offline', '--color', 'never']
    try:
        result = subprocess.run(command, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                                encoding='utf-8', errors='replace', check=False)
    except OSError:
        print('CI Rust: não foi possível executar Cargo.', file=stream)
        return 1
    # Um único pipe conserva a ordem dos relatórios. Publicar também em falha.
    stream.write(result.stdout)
    stream.flush()
    if result.returncode:
        return 1
    try:
        totals = verify_output(result.stdout, platform)
    except ValueError as error:
        print(f'CI Rust: {error}', file=stream)
        return 1
    print(f'CI Rust: alvos={len(totals)}; aprovados={sum(x[0] for x in totals.values())}; '
          f'ignorados={sum(x[1] for x in totals.values())}', file=stream)
    return 0


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--toolchain')
    args = parser.parse_args(argv)
    if args.toolchain is not None and not re.fullmatch(r'\d+\.\d+\.\d+', args.toolchain):
        parser.error('Versão de toolchain inválida.')
    return run_cargo(args.toolchain)


if __name__ == '__main__':
    sys.exit(main())
