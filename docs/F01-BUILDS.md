# F01 — preparação de compilações próprias

[Reserva #7](https://github.com/croquete1/BioLab-Workbench/issues/7#issuecomment-7913118544), base `d96863a7c2b5ecb51389dd6d5b0e9e39b1f164ef`. O proprietário aprovou em sessão a preparação. A [ferramenta offline](../scripts/f01_build_plan.py) não cria processos, não acede à rede e não executa o plano. Não há assinatura, autorização de compilação ou aprovação de distribuição implícita. Revisão técnica por agente, não independente.

A [verificação adicional dos materiais](F01-MATERIALS.md) propõe um lock de viewer separado. A proposta não altera nenhum dos seis planos abaixo.

## Planos para revisão

A partir da raiz, executar `python -m scripts.f01_build_plan rdkit linux-x64 --plan`. Substituir o candidato por molstar ou openmm e o sistema por windows-x64 conforme a linha. Cada SHA-256 cobre o JSON do plano ordenado por chave, ASCII, sem espaços separadores nem LF final. Alterar um pin ou limite requer nova revisão.

| Candidato | Sistema | SHA-256 do plano de preparação |
|---|---|---|
| rdkit | linux-x64 | edf99cbf61c12c80e56a71a4870c46635f962d235bb85921867c8ae2ed3999d8 |
| rdkit | windows-x64 | 12262b3006a858a877ac66b7b22ce74b8c425d2ec8addc477797adc64a38000a |
| molstar | linux-x64 | cdcef0f5095b5834c77c31fd4e150d9d1b5038fcf4057984aeac3e37e3f20a95 |
| molstar | windows-x64 | c5f4bd2790ccdd7a01924be50a3d303b58ea645a17d0fade7dab326d6888b02e |
| openmm | linux-x64 | 8059798101530fc41590ac399f4b25af080c693d217cafee5ef137b3acf0f32c |
| openmm | windows-x64 | 9bc6edcaeee77dc9695c46790320871a6c4ea5037dd0f09bb747dd3d2599cb13 |

## Origem e materiais

Em 2026-12-21, as árvores recursivas GitHub dos três commits fixados, sem truncamento, e 12 ficheiros de receita, manifesto e licença coincidiram com os pins. O inventário inclui as entradas não diretório, no formato binário de `git ls-tree -rz --full-tree <commit>`. A identidade da árvore não valida uma cópia de trabalho alterada. Conferir os objetos e montar apenas ficheiros regulares aprovados a partir da origem verificada, sem resolver links.

| Fonte | Entradas | Preparação e pendências |
|---|---:|---|
| [RDKit](https://github.com/rdkit/rdkit/tree/2b54009e0b381fa12447402412dd0701d16f8138) | 6538 | Preservar wrappers CPython e testes C++. Fixados [Boost 1.90.0](https://github.com/boostorg/boost/tree/1bed2b0712b2119f20d66c5053def9173c8462a5), [Catch2 v3.4.0](https://github.com/catchorg/Catch2/tree/6e79e682b726f524310d55dec8ddac4e9c52fb5f) e [better-enums](https://github.com/aantron/better-enums/tree/c35576bed0295689540b39873126129adfa0b4c8) por commit. Confirmar submódulos, avisos e dependências da configuração real incluindo Boost.Python, Boost.NumPy e compressão. Fornecer as fontes antes de configurar. Não aceitar downloads CMake ou fallback para o host. |
| [Mol*](https://github.com/molstar/molstar/tree/1c8f9006168ce7a4d0e4fa590a4d413ec13eead7) | 1976 | Lock v3, 835 caminhos npm com SHA-512. O inventário não aprova a cache. Manter scripts de instalação desligados, incluindo esbuild, @parcel/watcher, @scarf/scarf e fsevents. Confirmar binários opcionais por plataforma e o funcionamento sem telemetria. Exigir manifesto final, avisos e prova offline sem os recursos excluídos. |
| [OpenMM](https://github.com/openmm/openmm/tree/b399af4725573963b46d6c1083fdcf7a37615857) | 2263 | Proposta de núcleo nativo CPU com testes de referência. Excluir nove ligações simbólicas documentais e os 97 recursos de wrappers/python/openmm/app/data. Conferir a lista final de ficheiros, incluindo cópias renomeadas por hash. O perfil não demonstra compatibilidade Python, GPU ou equivalência da distribuição integral. |

Usar cada modo com os mesmos argumentos de candidato e sistema. Fornecer stdin binário sem conversão de texto. Em Windows, evitar pipelines que recodifiquem bytes. Não extrair nem executar o conteúdo para o validar.

| Modo | Entrada e resultado |
|---|---|
| `--check-material git-tree` | Inventário Git completo, com NUL após cada entrada. |
| `--check-material NOME` | Bytes originais de um ficheiro listado em source.files. |
| `--check-tool NOME` | Arquivo original listado em tool_sha256 para o par candidato/sistema. Compara o digest em fluxo, sem verificar novamente a assinatura. |
| `--npm-inventory` | package-lock.json original. Devolve caminhos, versões, URLs e integridade, sem downloads. |
| `--viewer-patch` | scripts/build.mjs original. Devolve diff unificado para revisão. Confere o digest antes e depois da transformação. |
| `--measure` | Um artefacto final até 512 MiB. Regista tamanho, SHA-256 e plano escolhido. |
| `--compare` | Array JSON de duas medições. Rejeita chaves repetidas, tipos errados, planos e bytes divergentes. |
| `--check-statements` | Objeto JSON com measurements e statements, dois elementos em cada array. Verifica campos e coerência, sem validar assinaturas. |

O patch Mol* gera SHA-256 `6d358f2ad92077fdec50f2e5781d732579472c6a993b8cc406baabd53133db40` em UTF-8/LF. Fixa o timestamp em milissegundos a partir do commit, pede metafile nos dois contextos esbuild e usa criação exclusiva para os inventários. Conferir o pós-patch `8aa1f77b9f9309c0cc67aa0114de06f5e8ffc45cc9b0959cdf188dee99d234cd` antes de montar a fonte só de leitura. Só foi validada a transformação estática. Uma referência a ficheiro excluído, um output extra ou metadados em falta devem bloquear o empacotamento.

## Evidência das ferramentas

SHA-256 dos 12 arquivos recalculado em fluxo e conferido com os pins. Nenhuma ferramenta candidata foi instalada ou executada. As validações usaram utilitários já instalados. Não confundir atestação de publicação, assinatura de manifesto e proveniência de compilação.

| Ferramenta | Evidência por Windows e Linux x64 |
|---|---|
| [LLVM 23.1.7](https://github.com/llvm/llvm-project/releases/tag/llvmorg-23.1.7) | Bundles SLSA v1 verificados com sigstore 4.1.1, emissor GitHub Actions, workflow llvm/llvm-project/.github/workflows/release-binaries.yml na tag llvmorg-23.1.7, índices 4204131438 e 4204224307. A tag anotada válida aponta a 6532c21545b74e8dbc62183785d397da73e2442e. gh release verify não encontrou atestação separada da release. |
| [CPython 3.15.3 standalone](https://github.com/astral-sh/python-build-standalone/releases/tag/20261215) | SLSA v1 verificada para astral-sh/python-build-standalone/.github/workflows/release.yml em refs/heads/main, commit e71e6429170678ded6b7c5033cb9a71254df6260, índice 4425778518. O sujeito usa o sufixo 20261215T1428. A publicação renomeia o ficheiro, mantendo o digest. O verificador JS não validou o timestamp do envelope GitHub de release. O verificador específico `gh release verify 20261215 --repo astral-sh/python-build-standalone` validou a release e os dois nomes finais com esses hashes. |
| [Node.js 24.22.3](https://nodejs.org/dist/v24.22.3/SHASUMS256.txt) | Assinatura destacada verificada por gpgv com o [chaveiro ativo fixado](https://github.com/nodejs/release-keys/tree/aa9c60e03ede6da1e133786ee621a6083b3a5e71/gpg-only-active-keys). Fingerprint 5BE8A3F6C8A5C01D106C0AD820B1A390B168D356. |
| [CMake 4.5.1](https://pypi.org/project/cmake/4.5.1/) | Publicação PyPI v1, scikit-build/cmake-python-distributions, build.yml, tag 4.5.1, índices 4195056113 e 4195056183. |
| [Ninja 1.13.2](https://pypi.org/project/ninja/1.13.2/) | Publicação PyPI v1, scikit-build/ninja-python-distributions, build.yml, tag 1.13.2, índices 2653801092 e 2653801315. |
| [NumPy 2.5.5](https://pypi.org/project/numpy/2.5.5/) | Publicação PyPI v1, numpy/numpy-release, wheels.yml, refs/heads/maintenance/2.5.x, índices 3910882067 e 3910880105. |

Para as seis wheels, obter os envelopes da [API de integridade](https://docs.pypi.org/api/integrity/) por ficheiro. A validação usou os bytes DSSE originais, certificado e entradas de transparência num bundle Sigstore v0.3 com payloadType application/vnd.in-toto+json. Confirmados emissor https://token.actions.githubusercontent.com, URI do workflow e ref indicados, predicado de publicação, sujeito único, nome e digest do ficheiro. Atestações de publicação não descrevem a composição nativa.

## Limites e sequência de validação

1. Fechar os materiais restantes. Fixar imagens por digest, sysroot Linux, SDK e runtime MSVC no Windows, dependências transitivas, licenças e avisos. Recusar qualquer resolução implícita. Fixar caminhos de trabalho, locale e timestamps. Validar compatibilidade do compilador e SDK. Os rótulos dos runners não fixam as imagens.
2. Rever e provar o isolamento antes de executar. Proposta por compilação em ambiente descartável sem rede, privilégios, GPU, credenciais ou cache partilhada, fonte só de leitura, dois CPUs, 6 GiB de RAM, 10 GiB temporários, 128 processos e 3600 segundos. Falhar se algum limite não for imposto. Destruir o ambiente também em falha ou cancelamento. Estes valores não alteram os limites do smoke.
3. Após revisão qualificada e aprovação específica por SO, produzir dois builds limpos em execuções distintas. Repetir a configuração e o inventário de entradas. Registar RAM, disco, tempo, falhas, testes, SBOM, avisos, ficheiros e hashes. Comparar os bytes finais sem remover diferenças depois da compilação. Nunca usar o próprio processo de build para atestar o seu resultado.
4. Vincular a identidade de um produtor independente ao workflow e commit aprovados. O produtor deve calcular o digest diretamente sobre a entrega imutável. Assinar fora do ambiente não confiável, sem expor chaves ou tokens ao build. Verificar cada bundle contra raiz de confiança, emissor, identidade, digest de origem e do workflow, transparência, sujeito e bytes. O produtor ainda não está configurado. Não confiar em JSON fornecido pelo candidato.
5. Só depois confrontar os campos dos dois statements verificados. O perfil proposto usa in-toto Statement v1 e SLSA provenance v1, buildType `https://github.com/croquete1/BioLab-Workbench/build/f01/v1` como identificador, sujeito único artifact e externalParameters limitado a plan_sha256. Exige definições iguais, materiais de origem e ferramentas, identificadores de execuções GitHub distintos e builder GitHub-hosted. O [teste sintético](../tests/test_f01_build_plan.py) exemplifica o formato. Estender a lista obrigatória ao fechar o lock. Campos coerentes não provam assinatura, isolamento ou independência.
6. Só considerar o smoke após aceitação das provas e nova revisão do runner. Os planos de preparação não são âmbitos executáveis. Os gates atuais permanecem fechados. Não reutilizar autorizações antigas.

Validação local sem upstreams com `python -m unittest tests.test_f01_build_plan tests.test_f01_artifact_smoke tests.test_f01_sandbox tests.test_docs_links tests.test_roadmap`. A preparação não fecha critérios da F01.
