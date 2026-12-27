"""Dossier offline de planeamento e diagnósticos guardados, sem execução."""
import argparse
from collections import Counter
from html import escape
from pathlib import Path

from . import (a2_process_limits, a2_verify, adapter_resources, hardware_summary, report_audit_contract,
               report_audit_view)
from .cli_exit import exit_cli, report_error
from .workspace_output import publish
from .local_input import read_regular_file
from .package_format import MAX_PACKAGE_BYTES

from .workspace_notebook import MAX_NOTEBOOK, STATES, decode_notebook


def section(key, title, content):
    return (f'<section id="{key}" aria-labelledby="titulo-{key}" tabindex="-1">'
            f'<h2 id="titulo-{key}">{title}</h2>{content}</section>')


def planning(records):
    counts = Counter(row['state'] for row in records)
    summary = ' · '.join(f'{label}: {counts[state]}' for state, label in STATES.items())
    items = ''.join(
        f'<article><h3>{row["id"]} — {escape(row["title"])}</h3>'
        f'<p>{STATES[row["state"]]}</p><p><strong>Objetivo:</strong> '
        f'{escape(row["objective"])}</p><p><strong>Notas:</strong> '
        f'{escape(row["notes"]) or "Sem notas."}</p></article>'
        for row in records
    )
    return section('planeamento', 'Planeamento manual',
                   f'<p>{len(records)} registos · {summary}</p>'
                   '<p>Os estados não representam execução ou aprovação.</p>'
                   + (items or '<p>Sem registos.</p>'))


def metadata(model):
    if model is None:
        return section('metadados', 'Metadados A2',
                       '<p>Não foi fornecido relatório A2.</p>')
    refs = model['references']['reference_count']
    changes = Counter(row['state'] for row in model['comparison']['entries'])
    labels = {'added': 'Adicionadas', 'removed': 'Removidas',
              'changed': 'Alteradas', 'unchanged': 'Inalteradas'}
    totals = ' · '.join(f'{label}: {changes[state]}' for state, label in labels.items())
    inventory = model.get('inventory_details')
    projection = ('<pre>' + escape(hardware_summary.render_summary(inventory)) + '</pre>'
                  if inventory is not None else
                  '<p>Inventário estruturado não fornecido; texto livre A2 omitido.</p>')
    limits = model.get('process_limits')
    if limits is not None:
        projection += ('<h3>Limites declarados do processo</h3><pre>'
                       + escape(a2_process_limits.render(limits)) + '</pre>')
    resources = model.get('resource_comparison')
    resource_text = ('<h3>Comparação quantitativa de recursos</h3><pre>' +
                     escape(adapter_resources.render_text(resources)) + '</pre>'
                     if resources is not None else '')
    queue = model.get('queue_summary')
    queue_text = (f'<p>Fila declarada: {queue["job_count"]} tarefas; '
                  f'{queue["total_attempts"]} tentativas.</p>'
                  if queue is not None else '<p>Descrição de fila não fornecida.</p>')
    return section('metadados', 'Metadados A2',
                   '<p>Projeção coerente com o contrato verificado, não autenticada.</p>'
                   f'<p>Referências: {refs} · {totals}</p>'
                   + projection + resource_text + queue_text)


def diagnostics(report):
    if report is None:
        return section('diagnostico', 'Diagnóstico guardado',
                       '<p>Não foi fornecido diagnóstico.</p>')
    counts = report['counts']
    items = ''.join(
        f'<li>{row["position"]}. {report_audit_view.KIND_LABELS[row["kind"]]} — '
        f'{report_audit_contract.LABELS[row["state"]]}</li>'
        for row in report['items']
    )
    return section('diagnostico', 'Diagnóstico guardado',
                   '<p>Estrutura conferida; os documentos originais não foram relidos.</p>'
                   f'<p>Coerentes: {counts["coherent"]} · Inválidos: {counts["invalid"]}'
                   f' · Falhas de leitura: {counts["unreadable"]}</p><ul>{items}</ul>')


def build(notebook, *, metadata_json=None, metadata_zip=None, audit=None):
    """Validar todos os documentos antes da apresentação; não seguir referências."""
    records = decode_notebook(notebook)
    if metadata_json is not None and metadata_zip is not None:
        raise ValueError('Selecionar apenas uma representação A2.')
    if metadata_json is None and metadata_zip is None and audit is None:
        raise ValueError('Selecionar pelo menos um diagnóstico ou relatório A2.')
    model = (a2_verify.verify_json(metadata_json) if metadata_json is not None else
             a2_verify.verified_zip_model(metadata_zip) if metadata_zip is not None else None)
    report = report_audit_contract.decode_report(audit) if audit is not None else None
    content = (planning(records) + metadata(model) + diagnostics(report) +
               section('limites', 'Limitações',
                       '<p>Os documentos são independentes: não se comprova correspondência '
                       'de identidade, cronologia ou conteúdo. Não houve execução, reserva '
                       'de recursos, autorização ou validação científica.</p>'))
    return ('''<!doctype html>
<html lang="pt-PT"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; style-src 'unsafe-inline'; base-uri 'none'; form-action 'none'">
<title>BioLab Workbench — Dossier local</title>
<style>
* { box-sizing: border-box; }
body { margin: 0; font: 1rem/1.5 system-ui,sans-serif; }
header, main { max-width: 72rem; margin: auto; padding: 1rem; }
nav { display: flex; flex-wrap: wrap; gap: .75rem; }
section { border: 1px solid #888; padding: 1rem; margin-bottom: 1rem; border-radius: .5rem; }
article { border-top: 1px solid #888; }
p, h3, pre, li { overflow-wrap: anywhere; white-space: pre-wrap; }
:focus-visible { outline: 3px solid #1565a0; }
@media print { nav { display: none; } section { border: 0; } article { break-inside: avoid; } }
</style></head><body>
<header><h1>BioLab Workbench — Dossier local</h1>
<p>Planeamento próprio e diagnósticos declarativos guardados.</p>
<nav aria-label="Secções"><a href="#planeamento">Planeamento</a>
<a href="#metadados">Metadados</a><a href="#diagnostico">Diagnóstico</a>
<a href="#limites">Limitações</a></nav></header><main>'''
            + content + '</main></body></html>\n').encode('utf-8')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--notebook', required=True, type=Path)
    metadata_group = parser.add_mutually_exclusive_group()
    metadata_group.add_argument('--metadata-json', type=Path)
    metadata_group.add_argument('--metadata-zip', type=Path)
    parser.add_argument('--audit', type=Path)
    parser.add_argument('--output', type=Path, metavar='NOVO_FICHEIRO',
                        help='publicar sem substituir ficheiros; exige hard links no filesystem')
    args = parser.parse_args()
    if not any((args.metadata_json, args.metadata_zip, args.audit)):
        parser.error('Selecionar pelo menos --metadata-json, --metadata-zip ou --audit.')
    try:
        notebook = read_regular_file(args.notebook, MAX_NOTEBOOK)
        # Rejeitar um caderno inválido antes de abrir entradas adicionais.
        decode_notebook(notebook)
        selected = {}
        for name, path, limit in (
                ('metadata_json', args.metadata_json, MAX_PACKAGE_BYTES),
                ('metadata_zip', args.metadata_zip, MAX_PACKAGE_BYTES),
                ('audit', args.audit, report_audit_contract.MAX_INPUT)):
            if path is not None:
                selected[name] = read_regular_file(path, limit)
                if len(selected[name]) > limit:
                    raise ValueError('Documento demasiado extenso.')
        payload = build(notebook, **selected)
    except (ValueError, KeyError, TypeError, RecursionError, OverflowError):
        return report_error('Documento inválido ou incoerente; dossier não produzido.', 2)
    except OSError:
        return report_error('Falha de leitura; dossier não produzido.', 1)
    return publish(payload, args.output)


if __name__ == '__main__':
    exit_cli(main())
