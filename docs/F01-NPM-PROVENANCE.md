# F01.1 — assinaturas npm do viewer

Ver a [comparação posterior dos 112 arquivos com fontes fixadas](F01-NPM-SOURCES.md). A correspondência de ficheiros não comprova a proveniência de uma compilação.

[Reserva](https://github.com/croquete1/BioLab-Workbench/issues/7#issuecomment-7917161023) na base fdc176686b9a72ccbdb7e79056bde7eab1163dba. Revisão técnica por agente — não independente. Windows, 2026-12-21. Não houve instalação, importação ou execução de pacotes.

## Resultado

Os dois [perfis nativos](F01-VIEWER-NATIVE.md) têm 120 caminhos em comum e um esbuild nativo diferente por plataforma. Nos 122 arquivos, o tamanho e SHA-512 coincidiram com o [índice](f01-viewer-notices.json). O [registo da observação](f01-npm-provenance.json) contém SHA-256, data de publicação informada pelo registo, assinaturas e referências dos dez casos com proveniência. As chaves são caminhos no lock, incluindo dependências aninhadas.

- 153 assinaturas npm válidas para 122 arquivos. Há múltiplas assinaturas por pacote. Todas falharam com a mensagem alterada. Conferidos os intervalos das chaves à data declarada de publicação. Essa data não integra a mensagem assinada.
- Dez declarações SLSA v1 validadas pelo GitHub CLI 2.105.0 sobre os tgz. Os dez controlos negativos com um byte adicional foram rejeitados. Cobertura de nove por plataforma.
- Para 112 arquivos, os metadados consultados não anunciaram proveniência SLSA. A assinatura do registo liga nome, versão e integridade, sem demonstrar como o código foi compilado. Manter a lacuna aberta. Procurar evidência do produtor ou preparar compilações próprias sujeitas aos mesmos requisitos.

## Repetição da verificação

Usar o lock original [fixado](https://github.com/molstar/molstar/blob/1c8f9006168ce7a4d0e4fa590a4d413ec13eead7/package-lock.json) por stdin binário em `python -m scripts.f01_npm_provenance --coverage`. Para cada caminho da união, usar o tgz indicado por resolved em `python -m scripts.f01_npm_provenance --archive node_modules/esbuild`, substituindo o caminho. A ferramenta local só compara os bytes e emite a mensagem do registo. Não revalida assinaturas.

Com Node 24.22.3 e npm 12.2.3, a verificação separada usou o cliente @sigstore/tuf incluído no npm, initTUF e getTarget para registry.npmjs.org/keys.json. Sem fallback para chaves fornecidas pelo pacote. Selecionar keyUsage npm:signatures e keyId correspondente. Confirmar a validade na publicação. Para cada assinatura, usar node:crypto com createPublicKey sobre publicKey.rawBytes em DER/SPKI e verify com SHA256 sobre os bytes UTF-8 de `nome@versão:integridade` e a assinatura sig descodificada de base64. O nome é o sufixo após o último node_modules/. Rejeitar qualquer falha. Repetir com x no fim da mensagem e exigir rejeição.

Para cada verified_source, consultar os metadados da versão em registry.npmjs.org e obter o bundle de dist.attestations no mesmo registo. Selecionar a declaração pelo SHA-256 do payload DSSE descodificado. Guardar o objeto bundle individual em JSON temporário. Confirmar origem, workflow, referência e commit contra as fontes fixadas antes de usar os valores. A seguinte forma documenta os argumentos usados, com marcadores a substituir por valores revistos.

~~~text
gh attestation verify ARCHIVE --bundle BUNDLE --repo OWNER/REPO --digest-alg sha512 --signer-workflow SIGNER --signer-digest SIGNER_SHA --source-digest SOURCE_SHA --source-ref REF --deny-self-hosted-runners --format json
~~~

Usar o repositório, path e commit registados como origem. Para o assinante, usar o mesmo repositório e caminho de workflow e o mesmo SHA, salvo os campos signer e signer_commit explícitos. Na primeira passagem, três verificações falharam ao exigir como assinante o workflow chamador. Confirmada a delegação nos commits de [chokidar](https://github.com/paulmillr/chokidar/blob/c0c8d20e49d337491891078d1081bf91bd178de6/.github/workflows/release.yml), [readdirp](https://github.com/paulmillr/readdirp/blob/5dba3694a1de891ea6edb0301240326f8f8c81f1/.github/workflows/release.yml) e [Sass](https://github.com/sass/dart-sass/blob/835241ca48e347397bf678c4dfa596fe07c1a551/.github/workflows/ci.yml). Verificação repetida com o workflow reutilizável e respetivo SHA, mantendo os requisitos da origem.

Não inferir direitos de redistribuição, integridade de uma instalação, reprodução independente ou aprovação do plano. As assinaturas cobrem os arquivos publicados. O relatório não substitui verificação independente dos bundles originais e das raízes de confiança.
