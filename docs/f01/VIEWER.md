# Mol*: viewer, módulos e exclusões

Perfil de teste do viewer, componentes nativos, referências ESM e recursos excluídos. Os avisos de licença estão em [NOTICES.md](NOTICES.md).

## Mol* 5.14.0 — perfil de teste JS/CSS

### Atribuição por saída

Na base 2f1e0cb, a contribuição de React no JavaScript permitia aceitar CSS com todos os valores bytesInOutput a zero. Cada saída passa a exigir alguma contribuição positiva e um total atribuído até ao tamanho declarado. O relatório coverage separa bytes atribuídos a caminhos src/ (source_bytes), a pacotes (dependency_bytes) e o saldo sem atribuição (unattributed_bytes). A soma das três parcelas corresponde ao tamanho da saída. O saldo pode incluir código gerado e exige revisão. A classificação por caminho não comprova autoria ou direitos.

O comparador de duas entregas preserva o relatório comum em composition após conferir a igualdade dos blocos medidos e os campos das declarações. O hash cobre também o mapa. A comparação mantém bundle_verified, attestation_verified, codec_absence_proven e execution_authorized falsos. Sem alteração dos perfis ou dos hashes de aprovação.

### Proposta mínima para duas entregas por sistema

Revisão técnica por agente — não independente. [Reserva](https://github.com/croquete1/BioLab-Workbench/issues/7#issuecomment-7975344120), base 7429d41310f2a4d6813b90138532804aa676ac53. Avaliar o perfil separado f01-viewer-direct-v1. O [lote](REVIEW.md) anterior permanece inalterado. Não executar sem revisão e autorização específicas. Não foram instalados pacotes, compiladas fontes ou obtidas atestações de construções reais.

Com os bytes da [árvore fixada](https://github.com/molstar/molstar/tree/1c8f9006168ce7a4d0e4fa590a4d413ec13eead7), passar a `python -m scripts.f01_viewer_pair prepare` quatro blocos com tamanho de oito bytes big-endian seguido do conteúdo, por ordem package-lock.json, scripts/build.mjs, src/apps/viewer/index.ts e src/apps/viewer/extensions.ts. O relatório fornece os três diffs, os dois manifestos, o inventário e os perfis. Serializar cada manifesto como JSON ASCII ordenado sem espaços. Recalculados 164 caminhos sem h264-mp4-encoder, total de arquivos indexados 122 454 701 bytes. O inventário fixa caminho, SRI e tamanho, SHA-256 664a7d2934bbe3840c7238ff0fd6412132c6ea1758e0d246c7ce94f755708da3. Não comprova aquisição nem a ausência de cópias incorporadas.

| Sistema | SHA-256 da proposta |
|---|---|
| linux-x64 | ea4db2163215da580c9c51190cedab85e3a9d0a758d03a93439fc82554097b87 |
| windows-x64 | 0c65d0e665af77c450fc9679a16ee52656351defd1686b8b973f422c230dda20 |

O produtor deve medir o artefacto como concatenação dos três blocos descritos abaixo (metafile, JS, CSS), incluindo os prefixos de tamanho. O mapa acompanha a evidência, fora dos dois ficheiros distribuíveis propostos. Limite agregado de 512 MiB por entrega. Para conferir usar `python -m scripts.f01_viewer_pair linux-x64` ou `windows-x64`, com um bloco JSON de duas declarações SLSA v1 descodificadas seguido de duas entregas. O verificador confere os grafos e os bytes, requer dois runs diferentes e confronta os sujeitos, o perfil e os materiais. Recusa marcadores de MP4, H.264, WebAssembly e dados binários inline, inclusive entre blocos de leitura. Podem existir falsos positivos e representações não detetadas. A comparação de campos não verifica assinaturas nem independência dos produtores.

Manter pendentes os avisos dos componentes nativos, a validação das entradas e do isolamento, a qualificação do produtor, a verificação independente dos envelopes e os testes reais sem rede. Sem dados ou pesos adicionais. O perfil é alternativo ao [PDBe com codec](ALTERNATIVES.md).

F01.1, [reserva](https://github.com/croquete1/BioLab-Workbench/issues/7#issuecomment-7914817364) e [extensão](https://github.com/croquete1/BioLab-Workbench/issues/7#issuecomment-7914900911). Revisão técnica por agente, não independente.

### Dependência omitida

No mapa publicado, 1244 das 1552 fontes pertencem a src e 302 a node_modules (78 pacotes). As seis restantes usam `webpack://HME/`. Comparando os conteúdos de sourcesContent com os mapas do [arquivo npm 1.0.12](https://registry.npmjs.org/h264-mp4-encoder/-/h264-mp4-encoder-1.0.12.tgz) verificado pelo SRI do lock original, as seis coincidem com h264-mp4-encoder.node.js.map e duas com a variante web. O [registo de Mp4Export](https://github.com/molstar/molstar/blob/1c8f9006168ce7a4d0e4fa590a4d413ec13eead7/src/apps/viewer/extensions.ts) leva ao [import do codificador](https://github.com/molstar/molstar/blob/1c8f9006168ce7a4d0e4fa590a4d413ec13eead7/src/extensions/mp4-export/encoder.ts), ausente da projeção de 198 pacotes.

O pacote declara MIT, mas o README também refere minih264 em domínio público e libmp4v2 sob MPL 1.1. A licença declarada não resolve a redistribuição do conjunto. Manter o viewer completo bloqueado.

### Alternativa para revisão

A proposta limita o teste a JS/CSS. Retira os imports e registos de MP4 e fundos e os imports de HTML e favicon na [entrada](https://github.com/molstar/molstar/blob/1c8f9006168ce7a4d0e4fa590a4d413ec13eead7/src/apps/viewer/index.ts). Não altera o produto instalado. Não demonstra equivalência funcional nem ausência de recursos incorporados.

Usar stdin binário sem conversão de texto. Cada comando lê um ficheiro separado.

~~~text
python -m scripts.f01_viewer --patch src/apps/viewer/extensions.ts
python -m scripts.f01_viewer --patch src/apps/viewer/index.ts
python -m scripts.f01_viewer --lock
python -m scripts.f01_viewer --notice node_modules/react
python -m scripts.f01_viewer --metafile
~~~

Os dois primeiros recebem o original indicado e emitem apenas diffs para revisão. Conferir os hashes dos originais e derivados em scripts/f01_pins.py. O terceiro recebe o package-lock.json original e compara a projeção com o [índice](data/f01-viewer-notices.json). O quarto recebe os bytes de um aviso do pacote indicado. Dos 198 pacotes, 168 têm avisos separados (59 textos distintos); os 78 atribuídos ao perfil estão preservados em [NOTICES.md](NOTICES.md#mol-5140--avisos-dos-componentes-atribuídos-ao-perfil-jscss), em 26 textos distintos. Os [30 restantes](#f011--materiais-do-viewer-e-exclusões-openmm) não têm aviso autónomo no índice e estão sem atribuição atual. O analisador recusa atribuições de pacote sem mapeamento no metafile, mas a composição real continua por validar.

O último recebe o [metafile do esbuild](https://esbuild.github.io/api/#metafile) do perfil restrito. Rejeita entradas fora do perfil e contabiliza contribuições declaradas por pacote. Foi testado com dados sintéticos. Verificar separadamente resultados reais, cópias externas ao bundler, código dinâmico, licenças, isolamento, reprodução e atestação. Nenhum comando autoriza execução.

### Alternativa com Sass direto

Ver a [seleção de componentes nativos por sistema](#f011--componentes-nativos-do-perfil-sass-direto) para a proposta sem watcher e os limites da prova de origem.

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

### Grafo e ficheiros de saída

Na base e1759d6, retirar todos os imports da entrada da fixture ainda atribuía bytes ao React. Agora cada entrada do mapa tem de ser alcançável a partir de src/apps/viewer/index.ts. Ciclos alcançáveis são válidos. Um segundo ponto de entrada separado exige revisão do perfil.

O modo opcional `python -m scripts.f01_viewer --outputs` recebe três blocos em stdin binário, por ordem fixa. Cada bloco começa pelo seu tamanho real em 8 bytes sem sinal, big-endian, seguido pelos bytes originais. Enviar o metafile (até 2 MiB), molstar.js e molstar.css (até 512 MiB cada), sem separadores ou sufixo. O produtor deve medir cada ficheiro separadamente. Exemplo sintético para um bloco em Python com `len(data).to_bytes(8, "big") + data`.

O verificador compara os tamanhos com o mapa, calcula SHA-256 de cada saída e rejeita truncamento ou excedentes. O modo --metafile continua a aceitar apenas JSON e não observa ficheiros. Uma substituição do mesmo tamanho muda o hash mas pode passar a comparação de tamanhos. Confrontar ambos os hashes com atestações independentes antes de qualquer decisão. O relatório mantém bundle_verified falso.

Testes locais com `python -m unittest tests.test_f01_viewer tests.test_f01_build_plan`.

## F01.1 — componentes nativos do perfil Sass direto

### Avisos de Go no esbuild 0.28.2

Revisão técnica por agente — não independente. [Reserva #7](https://github.com/croquete1/BioLab-Workbench/issues/7#issuecomment-7987955614), base 17e6169. Em 2026-12-23 conferi os SRI e os dois SHA-256 abaixo em memória, sem executar pacotes. Para repetir, fornecer o membro binário ao modo go-paths de scripts.f01_native em cada sistema. O resumo cobre caminhos .go ASCII de golang.org/x delimitados por NUL, únicos, ordenados e terminados por LF.

| Referência em src/vendor de Go 1.26.5 | Versão de referência | Caminhos Linux / Windows |
|---|---|---|
| x/crypto | v0.46.1-0.20251210140736-7dacc380ba00 | 14 / 14 |
| x/net | v0.47.1-0.20260417193450-705de46f8788 | 16 / 16 |
| x/sys | v0.39.0 | 3 / 3 |
| x/text | v0.32.0 | 12 / 12 |

O [manifesto Go](https://github.com/golang/go/blob/c19862e5f8415b4f24b189d065ed739517c548ba/src/vendor/modules.txt) tem SHA-256 c2bc3fe5036bd9492821644ca271517e45a3841b987bcf7295c4c7bbb2e936e1. Em cada [diretório de módulo](https://github.com/golang/go/tree/c19862e5f8415b4f24b189d065ed739517c548ba/src/vendor/golang.org/x), LICENSE e PATENTS coincidem byte a byte por SHA-256 com os de Go indicados abaixo. Os oito caminhos unix adicionais no Linux referem x/sys c0bba94af5f8, cujo LICENSE difere. Conservar ambos os textos e o aviso de patentes. Para redistribuição, preservar copyright, condições e exclusões de responsabilidade nas fontes e reproduzir esses elementos na documentação dos binários, sem sugerir endosso.

Proposta de avaliação documental apenas dos avisos de raiz. Os caminhos não demonstram as versões ligadas nem excluem outros avisos, incluindo tabelas Unicode. Manter a distribuição adiada. Sem dados ou pesos. A opção de continuar sem distribuir o compilador evita incluir estes binários no viewer.

A [verificação posterior das assinaturas](NPM.md#f011--assinaturas-npm-do-viewer) cobre os dois arquivos esbuild. O modo provenance abaixo mantém-se limitado à comparação do payload.

[Reserva](https://github.com/croquete1/BioLab-Workbench/issues/7#issuecomment-7916719308). Revisão técnica por agente — não independente. Base a8f045027395f4a42750d20368aba53610f4ebcd. Observações estáticas em Windows. Sem instalação ou execução dos componentes.

### Seleção por sistema

O [lock do Mol*](https://github.com/molstar/molstar/blob/1c8f9006168ce7a4d0e4fa590a4d413ec13eead7/package-lock.json) tem as classificações do projeto completo. Na [alternativa de 164 caminhos](#mol-5140--perfil-de-teste-jscss), Sass 1.109.0 declara @parcel/watcher opcional. O carregador sass.js prevê MODULE_NOT_FOUND. As variantes Linux x64 glibc e musl e Windows x64 de watcher 2.6.0 indicam [b46c53f](https://github.com/parcel-bundler/watcher/tree/b46c53feb075c9dfd2c87d2183eb259df384d90b) e incluem LICENSE com SHA-256 5cfba9d5711264d45a2431a53c79f597cef12720cc7c764db2602daa92d0bd2a. Nas consultas npm por versão, nenhuma das três apresentou dist.attestations.

Filtrar apenas pelo campo optional manteria seis caminhos adicionais — @parcel/watcher, node-addon-api, detect-libc, is-glob, is-extglob e picomatch. A proposta recalcula dependências e peers a partir do manifesto reduzido e exige explicitamente o esbuild da plataforma. Exclui as restantes arestas opcionais. Não aplicar uma omissão global de opcionais sem garantir o binário correto.

| Perfil | Caminhos | Bytes dos arquivos | Binário esbuild 0.28.2 | Bytes do binário |
|---|---:|---:|---|---:|
| linux-x64 | 121 | 9 784 854 | [package/bin/esbuild](https://registry.npmjs.org/@esbuild/linux-x64/0.28.2) | 11 427 952 |
| windows-x64 | 121 | 9 872 725 | [package/esbuild.exe](https://registry.npmjs.org/@esbuild/win32-x64/0.28.2) | 11 694 592 |

Cada perfil preserva os 78 caminhos mapeados. Dos 121, 120 têm aviso separado no índice. O restante é o esbuild nativo. A lista serve para confronto posterior com os ficheiros efetivamente presentes. Não é um lock instalável. Não foram demonstrados o funcionamento sem watcher, a ausência de outros recursos incorporados ou o comportamento dos scripts de instalação, que permanecem desativados.

### Proveniência e avisos

Conferidos os SRI dos cinco arquivos nativos e do Sass antes de inspecionar os membros em memória. Os registos de [Linux](https://registry.npmjs.org/-/npm/v1/attestations/@esbuild%2flinux-x64@0.28.2) e [Windows](https://registry.npmjs.org/-/npm/v1/attestations/@esbuild%2fwin32-x64@0.28.2) contêm declarações SLSA v1 com o SHA-512 de cada arquivo e a mesma [execução declarada](https://github.com/evanw/esbuild/actions/runs/31275288675/attempts/1). A referência é o [workflow](https://github.com/evanw/esbuild/blob/609683d892977362a0f99026cb74b96263d728a9/.github/workflows/publish.yml) no commit 609683d892977362a0f99026cb74b96263d728a9. Isto não prova duas compilações independentes.

- [LICENSE.md de esbuild](https://github.com/evanw/esbuild/blob/609683d892977362a0f99026cb74b96263d728a9/LICENSE.md) tem SHA-256 b40ec5baec7bb34fa5b1c09521fa3cd52d5fad7adafed74932a2010d3612a681.
- [go.version](https://github.com/evanw/esbuild/blob/609683d892977362a0f99026cb74b96263d728a9/go.version) indica 1.26.5. Ambos os binários contêm a sequência go1.26.5. [LICENSE de Go](https://github.com/golang/go/blob/go1.26.5/LICENSE) tem SHA-256 911f8f5782931320f5b8d1160a76365b83aea6447ee6c04fa6d5591467db9dad.
- [go.mod](https://github.com/evanw/esbuild/blob/609683d892977362a0f99026cb74b96263d728a9/go.mod) identifica golang.org/x/sys em c0bba94af5f8. [LICENSE](https://github.com/golang/sys/blob/c0bba94af5f85fbad9f6dc2e04ed5b8fac9696cf/LICENSE) tem SHA-256 2d36597f7117c38b006835ae7f537487207d8ec407aa9d9980794b2030cbc067. [PATENTS de Go](https://github.com/golang/go/blob/go1.26.5/PATENTS) e [PATENTS de x/sys](https://github.com/golang/sys/blob/c0bba94af5f85fbad9f6dc2e04ed5b8fac9696cf/PATENTS) coincidem em 96f408bfae65bf137fc2525d3ecb030271c50c1e90799f87abf8846d8dd505cc.

Preservar os avisos aplicáveis. Uma sequência de texto não prova a composição do binário. Exigir revisão de terceiros incorporados, assinaturas, identidade e origem antes de promover qualquer material.

### Repetição

Executar `python -m scripts.f01_native linux-x64 inventory` ou substituir o sistema por `windows-x64`. Usar um modo por chamada com stdin binário.

- `inventory` recebe o package-lock.json original. O resumo SHA-256 cobre linhas ASCII por caminho ordenado, com caminho, SRI e tamanho separados por espaço e LF final.
- `archive` recebe o tgz original e confronta tamanho e SRI.
- `binary` recebe os bytes do membro indicado e compara SHA-256. Não extrai nem executa.
- `provenance` recebe a resposta npm de atestações. Confere o SHA-256 do payload fixado e o sujeito contra o SRI. Não valida o envelope, assinatura ou certificado. A segunda declaração de publicação não é autenticada.

Os hashes estão em [PROFILES](../../scripts/f01_native.py). Os oito casos reais passaram, assim como a rejeição das seis trocas entre plataformas nos três últimos modos. Testes sintéticos com `python -m unittest tests.test_f01_native`. Sem alterações aos planos ou aos gates.

## F01.1 — referências ESM do Mol*

[Reserva](https://github.com/croquete1/BioLab-Workbench/issues/7#issuecomment-7919008953), base ccf59b3d474febdb73c8e6fc57f14d1a6bb7b0da. Revisão técnica por agente — não independente. Windows, 2026-12-21. Não houve instalação, ligação, avaliação ou compilação dos módulos upstream.

### O que falta ao mapa publicado

A [comparação inicial](NPM.md#f011--ferramentas-de-rxjs-e-fp-ts) encontrou 69 fontes de RxJS e cinco saídas de fp-ts no mapa final. Usar só essas entradas como lista de compilação omite dependências estáticas. O [inventário](data/f01-esm.json) separa duas hipóteses para os imports de RxJS. Inclui os ramos alcançáveis antes de remover código sem utilização. Não presume que todos contribuam bytes ao bundle.

| Condição RxJS | Diretório | RxJS | fp-ts | io-ts | tslib | Bytes JS |
|---|---|---:|---:|---:|---:|---:|
| es2015 | dist/esm | 226 | 11 | 2 | 1 | 328416 |
| default | dist/esm5 | 226 | 11 | 2 | 1 | 361970 |

Só 32 dos 226 pares de saídas RxJS coincidem byte a byte entre variantes. Ambas abrangem as 74 referências anteriores. Em fp-ts, os seis módulos adicionais são Applicative, Apply, ChainRec, FromEither, Separated e Witherable. A lista de ficheiros a comparar não é uma lista suficiente de entradas do compilador. Tipos, configuração, licenças e ferramentas continuam sujeitos a revisão.

### Método

1. Conferir os quatro tgz pelo [inventário npm](NPM.md#f011--assinaturas-npm-do-viewer). No [mapa fixado](MOLSTAR.md), procurar referências literais nos conteúdos de ../../src/. As raízes observadas neste recorte são rxjs, rxjs/operators, io-ts e io-ts/PathReporter.
2. Ler os campos exports de RxJS para as duas condições, module de io-ts e do seu subpacote e a entrada tslib.es6.mjs. Em Node 24.22.3 com --experimental-vm-modules, usar apenas o analisador sintático de vm.SourceTextModule e moduleRequests em 641 textos JavaScript. A API experimental emitiu o aviso do Node. Não chamar link, evaluate ou import. Resolver caminhos relativos por diretório, nome exato, extensão .js ou index.js com uma única solução. Seguir os pedidos estáticos até não surgirem módulos novos. A pesquisa textual por import() e require() não encontrou ocorrências nesses textos. Não exclui carregamento indireto.
3. Conferir os 452 mapas individuais publicados de RxJS. Cada mapa contém uma origem, sourceRoot vazio, o nome da saída e o caminho relativo esperado em src. Os 226 ficheiros TypeScript do pacote coincidiram com o [commit RxJS](https://github.com/ReactiveX/rxjs/tree/e5351d02e225e275ac0e497c7b66eaa5f0c88791/src). Para os onze ficheiros fp-ts, selecionar os [candidatos TypeScript homónimos](https://github.com/gcanti/fp-ts/tree/09045f5819af260b5a6c4aeabdf2fbc8d9b9e335/src). A transformação ainda não foi reproduzida.
4. Recolher novamente as fontes e repetir a comparação. Os 237 ficheiros totalizam 894830 bytes. As duas variantes passaram nos modos sources e modules. A alteração de um byte foi rejeitada em ambas. O modo metafile foi testado apenas com dados sintéticos.

### Repetição offline

Usar stdin binário. Substituir es2015 por default para a segunda hipótese.

~~~text
python -m scripts.f01_esm es2015 sources
python -m scripts.f01_esm es2015 modules
python -m scripts.f01_esm es2015 metafile
python -m unittest tests.test_f01_esm
~~~

Nos dois primeiros modos ordenar caminhos ASCII sem prefixo node_modules/ e enviar, para cada ficheiro, o caminho e o conteúdo em blocos separados. Cada bloco começa pelo seu tamanho real em oito bytes sem sinal big-endian. Limites de 1024 bytes por caminho, 65536 por módulo e 1000000 por fonte. Não enviar separadores ou sufixos. Em modules usar as chaves de files no índice. Em sources usar os caminhos de source_paths em [f01_esm.py](../../scripts/f01_esm.py), por exemplo fp-ts/src/Either.ts. O resumo das fontes usa JSON ASCII compacto ordenado das chaves de saída normalizadas para es2015 e os SHA-256 das fontes.

Em metafile enviar o JSON original do esbuild. O verificador aplica primeiro os [controlos do viewer](#mol-5140--perfil-de-teste-jscss), depois compara os caminhos, raízes e conjuntos de imports dos quatro pacotes. Um perfil diferente, uma otimização ou uma resolução inesperada exige análise. A igualdade do grafo não demonstra igualdade dos bytes. Comparar ambos separadamente.

Manter a proposta isolada dos planos vigentes. Antes de promover, exigir revisão de direitos e ferramentas, ambiente isolado avaliado, autorização por sistema e resultados reais reproduzíveis. Nenhum modo autoriza execução.

## F01.1 — materiais do viewer e exclusões OpenMM

A [alternativa com Sass direto](#mol-5140--perfil-de-teste-jscss) exclui a cadeia que introduz varint e @bufbuild/protobuf. Os números da seleção de 198 pacotes abaixo continuam a descrever os planos vigentes.

Consultar o [índice de avisos e as limitações da projeção](#mol-5140--perfil-de-teste-jscss).

Base `8a5f08b179afd67fee533c54efd2ff5f62635c7d`, reservas [#7913735726](https://github.com/croquete1/BioLab-Workbench/issues/7#issuecomment-7913735726), [#7913808196](https://github.com/croquete1/BioLab-Workbench/issues/7#issuecomment-7913808196) e [#7913903401](https://github.com/croquete1/BioLab-Workbench/issues/7#issuecomment-7913903401). Revisão técnica por agente — não independente. Observações de 2026-12-21. Nenhum pacote foi instalado, importado ou executado.

### Inventário npm completo

O [lock original](https://github.com/molstar/molstar/blob/1c8f9006168ce7a4d0e4fa590a4d413ec13eead7/package-lock.json) tem 835 caminhos não raiz, 734 URLs e 734 integridades distintas. Conferidos em memória os 239 689 030 bytes comprimidos por SHA-512 antes de inspecionar os membros. Todos os nomes e versões batem com o lock após considerar os cinco aliases explícitos (dois react-is, string-width-cjs, strip-ansi-cjs e wrap-ansi-cjs). Para localizar package.json foi considerado o primeiro nível interior do arquivo. Nem todos os pacotes de tipos usam o prefixo package/.

A inspeção contou 17 251 membros regulares e 678 correspondências de nome de licença, aviso ou cópia. O filtro, sem distinção de caixa, procura no último segmento LICENSE, LICENCE, COPYING ou NOTICE com sufixo opcional iniciado por ponto, hífen ou sublinhado. Em 59 arquivos não houve correspondência. A ausência pelo filtro não exclui avisos no código ou README. O hash SHA-256 do array de pares URL e lista de pares caminho/SHA-256 dos avisos é `658b8819c47a9d2712cbdaf4fea9b9c9939155ed4c66bfd18794b2683369e57f`, ordenando URLs e caminhos e usando JSON ASCII compacto.

A chave license ausente na lock em glob2base 0.0.12 e union 0.5.0 também está ausente no manifesto publicado. Ambos incluem package/LICENSE com texto permissivo. SHA-256 respetivos `53800a5812633becf5933cc1a676f9b1313e5a441c3d9f6416898023b678bb0a` e `ce5a6467d5e685e6c6ce90ea94dd5764ce16aa5b0332803c1f0411e6cc682d36`. Nenhum integra a seleção abaixo.

### Projeção candidata para Mol* 5.14.0

A partir do lock original com SHA-256 fixado, o modo viewer-lock gera dois documentos para uma área de dependências separada. Preservar o manifesto original do viewer. Não substituir silenciosamente o lock aprovado. A escolha de 13 raízes cruza os imports do [script de build](https://github.com/molstar/molstar/blob/1c8f9006168ce7a4d0e4fa590a4d413ec13eead7/scripts/build.mjs) com o [mapa de fontes](MOLSTAR.md). Percorrer dependências diretas, opcionais e peers instalados, preferindo o caminho aninhado mais próximo. Rejeitar dependências obrigatórias ausentes. Preservar as versões e os SRI, retirando apenas a classificação dev dos pacotes selecionados.

| Resultado | Evidência |
|---|---|
| package.json | 338 bytes, SHA-256 `017f5e7fe61e3e4abd8c76da903506b59f28f9683641f96b381aeae803b3889f` |
| package-lock.json | 82 916 bytes, SHA-256 `d40889eefb7590de4895c59fe31cdea8464ca9fa3fcdd9c9f3fba55028177ef0` |
| Fecho estático | 198 caminhos, 197 nomes, os 78 candidatos do mapa incluídos. Nenhum dos nove caminhos glob/minimatch sinalizados no lock original. Os findings originais continuam registados. |
| Resolução offline | Node 24.22.3 e npm 12.2.3. Arborist loadVirtual e buildIdealTree deram 199 entradas incluindo a raiz, zero arestas inválidas e zero diferenças de integridade. |
| Simulação em Windows | npm ci com dry-run, offline, ignore-scripts, no-audit e no-fund, cache temporária vazia. Linux x64 glibc planeou 147 pacotes, Windows x64 145. Não foi criado node_modules. A simulação Linux ainda inclui variantes musl de Sass e Parcel. Rever a lista final antes do staging. |
| Avisos conhecidos | Para os 198 pares, nenhuma correspondência devolvida pelo [OSV](https://api.osv.dev/v1/querybatch) e pelo [registo npm](https://registry.npmjs.org/-/npm/v1/security/advisories/bulk) na data da análise. Sem inferir ausência de vulnerabilidades ou cobertura de código compilado. |

Os hashes dos documentos usam JSON ASCII ordenado por chave, sem espaços separadores nem LF final. A verificação adicional dos 198 arquivos confirmou o inventário de 20 207 bytes, SHA-256 `45c94349fd92a4a7802aed38e97463a1648b47eb960f5506d0461c16a49d41ba`. A medição do lock integral não substitui a da seleção. A seleção continua a incluir esbuild e @parcel/watcher com scripts de instalação declarados. Manter esses scripts desativados. A simulação não demonstra que o viewer compile ou funcione. Rever a projeção, fixá-la num novo plano após aceitação e comparar o metafile efetivo antes de considerar a integração.

#### Avisos da seleção

A seleção declara 191 MIT, duas Apache-2.0, uma combinação Apache-2.0 AND BSD-3-Clause, uma ISC, uma Python-2.0, uma BSD-3-Clause e uma 0BSD. Entre os arquivos sem ficheiro separado identificado, permanecem na projeção as 26 variantes @esbuild, sass-embedded-all-unknown, sass-embedded-unknown-all, @bufbuild/protobuf e varint (30 no total). Os dois pacotes Sass partilham o gitHead do pacote principal e a [licença do repositório](https://github.com/sass/embedded-host-node/blob/6a4b569e4b2f098dab342df7084a7fbd2a754ae1/LICENSE) coincide com a do arquivo principal. Esta correspondência não determina os direitos de distribuição.

- Os pacotes Linux e Windows x64 de esbuild 0.28.2 indicam o mesmo gitHead. O [texto de origem](https://github.com/evanw/esbuild/blob/609683d892977362a0f99026cb74b96263d728a9/LICENSE.md) tem SHA-256 `b40ec5baec7bb34fa5b1c09521fa3cd52d5fad7adafed74932a2010d3612a681`. Verificar componentes incorporados nos binários em separado.
- Para @bufbuild/protobuf 2.17.0, [LICENSE](https://github.com/bufbuild/protobuf-es/blob/01a8c3b7c95d17758c641b2b9e8ee2f14a3ee9d7/LICENSE) tem SHA-256 `c04b4216f1cd4c5a4f7fb2f2a1b0ae70d847e9e0cac7c9dee9bf8cc03177c449`. Os ficheiros dist/cjs/wire/varint.js e dist/esm/wire/varint.js incluem atribuição Google e condições de redistribuição. Preservar ambas as origens.
- O pacote independente varint 6.0.0 declara MIT no [README](https://github.com/chrisdickinson/varint/blob/7fc8829334c20c4c0e246e3b473c1eb1c03ebbf9/README.md). O filtro não encontrou texto completo nesse pacote. Confirmar a atribuição e o aviso aplicável ou excluir a dependência com prova de equivalência.

### Exclusão de recursos OpenMM

O [índice local](data/f01-openmm-exclusions.json) contém só metadados dos 97 caminhos de [app/data](https://github.com/openmm/openmm/tree/b399af4725573963b46d6c1083fdcf7a37615857/wrappers/python/openmm/app/data), 89 blobs distintos. A árvore GitHub recursiva não estava truncada. Os tamanhos declarados somam 62 377 428 bytes. Não foram descarregados estes recursos.

O modo openmm-blob compara um ficheiro regular por vez com o índice fixado por SHA-256. A identidade Git do conteúdo é usada exclusivamente para rejeição. A comparação deteta cópias exatas renomeadas. Não deteta conteúdo modificado, compactado, incorporado noutro ficheiro ou convertido. Exigir também a verificação de caminhos, a lista positiva da distribuição, a proibição de links e a revisão de proveniência. Ainda não há distribuição própria a avaliar.

### Verificação offline

Executar `python -m scripts.f01_materials MODO` com stdin binário. O resultado distingue a observação da autorização. Erros devolvem código diferente de zero.

| Modo | Entrada |
|---|---|
| npm-archive | Bytes de um tgz. Recolher o campo observation de cada saída. |
| npm-set | Array JSON das 734 observações, uma por arquivo distinto. Confere a contagem, o total e o digest da lista ordenada de pares SRI e tamanho. A origem das medições tem de ser confiável. |
| viewer-set | Array das 198 medições exclusivas da projeção. Verifica os 198 929 177 bytes e o hash dos pares SRI/tamanho. O campo archive_inventory da observação, codificado em ASCII sem acrescentar LF, é a entrada viewer-inputs/archive-inventory do plano v2. |
| viewer-lock | Bytes do lock original, sem recodificação. A saída contém os dois documentos candidatos em observation. |
| openmm-blob | Bytes de um membro regular já delimitado, até 512 MiB. Correspondência bloqueada devolve erro. |

Testar com `python -m unittest tests.test_f01_materials tests.test_f01_build_plan`. Estes controlos complementam os [planos de preparação](BUILDS.md). A integração no produtor, o isolamento real, as assinaturas finais e a execução continuam pendentes.
