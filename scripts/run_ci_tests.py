"""Executar as suites CI existentes, sem aceitar cobertura ignorada em silêncio."""
import argparse
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import time
import traceback
import unittest

from .ci_python_baseline import REQUIRED_TESTS
from .cli_exit import exit_cli, write_complete

ROOT = Path(__file__).resolve().parents[1]
PATTERNS = {
    'unit': 'test*.py',
    'browser': 'e2e_demo_browser.py',
    'keyboard': 'e2e_keyboard.py',
    'metadata': 'e2e_metadata.py',
}
# Pisos unitários: #321 (49827266549) e regressões #323 (49827001647),
# 1025 IDs em 90 módulos, incluindo os limites da F02 e a recuperação.
# Crescimento livre; reduções ou movimentos deliberados exigem revisão.
MIN_MODULE_TESTS = {
    'unit': {
        'test_a2_compare': 5,
        'test_a2_process_limits': 10,
        'test_a2_publication': 4,
        'test_a2_resource_changes': 6,
        'test_a2_structured_inventory': 4,
        'test_a2_resources': 4,
        'test_a2_verified_members': 6,
        'test_a2_verify': 8,
        'test_a2_view': 6,
        'test_adapter_report': 11,
        'test_adapter_resources': 16,
        'test_benchmark_a2_export': 3,
        'test_benchmark_evidence': 8,
        'test_benchmark_exchange_log': 3,
        'test_benchmark_input': 3,
        'test_benchmark_queue_compare': 3,
        'test_benchmark_queue_validation': 2,
        'test_benchmark_session': 6,
        'test_benchmark_suite': 11,
        'test_benchmark_telemetry_context': 5,
        'test_benchmark_validation_paths': 5,
        'test_bounded_reader_views': 6,
        'test_browser_support': 24,
        'test_catalog_changes': 8,
        'test_catalog_local': 6,
        'test_catalog_process_limits': 6,
        'test_catalog_verify': 7,
        'test_ci_merge': 7,
        'test_ci_protection': 9,
        'test_ci_runner': 40,
        'test_ci_rust': 16,
        'test_ci_rust_versions': 5,
        'test_cli_exit': 14,
        'test_cli_input': 8,
        'test_cli_output': 11,
        'test_cpu_topology': 21,
        'test_demo_package': 9,
        'test_demo_panel': 12,
        'test_dependency_lock': 3,
        'test_docs_links': 16,
        'test_echo_outcomes': 18,
        'test_echo_probe': 28,
        'test_echo_storage': 15,
        'test_evidence_compare_once': 5,
        'test_exchange_resources': 12,
        'test_f01_artifact_smoke': 23,
        'test_f01_sandbox': 17,
        'test_exchange_log_pack': 11,
        'test_graphics_inventory': 31,
        'test_hardware_compare': 20,
        'test_hardware_inventory': 38,
        'test_hardware_summary': 28,
        'test_json_object_contract': 6,
        'test_metadata_build': 5,
        'test_metadata_html': 5,
        'test_metadata_package': 6,
        'test_metadata_report': 23,
        'test_metadata_verify': 5,
        'test_nvidia_inventory': 16,
        'test_nvidia_resources': 4,
        'test_nvidia_summary': 6,
        'test_nvidia_telemetry': 13,
        'test_package_verify': 12,
        'test_panel_contract': 6,
        'test_panel_primitives': 4,
        'test_probe_capture': 12,
        'test_process_limits': 11,
        'test_process_limits_summary': 8,
        'test_process_tree': 9,
        'test_queue_compare': 10,
        'test_queue_matching': 10,
        'test_queue_recovery': 11,
        'test_queue_summary': 11,
        'test_queue_verify': 15,
        'test_release_source': 29,
        'test_report_audit': 16,
        'test_report_audit_compare': 8,
        'test_report_audit_view': 6,
        'test_roadmap': 39,
        'test_storage_inventory': 10,
        'test_telemetry_comparison_verify': 3,
        'test_telemetry_resources': 4,
        'test_upstreams': 45,
        'test_vram_distribution': 4,
        'test_windows_cpu': 22,
        'test_workspace_dossier': 6,
        'test_workspace_notebook': 4,
        'test_workspace_notebook_batch': 4,
        'test_workspace_output': 8,
        'test_workspace_package': 6,
    },
    'browser': {'e2e_demo_browser': 16},
    'keyboard': {'e2e_keyboard': 33},
    'metadata': {'e2e_metadata': 42},
}
# Estes módulos medem prazos de processos reais. Correm no fim, um de cada vez,
# para que a carga dos restantes não altere o resultado.
EXCLUSIVE_MODULES = ('test_echo_probe', 'test_echo_storage', 'test_process_tree')
# Os módulos mais longos arrancam primeiro, para não ficarem sozinhos no fim.
LONG_MODULES = ('test_release_source', 'test_report_audit', 'test_a2_publication',
                'test_roadmap', 'test_metadata_report', 'test_benchmark_evidence',
                'test_queue_matching', 'test_cli_exit')
MAX_JOBS = 16
DEFAULT_JOBS = 8
MIN_TESTS = {name: sum(modules.values()) for name, modules in MIN_MODULE_TESTS.items()}
# Skips observados e justificados nos runners de 64 bits do CI. Uma
# nova exceção exige revisão explícita, inclusive quando muda a razão.
PLATFORM_SKIPS = {
    'linux': {
        'test_docs_links.ContainedReadTests.test_windows_junction_to_outside_is_refused':
            'junctions só existem no Windows',
        'test_hardware_inventory.HardwareInventoryTests.test_real_windows_graphics_probe':
            'real Windows CIM probe',
        'test_windows_cpu.WindowsCpuTests.test_real_windows_topology':
            'API nativa exclusiva de Windows de 64 bits',
    },
    'win32': {
        'test_cli_exit.CliExitTests.test_invalid_inventory_with_full_nonblocking_stderr':
            'pipe não bloqueante POSIX',
        'test_cli_exit.CliExitTests.test_real_process_with_full_destination':
            'destino /dev/full indisponível neste sistema',
        'test_cli_input.CliInputTests.test_real_consumers_require_eof_even_after_valid_document':
            'pipe não bloqueante POSIX',
        'test_cli_output.CliOutputTests.test_real_demo_zip_rejects_short_unbuffered_write':
            'pipe não bloqueante POSIX',
        'test_cpu_topology.CpuTopologyTests.test_real_linux_inventory_contract':
            'leitura sysfs real exclusiva de Linux',
        'test_graphics_inventory.GraphicsTests.test_amd_vram_64_bit_and_invalid':
            'A fixture sysfs requer nomes PCI POSIX',
        'test_hardware_inventory.HardwareInventoryTests.test_amd_unknown_driver_preserves_pci_but_marks_graphics_partial':
            'A fixture sysfs requer nomes PCI POSIX',
        'test_hardware_inventory.HardwareInventoryTests.test_distinct_pci_addresses_and_driver':
            'PCI address and symlink fixture requires POSIX',
        'test_hardware_inventory.HardwareInventoryTests.test_duplicate_normalised_pci_address_invalidates_inventory':
            'A fixture sysfs requer nomes PCI POSIX',
        'test_hardware_inventory.HardwareInventoryTests.test_pci_device_number_boundary':
            'A fixture sysfs requer nomes PCI POSIX',
    },
}


def validate_baseline():
    """Conferir a referência fechada antes de importar módulos de testes."""
    def invalid():
        raise ValueError('Referência de cobertura CI incoerente.')

    if (type(MIN_MODULE_TESTS) is not dict or type(MIN_TESTS) is not dict
            or type(REQUIRED_TESTS) is not dict
            or MIN_MODULE_TESTS.keys() != PATTERNS.keys()
            or MIN_TESTS.keys() != PATTERNS.keys()
            or REQUIRED_TESTS.keys() != PATTERNS.keys()
            or type(PLATFORM_SKIPS) is not dict
            or PLATFORM_SKIPS.keys() != {'linux', 'win32'}):
        invalid()
    for name in PATTERNS:
        modules = MIN_MODULE_TESTS[name]
        ids = REQUIRED_TESTS[name]
        if (type(modules) is not dict or not modules or type(ids) is not frozenset
                or any(type(module) is not str or not module.isidentifier()
                       or type(floor) is not int or floor <= 0
                       for module, floor in modules.items())
                or any(type(identifier) is not str
                       or len(identifier.split('.')) < 3
                       or not all(part.isidentifier() for part in identifier.split('.'))
                       for identifier in ids)):
            invalid()
        counts = Counter(identifier.partition('.')[0] for identifier in ids)
        if (dict(counts) != modules or type(MIN_TESTS[name]) is not int
                or MIN_TESTS[name] != len(ids)):
            invalid()
    for skips in PLATFORM_SKIPS.values():
        if (type(skips) is not dict or not skips.keys() <= REQUIRED_TESTS['unit']
                or any(type(reason) is not str or not reason.strip()
                       for reason in skips.values())):
            invalid()


def test_ids(suite):
    """Enumerar antes de unittest libertar as referências dos testes."""
    for test in suite:
        if isinstance(test, unittest.TestSuite):
            yield from test_ids(test)
        else:
            yield test.id()


class CoverageResult(unittest.TextTestResult):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.started = Counter()
        self.finished = Counter()
        self.successes = Counter()
        self.active = None
        self.sequence_ok = True

    def startTest(self, test):
        super().startTest(test)
        identifier = test.id()
        if self.active is not None:
            self.sequence_ok = False
        self.active = identifier
        self.started[identifier] += 1

    def stopTest(self, test):
        super().stopTest(test)
        identifier = test.id()
        if self.active != identifier:
            self.sequence_ok = False
        self.active = None
        self.finished[identifier] += 1

    def addSuccess(self, test):
        super().addSuccess(test)
        identifier = test.id()
        if self.active != identifier:
            self.sequence_ok = False
        self.successes[identifier] += 1

    def addSkip(self, test, reason):
        super().addSkip(test, reason)
        if self.active != test.id():
            self.sequence_ok = False


class CheckedLog:
    """Conservar falhas de transporte, sem repetir escritas nem alterar testes."""

    def __init__(self, stream):
        # No processo real, TextIOWrapper pode ocultar escritas curtas
        # do stream binário. Usar UTF-8/LF e conferir os bytes efetivos;
        # manter suporte a streams textuais das chamadas de biblioteca.
        binary = getattr(stream, 'buffer', None)
        self.binary = binary is not None
        self.stream = binary if self.binary else stream
        self.failed = self.stream is None

    def write(self, text):
        if not self.failed:
            try:
                payload = text.encode('utf-8') if self.binary else text
                written = self.stream.write(payload)
                if type(written) is not int or written != len(payload):
                    self.failed = True
            except (OSError, ValueError):
                self.failed = True
        # O consumidor unittest não usa a contagem. A falha fica registada
        # para o código final, mesmo quando o próprio log já não é utilizável.
        return 0 if self.failed else len(text)

    def flush(self):
        if not self.failed:
            try:
                self.stream.flush()
            except (OSError, ValueError):
                self.failed = True


class IsolatedTest:
    """Identidade de um teste executado noutro processo."""

    def __init__(self, identifier):
        self.identifier = identifier

    def id(self):
        return self.identifier


class IsolatedResult:
    """Soma dos resultados por módulo, com os campos conferidos por run_suite."""

    def __init__(self):
        self.started = Counter()
        self.finished = Counter()
        self.successes = Counter()
        self.skipped = []
        self.expectedFailures = []
        self.testsRun = 0
        self.active = None
        self.sequence_ok = True
        self.ok = True

    def wasSuccessful(self):
        return self.ok

    def add(self, report):
        self.started.update(report['started'])
        self.finished.update(report['finished'])
        self.successes.update(report['successes'])
        self.skipped += [(IsolatedTest(name), reason) for name, reason in report['skipped']]
        self.expectedFailures += report['expected_failures']
        self.testsRun += report['run']
        self.sequence_ok = self.sequence_ok and report['sequence_ok'] is True
        self.ok = self.ok and report['ok'] is True


REPORT_FIELDS = {'started', 'finished', 'successes', 'skipped', 'expected_failures',
                 'run', 'sequence_ok', 'ok'}


def run_module(module, report):
    """Executar um só módulo neste processo e gravar as identidades observadas."""
    loader = unittest.TestLoader()
    suite = loader.discover(str(ROOT / 'tests'), pattern=f'{module}.py')
    # O processo pai não pode distinguir um log UTF-8 curto de um log completo.
    # Conferir o transporte aqui, sem perder as identidades já observadas.
    stream = CheckedLog(sys.stderr)
    result = unittest.TextTestRunner(
        stream=stream, verbosity=2, durations=3, resultclass=CoverageResult,
        warnings=None if sys.warnoptions else 'default').run(suite)
    stream.flush()
    ok = result.wasSuccessful() and not loader.errors and not stream.failed
    payload = {
        'started': list(result.started.elements()),
        'finished': list(result.finished.elements()),
        'successes': list(result.successes.elements()),
        'skipped': [(test.id(), reason) for test, reason in result.skipped],
        'expected_failures': [test.id() for test, _ in result.expectedFailures],
        'run': result.testsRun,
        'sequence_ok': result.sequence_ok and result.active is None,
        'ok': ok,
    }
    try:
        # Não confiar na contagem de caracteres de um TextIOWrapper. O pai
        # também confere os bytes JSON e nunca aceita um filho sem sucesso.
        with Path(report).open('wb', buffering=0) as output:
            write_complete(output, json.dumps(payload).encode('utf-8'))
    except (OSError, ValueError):
        print('CI: falha ao publicar relatório do módulo.', file=stream)
        stream.flush()
        return 1
    return 0 if ok else 1


def _isolated_object(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError('Chave repetida no relatório.')
        result[key] = value
    return result


def read_report(path):
    """Ler o relatório de um módulo; devolver None se a forma não for a esperada."""
    def names(value):
        return isinstance(value, list) and all(isinstance(name, str) for name in value)

    try:
        data = json.loads(path.read_text(encoding='utf-8'), object_pairs_hook=_isolated_object)
    except (OSError, ValueError, RecursionError):
        return None
    if not isinstance(data, dict) or data.keys() != REPORT_FIELDS:
        return None
    lists = ('started', 'finished', 'successes', 'expected_failures')
    if not all(names(data[field]) for field in lists):
        return None
    if not (isinstance(data['skipped'], list)
            and all(names(item) and len(item) == 2 for item in data['skipped'])):
        return None
    if type(data['run']) is not int or data['run'] < 0:
        return None
    if type(data['ok']) is not bool or type(data['sequence_ok']) is not bool:
        return None
    return data


def run_isolated(suite, jobs, stream):
    """Um processo por módulo; falhas de transporte não apagam resultados dos restantes."""
    expected_by_module = {}
    for identifier in test_ids(suite):
        module = identifier.partition('.')[0]
        expected_by_module.setdefault(module, Counter())[identifier] += 1
    modules = sorted(expected_by_module, key=lambda name: (name not in LONG_MODULES, name))
    # O protocolo dos ficheiros de log é UTF-8 em ambos os sistemas.
    options = ['-X', 'utf8']
    options += ['-B'] if sys.dont_write_bytecode else []
    options += [f'-W{option}' for option in sys.warnoptions]
    child_env = dict(os.environ, PYTHONIOENCODING='utf-8')
    total = IsolatedResult()
    times = {}

    try:
        with tempfile.TemporaryDirectory(prefix='bl-ci-') as folder:
            def run(module):
                report, log = Path(folder, module + '.json'), Path(folder, module + '.log')
                started_at = time.monotonic()
                errors = []
                code = 1
                # Um ficheiro, e não um pipe: um descendente que sobreviva ao
                # módulo não pode manter a leitura do registo à espera.
                try:
                    with log.open('wb') as output:
                        code = subprocess.run(
                            [sys.executable, *options, '-m', 'scripts.run_ci_tests', 'unit',
                             '--module', module, '--report', str(report)],
                            cwd=ROOT, stdin=subprocess.DEVNULL, stdout=output,
                            stderr=subprocess.STDOUT, env=child_env).returncode
                except OSError as error:
                    errors.append(f'módulo não executado ({type(error).__name__}): {module}')
                times[module] = time.monotonic() - started_at
                data = read_report(report)
                if data is None:
                    errors.append(f'módulo sem relatório válido: {module}')
                try:
                    text = log.read_text(encoding='utf-8')
                except (OSError, UnicodeError):
                    text = ''
                    errors.append(f'falha de leitura ou codificação do log: {module}')
                return module, code, data, text, errors

            def collect(results):
                for module, code, data, log, errors in results:
                    stream.write(f'CI: módulo {module}\n{log}')
                    # Um relatório válido conserva os resultados mesmo se o log falhar.
                    if data is not None:
                        total.add(data)
                        expected = expected_by_module[module]
                        if (Counter(data['started']) != expected or Counter(data['finished']) != expected
                                or data['run'] != sum(expected.values())):
                            errors.append(f'identidades ou contagens do módulo diferem da descoberta: {module}')
                        terminal = Counter(data['successes']) + Counter(name for name, _ in data['skipped'])
                        if data['ok'] and terminal != expected:
                            errors.append(f'resultados terminais do módulo diferem da descoberta: {module}')
                    if code != 0:
                        errors.append(f'módulo terminou sem sucesso ({code}): {module}')
                    for error in errors:
                        print(f'CI: {error}', file=stream)
                    total.ok = total.ok and code == 0 and not errors

            with ThreadPoolExecutor(jobs) as pool:
                collect(pool.map(run, [name for name in modules if name not in EXCLUSIVE_MODULES]))
            collect(map(run, [name for name in modules if name in EXCLUSIVE_MODULES]))
    except OSError:
        # Inclui criação/remoção da área de relatórios; não repetir a operação.
        total.ok = False
        print('CI: falha na área temporária dos módulos.', file=stream)
    for module in sorted(times, key=times.get, reverse=True)[:10]:
        print(f'CI: {times[module]:.1f} s em {module}', file=stream)
    return total


def finish(code, *, stream, summary, suite_name, discovered, registered,
           skipped, unexpected, expected_failures, started_at):
    """Só publicar contagens e tempo; nunca caminhos ou conteúdo de fixtures."""
    stream.flush()
    if stream.failed:
        code = 1
    if summary is not None:
        try:
            # Append binário sem buffer: confirmar bytes e não repetir a escrita
            # curta durante o encerramento de um buffer textual/binário.
            with summary.open('ab', buffering=0) as output:
                payload = (f'### CI Python — {suite_name}\n\n'
                             '| Estado | Descobertos | Registados | Skips | '
                             'Skips não autorizados | Falhas esperadas | Tempo |\n'
                             '| --- | ---: | ---: | ---: | ---: | ---: | ---: |\n'
                             f'| {"PASS" if code == 0 else "FAIL"} | {discovered} | '
                             f'{registered} | {skipped} | {unexpected} | '
                             f'{expected_failures} | {time.monotonic() - started_at:.3f} s |\n\n')
                write_complete(output, payload.encode('utf-8'))
        except (OSError, ValueError):
            print('CI: falha ao publicar resumo.', file=stream)
            stream.flush()
            return 1
    return code


def run_suite(suite, *, allowed_skips, stream, minimum=1, summary=None,
              suite_name='unit', module_minimums=None, required_ids=None,
              discovery_errors=(), jobs=1):
    """Preservar falhas de unittest e conferir identidade e cobertura."""
    started_at = time.monotonic()
    stream = CheckedLog(stream)
    discovered = suite.countTestCases()
    expected = Counter(test_ids(suite))

    def done(code, result=None, unexpected=0):
        return finish(code, stream=stream, summary=summary, suite_name=suite_name,
                      discovered=discovered,
                      registered=0 if result is None else result.testsRun,
                      skipped=0 if result is None else len(result.skipped),
                      unexpected=unexpected,
                      expected_failures=0 if result is None else len(result.expectedFailures),
                      started_at=started_at)

    if stream.failed:
        return done(1)

    # unittest pode representar uma importação falhada como um teste
    # sintético; não executar a suite quando a descoberta já falhou.
    if discovery_errors:
        print(f'CI: erros de descoberta: {len(discovery_errors)}.', file=stream)
        for error in discovery_errors:
            print(error, file=stream)
    if discovered == 0:
        if discovery_errors:
            print('CI: nenhuma suite utilizável após falha de descoberta.', file=stream)
            return done(1)
        print('CI: nenhum teste descoberto.', file=stream)
        return done(5)
    if len(expected) != discovered or any(n != 1 for n in expected.values()):
        print('CI: identidades descobertas repetidas ou inconsistentes.', file=stream)
        return done(1)
    # A descoberta insuficiente nunca deve executar testes. Reunir todos
    # os défices numa passagem para evitar novas rondas de CI por diagnóstico.
    coverage_ok = not discovery_errors
    if discovered < minimum:
        print(f'CI: cobertura abaixo do piso ({minimum}).', file=stream)
        coverage_ok = False
    if module_minimums is not None:
        counts = Counter(identifier.partition('.')[0] for identifier in expected)
        for module, floor in sorted(module_minimums.items()):
            if counts[module] < floor:
                print(f'CI: módulo {module} abaixo do piso ({counts[module]}/{floor}).', file=stream)
                coverage_ok = False
    if required_ids is not None:
        # A contagem pode manter-se mesmo quando um teste é substituído.
        missing = required_ids - expected.keys()
        if missing:
            for identifier in sorted(missing):
                print(f'CI: identidade obrigatória ausente: {identifier}', file=stream)
            coverage_ok = False
    if not coverage_ok:
        return done(1)
    if required_ids is not None:
        # Crescimento continua permitido; não incorporar IDs automaticamente.
        for identifier in sorted(expected.keys() - required_ids):
            print(f'CI: identidade nova (não consta da referência): {identifier}', file=stream)
    # Uma falha de transporte já observada impede iniciar a execução.
    stream.flush()
    if stream.failed:
        return done(1)
    if jobs > 1:
        result = run_isolated(suite, jobs, stream)
    else:
        result = unittest.TextTestRunner(
            stream=stream, verbosity=2, durations=20, resultclass=CoverageResult,
            warnings=None if sys.warnoptions else 'default').run(suite)
    unexpected = [test.id() for test, reason in result.skipped
                  if test.id() not in allowed_skips or allowed_skips[test.id()] != reason]
    for identifier in unexpected:
        print(f'CI: skip não autorizado: {identifier}', file=stream)
    identities_ok = result.started == expected and result.finished == expected
    if not identities_ok:
        print('CI: identidades iniciadas/concluídas diferem da descoberta.', file=stream)
    # Uma execução elegível a PASS exige exatamente um sucesso ou skip
    # autorizado por identidade. Início/fim não provam um resultado terminal.
    terminal_ok = (result.sequence_ok and result.active is None
                   and result.successes + Counter(test.id() for test, _ in result.skipped)
                   == expected)
    if result.wasSuccessful() and not result.expectedFailures and not terminal_ok:
        print('CI: resultados terminais diferem da descoberta.', file=stream)
    print(f'CI: descobertos={discovered}; registados={result.testsRun}; '
          f'ignorados={len(result.skipped)}; skips não autorizados={len(unexpected)}; '
          f'falhas esperadas={len(result.expectedFailures)}',
          file=stream)
    failed = (not result.wasSuccessful() or unexpected or result.expectedFailures
              or result.testsRun != discovered or result.testsRun <= len(result.skipped)
              or not identities_ok or not terminal_ok)
    return done(1 if failed else 0, result, len(unexpected))


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('suite', choices=PATTERNS)
    parser.add_argument('--jobs', type=int, metavar='N',
                        help='processos em simultâneo, um por módulo (só na suite unit; '
                             f'por defeito, um por CPU até {DEFAULT_JOBS})')
    parser.add_argument('--module', help=argparse.SUPPRESS)
    parser.add_argument('--report', help=argparse.SUPPRESS)
    args = parser.parse_args(argv)
    if args.jobs is None:
        args.jobs = min(DEFAULT_JOBS, os.cpu_count() or 1) if args.suite == 'unit' else 1
    if not 1 <= args.jobs <= MAX_JOBS or (args.jobs > 1 and args.suite != 'unit'):
        parser.error(f'--jobs aceita 1 a {MAX_JOBS} e só se aplica à suite unit.')
    if (args.module is None) != (args.report is None):
        parser.error('--module e --report são de uso interno e conjunto.')
    if args.module is not None:
        if args.suite != 'unit' or not args.module.isidentifier():
            parser.error('Módulo inválido.')
        return run_module(args.module, args.report)
    if sys.platform not in PLATFORM_SKIPS:
        parser.error('O runner CI suporta apenas Windows/Linux.')
    summary = os.environ.get('GITHUB_STEP_SUMMARY')
    summary = Path(summary) if summary else None
    try:
        validate_baseline()
    except ValueError:
        started_at = time.monotonic()
        stream = CheckedLog(sys.stderr)
        print('CI: referência de cobertura incoerente; descoberta não iniciada.',
              file=stream)
        return finish(1, stream=stream, summary=summary, suite_name=args.suite,
                      discovered=0, registered=0, skipped=0, unexpected=0,
                      expected_failures=0, started_at=started_at)
    loader = unittest.TestLoader()
    try:
        suite = loader.discover(str(ROOT / 'tests'), pattern=PATTERNS[args.suite])
    except (ImportError, OSError, ValueError):
        # A descoberta também pode abortar sem devolver uma suite, por
        # exemplo quando um módulo homónimo foi importado de outro local.
        # Não executar uma descoberta parcial nem confundir com suite vazia.
        suite = unittest.TestSuite()
        discovery_errors = (*loader.errors, traceback.format_exc())
    else:
        discovery_errors = tuple(loader.errors)
    parallel = {'jobs': args.jobs} if args.jobs > 1 else {}
    allowed = PLATFORM_SKIPS[sys.platform] if args.suite == 'unit' else {}
    return run_suite(suite, allowed_skips=allowed, stream=sys.stderr,
                     minimum=MIN_TESTS[args.suite], suite_name=args.suite,
                     summary=summary,
                     module_minimums=MIN_MODULE_TESTS[args.suite],
                     required_ids=REQUIRED_TESTS[args.suite],
                     discovery_errors=discovery_errors, **parallel)


if __name__ == '__main__':
    exit_cli(main())
