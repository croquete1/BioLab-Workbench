# F01.1 — componentes nativos do perfil Sass direto

## Avisos de Go no esbuild 0.28.2

Revisão técnica por agente — não independente. [Reserva #7](https://github.com/croquete1/BioLab-Workbench/issues/7#issuecomment-7987955614), base 17e6169. Em 2026-12-23 conferi os SRI e os dois SHA-256 abaixo em memória, sem executar pacotes. Para repetir, fornecer o membro binário ao modo go-paths de scripts.f01_native em cada sistema. O resumo cobre caminhos .go ASCII de golang.org/x delimitados por NUL, únicos, ordenados e terminados por LF.

| Referência em src/vendor de Go 1.26.5 | Versão de referência | Caminhos Linux / Windows |
|---|---|---|
| x/crypto | v0.46.1-0.20251210140736-7dacc380ba00 | 14 / 14 |
| x/net | v0.47.1-0.20260417193450-705de46f8788 | 16 / 16 |
| x/sys | v0.39.0 | 3 / 3 |
| x/text | v0.32.0 | 12 / 12 |

O [manifesto Go](https://github.com/golang/go/blob/c19862e5f8415b4f24b189d065ed739517c548ba/src/vendor/modules.txt) tem SHA-256 c2bc3fe5036bd9492821644ca271517e45a3841b987bcf7295c4c7bbb2e936e1. Em cada [diretório de módulo](https://github.com/golang/go/tree/c19862e5f8415b4f24b189d065ed739517c548ba/src/vendor/golang.org/x), LICENSE e PATENTS coincidem byte a byte por SHA-256 com os de Go indicados abaixo. Os oito caminhos unix adicionais no Linux referem x/sys c0bba94af5f8, cujo LICENSE difere. Conservar ambos os textos e o aviso de patentes. Para redistribuição, preservar copyright, condições e exclusões de responsabilidade nas fontes e reproduzir esses elementos na documentação dos binários, sem sugerir endosso.

Proposta de avaliação documental apenas dos avisos de raiz. Os caminhos não demonstram as versões ligadas nem excluem outros avisos, incluindo tabelas Unicode. Manter a distribuição adiada. Sem dados ou pesos. A opção de continuar sem distribuir o compilador evita incluir estes binários no viewer.

A [verificação posterior das assinaturas](F01-NPM-PROVENANCE.md) cobre os dois arquivos esbuild. O modo provenance abaixo mantém-se limitado à comparação do payload.

[Reserva](https://github.com/croquete1/BioLab-Workbench/issues/7#issuecomment-7916719308). Revisão técnica por agente — não independente. Base a8f045027395f4a42750d20368aba53610f4ebcd. Observações estáticas em Windows. Sem instalação ou execução dos componentes.

## Seleção por sistema

O [lock do Mol*](https://github.com/molstar/molstar/blob/1c8f9006168ce7a4d0e4fa590a4d413ec13eead7/package-lock.json) tem as classificações do projeto completo. Na [alternativa de 164 caminhos](F01-VIEWER.md), Sass 1.109.0 declara @parcel/watcher opcional. O carregador sass.js prevê MODULE_NOT_FOUND. As variantes Linux x64 glibc e musl e Windows x64 de watcher 2.6.0 indicam [b46c53f](https://github.com/parcel-bundler/watcher/tree/b46c53feb075c9dfd2c87d2183eb259df384d90b) e incluem LICENSE com SHA-256 5cfba9d5711264d45a2431a53c79f597cef12720cc7c764db2602daa92d0bd2a. Nas consultas npm por versão, nenhuma das três apresentou dist.attestations.

Filtrar apenas pelo campo optional manteria seis caminhos adicionais — @parcel/watcher, node-addon-api, detect-libc, is-glob, is-extglob e picomatch. A proposta recalcula dependências e peers a partir do manifesto reduzido e exige explicitamente o esbuild da plataforma. Exclui as restantes arestas opcionais. Não aplicar uma omissão global de opcionais sem garantir o binário correto.

| Perfil | Caminhos | Bytes dos arquivos | Binário esbuild 0.28.2 | Bytes do binário |
|---|---:|---:|---|---:|
| linux-x64 | 121 | 9 784 854 | [package/bin/esbuild](https://registry.npmjs.org/@esbuild/linux-x64/0.28.2) | 11 427 952 |
| windows-x64 | 121 | 9 872 725 | [package/esbuild.exe](https://registry.npmjs.org/@esbuild/win32-x64/0.28.2) | 11 694 592 |

Cada perfil preserva os 78 caminhos mapeados. Dos 121, 120 têm aviso separado no índice. O restante é o esbuild nativo. A lista serve para confronto posterior com os ficheiros efetivamente presentes. Não é um lock instalável. Não foram demonstrados o funcionamento sem watcher, a ausência de outros recursos incorporados ou o comportamento dos scripts de instalação, que permanecem desativados.

## Proveniência e avisos

Conferidos os SRI dos cinco arquivos nativos e do Sass antes de inspecionar os membros em memória. Os registos de [Linux](https://registry.npmjs.org/-/npm/v1/attestations/@esbuild%2flinux-x64@0.28.2) e [Windows](https://registry.npmjs.org/-/npm/v1/attestations/@esbuild%2fwin32-x64@0.28.2) contêm declarações SLSA v1 com o SHA-512 de cada arquivo e a mesma [execução declarada](https://github.com/evanw/esbuild/actions/runs/31275288675/attempts/1). A referência é o [workflow](https://github.com/evanw/esbuild/blob/609683d892977362a0f99026cb74b96263d728a9/.github/workflows/publish.yml) no commit 609683d892977362a0f99026cb74b96263d728a9. Isto não prova duas compilações independentes.

- [LICENSE.md de esbuild](https://github.com/evanw/esbuild/blob/609683d892977362a0f99026cb74b96263d728a9/LICENSE.md) tem SHA-256 b40ec5baec7bb34fa5b1c09521fa3cd52d5fad7adafed74932a2010d3612a681.
- [go.version](https://github.com/evanw/esbuild/blob/609683d892977362a0f99026cb74b96263d728a9/go.version) indica 1.26.5. Ambos os binários contêm a sequência go1.26.5. [LICENSE de Go](https://github.com/golang/go/blob/go1.26.5/LICENSE) tem SHA-256 911f8f5782931320f5b8d1160a76365b83aea6447ee6c04fa6d5591467db9dad.
- [go.mod](https://github.com/evanw/esbuild/blob/609683d892977362a0f99026cb74b96263d728a9/go.mod) identifica golang.org/x/sys em c0bba94af5f8. [LICENSE](https://github.com/golang/sys/blob/c0bba94af5f85fbad9f6dc2e04ed5b8fac9696cf/LICENSE) tem SHA-256 2d36597f7117c38b006835ae7f537487207d8ec407aa9d9980794b2030cbc067. [PATENTS de Go](https://github.com/golang/go/blob/go1.26.5/PATENTS) e [PATENTS de x/sys](https://github.com/golang/sys/blob/c0bba94af5f85fbad9f6dc2e04ed5b8fac9696cf/PATENTS) coincidem em 96f408bfae65bf137fc2525d3ecb030271c50c1e90799f87abf8846d8dd505cc.

Preservar os avisos aplicáveis. Uma sequência de texto não prova a composição do binário. Exigir revisão de terceiros incorporados, assinaturas, identidade e origem antes de promover qualquer material.

## Repetição

Executar `python -m scripts.f01_native linux-x64 inventory` ou substituir o sistema por `windows-x64`. Usar um modo por chamada com stdin binário.

- `inventory` recebe o package-lock.json original. O resumo SHA-256 cobre linhas ASCII por caminho ordenado, com caminho, SRI e tamanho separados por espaço e LF final.
- `archive` recebe o tgz original e confronta tamanho e SRI.
- `binary` recebe os bytes do membro indicado e compara SHA-256. Não extrai nem executa.
- `provenance` recebe a resposta npm de atestações. Confere o SHA-256 do payload fixado e o sujeito contra o SRI. Não valida o envelope, assinatura ou certificado. A segunda declaração de publicação não é autenticada.

Os hashes estão em [PROFILES](../scripts/f01_native.py). Os oito casos reais passaram, assim como a rejeição das seis trocas entre plataformas nos três últimos modos. Testes sintéticos com `python -m unittest tests.test_f01_native`. Sem alterações aos planos ou aos gates.
