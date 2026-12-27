"""Comparar dois inventários guardados com um único catálogo declarativo."""
import argparse
from pathlib import Path

from . import a2_process_limits as process
from . import adapter_catalog as catalog, adapter_resources as resources
from . import hardware_summary as hw, nvidia_summary as nv, nvidia_telemetry as nt
from .catalog_html import render_html
from .catalog_model import compare, encode
from .cli_exit import exit_cli, report_error
from .local_input import read_regular_file
from .workspace_output import publish


def _snapshot(args: argparse.Namespace, side: str) -> dict:
    inventory = read_regular_file(getattr(args, side), hw.MAX_INPUT)
    nvidia = getattr(args, side + '_nvidia')
    telemetry = getattr(args, side + '_telemetry')
    return {
        'inventory': resources.decode(inventory, hw.MAX_INPUT),
        'inventory_kind': getattr(args, side + '_kind'),
        'nvidia': nv.decode_projection(read_regular_file(nvidia, nv.NVIDIA_MAX_INPUT))
        if nvidia is not None else None,
        'free_vram': nt.decode_free_vram(read_regular_file(telemetry, nt.MAX_OUTPUT))
        if telemetry is not None else None,
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument('--catalog', required=True, type=Path)
    for side in ('previous', 'current'):
        parser.add_argument('--' + side, required=True, type=Path)
        parser.add_argument('--' + side + '-kind', required=True, choices=process.INVENTORY_KINDS)
        parser.add_argument('--' + side + '-nvidia', type=Path)
        parser.add_argument('--' + side + '-telemetry', type=Path)
    parser.add_argument('--format', choices=('json', 'html', 'zip'), required=True)
    parser.add_argument('--synthetic', action='store_true', help='identificar exemplo fictício no HTML ou ZIP')
    parser.add_argument('--output', type=Path, metavar='NOVO_FICHEIRO')
    args = parser.parse_args(argv)
    if args.synthetic and args.format == 'json':
        parser.error('--synthetic exige HTML ou ZIP')
    try:
        descriptors = catalog.decode_catalog(read_regular_file(args.catalog, catalog.MAX_CATALOG))
        previous, current = _snapshot(args, 'previous'), _snapshot(args, 'current')
        if args.format == 'zip':
            from .catalog_verify import build
            output = build(descriptors, previous, current, synthetic=args.synthetic)
        else:
            report = compare(descriptors, previous, current)
            output = (render_html(report, synthetic=args.synthetic).encode('utf-8')
                      if args.format == 'html' else encode(report))
    except OSError:
        return report_error('Falha de leitura de documentos.', 1)
    except (ValueError, KeyError, TypeError, RecursionError, OverflowError):
        return report_error('Entrada inválida ou comparação acima do limite.', 2)
    return publish(output, args.output)


if __name__ == '__main__':
    exit_cli(main())
