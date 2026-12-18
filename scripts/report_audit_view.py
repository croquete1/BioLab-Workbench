"""Apresentar um diagnóstico de conferência guardado, sem reler os originais."""
import argparse
from html import escape
from pathlib import Path

from .cli_exit import exit_cli, report_error
from .workspace_output import publish
from .local_input import read_regular_file
from .report_audit_contract import (MAX_INPUT, FLAGS, KINDS, STATES, LABELS,
                                    validate_report, decode_report, counts_by_kind,
                                    render_text, result_code, encode_report,
                                    _counts_by_kind_validated, _result_code_validated,
                                    _render_validated_text, _encode_validated_report, WORKSPACE_LIMITS)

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
    'references': 'Referências declaradas',
    'comparison': 'Comparação de manifestos',
    'pair': 'Descrição conjunta de manifestos',
    'adapter': 'Descritor de adaptador',
    'exchange-summary': 'Agregado de mensagens',
    'a1-fixture': 'Correspondência A1 com fixture local',
    'nvidia-telemetry': 'Observação de telemetria NVIDIA',
    'nvidia-telemetry-comparison': 'Comparação de telemetria NVIDIA',
    'inventory-projection': 'Inventário v6 (campos da projeção)',
    'nvidia-inventory': 'Consulta NVIDIA guardada',
    'queue-snapshot': 'Descrição guardada da fila',
    'inventory-comparison': 'Comparação declarativa de inventários',
    'audit-diagnostic': 'Diagnóstico de conferência guardado',
    'workspace-notebook': 'Caderno de planeamento (formato)',
    'workspace-zip': 'Pacote portátil (integridade interna)',
    'workspace-fixture': 'Pacote portátil (correspondência com checkout local)',
    'audit-comparison': 'Comparação de diagnósticos guardados',
}
NOTE = ('Diagnóstico guardado fornecido pelo operador. A estrutura foi conferida, '
        'mas os documentos originais não foram relidos. Não comprova a realização '
        'da conferência declarada, a identidade dos documentos, a cronologia, '
        'a autenticidade ou o conteúdo científico.')


FRESH_NOTE = ('Conferência local realizada nesta invocação, limitada aos contratos '
              'dos documentos escolhidos. Coerência não comprova autenticidade, '
              'identidade de dispositivos, cronologia ou conteúdo científico. '
              'Não autoriza execução.')


def render_html(data, *, fresh=False):
    return _render_validated_html(validate_report(data), fresh=fresh)


def _render_validated_html(data, *, fresh=False):
    if type(fresh) is not bool:
        raise ValueError('Modo de apresentação inválido.')
    heading = ('Diagnóstico de conferência desta invocação' if fresh else
               'Diagnóstico de conferência guardado')
    note = (FRESH_NOTE if fresh else NOTE)
    code_note = ('Código de diagnóstico do lote' if fresh else
                 'Código de diagnóstico declarado pelo conteúdo')
    code_limit = ('O código final do processo depende também do sucesso da escrita.' if fresh else
                  'Não é o código de saída observado do processo original.')
    totals = data['counts']
    grouped = _counts_by_kind_validated(data)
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
<title>BioLab Workbench — {'diagnóstico atual' if fresh else 'diagnóstico guardado'}</title>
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
<h1>{escape(heading)}</h1>
<p>BioLab Workbench · contrato v{data['schema_version']}</p>
<p class="notice">{escape(note)}</p>
<nav aria-label="Secções do diagnóstico"><ul>
<li><a href="#resumo">Resumo</a></li><li><a href="#tipos">Por tipo</a></li>
<li><a href="#documentos">Documentos</a></li><li><a href="#limites">Limitações</a></li>
</ul></nav>
</header>
<main id="conteudo" tabindex="-1">
<section id="resumo" aria-labelledby="titulo-resumo" tabindex="-1">
<h2 id="titulo-resumo">{'Resumo da conferência' if fresh else 'Resumo declarado'}</h2>
<p>Documentos solicitados: {data['requested']}.</p>
<dl>{cards}</dl>
<p>{escape(code_note)}: {_result_code_validated(data)}.
{escape(code_limit)}</p>
</section>
<section id="tipos" aria-labelledby="titulo-tipos" tabindex="-1">
<h2 id="titulo-tipos">Distribuição por tipo</h2>
<p>{'Contagens derivadas dos estados da conferência.' if fresh else 'Contagens derivadas dos estados declarados, sem reclassificar documentos.'}</p>
<div class="table-scroll" role="region" aria-label="Distribuição por tipo" tabindex="0">
<table><caption>{'Tipos presentes na conferência' if fresh else 'Tipos presentes no relatório guardado'}</caption>
<thead><tr><th scope="col">Tipo</th><th scope="col">Coerentes</th>
<th scope="col">Inválidos</th><th scope="col">Falhas de leitura</th><th scope="col">Total</th></tr></thead>
<tbody>{group_rows}</tbody></table>
</div>
</section>
<section id="documentos" aria-labelledby="titulo-documentos" tabindex="-1">
<h2 id="titulo-documentos">Resultados por posição</h2>
<p>A posição corresponde à {'ordem fornecida pelo operador' if fresh else 'ordem declarada no diagnóstico'}, não a uma identidade de ficheiro.</p>
<div class="table-scroll" role="region" aria-label="Resultados por posição" tabindex="0">
<table><caption>{'Estados da conferência dos documentos' if fresh else 'Estados declarados dos documentos'}</caption>
<thead><tr><th scope="col">Posição</th><th scope="col">Tipo</th><th scope="col">Estado</th></tr></thead>
<tbody>{item_rows}</tbody></table>
</div>
</section>
<section id="limites" aria-labelledby="titulo-limites" tabindex="-1">
<h2 id="titulo-limites">Limitações</h2>
<ul><li>Origem e autenticidade não verificadas.</li>
<li>{'Não comprova identidade persistente dos ficheiros nem futuras alterações.' if fresh else 'Não relê ficheiros originais nem confirma a sua existência ou identidade.'}</li>
<li>Não comprova conteúdo científico, cronologia ou capacidade de cálculo.</li>
<li>Não autoriza execução nem inicia tarefas.</li>{'<li>Inventário v6: só são conferidos os campos consumidos pelo resumo.</li>' if any(row['kind'] == 'inventory-projection' for row in data['items']) else ''}{'<li>Diagnóstico guardado: só se confere a estrutura declarada; os originais não são relidos nem as falhas internas reclassificadas.</li>' if any(row['kind'] == 'audit-diagnostic' for row in data['items']) else ''}{'<li>Caderno: formato apenas; ZIP: integridade interna; fixture: correspondência com checkout local, não autenticidade.</li>' if any(row['kind'] in WORKSPACE_LIMITS for row in data['items']) else ''}{'<li>Comparação de diagnósticos: só se conferem marginais e conservação; não se identificam documentos nem se relêem originais.</li>' if any(row['kind'] == 'audit-comparison' for row in data['items']) else ''}</ul>
</section>
</main>
<footer><a href="#conteudo">Voltar ao conteúdo</a> · Relatório offline.</footer>
</body>
</html>
"""


def render(data, output_format):
    return _render_validated(validate_report(data), output_format)


def _render_validated(data, output_format):
    if output_format == 'html':
        return _render_validated_html(data).encode('utf-8')
    if output_format == 'text':
        return (NOTE + '\n\n' + _render_validated_text(data)).encode('utf-8')
    if output_format == 'json':
        return _encode_validated_report(data)
    raise ValueError('Formato não suportado.')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('input', type=Path, metavar='DIAGNÓSTICO')
    parser.add_argument('--format', choices=('html', 'text', 'json'), default='html')
    parser.add_argument('--output', type=Path, metavar='NOVO_FICHEIRO',
                        help='publicar sem substituir ficheiros; exige hard links')
    args = parser.parse_args()
    try:
        data = decode_report(read_regular_file(args.input, MAX_INPUT))
        output = _render_validated(data, args.format)
    except (ValueError, KeyError, TypeError, RecursionError, OverflowError):
        return report_error('Diagnóstico guardado inválido ou incoerente.', 2)
    except OSError:
        return report_error('Falha de leitura.', 1)
    # O sucesso desta apresentação não reinterpreta o estado do lote original.
    return publish(output, args.output)


if __name__ == '__main__':
    exit_cli(main())
