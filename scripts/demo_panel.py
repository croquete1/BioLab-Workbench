"""Gera um painel HTML local de demonstração, apenas com metadados fictícios."""
import argparse
from html import escape
import json
from pathlib import Path

if __package__:
    from . import report_style
    from .workspace_output import publish
    from .cli_exit import exit_cli, report_error
    from .hardware_summary import parse_report
    from .panel_contract import validate_comparison, validate_references
else:
    import report_style
    from workspace_output import publish
    from cli_exit import exit_cli, report_error
    from hardware_summary import parse_report
    from panel_contract import validate_comparison, validate_references


def fixture_inventory():
    """Exemplo fixo e não observado: não consultar o hardware desta máquina."""
    return {
        'schema_version': 6,
        'compute_capabilities_verified': False,
        'cpu': {'logical_count': 8, 'process_logical_count': 4,
                'process_count_source': 'os.process_cpu_count'},
        'cpu_topology': {'status': 'observed', 'online_logical_count': 8,
                         'reported_core_group_count': 4},
        'memory': {'status': 'observed', 'total_bytes': 8589934592,
                   'available_bytes': 0},
        'storage': {'scope': 'working_directory', 'status': 'observed',
                    'total_bytes': 100, 'used_bytes': 80, 'available_bytes': 15},
        'graphics': {'status': 'partial', 'devices': [
            {'vram_status': 'unsupported', 'vram_total_bytes': None},
            {'vram_status': 'unavailable', 'vram_total_bytes': None},
        ]},
    }


def fixture_references():
    # Espelhar a apresentação v1 de describe-manifest, não fingir que a CLI
    # foi executada nem que estes digests correspondem a conteúdo existente.
    return {
        'schema_version': 1, 'format_valid': True, 'reference_count': 2,
        'references': [
            {'identifier': 'fixture-1', 'sha256': 'a' * 64},
            {'identifier': 'fixture-2', 'sha256': 'b' * 64},
        ],
        'content_verified': False, 'review_verified': False,
    }


def fixture_comparison():
    """Representação v1 fictícia, confrontada com a CLI real nos testes."""
    a, b = 'a' * 64, 'b' * 64
    return {
        'schema_version': 1, 'format_valid': True,
        'added': 1, 'removed': 1, 'changed': 1, 'unchanged': 1,
        'entries': [
            {'identifier': 'fixture-added', 'state': 'added',
             'previous_sha256': None, 'current_sha256': b},
            {'identifier': 'fixture-changed', 'state': 'changed',
             'previous_sha256': a, 'current_sha256': b},
            {'identifier': 'fixture-removed', 'state': 'removed',
             'previous_sha256': b, 'current_sha256': None},
            {'identifier': 'fixture-unchanged', 'state': 'unchanged',
             'previous_sha256': a, 'current_sha256': a},
        ],
        'content_verified': False, 'review_verified': False,
    }


def comparison_cards(report):
    """Preserva as identidades, a ordem e a ausência explícita dos digests."""
    labels = {'added': 'Adicionada', 'removed': 'Removida',
              'changed': 'Alterada', 'unchanged': 'Inalterada'}

    def digest(value):
        # Ausência de referência não é um digest nulo nem desconhecido.
        return 'Ausente no manifesto' if value is None else '<code>' + escape(value) + '</code>'

    return ''.join(
        '<article><h3>' + escape(entry['identifier']) + '</h3>'
        '<p><strong>Estado: ' + labels[entry['state']] + '</strong></p>'
        '<dl><dt>SHA-256 anterior</dt><dd>' + digest(entry['previous_sha256']) +
        '</dd><dt>SHA-256 atual</dt><dd>' + digest(entry['current_sha256']) +
        '</dd></dl></article>'
        for entry in report['entries']
    )


def render_panel():
    """A apresentação não tem estado persistente, entradas livres ou executor."""
    inventory = escape(parse_report(json.dumps(fixture_inventory()).encode('utf-8')))
    references = fixture_references()
    comparison = fixture_comparison()
    # Validar antes de construir HTML: não apresentar contagens ou estados contraditórios.
    validate_references(references)
    validate_comparison(comparison)
    changes = comparison_cards(comparison)
    rows = ''.join(
        '<tr><th scope="row">' + escape(ref['identifier']) +
        '</th><td><code>' + escape(ref['sha256']) + '</code></td></tr>'
        for ref in references['references']
    )
    # Elementos nativos mantêm a navegação e os detalhes utilizáveis sem scripts.
    return f"""<!doctype html>
<html lang="pt-PT">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>BioLab Workbench — demonstração local</title>
<style>
{report_style.TABLES}
h1, h2, h3 {{ line-height: 1.25; }}
h1 {{ font-size: clamp(1.7rem, 4vw, 2.4rem); }}
.cards {{
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(min(100%, 16rem), 1fr));
  gap: var(--space-3);
}}
article h3 {{ font-size: 1rem; }}
dt {{ font-weight: 600; }}
dd {{ margin: 0; }}
dd + dt {{ margin-top: var(--space-2); }}
table {{ table-layout: fixed; }}
th:first-child {{ width: 32%; }}
code, pre {{ font-family: ui-monospace, monospace; }}
summary {{
  padding: var(--space-2);
  min-height: var(--control);
  cursor: pointer;
  font-weight: 600;
  color: var(--accent);
}}
summary:hover {{ background: var(--tint); }}
details[open] pre {{ margin-top: var(--space-2); }}
@media (max-width: 30rem) {{
  th:first-child {{ width: 46%; }}
  th, td {{ padding-inline: var(--space-1); }}
}}
</style>
</head>
<body>
<a class="skip-link" href="#conteudo">Saltar para o conteúdo principal</a>
<header>
<p><strong>BioLab Workbench · protótipo local</strong></p>
<h1>Painel de metadados</h1>
<p class="notice"><strong>Demonstração com dados fictícios.</strong> Nenhuma tarefa foi
executada, nenhum resultado científico foi produzido e o hardware desta máquina
não foi consultado.</p>
<nav aria-label="Secções do painel">
<ul><li><a href="#registos">Registos</a></li><li><a href="#referencias">Referências</a></li>
<li><a href="#comparacao">Comparação</a></li><li><a href="#inventario">Inventário</a></li><li><a href="#limites">Limitações</a></li></ul>
</nav>
</header>
<main id="conteudo" tabindex="-1">
<section id="registos" aria-labelledby="titulo-registos" tabindex="-1">
<h2 id="titulo-registos">Exemplos de estados de registo</h2>
<p>Estados ilustrativos, não estados reais de execução ou progresso.</p>
<div class="cards">
<article><h3>Registo fictício A</h3><p><strong>Estado: pendente</strong></p>
<p>Sem observação ou resultado associado.</p></article>
<article><h3>Registo fictício B</h3><p><strong>Estado: falhou</strong></p>
<p>Exemplo de falha de leitura; causa simulada.</p></article>
<article><h3>Registo fictício C</h3><p><strong>Estado: cancelado</strong></p>
<p>Exemplo de interrupção; nenhuma tarefa iniciada.</p></article>
</div>
<p>Interpretação científica: não avaliada. Incerteza científica: não aplicável à fixture.</p>
</section>
<section id="referencias" aria-labelledby="titulo-referencias" tabindex="-1">
<h2 id="titulo-referencias">Referências declaradas</h2>
<p>Fixture própria; representação compatível com a apresentação v1 de
<code>describe-manifest</code>, sem executar a CLI.</p>
<p>Referências: {references['reference_count']}. Conteúdo não verificado.
Revisão não verificada.</p>
<table>
<caption>Identificadores e digests fictícios</caption>
<thead><tr><th scope="col">Identificador</th><th scope="col">SHA-256 declarado</th></tr></thead>
<tbody>{rows}</tbody>
</table>
</section>
<section id="comparacao" aria-labelledby="titulo-comparacao" tabindex="-1">
<h2 id="titulo-comparacao">Comparação de manifestos fictícios</h2>
<p>Exemplo do contrato <code>describe-comparison</code> v1, não execução da CLI.
Manifestos distintos das referências ilustradas acima. Conteúdo e revisão não verificados.</p>
<p>Adicionadas: {comparison['added']} · Removidas: {comparison['removed']} ·
Alteradas: {comparison['changed']} · Inalteradas: {comparison['unchanged']}.</p>
<div class="cards">{changes}</div>
</section>
<section id="inventario" aria-labelledby="titulo-inventario" tabindex="-1">
<h2 id="titulo-inventario">Inventário sintético</h2>
<p>Valores fictícios, não medições do computador. Relatório produzido pelo
consumidor de inventário v6.</p>
<details open><summary>Observações e unidades declaradas</summary>
<pre>{inventory}</pre>
</details>
</section>
<section id="limites" aria-labelledby="titulo-limites" tabindex="-1">
<h2 id="titulo-limites">Proveniência e limitações</h2>
<ul><li>Origem: fixtures próprias, sem significado biológico.</li>
<li>Formato de referência v1 e inventário v6; não constituem prova científica.</li>
<li>Não existem dados clínicos, motores, modelos, resultados ou ações de execução.</li>
<li>Não há seleção de backend, quotas, reservas ou medição de capacidade física.</li>
<li>Protótipo de apresentação; F06.3 permanece aberta.</li></ul>
</section>
</main>
<footer><a href="#registos">Voltar aos registos</a> <span>Demonstração offline.</span></footer>
</body>
</html>
"""


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output', type=Path, metavar='NOVO_FICHEIRO',
                        help='publicar sem substituir ficheiros; exige hard links')
    args = parser.parse_args()
    # Gerar integralmente antes de escrever; não publicar um sucesso parcial.
    try:
        page = render_panel().encode('utf-8')
    except ValueError:
        return report_error('Fixture de demonstração inválida.', 2)
    return publish(page, args.output)


if __name__ == '__main__':
    exit_cli(main())
