# Mol* 5.14.0 — fontes do visualizador

F01.1, [reserva](https://github.com/croquete1/BioLab-Workbench/issues/7#issuecomment-7911772297). Revisão documental por agente, não independente.

Das 1 552 entradas do mapa JS do viewer, a comparação cobre 302 pares distintos de pacote e caminho de terceiros (78 nomes). Para 301 há igualdade byte a byte com ficheiros publicados. A fonte restante coincide com conteúdo incorporado em mapas do próprio pacote.

## Reprodução sem instalação

1. Validar o [tarball](https://registry.npmjs.org/molstar/-/molstar-5.14.0.tgz) pelo SRI do [dossier](F01-DISTRIBUTIONS.md). Em `package/build/viewer/`, os SHA-256 são `53792e6a36f2fa219bf16d860737ccbaac89a14a7faf5c343797024e74f34ac4` para molstar.js e `8cfbd3b9dd3b3887e68c6cabc6470957aa44ab846921bf55f94521216f2b9498` para molstar.js.map.
2. Emparelhar sources e sourcesContent por índice. Após o último node_modules/, separar nome (incluindo âmbito) e caminho. Para cada nome comparar todos os candidatos da [lock fixada](https://github.com/molstar/molstar/blob/1c8f9006168ce7a4d0e4fa590a4d413ec13eead7/package-lock.json). Validar os 80 arquivos NPM por integrity SHA-512 antes de ler em memória.
3. Comparar UTF-8 sem normalizar com o ficheiro sob package/. Contar uma vez por caminho e candidato. Registar licença declarada na lock e nomes de ficheiros LICENSE, LICENCE, NOTICE ou COPYING na raiz, sem distinção de caixa e com extensão opcional.
4. Apenas escape-string-regexp 5.0.0 coincide entre os três candidatos desse nome. Para inline-style-parser 0.2.9 falta index.js na raiz. O conteúdo de ../index.js coincide em sourcesContent dos quatro mapas cjs/index.js.map, esm/index.mjs.map, dist/inline-style-parser.js.map e dist/inline-style-parser.min.js.map.

## Limites e avisos

O bloco Bundled license information de molstar.js identifica duas entradas React, uma Scheduler, uma React DOM e uma Immutable. Não demonstra cobertura dos restantes avisos. Rever textos, atribuições e recursos antes de distribuir. O mapa pode conter fontes transformadas ou partilhadas entre versões. A comparação não autentica o build, não prova versões instaladas nem cobre CSS, imagens ou código ausente do mapa. Mantêm-se os bloqueios de integração e execução.

| Caminho na lock | Versão candidata | Licença | Iguais / caminhos diretos avaliados | Ficheiros na raiz |
|---|---|---|---|---|
| `node_modules/@ungap/structured-clone` | 1.4.0 | ISC | 3/3 | LICENSE |
| `node_modules/bail` | 2.0.2 | MIT | 1/1 | license |
| `node_modules/ccount` | 2.0.1 | MIT | 1/1 | license |
| `node_modules/comma-separated-tokens` | 2.0.3 | MIT | 1/1 | license |
| `node_modules/decode-named-character-reference` | 1.3.0 | MIT | 1/1 | license |
| `node_modules/escape-string-regexp` | 4.0.0 | MIT | 0/1 | license |
| `node_modules/estree-util-is-identifier-name` | 3.0.0 | MIT | 1/1 | license |
| `node_modules/extend` | 3.0.2 | MIT | 1/1 | LICENSE |
| `node_modules/fp-ts` | 2.16.11 | MIT | 5/5 | LICENSE |
| `node_modules/hast-util-to-jsx-runtime` | 2.3.7 | MIT | 1/1 | license |
| `node_modules/hast-util-whitespace` | 3.0.0 | MIT | 1/1 | license |
| `node_modules/html-url-attributes` | 3.0.1 | MIT | 1/1 | license |
| `node_modules/immutable` | 5.2.1 | MIT | 1/1 | LICENSE |
| `node_modules/inline-style-parser` | 0.2.9 | MIT | 0/1 | LICENSE |
| `node_modules/io-ts` | 2.2.22 | MIT | 1/1 | LICENSE |
| `node_modules/is-plain-obj` | 4.1.0 | MIT | 1/1 | license |
| `node_modules/longest-streak` | 3.1.0 | MIT | 1/1 | license |
| `node_modules/markdown-table` | 3.1.0 | MIT | 1/1 | license |
| `node_modules/mdast-util-find-and-replace` | 3.0.5 | MIT | 1/1 | license |
| `node_modules/mdast-util-find-and-replace/node_modules/escape-string-regexp` | 5.0.0 | MIT | 1/1 | license |
| `node_modules/mdast-util-from-markdown` | 2.1.0 | MIT | 1/1 | license |
| `node_modules/mdast-util-gfm` | 3.1.0 | MIT | 1/1 | license |
| `node_modules/mdast-util-gfm-autolink-literal` | 2.1.2 | MIT | 1/1 | license |
| `node_modules/mdast-util-gfm-footnote` | 2.1.0 | MIT | 1/1 | license |
| `node_modules/mdast-util-gfm-strikethrough` | 2.0.1 | MIT | 1/1 | license |
| `node_modules/mdast-util-gfm-table` | 2.0.1 | MIT | 1/1 | license |
| `node_modules/mdast-util-gfm-task-list-item` | 2.0.1 | MIT | 1/1 | license |
| `node_modules/mdast-util-phrasing` | 4.1.0 | MIT | 1/1 | license |
| `node_modules/mdast-util-to-hast` | 13.2.2 | MIT | 28/28 | license |
| `node_modules/mdast-util-to-markdown` | 2.2.6 | MIT | 39/39 | license |
| `node_modules/mdast-util-to-string` | 4.0.0 | MIT | 1/1 | license |
| `node_modules/micromark` | 4.0.3 | MIT | 9/9 | license |
| `node_modules/micromark-core-commonmark` | 2.0.4 | MIT | 23/23 | license |
| `node_modules/micromark-extension-gfm` | 3.0.0 | MIT | 1/1 | license |
| `node_modules/micromark-extension-gfm-autolink-literal` | 2.1.0 | MIT | 1/1 | license |
| `node_modules/micromark-extension-gfm-footnote` | 2.1.0 | MIT | 1/1 | license |
| `node_modules/micromark-extension-gfm-strikethrough` | 2.1.0 | MIT | 1/1 | license |
| `node_modules/micromark-extension-gfm-table` | 2.1.2 | MIT | 3/3 | license |
| `node_modules/micromark-extension-gfm-task-list-item` | 2.1.0 | MIT | 1/1 | license |
| `node_modules/micromark-factory-destination` | 2.0.1 | MIT | 1/1 | license |
| `node_modules/micromark-factory-label` | 2.0.1 | MIT | 1/1 | license |
| `node_modules/micromark-factory-space` | 2.1.0 | MIT | 1/1 | license |
| `node_modules/micromark-factory-title` | 2.0.1 | MIT | 1/1 | license |
| `node_modules/micromark-factory-whitespace` | 2.0.1 | MIT | 1/1 | license |
| `node_modules/micromark-util-character` | 2.1.1 | MIT | 1/1 | license |
| `node_modules/micromark-util-chunked` | 2.0.1 | MIT | 1/1 | license |
| `node_modules/micromark-util-classify-character` | 2.0.1 | MIT | 1/1 | license |
| `node_modules/micromark-util-combine-extensions` | 2.0.1 | MIT | 1/1 | license |
| `node_modules/micromark-util-decode-numeric-character-reference` | 2.0.2 | MIT | 1/1 | license |
| `node_modules/micromark-util-decode-string` | 2.0.1 | MIT | 1/1 | license |
| `node_modules/micromark-util-edit-map` | 1.0.0 | MIT | 1/1 | license |
| `node_modules/micromark-util-html-tag-name` | 2.0.1 | MIT | 1/1 | license |
| `node_modules/micromark-util-normalize-identifier` | 2.0.1 | MIT | 1/1 | license |
| `node_modules/micromark-util-resolve-all` | 2.0.1 | MIT | 1/1 | license |
| `node_modules/micromark-util-sanitize-uri` | 2.0.1 | MIT | 1/1 | license |
| `node_modules/micromark-util-subtokenize` | 2.1.0 | MIT | 2/2 | license |
| `node_modules/mutative` | 1.3.0 | MIT | 25/25 | LICENSE |
| `node_modules/property-information` | 7.2.0 | MIT | 18/18 | license |
| `node_modules/react` | 18.3.1 | MIT | 4/4 | LICENSE |
| `node_modules/react-dom` | 18.3.1 | MIT | 3/3 | LICENSE |
| `node_modules/react-markdown` | 10.1.0 | MIT | 1/1 | license |
| `node_modules/remark-gfm` | 4.0.1 | MIT | 1/1 | license |
| `node_modules/remark-parse` | 11.0.0 | MIT | 1/1 | license |
| `node_modules/remark-rehype` | 11.1.2 | MIT | 1/1 | license |
| `node_modules/rxjs` | 7.8.2 | Apache-2.0 | 69/69 | LICENSE.txt |
| `node_modules/scheduler` | 0.23.2 | MIT | 2/2 | LICENSE |
| `node_modules/space-separated-tokens` | 2.0.2 | MIT | 1/1 | license |
| `node_modules/stack-utils/node_modules/escape-string-regexp` | 2.0.0 | MIT | 0/1 | license |
| `node_modules/style-to-object` | 2.0.2 | MIT | 1/1 | LICENSE |
| `node_modules/trim-lines` | 3.0.1 | MIT | 1/1 | license |
| `node_modules/trough` | 2.2.0 | MIT | 1/1 | license |
| `node_modules/tslib` | 2.9.1 | 0BSD | 1/1 | LICENSE.txt |
| `node_modules/unified` | 11.0.5 | MIT | 2/2 | license |
| `node_modules/unist-util-is` | 6.0.1 | MIT | 1/1 | license |
| `node_modules/unist-util-position` | 5.0.0 | MIT | 1/1 | license |
| `node_modules/unist-util-stringify-position` | 4.0.0 | MIT | 1/1 | license |
| `node_modules/unist-util-visit` | 5.2.0 | MIT | 1/1 | license |
| `node_modules/unist-util-visit-parents` | 6.1.0 | MIT | 1/1 | license |
| `node_modules/vfile` | 6.0.3 | MIT | 5/5 | license |
| `node_modules/vfile-message` | 4.0.4 | MIT | 1/1 | license |
