"""Executar as suites CI existentes, sem aceitar cobertura ignorada em silêncio."""
import argparse
from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
PATTERNS = {
    'unit': 'test*.py',
    'browser': 'e2e_demo_browser.py',
    'keyboard': 'e2e_keyboard.py',
    'metadata': 'e2e_metadata.py',
}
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


def run_suite(suite, *, allowed_skips, stream):
    """Preservar falhas de unittest e conferir a execução da suite descoberta."""
    discovered = suite.countTestCases()
    if discovered == 0:
        print('CI: nenhum teste descoberto.', file=stream)
        return 5
    result = unittest.TextTestRunner(
        stream=stream, verbosity=2, durations=20,
        warnings=None if sys.warnoptions else 'default').run(suite)
    unexpected = [test.id() for test, reason in result.skipped
                  if allowed_skips.get(test.id()) != reason]
    for identifier in unexpected:
        print(f'CI: skip não autorizado: {identifier}', file=stream)
    print(f'CI: descobertos={discovered}; registados={result.testsRun}; '
          f'ignorados={len(result.skipped)}; skips não autorizados={len(unexpected)}; '
          f'falhas esperadas={len(result.expectedFailures)}',
          file=stream)
    if (not result.wasSuccessful() or unexpected or result.expectedFailures
            or result.testsRun != discovered
            or result.testsRun <= len(result.skipped)):
        return 1
    return 0


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('suite', choices=PATTERNS)
    args = parser.parse_args(argv)
    if sys.platform not in PLATFORM_SKIPS:
        parser.error('O runner CI suporta apenas Windows/Linux.')
    suite = unittest.TestLoader().discover(str(ROOT / 'tests'),
                                          pattern=PATTERNS[args.suite])
    allowed = PLATFORM_SKIPS[sys.platform] if args.suite == 'unit' else {}
    return run_suite(suite, allowed_skips=allowed, stream=sys.stderr)


if __name__ == '__main__':
    sys.exit(main())
