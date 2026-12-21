# F01.1 — materiais do viewer e exclusões OpenMM

A [alternativa com Sass direto](F01-VIEWER.md) exclui a cadeia que introduz varint e @bufbuild/protobuf. Os números da seleção de 198 pacotes abaixo continuam a descrever os planos vigentes.

Consultar o [índice de avisos e as limitações da projeção](F01-VIEWER.md).

Base `8a5f08b179afd67fee533c54efd2ff5f62635c7d`, reservas [#7913735726](https://github.com/croquete1/BioLab-Workbench/issues/7#issuecomment-7913735726), [#7913808196](https://github.com/croquete1/BioLab-Workbench/issues/7#issuecomment-7913808196) e [#7913903401](https://github.com/croquete1/BioLab-Workbench/issues/7#issuecomment-7913903401). Revisão técnica por agente — não independente. Observações de 2026-12-21. Nenhum pacote foi instalado, importado ou executado.

## Inventário npm completo

O [lock original](https://github.com/molstar/molstar/blob/1c8f9006168ce7a4d0e4fa590a4d413ec13eead7/package-lock.json) tem 835 caminhos não raiz, 734 URLs e 734 integridades distintas. Conferidos em memória os 239 689 030 bytes comprimidos por SHA-512 antes de inspecionar os membros. Todos os nomes e versões batem com o lock após considerar os cinco aliases explícitos (dois react-is, string-width-cjs, strip-ansi-cjs e wrap-ansi-cjs). Para localizar package.json foi considerado o primeiro nível interior do arquivo. Nem todos os pacotes de tipos usam o prefixo package/.

A inspeção contou 17 251 membros regulares e 678 correspondências de nome de licença, aviso ou cópia. O filtro, sem distinção de caixa, procura no último segmento LICENSE, LICENCE, COPYING ou NOTICE com sufixo opcional iniciado por ponto, hífen ou sublinhado. Em 59 arquivos não houve correspondência. A ausência pelo filtro não exclui avisos no código ou README. O hash SHA-256 do array de pares URL e lista de pares caminho/SHA-256 dos avisos é `658b8819c47a9d2712cbdaf4fea9b9c9939155ed4c66bfd18794b2683369e57f`, ordenando URLs e caminhos e usando JSON ASCII compacto.

A chave license ausente na lock em glob2base 0.0.12 e union 0.5.0 também está ausente no manifesto publicado. Ambos incluem package/LICENSE com texto permissivo. SHA-256 respetivos `53800a5812633becf5933cc1a676f9b1313e5a441c3d9f6416898023b678bb0a` e `ce5a6467d5e685e6c6ce90ea94dd5764ce16aa5b0332803c1f0411e6cc682d36`. Nenhum integra a seleção abaixo.

## Projeção candidata para Mol* 5.14.0

A partir do lock original com SHA-256 fixado, o modo viewer-lock gera dois documentos para uma área de dependências separada. Preservar o manifesto original do viewer. Não substituir silenciosamente o lock aprovado. A escolha de 13 raízes cruza os imports do [script de build](https://github.com/molstar/molstar/blob/1c8f9006168ce7a4d0e4fa590a4d413ec13eead7/scripts/build.mjs) com o [mapa de fontes](F01-MOLSTAR.md). Percorrer dependências diretas, opcionais e peers instalados, preferindo o caminho aninhado mais próximo. Rejeitar dependências obrigatórias ausentes. Preservar as versões e os SRI, retirando apenas a classificação dev dos pacotes selecionados.

| Resultado | Evidência |
|---|---|
| package.json | 338 bytes, SHA-256 `017f5e7fe61e3e4abd8c76da903506b59f28f9683641f96b381aeae803b3889f` |
| package-lock.json | 82 916 bytes, SHA-256 `d40889eefb7590de4895c59fe31cdea8464ca9fa3fcdd9c9f3fba55028177ef0` |
| Fecho estático | 198 caminhos, 197 nomes, os 78 candidatos do mapa incluídos. Nenhum dos nove caminhos glob/minimatch sinalizados no lock original. Os findings originais continuam registados. |
| Resolução offline | Node 24.22.3 e npm 12.2.3. Arborist loadVirtual e buildIdealTree deram 199 entradas incluindo a raiz, zero arestas inválidas e zero diferenças de integridade. |
| Simulação em Windows | npm ci com dry-run, offline, ignore-scripts, no-audit e no-fund, cache temporária vazia. Linux x64 glibc planeou 147 pacotes, Windows x64 145. Não foi criado node_modules. A simulação Linux ainda inclui variantes musl de Sass e Parcel. Rever a lista final antes do staging. |
| Avisos conhecidos | Para os 198 pares, nenhuma correspondência devolvida pelo [OSV](https://api.osv.dev/v1/querybatch) e pelo [registo npm](https://registry.npmjs.org/-/npm/v1/security/advisories/bulk) na data da análise. Sem inferir ausência de vulnerabilidades ou cobertura de código compilado. |

Os hashes dos documentos usam JSON ASCII ordenado por chave, sem espaços separadores nem LF final. A verificação adicional dos 198 arquivos confirmou o inventário de 20 207 bytes, SHA-256 `45c94349fd92a4a7802aed38e97463a1648b47eb960f5506d0461c16a49d41ba`. A medição do lock integral não substitui a da seleção. A seleção continua a incluir esbuild e @parcel/watcher com scripts de instalação declarados. Manter esses scripts desativados. A simulação não demonstra que o viewer compile ou funcione. Rever a projeção, fixá-la num novo plano após aceitação e comparar o metafile efetivo antes de considerar a integração.

### Avisos da seleção

A seleção declara 191 MIT, duas Apache-2.0, uma combinação Apache-2.0 AND BSD-3-Clause, uma ISC, uma Python-2.0, uma BSD-3-Clause e uma 0BSD. Entre os arquivos sem ficheiro separado identificado, permanecem na projeção as 26 variantes @esbuild, sass-embedded-all-unknown, sass-embedded-unknown-all, @bufbuild/protobuf e varint (30 no total). Os dois pacotes Sass partilham o gitHead do pacote principal e a [licença do repositório](https://github.com/sass/embedded-host-node/blob/6a4b569e4b2f098dab342df7084a7fbd2a754ae1/LICENSE) coincide com a do arquivo principal. Esta correspondência não determina os direitos de distribuição.

- Os pacotes Linux e Windows x64 de esbuild 0.28.2 indicam o mesmo gitHead. O [texto de origem](https://github.com/evanw/esbuild/blob/609683d892977362a0f99026cb74b96263d728a9/LICENSE.md) tem SHA-256 `b40ec5baec7bb34fa5b1c09521fa3cd52d5fad7adafed74932a2010d3612a681`. Verificar componentes incorporados nos binários em separado.
- Para @bufbuild/protobuf 2.17.0, [LICENSE](https://github.com/bufbuild/protobuf-es/blob/01a8c3b7c95d17758c641b2b9e8ee2f14a3ee9d7/LICENSE) tem SHA-256 `c04b4216f1cd4c5a4f7fb2f2a1b0ae70d847e9e0cac7c9dee9bf8cc03177c449`. Os ficheiros dist/cjs/wire/varint.js e dist/esm/wire/varint.js incluem atribuição Google e condições de redistribuição. Preservar ambas as origens.
- O pacote independente varint 6.0.0 declara MIT no [README](https://github.com/chrisdickinson/varint/blob/7fc8829334c20c4c0e246e3b473c1eb1c03ebbf9/README.md). O filtro não encontrou texto completo nesse pacote. Confirmar a atribuição e o aviso aplicável ou excluir a dependência com prova de equivalência.

## Exclusão de recursos OpenMM

O [índice local](f01-openmm-exclusions.json) contém só metadados dos 97 caminhos de [app/data](https://github.com/openmm/openmm/tree/b399af4725573963b46d6c1083fdcf7a37615857/wrappers/python/openmm/app/data), 89 blobs distintos. A árvore GitHub recursiva não estava truncada. Os tamanhos declarados somam 62 377 428 bytes. Não foram descarregados estes recursos.

O modo openmm-blob compara um ficheiro regular por vez com o índice fixado por SHA-256. A identidade Git do conteúdo é usada exclusivamente para rejeição. A comparação deteta cópias exatas renomeadas. Não deteta conteúdo modificado, compactado, incorporado noutro ficheiro ou convertido. Exigir também a verificação de caminhos, a lista positiva da distribuição, a proibição de links e a revisão de proveniência. Ainda não há distribuição própria a avaliar.

## Verificação offline

Executar `python -m scripts.f01_materials MODO` com stdin binário. O resultado distingue a observação da autorização. Erros devolvem código diferente de zero.

| Modo | Entrada |
|---|---|
| npm-archive | Bytes de um tgz. Recolher o campo observation de cada saída. |
| npm-set | Array JSON das 734 observações, uma por arquivo distinto. Confere a contagem, o total e o digest da lista ordenada de pares SRI e tamanho. A origem das medições tem de ser confiável. |
| viewer-set | Array das 198 medições exclusivas da projeção. Verifica os 198 929 177 bytes e o hash dos pares SRI/tamanho. O campo archive_inventory da observação, codificado em ASCII sem acrescentar LF, é a entrada viewer-inputs/archive-inventory do plano v2. |
| viewer-lock | Bytes do lock original, sem recodificação. A saída contém os dois documentos candidatos em observation. |
| openmm-blob | Bytes de um membro regular já delimitado, até 512 MiB. Correspondência bloqueada devolve erro. |

Testar com `python -m unittest tests.test_f01_materials tests.test_f01_build_plan`. Estes controlos complementam os [planos de preparação](F01-BUILDS.md). A integração no produtor, o isolamento real, as assinaturas finais e a execução continuam pendentes.
