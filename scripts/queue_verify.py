"""Conferir resumos ou comparações JSON de filas guardadas; sem executar tarefas."""
import argparse
import json
from pathlib import Path

if __package__:
    from .a2_verify import validate_queue_summary, validate_queue_comparison
    from .cli_exit import exit_cli, report_error, write_output
    from .hardware_summary import unique_object, reject_constant
    from .local_input import read_regular_file
    from .queue_aggregate_contract import validate_attempt_consistency
else:
    from a2_verify import validate_queue_summary, validate_queue_comparison
    from cli_exit import exit_cli, report_error, write_output
    from hardware_summary import unique_object, reject_constant
    from local_input import read_regular_file
    from queue_aggregate_contract import validate_attempt_consistency

MAX_INPUT = 65_536


def verify(payload, kind):
    """Aceitar só os contratos agregados existentes, não snapshots brutos."""
    try:
        if len(payload) > MAX_INPUT:
            raise ValueError('Agregado demasiado extenso.')
        data = json.loads(payload.decode('utf-8'), object_pairs_hook=unique_object,
                          parse_constant=reject_constant)
        if kind == 'summary':
            validate_queue_summary(data)
        elif kind == 'comparison':
            validate_queue_comparison(data)
            validate_attempt_consistency(data)
        else:
            raise ValueError('Tipo de agregado não suportado.')
        return data
    except (ValueError, KeyError, TypeError, RecursionError, OverflowError) as error:
        raise ValueError('Agregados de fila inválidos ou incoerentes.') from error


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('kind', choices=('summary', 'comparison'))
    parser.add_argument('input', type=Path)
    args = parser.parse_args()
    try:
        verify(read_regular_file(args.input, MAX_INPUT), args.kind)
    except ValueError:
        return report_error('Agregados de fila inválidos ou incoerentes.', 2)
    except OSError:
        return report_error('Falha de leitura.', 1)
    return write_output(('Agregados coerentes com as condições verificadas; '
                         'snapshots, identidade, cronologia e execução não verificados.\n').encode('utf-8'))


if __name__ == '__main__':
    exit_cli(main())
