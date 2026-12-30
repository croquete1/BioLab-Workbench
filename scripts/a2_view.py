"""Criar ou conferir uma vista local de uma exportação A2 já validada."""
import argparse
from base64 import b64encode
from dataclasses import dataclass
from hashlib import sha256
from pathlib import Path

from . import a2_compare, metadata_html, queue_recovery, queue_recovery_html
from .cli_exit import exit_cli, report_error, write_output
from .local_input import read_regular_file
from .package_format import MAX_PACKAGE_BYTES
from .workspace_output import publish

# O HTML inclui rótulos reais nas células e a matriz completa de comparação.
MAX_VIEW_BYTES = 8 * MAX_PACKAGE_BYTES

_READER_STYLE = """
body{background:#f1f5f7;color:#142e40;border-top:.32rem solid #08655f;overflow-wrap:anywhere}
body>a{display:inline-block;margin:.35rem 1rem 0;font-size:.92rem}
header{padding-top:.45rem;padding-bottom:0}
header>p:first-of-type{color:#095751;font-weight:650;font-size:.94rem}
main{padding-top:.5rem}section{border-radius:.85rem}
h1,h2,h3{line-height:1.2;letter-spacing:-.02em;margin:.45rem 0}
h1{font-size:clamp(1.7rem,4vw,2.25rem)}h2{font-size:1.35rem}
a{color:#075e58;font-weight:600;text-underline-offset:.2rem}
nav ul{gap:.5rem}nav a{display:block;font-size:.94rem;background:white;border:1px solid #aec5ce;
border-radius:.5rem;text-decoration:none;padding:.46rem .8rem}
nav a:hover{text-decoration:underline}
section,main{scroll-margin:.75rem}
:focus-visible,main:focus,section:focus{outline-color:#a84104}
.notice{color:#483718;background:#fff5e3;border-color:#98540d;border-radius:.32rem;padding:.75rem 1rem}
thead{background:#163d50;color:white;font-size:.9rem}
tbody tr:nth-child(even){background:#f5f9fa}
td span[aria-hidden]{display:none}
td,th{font-variant-numeric:tabular-nums}pre,td div{min-width:0}
code,pre{font-size:.92rem;word-break:normal}pre{border-left:3px solid #08786d}
#reabertura article{border-left:5px solid #08655f;background:#e5f4f1;padding:.8rem;border-radius:.5rem}
#reabertura .divergent{background:#fff1df;border-color:#ac4605}
.differences{margin:.8rem 0;padding:.6rem 1rem}.differences li b{color:#873613}
#reabertura article p{margin:.25rem 0}
@media(max-width:62rem){
.readable table,.readable caption,.readable tbody{display:block}
.readable thead{position:absolute;height:1px;width:1px;overflow:hidden;clip-path:inset(50%)}
.readable tbody tr{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));break-inside:avoid;
border:1px solid #cad9df;border-radius:.55rem;margin:.75rem 0}
.readable tbody th{grid-column:1/-1;background:#163d50;color:white;border-radius:.5rem .5rem 0 0}
#comparacao .readable td:first-of-type{grid-column:1/-1}
.readable td span[aria-hidden]{display:block;font-size:.86rem;color:#355561;font-weight:650}
.readable td,.readable th{min-width:0;padding:.5rem .75rem}
.readable td:last-child{border-bottom:0}nav a{font-size:.9rem}
}
@media(max-width:37rem){
header,main,footer{padding:.75rem}section{padding:.7rem}
.readable tbody tr{grid-template-columns:minmax(0,1fr)}
.readable td{padding:.42rem .65rem}
#comparacao-fila td{display:flex;align-items:baseline;gap:.45rem;justify-content:space-between}
#referencias table,#referencias thead,#referencias tbody,#referencias tr,
#referencias th,#referencias td{display:block}
#referencias thead{position:absolute;width:70%;height:1px;overflow:hidden;clip-path:inset(50%)}
#referencias td span[aria-hidden]{display:block;color:#355561;font-weight:650;font-size:.86rem}
#referencias th{background:#e5f4f1}#referencias caption{display:block}
}
@media print{body>a{display:none}thead,.readable tbody th{background:white;color:black}
tr{break-inside:avoid}section{box-shadow:none}}
"""


@dataclass(frozen=True, slots=True)
class Reader:
    synthetic: bool
    recovery: dict | None

    @staticmethod
    def head_style(base: str) -> str:
        style = base + _READER_STYLE
        pin = b64encode(sha256(style.encode('utf-8')).digest()).decode('ascii')
        return f"""<meta http-equiv="Content-Security-Policy" content="default-src 'none'; style-src 'sha256-{pin}'; base-uri 'none'; form-action 'none'">
<style>{style}</style>"""

    @property
    def label(self) -> str:
        return ' · Exemplo sintético' if self.synthetic else ' · Vista de leitura'

    @property
    def navigation(self) -> str:
        return '<li><a href="#reabertura">Reabertura</a></li>' if self.recovery else ''

    def recovery_html(self) -> str:
        if self.recovery is None:
            return ''
        return f"""<section id="reabertura" tabindex="-1" aria-label="Reabertura da fila">
<h2>Reabertura da fila</h2>
{queue_recovery_html.conclusion(self.recovery)}
<p>As duas descrições fornecidas reproduzem os agregados da comparação A2.
Agregados iguais podem corresponder a filas distintas. Não se comprovaram a origem,
a cronologia nem a recuperação em disco.</p></section>
"""


def build(source: Path, kind: str, *, synthetic: bool = False,
          before: Path | None = None, after: Path | None = None) -> tuple[bytes, int]:
    if type(synthetic) is not bool or (before is None) != (after is None):
        raise ValueError('Opções de leitura inválidas.')
    # Interpretar apenas o modelo validado. Não copiar HTML de entrada para a vista.
    model = a2_compare.read_model(source, kind)
    recovery = None
    if before is not None:
        if 'queue_comparison' not in model:
            raise ValueError('Comparação de fila ausente.')
        recovery = queue_recovery.read_diagnosis(
            before, after, synthetic=synthetic, recorded=model['queue_comparison'])
    data = metadata_html.render_report(model, view=Reader(synthetic, recovery)).encode('utf-8')
    if len(data) > MAX_VIEW_BYTES:
        raise ValueError('Vista demasiado extensa.')
    divergent = recovery is not None and recovery['outcome'] == 'divergent'
    return data, queue_recovery.DIVERGENT if divergent else 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument('kind', choices=('json', 'zip'))
    parser.add_argument('source', type=Path)
    parser.add_argument('--synthetic', action='store_true', help='identificar exemplo fictício')
    parser.add_argument('--before', type=Path, help='descrição anterior da fila v1, exige --after')
    parser.add_argument('--after', type=Path, help='descrição posterior da fila v1, exige --before')
    destination = parser.add_mutually_exclusive_group()
    destination.add_argument('--output', type=Path, metavar='NOVO_HTML')
    destination.add_argument('--verify', type=Path, metavar='HTML')
    args = parser.parse_args(argv)
    try:
        data, outcome = build(args.source, args.kind, synthetic=args.synthetic,
                              before=args.before, after=args.after)
        if args.verify is not None:
            if read_regular_file(args.verify, MAX_VIEW_BYTES) != data:
                return report_error('A vista difere do cálculo com estas entradas.', 2)
            note = (' Há divergências na reabertura.' if outcome else '')
            status = write_output(('Vista A2 reproduzida.' + note + '\n').encode('utf-8'))
        else:
            status = publish(data, args.output)
    except OSError:
        return report_error('Falha de leitura local.', 1)
    except (ValueError, KeyError, TypeError, RecursionError, OverflowError):
        return report_error('Exportação inválida ou descrições de fila incompatíveis.', 2)
    return status or outcome


if __name__ == '__main__':
    exit_cli(main())
