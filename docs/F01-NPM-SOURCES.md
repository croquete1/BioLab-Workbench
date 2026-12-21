# F01.1 — comparação dos arquivos npm sem SLSA

[Reserva](https://github.com/croquete1/BioLab-Workbench/issues/7#issuecomment-7917553703) na base ecda392f761803f0fab24b0a8b01e51473e7cbe3. Revisão técnica por agente — não independente. Windows, 2026-12-21. Sem instalação ou execução dos pacotes.

## Resultado e decisão proposta

O [inventário de comparações](f01-npm-sources.json) cobre os 112 caminhos sem proveniência SLSA anunciada nos [perfis do viewer](F01-NPM-PROVENANCE.md). Contagem por ficheiro regular do arquivo npm, incluindo documentação, manifestos, mapas e declarações de tipos.

| Âmbito | Total | Bytes iguais no mesmo caminho | Conteúdo diferente | Sem ficheiro regular no caminho |
|---|---:|---:|---:|---:|
| Ficheiros | 4441 | 944 | 50 | 3447 |

Onze arquivos têm correspondência em todos os ficheiros. Dez usam o gitHead indicado pelo registo e tslib usa a tag da versão. Estes são candidatos prioritários para revisão de origem. A comparação é unidirecional e não abrange ficheiros adicionais no repositório, modos, timestamps ou o processo de empacotamento.

Dos 1496 ficheiros .js, .cjs e .mjs, 328 coincidem. Em 72 arquivos com JavaScript, todos esses ficheiros coincidem. Outros 29 têm pelo menos uma diferença ou ausência. Onze não contêm ficheiros com essas extensões. Estas contagens não medem código efetivamente incorporado no viewer. RxJS e fp-ts concentram 753 e 246 dos 1168 ficheiros JavaScript sem correspondência exata. Priorizar a revisão das receitas desses dois projetos e a identificação dos módulos usados. Não inferir adulteração a partir de saídas geradas ou movidas. Não promover nenhum dos 112 arquivos a compilação atestada.

## Receitas que concentram as diferenças

A [análise das ferramentas](F01-NPM-TOOLS.md) distingue a projeção das receitas do lock completo e documenta a limitação das assinaturas históricas.

- [RxJS 7.8.2](https://github.com/ReactiveX/rxjs/blob/e5351d02e225e275ac0e497c7b66eaa5f0c88791/package.json) gera CommonJS, ESM, ESM5 e declarações. A [preparação](https://github.com/ReactiveX/rxjs/blob/e5351d02e225e275ac0e497c7b66eaa5f0c88791/tools/prepare-package.js) transforma ESM5 após compilação. O lock v2 fixa TypeScript 4.2.4 e tem SHA-256 8374266c90a1cd40f77440767c36f445e627c0d5b7c622ab4211ed77ac9ad0e8. Dos 1160 caminhos além da raiz, 310 não têm integrity iniciado por sha512-.
- [fp-ts 2.16.11](https://github.com/gcanti/fp-ts/blob/09045f5819af260b5a6c4aeabdf2fbc8d9b9e335/package.json) usa duas configurações TypeScript, [prepara dist](https://github.com/gcanti/fp-ts/blob/09045f5819af260b5a6c4aeabdf2fbc8d9b9e335/scripts/build.ts) e formata declarações. O lock v2 fixa TypeScript 5.5.2 e tem SHA-256 8d71954fa82bd3f98f105867da9c6d592254d4198ce9c7f569e7a871df8ca459. Dos 530 caminhos além da raiz, 90 não têm integrity iniciado por sha512- e dois não têm resolved com o prefixo HTTPS do registo npm.

São contagens dos locks completos, incluindo desenvolvimento. Não assumir que os 400 caminhos sejam necessários. Identificar os módulos utilizados e o fecho de ferramentas de cada transformação. Exigir prova de integridade e origem por entrada antes de preparar a reprodução isolada. Excluir publicação e scripts de release.

## Referências

Para cada chave do lock, o índice fixa repo, commit e directory. O caminho de origem resulta da concatenação do diretório com o caminho relativo do membro, sem a primeira pasta do tgz. Não normalizar conteúdo nem procurar substitutos por nome. Conferir os objetos em https://github.com/OWNER/REPO/tree/COMMIT com os campos fixados.

- gitHead em 101 casos. Usar o commit declarado nos metadados npm da versão. Não assumir que esse campo está coberto pela assinatura do registo.
- tag em [tslib v2.9.1](https://github.com/microsoft/tslib/tree/v2.9.1), resolvida para o SHA registado.
- history em dez caminhos de [DefinitelyTyped](https://github.com/DefinitelyTyped/DefinitelyTyped). Usar a alteração mais recente do diretório até ao segundo de publicação declarado. São referências candidatas. Nem a data nem a escolha do commit têm prova de origem. Incluir os subdiretórios de tipos da versão, em particular ts5.0 em React.

## Reprodução offline

Para cada arquivo, comparar a lista de membros com a árvore do commit. Confirmar que não está truncada. Usar apenas ficheiros regulares, sem seguir links. Para cada caminho presente, ler os bytes originais e calcular SHA-256. Preparar um objeto JSON UTF-8 com todas as chaves relativas do tgz e os hashes da fonte em hexadecimal minúsculo. Usar null apenas para um caminho confirmado ausente. Interromper em erros de rede ou leituras incompletas.

Enviar por stdin binário o comprimento do JSON em oito bytes sem sinal big-endian, o JSON e o tgz original sem separadores. Exemplo de chamada para um dos caminhos, com os dados preparados separadamente.

~~~text
python -m scripts.f01_npm_sources node_modules/debug
python -m unittest tests.test_f01_npm_sources
~~~

O verificador confere o tamanho e os dois hashes do tgz antes de o ler em memória. O resumo da comparação usa SHA-256 de JSON ASCII compacto das triplas ordenadas por caminho, com caminho, SHA-256 publicado e SHA-256 de origem ou null. Uma alteração de qualquer posição invalida o resumo. O verificador não autentica o servidor de origem nem revalida assinaturas. A segunda recolha e comparação reproduziu os 112 resumos. Manter as exigências de revisão, direitos, isolamento e reprodução independente.
