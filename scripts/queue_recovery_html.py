"""Vista estática dos agregados da fila, sem ligações externas nem identificadores."""
from base64 import b64encode
from hashlib import sha256
from html import escape

from .queue_summary import MAX_ATTEMPTS, STATES

_STATE = {'queued': 'Em espera', 'running': 'Em curso', 'succeeded': 'Concluídas',
          'failed': 'Falhadas', 'cancelled': 'Canceladas', 'interrupted': 'Interrompidas'}
_HEADLINES = {'projection': 'Previsão sem leitura posterior',
              'consistent': 'Os registos coincidem com a previsão',
              'divergent': 'Os registos divergem da previsão'}
_DIFFERENCES = {'missing': 'Tarefas em falta', 'added': 'Tarefas novas',
                'identity_conflicts': 'Conflitos de identidade',
                'attempts_increased': 'Tarefas com mais tentativas',
                'attempts_decreased': 'Tarefas com menos tentativas',
                'unexpected_states': 'Estados inesperados'}


def _number(value: int) -> str:
    return format(value, ',d').replace(',', ' ')


def _explain(result: dict) -> str:
    count = result['before']['counts']['running']
    if count == 0:
        note = 'Sem tarefas em curso, todos os registos devem manter-se iguais.'
    elif count == 1:
        note = 'A única tarefa em curso deve passar a interrompida.'
    else:
        note = f'As {_number(count)} tarefas em curso devem passar a interrompidas.'
    if result['observed'] is None:
        return note + ' Falta uma segunda descrição para conferir a reabertura.'
    if result['outcome'] == 'divergent':
        return 'Verifique se houve alterações entre as leituras. ' + note
    return note + ' Todas as tarefas conservaram a identidade e o número de tentativas.'


def _mismatches(differences: dict) -> str:
    items = ''.join(f'<li>{label} <b>{_number(differences[key])}</b></li>'
                    for key, label in _DIFFERENCES.items() if differences[key])
    transitions = ''.join(
        f"<li>{_STATE[t['previous']]} → {_STATE[t['observed']]} "
        f"(previsto «{_STATE[t['expected']]}») <b>{_number(t['count'])}</b></li>"
        for t in differences['unexpected_transitions'])
    detail = f'<h3>Transições inesperadas</h3><ul>{transitions}</ul>' if transitions else ''
    return f"""<section class="differences" aria-labelledby="diff"><h2 id="diff">Diferenças</h2>
<ul>{items}</ul>{detail}
<p>Uma tarefa pode ter mais de uma diferença. As tentativas e os estados são comparados
apenas quando o identificador, a chave e o adaptador coincidem.</p></section>"""


def _counts(result: dict) -> str:
    cols = [('Antes', result['before']), ('Previsto', result['expected'])]
    if result['observed'] is not None:
        cols.append(('Depois', result['observed']))
    heads = ''.join(f'<th scope="col">{label}</th>' for label, _ in cols)

    def row(label: str, values: list[int]) -> str:
        cells = ''.join(f'<td>{_number(value)}</td>' for value in values)
        return f'<tr><th scope="row">{label}</th>{cells}</tr>'

    rows = ''.join(row(_STATE[s], [summary['counts'][s] for _, summary in cols]) for s in STATES)
    total = row('Total', [summary['job_count'] for _, summary in cols])
    return f"""<table><caption>Tarefas por estado</caption>
<thead><tr><th scope="col">Estado</th>{heads}</tr></thead>
<tbody>{rows}</tbody><tfoot>{total}</tfoot></table>"""


def _attempts(result: dict) -> str:
    def line(title: str, summary: dict) -> str:
        return f'<dt>{title}</dt><dd>{_number(summary["total_attempts"])}</dd>'

    expected = result['expected']
    rows = line('Antes', result['before']) + line('Previsto', expected)
    if result['observed'] is not None:
        rows += line('Depois', result['observed'])
    head = {None: 'Não há tarefas em espera.',
            True: 'A primeira tarefa em espera já atingiu o limite.',
            False: 'A primeira tarefa em espera está abaixo do limite.'}[expected['fifo_head_exhausted']]
    return f"""<section aria-labelledby="attempts"><h2 id="attempts">Tentativas acumuladas</h2>
<dl>{rows}</dl><h3>No limite de {_number(MAX_ATTEMPTS)} tentativas</h3>
<p>Previsão após reabrir</p>
<dl><dt>Em espera</dt><dd>{_number(expected['exhausted_queued'])}</dd>
<dt>Interrompidas</dt><dd>{_number(expected['exhausted_interrupted'])}</dd></dl>
<p class="notice">{head}</p></section>"""


_STYLE = """*{box-sizing:border-box}
:root{font:100%/1.48 system-ui,sans-serif;color:#142e40;background:#f1f5f7;overflow-wrap:anywhere}
body{margin:0;border-top:.32rem solid #08655f}
main{max-width:68rem;margin:auto;padding:clamp(.65rem,3vw,2.4rem)}
header{display:flex;align-items:center;justify-content:space-between;gap:.45rem;flex-wrap:wrap;
font-size:.875rem;font-weight:650}header b{letter-spacing:.065em;text-transform:uppercase}
header span{background:#dff1ed;color:#095751;padding:.24rem .65rem;border-radius:.45rem}
h1,h2,h3,p{margin:0}h1{font-size:clamp(1.7rem,4vw,2.35rem);letter-spacing:-.03em;margin:.55rem 0}
h2,caption{font-size:1.15rem;font-weight:700;text-align:left}h3{font-size:1rem;margin:.9rem 0 .25rem}
p{color:#36505d;max-width:87ch;margin:.25rem 0}article,section,.table,details{
background:white;border:1px solid #cad9df;border-radius:.85rem;padding:clamp(.8rem,2vw,1.35rem)}
article{border-left:.38rem solid #09645f;background:#e5f4f1}
article.divergent{background:#fff1df;border-color:#ac4605}article.projection{background:#e5eff9;border-color:#316585}
.grid{display:grid;grid-template-columns:1.35fr 1fr;gap:1rem;margin:1rem 0}
.grid>*{min-width:0}table{width:100%;border-collapse:collapse;font-variant-numeric:tabular-nums}
caption{padding:0 0 .8rem}td,th{padding:.52rem .45rem;border-bottom:1px solid #dae4e8;text-align:right}
th:first-child{text-align:left}tbody th{font-weight:550}
thead{background:#163d50;color:white;font-size:.88rem}tbody tr:nth-child(even){background:#f5f9fa}
tfoot{font-weight:700;background:#e8f3f2}dl{display:grid;grid-template-columns:1fr auto;margin:.42rem 0}
dd,dt{padding:.35rem 0;border-bottom:1px solid #dae4e8}
dd{font-weight:650;font-variant-numeric:tabular-nums;text-align:right;margin:0;padding-left:.5rem}
.notice{color:#124f50;font-size:.95rem;background:#e8f3f2;padding:.65rem;border-radius:.45rem;margin-top:.7rem}
.differences{margin-top:1rem}ul{margin:.5rem 0;padding:0;list-style:none}li{display:flex;
justify-content:space-between;gap:.6rem;padding:.38rem 0;border-bottom:1px solid #dae4e8}
li b{color:#893614}summary{cursor:pointer;color:#075e58;font-weight:650;padding:.2rem 0}
summary:hover{text-decoration:underline}summary:focus-visible{outline:3px solid #ac4605;outline-offset:3px}
footer{font-size:.9rem;margin-top:1rem}footer p{max-width:100%}
@media(max-width:54rem){.grid{grid-template-columns:minmax(0,1fr)}main{max-width:42rem}}
@media(max-width:28rem){.table{padding:.5rem}th,td{font-size:.86rem;padding:.5rem .18rem}
thead th{font-size:.78rem}h2,caption{font-size:1.05rem}caption{padding:.2rem .1rem .7rem}}
@media print{body{border:0}main{padding:0}thead{color:black;background:white}tr,section{break-inside:avoid}}"""


def conclusion(result: dict) -> str:
    """A mesma interpretação na vista A2 e no diagnóstico autónomo."""
    outcome = result['outcome']
    differences = _mismatches(result['differences']) if outcome == 'divergent' else ''
    return f"""<article class="{escape(outcome)}"><h2>{_HEADLINES[outcome]}</h2><p>{_explain(result)}</p></article>
{differences}"""


def render_html(result: dict) -> str:
    """Recebe apenas a projeção agregada construída pelo diagnóstico."""
    pin = b64encode(sha256(_STYLE.encode('utf-8')).digest()).decode('ascii')
    label = 'Exemplo sintético' if result['synthetic'] else 'Descrições locais'
    return f"""<!doctype html>
<html lang="pt-PT"><head><meta charset="utf-8">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; style-src 'sha256-{pin}'; base-uri 'none'; form-action 'none'">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>BioLab · Reabertura da fila</title><style>{_STYLE}</style></head>
<body><main><header><b>BioLab Workbench</b><span>{label}</span></header>
<h1>Reabertura da fila</h1>
{conclusion(result)}<div class="grid"><div class="table">{_counts(result)}</div>{_attempts(result)}</div>
<details><summary>Como interpretar a previsão</summary>
<p>«Antes» descreve a fila guardada. «Previsto» aplica a regra de reabertura sem intervenções.
«Depois», quando presente, corresponde à segunda descrição fornecida.</p>
<p>Só as tarefas em curso devem passar a interrompidas. A abertura preserva a identidade,
o número de tentativas e os restantes estados. As tarefas interrompidas não regressam
automaticamente à fila de espera.</p></details>
<footer><p>Leitura de descrições guardadas. Não confirma a origem, a ordem das leituras nem a recuperação
no disco. Nenhuma tarefa foi executada, autorizada ou alterada por este diagnóstico.</p></footer>
</main></body></html>
"""
