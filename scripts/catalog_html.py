"""Apresentação local de comparações já calculadas. Sem leituras externas."""
import base64
from hashlib import sha256
from html import escape

from . import a2_process_limits as process, a2_resource_changes as changes

COLUMNS = ('Pedido', 'Anterior', 'Atual', 'Margem anterior', 'Margem atual', 'Variação da margem')
LABELS = {'cpu_process_logical': 'CPU visível ao processo', 'ram_total': 'RAM total',
          'ram_available': 'RAM disponível no sistema', 'disk_available': 'Disco disponível na pasta'}
UNITS = ((1024 ** 3, 'GiB'), (1024 ** 2, 'MiB'))


def amount(number: int | None, signed: bool = False) -> str:
    if number is None:
        return 'Sem dados'
    return format(number, '+,d' if signed and number else ',d').replace(',', ' ')


def _scale(unit: str, values: tuple) -> tuple[int, str]:
    # Uma única unidade por linha, sem arredondar a margem nem a sua variação.
    numbers = [n for n in values if type(n) is int and n]
    if unit == 'bytes' and numbers:
        for divisor, symbol in UNITS:
            if all(n % divisor == 0 for n in numbers):
                return divisor, symbol
    return 1, unit


def _row(label: str, unit: str, values: tuple) -> str:
    divisor, symbol = _scale(unit, values)
    cells = []
    for index, (caption, raw) in enumerate(zip(COLUMNS, values, strict=True)):
        if raw == 'max':
            value = 'Sem teto'
        else:
            value = amount(raw // divisor if raw is not None else None, index >= 3)
        tone = ' class="below"' if index in (3, 4) and raw is not None and raw < 0 else ''
        cells.append(f'<td{tone}><span aria-hidden="true">{caption}</span><bdi>{value}</bdi></td>')
    return (f'<tr><th scope="row">{escape(label)} <small>({escape(symbol)})</small></th>'
            + ''.join(cells) + '</tr>')


def _ceilings(section: dict | None) -> dict:
    if section is None:
        return {}
    values = section['limits']['values'] or {}
    margins = section['memory_comparison']['ceiling_minus_required_bytes']
    return {key: (values.get(key), margin) for key, margin in margins.items()}


def _rows(metrics: dict, limits: dict) -> list[str]:
    rows = []
    for key, label in LABELS.items():
        row = metrics['values'][key]
        observed, margin = row['observed'], row['difference']
        rows.append(_row(label, row['unit'], (row['required']['current'], observed['previous'],
                                               observed['current'], margin['previous'],
                                               margin['current'], margin['delta'])))
    before, after = _ceilings(limits['previous']), _ceilings(limits['current'])
    required = metrics['values']['ram_total']['required']['current']
    delta = (limits['delta'] or {}).get('ceiling_minus_required_bytes') or {}
    for key in sorted(before.keys() | after.keys()):
        left, right = before.get(key, (None, None)), after.get(key, (None, None))
        rows.append(_row(process.METRICS[key].removesuffix(' (bytes)'), 'bytes',
                         (required, left[0], right[0], left[1], right[1], delta.get(key))))
    return rows


def _title(entry: dict) -> str:
    return escape(f"{entry['adapter_id']} · v{entry['adapter_version']}")


def _section(entry: dict, position: int) -> str:
    metrics, limits = entry['resources'], entry['process_limits']
    title = _title(entry)
    backend = escape(metrics['backend_declared']['current'].upper())
    rows = ''.join(_rows(metrics, limits))
    headings = ''.join(f'<th scope="col">{label}</th>' for label in ('Recurso', *COLUMNS))
    details = changes.render_changes(metrics) + process.render_changes(limits)
    text = escape('\n'.join(details))
    return f"""<section id="item-{position}" tabindex="-1" aria-labelledby="name-{position}">
<header><h2 id="name-{position}">{title}</h2><span>Backend declarado · {backend}</span></header>
<table><caption>Recursos de {title}</caption>
<thead><tr>{headings}</tr></thead><tbody>{rows}</tbody></table>
<footer><details><summary>Limites, VRAM e valores originais<span> de {title}</span></summary>
<pre>{text}</pre></details><a href="#inicio">Voltar ao índice</a></footer>
</section>"""


_STYLE = """*{box-sizing:border-box}
:root{font:100%/1.5 system-ui,sans-serif;color:#142e40;background:#f1f5f7;overflow-wrap:anywhere}
body{margin:0;border-top:.32rem solid #08655f}
main{max-width:83rem;margin:auto;padding:clamp(.65rem,3vw,2.4rem)}
.brand,header,footer,nav{display:flex;align-items:center;gap:.55rem;flex-wrap:wrap}
.brand,header,footer{justify-content:space-between}
.brand{font-size:.875rem;color:#095751;font-weight:650}
.brand b{color:#123548;letter-spacing:.065em;text-transform:uppercase}
.brand span,header span{background:#dff1ed;border-radius:.45rem;padding:.24rem .65rem}
h1,h2{line-height:1.2;letter-spacing:-.025em;margin:.45rem 0}
h1{font-size:clamp(1.7rem,4vw,2.35rem)}h2{font-size:1.2rem}
p{margin:.5rem 0;color:#36505d;max-width:82ch}
a,summary{color:#075e58;font-weight:600;text-underline-offset:.2rem}
summary{cursor:pointer;padding:.55rem 0}summary:hover,a:hover{text-decoration:underline}
nav{margin:1rem 0}nav a{font-size:.94rem;background:#fff;border:1px solid #aec5ce;
border-radius:.5rem;text-decoration:none;padding:.55rem .8rem;max-width:100%}
section{margin:1.1rem 0;border-radius:.85rem;border:1px solid #cad9df;background:#fff;
box-shadow:0 2px 6px #17354808;scroll-margin:.75rem}
header,footer{padding:.75rem 1.15rem}header span{color:#124f50;font-size:.86rem}
table{width:100%;border-collapse:collapse;table-layout:fixed;font-variant-numeric:tabular-nums}
td,th{padding:.72rem .6rem;border-bottom:1px solid #dae4e8;text-align:right}
th:first-child{text-align:left;width:23%;padding-left:1.15rem}
thead{background:#163d50;color:white;font-size:.87rem}
tbody{font-size:.93rem}tbody tr:nth-child(even){background:#f5f9fa}
small{font-size:.875em;font-weight:500;color:#476271}td:last-child{font-weight:700}
td.below{color:#963e1f;font-weight:650}td span{display:none}
footer{align-items:baseline;font-size:.94rem}footer details{flex:1 1 17rem;min-width:0}
pre{white-space:pre-wrap;overflow-wrap:anywhere;font-size:.92rem;padding:1rem;
background:#f2f6f7;border-left:3px solid #08786d}
caption,summary span{position:absolute;width:1px;height:1px;overflow:hidden;clip-path:inset(50%)}
:focus-visible{outline:3px solid #ac4605;outline-offset:2px}
@media(max-width:66rem){
main{max-width:52rem}nav{gap:.4rem}nav a{font-size:.88rem}
header,footer{padding:.65rem .85rem}
table,tbody{display:block}thead{position:absolute;width:1px;height:1px;overflow:hidden;clip-path:inset(50%)}
tbody tr{display:grid;grid-template-columns:repeat(3,minmax(0,1fr));break-inside:avoid}
th:first-child{width:auto;grid-column:1/-1;background:#163d50;color:white;padding:.55rem .85rem}
small{color:inherit}td{min-width:0;text-align:left;padding:.45rem .8rem}
td span{display:block;color:#445b69;font-weight:500;font-size:.825rem}
td bdi{font-size:1rem;font-weight:650}pre{padding:.6rem}}
@media(max-width:35rem){
tbody tr{grid-template-columns:minmax(0,1fr)}
td{display:flex;justify-content:space-between;align-items:baseline;gap:.5rem;padding:.32rem .8rem}
td span{font-size:.875rem}td bdi{max-width:62%;text-align:right;font-size:.95rem}
td:last-child{background:#e8f3f2}footer{display:block}footer a{display:inline-block;padding:.5rem 0}}
@media print{body{border:0}main{padding:0}nav,footer a{display:none}
section{box-shadow:none}h2,header{break-after:avoid}tr{break-inside:avoid}
th:first-child,thead{background:white;color:black}}"""


def render_html(report: dict, *, synthetic: bool = False) -> str:
    pin = base64.b64encode(sha256(_STYLE.encode()).digest()).decode('ascii')
    label = 'Exemplo sintético' if synthetic else 'Observações declaradas'
    entries = report['entries']
    links = ''.join(f'<a href="#item-{i}">{_title(entry)}</a>' for i, entry in enumerate(entries, 1))
    index = f'<nav aria-label="Índice de descritores">{links}</nav>'
    if len(entries) > 4:
        # Não obrigar a percorrer dezenas de links antes de chegar ao primeiro valor.
        index = f'<details><summary>Índice dos {len(entries)} descritores</summary>{index}</details>'
    sections = ''.join(_section(entry, i) for i, entry in enumerate(entries, 1))
    count = '1 descritor' if len(entries) == 1 else f'{len(entries)} descritores'
    return f"""<!doctype html>
<html lang="pt-PT"><head><meta charset="utf-8">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; style-src 'sha256-{pin}'; base-uri 'none'; form-action 'none'">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>BioLab · Variações do catálogo</title><style>{_STYLE}</style></head>
<body><main id="inicio" tabindex="-1">
<div class="brand"><b>BioLab Workbench</b><span>{label}</span></div>
<h1>Variações do catálogo</h1>
<p>Duas leituras para {count}. A margem é o valor observado menos o pedido.
Uma margem negativa indica que o pedido excede esse valor.</p>
<details><summary>Como interpretar os valores</summary>
<p>A variação é a margem atual menos a anterior. Cada linha usa uma unidade exata.
Os limites do processo podem ser inferiores aos valores do sistema.
«Sem teto» aplica-se só ao grupo indicado. «Sem dados» significa que não há valor numérico comparável.</p>
<p>A ordem foi indicada pelo operador. A identidade da máquina e a cronologia não foram confirmadas.
Os valores não classificam adaptadores, não reservam recursos e não autorizam execução.</p></details>
{index}{sections}
</main></body></html>
"""
