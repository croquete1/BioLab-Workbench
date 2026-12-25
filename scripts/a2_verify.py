"""Conferir coerência declarativa de exportações A2 próprias, sem as abrir.

Não autentica a origem nem recupera inventários, frames ou tarefas originais.
A verificação ZIP estrutural mantém-se independente deste consumidor.
"""
import argparse
import json
from pathlib import Path

if __package__:
    from . import a2_process_limits as process
    from .cli_exit import exit_cli, report_error, write_output
    from .exchange_summary import validate_summary as validate_exchange
    from .hardware_summary import reject_constant, unique_object, render_summary, validate_summary
    from .local_input import read_regular_file
    from .nvidia_summary import validate_summary as validate_nvidia_summary
    from .adapter_resources import build as compare_resources
    from .metadata_html import render_report
    from .metadata_package import INSTRUCTIONS
    from .package_format import MAX_PACKAGE_BYTES
    from .package_verify import verified_package
    from .panel_contract import require, validate_adapter, validate_manifest_pair
    from .queue_aggregate_contract import validate_queue_summary, validate_queue_comparison
else:
    import a2_process_limits as process
    from cli_exit import exit_cli, report_error, write_output
    from exchange_summary import validate_summary as validate_exchange
    from hardware_summary import reject_constant, unique_object, render_summary, validate_summary
    from local_input import read_regular_file
    from nvidia_summary import validate_summary as validate_nvidia_summary
    from adapter_resources import build as compare_resources
    from metadata_html import render_report
    from metadata_package import INSTRUCTIONS
    from package_format import MAX_PACKAGE_BYTES
    from package_verify import verified_package
    from panel_contract import require, validate_adapter, validate_manifest_pair
    from queue_aggregate_contract import validate_queue_summary, validate_queue_comparison

BASE_FIELDS = {'schema_version', 'references', 'comparison', 'inventory_summary',
               'content_verified', 'review_verified', 'compute_capabilities_verified'}
OPTIONAL = {'adapter', 'queue_summary', 'queue_comparison', 'exchange_summary', 'nvidia_summary',
            'inventory_details', 'resource_comparison', 'nvidia_free_vram', 'process_limits'}


def version_and_flags(data, flags):
    require(type(data['schema_version']) is int and data['schema_version'] == 1)
    for flag in flags:
        require(data[flag] is False)


def _require_exact(actual: dict, expected: dict) -> None:
    # A igualdade Python aceita bool == int e float == int.
    require(json.dumps(actual, sort_keys=True, allow_nan=False)
            == json.dumps(expected, sort_keys=True, allow_nan=False))


def validate_model(data):
    require(type(data) is dict)
    require(BASE_FIELDS <= data.keys() <= BASE_FIELDS | OPTIONAL)
    version_and_flags(data, ('content_verified', 'review_verified', 'compute_capabilities_verified'))
    validate_manifest_pair(data['references'], data['comparison'])
    # A projeção textual não contém o inventário bruto. Não a interpretar
    # como evidência de hardware nem alegar que foi gerada a partir dele.
    require(type(data['inventory_summary']) is str and bool(data['inventory_summary']))
    if 'inventory_details' in data:
        projection = validate_summary(data['inventory_details'])
        require(data['inventory_summary'] == render_summary(projection))
    if 'adapter' in data:
        validate_adapter(data['adapter'])
    if 'nvidia_free_vram' in data:
        require('resource_comparison' in data and type(data['nvidia_free_vram']) is dict)
    if 'resource_comparison' in data:
        require('adapter' in data and 'inventory_details' in data)
        comparison = data['resource_comparison']
        require(type(comparison) is dict)
        version = comparison.get('schema_version')
        require(type(version) is int and version in (1, 2, 3))
        require(('nvidia_free_vram' in data) == (version == 3))
        if version == 2:
            require('nvidia_summary' in data and type(data['nvidia_summary']) is dict)
        # v1 histórico também podia conter uma consulta NVIDIA separada.
        expected = compare_resources(data['adapter'], data['inventory_details'],
                                     inventory_kind='summary',
                                     nvidia=data.get('nvidia_summary') if version >= 2 else None,
                                     free_vram=data.get('nvidia_free_vram'))
        _require_exact(comparison, expected)
    if 'process_limits' in data:
        section = data['process_limits']
        require('inventory_details' in data and type(section) is dict)
        _require_exact(section, process.build(section['limits'], data.get('resource_comparison')))
    if 'exchange_summary' in data:
        validate_exchange(data['exchange_summary'])
    if 'nvidia_summary' in data:
        validate_nvidia_summary(data['nvidia_summary'])
    if 'queue_summary' in data:
        validate_queue_summary(data['queue_summary'])
    if 'queue_comparison' in data:
        require('queue_summary' in data)
        validate_queue_comparison(data['queue_comparison'])
        require(data['queue_summary'] == data['queue_comparison']['current'])


def verify_json(payload):
    """Validar a projeção disponível, não a verdade das observações."""
    try:
        require(len(payload) <= MAX_PACKAGE_BYTES)
        data = json.loads(payload.decode('utf-8'), object_pairs_hook=unique_object,
                          parse_constant=reject_constant)
        validate_model(data)
        canonical = (json.dumps(data, ensure_ascii=False, sort_keys=True,
                                separators=(',', ':'), allow_nan=False) + '\n').encode('utf-8')
        require(canonical == payload)
        return data
    except (ValueError, KeyError, TypeError, RecursionError, OverflowError) as error:
        raise ValueError('Relatório A2 inválido ou incoerente.') from error


def verified_zip_model(payload):
    """Conferir integridade e representações antes de devolver o modelo."""
    try:
        # Congelar entradas mutáveis antes de validar; a CLI já fornece bytes.
        if type(payload) is not bytes:
            view = memoryview(payload)
            require(view.nbytes <= MAX_PACKAGE_BYTES)
            payload = bytes(view)
            del view
        members = verified_package(payload, 'metadata')
        require(members.equals('LEIA-ME.txt', INSTRUCTIONS.encode('utf-8')))
        model = verify_json(members.read('relatorio.json'))
        require(members.equals('relatorio.html', render_report(model).encode('utf-8')))
        return model
    except (ValueError, KeyError, TypeError, RecursionError, OverflowError,
            OSError, RuntimeError) as error:
        raise ValueError('Relatório A2 inválido ou incoerente.') from error


def verify_zip(payload):
    """Preservar a API de conferência sem devolver dados."""
    verified_zip_model(payload)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('kind', choices=('json', 'zip'))
    parser.add_argument('input', type=Path, metavar='FICHEIRO')
    args = parser.parse_args()
    try:
        payload = read_regular_file(args.input, MAX_PACKAGE_BYTES)
        if args.kind == 'json':
            verify_json(payload)
        else:
            verify_zip(payload)
    except ValueError:
        return report_error('Relatório A2 inválido ou incoerente.', 2)
    except OSError:
        return report_error('Falha de leitura.', 1)
    return write_output(('Projeção A2 coerente com o contrato verificado; origem, '
                         'inventário bruto, conteúdo e execução não verificados.\n').encode('utf-8'))


if __name__ == '__main__':
    exit_cli(main())
