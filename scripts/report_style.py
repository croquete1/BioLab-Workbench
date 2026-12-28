"""Estilos fixos das vistas locais. Cada HTML inclui o CSS e funciona sem rede."""

# O caderno abre diretamente do disco. O teste de paridade protege a cópia
# incorporada, sem exigir ao gerador ou ao navegador a leitura de outro ficheiro.
BASE = """:root {
  --space-1: .25rem;
  --space-2: .5rem;
  --space-3: .75rem;
  --space-4: 1rem;
  --space-6: 1.5rem;
  --page: 76rem;
  --gutter: var(--space-4);
  --inset: var(--space-4);
  --gap: var(--space-4);
  --radius: .5rem;
  --control: 2.75rem;
  --canvas: #f3f5f7;
  --surface: #fff;
  --ink: #172433;
  --muted: #435366;
  --line: #cbd6df;
  --edge: 1px solid var(--line);
  --accent: #00675e;
  --tint: #e4f4f0;
  --focus: #155eca;
  --warning: #94600b;
  --notice: #fff8e9;
}
*, *::before, *::after { box-sizing: border-box; }
body {
  margin: 0;
  border-top: var(--space-1) solid var(--accent);
  background: var(--canvas);
  color: var(--ink);
  overflow-wrap: anywhere;
}
body > header, body > main, body > footer {
  max-width: var(--page);
  margin-inline: auto;
  padding-inline: var(--gutter);
}
h1, h2, h3, p, pre, dl, ul { margin-block: 0; }
header > * + *, article > * + * { margin-top: var(--space-2); }
header > .notice { margin-top: var(--space-4); }
.notice {
  padding: var(--space-3) var(--inset);
  color: var(--ink);
  background: var(--notice);
  border-left: var(--space-1) solid var(--warning);
  border-radius: var(--space-1);
}
section {
  min-width: 0;
  padding: var(--inset);
  background: var(--surface);
  border: var(--edge);
  border-radius: var(--radius);
  scroll-margin-block: var(--space-3);
}
section > * + * { margin-top: var(--space-3); }
a, summary, input, textarea, select, button { scroll-margin-block: var(--space-2); }
:focus-visible, main:focus, section:focus {
  outline: 3px solid var(--focus);
  outline-offset: 3px;
}
main:focus { outline-offset: -3px; }
footer { color: var(--muted); padding-bottom: var(--space-6); }
@media (max-width: 30rem) {
  :root { --gutter: var(--space-3); --inset: var(--space-3); --gap: var(--space-3); }
}
@media (forced-colors: active) {
  :root { --line: CanvasText; --focus: Highlight; }
}"""

REPORT = BASE + """
body { font: 1rem/1.6 system-ui, sans-serif; }
header { padding-top: var(--space-6); }
main { padding-block: var(--gap); }
main > * + * { margin-top: var(--gap); }
a { color: var(--accent); text-underline-offset: .15em; }
body > a[href="#conteudo"] {
  position: absolute;
  z-index: 1;
  top: var(--space-2);
  left: calc(var(--gutter) + max(0px, (100% - var(--page)) / 2));
  max-width: calc(100% - 2 * var(--gutter));
  padding: var(--space-2) var(--space-3);
  background: var(--surface);
  transform: translateY(-200%);
}
body > a[href="#conteudo"]:focus { transform: none; }
nav ul {
  display: flex;
  flex-wrap: wrap;
  gap: var(--space-2) var(--space-4);
  align-items: center;
  padding: 0;
  list-style: none;
}
nav {
  margin-top: var(--space-3);
  padding-bottom: var(--space-2);
  border-bottom: var(--edge);
}
/* Ao receber foco, uma ligação já visível pode ficar a 2 px da margem
   sem o navegador deslocar a página. Reservar espaço dentro do item para
   o contorno, sem mover as outras linhas nem fixar o menu ao ecrã. */
nav li { margin-block: calc(-1 * var(--space-2)); }
nav li::before, nav li::after {
  content: "";
  display: block;
  height: var(--space-2);
}
nav a:focus {
  position: sticky;
  inset-block: var(--space-2);
}
nav a, footer a, body > a[href="#conteudo"] {
  display: inline-flex;
  min-height: var(--control);
  align-items: center;
  padding-block: var(--space-2);
}
nav a:hover, footer a:hover { background: var(--tint); }
footer {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  justify-content: space-between;
  gap: var(--space-2) var(--space-4);
}
section:target { border-color: var(--accent); }
section > ul { padding-inline-start: var(--space-6); }
article, pre {
  padding: var(--space-3);
  border-radius: var(--radius);
  background: var(--canvas);
}
pre { white-space: pre-wrap; }
@media print {
  body { background: white; border: 0; color: black; }
  nav, footer a, body > a[href="#conteudo"] { display: none; }
  section { border: 0; padding: 0; }
  article { break-inside: avoid; }
  h1, h2, h3, caption { break-after: avoid; }
}"""

TABLES = REPORT + """
.table-scroll {
  overflow-x: auto;
  container-type: inline-size;
  scroll-margin-block: var(--space-3);
}
table { border-collapse: collapse; width: 100%; }
caption { text-align: left; font-weight: 600; padding-bottom: var(--space-2); }
.table-scroll caption { position: sticky; left: 0; max-width: 100cqi; }
th, td {
  text-align: left;
  vertical-align: top;
  border-bottom: var(--edge);
  padding: var(--space-2);
  overflow-wrap: anywhere;
}
thead th { background: var(--canvas); }
tbody tr:hover { background: var(--tint); }
@media screen {
  .table-scroll table {
    table-layout: fixed;
    min-width: calc(var(--columns) * var(--column-width, 8rem));
  }
  /* Mostrar colunas inteiras no início e no fim da deslocação. */
  @container (width < 40rem) {
    .table-scroll table { --column-width: 25cqi; }
  }
  @container (width < 32rem) {
    .table-scroll table { --column-width: calc(100cqi / 3); }
  }
  @container (width < 24rem) {
    .table-scroll table { --column-width: 50cqi; }
  }
}
@media print {
  .table-scroll { overflow: visible; container-type: normal; }
  .table-scroll caption { position: static; max-width: none; }
  tr { break-inside: avoid; }
}"""
