# Mol* 5.14.0 — fontes do visualizador

Correção posterior — os 78 pacotes não abrangem as seis fontes webpack://HME/ do [codificador MP4](VIEWER.md#mol-5140--perfil-de-teste-jscss).

F01.1, [reserva](https://github.com/croquete1/BioLab-Workbench/issues/7#issuecomment-7911772297). Revisão documental por agente, não independente.

Das 1 552 entradas do mapa JS do viewer, a comparação cobre 302 pares distintos de pacote e caminho de terceiros (78 nomes). Para 301 há igualdade byte a byte com ficheiros publicados. A fonte restante coincide com conteúdo incorporado em mapas do próprio pacote.

## Reprodução sem instalação

1. Validar o [tarball](https://registry.npmjs.org/molstar/-/molstar-5.14.0.tgz) pelo SRI do [dossier](DISTRIBUTIONS.md). Em `package/build/viewer/`, os SHA-256 são `53792e6a36f2fa219bf16d860737ccbaac89a14a7faf5c343797024e74f34ac4` para molstar.js e `8cfbd3b9dd3b3887e68c6cabc6470957aa44ab846921bf55f94521216f2b9498` para molstar.js.map.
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

## Impressões digitais dos avisos candidatos

Foram encontrados 78 ficheiros com 26 hashes distintos. A igualdade de textos não dispensa identificar cada pacote abrangido. Para cada nome, selecionar o candidato com conteúdo coincidente, incluindo a correspondência indireta de inline-style-parser. Repetir a pesquisa de nomes de licença em todas as subpastas. Os hashes SHA-256 referem-se aos bytes originais sem conversão de fim de linha. Um ficheiro com outro nome ou uma atribuição no próprio código pode escapar a este filtro. A lista serve para conferir os textos antes da revisão de distribuição.

Dos 78 textos, 75 contêm a expressão MIT License nos primeiros 35 caracteres após normalização. Os restantes correspondem aos candidatos @ungap/structured-clone (ISC), rxjs (Apache-2.0) e tslib (0BSD declarado na lock). É uma triagem de títulos, sem classificação jurídica automática.

Nenhum dos 26 textos distintos foi encontrado integralmente como substring de molstar.js nem do bloco final de licenças, após descodificar UTF-8, converter para minúsculas, reduzir sequências de espaços em branco a um espaço e aparar os extremos. Prefixos de comentários, escapes e reformatação podem impedir a correspondência. Não inferir incumprimento. Para uma distribuição futura, preparar os textos completos por pacote, conservar atribuições e confrontar o conjunto com o manifesto do build efetivo.

| Pacote | Caminho relativo | Bytes | SHA-256 |
|---|---|---:|---|
| @ungap/structured-clone | LICENSE | 765 | dc6d4961d8b6ee747231582ae9c53ce1d66bf76bc9f5a28f554c0e97210953bf |
| bail | license | 1099 | 63cb98b3f6abfb3c3592c16f88253c1bdc834087bf52671e8ce5609e4eb693cf |
| ccount | license | 1099 | 63cb98b3f6abfb3c3592c16f88253c1bdc834087bf52671e8ce5609e4eb693cf |
| comma-separated-tokens | license | 1099 | ca4662cb5d1b738fbe5350c0d5485ba11773b4b7208974082ae6e129a52d631d |
| decode-named-character-reference | license | 1094 | dd1081884a92952802f4803110a6bb543acea9a814c786d58605b4c1219b5ebb |
| estree-util-is-identifier-name | license | 1099 | 536804b3adbff17dbbb9ed0d2bf9655b78f07640278581e37e3d7475282d5e61 |
| extend | LICENSE | 1081 | 97af7428f93afbab9bf79cd09254da1357161794f4255eb1b4599f04dd2d2e7c |
| fp-ts | LICENSE | 1077 | 8a505a21f380e0eace06a8071900fce03dc93da017b01cb42853ffb97fc67be3 |
| hast-util-to-jsx-runtime | license | 1094 | dd1081884a92952802f4803110a6bb543acea9a814c786d58605b4c1219b5ebb |
| hast-util-whitespace | license | 1099 | ca4662cb5d1b738fbe5350c0d5485ba11773b4b7208974082ae6e129a52d631d |
| html-url-attributes | license | 1070 | e18cf5173e928f808f0cd208097fee8fbec9d28fc0255213938e4c559e29ff58 |
| immutable | LICENSE | 1099 | 784fd7232e106901065a329b285ff9ba9ad98ff08ac1932b45b53a0b954974c5 |
| inline-style-parser | LICENSE | 1098 | 395c95f20598da653ff1eb1cb9d74947c7fac689697147f1d192fd0242a0e635 |
| io-ts | LICENSE | 1069 | 52f370a37c4d388559a2e7743e16300ec6cf570f1a3f47ce39b05a0c11041352 |
| is-plain-obj | license | 1117 | 5c932d88256b4ab958f64a856fa48e8bd1f55bc1d96b8149c65689e0c61789d3 |
| longest-streak | license | 1106 | 9f084fac69d8cf1e6ce983ba5a3499c7695ed74a26ec625c38f0fd19fddd5e10 |
| markdown-table | license | 1094 | dd1081884a92952802f4803110a6bb543acea9a814c786d58605b4c1219b5ebb |
| mdast-util-find-and-replace | license | 1094 | dd1081884a92952802f4803110a6bb543acea9a814c786d58605b4c1219b5ebb |
| escape-string-regexp | license | 1117 | 5c932d88256b4ab958f64a856fa48e8bd1f55bc1d96b8149c65689e0c61789d3 |
| mdast-util-from-markdown | license | 1094 | dd1081884a92952802f4803110a6bb543acea9a814c786d58605b4c1219b5ebb |
| mdast-util-gfm | license | 1094 | dd1081884a92952802f4803110a6bb543acea9a814c786d58605b4c1219b5ebb |
| mdast-util-gfm-autolink-literal | license | 1094 | dd1081884a92952802f4803110a6bb543acea9a814c786d58605b4c1219b5ebb |
| mdast-util-gfm-footnote | license | 1094 | dd1081884a92952802f4803110a6bb543acea9a814c786d58605b4c1219b5ebb |
| mdast-util-gfm-strikethrough | license | 1094 | dd1081884a92952802f4803110a6bb543acea9a814c786d58605b4c1219b5ebb |
| mdast-util-gfm-table | license | 1094 | dd1081884a92952802f4803110a6bb543acea9a814c786d58605b4c1219b5ebb |
| mdast-util-gfm-task-list-item | license | 1094 | dd1081884a92952802f4803110a6bb543acea9a814c786d58605b4c1219b5ebb |
| mdast-util-phrasing | license | 1150 | b6d1a4e1831b177acc96f22a817d4f0f4c18419355badc3125754445fc69e3a7 |
| mdast-util-to-hast | license | 1094 | dd1081884a92952802f4803110a6bb543acea9a814c786d58605b4c1219b5ebb |
| mdast-util-to-markdown | license | 1094 | dd1081884a92952802f4803110a6bb543acea9a814c786d58605b4c1219b5ebb |
| mdast-util-to-string | license | 1099 | 63cb98b3f6abfb3c3592c16f88253c1bdc834087bf52671e8ce5609e4eb693cf |
| micromark | license | 1094 | dd1081884a92952802f4803110a6bb543acea9a814c786d58605b4c1219b5ebb |
| micromark-core-commonmark | license | 1094 | dd1081884a92952802f4803110a6bb543acea9a814c786d58605b4c1219b5ebb |
| micromark-extension-gfm | license | 1099 | 536804b3adbff17dbbb9ed0d2bf9655b78f07640278581e37e3d7475282d5e61 |
| micromark-extension-gfm-autolink-literal | license | 1099 | 536804b3adbff17dbbb9ed0d2bf9655b78f07640278581e37e3d7475282d5e61 |
| micromark-extension-gfm-footnote | license | 1099 | 807a88522a850092aece49486207c17c313c4d5708ac276524840fe1caa0b0fa |
| micromark-extension-gfm-strikethrough | license | 1099 | 536804b3adbff17dbbb9ed0d2bf9655b78f07640278581e37e3d7475282d5e61 |
| micromark-extension-gfm-table | license | 1094 | dd1081884a92952802f4803110a6bb543acea9a814c786d58605b4c1219b5ebb |
| micromark-extension-gfm-task-list-item | license | 1099 | 536804b3adbff17dbbb9ed0d2bf9655b78f07640278581e37e3d7475282d5e61 |
| micromark-factory-destination | license | 1094 | dd1081884a92952802f4803110a6bb543acea9a814c786d58605b4c1219b5ebb |
| micromark-factory-label | license | 1094 | dd1081884a92952802f4803110a6bb543acea9a814c786d58605b4c1219b5ebb |
| micromark-factory-space | license | 1094 | dd1081884a92952802f4803110a6bb543acea9a814c786d58605b4c1219b5ebb |
| micromark-factory-title | license | 1094 | dd1081884a92952802f4803110a6bb543acea9a814c786d58605b4c1219b5ebb |
| micromark-factory-whitespace | license | 1094 | dd1081884a92952802f4803110a6bb543acea9a814c786d58605b4c1219b5ebb |
| micromark-util-character | license | 1094 | dd1081884a92952802f4803110a6bb543acea9a814c786d58605b4c1219b5ebb |
| micromark-util-chunked | license | 1094 | dd1081884a92952802f4803110a6bb543acea9a814c786d58605b4c1219b5ebb |
| micromark-util-classify-character | license | 1094 | dd1081884a92952802f4803110a6bb543acea9a814c786d58605b4c1219b5ebb |
| micromark-util-combine-extensions | license | 1094 | dd1081884a92952802f4803110a6bb543acea9a814c786d58605b4c1219b5ebb |
| micromark-util-decode-numeric-character-reference | license | 1094 | dd1081884a92952802f4803110a6bb543acea9a814c786d58605b4c1219b5ebb |
| micromark-util-decode-string | license | 1094 | dd1081884a92952802f4803110a6bb543acea9a814c786d58605b4c1219b5ebb |
| micromark-util-edit-map | license | 1094 | dd1081884a92952802f4803110a6bb543acea9a814c786d58605b4c1219b5ebb |
| micromark-util-html-tag-name | license | 1094 | dd1081884a92952802f4803110a6bb543acea9a814c786d58605b4c1219b5ebb |
| micromark-util-normalize-identifier | license | 1094 | dd1081884a92952802f4803110a6bb543acea9a814c786d58605b4c1219b5ebb |
| micromark-util-resolve-all | license | 1094 | dd1081884a92952802f4803110a6bb543acea9a814c786d58605b4c1219b5ebb |
| micromark-util-sanitize-uri | license | 1094 | dd1081884a92952802f4803110a6bb543acea9a814c786d58605b4c1219b5ebb |
| micromark-util-subtokenize | license | 1094 | dd1081884a92952802f4803110a6bb543acea9a814c786d58605b4c1219b5ebb |
| mutative | LICENSE | 1068 | 8f0bab26b1edc2caedf89b889ef80305d660d876d240fba8ffb26b7acdfeab18 |
| property-information | license | 1101 | 5d0698266086f217bb11ea0499d33453e401fe479fb9126ad04e625e63d3557b |
| react | LICENSE | 1086 | 52412d7bc7ce4157ea628bbaacb8829e0a9cb3c58f57f99176126bc8cf2bfc85 |
| react-dom | LICENSE | 1086 | 52412d7bc7ce4157ea628bbaacb8829e0a9cb3c58f57f99176126bc8cf2bfc85 |
| react-markdown | license | 1079 | f6196c64e144f9a6fa9154c3a80bc8b89615a9567934b83a8951879f06ba2aef |
| remark-gfm | license | 1094 | dd1081884a92952802f4803110a6bb543acea9a814c786d58605b4c1219b5ebb |
| remark-parse | license | 1099 | 413654b0a78b98661dce96d2aff2e4d075603d220b8483e28b1aa010ccc138b4 |
| remark-rehype | license | 1094 | dd1081884a92952802f4803110a6bb543acea9a814c786d58605b4c1219b5ebb |
| rxjs | LICENSE.txt | 11064 | 81c407ac717813b0e3795402960e04003c7bba8ba59b621624707028531c9ade |
| scheduler | LICENSE | 1086 | 52412d7bc7ce4157ea628bbaacb8829e0a9cb3c58f57f99176126bc8cf2bfc85 |
| space-separated-tokens | license | 1099 | ca4662cb5d1b738fbe5350c0d5485ba11773b4b7208974082ae6e129a52d631d |
| style-to-object | LICENSE | 1110 | 896c9fd6b5fc48ac31800b9d29a6e3ffcb0c2d534ed077ebfa5c2fa388cc38b7 |
| trim-lines | license | 1106 | 9f084fac69d8cf1e6ce983ba5a3499c7695ed74a26ec625c38f0fd19fddd5e10 |
| trough | license | 1099 | 6c03fd41cfd7c92d8aa8a2fa521b94b2683f059123281dcf921ddea9216b6254 |
| tslib | LICENSE.txt | 655 | 210b19e543130388c68654b7497e967119ce17145f66ab7d85688fbd70f08751 |
| unified | license | 1099 | 05811400116ed61f1a7693b78fe8ca6598c155a12f3978e609db4df648a4cb3d |
| unist-util-is | license | 1099 | 82974dbf2639d13edab95c32ed9cb6c0867ede272cd2e07ce47ce8548fe55c05 |
| unist-util-position | license | 1099 | 63cb98b3f6abfb3c3592c16f88253c1bdc834087bf52671e8ce5609e4eb693cf |
| unist-util-stringify-position | license | 1099 | ca4662cb5d1b738fbe5350c0d5485ba11773b4b7208974082ae6e129a52d631d |
| unist-util-visit | license | 1094 | dd1081884a92952802f4803110a6bb543acea9a814c786d58605b4c1219b5ebb |
| unist-util-visit-parents | license | 1094 | dd1081884a92952802f4803110a6bb543acea9a814c786d58605b4c1219b5ebb |
| vfile | license | 1099 | 05811400116ed61f1a7693b78fe8ca6598c155a12f3978e609db4df648a4cb3d |
| vfile-message | license | 1094 | dd1081884a92952802f4803110a6bb543acea9a814c786d58605b4c1219b5ebb |

## Recursos visuais

Os oito identificadores Git calculados sobre os bytes do tarball (SHA-1 do cabeçalho de blob e conteúdo) coincidem com os da [árvore fixada](https://github.com/molstar/molstar/tree/1c8f9006168ce7a4d0e4fa590a4d413ec13eead7/src). O ícone vem de src/apps/viewer. As imagens vêm de src/extensions/backgrounds, em images e skyboxes/nebula.

| Ficheiro | Blob |
|---|---|
| favicon.ico | 8b601ae0478b944252f69e178b7d4df3467f1b6b |
| cells.jpg | 3502c798c5d012acd67640ca8cbbb2341014c71f |
| nebula_back6.jpg | 4e2f0fd8d977272a4bc2af9cf982fe866eb52186 |
| nebula_bottom4.jpg | 2be6e805e2ea0103230cf51637218e115cf0a76d |
| nebula_front5.jpg | e9c0674db6f28f3d0fa02421e473517790d51f2d |
| nebula_left2.jpg | 810037b66dc4601b24b1b1b9adf514f626247b6c |
| nebula_right1.jpg | 059d46bf8e7d8d18ce12259679f0c53ad4a5dc27 |
| nebula_top3.jpg | 831b81964a253fbbd08b0ba3aad74100ce55fad1 |

O [código da extensão](https://github.com/molstar/molstar/blob/1c8f9006168ce7a4d0e4fa590a4d413ec13eead7/src/extensions/backgrounds/index.ts) atribui cells.jpg ao [registo NCI 2304](https://visualsonline.cancer.gov/details.cfm?imageid=2304) e declara domínio público. Para a nebulosa identifica a ferramenta Spacescape. Estas declarações não demonstram os termos de cada derivado. Manter os oito recursos fora da proposta de redistribuição até confirmar os direitos e testar o viewer sem referências quebradas.
