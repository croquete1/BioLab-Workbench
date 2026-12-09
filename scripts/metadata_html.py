"""Apresentação estática do relatório A2 já validado, sem execução."""
from html import escape

LABELS = {'added': 'Adicionada', 'removed': 'Removida',
          'changed': 'Alterada', 'unchanged': 'Inalterada'}


def digest(value):
    # Ausência de referência não é um digest nulo nem uma medição desconhecida.
    return 'Ausente no manifesto' if value is None else '<code>' + escape(value) + '</code>'


def render_report(report):
    """Recebe exclusivamente o modelo produzido por metadata_report.build_report."""
    refs = report['references']
    comparison = report['comparison']
    rows = ''.join(
        '<tr><th scope="row">' + escape(entry['identifier']) +
        '</th><td>' + digest(entry['sha256']) + '</td></tr>'
        for entry in refs['references']
    )
    changes = ''.join(
        '<tr><th scope="row">' + escape(entry['identifier']) +
        '</th><td>' + LABELS[entry['state']] +
        '</td><td>' + digest(entry['previous_sha256']) +
        '</td><td>' + digest(entry['current_sha256']) + '</td></tr>'
        for entry in comparison['entries']
    )
    inventory = escape(report['inventory_summary'])
    # Uma tabela de comparação conserva a relação anterior/atual mesmo com
    # 512 identidades; a região scrollável tem nome e recebe foco por teclado.
    return f"""<!doctype html>
<html lang="pt-PT">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>BioLab Workbench — relatório de metadados</title>
<style>
* {{ box-sizing: border-box; }}
body {{ margin: 0; background: #f3f5f7; color: #172433; font: 1rem/1.6 system-ui, sans-serif; }}
header, main, footer {{ max-width: 76rem; margin: auto; padding: 1rem; }}
a {{ color: #154e78; }}
:focus-visible, main:focus, section:focus {{ outline: 3px solid #154e78; outline-offset: 3px; }}
nav ul {{ display: flex; flex-wrap: wrap; gap: .75rem 1.25rem; padding: 0; list-style: none; }}
section {{ background: white; border: 1px solid #d5dce3; border-radius: .5rem; padding: 1rem; margin-bottom: 1rem; }}
.notice {{ background: #fff8e9; border-left: .3rem solid #94600b; padding: 1rem; }}
table {{ border-collapse: collapse; width: 100%; table-layout: fixed; }}
caption {{ text-align: left; font-weight: 600; padding-bottom: .5rem; }}
th, td {{ text-align: left; vertical-align: top; border-bottom: 1px solid #d5dce3; padding: .5rem; overflow-wrap: anywhere; }}
code, pre {{ font-family: ui-monospace, monospace; overflow-wrap: anywhere; }}
pre {{ white-space: pre-wrap; background: #f3f5f7; padding: .75rem; }}
.table-scroll {{ overflow-x: auto; }}
.table-scroll table {{ min-width: 44rem; }}
@media (max-width: 30rem) {{ header, main, footer, section {{ padding: .75rem; }} }}
@media print {{ body {{ background: white; }} section {{ border: 0; }} nav {{ display: none; }} .table-scroll {{ overflow: visible; }} .table-scroll table {{ min-width: 0; }} }}
</style>
</head>
<body>
<a href="#conteudo">Saltar para o conteúdo principal</a>
<header>
<h1>Relatório local de metadados</h1>
<p>BioLab Workbench · contrato v1</p>
<p class="notice"><strong>Metadados declarados, não verificados.</strong>
Nenhuma tarefa foi executada por este relatório. Não constitui prova científica,
validação clínica, revisão ou avaliação de capacidade de cálculo.</p>
<nav aria-label="Secções do relatório"><ul>
<li><a href="#referencias">Referências</a></li><li><a href="#comparacao">Comparação</a></li>
<li><a href="#inventario">Inventário</a></li><li><a href="#limites">Limitações</a></li>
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
<p>Em ecrãs estreitos, deslocar a tabela horizontalmente.</p>
<div class="table-scroll" role="region" aria-label="Tabela de diferenças" tabindex="0">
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
<section id="limites" aria-labelledby="titulo-limites" tabindex="-1">
<h2 id="titulo-limites">Limitações e proveniência</h2>
<ul><li>Origem: envelope fornecido pelo operador; não certifica autenticidade.</li>
<li>Formato de referências v1, comparação v1 e inventário v6.</li>
<li>Conteúdo não verificado; revisão não verificada; capacidade de cálculo não verificada.</li>
<li>Não apresenta resultados científicos, não autoriza operações nem determina quotas.</li>
<li>Usar apenas metadados fictícios ou próprios autorizados, sem dados biológicos ou clínicos.</li></ul>
</section>
</main>
<footer><a href="#conteudo">Voltar ao conteúdo</a> · Relatório offline.</footer>
</body>
</html>
"""
