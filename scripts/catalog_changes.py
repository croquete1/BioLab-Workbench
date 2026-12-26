"""Comparar dois inventários guardados com um único catálogo declarativo."""
import argparse
import base64
from hashlib import sha256
from html import escape
import json
from pathlib import Path

from . import a2_process_limits as process, a2_resource_changes as changes
from . import adapter_catalog as catalog, adapter_resources as resources
from . import hardware_summary as hw, nvidia_summary as nv, nvidia_telemetry as nt
from .cli_exit import exit_cli, report_error
from .local_input import read_regular_file
from .workspace_output import publish


def compare(descriptors: dict, previous: dict, current: dict) -> dict:
    """Recalcular as duas matrizes com a mesma lista validada, sem aceitar resultados externos."""
    before = catalog.build(descriptors, **previous)
    after = catalog.build(descriptors, **current)
    entries = []
    for old, new in zip(before['entries'], after['entries'], strict=True):
        left, right = old['comparison'], new['comparison']
        entries.append({
            'adapter_id': new['adapter_id'], 'adapter_version': new['adapter_version'],
            'resources': changes.compare_resources(left, right),
            'process_limits': process.compare(left.get('process_limits'), right.get('process_limits')),
        })
    return {
        'schema_version': 1, 'scope': 'declared_catalog_changes',
        'descriptor_count': len(entries), 'entries': entries,
        'same_host_verified': False, 'chronology_verified': False,
        'backend_verified': False, 'device_identity_verified': False,
        **dict.fromkeys(catalog.FLAGS, False),
    }


def _amount(number: int | None, signed: bool = False) -> str:
    if number is None:
        return 'Sem dados'
    return format(number, '+,d' if signed else ',d').replace(',', ' ')


def _row(label: str, required: int | None, observed: dict, margin: dict) -> str:
    cells = [_amount(required), _amount(observed['previous']), _amount(observed['current']),
             _amount(margin['previous'], True), _amount(margin['current'], True),
             _amount(margin['delta'], True)]
    values = ''.join(f'<td>{value}</td>' for value in cells)
    return f'<tr><th scope="row">{escape(label)}</th>{values}</tr>'


def _ceilings(section: dict | None) -> dict:
    if section is None:
        return {}
    values = section['limits']['values'] or {}
    margins = section['memory_comparison']['ceiling_minus_required_bytes']
    return {key: (values[key] if type(values.get(key)) is int else None, margin)
            for key, margin in margins.items()}


def _section(entry: dict) -> str:
    title = escape(f"{entry['adapter_id']} · v{entry['adapter_version']}")
    metrics = entry['resources']
    rows = []
    for key, (label, unit) in changes.METRICS.items():
        row = metrics['values'][key]
        rows.append(_row(f'{label} ({unit})', row['required']['current'],
                         row['observed'], row['difference']))
    limits = entry['process_limits']
    before, after = _ceilings(limits['previous']), _ceilings(limits['current'])
    required = metrics['values']['ram_total']['required']['current']
    for key in sorted(before.keys() | after.keys()):
        left, right = before.get(key, (None, None)), after.get(key, (None, None))
        observed = changes.difference(left[0], right[0])
        margin = changes.difference(left[1], right[1])
        rows.append(_row(process.METRICS[key], required, observed, margin))
    details = changes.render_changes(metrics) + process.render_changes(entry['process_limits'])
    text = escape('\n'.join(details))
    return f"""<section><h2>{title}</h2>
<div role="region" aria-label="Tabela de {title}" tabindex="0">
<table><caption>Valores observados e diferenças face ao pedido</caption>
<thead><tr><th scope="col">Recurso</th><th scope="col">Pedido</th>
<th scope="col">Anterior</th><th scope="col">Atual</th>
<th scope="col">Margem anterior</th><th scope="col">Margem atual</th>
<th scope="col">Variação da margem</th></tr></thead><tbody>{''.join(rows)}</tbody></table>
</div><details><summary>Limites do processo, VRAM e detalhes das leituras</summary>
<pre>{text}</pre></details></section>"""


_STYLE = """body{font:1rem/1.5 system-ui;color:#142e40;background:#eff4f6;margin:0}
main{max-width:76rem;margin:auto;padding:clamp(.65rem,3vw,2rem)}
section{background:white;border:1px solid #c7d7de;border-radius:1rem;padding:1rem;margin:1.3rem 0}
h1,h2{line-height:1.2;margin:.5rem 0;overflow-wrap:anywhere}h2{font-size:1.25rem}
div{overflow:auto}table{width:100%;border-collapse:collapse;font-variant-numeric:tabular-nums}
td,th{padding:.55rem;border-bottom:1px solid #cedde4;text-align:right}
td{white-space:nowrap}th:first-child,caption{text-align:left}
caption{padding:.7rem 0}thead{background:#12384b;color:white}tbody tr:nth-child(even){background:#f2f7fa}
td:last-child{font-weight:bold}summary{cursor:pointer;color:#075c56;font-weight:600;padding:.8rem 0}
pre{white-space:pre-wrap;overflow-wrap:anywhere;font-size:.95rem}
:focus-visible{outline:3px solid #ad4700;outline-offset:-3px}strong{color:#075c56}"""


def render_html(report: dict, *, synthetic: bool = False) -> str:
    pin = base64.b64encode(sha256(_STYLE.encode()).digest()).decode('ascii')
    label = 'Exemplo sintético' if synthetic else 'Observações declaradas'
    sections = ''.join(_section(entry) for entry in report['entries'])
    return f"""<!doctype html>
<html lang="pt-PT"><head><meta charset="utf-8">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; style-src 'sha256-{pin}'; base-uri 'none'; form-action 'none'">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>BioLab · Variações do catálogo</title><style>{_STYLE}</style></head>
<body><main><strong>BioLab · {label}</strong><h1>Variações do catálogo</h1>
<p>{report['descriptor_count']} descritores comparados individualmente com duas leituras.
A margem é o valor observado menos o pedido. A variação é a margem atual menos a anterior.
Uma margem negativa indica que o pedido excede o valor observado.
Sem dados indica a ausência de comparação numérica. Os detalhes distinguem ausência de teto e de leitura.</p>
<p>Os limites do processo podem ser inferiores aos valores do sistema.
A ordem foi indicada pelo operador. A identidade da máquina e a cronologia não foram confirmadas.
Sem classificação, reserva ou autorização de execução.</p>{sections}</main></body></html>
"""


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
    parser.add_argument('--format', choices=('json', 'html'), required=True)
    parser.add_argument('--synthetic', action='store_true', help='identificar exemplo fictício no HTML')
    parser.add_argument('--output', type=Path, metavar='NOVO_FICHEIRO')
    args = parser.parse_args(argv)
    if args.synthetic and args.format != 'html':
        parser.error('--synthetic exige HTML')
    try:
        descriptors = catalog.decode_catalog(read_regular_file(args.catalog, catalog.MAX_CATALOG))
        report = compare(descriptors, _snapshot(args, 'previous'), _snapshot(args, 'current'))
        text = (render_html(report, synthetic=args.synthetic) if args.format == 'html' else
                json.dumps(report, ensure_ascii=False, allow_nan=False, sort_keys=True,
                           separators=(',', ':')) + '\n')
    except OSError:
        return report_error('Falha de leitura de documentos.', 1)
    except (ValueError, KeyError, TypeError, RecursionError, OverflowError):
        return report_error('Catálogo ou observação inválida.', 2)
    return publish(text.encode('utf-8'), args.output)


if __name__ == '__main__':
    exit_cli(main())
