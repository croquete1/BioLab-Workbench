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

Testes locais com `python -m unittest tests.test_f01_viewer tests.test_f01_build_plan`.
