# F01.1 — referências ESM do Mol*

[Reserva](https://github.com/croquete1/BioLab-Workbench/issues/7#issuecomment-7919008953), base ccf59b3d474febdb73c8e6fc57f14d1a6bb7b0da. Revisão técnica por agente — não independente. Windows, 2026-12-21. Não houve instalação, ligação, avaliação ou compilação dos módulos upstream.

## O que falta ao mapa publicado

A [comparação inicial](F01-NPM-TOOLS.md) encontrou 69 fontes de RxJS e cinco saídas de fp-ts no mapa final. Usar só essas entradas como lista de compilação omite dependências estáticas. O [inventário](f01-esm.json) separa duas hipóteses para os imports de RxJS. Inclui os ramos alcançáveis antes de remover código sem utilização. Não presume que todos contribuam bytes ao bundle.

| Condição RxJS | Diretório | RxJS | fp-ts | io-ts | tslib | Bytes JS |
|---|---|---:|---:|---:|---:|---:|
| es2015 | dist/esm | 226 | 11 | 2 | 1 | 328416 |
| default | dist/esm5 | 226 | 11 | 2 | 1 | 361970 |

Só 32 dos 226 pares de saídas RxJS coincidem byte a byte entre variantes. Ambas abrangem as 74 referências anteriores. Em fp-ts, os seis módulos adicionais são Applicative, Apply, ChainRec, FromEither, Separated e Witherable. A lista de ficheiros a comparar não é uma lista suficiente de entradas do compilador. Tipos, configuração, licenças e ferramentas continuam sujeitos a revisão.

## Método

1. Conferir os quatro tgz pelo [inventário npm](F01-NPM-PROVENANCE.md). No [mapa fixado](F01-MOLSTAR.md), procurar referências literais nos conteúdos de ../../src/. As raízes observadas neste recorte são rxjs, rxjs/operators, io-ts e io-ts/PathReporter.
2. Ler os campos exports de RxJS para as duas condições, module de io-ts e do seu subpacote e a entrada tslib.es6.mjs. Em Node 24.22.3 com --experimental-vm-modules, usar apenas o analisador sintático de vm.SourceTextModule e moduleRequests em 641 textos JavaScript. A API experimental emitiu o aviso do Node. Não chamar link, evaluate ou import. Resolver caminhos relativos por diretório, nome exato, extensão .js ou index.js com uma única solução. Seguir os pedidos estáticos até não surgirem módulos novos. A pesquisa textual por import() e require() não encontrou ocorrências nesses textos. Não exclui carregamento indireto.
3. Conferir os 452 mapas individuais publicados de RxJS. Cada mapa contém uma origem, sourceRoot vazio, o nome da saída e o caminho relativo esperado em src. Os 226 ficheiros TypeScript do pacote coincidiram com o [commit RxJS](https://github.com/ReactiveX/rxjs/tree/e5351d02e225e275ac0e497c7b66eaa5f0c88791/src). Para os onze ficheiros fp-ts, selecionar os [candidatos TypeScript homónimos](https://github.com/gcanti/fp-ts/tree/09045f5819af260b5a6c4aeabdf2fbc8d9b9e335/src). A transformação ainda não foi reproduzida.
4. Recolher novamente as fontes e repetir a comparação. Os 237 ficheiros totalizam 894830 bytes. As duas variantes passaram nos modos sources e modules. A alteração de um byte foi rejeitada em ambas. O modo metafile foi testado apenas com dados sintéticos.

## Repetição offline

Usar stdin binário. Substituir es2015 por default para a segunda hipótese.

~~~text
python -m scripts.f01_esm es2015 sources
python -m scripts.f01_esm es2015 modules
python -m scripts.f01_esm es2015 metafile
python -m unittest tests.test_f01_esm
~~~

Nos dois primeiros modos ordenar caminhos ASCII sem prefixo node_modules/ e enviar, para cada ficheiro, o caminho e o conteúdo em blocos separados. Cada bloco começa pelo seu tamanho real em oito bytes sem sinal big-endian. Limites de 1024 bytes por caminho, 65536 por módulo e 1000000 por fonte. Não enviar separadores ou sufixos. Em modules usar as chaves de files no índice. Em sources usar os caminhos de source_paths em [f01_esm.py](../scripts/f01_esm.py), por exemplo fp-ts/src/Either.ts. O resumo das fontes usa JSON ASCII compacto ordenado das chaves de saída normalizadas para es2015 e os SHA-256 das fontes.

Em metafile enviar o JSON original do esbuild. O verificador aplica primeiro os [controlos do viewer](F01-VIEWER.md), depois compara os caminhos, raízes e conjuntos de imports dos quatro pacotes. Um perfil diferente, uma otimização ou uma resolução inesperada exige análise. A igualdade do grafo não demonstra igualdade dos bytes. Comparar ambos separadamente.

Manter a proposta isolada dos planos vigentes. Antes de promover, exigir revisão de direitos e ferramentas, ambiente isolado avaliado, autorização por sistema e resultados reais reproduzíveis. Nenhum modo autoriza execução.
