"""Executar as suites CI existentes, sem aceitar cobertura ignorada em silêncio."""
import argparse
from collections import Counter
import os
from pathlib import Path
import sys
import time
import unittest

ROOT = Path(__file__).resolve().parents[1]
PATTERNS = {
    'unit': 'test*.py',
    'browser': 'e2e_demo_browser.py',
    'keyboard': 'e2e_keyboard.py',
    'metadata': 'e2e_metadata.py',
}
# Piso observado no CI #278. Reduções deliberadas exigem revisão explícita.
MIN_TESTS = {'unit': 567, 'browser': 13, 'keyboard': 29, 'metadata': 15}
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


def finish(code, *, stream, summary, suite_name, discovered, registered,
           skipped, unexpected, expected_failures, started_at):
    """Só publicar contagens e tempo; nunca caminhos ou conteúdo de fixtures."""
    if summary is not None:
        try:
            with summary.open('a', encoding='utf-8', newline='\n') as output:
                output.write(f'### CI Python — {suite_name}\n\n'
                             '| Estado | Descobertos | Registados | Skips | '
                             'Skips não autorizados | Falhas esperadas | Tempo |\n'
                             '| --- | ---: | ---: | ---: | ---: | ---: | ---: |\n'
                             f'| {"PASS" if code == 0 else "FAIL"} | {discovered} | '
                             f'{registered} | {skipped} | {unexpected} | '
                             f'{expected_failures} | {time.monotonic() - started_at:.3f} s |\n\n')
        except OSError:
            print('CI: falha ao publicar resumo.', file=stream)
            return 1
    return code


def run_suite(suite, *, allowed_skips, stream, minimum=1, summary=None,
              suite_name='unit'):
    """Preservar falhas de unittest e conferir identidade e cobertura."""
    started_at = time.monotonic()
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

    if discovered == 0:
        print('CI: nenhum teste descoberto.', file=stream)
        return done(5)
    if len(expected) != discovered or any(n != 1 for n in expected.values()):
        print('CI: identidades descobertas repetidas ou inconsistentes.', file=stream)
        return done(1)
    result = unittest.TextTestRunner(
        stream=stream, verbosity=2, durations=20, resultclass=CoverageResult,
        warnings=None if sys.warnoptions else 'default').run(suite)
    unexpected = [test.id() for test, reason in result.skipped
                  if allowed_skips.get(test.id()) != reason]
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
    if discovered < minimum:
        print(f'CI: cobertura abaixo do piso ({minimum}).', file=stream)
    print(f'CI: descobertos={discovered}; registados={result.testsRun}; '
          f'ignorados={len(result.skipped)}; skips não autorizados={len(unexpected)}; '
          f'falhas esperadas={len(result.expectedFailures)}',
          file=stream)
    failed = (not result.wasSuccessful() or unexpected or result.expectedFailures
              or result.testsRun != discovered or result.testsRun <= len(result.skipped)
              or not identities_ok or not terminal_ok or discovered < minimum)
    return done(1 if failed else 0, result, len(unexpected))


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('suite', choices=PATTERNS)
    args = parser.parse_args(argv)
    if sys.platform not in PLATFORM_SKIPS:
        parser.error('O runner CI suporta apenas Windows/Linux.')
    suite = unittest.TestLoader().discover(str(ROOT / 'tests'),
                                          pattern=PATTERNS[args.suite])
    allowed = PLATFORM_SKIPS[sys.platform] if args.suite == 'unit' else {}
    summary = os.environ.get('GITHUB_STEP_SUMMARY')
    return run_suite(suite, allowed_skips=allowed, stream=sys.stderr,
                     minimum=MIN_TESTS[args.suite], suite_name=args.suite,
                     summary=Path(summary) if summary else None)


if __name__ == '__main__':
    sys.exit(main())
