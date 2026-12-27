# Pacotes npm do viewer

Assinaturas, comparação com as fontes, ferramentas de compilação e referências históricas dos pacotes npm do Mol*.

## F01.1 — assinaturas npm do viewer

Ver a [comparação posterior dos 112 arquivos com fontes fixadas](#f011--comparação-dos-arquivos-npm-sem-slsa). A correspondência de ficheiros não comprova a proveniência de uma compilação.

[Reserva](https://github.com/croquete1/BioLab-Workbench/issues/7#issuecomment-7917161023) na base fdc176686b9a72ccbdb7e79056bde7eab1163dba. Revisão técnica por agente — não independente. Windows, 2026-12-21. Não houve instalação, importação ou execução de pacotes.

### Resultado

Os dois [perfis nativos](VIEWER.md#f011--componentes-nativos-do-perfil-sass-direto) têm 120 caminhos em comum e um esbuild nativo diferente por plataforma. Nos 122 arquivos, o tamanho e SHA-512 coincidiram com o [índice](data/f01-viewer-notices.json). O [registo da observação](data/f01-npm-provenance.json) contém SHA-256, data de publicação informada pelo registo, assinaturas e referências dos dez casos com proveniência. As chaves são caminhos no lock, incluindo dependências aninhadas.

- 153 assinaturas npm válidas para 122 arquivos. Há múltiplas assinaturas por pacote. Todas falharam com a mensagem alterada. Conferidos os intervalos das chaves à data declarada de publicação. Essa data não integra a mensagem assinada.
- Dez declarações SLSA v1 validadas pelo GitHub CLI 2.105.0 sobre os tgz. Os dez controlos negativos com um byte adicional foram rejeitados. Cobertura de nove por plataforma.
- Para 112 arquivos, os metadados consultados não anunciaram proveniência SLSA. A assinatura do registo liga nome, versão e integridade, sem demonstrar como o código foi compilado. Manter a lacuna aberta. Procurar evidência do produtor ou preparar compilações próprias sujeitas aos mesmos requisitos.

### Repetição da verificação

Usar o lock original [fixado](https://github.com/molstar/molstar/blob/1c8f9006168ce7a4d0e4fa590a4d413ec13eead7/package-lock.json) por stdin binário em `python -m scripts.f01_npm_provenance --coverage`. Para cada caminho da união, usar o tgz indicado por resolved em `python -m scripts.f01_npm_provenance --archive node_modules/esbuild`, substituindo o caminho. A ferramenta local só compara os bytes e emite a mensagem do registo. Não revalida assinaturas.

Com Node 24.22.3 e npm 12.2.3, a verificação separada usou o cliente @sigstore/tuf incluído no npm, initTUF e getTarget para registry.npmjs.org/keys.json. Sem fallback para chaves fornecidas pelo pacote. Selecionar keyUsage npm:signatures e keyId correspondente. Confirmar a validade na publicação. Para cada assinatura, usar node:crypto com createPublicKey sobre publicKey.rawBytes em DER/SPKI e verify com SHA256 sobre os bytes UTF-8 de `nome@versão:integridade` e a assinatura sig descodificada de base64. O nome é o sufixo após o último node_modules/. Rejeitar qualquer falha. Repetir com x no fim da mensagem e exigir rejeição.

Para cada verified_source, consultar os metadados da versão em registry.npmjs.org e obter o bundle de dist.attestations no mesmo registo. Selecionar a declaração pelo SHA-256 do payload DSSE descodificado. Guardar o objeto bundle individual em JSON temporário. Confirmar origem, workflow, referência e commit contra as fontes fixadas antes de usar os valores. A seguinte forma documenta os argumentos usados, com marcadores a substituir por valores revistos.

~~~text
gh attestation verify ARCHIVE --bundle BUNDLE --repo OWNER/REPO --digest-alg sha512 --signer-workflow SIGNER --signer-digest SIGNER_SHA --source-digest SOURCE_SHA --source-ref REF --deny-self-hosted-runners --format json
~~~

Usar o repositório, path e commit registados como origem. Para o assinante, usar o mesmo repositório e caminho de workflow e o mesmo SHA, salvo os campos signer e signer_commit explícitos. Na primeira passagem, três verificações falharam ao exigir como assinante o workflow chamador. Confirmada a delegação nos commits de [chokidar](https://github.com/paulmillr/chokidar/blob/c0c8d20e49d337491891078d1081bf91bd178de6/.github/workflows/release.yml), [readdirp](https://github.com/paulmillr/readdirp/blob/5dba3694a1de891ea6edb0301240326f8f8c81f1/.github/workflows/release.yml) e [Sass](https://github.com/sass/dart-sass/blob/835241ca48e347397bf678c4dfa596fe07c1a551/.github/workflows/ci.yml). Verificação repetida com o workflow reutilizável e respetivo SHA, mantendo os requisitos da origem.

Não inferir direitos de redistribuição, integridade de uma instalação, reprodução independente ou aprovação do plano. As assinaturas cobrem os arquivos publicados. O relatório não substitui verificação independente dos bundles originais e das raízes de confiança.

## F01.1 — comparação dos arquivos npm sem SLSA

[Reserva](https://github.com/croquete1/BioLab-Workbench/issues/7#issuecomment-7917553703) na base ecda392f761803f0fab24b0a8b01e51473e7cbe3. Revisão técnica por agente — não independente. Windows, 2026-12-21. Sem instalação ou execução dos pacotes.

### Resultado e decisão proposta

O [inventário de comparações](data/f01-npm-sources.json) cobre os 112 caminhos sem proveniência SLSA anunciada nos [perfis do viewer](#f011--assinaturas-npm-do-viewer). Contagem por ficheiro regular do arquivo npm, incluindo documentação, manifestos, mapas e declarações de tipos.

| Âmbito | Total | Bytes iguais no mesmo caminho | Conteúdo diferente | Sem ficheiro regular no caminho |
|---|---:|---:|---:|---:|
| Ficheiros | 4441 | 944 | 50 | 3447 |

Onze arquivos têm correspondência em todos os ficheiros. Dez usam o gitHead indicado pelo registo e tslib usa a tag da versão. Estes são candidatos prioritários para revisão de origem. A comparação é unidirecional e não abrange ficheiros adicionais no repositório, modos, timestamps ou o processo de empacotamento.

Dos 1496 ficheiros .js, .cjs e .mjs, 328 coincidem. Em 72 arquivos com JavaScript, todos esses ficheiros coincidem. Outros 29 têm pelo menos uma diferença ou ausência. Onze não contêm ficheiros com essas extensões. Estas contagens não medem código efetivamente incorporado no viewer. RxJS e fp-ts concentram 753 e 246 dos 1168 ficheiros JavaScript sem correspondência exata. Priorizar a revisão das receitas desses dois projetos e a identificação dos módulos usados. Não inferir adulteração a partir de saídas geradas ou movidas. Não promover nenhum dos 112 arquivos a compilação atestada.

### Receitas que concentram as diferenças

A [análise das ferramentas](#f011--ferramentas-de-rxjs-e-fp-ts) distingue a projeção das receitas do lock completo e documenta a limitação das assinaturas históricas.

- [RxJS 7.8.2](https://github.com/ReactiveX/rxjs/blob/e5351d02e225e275ac0e497c7b66eaa5f0c88791/package.json) gera CommonJS, ESM, ESM5 e declarações. A [preparação](https://github.com/ReactiveX/rxjs/blob/e5351d02e225e275ac0e497c7b66eaa5f0c88791/tools/prepare-package.js) transforma ESM5 após compilação. O lock v2 fixa TypeScript 4.2.4 e tem SHA-256 8374266c90a1cd40f77440767c36f445e627c0d5b7c622ab4211ed77ac9ad0e8. Dos 1160 caminhos além da raiz, 310 não têm integrity iniciado por sha512-.
- [fp-ts 2.16.11](https://github.com/gcanti/fp-ts/blob/09045f5819af260b5a6c4aeabdf2fbc8d9b9e335/package.json) usa duas configurações TypeScript, [prepara dist](https://github.com/gcanti/fp-ts/blob/09045f5819af260b5a6c4aeabdf2fbc8d9b9e335/scripts/build.ts) e formata declarações. O lock v2 fixa TypeScript 5.5.2 e tem SHA-256 8d71954fa82bd3f98f105867da9c6d592254d4198ce9c7f569e7a871df8ca459. Dos 530 caminhos além da raiz, 90 não têm integrity iniciado por sha512- e dois não têm resolved com o prefixo HTTPS do registo npm.

São contagens dos locks completos, incluindo desenvolvimento. Não assumir que os 400 caminhos sejam necessários. Identificar os módulos utilizados e o fecho de ferramentas de cada transformação. Exigir prova de integridade e origem por entrada antes de preparar a reprodução isolada. Excluir publicação e scripts de release.

### Referências

Para cada chave do lock, o índice fixa repo, commit e directory. O caminho de origem resulta da concatenação do diretório com o caminho relativo do membro, sem a primeira pasta do tgz. Não normalizar conteúdo nem procurar substitutos por nome. Conferir os objetos em https://github.com/OWNER/REPO/tree/COMMIT com os campos fixados.

- gitHead em 101 casos. Usar o commit declarado nos metadados npm da versão. Não assumir que esse campo está coberto pela assinatura do registo.
- tag em [tslib v2.9.1](https://github.com/microsoft/tslib/tree/v2.9.1), resolvida para o SHA registado.
- history em dez caminhos de [DefinitelyTyped](https://github.com/DefinitelyTyped/DefinitelyTyped). Usar a alteração mais recente do diretório até ao segundo de publicação declarado. São referências candidatas. Nem a data nem a escolha do commit têm prova de origem. Incluir os subdiretórios de tipos da versão, em particular ts5.0 em React.

### Reprodução offline

Para cada arquivo, comparar a lista de membros com a árvore do commit. Confirmar que não está truncada. Usar apenas ficheiros regulares, sem seguir links. Para cada caminho presente, ler os bytes originais e calcular SHA-256. Preparar um objeto JSON UTF-8 com todas as chaves relativas do tgz e os hashes da fonte em hexadecimal minúsculo. Usar null apenas para um caminho confirmado ausente. Interromper em erros de rede ou leituras incompletas.

Enviar por stdin binário o comprimento do JSON em oito bytes sem sinal big-endian, o JSON e o tgz original sem separadores. Exemplo de chamada para um dos caminhos, com os dados preparados separadamente.

~~~text
python -m scripts.f01_npm_sources node_modules/debug
python -m unittest tests.test_f01_npm_sources
~~~

O verificador confere o tamanho e os dois hashes do tgz antes de o ler em memória. O resumo da comparação usa SHA-256 de JSON ASCII compacto das triplas ordenadas por caminho, com caminho, SHA-256 publicado e SHA-256 de origem ou null. Uma alteração de qualquer posição invalida o resumo. O verificador não autentica o servidor de origem nem revalida assinaturas. A segunda recolha e comparação reproduziu os 112 resumos. Manter as exigências de revisão, direitos, isolamento e reprodução independente.

## F01.1 — ferramentas de RxJS e fp-ts

A [comparação histórica](#f011--referências-históricas-dos-arquivos-npm) identifica registos de terceiros anteriores à expiração da chave e as ferramentas que introduzem os pares sem confirmação.

[Reserva](https://github.com/croquete1/BioLab-Workbench/issues/7#issuecomment-7918212789), base afc06a4cfe38e8d5586365737e806226c48e5d7e. Revisão técnica por agente — não independente. Windows, 2026-12-21. Sem instalação ou execução dos pacotes.

### Âmbito observado

O [mapa publicado](MOLSTAR.md) contém 69 fontes em rxjs/src/internal. Todos os textos sourcesContent em UTF-8 coincidem com os bytes do [commit de RxJS](https://github.com/ReactiveX/rxjs/tree/e5351d02e225e275ac0e497c7b66eaa5f0c88791/src/internal). O mapa não determina se o empacotador consumiu ESM, ESM5 ou outra saída. Para fp-ts aparecem cinco ficheiros es6 — function, internal, Functor, Chain e Either. Os [ficheiros TypeScript](https://github.com/gcanti/fp-ts/tree/09045f5819af260b5a6c4aeabdf2fbc8d9b9e335/src) homónimos são candidatos para comparação futura. Os hashes dos dois lados estão no [índice](data/f01-npm-tools.json). Não foi demonstrada a transformação TypeScript para JavaScript.

### Projeção estática

| Projeto | Caminhos no lock | Com SHA-1 | Caminhos selecionados | Destes com SHA-1 | SHA-1 fora da seleção |
|---|---:|---:|---:|---:|---:|
| [RxJS 7.8.2](https://github.com/ReactiveX/rxjs/blob/e5351d02e225e275ac0e497c7b66eaa5f0c88791/package-lock.json) | 1160 | 310 | 145 | 64 | 246 |
| [fp-ts 2.16.11](https://github.com/gcanti/fp-ts/blob/09045f5819af260b5a6c4aeabdf2fbc8d9b9e335/package-lock.json) | 530 | 90 | 140 | 18 | 72 |

As raízes em [ROOTS](../../scripts/f01_npm_tools.py) seguem as [receitas](#f011--comparação-dos-arquivos-npm-sem-slsa). Para RxJS incluem ferramentas auxiliares de preparação, Rollup, Closure, tslib e tipos visíveis na raiz. Para fp-ts incluem glob, ts-node, formatação e referências de configuração a vitest/globals e @effect/language-service. Percorrer dependências, opcionais e peers instalados a partir da ocorrência mais próxima. A projeção não resolve intervalos semânticos, imports dinâmicos ou todos os testes do produtor. Não é um lock instalável nem prova de minimalidade. Não eliminar entradas do lock original com base nesta seleção.

O lock fp-ts contém dois endereços HTTP para chalk 1.1.3 e minimist 0.0.8, ambos fora da seleção. Só se usou HTTPS. Dentro da seleção, esbuild 0.21.5 e fsevents 2.3.3 declaram scripts de instalação. Mantê-los desligados. O esbuild 0.28.2 revisto para o viewer não cobre esta versão.

### Integridade e bloqueios

As 400 entradas antigas representam 342 pares nome/versão. A seleção contém 82 entradas antigas e 75 pares distintos. Para cada par, conferir dist.tarball com o URL do lock após impor HTTPS no registo npm. Comparar SHA-1 unicamente como identificador histórico. Recalcular SHA-512 e comparar com dist.integrity. Os 342 arquivos coincidiram e uma segunda leitura pelo verificador rejeitou as 342 cópias com um byte adicional.

Com Node 24.22.3 e as chaves npm obtidas por TUF, as 342 assinaturas corresponderam às mensagens nome@versão:integridade e falharam com mensagens alteradas. Todas usam a chave histórica `SHA256:jl3bwswu80PjjokCgh0o2w5c2U4LhQAE57gj9cz1kzA`, expirada em 2025-01-29. Não há aqui prova temporal independente da assinatura. Manter a origem bloqueada. Os hashes suplementares detetam alterações posteriores mas não autenticam sozinhos a primeira recolha. Exigir evidência independente ou alternativas revistas antes de admitir ferramentas.

### Repetição

Cada chamada lê por stdin binário o lock original ou o tgz correspondente. A saída não concede autorização. O modo archive confere apenas o índice suplementar e não revalida assinaturas.

~~~text
python -m scripts.f01_npm_tools --lock rxjs
python -m scripts.f01_npm_tools --lock fp-ts
python -m scripts.f01_npm_tools --archive minimist@0.0.8
python -m unittest tests.test_f01_npm_tools
~~~

## F01.1 — referências históricas dos arquivos npm

A [comparação ESM](VIEWER.md#f011--referências-esm-do-mol) identifica os módulos adicionais a considerar nas duas variantes de RxJS e os limites das referências publicadas.

[Reserva](https://github.com/croquete1/BioLab-Workbench/issues/7#issuecomment-7918592083) na base 6d8d0518b36f80f969bd890e139bc21a2d367827. Revisão técnica por agente — não independente. Windows, 2026-12-21. Sem instalação ou execução dos pacotes.

### Evidência e alcance

Comparámos nome, versão e SHA-512 dos [arquivos antigos](#f011--ferramentas-de-rxjs-e-fp-ts) com 22 locks de terceiros. O GitHub indicou assinatura de commit válida e verified_at anterior a 2025-01-29 em todos os casos. O [índice](data/f01-npm-history.json) fixa por repositório o commit, a árvore, o blob, o caminho, o SHA-256 do lock e os pares coincidentes. Exemplos incluem [Lighthouse](https://github.com/GoogleChrome/lighthouse/commit/240102e547f7d17bb607a3cb314b57ac0ca0225d) e videojs/video.js.

| Pares nome/versão | Pelo menos dois proprietários | Um proprietário | Sem correspondência |
|---|---:|---:|---:|
| RxJS, 64 | 46 | 8 | 10 |
| fp-ts, 18 | 13 | 1 | 4 |
| União das receitas, 75 | 53 | 8 | 14 |
| Inventário completo, 342 | 225 | 39 | 78 |

Cada conta proprietária do GitHub conta uma vez por par. A amostra privilegia cobertura, não representa todo o ecossistema. Ausência é limitada aos ficheiros e formatos examinados. Proprietários distintos podem copiar o mesmo registo npm. A data de verificação do commit não autentica a data da assinatura npm, a identidade do produtor do pacote ou o processo de compilação. Não admitir automaticamente nenhum destes materiais. A chave histórica permanece expirada.

### Prioridade dos 14 pares ainda sem correspondência

Para atribuir caminhos, repetir a travessia das [raízes](../../scripts/f01_npm_tools.py) uma a uma, mantendo os tipos implícitos de RxJS, e intersectar com a lista sem correspondência. As seguintes ferramentas chegam aos pares assinalados.

| Projeto e raiz | Pares sem correspondência |
|---|---|
| RxJS, npm-run-all | has-symbols@1.0.0, is-date-object@1.0.1, is-regex@1.0.4, string.prototype.padend@3.0.0, string.prototype.trimleft@2.0.0, string.prototype.trimright@2.0.0 |
| RxJS, rollup-plugin-inject | magic-string@0.16.0, rollup-plugin-inject@2.0.0 |
| RxJS, rollup-plugin-node-resolve | rollup-plugin-node-resolve@2.0.0 |
| RxJS, google-closure-compiler-js | google-closure-compiler-js@20170218.0.0 |
| fp-ts, rimraf e glob | brace-expansion@1.1.8 |
| fp-ts, ts-node | source-map-support@0.5.10, ts-node@8.0.2, yn@3.0.0 |

Avaliar separadamente uma comparação das saídas ESM com diretórios vazios exclusivos e sem publicação, limpeza de diretórios existentes ou geração UMD. O [script fp-ts](https://github.com/gcanti/fp-ts/blob/09045f5819af260b5a6c4aeabdf2fbc8d9b9e335/scripts/build.ts) gera manifestos e move HKT. Não assumir que omitir esse passo preserva a resolução de módulos. A [receita RxJS](https://github.com/ReactiveX/rxjs/blob/e5351d02e225e275ac0e497c7b66eaa5f0c88791/tools/prepare-package.js) inclui transformações posteriores. Exigir equivalência, direitos, origem e isolamento antes de promover uma alternativa.

Uma simulação estática da travessia limitada às raízes typescript e tslib com os tipos implícitos de RxJS seleciona 20 caminhos. Apenas source-map@0.5.7 tem SHA-1 no lock. Para fp-ts, typescript, vitest e @effect/language-service selecionam 117 caminhos sem SHA-1 no lock. Permanecem scripts de instalação em fsevents e esbuild, a manter desativados. Nenhum dos 14 pares aparece nestas duas projeções. Não foi demonstrada a suficiência das raízes, nem alterados os planos vigentes.

### Repetição

1. Obter o commit fixado pela API GitHub, verificar sha, verification.verified, reason valid e verified_at. Confirmar o identificador da árvore no payload assinado e o blob regular na árvore raiz não truncada. Conferir tamanho, identidade Git do blob e SHA-256 dos bytes originais sem conversão de linhas. A verificação da assinatura do commit foi consultada no GitHub, sem verificação criptográfica local adicional.
2. Enviar o lock original por stdin binário a `python -m scripts.f01_npm_history --repo GoogleChrome/lighthouse`, substituindo pelo repositório pretendido. A leitura offline exige o SHA-256 fixado antes de reconhecer entradas. Os leitores cobrem apenas as formas observadas de npm, Yarn e pnpm. Não são analisadores gerais. Repetidos os 22 casos e rejeitadas as 22 cópias com um byte adicional.
3. Enviar o package-lock.json original de cada receita a `python -m scripts.f01_npm_history --project rxjs` ou `--project fp-ts`. Uma lista vazia representa ausência de confirmação na amostra. Repetir testes com `python -m unittest tests.test_f01_npm_history`.
