"""Apresentação estática do relatório A2 já validado, sem execução."""
from html import escape

if __package__:
    from .a2_process_limits import render as render_limits
    from .adapter_resources import render_text as render_resources
else:
    from a2_process_limits import render as render_limits
    from adapter_resources import render_text as render_resources

LABELS = {'added': 'Adicionada', 'removed': 'Removida',
          'changed': 'Alterada', 'unchanged': 'Inalterada'}


def digest(value):
    # Ausência de referência não é um digest nulo nem uma medição desconhecida.
    return 'Ausente no manifesto' if value is None else '<code>' + escape(value) + '</code>'


BACKEND_LABELS = {'cpu': 'CPU', 'cuda': 'CUDA (NVIDIA)', 'rocm': 'ROCm/HIP (AMD)',
                  'sycl': 'SYCL/oneAPI (Intel)'}
REQUIREMENT_LABELS = (('cpu_threads', 'Threads de CPU', 'threads'),
                      ('memory_mib', 'RAM', 'MiB'), ('vram_mib', 'VRAM por dispositivo', 'MiB'),
                      ('disk_mib', 'Disco temporário', 'MiB'), ('timeout_s', 'Prazo', 's'))


def adapter_section(adapter, *, compared=False):
    """Secção opcional; apresenta requisitos declarados sem os comparar com o inventário."""
    requirements = ''.join(
        '<tr><th scope="row">' + label + '</th><td>' + str(adapter['requirements'][key]) +
        ' ' + unit + '</td></tr>'
        for key, label, unit in REQUIREMENT_LABELS
    )
    notice = ('<strong>Requisitos declarados, não confrontados.</strong>\n'
              'O relatório não compara estes valores com o inventário, não seleciona backend,\n'
              'não reserva recursos e não autoriza execução. O artefacto não foi verificado.'
              if not compared else
              '<strong>Requisitos declarados, comparados apenas aritmeticamente.</strong>\n'
              'Consultar a secção de comparação de recursos. Não seleciona backend,\n'
              'não reserva recursos e não autoriza execução. O artefacto não foi verificado.')
    return f"""<section id="adaptador" aria-labelledby="titulo-adaptador" tabindex="-1">
<h2 id="titulo-adaptador">Adaptador declarado</h2>
<p class="notice">{notice}</p>
<p>Identificador <code>{escape(adapter['adapter_id'])}</code>, versão
<code>{escape(adapter['adapter_version'])}</code>, backend {BACKEND_LABELS[adapter['backend']]},
rede declarada: nenhuma.</p>
<table><caption>Requisitos declarados pelo descritor</caption>
<thead><tr><th scope="col">Recurso</th><th scope="col">Valor declarado</th></tr></thead>
<tbody>{requirements}</tbody></table>
<p>SHA-256 declarado do artefacto: {digest(adapter['artifact_sha256'])}</p>
</section>
"""


QUEUE_LABELS = (('queued', 'Em fila'), ('running', 'Em execução (declarado)'),
                ('succeeded', 'Concluídas (declarado)'), ('failed', 'Falhadas'),
                ('cancelled', 'Canceladas'), ('interrupted', 'Interrompidas'))


def queue_section(summary):
    rows = ''.join(
        '<tr><th scope="row">' + label + '</th><td>' + str(summary['counts'][state]) +
        '</td></tr>' for state, label in QUEUE_LABELS
    )
    head = summary['fifo_head_exhausted']
    fifo = ('Sem tarefas em fila.' if head is None else
            'A primeira tarefa em fila tem as tentativas esgotadas.' if head else
            'A primeira tarefa em fila não tem as tentativas esgotadas.')
    return f"""<section id="fila" aria-labelledby="titulo-fila" tabindex="-1">
<h2 id="titulo-fila">Fila persistente — descrição guardada</h2>
<p class="notice"><strong>Estados declarados, não observação em tempo real.</strong>
Não confirma processos vivos, conclusão real, causa de falhas, reservas ou autorização.</p>
<p>Tarefas: {summary['job_count']} · Tentativas registadas: {summary['total_attempts']}.</p>
<table><caption>Contagem de tarefas por estado declarado</caption>
<thead><tr><th scope="col">Estado</th><th scope="col">Tarefas</th></tr></thead>
<tbody>{rows}</tbody></table>
<p>Em fila com tentativas esgotadas: {summary['exhausted_queued']} ·
Interrompidas com tentativas esgotadas: {summary['exhausted_interrupted']}.</p>
<p>{fifo} Esta observação não decide admissão, recuperação nem execução.</p>
<p>Identificadores, chaves e adaptadores das tarefas não são republicados.</p>
</section>
"""


def _cell(label: str, content: str, responsive: bool) -> str:
    # Valor já escapado ou produzido a partir de inteiros e rótulos fechados.
    if not responsive:
        return '<td>' + content + '</td>'
    return f'<td><span aria-hidden="true">{escape(label)}</span><div>{content}</div></td>'


def _region(label: str, responsive: bool) -> str:
    if responsive:
        return '<div class="readable">'
    return f'<div class="table-scroll" role="region" aria-label="{label}" tabindex="0">'


def queue_comparison_section(comparison, *, responsive=False):
    # Apenas rótulos fixos e inteiros validados; nenhum identificador de tarefa.
    rows = ''.join(
        '<tr><th scope="row">' + label + '</th>' +
        ''.join(_cell(title, str(comparison['state_pairs'][state][target]), responsive)
                for target, title in QUEUE_LABELS) + '</tr>'
        for state, label in QUEUE_LABELS
    )
    columns = ''.join('<th scope="col">' + label + '</th>' for _, label in QUEUE_LABELS)
    scope_labels = (('only_previous', 'Só anterior'), ('only_current', 'Só atual'),
                    ('conflicts_previous', 'Conflitos anteriores'), ('conflicts_current', 'Conflitos atuais'))
    scope_rows = ''.join(
        '<tr><th scope="row">' + label + '</th>' +
        ''.join(_cell(title, str(comparison[key][state]), responsive)
                for key, title in scope_labels) +
        '</tr>' for state, label in QUEUE_LABELS
    )
    return f"""<section id="comparacao-fila" aria-labelledby="titulo-comparacao-fila" tabindex="-1">
<h2 id="titulo-comparacao-fila">Comparação de descrições da fila</h2>
<p class="notice"><strong>Correspondência declarada, não histórico de execução.</strong>
A identidade da fila e a ordem temporal não são verificadas. Estados distintos não provam uma transição válida.</p>
<p>Registos anteriores: {comparison['previous']['job_count']} ·
Atuais: {comparison['current']['job_count']} · Correspondentes: {comparison['matched']}.</p>
<p>IDs coincidentes com chave ou adaptador diferente: {comparison['identity_conflicts']}.</p>
<p>Correspondentes com estado diferente: {comparison['state_changed']} ·
Mesmo estado: {comparison['state_unchanged']}.</p>
<p>Tentativas: aumentaram em {comparison['attempts_increased']}, diminuíram em
{comparison['attempts_decreased']} e mantiveram-se em {comparison['attempts_unchanged']} registos correspondentes.</p>
{"<p>Em ecrãs estreitos, deslocar as tabelas horizontalmente.</p>" if not responsive else ""}
{_region('Estados anteriores e atuais da fila', responsive)}
<table><caption>Pares de estados declarados — linhas anteriores, colunas atuais</caption>
<thead><tr><th scope="col">Anterior / atual</th>{columns}</tr></thead>
<tbody>{rows}</tbody></table></div>
{_region('Registos exclusivos e conflitos de identidade', responsive)}
<table><caption>Registos sem correspondência exata por estado</caption>
<thead><tr><th scope="col">Estado</th><th scope="col">Só anterior</th>
<th scope="col">Só atual</th><th scope="col">Conflitos anteriores</th>
<th scope="col">Conflitos atuais</th></tr></thead><tbody>{scope_rows}</tbody></table></div>
<p>Não são republicados IDs, chaves ou adaptadores. Não decide recuperação ou admissão.</p>
</section>
"""


def exchange_section(summary):
    labels = (('pair_count', 'Pares'), ('ok', 'Respostas ok'),
              ('rejected', 'Respostas rejected'),
              ('request_payload_bytes', 'Bytes de payload dos pedidos'),
              ('response_payload_bytes', 'Bytes de payload das respostas'))
    rows = ''.join(
        '<tr><th scope="row">' + label + '</th><td>' + str(summary[key]) + '</td></tr>'
        for key, label in labels
    )
    return f"""<section id="mensagens" aria-labelledby="titulo-mensagens" tabindex="-1">
<h2 id="titulo-mensagens">Mensagens sintéticas — agregado guardado</h2>
<p class="notice"><strong>Contagens declaradas, origem não verificada.</strong>
Não comprova transporte, execução, identidade de adaptador, artefactos ou revisão.</p>
<table><caption>Diagnóstico agregado de mensagens</caption>
<thead><tr><th scope="col">Indicador</th><th scope="col">Valor declarado</th></tr></thead>
<tbody>{rows}</tbody></table>
<p>Uma resposta rejected não é uma falha de processo comprovada.
Não relaciona mensagens com a fila, inventário, manifesto ou descritor.</p>
</section>
"""


def nvidia_section(summary):
    labels = {'observed': 'observado', 'partial': 'parcial', 'unavailable': 'indisponível',
              'unsupported': 'não suportado', 'invalid': 'inválido'}
    def display(value):
        return 'desconhecido' if value is None else str(value)
    rows = ''.join(
        '<tr><th scope="row">' + str(row['vram_total_bytes']) +
        ' bytes</th><td>' + str(row['records']) + '</td></tr>'
        for row in summary['vram_distribution'])
    distribution = ('<table><caption>Distribuição da VRAM total reportada</caption>'
                    '<thead><tr><th scope="col">VRAM por registo</th>'
                    '<th scope="col">Registos</th></tr></thead><tbody>' + rows +
                    '</tbody></table>' if rows else '<p>Sem valores de VRAM observados.</p>')
    return f"""<section id="nvidia" aria-labelledby="titulo-nvidia" tabindex="-1">
<h2 id="titulo-nvidia">Diagnóstico NVIDIA declarado</h2>
<p>Estado: {labels[summary['status']]} · Registos recebidos: {display(summary['received_records'])}.</p>
<p>VRAM conhecida: {display(summary['vram_known_records'])} · Driver conhecido: {display(summary['driver_known_records'])}.</p>
{distribution}
<p>Consulta guardada de nvidia-smi, independente do inventário gráfico. Sem associação de dispositivos,
soma de VRAM, memória utilizável, seleção de backend ou capacidade de cálculo verificada.</p>
</section>
"""


_STYLE = """
* { box-sizing: border-box; }
body { margin: 0; background: #f3f5f7; color: #172433; font: 1rem/1.6 system-ui, sans-serif; }
header, main, footer { max-width: 76rem; margin: auto; padding: 1rem; }
a { color: #154e78; }
:focus-visible, main:focus, section:focus { outline: 3px solid #154e78; outline-offset: 3px; }
nav ul { display: flex; flex-wrap: wrap; gap: .75rem 1.25rem; padding: 0; list-style: none; }
section { background: white; border: 1px solid #d5dce3; border-radius: .5rem; padding: 1rem; margin-bottom: 1rem; }
.notice { background: #fff8e9; border-left: .3rem solid #94600b; padding: 1rem; }
table { border-collapse: collapse; width: 100%; table-layout: fixed; }
caption { text-align: left; font-weight: 600; padding-bottom: .5rem; }
th, td { text-align: left; vertical-align: top; border-bottom: 1px solid #d5dce3; padding: .5rem; overflow-wrap: anywhere; }
code, pre { font-family: ui-monospace, monospace; overflow-wrap: anywhere; }
pre { white-space: pre-wrap; background: #f3f5f7; padding: .75rem; }
.table-scroll { overflow-x: auto; }
.table-scroll table { min-width: 44rem; }
@media (max-width: 30rem) { header, main, footer, section { padding: .75rem; } }
@media print { body { background: white; } section { border: 0; } nav { display: none; } .table-scroll { overflow: visible; } .table-scroll table { min-width: 0; } }
"""


def render_report(report, *, view=None):
    """Recebe exclusivamente o modelo produzido por metadata_report.build_report."""
    responsive = view is not None
    head_style = view.head_style(_STYLE) if responsive else f'<style>{_STYLE}</style>'
    refs = report['references']
    comparison = report['comparison']
    rows = ''.join(
        '<tr><th scope="row">' + escape(entry['identifier']) +
        '</th>' + _cell('SHA-256 declarado', digest(entry['sha256']), responsive) + '</tr>'
        for entry in refs['references']
    )
    changes = ''.join(
        '<tr><th scope="row">' + escape(entry['identifier']) +
        '</th>' + _cell('Estado', LABELS[entry['state']], responsive) +
        _cell('SHA-256 anterior', digest(entry['previous_sha256']), responsive) +
        _cell('SHA-256 atual', digest(entry['current_sha256']), responsive) + '</tr>'
        for entry in comparison['entries']
    )
    inventory = escape(report['inventory_summary'])
    limits = report.get('process_limits')
    limits_nav = '<li><a href="#processo">Limites do processo</a></li>' if limits is not None else ''
    limits_html = ('<section id="processo" aria-labelledby="titulo-processo" tabindex="-1">\n'
                   '<h2 id="titulo-processo">Limites declarados do processo</h2>\n'
                   '<pre>' + escape(render_limits(limits)) + '</pre>\n</section>\n'
                   if limits is not None else '')
    # Sem descritor, o HTML mantém exatamente os bytes anteriores.
    adapter = report.get('adapter')
    adapter_nav = '<li><a href="#adaptador">Adaptador</a></li>' if adapter is not None else ''
    resources = report.get('resource_comparison')
    adapter_html = (adapter_section(adapter, compared=resources is not None)
                    if adapter is not None else '')
    resource_nav = '<li><a href="#recursos">Recursos</a></li>' if resources is not None else ''
    resource_html = ('<section id="recursos" aria-labelledby="titulo-recursos" tabindex="-1">'
                     '<h2 id="titulo-recursos">Comparação quantitativa de recursos</h2><pre>'
                     + escape(render_resources(resources)) + '</pre></section>\n'
                     if resources is not None else '')
    adapter_limit = ('<li>Descritor de adaptador v1: requisitos declarados, não verificados '
                     'nem comparados com o inventário.</li>\n' if adapter is not None else '')
    if resources is not None:
        adapter_limit = ('<li>Comparação aritmética de requisitos e inventário; '
                         'sem compatibilidade, identidade, reserva ou autorização verificadas.</li>\n')
    queue = report.get('queue_summary')
    queue_nav = '<li><a href="#fila">Fila</a></li>' if queue is not None else ''
    queue_html = queue_section(queue) if queue is not None else ''
    queue_limit = ('<li>Fila: descrição guardada sem identidade ou estado atual verificados; '
                   'não comprova relação com o manifesto ou o inventário.</li>\n'
                   if queue is not None else '')
    queue_comparison = report.get('queue_comparison')
    queue_comparison_nav = ('<li><a href="#comparacao-fila">Comparação da fila</a></li>'
                            if queue_comparison is not None else '')
    queue_comparison_html = (queue_comparison_section(queue_comparison, responsive=responsive)
                             if queue_comparison is not None else '')
    exchange = report.get('exchange_summary')
    exchange_nav = '<li><a href="#mensagens">Mensagens</a></li>' if exchange is not None else ''
    exchange_html = exchange_section(exchange) if exchange is not None else ''
    exchange_limit = ('<li>Mensagens: agregado guardado, sem autenticação da origem '
                      'ou revalidação dos frames.</li>\n' if exchange is not None else '')
    nvidia = report.get('nvidia_summary')
    nvidia_nav = '<li><a href="#nvidia">NVIDIA</a></li>' if nvidia is not None else ''
    nvidia_html = nvidia_section(nvidia) if nvidia is not None else ''
    nvidia_limit = ('<li>NVIDIA: distribuição de VRAM reportada, sem identidade ou capacidade verificadas.</li>\n'
                    if nvidia is not None else '')
    # Uma tabela de comparação conserva a relação anterior/atual mesmo com
    # 512 identidades; a região scrollável tem nome e recebe foco por teclado.
    return f"""<!doctype html>
<html lang="pt-PT">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>BioLab Workbench — relatório de metadados</title>
{head_style}
</head>
<body>
<a href="#conteudo">Saltar para o conteúdo principal</a>
<header>
<h1>Relatório local de metadados</h1>
<p>BioLab Workbench · contrato v1{view.label if responsive else ''}</p>
<p class="notice"><strong>Metadados declarados, não verificados.</strong>
Nenhuma tarefa foi executada por este relatório. Não constitui prova científica,
validação clínica, revisão ou avaliação de capacidade de cálculo.</p>
<nav aria-label="Secções do relatório"><ul>
<li><a href="#referencias">Referências</a></li><li><a href="#comparacao">Comparação</a></li>
<li><a href="#inventario">Inventário</a></li>{limits_nav}{nvidia_nav}{adapter_nav}{resource_nav}{queue_nav}{queue_comparison_nav}{view.navigation if responsive else ''}{exchange_nav}<li><a href="#limites">Limitações</a></li>
</ul></nav>
</header>
<main id="conteudo" tabindex="-1">
<section id="referencias" aria-labelledby="titulo-referencias" tabindex="-1">
<h2 id="titulo-referencias">Manifesto atual</h2>
<p>Referências: {refs['reference_count']}. Conteúdo e revisão não verificados.</p>
<table><caption>Referências declaradas, pela ordem do manifesto</caption>
<thead><tr><th scope="col">Identificador</th><th scope="col">SHA-256 declarado</th></tr></thead>
<tbody>{rows}</tbody></table>
</section>
<section id="comparacao" aria-labelledby="titulo-comparacao" tabindex="-1">
<h2 id="titulo-comparacao">Comparação de manifestos</h2>
<p>O lado atual coincide com as referências acima.</p>
<p>Adicionadas: {comparison['added']} · Removidas: {comparison['removed']} ·
Alteradas: {comparison['changed']} · Inalteradas: {comparison['unchanged']}.</p>
{"<p>Em ecrãs estreitos, deslocar a tabela horizontalmente.</p>" if not responsive else ""}
{_region('Tabela de diferenças', responsive)}
<table><caption>Diferenças declaradas, ordenadas por identificador</caption>
<thead><tr><th scope="col">Identificador</th><th scope="col">Estado</th>
<th scope="col">SHA-256 anterior</th><th scope="col">SHA-256 atual</th></tr></thead>
<tbody>{changes}</tbody></table></div>
</section>
<section id="inventario" aria-labelledby="titulo-inventario" tabindex="-1">
<h2 id="titulo-inventario">Inventário declarado</h2>
<p>O relatório não recolhe novas observações nem confirma capacidade de cálculo.</p>
<pre>{inventory}</pre>
</section>
{limits_html}{nvidia_html}{adapter_html}{resource_html}{queue_html}{queue_comparison_html}{view.recovery_html() if responsive else ''}{exchange_html}<section id="limites" aria-labelledby="titulo-limites" tabindex="-1">
<h2 id="titulo-limites">Limitações e proveniência</h2>
<ul><li>Origem: envelope fornecido pelo operador; não certifica autenticidade.</li>
<li>Formato de referências v1, comparação v1 e inventário v6.</li>
{nvidia_limit}{adapter_limit}{queue_limit}{exchange_limit}<li>Conteúdo não verificado; revisão não verificada; capacidade de cálculo não verificada.</li>
<li>Não apresenta resultados científicos, não autoriza operações nem determina quotas.</li>
<li>Usar apenas metadados fictícios ou próprios autorizados, sem dados biológicos ou clínicos.</li></ul>
</section>
</main>
<footer><a href="#conteudo">Voltar ao conteúdo</a> · Relatório offline.</footer>
</body>
</html>
"""
