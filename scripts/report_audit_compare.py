"""Comparar ou conferir distribuições declaradas de diagnósticos offline."""
import argparse
import json
from html import escape
from pathlib import Path

from . import report_audit_contract as audit
from .cli_exit import exit_cli, report_error
from .hardware_summary import reject_constant, unique_object
from .local_input import read_regular_file
from .panel_contract import count, fields, require
from .workspace_output import publish

MAX_COMPARISON = audit.MAX_AUDIT_COMPARISON
SIDES = ('previous', 'current')
NOTE = ('Comparação de distribuições declaradas; não identifica documentos, '
        'não estabelece cronologia, não relê originais nem autoriza execução.')


def metrics(previous, current):
    return {'previous': previous, 'current': current, 'delta': current - previous}


def project(previous, current):
    """Projeção de dois diagnósticos acabados de validar, sem emparelhar itens."""
    groups = [audit._counts_by_kind_validated(report) for report in (previous, current)]
    zero = dict.fromkeys(audit.STATES, 0)
    rows = []
    for kind in audit.KINDS:
        if not any(kind in group for group in groups):
            continue
        rows.append({'kind': kind, 'counts': {
            state: metrics(*(group.get(kind, zero)[state] for group in groups))
            for state in audit.STATES}})
    version = 2 if max(previous['schema_version'], current['schema_version']) >= 8 else 1
    return {'schema_version': version, 'scope': 'saved_audit_distributions',
            **dict.fromkeys(audit.FLAGS, False),
            'source_versions': {side: report['schema_version']
                                for side, report in zip(SIDES, (previous, current))},
            'requested': metrics(previous['requested'], current['requested']),
            'counts': {state: metrics(previous['counts'][state], current['counts'][state])
                       for state in audit.STATES},
            'kinds': rows}


def compare(previous, current):
    return project(audit.validate_report(previous), audit.validate_report(current))


def check_metric(value):
    fields(value, {'previous', 'current', 'delta'})
    for side in SIDES:
        count(value[side], audit.MAX_ITEMS)
    require(type(value['delta']) is int
            and value['delta'] == value['current'] - value['previous'])


def validate_comparison(data):
    """Conferir marginais, versões mínimas e conservação, não autenticidade."""
    fields(data, {'schema_version', 'scope', *audit.FLAGS, 'source_versions',
                  'requested', 'counts', 'kinds'})
    version = data['schema_version']
    require(type(version) is int and version in (1, 2))
    allowed = tuple(audit.V7_LIMITS) if version == 1 else audit.KINDS
    require(data['scope'] == 'saved_audit_distributions')
    require(all(data[flag] is False for flag in audit.FLAGS))
    fields(data['source_versions'], set(SIDES))
    check_metric(data['requested'])
    require(all(data['requested'][side] > 0 for side in SIDES))
    fields(data['counts'], set(audit.STATES))
    for value in data['counts'].values():
        check_metric(value)
    rows = data['kinds']
    require(type(rows) is list and 1 <= len(rows) <= len(allowed))
    derived = {side: dict.fromkeys(audit.STATES, 0) for side in SIDES}
    present = {side: [] for side in SIDES}
    last = -1
    for row in rows:
        fields(row, {'kind', 'counts'})
        kind = row['kind']
        require(type(kind) is str and kind in allowed)
        index = allowed.index(kind)
        require(index > last)
        last = index
        fields(row['counts'], set(audit.STATES))
        for value in row['counts'].values():
            check_metric(value)
        require(any(value[side] for value in row['counts'].values() for side in SIDES))
        for side in SIDES:
            if any(value[side] for value in row['counts'].values()):
                present[side].append(kind)
            for state in audit.STATES:
                derived[side][state] += row['counts'][state][side]
    for side in SIDES:
        source_version = data['source_versions'][side]
        require(type(source_version) is int
                and source_version == audit.version_for_kinds(present[side]))
        require(sum(derived[side].values()) == data['requested'][side])
        require(all(derived[side][state] == data['counts'][state][side]
                    for state in audit.STATES))
    require(version == (2 if max(data['source_versions'].values()) >= 8 else 1))
    return data


def decode_comparison(payload):
    require(len(payload) <= MAX_COMPARISON)
    return validate_comparison(json.loads(payload.decode('utf-8'),
                               object_pairs_hook=unique_object, parse_constant=reject_constant))


def reconcile(data, previous, current):
    """Confrontar apenas a distribuição, sem provar a identidade dos originais."""
    validate_comparison(data)
    require(data == compare(previous, current))
    return data


PROVENANCE = {
    'saved': 'Estrutura da comparação guardada conferida; fontes não relidas.',
    'fresh': 'Marginais calculadas a partir dos dois diagnósticos escolhidos nesta invocação.',
    'matched': 'Marginais correspondem aos dois diagnósticos escolhidos nesta invocação.',
}


def _render_html(data, provenance):
    def row(label, value):
        return (f'<tr><th scope="row">{escape(label)}</th>'
                f"<td>{value['previous']}</td><td>{value['current']}</td>"
                f"<td>{value['delta']:+d}</td></tr>")

    summary = row('Documentos', data['requested']) + ''.join(
        row(audit.LABELS[state], data['counts'][state]) for state in audit.STATES)
    detail = ''.join(row(item['kind'] + ' — ' + audit.LABELS[state], item['counts'][state])
                     for item in data['kinds'] for state in audit.STATES)
    columns = ('<thead><tr><th scope="col">Indicador</th><th scope="col">Primeiro</th>'
               '<th scope="col">Segundo</th><th scope="col">Diferença</th></tr></thead>')
    return f"""<!doctype html>
<html lang="pt-PT"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>BioLab Workbench — comparação de diagnósticos</title>
<style>
* {{ box-sizing: border-box; }}
body {{ max-width: 76rem; margin: auto; padding: 1rem; color: #172433;
background: #f3f5f7; font: 1rem/1.6 system-ui, sans-serif; }}
a {{ color: #154e78; }} :focus-visible {{ outline: 3px solid #154e78; outline-offset: 3px; }}
section {{ background: white; padding: 1rem; margin: 1rem 0; border: 1px solid #d5dce3; }}
.table-scroll {{ overflow-x: auto; }} table {{ border-collapse: collapse; width: 100%; min-width: 32rem; }}
caption {{ text-align: left; font-weight: 600; }} th, td {{ text-align: left; padding: .5rem;
border-bottom: 1px solid #d5dce3; overflow-wrap: anywhere; }}
td {{ font-variant-numeric: tabular-nums; }}
@media print {{ body {{ background: white; }} nav {{ display: none; }}
.table-scroll {{ overflow: visible; }} table {{ min-width: 0; }} }}
</style></head><body>
<a href="#conteudo">Saltar para o conteúdo principal</a>
<header><h1>Comparação de diagnósticos</h1>
<p>Contrato v{data['schema_version']}; fontes v{data['source_versions']['previous']} / v{data['source_versions']['current']}.</p>
<p>{escape(provenance)}</p>
<nav aria-label="Secções"><a href="#resumo">Resumo</a> · <a href="#tipos">Por tipo</a> · <a href="#limites">Limitações</a></nav></header>
<main id="conteudo" tabindex="-1">
<section id="resumo" aria-labelledby="titulo-resumo" tabindex="-1"><h2 id="titulo-resumo">Resumo</h2><p>Diferença = segundo menos primeiro.</p>
<div class="table-scroll" role="region" aria-label="Resumo de diferenças" tabindex="0">
<table><caption>Totais e estados</caption>{columns}<tbody>{summary}</tbody></table></div></section>
<section id="tipos" aria-labelledby="titulo-tipos" tabindex="-1"><h2 id="titulo-tipos">Distribuição por tipo e estado</h2>
<div class="table-scroll" role="region" aria-label="Tabela de marginais declaradas" tabindex="0">
<table><caption>Marginais declaradas</caption>{columns}<tbody>{detail}</tbody></table></div></section>
<section id="limites" aria-labelledby="titulo-limites" tabindex="-1"><h2 id="titulo-limites">Limitações</h2><p>{escape(NOTE)}</p>
<p>Autenticidade e conteúdo científico não verificados. Diferença não representa transição de documento.</p></section>
</main><footer><a href="#conteudo">Voltar ao conteúdo</a> · Relatório offline.</footer></body></html>
""".encode('utf-8')


def render(data, output_format, *, mode='saved'):
    validate_comparison(data)
    require(type(mode) is str and mode in PROVENANCE)
    if output_format == 'html':
        return _render_html(data, PROVENANCE[mode])
    if output_format == 'json':
        return (json.dumps(data, ensure_ascii=False, sort_keys=True,
                           separators=(',', ':'), allow_nan=False) + '\n').encode('utf-8')
    require(output_format == 'text')

    def line(label, value):
        return f"{label}: {value['previous']} / {value['current']} ({value['delta']:+d})"

    lines = ['BioLab Workbench — comparação de diagnósticos',
             'Primeiro / segundo (diferença); ordem escolhida pelo operador.',
             line('Documentos', data['requested'])]
    for state in audit.STATES:
        lines.append(line(audit.LABELS[state], data['counts'][state]))
    for row in data['kinds']:
        lines.append('')
        lines.append(row['kind'])
        for state in audit.STATES:
            lines.append(line('  ' + audit.LABELS[state], row['counts'][state]))
    if mode == 'matched':
        lines.extend(('', PROVENANCE[mode]))
    lines.extend(('', NOTE, 'Autenticidade e conteúdo científico não verificados.'))
    return ('\n'.join(lines) + '\n').encode('utf-8')


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest='command', required=True)
    pair = commands.add_parser('compare')
    pair.add_argument('previous', type=Path)
    pair.add_argument('current', type=Path)
    saved = commands.add_parser('verify')
    saved.add_argument('input', type=Path)
    saved.add_argument('--previous', type=Path)
    saved.add_argument('--current', type=Path)
    for command in (pair, saved):
        command.add_argument('--format', choices=('json', 'text', 'html'), default='json')
        command.add_argument('--output', type=Path, metavar='NOVO_FICHEIRO')
    args = parser.parse_args(argv)
    if args.command == 'verify' and ((args.previous is None) != (args.current is None)):
        parser.error('Selecionar --previous e --current em conjunto.')
    mode = 'saved'
    try:
        if args.command == 'compare':
            previous = audit.decode_report(read_regular_file(args.previous, audit.MAX_INPUT))
            current = audit.decode_report(read_regular_file(args.current, audit.MAX_INPUT))
            result = project(previous, current)
            mode = 'fresh'
        else:
            result = decode_comparison(read_regular_file(args.input, MAX_COMPARISON))
            if args.previous is not None:
                previous = audit.decode_report(read_regular_file(args.previous, audit.MAX_INPUT))
                current = audit.decode_report(read_regular_file(args.current, audit.MAX_INPUT))
                reconcile(result, previous, current)
                mode = 'matched'
        output = render(result, args.format, mode=mode)
    except OSError:
        return report_error('Falha de leitura.', 1)
    except (ValueError, KeyError, TypeError, RecursionError, OverflowError):
        return report_error('Diagnóstico ou comparação inválida.', 2)
    return publish(output, args.output)


if __name__ == '__main__':
    exit_cli(main())
