"""Compara dois inventários declarados v6; não recolhe novas observações."""
import argparse
from collections import Counter
from html import escape
import json
from pathlib import Path

if __package__:
    from .cli_exit import exit_cli, report_error
    from .workspace_output import publish
    from .local_input import read_regular_file, read_stdin
    from .hardware_summary import (CPU_SOURCE_LABELS, MAX_INPUT, STATUS_LABELS,
                                      reject_constant, show, unique_object, validate_inventory,
                                      validate_summary)
else:
    from cli_exit import exit_cli, report_error
    from workspace_output import publish
    from local_input import read_regular_file, read_stdin
    from hardware_summary import (CPU_SOURCE_LABELS, MAX_INPUT, STATUS_LABELS,
                                  reject_constant, show, unique_object, validate_inventory,
                                      validate_summary)

MAX_ENVELOPE = 2 * MAX_INPUT
FIELDS = {
    'cpu': ('logical_count', 'process_logical_count', 'process_count_source'),
    'cpu_topology': ('status', 'online_logical_count', 'reported_core_group_count'),
    'memory': ('status', 'total_bytes', 'available_bytes'),
    'storage': ('status', 'total_bytes', 'used_bytes', 'available_bytes'),
}
VRAM_STATES = ('observed', 'unavailable', 'unsupported', 'invalid')


def project_inventory(data, *, input_kind='inventory', include_vram_distribution=False):
    """Reutilizar a projeção validada, sem criar um resumo textual intermédio."""
    # A escolha é do operador, nunca uma inferência a partir dos dados.
    if input_kind == 'inventory':
        validated = validate_inventory(data)
    elif input_kind == 'summary':
        validated = validate_summary(data)
    else:
        raise ValueError('Tipo de entrada não suportado.')
    return _project_validated_inventory(validated, include_vram_distribution=include_vram_distribution)


def _project_validated_inventory(validated, *, include_vram_distribution):
    """Projetar um resumo integralmente validado no mesmo percurso."""
    result = {section: {key: validated[section][key] for key in fields}
              for section, fields in FIELDS.items()}
    graphics = validated['graphics']
    # Não identificar dispositivos por ordinal nem somar VRAM. Um inventário
    # parcial descreve apenas os registos recebidos, não o hardware completo.
    available = graphics['status'] in ('observed', 'partial')
    counts = dict.fromkeys(VRAM_STATES, 0)
    for device in graphics['records']:
        counts[device['vram_status']] += 1
    result['graphics'] = {
        'status': graphics['status'],
        'received_records': graphics['received_records'],
        **{f'vram_{state}_records': counts[state] if available else None
           for state in VRAM_STATES},
    }
    if include_vram_distribution:
        result['vram_distribution'] = (dict(Counter(
            device['vram_total_bytes'] for device in graphics['records']
            if device['vram_status'] == 'observed')) if available else None)
    return result


def compare_value(previous, current):
    # Mesmo dois valores nulos não demonstram igualdade de uma observação.
    state = ('unknown' if previous is None or current is None
             else 'unchanged' if previous == current else 'changed')
    return {'previous': previous, 'current': current, 'state': state}


def build_comparison(data, *, input_kind='inventory', include_vram_distribution=False):
    if (type(data) is not dict or data.keys() != {'schema_version', 'previous', 'current'}
            or type(data['schema_version']) is not int or data['schema_version'] != 1):
        raise ValueError('Contrato de comparação não suportado.')
    if type(include_vram_distribution) is not bool:
        raise ValueError('Opção de distribuição inválida.')
    previous = project_inventory(data['previous'], input_kind=input_kind,
                                 include_vram_distribution=include_vram_distribution)
    current = project_inventory(data['current'], input_kind=input_kind,
                                include_vram_distribution=include_vram_distribution)
    return _compare_projected(previous, current, include_vram_distribution=include_vram_distribution)


def _compare_projected(previous, current, *, include_vram_distribution):
    """Comparar projeções reutilizáveis sem as modificar."""
    sections = {
        section: {key: compare_value(value, current[section][key])
                  for key, value in values.items()}
        for section, values in previous.items() if section != 'vram_distribution'
    }
    result = {
        'schema_version': 1,
        'inventory_schema_version': 6,
        'comparison_scope': 'declared_fields_only',
        'storage_scope': 'working_directory',
        'same_host_verified': False,
        'same_storage_verified': False,
        'device_identity_verified': False,
        'compute_capabilities_verified': False,
        'sections': sections,
    }
    if include_vram_distribution:
        old, new = previous['vram_distribution'], current['vram_distribution']
        # Os zeros contam exclusivamente valores conhecidos nos registos
        # recebidos; ausência de enumeração não equivale a zero.
        result['vram_distribution'] = [
            {'vram_total_bytes': size,
             **compare_value(old.get(size, 0) if old is not None else None,
                             new.get(size, 0) if new is not None else None)}
            for size in sorted((old or {}).keys() | (new or {}).keys())
        ]
    return result


# Rótulos fixos para todos os campos projetados; não apresentar texto bruto.
TEXT_SECTIONS = (
    ('cpu', 'CPU', (
        ('logical_count', 'CPUs lógicas'),
        ('process_logical_count', 'CPUs observáveis ao processo'),
        ('process_count_source', 'Origem da contagem do processo'),
    )),
    ('cpu_topology', 'Topologia', (
        ('status', 'Estado de leitura'),
        ('online_logical_count', 'CPUs online'),
        ('reported_core_group_count', 'Grupos reportados'),
    )),
    ('memory', 'RAM', (
        ('status', 'Estado de leitura'),
        ('total_bytes', 'Total'),
        ('available_bytes', 'Disponível'),
    )),
    ('storage', 'Armazenamento (filesystem de trabalho)', (
        ('status', 'Estado de leitura'),
        ('total_bytes', 'Total'),
        ('used_bytes', 'Utilizado'),
        ('available_bytes', 'Disponível'),
    )),
    ('graphics', 'Gráficos (registos recebidos)', (
        ('status', 'Estado de leitura'),
        ('received_records', 'Registos recebidos'),
        ('vram_observed_records', 'Registos com VRAM observada'),
        ('vram_unavailable_records', 'Registos com VRAM indisponível'),
        ('vram_unsupported_records', 'Registos com VRAM não suportada'),
        ('vram_invalid_records', 'Registos com VRAM inválida'),
    )),
)
CHANGE_LABELS = {
    'unchanged': 'inalterado',
    'changed': 'alterado',
    'unknown': 'comparação desconhecida',
}


def display_value(key, value):
    if value is None:
        return 'desconhecido'
    if key == 'status':
        return STATUS_LABELS[value]
    if key == 'process_count_source':
        return CPU_SOURCE_LABELS[value]
    return show(value, ' bytes' if key.endswith('_bytes') else '')


def render_text(report):
    """Apresentar a mesma comparação validada, sem reclassificar campos."""
    lines = [
        'Comparação declarativa de inventários v6 — anterior / atual',
        'Identidade da máquina, filesystem, dispositivos e capacidade de cálculo não verificadas.',
    ]
    for section, title, labels in TEXT_SECTIONS:
        lines.extend(('', title))
        for key, label in labels:
            item = report['sections'][section][key]
            previous = display_value(key, item['previous'])
            current = display_value(key, item['current'])
            lines.append(f'  {label}: {previous} / {current} [{CHANGE_LABELS[item["state"]]}]')
    if 'vram_distribution' in report:
        lines.extend(('', 'Distribuição de VRAM — inventário geral',
                      VRAM_DISTRIBUTION_NOTE))
        if not report['vram_distribution']:
            lines.append('  Nenhum valor de VRAM conhecido nos registos recebidos.')
        for item in report['vram_distribution']:
            lines.append(f"  {item['vram_total_bytes']} bytes (registos): "
                         f"{display_value('records', item['previous'])} / "
                         f"{display_value('records', item['current'])} "
                         f"[{CHANGE_LABELS[item['state']]}]")
    lines.extend(('', 'Não representa quotas, reservas ou alterações físicas confirmadas.',
                  'Não associa dispositivos nem soma VRAM.'))
    return '\n'.join(lines) + '\n'


VRAM_DISTRIBUTION_NOTE = (
    'Multiplicidades de valores conhecidos nos registos recebidos, não dispositivos '
    'identificados. Zero não comprova ausência física; não somar VRAM. '
    'Consulta parcial pode omitir registos ou valores.'
)


def distribution_html(report):
    rows = []
    for item in report['vram_distribution']:
        rows.append('<tr><th scope="row">' + escape(str(item['vram_total_bytes'])) +
                    ' bytes</th><td>' + escape(display_value('records', item['previous'])) +
                    '</td><td>' + escape(display_value('records', item['current'])) +
                    '</td><td>' + escape(CHANGE_LABELS[item['state']]) + '</td></tr>')
    table = ('<div class="table-scroll" role="region" aria-label="Distribuição de VRAM" tabindex="0">'
             '<table><caption>Multiplicidades de valores conhecidos (registos)</caption>'
             '<thead><tr><th scope="col">VRAM reportada</th><th scope="col">Anterior</th>'
             '<th scope="col">Atual</th><th scope="col">Estado</th></tr></thead>'
             '<tbody>' + ''.join(rows) + '</tbody></table></div>' if rows else
             '<p>Nenhum valor de VRAM conhecido nos registos recebidos.</p>')
    return ('<section id="distribuicao-vram" aria-labelledby="titulo-distribuicao-vram" tabindex="-1">\n'
            '<h2 id="titulo-distribuicao-vram">Distribuição de VRAM — inventário geral</h2>\n'
            '<p>' + escape(VRAM_DISTRIBUTION_NOTE) + '</p>\n' + table + '\n</section>\n')


def render_html(report):
    """Renderizar a comparação validada; nenhuma nova classificação de campos."""
    rows = []
    counts = dict.fromkeys(CHANGE_LABELS, 0)
    for section, title, labels in TEXT_SECTIONS:
        for key, label in labels:
            item = report['sections'][section][key]
            state = item['state']
            counts[state] += 1
            previous = display_value(key, item['previous'])
            current = display_value(key, item['current'])
            # Mesmo os rótulos e valores já validados são escapados na fronteira HTML.
            # O nome acessível inclui a área: "Estado de leitura" repete-se.
            # Manter o texto visível e a ordem das cinco colunas.
            row_name = escape(label + ' — ' + title)
            rows.append(
                '<tr><td>' + escape(title) + '</td><th scope="row" aria-label="' +
                row_name + '">' + escape(label) +
                '</th><td>' + escape(previous) + '</td><td>' + escape(current) +
                '</td><td>' + escape(CHANGE_LABELS[state]) + '</td></tr>'
            )
    distribution = distribution_html(report) if 'vram_distribution' in report else ''
    distribution_nav = ('<li><a href="#distribuicao-vram">Distribuição de VRAM</a></li>'
                        if 'vram_distribution' in report else '')
    return f"""<!doctype html>
<html lang="pt-PT">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>BioLab Workbench — comparação de inventários</title>
<style>
* {{ box-sizing: border-box; }}
body {{ margin: 0; background: #f3f5f7; color: #172433; font: 1rem/1.6 system-ui, sans-serif; }}
header, main, footer {{ max-width: 76rem; margin: auto; padding: 1rem; }}
a {{ color: #154e78; }}
:focus-visible, main:focus, section:focus {{ outline: 3px solid #154e78; outline-offset: 3px; }}
nav ul {{ display: flex; flex-wrap: wrap; gap: .75rem 1.25rem; padding: 0; list-style: none; }}
section {{ background: white; border: 1px solid #d5dce3; border-radius: .5rem; padding: 1rem; margin-bottom: 1rem; }}
.notice {{ background: #fff8e9; border-left: .3rem solid #94600b; padding: 1rem; }}
table {{ border-collapse: collapse; width: 100%; }}
caption {{ text-align: left; font-weight: 600; padding-bottom: .5rem; }}
th, td {{ text-align: left; vertical-align: top; border-bottom: 1px solid #d5dce3; padding: .5rem; overflow-wrap: anywhere; }}
.table-scroll {{ overflow-x: auto; }}
.table-scroll table {{ min-width: 48rem; table-layout: fixed; }}
@media (max-width: 30rem) {{ header, main, footer, section {{ padding: .75rem; }} }}
@media print {{ body {{ background: white; }} section {{ border: 0; }} nav {{ display: none; }} .table-scroll {{ overflow: visible; }} .table-scroll table {{ min-width: 0; }} }}
</style>
</head>
<body>
<a href="#conteudo">Saltar para o conteúdo principal</a>
<header>
<h1>Comparação local de inventários</h1>
<p>BioLab Workbench · comparação v1 de inventários v6</p>
<p class="notice"><strong>Observações declaradas, não verificadas.</strong>
Igualdade de campos não prova identidade física; diferença não prova alteração física.</p>
<nav aria-label="Secções do relatório"><ul>
<li><a href="#comparacao">Comparação</a></li>{distribution_nav}<li><a href="#limites">Limitações</a></li>
</ul></nav>
</header>
<main id="conteudo" tabindex="-1">
<section id="comparacao" aria-labelledby="titulo-comparacao" tabindex="-1">
<h2 id="titulo-comparacao">Valores anterior e atual</h2>
<p>Campos comparados: {len(rows)}. Alterados: {counts['changed']} ·
Inalterados: {counts['unchanged']} · Desconhecidos: {counts['unknown']}.</p>
<p>Estas contagens referem-se a campos, não a dispositivos. Em ecrãs estreitos,
deslocar a tabela horizontalmente.</p>
<div class="table-scroll" role="region" aria-label="Tabela de comparação de inventários" tabindex="0">
<table><caption>Valores declarados e estado de comparação</caption>
<thead><tr><th scope="col">Área</th><th scope="col">Campo</th>
<th scope="col">Anterior</th><th scope="col">Atual</th><th scope="col">Estado</th></tr></thead>
<tbody>{''.join(rows)}</tbody></table></div>
</section>
{distribution}<section id="limites" aria-labelledby="titulo-limites" tabindex="-1">
<h2 id="titulo-limites">Limitações e proveniência</h2>
<ul><li>Origem: dois inventários fornecidos pelo operador; autenticidade não verificada.</li>
<li>Identidade da máquina, filesystem, dispositivos e capacidade de cálculo não verificadas.</li>
<li>Zero conhecido é distinto de desconhecido; duas ausências não provam igualdade.</li>
<li>Não associa dispositivos nem soma VRAM.</li>
<li>Não representa quotas, reservas ou alterações físicas confirmadas.</li>
<li>Não recolhe novas observações nem executa tarefas científicas.</li></ul>
</section>
</main>
<footer><a href="#conteudo">Voltar ao conteúdo</a> · Relatório offline.</footer>
</body>
</html>
"""


def _encode_comparison(result, output_format):
    if output_format == 'text':
        return render_text(result).encode('utf-8')
    if output_format == 'html':
        return render_html(result).encode('utf-8')
    if output_format != 'json':
        raise ValueError('Formato de saída não suportado.')
    return (json.dumps(result, ensure_ascii=False, sort_keys=True,
                       separators=(',', ':'), allow_nan=False) + '\n').encode('utf-8')


def _decode_project(payload, *, input_kind, include_vram_distribution):
    data = json.loads(payload.decode('utf-8'), object_pairs_hook=unique_object,
                      parse_constant=reject_constant)
    return project_inventory(data, input_kind=input_kind,
                             include_vram_distribution=include_vram_distribution)


def _read_project(path, limit, *, input_kind, include_vram_distribution):
    payload = read_regular_file(path, limit)
    if len(payload) > limit:
        raise ValueError('Comparação demasiado extensa.')
    return (_decode_project(payload, input_kind=input_kind,
                            include_vram_distribution=include_vram_distribution), len(payload))


def read_comparison(previous_path, current_path, *, output_format='json',
                    input_kind='inventory', include_vram_distribution=False):
    """Validar e projetar cada ficheiro, mantendo só a projeção do anterior."""
    if type(include_vram_distribution) is not bool:
        raise ValueError('Opção de distribuição inválida.')
    try:
        previous, size = _read_project(
            previous_path, MAX_ENVELOPE, input_kind=input_kind,
            include_vram_distribution=include_vram_distribution)
        current, _ = _read_project(
            current_path, MAX_ENVELOPE - size, input_kind=input_kind,
            include_vram_distribution=include_vram_distribution)
        result = _compare_projected(previous, current,
                                    include_vram_distribution=include_vram_distribution)
        return _encode_comparison(result, output_format)
    except (ValueError, KeyError, TypeError, RecursionError, OverflowError) as error:
        raise ValueError('Inventários inválidos ou incoerentes.') from error


def parse_comparison(payload, *, current_payload=None, output_format='json',
                     input_kind='inventory', include_vram_distribution=False):
    if len(payload) + (len(current_payload) if current_payload is not None else 0) > MAX_ENVELOPE:
        raise ValueError('Comparação demasiado extensa.')
    try:
        if current_payload is None:
            data = json.loads(payload.decode('utf-8'), object_pairs_hook=unique_object,
                              parse_constant=reject_constant)
            result = build_comparison(data, input_kind=input_kind,
                                      include_vram_distribution=include_vram_distribution)
        else:
            if type(include_vram_distribution) is not bool:
                raise ValueError('Opção de distribuição inválida.')
            previous = _decode_project(payload, input_kind=input_kind,
                                       include_vram_distribution=include_vram_distribution)
            current = _decode_project(current_payload, input_kind=input_kind,
                                      include_vram_distribution=include_vram_distribution)
            result = _compare_projected(previous, current,
                                        include_vram_distribution=include_vram_distribution)
        return _encode_comparison(result, output_format)
    except (ValueError, KeyError, TypeError, RecursionError, OverflowError) as error:
        raise ValueError('Inventários inválidos ou incoerentes.') from error


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--previous', type=Path, metavar='FICHEIRO',
                        help='inventário ou resumo anterior guardado')
    parser.add_argument('--current', type=Path, metavar='FICHEIRO',
                        help='inventário ou resumo atual guardado')
    parser.add_argument('--input-kind', choices=('inventory', 'summary'), default='inventory',
                        help='tipo dos dois documentos (por defeito: inventários v6)')
    parser.add_argument('--format', choices=('json', 'text', 'html'), default='json',
                        help='formato de saída (por defeito: JSON)')
    parser.add_argument('--include-vram-distribution', action='store_true',
                        help='comparar multiplicidades de VRAM conhecida nos registos recebidos')
    parser.add_argument('--output', type=Path, metavar='NOVO_FICHEIRO',
                        help='publicar sem substituir ficheiros; exige hard links')
    args = parser.parse_args()
    if (args.previous is None) != (args.current is None):
        parser.error('--previous e --current devem ser usados em conjunto')
    try:
        if args.previous is None:
            output = parse_comparison(read_stdin(MAX_ENVELOPE),
                                      output_format=args.format, input_kind=args.input_kind,
                                      include_vram_distribution=args.include_vram_distribution)
        else:
            # Não consultar stdin neste modo; o limite é comum aos dois ficheiros.
            output = read_comparison(args.previous, args.current,
                                     output_format=args.format, input_kind=args.input_kind,
                                     include_vram_distribution=args.include_vram_distribution)
    except ValueError:
        return report_error('Inventários inválidos ou incoerentes.', 2)
    except OSError:
        return report_error('Falha de leitura.', 1)
    return publish(output, args.output)


if __name__ == '__main__':
    exit_cli(main())
