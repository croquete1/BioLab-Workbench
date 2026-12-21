# Mol* 5.14.0 — perfil de teste JS/CSS

F01.1, [reserva](https://github.com/croquete1/BioLab-Workbench/issues/7#issuecomment-7914817364) e [extensão](https://github.com/croquete1/BioLab-Workbench/issues/7#issuecomment-7914900911). Revisão técnica por agente, não independente.

## Dependência omitida

No mapa publicado, 1244 das 1552 fontes pertencem a src e 302 a node_modules (78 pacotes). As seis restantes usam `webpack://HME/`. Comparando os conteúdos de sourcesContent com os mapas do [arquivo npm 1.0.12](https://registry.npmjs.org/h264-mp4-encoder/-/h264-mp4-encoder-1.0.12.tgz) verificado pelo SRI do lock original, as seis coincidem com h264-mp4-encoder.node.js.map e duas com a variante web. O [registo de Mp4Export](https://github.com/molstar/molstar/blob/1c8f9006168ce7a4d0e4fa590a4d413ec13eead7/src/apps/viewer/extensions.ts) leva ao [import do codificador](https://github.com/molstar/molstar/blob/1c8f9006168ce7a4d0e4fa590a4d413ec13eead7/src/extensions/mp4-export/encoder.ts), ausente da projeção de 198 pacotes.

O pacote declara MIT, mas o README também refere minih264 em domínio público e libmp4v2 sob MPL 1.1. A licença declarada não resolve a redistribuição do conjunto. Manter o viewer completo bloqueado.

## Alternativa para revisão

A proposta limita o teste a JS/CSS. Retira os imports e registos de MP4 e fundos e os imports de HTML e favicon na [entrada](https://github.com/molstar/molstar/blob/1c8f9006168ce7a4d0e4fa590a4d413ec13eead7/src/apps/viewer/index.ts). Não altera o produto instalado. Não demonstra equivalência funcional nem ausência de recursos incorporados.

Usar stdin binário sem conversão de texto. Cada comando lê um ficheiro separado.

~~~text
python -m scripts.f01_viewer --patch src/apps/viewer/extensions.ts
python -m scripts.f01_viewer --patch src/apps/viewer/index.ts
python -m scripts.f01_viewer --lock
python -m scripts.f01_viewer --notice node_modules/react
python -m scripts.f01_viewer --metafile
~~~

Os dois primeiros recebem o original indicado e emitem apenas diffs para revisão. Conferir os hashes dos originais e derivados em scripts/f01_pins.py. O terceiro recebe o package-lock.json original e compara a projeção com o [índice](f01-viewer-notices.json). O quarto recebe os bytes de um aviso do pacote indicado. Dos 198 pacotes, 168 têm avisos separados (59 textos distintos), incluindo os 78 mapeados. Os [30 restantes](F01-MATERIALS.md) exigem análise.

O último recebe o [metafile do esbuild](https://esbuild.github.io/api/#metafile) do perfil restrito. Rejeita entradas fora do perfil e contabiliza contribuições declaradas por pacote. Foi testado com dados sintéticos. Verificar separadamente resultados reais, cópias externas ao bundler, código dinâmico, licenças, isolamento, reprodução e atestação. Nenhum comando autoriza execução.

## Alternativa com Sass direto

Ver a [seleção de componentes nativos por sistema](F01-VIEWER-NATIVE.md) para a proposta sem watcher e os limites da prova de origem.

[Reserva F01.1](https://github.com/croquete1/BioLab-Workbench/issues/7#issuecomment-7916304128). Revisão técnica por agente — não independente. No [lock original](https://github.com/molstar/molstar/blob/1c8f9006168ce7a4d0e4fa590a4d413ec13eead7/package-lock.json), esbuild-sass-plugin 3.7.0 exige o peer sass-embedded. Este depende de varint e @bufbuild/protobuf. Omitir apenas o peer deixaria uma dependência obrigatória por satisfazer.

Como alternativa, retirar a raiz esbuild-sass-plugin e recalcular o fecho, incluindo peers e opcionais. A seleção passa de 198 para 164 caminhos (122 454 701 bytes de arquivos no índice), preservando os 78 mapeados. Dos 164, 138 têm avisos separados. Restam 26 variantes @esbuild sem aviso separado. Continuam por verificar os componentes incorporados nos binários. A alternativa não altera os planos ativos.

Reprodução offline com `python -m scripts.f01_viewer`, um original por stdin binário em cada chamada.

| Opção | Original | Resultado |
|---|---|---|
| `--direct-sass-input package.json` | package-lock.json | Manifesto de 308 bytes |
| `--direct-sass-input package-lock.json` | package-lock.json | Lock de 69 909 bytes |
| `--direct-sass-patch` | [scripts/build.mjs](https://github.com/molstar/molstar/blob/1c8f9006168ce7a4d0e4fa590a4d413ec13eead7/scripts/build.mjs) | Diff completo de 4096 bytes, substitui --viewer-patch apenas nesta proposta |
| `--style-exclusion src/mol-plugin-ui/skin/base/components/controls-base.scss` | [controls-base.scss](https://github.com/molstar/molstar/blob/1c8f9006168ce7a4d0e4fa590a4d413ec13eead7/src/mol-plugin-ui/skin/base/components/controls-base.scss) | Remover 263 bytes a partir do byte 9141 |
| `--style-exclusion src/mol-plugin-ui/skin/base/logo.scss` | [logo.scss](https://github.com/molstar/molstar/blob/1c8f9006168ce7a4d0e4fa590a4d413ec13eead7/src/mol-plugin-ui/skin/base/logo.scss) | Remover 8237 bytes a partir do byte 324 |

Conferidos os 28 blobs da pasta skin contra a árvore Git fixada. Os dois intervalos começam em zero como origem de contagem e removem declarações com PNG incorporado. A ferramenta emite só posições, tamanhos e SHA-256 antes e depois. Ver DIRECT_DIGESTS em scripts/f01_materials.py e STYLE_PINS e DIRECT_SCRIPT_SHA256 em scripts/f01_viewer.py. Manter as duas exclusões TypeScript descritas acima.

A proposta restringe o teste ao tema claro, sem cópia de recursos pelo fileLoaderPlugin. Usa Sass 1.109.0 com [compileAsync](https://sass-lang.com/documentation/js-api/functions/compileasync/) e verifica os [URLs carregados](https://sass-lang.com/documentation/js-api/interfaces/compileresult/) após a leitura. Essa observação e o filtro textual de CSS não impõem isolamento. Exigir montagem restrita dos ficheiros previamente revistos sem links, rede bloqueada e inspeção independente do resultado. A remoção dos PNG altera a apresentação. Não usar como prova de equivalência do produto.

Em Windows, os originais deram os tamanhos acima e o script derivado passou em `node --input-type=module --check`. Sem instalação, importação ou compilação. Antes de promover, rever os avisos, validar o fecho real e a apresentação, fixar os novos materiais e obter nova aprovação por sistema.

## Grafo e ficheiros de saída

Na base e1759d6, retirar todos os imports da entrada da fixture ainda atribuía bytes ao React. Agora cada entrada do mapa tem de ser alcançável a partir de src/apps/viewer/index.ts. Ciclos alcançáveis são válidos. Um segundo ponto de entrada separado exige revisão do perfil.

O modo opcional `python -m scripts.f01_viewer --outputs` recebe três blocos em stdin binário, por ordem fixa. Cada bloco começa pelo seu tamanho real em 8 bytes sem sinal, big-endian, seguido pelos bytes originais. Enviar o metafile (até 2 MiB), molstar.js e molstar.css (até 512 MiB cada), sem separadores ou sufixo. O produtor deve medir cada ficheiro separadamente. Exemplo sintético para um bloco em Python com `len(data).to_bytes(8, "big") + data`.

O verificador compara os tamanhos com o mapa, calcula SHA-256 de cada saída e rejeita truncamento ou excedentes. O modo --metafile continua a aceitar apenas JSON e não observa ficheiros. Uma substituição do mesmo tamanho muda o hash mas pode passar a comparação de tamanhos. Confrontar ambos os hashes com atestações independentes antes de qualquer decisão. O relatório mantém bundle_verified falso.

Testes locais com `python -m unittest tests.test_f01_viewer tests.test_f01_build_plan`.
