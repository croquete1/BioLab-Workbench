"""Apresentar um diagnóstico de conferência guardado, sem reler os originais."""
import argparse
from html import escape
import json
from pathlib import Path

from . import report_audit
from .cli_exit import exit_cli, report_error, write_output
from .hardware_summary import reject_constant, unique_object
from .local_input import read_regular_file
from .panel_contract import count, fields, require

MAX_INPUT = 16_384
FLAGS = ('authenticity_verified', 'scientific_content_verified',
         'device_identity_verified', 'chronology_verified', 'execution_authorized')
KINDS = tuple(report_audit.LIMITS)
STATES = report_audit.STATES
LABELS = report_audit.LABELS
KIND_LABELS = {
    'a1-zip': 'Pacote A1 (ZIP)',
    'a2-json': 'Relatório A2 (JSON)',
    'a2-zip': 'Relatório A2 (ZIP)',
    'queue-summary': 'Resumo da fila',
    'queue-comparison': 'Comparação de filas',
    'inventory-summary': 'Resumo de inventário',
    'nvidia-summary': 'Resumo NVIDIA',
    'benchmark': 'Suite de benchmarks',
    'benchmark-evidence': 'Sessão de benchmark',
}
NOTE = ('Diagnóstico guardado fornecido pelo operador. A estrutura foi conferida, '
        'mas os documentos originais não foram relidos. Não comprova a realização '
        'da conferência declarada, a identidade dos documentos, a cronologia, '
        'a autenticidade ou o conteúdo científico.')


def validate_report(data):
    """Contrato fechado; validar posições e derivar as contagens da tabela."""
    fields(data, {'schema_version', 'scope', 'requested', 'counts', 'items', *FLAGS})
    require(type(data['schema_version']) is int and data['schema_version'] == 1)
    require(data['scope'] == 'explicit_local_documents')
    for flag in FLAGS:
        require(data[flag] is False)
    count(data['requested'], report_audit.MAX_ITEMS)
    require(data['requested'] >= 1)
    counts, items = data['counts'], data['items']
    fields(counts, set(STATES))
    for value in counts.values():
        count(value, report_audit.MAX_ITEMS)
    require(type(items) is list and len(items) == data['requested'])
    derived = dict.fromkeys(STATES, 0)
    for position, row in enumerate(items, 1):
        fields(row, {'position', 'kind', 'state'})
        require(type(row['position']) is int and row['position'] == position)
        require(type(row['kind']) is str and row['kind'] in KINDS)
        require(type(row['state']) is str and row['state'] in STATES)
        derived[row['state']] += 1
    require(derived == counts)
    return data


def decode_report(payload):
    if len(payload) > MAX_INPUT:
        raise ValueError('Diagnóstico demasiado extenso.')
    data = json.loads(payload.decode('utf-8'), object_pairs_hook=unique_object,
                      parse_constant=reject_constant)
    return validate_report(data)


def counts_by_kind(data):
    groups = {kind: dict.fromkeys(STATES, 0) for kind in KINDS}
    for row in data['items']:
        groups[row['kind']][row['state']] += 1
    return {kind: counts for kind, counts in groups.items() if sum(counts.values())}


def render_html(data):
    validate_report(data)
    totals = data['counts']
    grouped = counts_by_kind(data)
    group_rows = ''.join(
        '<tr><th scope="row">' + escape(KIND_LABELS[kind]) + '</th>'
        + ''.join(f'<td>{counts[state]}</td>' for state in STATES)
        + f'<td>{sum(counts.values())}</td></tr>' for kind, counts in grouped.items()
    )
    item_rows = ''.join(
        f'<tr><th scope="row">{item["position"]}</th><td>'
        + escape(KIND_LABELS[item['kind']]) + '</td><td>'
        + escape(LABELS[item['state']]) + '</td></tr>' for item in data['items']
    )
    cards = ''.join(
        '<div><dt>' + escape(LABELS[state].capitalize()) + '</dt>'
        + f'<dd>{totals[state]}</dd></div>' for state in STATES
    )
    return f"""<!doctype html>
<html lang="pt-PT">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>BioLab Workbench — diagnóstico guardado</title>
<style>
* {{ box-sizing: border-box; }}
body {{ margin: 0; background: #f3f5f7; color: #172433; font: 1rem/1.6 system-ui, sans-serif; }}
header, main, footer {{ max-width: 76rem; margin: auto; padding: 1rem; }}
a {{ color: #154e78; }}
:focus-visible, main:focus, section:focus {{ outline: 3px solid #154e78; outline-offset: 3px; }}
nav ul {{ display: flex; flex-wrap: wrap; gap: .75rem 1.25rem; padding: 0; list-style: none; }}
section {{ background: white; border: 1px solid #d5dce3; border-radius: .5rem; padding: 1rem; margin-bottom: 1rem; }}
.notice {{ background: #fff8e9; border-left: .3rem solid #94600b; padding: 1rem; }}
dl {{ display: grid; grid-template-columns: repeat(auto-fit, minmax(min(100%, 12rem), 1fr)); gap: .75rem; }}
dl div {{ border: 1px solid #d5dce3; padding: .75rem; border-radius: .4rem; }}
dt {{ font-weight: 600; }} dd {{ margin: 0; font-size: 1.5rem; }}
table {{ border-collapse: collapse; width: 100%; }}
caption {{ text-align: left; font-weight: 600; padding-bottom: .5rem; }}
th, td {{ text-align: left; vertical-align: top; border-bottom: 1px solid #d5dce3; padding: .5rem; overflow-wrap: anywhere; }}
.table-scroll {{ overflow-x: auto; }}
.table-scroll table {{ min-width: 36rem; }}
@media (max-width: 30rem) {{ header, main, footer, section {{ padding: .75rem; }} }}
@media print {{ body {{ background: white; }} section {{ border: 0; }} nav {{ display: none; }} .table-scroll {{ overflow: visible; }} .table-scroll table {{ min-width: 0; }} }}
</style>
</head>
<body>
<a href="#conteudo">Saltar para o conteúdo principal</a>
<header>
<h1>Diagnóstico de conferência guardado</h1>
<p>BioLab Workbench · contrato v1</p>
<p class="notice">{escape(NOTE)}</p>
<nav aria-label="Secções do diagnóstico"><ul>
<li><a href="#resumo">Resumo</a></li><li><a href="#tipos">Por tipo</a></li>
<li><a href="#documentos">Documentos</a></li><li><a href="#limites">Limitações</a></li>
</ul></nav>
</header>
<main id="conteudo" tabindex="-1">
<section id="resumo" aria-labelledby="titulo-resumo" tabindex="-1">
<h2 id="titulo-resumo">Resumo declarado</h2>
<p>Documentos solicitados: {data['requested']}.</p>
<dl>{cards}</dl>
<p>Código de diagnóstico declarado pelo conteúdo: {report_audit.result_code(data)}.
Não é o código de saída observado do processo original.</p>
</section>
<section id="tipos" aria-labelledby="titulo-tipos" tabindex="-1">
<h2 id="titulo-tipos">Distribuição por tipo</h2>
<p>Contagens derivadas dos estados declarados, sem reclassificar documentos.</p>
<div class="table-scroll" role="region" aria-label="Distribuição por tipo" tabindex="0">
<table><caption>Tipos presentes no relatório guardado</caption>
<thead><tr><th scope="col">Tipo</th><th scope="col">Coerentes</th>
<th scope="col">Inválidos</th><th scope="col">Falhas de leitura</th><th scope="col">Total</th></tr></thead>
<tbody>{group_rows}</tbody></table>
</div>
</section>
<section id="documentos" aria-labelledby="titulo-documentos" tabindex="-1">
<h2 id="titulo-documentos">Resultados por posição</h2>
<p>A posição corresponde à ordem declarada no diagnóstico, não a uma identidade de ficheiro.</p>
<div class="table-scroll" role="region" aria-label="Resultados por posição" tabindex="0">
<table><caption>Estados declarados dos documentos</caption>
<thead><tr><th scope="col">Posição</th><th scope="col">Tipo</th><th scope="col">Estado</th></tr></thead>
<tbody>{item_rows}</tbody></table>
</div>
</section>
<section id="limites" aria-labelledby="titulo-limites" tabindex="-1">
<h2 id="titulo-limites">Limitações</h2>
<ul><li>Origem e autenticidade não verificadas.</li>
<li>Não relê ficheiros originais nem confirma a sua existência ou identidade.</li>
<li>Não comprova conteúdo científico, cronologia ou capacidade de cálculo.</li>
<li>Não autoriza execução nem inicia tarefas.</li></ul>
</section>
</main>
<footer><a href="#conteudo">Voltar ao conteúdo</a> · Relatório offline.</footer>
</body>
</html>
"""


def render(data, output_format):
    validate_report(data)
    if output_format == 'html':
        return render_html(data).encode('utf-8')
    if output_format == 'text':
        return (NOTE + '\n\n' + report_audit.render_text(data)).encode('utf-8')
    if output_format == 'json':
        return (json.dumps(data, ensure_ascii=False, sort_keys=True,
                           separators=(',', ':'), allow_nan=False) + '\n').encode('utf-8')
    raise ValueError('Formato não suportado.')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('input', type=Path, metavar='DIAGNÓSTICO')
    parser.add_argument('--format', choices=('html', 'text', 'json'), default='html')
    args = parser.parse_args()
    try:
        data = decode_report(read_regular_file(args.input, MAX_INPUT))
        output = render(data, args.format)
    except (ValueError, KeyError, TypeError, RecursionError, OverflowError):
        return report_error('Diagnóstico guardado inválido ou incoerente.', 2)
    except OSError:
        return report_error('Falha de leitura.', 1)
    # O sucesso desta apresentação não reinterpreta o estado do lote original.
    return write_output(output)


if __name__ == '__main__':
    exit_cli(main())
