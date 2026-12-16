"""Recolher contexto local e medir uma suite fixa de software sintético.

Invocação explícita do operador; não inicia tarefas científicas, não instala
componentes, não escolhe backends e não aceita comandos externos.
"""
import argparse
import tracemalloc

from . import (benchmark_evidence, benchmark_suite, hardware_inventory,
               hardware_summary, nvidia_inventory, nvidia_summary, nvidia_telemetry)
from .cli_exit import exit_cli, report_error, write_output


def capture_observation(*, include_nvidia):
    """Reutilizar os diagnósticos existentes e conservar só as projeções."""
    if type(include_nvidia) is not bool:
        raise ValueError('Opção NVIDIA inválida.')
    inventory = hardware_summary.validate_inventory(hardware_inventory.inventory())
    nvidia = (nvidia_summary.project(nvidia_inventory.inventory())
              if include_nvidia else None)
    observation = {'inventory': inventory, 'nvidia': nvidia}
    benchmark_evidence.validate_observation(observation)
    if (observation['nvidia'] is not None) != include_nvidia:
        raise ValueError('Observação NVIDIA divergente da seleção.')
    return observation


def run_session(revision, samples, suite_id, *, include_nvidia=False, include_telemetry=False):
    """Medir uma única suite fixa entre duas observações, sem saída parcial."""
    if (type(revision) is not str or benchmark_suite.REVISION.fullmatch(revision) is None
            or type(samples) is not int or not 1 <= samples <= 31
            or type(suite_id) is not str or suite_id not in benchmark_suite.SUITES
            or type(include_nvidia) is not bool or type(include_telemetry) is not bool):
        raise ValueError('Opções de sessão inválidas.')
    if tracemalloc.is_tracing():
        raise RuntimeError('Executar sem tracemalloc ativo.')

    before = capture_observation(include_nvidia=include_nvidia)
    telemetry_before = (nvidia_telemetry.validate_report(nvidia_telemetry.capture())
                        if include_telemetry else None)
    measured = benchmark_suite.run_suite(revision, samples, suite_id)
    benchmark_suite.validate_report(measured)
    if (measured['revision_declared'] != revision or measured['samples'] != samples
            or measured['suite'] != suite_id):
        raise ValueError('Medição divergente da seleção.')
    # Preservar também o limite do formato autónomo da suite.
    benchmark_evidence.encode(measured, benchmark_suite.MAX_REPORT)
    after = capture_observation(include_nvidia=include_nvidia)
    data = {
        'schema_version': 1, 'scope': benchmark_evidence.SCOPE,
        'benchmark': measured, 'before': before, 'after': after,
        **dict.fromkeys(benchmark_evidence.FLAGS, False),
    }
    if include_telemetry:
        telemetry_after = nvidia_telemetry.validate_report(nvidia_telemetry.capture())
        data['schema_version'] = 2
        data['telemetry'] = {'before': telemetry_before, 'after': telemetry_after}
    # Envelope fechado, construído exclusivamente nesta função. Cada
    # observação e cada telemetria já passou o respetivo contrato antes
    # da operação seguinte; a presença NVIDIA foi conferida nas duas
    # fases contra a mesma seleção. O par de telemetria é fixo. Não
    # percorrer novamente os dados; a leitura externa continua integral.
    return data


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--revision', required=True,
                        help='SHA declarado do checkout (não verificado)')
    parser.add_argument('--samples', type=int, default=9, choices=range(1, 32))
    parser.add_argument('--suite', choices=benchmark_suite.SUITES,
                        default=benchmark_suite.SUITE_V2)
    parser.add_argument('--include-nvidia', action='store_true',
                        help='usar também a consulta NVIDIA de leitura existente')
    parser.add_argument('--include-telemetry', action='store_true',
                        help='observar VRAM, temperatura e potência NVIDIA antes/depois')
    args = parser.parse_args()
    try:
        session = run_session(args.revision, args.samples, args.suite,
                              include_nvidia=args.include_nvidia,
                              include_telemetry=args.include_telemetry)
        payload = benchmark_evidence.encode(session)
    except (ValueError, KeyError, TypeError, RecursionError, OverflowError, RuntimeError):
        return report_error('Sessão sintética inválida, incoerente ou divergente.', 2)
    except OSError:
        return report_error('Falha de transporte da sessão sintética.', 1)
    return write_output(payload)


if __name__ == '__main__':
    exit_cli(main())
