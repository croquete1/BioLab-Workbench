# Mol* 5.14.0 — perfil de teste JS/CSS

## Atribuição por saída

Na base 2f1e0cb, a contribuição de React no JavaScript permitia aceitar CSS com todos os valores bytesInOutput a zero. Cada saída passa a exigir alguma contribuição positiva e um total atribuído até ao tamanho declarado. O relatório coverage separa bytes atribuídos a caminhos src/ (source_bytes), a pacotes (dependency_bytes) e o saldo sem atribuição (unattributed_bytes). A soma das três parcelas corresponde ao tamanho da saída. O saldo pode incluir código gerado e exige revisão. A classificação por caminho não comprova autoria ou direitos.

O comparador de duas entregas preserva o relatório comum em composition após conferir a igualdade dos blocos medidos e os campos das declarações. O hash cobre também o mapa. A comparação mantém bundle_verified, attestation_verified, codec_absence_proven e execution_authorized falsos. Sem alteração dos perfis ou dos hashes de aprovação.

## Proposta mínima para duas entregas por sistema

Revisão técnica por agente — não independente. [Reserva](https://github.com/croquete1/BioLab-Workbench/issues/7#issuecomment-7975344120), base 7429d41310f2a4d6813b90138532804aa676ac53. Avaliar o perfil separado f01-viewer-direct-v1. O [lote](F01-REVIEW.md) anterior permanece inalterado. Não executar sem revisão e autorização específicas. Não foram instalados pacotes, compiladas fontes ou obtidas atestações de construções reais.

Com os bytes da [árvore fixada](https://github.com/molstar/molstar/tree/1c8f9006168ce7a4d0e4fa590a4d413ec13eead7), passar a `python -m scripts.f01_viewer_pair prepare` quatro blocos com tamanho de oito bytes big-endian seguido do conteúdo, por ordem package-lock.json, scripts/build.mjs, src/apps/viewer/index.ts e src/apps/viewer/extensions.ts. O relatório fornece os três diffs, os dois manifestos, o inventário e os perfis. Serializar cada manifesto como JSON ASCII ordenado sem espaços. Recalculados 164 caminhos sem h264-mp4-encoder, total de arquivos indexados 122 454 701 bytes. O inventário fixa caminho, SRI e tamanho, SHA-256 664a7d2934bbe3840c7238ff0fd6412132c6ea1758e0d246c7ce94f755708da3. Não comprova aquisição nem a ausência de cópias incorporadas.

| Sistema | SHA-256 da proposta |
|---|---|
| linux-x64 | ea4db2163215da580c9c51190cedab85e3a9d0a758d03a93439fc82554097b87 |
| windows-x64 | 0c65d0e665af77c450fc9679a16ee52656351defd1686b8b973f422c230dda20 |

O produtor deve medir o artefacto como concatenação dos três blocos descritos abaixo (metafile, JS, CSS), incluindo os prefixos de tamanho. O mapa acompanha a evidência, fora dos dois ficheiros distribuíveis propostos. Limite agregado de 512 MiB por entrega. Para conferir usar `python -m scripts.f01_viewer_pair linux-x64` ou `windows-x64`, com um bloco JSON de duas declarações SLSA v1 descodificadas seguido de duas entregas. O verificador confere os grafos e os bytes, requer dois runs diferentes e confronta os sujeitos, o perfil e os materiais. Recusa marcadores de MP4, H.264, WebAssembly e dados binários inline, inclusive entre blocos de leitura. Podem existir falsos positivos e representações não detetadas. A comparação de campos não verifica assinaturas nem independência dos produtores.

Manter pendentes os avisos dos componentes nativos, a validação das entradas e do isolamento, a qualificação do produtor, a verificação independente dos envelopes e os testes reais sem rede. Sem dados ou pesos adicionais. O perfil é alternativo ao [PDBe com codec](F01-ALTERNATIVES.md).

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

Os dois primeiros recebem o original indicado e emitem apenas diffs para revisão. Conferir os hashes dos originais e derivados em scripts/f01_pins.py. O terceiro recebe o package-lock.json original e compara a projeção com o [índice](f01-viewer-notices.json). O quarto recebe os bytes de um aviso do pacote indicado. Dos 198 pacotes, 168 têm avisos separados (59 textos distintos); os 78 atribuídos ao perfil estão preservados em [F01-VIEWER-NOTICES.md](F01-VIEWER-NOTICES.md), em 26 textos distintos. Os [30 restantes](F01-MATERIALS.md) não têm aviso autónomo no índice e estão sem atribuição atual. O analisador recusa atribuições de pacote sem mapeamento no metafile, mas a composição real continua por validar.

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
