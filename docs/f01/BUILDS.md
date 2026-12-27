# F01 — preparação de compilações próprias

Os dois planos Mol* exigem nova revisão para o [perfil restrito](VIEWER.md#mol-5140--perfil-de-teste-jscss). Invalidar os hashes anteriores. Além de --viewer-patch, rever os dois diffs --patch. Incluir os originais, os derivados em viewer-inputs/src/apps/viewer/ e f01-viewer-notices.json com LF.

[Reserva #7](https://github.com/croquete1/BioLab-Workbench/issues/7#issuecomment-7913118544), base `d96863a7c2b5ecb51389dd6d5b0e9e39b1f164ef`. O proprietário aprovou em sessão a preparação. A [ferramenta offline](../../scripts/f01_build_plan.py) não cria processos, não acede à rede e não executa o plano. Não há assinatura, autorização de compilação ou aprovação de distribuição implícita. Revisão técnica por agente, não independente.

## Segunda versão dos planos

[Reserva F01.1](https://github.com/croquete1/BioLab-Workbench/issues/7#issuecomment-7914233835), base `b584058c6084ad2d758802f6d3496d3cc3cab576`. A preparação da [seleção de materiais](VIEWER.md#f011--materiais-do-viewer-e-exclusões-openmm) foi aprovada na #492. A versão v2 liga os ficheiros de origem fixados, os arquivos auxiliares, o índice de exclusão e a seleção npm aos respetivos planos. Os seis identificadores mudaram. Conservar os relatórios v1 como evidência histórica. Regenerar as medições no novo âmbito e nunca converter autorizações anteriores. O formato in-toto/SLSA mantém-se. O campo plan_sha256 distingue as versões.

A verificação de campos rejeita materiais adicionais mesmo quando os dois produtores declaram o mesmo extra. Exige o conjunto exato de URI e digest, sem duplicados, e definições de build idênticas, incluindo a ordem das entradas entre as duas execuções. Cada definição contém apenas buildType, externalParameters e resolvedDependencies. Não omitir dependências para fazer coincidir o conjunto. Uma entrada nova requer revisão dos pins e novo plano. A composição real ainda não foi demonstrada.

## Planos para revisão

Após a #504, rever os quatro planos nativos com o novo material obrigatório f01-toolchain.json em UTF-8/LF. Regenerar todas as medições, deltas e declarações afetadas. Não reutilizar autorizações ou resultados dos identificadores anteriores. Os dois planos Mol* não mudaram. Consultar a [seleção de caminhos e a verificação de cache](TOOLCHAIN.md#f011--seleção-das-ferramentas-nativas).

A partir da raiz, executar `python -m scripts.f01_build_plan rdkit linux-x64 --plan`. Substituir o candidato por molstar ou openmm e o sistema por windows-x64 conforme a linha. Cada SHA-256 cobre o JSON do plano ordenado por chave, ASCII, sem espaços separadores nem LF final. Alterar um pin ou limite requer nova revisão.

| Candidato | Sistema | SHA-256 do plano de preparação |
|---|---|---|
| rdkit | linux-x64 | c47bd99ff2b176128fb5736bf7b88a752bf0e49ec6d20caf304905aee27440c2 |
| rdkit | windows-x64 | 4630eaace5751f855811a1d3740ac79cea55d72e3d7bac1f355af45869393858 |
| molstar | linux-x64 | 6cca2cb9ad8f00b0421538ceb184e947c26d26567c670e9ad987fbdbfb950e9e |
| molstar | windows-x64 | 0dd0a95652de149170453330a4d29814d5d9ff148181b83802e9ba3b71e842be |
| openmm | linux-x64 | 29a3657e5289664ae59697f8dee0359ee85f47b1526cdd84dbe8449c433ccfe5 |
| openmm | windows-x64 | 6c2860c7d96717014df14144f07a9360f82e1dbdca271d615b864c081fa46914 |

## Origem e materiais

Em 2026-12-21, as árvores recursivas GitHub dos três commits fixados, sem truncamento, e 18 ficheiros de receita, manifesto e licença coincidiram com os pins. O inventário inclui as entradas não diretório, no formato binário de `git ls-tree -rz --full-tree <commit>`. A identidade da árvore não valida uma cópia de trabalho alterada. Conferir os objetos e montar apenas ficheiros regulares aprovados a partir da origem verificada, sem resolver links.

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
| `--required-materials` | Lista de entradas obrigatórias da versão atual, sem ler stdin. São 22 para RDKit, 16 para Mol* e 33 para OpenMM por sistema. |
| `--check-input NOME` | Bytes originais específicos do candidato, até 512 MiB. Usar o nome exato de input_sha256. Para o índice JSON, usar o blob Git com LF, sem conversão Windows. |
| `--check-tool NOME` | Arquivo original listado em tool_sha256 para o par candidato/sistema. Compara o digest em fluxo, sem verificar novamente a assinatura. |
| `--npm-inventory` | package-lock.json original. Devolve caminhos, versões, URLs e integridade, sem downloads. |
| `--viewer-patch` | scripts/build.mjs original. Devolve diff unificado para revisão. Confere o digest antes e depois da transformação. |
| `--measure` | Um artefacto final até 512 MiB. Regista tamanho, SHA-256 e plano escolhido. |
| `--compare` | Array JSON de duas medições. Rejeita chaves repetidas, tipos errados, planos e bytes divergentes. |
| `--check-statements` | Objeto JSON com measurements e statements, dois elementos em cada array. Verifica campos e coerência, sem validar assinaturas. |
| `--check-observed` | Três blocos binários em stdin. Primeiro o array JSON dos dois statements, depois os dois artefactos na mesma ordem. Mede os bytes diretamente e aplica o mesmo perfil de verificação. |

Para `--check-observed`, prefixar cada bloco pelo seu tamanho real em 8 bytes sem sinal, big-endian. Limites de 2 MiB para o JSON e 512 MiB por artefacto. Não incluir medições pré-calculadas nem bytes adicionais. Exemplo de invocação com stdin binário preparado pelo produtor responsável pelos dois artefactos — `python -m scripts.f01_build_plan rdkit linux-x64 --check-observed`. O formato é comum aos seis planos. O teste test_observed_all_plans exemplifica a construção dos blocos.

A comparação deteta substituições mesmo com o mesmo tamanho se o digest divergir do sujeito declarado. Repetir os mesmos bytes com declarações fabricadas pode produzir coerência local. Exigir verificação externa das assinaturas, origem e independência das execuções. O modo não descomprime o conteúdo, não atesta direitos e mantém execução bloqueada.

O patch Mol* gera SHA-256 `6d358f2ad92077fdec50f2e5781d732579472c6a993b8cc406baabd53133db40` em UTF-8/LF. Fixa o timestamp em milissegundos a partir do commit, pede metafile nos dois contextos esbuild e usa criação exclusiva para os inventários. Conferir o pós-patch `8aa1f77b9f9309c0cc67aa0114de06f5e8ffc45cc9b0959cdf188dee99d234cd` antes de montar a fonte só de leitura. Só foi validada a transformação estática. Uma referência a ficheiro excluído, um output extra ou metadados em falta devem bloquear o empacotamento.

## Dependências adicionais de RDKit

Para RDKit e OpenMM, consultar a [seleção de membros das ferramentas nativas](TOOLCHAIN.md#f011--seleção-das-ferramentas-nativas) antes de avaliar o resultado da resolução CMake. Os quatro identificadores nativos foram atualizados para incluir a seleção.

A leitura estática de 248 ficheiros CMakeLists.txt ou .cmake de RDKit e 67 de OpenMM procurou referências a aquisições externas. Não cobre todos os scripts nem a configuração efetiva. O plano desliga explicitamente os downloads opcionais de [fontes Comic Neue](https://github.com/rdkit/rdkit/blob/2b54009e0b381fa12447402412dd0701d16f8138/Code/GraphMol/MolDraw2D/CMakeLists.txt) e [PubChem Shape](https://github.com/rdkit/rdkit/blob/2b54009e0b381fa12447402412dd0701d16f8138/External/pubchem_shape/CMakeLists.txt) e mantém os testes C++ ativos. A proposta restringe o perfil ao teste mínimo. A compatibilidade com desenho, renderização e extensões opcionais não foi provada.

Os quatro arquivos foram lidos em fluxo, sem extração para disco. O [módulo de pins](../../scripts/f01_pins.py) fixa os SHA-256 verificados por --check-input. O nome local serve para comparação e não é interpretado como caminho pelo verificador.

| Entrada | Bytes | Origem e avisos |
|---|---:|---|
| boost_1_90_0.tar.bz2 | 170662122 | O [manifesto oficial](https://archives.boost.io/release/1.90.0/source/boost_1_90_0.tar.bz2.json) liga o digest ao commit 1bed2b0712b2119f20d66c5053def9173c8462a5. [Licença de raiz BSL-1.0](https://github.com/boostorg/boost/blob/1bed2b0712b2119f20d66c5053def9173c8462a5/LICENSE_1_0.txt). Rever os componentes efetivamente ligados. |
| Catch2.tar.gz | 1113426 | [Arquivo por commit](https://codeload.github.com/catchorg/Catch2/tar.gz/6e79e682b726f524310d55dec8ddac4e9c52fb5f). LICENSE.txt, BSL-1.0, SHA-256 `c9bff75738922193e67fa726fa225535870d2aa1059f91452c411736284ad566`. |
| better-enums.tar.gz | 137228 | [Arquivo por commit](https://codeload.github.com/aantron/better-enums/tar.gz/c35576bed0295689540b39873126129adfa0b4c8). LICENSE.md, BSD-2-Clause, SHA-256 `e35e8f6bc2f8fa1e7956e9ec808fe7cbae60d97a0a9718135ad5aa5d02d06c49`. |
| RingDecomposerLib.tar.gz | 138000 | [Arquivo por commit](https://codeload.github.com/rareylab/RingDecomposerLib/tar.gz/7b1629781cfb7fda29716d1af14a6110bb553892) da tag v1.1.3_rdkit. [LICENSE](https://github.com/rareylab/RingDecomposerLib/blob/7b1629781cfb7fda29716d1af14a6110bb553892/LICENSE) com SHA-256 `510d2b0c6b68597ac15f227b3aa22ebe7041dbaf0d5a703efa33069e8bb35762`. GitHub indica NOASSERTION. Preservar atribuições, condições e exclusões de responsabilidade e rever a cláusula de não endosso. |

**Bloqueio de preparação da árvore.** O [CMake de RingFamilies](https://github.com/rdkit/rdkit/blob/2b54009e0b381fa12447402412dd0701d16f8138/External/RingFamilies/CMakeLists.txt) tenta descarregar a biblioteca se faltar o cabeçalho. Também prevê alterações condicionais a três ficheiros C e a um cabeçalho adicional em Windows. [RDGeneral](https://github.com/rdkit/rdkit/blob/2b54009e0b381fa12447402412dd0701d16f8138/Code/RDGeneral/CMakeLists.txt) gera três ficheiros na árvore e copia enum.h. Uma montagem apenas de leitura pode portanto falhar. staging_review regista estes destinos para revisão, sem conceder escrita. Manter a fonte original imutável. Antes de compilar, demonstrar redirecionamento para árvore derivada descartável e comparar o diff com os destinos autorizados. Rejeitar resolução de rede, alterações imprevistas ou reutilização de uma árvore modificada.

### Verificação da cópia de trabalho RDKit

[Reserva complementar](https://github.com/croquete1/BioLab-Workbench/issues/7#issuecomment-7914430994). Para comparar duas observações usar `python -m scripts.f01_staging linux-x64` ou o equivalente windows-x64. O [verificador](../../scripts/f01_staging.py) só lê JSON de stdin. O [teste sintético](../../tests/test_f01_staging.py) fornece o esquema. O objeto contém plan_sha256 e deltas, um par de mapas completos de alterações, indexados pelos caminhos relativos indicados em recipe.staging_review. Cada valor contém before e after em SHA-256 minúsculo, mais mode igual à cadeia 100644. O valor before é nulo para uma criação.

Os pins da receita são pares de digest inicial e previsão estática do digest final. As projeções de RingFamilies reproduzem em memória as substituições de texto do CMake fixado para os bytes LF do arquivo original. Não foram observadas numa compilação. As sete entradas Linux e oito Windows incluem enum.h copiado sem alteração e três saídas de configuração sem digest final conhecido. Nestas três, o digest projetado nulo obriga a manter a revisão de conteúdo pendente mesmo quando as medições coincidem. Divergência, eliminação, caminho adicional, link declarado, modo inesperado ou alteração do identificador do plano fazem falhar a comparação.

A observação futura tem de ser recolhida fora do processo não confiável, verificando a árvore inicial, os tipos reais, hardlinks, reparse points, permissões e alterações completas. Duas declarações iguais não provam que o inventário esteja completo. O comparador não cria a cópia, não dá acesso de escrita e não implementa o isolamento.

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
5. Só depois confrontar os campos dos dois statements verificados. O perfil proposto usa in-toto Statement v1 e SLSA provenance v1, buildType `https://github.com/croquete1/BioLab-Workbench/build/f01/v1` como identificador, sujeito único artifact e externalParameters limitado a plan_sha256. Exige definições iguais, materiais de origem e ferramentas, identificadores de execuções GitHub distintos e builder GitHub-hosted. O [teste sintético](../../tests/test_f01_build_plan.py) exemplifica o formato. Fixar também os materiais ainda em falta antes de aprovar a receita final. Campos coerentes não provam assinatura, isolamento ou independência.
6. Só considerar o smoke após aceitação das provas e nova revisão do runner. Os planos de preparação não são âmbitos executáveis. Os gates atuais permanecem fechados. Não reutilizar autorizações antigas.

Validação local sem upstreams com `python -m unittest tests.test_f01_build_plan tests.test_f01_staging tests.test_f01_materials tests.test_f01_artifact_smoke tests.test_f01_sandbox tests.test_docs_links tests.test_roadmap`. A preparação não fecha critérios da F01.

## Correção documental do perfil OpenMM após a #520

[Reserva #7](https://github.com/croquete1/BioLab-Workbench/issues/7#issuecomment-7930880904) sobre 3399ad8ef53576e6098c83f907fb56d623857ba3. [Aprovação do proprietário em regime F01 assistido](https://github.com/croquete1/BioLab-Workbench/pull/520#issuecomment-7930875756) para avaliação documental de PME CPU e PocketFFT. Revisão técnica por agente — não independente.

A condição de erro do CMake é comum a Windows e Linux. Os dois planos passam a fixar BUILD_TESTING, OPENMM_BUILD_CPU_TESTS e OPENMM_BUILD_PME_PLUGIN em ON. Mantêm os testes de referência, a biblioteca CPU partilhada e as exclusões de GPU, wrappers, exemplos e recursos. Conferi os 11 ficheiros OpenMM do [índice](data/f01-openmm-inputs.json) contra o commit b399af4725573963b46d6c1083fdcf7a37615857. Além do CMake principal já obrigatório, os dois planos exigem mais nove ficheiros CMake e o cabeçalho PocketFFT, todos identificados por SHA-256. A lista de materiais passa de 12 para 22 por sistema.

Invalidar para novas medições os planos Linux 007f0aac e Windows 9d01bdf2. Conservar os relatórios históricos, regenerar as listas de materiais e exigir novas atestações para os identificadores completos da tabela. Não transferir aprovações. O diferencial review_only_delta do comparador Windows passa a vazio. A seleção de ferramentas continua inalterada, incluindo clang-cl no Windows. Esta correção resolve o conflito estático de opções. A execução, a compatibilidade, os direitos e a adoção de CLANG64 continuam pendentes.

## Inventário de componentes incorporados após a #523

[Reserva #7](https://github.com/croquete1/BioLab-Workbench/issues/7#issuecomment-7944855530) e [extensão](https://github.com/croquete1/BioLab-Workbench/issues/7#issuecomment-7944908101) sobre 851a62d0c8d70d50012b8bf5d73662db939f5db9. [Aprovação do proprietário em regime F01 assistido](https://github.com/croquete1/BioLab-Workbench/pull/523#issuecomment-7944847026) da exclusão da distribuição dos 106 pacotes fixados na #523. Revisão técnica por agente — não independente.

### Licenças específicas do perfil CPU

O [aviso geral](https://github.com/openmm/openmm/blob/b399af4725573963b46d6c1083fdcf7a37615857/docs-source/licenses/Licenses.txt) identifica MIT para API, Reference e CPU. Há condições adicionais nos próprios ficheiros. O [CMake de PME](https://github.com/openmm/openmm/blob/b399af4725573963b46d6c1083fdcf7a37615857/plugins/cpupme/CMakeLists.txt) inclui os .cpp de src no alvo partilhado. A [fábrica do plugin](https://github.com/openmm/openmm/blob/b399af4725573963b46d6c1083fdcf7a37615857/plugins/cpupme/src/CpuPmeKernelFactory.cpp#L7-L22) declara LGPL-3.0-or-later. O cabeçalho da fábrica e os dois ficheiros CpuPmeKernels têm permissões de tipo MIT. Manter a distinção por ficheiro.

Recomendação — manter PME e os testes no plano documental e adiar a redistribuição do plugin. Rever o pacote final, alterações, fontes correspondentes, avisos e as condições de ligação e substituição da biblioteca nos termos da [LGPL v3](https://github.com/openmm/openmm/blob/b399af4725573963b46d6c1083fdcf7a37615857/docs-source/licenses/LGPL.txt) e da [GPL v3](https://github.com/openmm/openmm/blob/b399af4725573963b46d6c1083fdcf7a37615857/docs-source/licenses/GPL.txt). O uso de um alvo partilhado não demonstra cumprimento. Excluir o plugin exigiria rever o perfil e resolver a dependência dos testes CPU descrita acima.

| Componente ou ficheiro | Evidência a preservar e lacunas |
|---|---|
| ReferencePME.h e ReferencePME.cpp | Dois avisos de tipo BSD de três cláusulas, com listas de autores diferentes. O .cpp inclui Evan Pretti. Conservar ambos, incluindo ressalvas e restrições de endosso. |
| serialization/src/dtoa.cpp e g_fmt.cpp | Avisos Lucent de anos diferentes. Preservar cada texto integral. |
| Hilbert | A implementação e o aviso geral especificam a atribuição «Hilbert Curve implementation copyright 1998, Rice University» onde o utilizador vê os direitos do produto. Verificar a apresentação final se incorporada. |
| PocketFFT e SFMT | Preservar os avisos dos autores e as condições nos ficheiros específicos. Incluir os créditos dos casos DCT-IV de PocketFFT. |
| AsmJit, irrXML e vecmath | Conservar origem, avisos e marcação de alterações segundo os textos de tipo zlib. Conferir os anos próprios de cada variante de AsmJit e os dois cabeçalhos vetoriais. |
| L-BFGS, Lepton e VkFFT | Há textos de tipo MIT. Validar as exceções por ficheiro. O diretório de VkFFT aparece na lista CMake, o que não comprova incorporação ou ativação de GPU. |
| Jama/TNT, Quern e csha1 | Existem declarações de domínio público em partes destas árvores. Não generalizar às restantes. O [NIST](https://math.nist.gov/tnt/download.html) declara domínio público para o seu software e pede atribuição. Os downloads de tnt_126.zip e jama125.zip devolveram HTTP 403. A comparação dos sete cabeçalhos consta da secção de proveniência abaixo. |

### Conferência de materiais

No [índice](data/f01-embedded-rights.json), fixei a árvore 1e37cf7dbd4f4876fcb8299dfbf3d643cffb9ecd do commit b399af4725573963b46d6c1083fdcf7a37615857. Conferi tamanho, identidade Git do blob e SHA-256 de 747 ficheiros. Inclui 243 membros de 12 bibliotecas, excluindo doc e example de irrXML, oito ficheiros de plugins/cpupme, 213 de openmmapi, 169 de platforms, 101 de serialization, nove de olla, três textos de licença e o CMake principal. A pesquisa literal nos primeiros 6 500 bytes de cada .c, .cpp, .h e .hpp encontrou o nome completo GNU Lesser General Public License na fábrica PME. Não identifica todas as variantes de licença nem substitui revisão humana.

Os planos Windows e Linux passam de 22 para 32 materiais. Exigem o índice e nove ficheiros adicionais, incluindo a fábrica PME, os textos LGPL e GPL, os dois avisos ReferencePME, os dois Lucent e os de AsmJit e SFMT. Invalidar os identificadores anteriores 628e4d39 e 68a7cbe9 para novas medições. Os hashes integrais na tabela acima vinculam o novo conjunto. Não reutilizar atestações. Sem alteração de opções, isolamento ou permissões.

Windows, Python 3.14.4. Repetir com `python -m scripts.f01_embedded_rights` e stdin binário com os conteúdos de files concatenados por chave ordenada, sem separadores. O [comparador](../../scripts/f01_embedded_rights.py) aceitou 10 800 359 bytes e rejeitou truncamento, sufixo e alteração de um bit. A aquisição inicial e a validação da árvore Git são externas.

O modo `--check-archive` recebe um arquivo por stdin. Compara o SHA-256 com os 106 excluídos, independentemente do nome. O pacote base-2022.06-1-any real foi rejeitado. Uma entrada sintética diferente manteve a redistribuição desautorizada. Não deteta automaticamente reempacotamento, extração, ligação estática ou cópias parciais. Exigir lista positiva do produto, mapa de ligação, dependências efetivas, avisos e revisão de direitos antes de distribuir.

## F01.1 — Proveniência dos cabeçalhos e separação do PME

Revisão técnica por agente — não independente. Base 67f3237, OpenMM b399af4725573963b46d6c1083fdcf7a37615857. O [manifesto](data/f01-openmm-boundary.json) vincula os dois planos a 33 materiais cada. Substituir os identificadores fbe13041 e 8416c66d pelos hashes completos da tabela. Não reutilizar medições anteriores.

### Comparação documental

O NIST também devolveu HTTP 403 para jama125src.zip. Comparei os arquivos originais referenciados pelos descritores Debian [libjama 1.2.5-2](https://deb.debian.org/debian/pool/main/libj/libjama/libjama_1.2.5-2.dsc) e [libtnt 1.2.6-3](https://deb.debian.org/debian/pool/main/libt/libtnt/libtnt_1.2.6-3.dsc). Conferi SHA-256 e tamanho dos arquivos orig e debian, incluindo o hash de debian/copyright em cada pacote. Os avisos identificam MathWorks/NIST para Jama e Roldan Pozo para TNT e declaram domínio público para os originais. Preservar atribuições e ressalvas. A comparação usa espelhos, sem autenticação das assinaturas dos descritores ou comparação direta dos ZIP NIST. Não prova o canal histórico de aquisição.

Os 26 objetos Git da [importação](https://github.com/openmm/openmm/commit/6fd7f3bbd14024553043323c0cce68769597d26a) correspondem aos conteúdos Debian. Na revisão selecionada, 22 são idênticos byte a byte. A tabela cobre os sete sem declaração local explícita e a quarta divergência detetada no conjunto completo.

| Ficheiros | Evidência no OpenMM |
|---|---|
| jama_lu.h, jama_qr.h, tnt_array3d_utils.h, tnt_math_utils.h | Idênticos à importação e aos originais comparados. |
| jama_eig.h, jama_svd.h | [Adaptação de JAMA 1.0.3](https://github.com/openmm/openmm/commit/cdc8d9dc0810d959eef144149939ec7a3618b208) com alterações de controlo e limites numéricos. |
| jama_cholesky.h | Mesma adaptação e [alteração posterior](https://github.com/openmm/openmm/commit/f55abcaa5f70fbafe25f290a008c7482e3dfce1a) na resolução de sistemas. |
| tnt_sparse_matrix_csr.h | [Alteração de qualificadores](https://github.com/openmm/openmm/commit/319018edf131cfd56c6bdff124e9bcd52c94272a) nos índices. |

Aceitar como evidência de origem para avaliação. Conservar os avisos do OpenMM e rever a cobertura das quatro modificações antes de distribuir. Não estender automaticamente as declarações dos originais às mudanças. Sem dados ou pesos neste lote.

### Fronteira de construção

O CMake principal cria OpenMM e exige o plugin para os testes CPU. OpenMMCPU e OpenMMPME declaram ligação ao núcleo e ambos instalam em lib/plugins. O CMake dos testes CPU liga os casos ConstantPotentialForce também a OpenMMPME. Os testes do próprio plugin ligam ao plugin e ao núcleo. Manter as bibliotecas partilhadas, os testes CPU e Reference e o plugin ativos, com bibliotecas estáticas desativadas. Excluir a cópia integral de lib/plugins. Separar OpenMMPME e a fábrica LGPL-3.0-or-later para revisão própria, sem remover ReferencePME do núcleo. Adiar distribuição até conferir mapas de ligação, dependências, carregamento efetivo, fontes correspondentes e avisos. A separação por nome não determina direitos nem demonstra funcionamento sem o plugin.

Windows, Python 3.14.4. Executar `python -m scripts.f01_openmm_boundary` com conteúdos binários concatenados sem separadores, por URL Debian ordenado e nome ordenado dentro de cada URL, depois os 26 caminhos libraries/jama/include/ do índice incorporado e os seis caminhos cmake do manifesto, cada grupo ordenado. Foram aceites 287 336 bytes. Truncamento, sufixo e inversão de um bit foram rejeitados. Os identificadores de objetos Git em changes seguem a ordem cronológica do manifesto. A aquisição e verificação do histórico Git ficam fora do comparador.

O mesmo comando com `--partition windows-x64` ou `--partition linux-x64` recebe por stdin três caminhos ASCII, um por linha. Usar lib/OpenMM.dll, lib/plugins/OpenMMCPU.dll e lib/plugins/OpenMMPME.dll em Windows, ou lib/libOpenMM.so, lib/plugins/libOpenMMCPU.so e lib/plugins/libOpenMMPME.so em Linux. A saída separa o plugin. O ensaio sintético rejeita omissões, duplicados, desvios de caminho e extras. Não lê binários, não valida um pacote completo e não autoriza execução nem redistribuição.

## F01.1 — Alterações locais de Jama/TNT e composição dos binários

Revisão técnica por agente — não independente. Base 32cc501, candidato OpenMM b399af4725573963b46d6c1083fdcf7a37615857. A aprovação da #525 cobre a origem e a separação documental. Não abrange a distribuição das alterações. O [manifesto histórico](data/f01-openmm-contributions.json) fixa as revisões, os commits de integração e os hashes de dez ficheiros. Os três textos docs-source/licenses/Licenses.txt identificam MIT para API, Reference e CPU. Nenhum nomeia Jama/TNT. Os dois CONTRIBUTING.md disponíveis em 2020 e 2025 não especificam a licença destas alterações. Em 319018ed a consulta do mesmo caminho devolveu 404. Os [termos gerais do OpenMM](https://docs.openmm.org/latest/userguide/library/01_introduction.html) distinguem componentes de terceiros. Não inferir direitos de uma biblioteca pelo aviso de quem a utiliza.

| Alteração | Evidência | Proposta de decisão |
|---|---|---|
| tnt_sparse_matrix_csr.h | [PR 1582](https://github.com/openmm/openmm/pull/1582), 319018ed, alteração de qualificadores em 2016. O cabeçalho original já tinha aviso. | Excluir da proposta de distribuição de fontes avulsas. Confirmar ausência no produto com dependências de compilação. |
| jama_svd.h | [PR 2626](https://github.com/openmm/openmm/pull/2626), cdc8d9dc, adaptação declarada de [JAMA Java 1.0.3](https://math.nist.gov/javanumerics/jama/). | Mesma exclusão prudencial. A referência Java identifica a origem da adaptação, sem resolver os direitos do delta C++. |
| jama_eig.h | Mesma PR 2626. Dois consumidores em Reference. | Adiar distribuição. Obter indicação explícita da cobertura da adaptação C++ ou avaliar outra revisão com direitos documentados. |
| jama_cholesky.h | PR 2626 e [PR 4870](https://github.com/openmm/openmm/pull/4870), f55abcaa. O último commit agrega a alteração de 2025. Consumidores em Reference e CPU. | Adiar distribuição de ambos os componentes até documentar a cobertura das duas alterações. Separar PME não elimina este uso. |

A ausência de declaração específica nos materiais examinados não estabelece proibição jurídica. Conservar atribuições, ressalvas NIST e avisos dos autores do OpenMM. Não retirar ficheiros à construção fixada, aos testes ou às fontes correspondentes exigíveis. Uma variante que substitua cabeçalhos requer nova revisão de proveniência e validação de equivalência. Sem dados ou pesos adicionais.

### Evidência de utilização

O [verificador](../../scripts/f01_openmm_composition.py) percorre os 747 ficheiros do índice e segue inclusões literais por nome de ficheiro dentro dos 26 cabeçalhos, com deteção de ciclos. Encontra jama_cholesky.h em CpuConstantPotentialForce.h e ReferenceConstantPotential.h, e jama_eig.h em ReferenceOrientationRestraintForce.cpp e ReferenceRMSDForce.cpp. Além destes quatro, também CpuConstantPotentialForce.cpp e ReferenceConstantPotential.cpp usam nomes qualificados JAMA ou TNT. Os seis incluem a fórmula de permissão MIT. Não encontrei consumidores externos de jama_svd.h ou tnt_sparse_matrix_csr.h por este método. A inclusão deste último em tnt.h não tem raiz externa observada. Macros, condicionais, comentários, geração de código e ficheiros fora do índice limitam esta análise.

Windows, Python 3.14.4. Em `python -m scripts.f01_openmm_composition`, fornecer por stdin os ficheiros históricos por SHA de alteração ordenado e caminho ordenado dentro de files, seguidos dos 747 ficheiros de f01-embedded-rights.json por caminho ordenado. Concatenar bytes sem separadores. O ensaio aceitou 10 884 509 bytes e rejeitou truncamento, sufixo e alteração de um bit no início ou no fim. O histórico das PRs foi conferido externamente. A ferramenta confirma os conteúdos e os identificadores Git dos cinco estados modificados dos quatro ficheiros.

### Inspeção estática por binário

Usar o mesmo módulo com `--image windows-x64 cpu`, substituindo o sistema por `linux-x64` e o papel por `core` ou `pme` conforme o ficheiro. Fornecer apenas os bytes de uma biblioteca por stdin, até 128 MiB. Não há carregamento nem resolução contra o sistema anfitrião. O leitor regista SHA-256, tamanho, papel declarado e dependências diretas por importações normais PE32+ ou DT_NEEDED em ELF64 little-endian x86-64. Rejeita importações PE diferidas, nomes com caminhos e ligações OpenMM inesperadas. CPU e PME devem importar o núcleo, sem dependência direta um do outro. O núcleo não deve importar bibliotecas com OpenMM no nome. Nomes versionados fora deste perfil requerem revisão.

Não há binários OpenMM nem mapas de ligação no checkout. O ensaio sobre version.dll e a extensão Python _ssl em Windows verifica leitura do formato. As entradas sintéticas PE e ELF exercitam as regras de dependências. Nenhuma destas provas identifica um produto OpenMM. O papel é declarado pelo operador. Um ficheiro renomeado, ligação estática, dependências transitivas ou carregamento dinâmico podem escapar à observação. O leitor não é um validador completo de executáveis nem uma autorização de utilização.

Para fechar a composição, relacionar os hashes reais dos três binários de cada sistema com a atestação do plano, entradas efetivas do compilador por objeto, mapas de ligação, dependências resolvidas e inventário de distribuição. Manter a execução, a ligação final e a redistribuição por confirmar. A ausência de binários é um bloqueio material.

## F01.1 — Cobertura Debian e alternativa para entregas com mapas

Revisão técnica por agente — não independente. Base af5abffc5f4702580d65555b6bc11f947b1ae1db, [reserva](https://github.com/croquete1/BioLab-Workbench/issues/7#issuecomment-7946561323). Consulta de 2026-12-22. Manter as decisões da #526.

### Cholesky e Eigenvalue

O [inventário de direitos Debian](https://salsa.debian.org/debichem-team/openmm/-/blob/1ca606c334e0bcc59bd19d6032cdde91b6a472f3/debian/copyright) de OpenMM 8.6.1+dfsg-3 tem uma entrada específica para libraries/jama/include/jama_* com atribuição Mathworks e NIST e identificador Jama-public-domain. A entrada genérica Expat não é a base desta conclusão. A API Salsa resolveu a tag debian/8.6.1+dfsg-3 para 1ca606c334e0bcc59bd19d6032cdde91b6a472f3. Os três ficheiros foram obtidos pela tag. O acesso direto por SHA devolveu HTTP 503 durante a repetição.

| Ficheiro | Bytes | SHA-256 |
|---|---:|---|
| debian/copyright | 30915 | 7cae559f4e0537313e94b5e3917f3f599062119cca72d3c9c5a24c143de36d92 |
| jama_cholesky.h | 5276 | 725148110a2d7eb82a482cb6756861051be68e361f50b9e630e6f6ed1c663f2d |
| jama_eig.h | 28407 | 40deb5e985eec09fb0a68d8c01a640687196abd7b4bae7bc456adeedbf1fd1eb |

Os dois cabeçalhos, incluindo as alterações identificadas na #526, coincidem integralmente com o [índice OpenMM](data/f01-embedded-rights.json). Conferi ainda o mesmo aviso no [pacote de manutenção Debian](https://deb.debian.org/debian/pool/main/o/openmm/openmm_8.6.1+dfsg-3.debian.tar.xz) SHA-256 d71449fdd9395f7e5e771a8eacc52062cfaf63a37b23988e34694061bba3a243. A única menção a jama nos patches inspecionados ocorre no contexto CMake de SIMDe.patch, sem edição dos dois cabeçalhos. Não verifiquei assinatura Debian nem equivalência de toda a árvore.

Proposta 1. Aceitar esta classificação como evidência documental externa para as cópias exatas. Não há atribuição específica aos autores das alterações C++ nessa entrada. Manter adiada a distribuição dos consumidores até esclarecer a cobertura com o titular ou obter revisão qualificada, preservando avisos. Não substituir silenciosamente as versões nem omitir fontes correspondentes. Sem parecer jurídico, integração de dados ou pesos.

### Comparação de canais

O [tag 8.6.1](https://github.com/openmm/openmm/releases/tag/8.6.1) aponta para b399af4725573963b46d6c1083fdcf7a37615857. A API GitHub devolveu zero assets anexos e zero runs disponíveis filtradas por esse SHA. O [índice simples PyPI](https://pypi.org/simple/openmm/) apresentou dez wheels 8.6.1 Windows AMD64 ou manylinux x86_64 sem URL de proveniência. A [API conda-forge](https://api.anaconda.org/release/conda-forge/openmm/8.6.1) listou 36 distribuições win-64 ou linux-64. O rótulo global LGPL-3.0-or-later desses pacotes e o campo de licença Python Software Foundation do [PyPI](https://pypi.org/pypi/OpenMM/8.6.1/json) não resolvem a classificação por componente. Não descarreguei pacotes binários. Estes metadados não demonstram uma entrega com mapas, as opções fixadas ou as duas execuções independentes exigidas.

### Proposta 2 — duas entregas reproduzíveis com mapas

Usar futuramente dois ambientes limpos do projeto, um por execução e por sistema, e o produtor de atestações separado previsto acima. O [comparador offline](../../scripts/f01_openmm_delivery.py) deriva um perfil experimental dos 33 materiais de cada plano e adiciona o próprio perfil como 34.º material. Sem alteração dos planos vigentes nem criação de workflow. O perfil é um contrato de evidência para revisão. Não instala ferramentas, não assina nem produz binários.

| Sistema | SHA-256 da proposta | Opção privada por alvo |
|---|---|---|
| linux-x64 | 432e410bb3ebd400e5dbc7c65cf33627bee63343f9bf49f37654d18a2734514a | LINKER:-Map=ALVO.map |
| windows-x64 | b4e82e411c65723f57e16553b4840790fab2b4e4e3a4380717fbe2bc040fc102 | LINKER:/MAP:ALVO.map |

Em eventual receita revista, aplicar [target_link_options](https://cmake.org/cmake/help/latest/command/target_link_options.html) a OpenMM, OpenMMCPU e OpenMMPME separadamente. Preservar todos os testes. Não usar uma opção global que sobrescreva o mesmo mapa. Confirmar o comando efetivo, formato dos mapas e reprodutibilidade em dois builds. A proposta Windows deriva de clang-cl/lld-link. Não transferir a opção para CLANG64, que exige novo perfil e revisão. Permanecem pendentes os materiais de construção, o isolamento, a identidade do produtor e a autorização por SO. Não confundir o contrato proposto com uma receita validada.

Repetir com Python 3.14.4 em Windows a partir da raiz.

- `python -m scripts.f01_openmm_delivery --debian` recebe os três ficheiros acima por stdin, na ordem da tabela e sem separadores. Foram aceites 64 598 bytes e rejeitados truncamento, sufixo e alteração do cabeçalho.
- `python -m scripts.f01_openmm_delivery --proposal linux-x64` ou o equivalente windows-x64 apresenta a proposta e os materiais. O digest cobre apenas o objeto proposal em JSON ASCII compacto com chaves ordenadas. Não reutilizar o digest do plano base.
- `python -m scripts.f01_openmm_delivery linux-x64` ou o equivalente windows-x64 recebe os mesmos três blocos de --check-observed. Cada entrega é o conteúdo do sujeito artifact. Contém nove blocos internos, por ordem core, cpu e pme. Cada trio contém binário, mapa bruto e inventário textual de dependências do compilador por objeto. Cada bloco externo e interno tem tamanho em oito bytes big-endian antes do conteúdo. O digest do sujeito cobre os nove blocos com os respetivos prefixos internos. Limites de 512 MiB por entrega, 128 MiB por imagem e 32 MiB por mapa ou inventário. Usar caminhos estáveis e texto sem NUL.

O comparador exige duas entregas idênticas, IDs de execução distintos, os 34 materiais, importações coerentes, objetos esperados nos mapas e inventários e referências esperadas a Cholesky e Eigenvalue. Rejeita repetição de conteúdos dentro de uma entrega, a fábrica PME nos outros alvos e referências inesperadas a SVD ou CSR. Estes testes são lexicais. Um nome num comentário, secção descartada ou inventário incompleto pode induzir em erro. Não provam associação semântica de cada objeto, autenticidade, independência nem ligação final. Exigir conferência externa de assinatura, identidade, entradas reais e mapas completos. Só existem ensaios sintéticos do formato, sem execução upstream.

## F01.1 — Termos à data das contribuições e qualificação do produtor

Revisão técnica por agente — não independente. [Reserva](https://github.com/croquete1/BioLab-Workbench/issues/7#issuecomment-7947290217), base fe8d3809470af00911809f5880b07eed7677f4db. Verificação de 2026-12-22. Manter as decisões das #526 e #527.

### Cobertura dos deltas C++

| Contribuição ao OpenMM | Termos GitHub consultados à data da abertura | SHA-256 do texto |
|---|---|---|
| [#2626](https://github.com/openmm/openmm/pull/2626), 2020-04-01, Eigenvalue e Cholesky | [D.6, vigência de 2019-11-13](https://github.com/github/site-policy/blob/c5d933162b56db36f3b64e425a24683694df9a23/Policies/github-terms-of-service.md) | 046a8d71d24f4065555a675b28c4e38f00245c3fe48af68975082b7276c6f135 |
| [#4870](https://github.com/openmm/openmm/pull/4870), 2025-03-29, Cholesky | [D.6, vigência de 2020-11-16](https://github.com/github/site-policy/blob/1f733ea7bb5b67002957e33d9678b427f4f2b7f0/Policies/github-terms/github-terms-of-service.md) | 003a8ab881f99726b177c8f1eb8f2e45eecd2a4842cd05dc3620776e7333f19c |

Conferi os mesmos hashes nas revisões de política 4e9e3265 e 285aedfa próximas das alterações. A cláusula D.6 remete as contribuições para os termos assinalados no repositório, com ressalva de acordos separados. Os avisos históricos do OpenMM abrangem componentes sob licenças diferentes. A cláusula não identifica qual deles cobre os deltas em libraries/jama. Não encontrei indicação específica de licença pelas expressões licen[cs], copyright, public domain, SPDX ou contributor agreement nos 14 comentários gerais, sete revisões e onze comentários de diff da #4870. A #2626 não devolveu comentários nem revisões. Nas 93 mensagens de commit consultei também Signed-off-by em vez de contributor agreement, sem correspondências. Pesquisa limitada ao texto disponível nas APIs públicas. Não exclui acordos externos.

**Proposta 1.** Conservar os termos históricos como evidência complementar à classificação Debian dos dois ficheiros exatos. Adiar distribuição até confirmação qualificada da abrangência dos avisos, sem presumir MIT nem estender o domínio público dos originais. A alternativa de regressar aos originais perde correções e exigiria revalidação. Não alterar os ficheiros ou os testes.

Pergunta preparada para os mantenedores, ainda não enviada.

> For OpenMM 8.6.1 at b399af4725573963b46d6c1083fdcf7a37615857, which license and notices cover the C++ changes to libraries/jama/include/jama_eig.h and jama_cholesky.h introduced by cdc8d9dc0810d959eef144149939ec7a3618b208, and the later changes to jama_cholesky.h in f55abcaa5f70fbafe25f290a008c7482e3dfce1a? Could you point to a statement covering redistribution of these changes in source and compiled forms, separately from the original NIST and MathWorks material?

### Prova externa de verificação

Windows, gh 2.105.0. O ficheiro de checksums da release não devolveu atestações. A verificação local do exemplo reusable-workflow-artifact com o bundle de teste do CLI também falhou na verificação do emissor. Não alterei a raiz de confiança. Usei como controlo positivo o [ZIP oficial do CLI](https://github.com/cli/cli/releases/download/v2.105.0/gh_2.105.0_windows_amd64.zip), SHA-256 8813a72c899900afaa10e3fec8fbc64b908c89dbfe837e95ed2fa500fc140627, sem extrair nem executar o seu conteúdo.

```powershell
$sha = 'e1219499a578b69e3437adaa31cd60614e23c802'
gh attestation verify gh_2.105.0_windows_amd64.zip --repo cli/cli --deny-self-hosted-runners --signer-workflow cli/cli/.github/workflows/deployment.yml --signer-digest $sha --source-ref refs/heads/trunk --source-digest $sha --predicate-type https://slsa.dev/provenance/v1 --format json
```

O [verificador oficial](https://cli.github.com/manual/gh_attestation_verify) aceitou a [execução 44202191449](https://github.com/cli/cli/actions/runs/44202191449/attempts/1). A troca apenas do signer-digest pela base deste lote foi rejeitada. O [comparador](../../scripts/f01_producer.py) leu o resultado real com referência de controlo cli/cli, IDs 212613049 e 59704711, e rejeitou separadamente alterações de workflow, SHA e ID do repositório. Esta publicação tem 21 sujeitos e buildType https://actions.github.io/buildtypes/workflow/v1. O builder identifica o workflow. Uma assinatura válida deste formato não satisfaz o sujeito único, o builder nem a definição F01.

### Perfil candidato do projeto

**Proposta 2.** Avaliar um job de assinatura separado dentro do mesmo workflow revisto, em runner GitHub alojado distinto do build. O único workflow atual, Document validation, não é um produtor elegível. Não foram criados workflows nem atribuídos acessos. O [modo personalizado de actions/attest v4.2.2](https://github.com/actions/attest/blob/1e69f48acb82d1966a394da916b4c1698aa569d6/src/predicate.ts) aceita um predicado JSON. Esta observação documental não qualifica a action, a sua cadeia de dependências ou o produtor. Manter o formato F01 exato. Rejeitar um predicado entregue pelo código compilado. O job de confiança deve medir a entrega imutável, reconstruir o predicado dos 34 materiais observados e obter a identidade de execução fora do ambiente não confiável. Não conceder ao build tokens de assinatura. Um workflow reutilizável com identidade distinta exigirá referência separada e nova revisão.

O ensaio exige o repositório público croquete1/BioLab-Workbench (1487464566), proprietário 16768315, refs/heads/main e emissor GitHub Actions. O SHA do produtor é o da revisão BioLab aprovada para o workflow. O SHA OpenMM pertence aos materiais. Não substituir um pelo outro. Obter externamente os dois resultados de verificação estrita com os parâmetros equivalentes ao controlo acima, fixando o workflow aprovado e a revisão de origem e de assinatura. Rejeitar qualquer falha antes de ler o JSON. O nome de ficheiro e o SHA devem vir da decisão revista, nunca do próprio certificado.

`python -m scripts.f01_producer SISTEMA FICHEIRO_WORKFLOW SHA` recebe quatro blocos por stdin, com tamanho de oito bytes big-endian antes de cada conteúdo. Primeiro os dois resultados JSON de gh, um por execução e até 2 MiB cada, depois as duas entregas da #527 pela mesma ordem. O leitor exige um resultado por JSON, confronta os campos de identidade e o URI de execução do certificado com a declaração, compara o payload DSSE descodificado com a declaração apresentada e reaplica o contrato de materiais, mapas e medições. Os testes sintéticos usam identidades fictícias em ambos os sistemas.

JSON exportado é falsificável. O comparador não valida certificados ou assinaturas, não comprova independência, isolamento, ligação final nem a veracidade dos materiais declarados. Mesmo uma correspondência integral mantém producer_qualified, attestation_verified, execution_authorized e redistribution_authorized falsos. Antes da qualificação faltam desenho e revisão independente da fronteira de confiança, autorização de âmbito e acessos, dois builds isolados por sistema, provas reais do produtor e verificação externa sobre as próprias entregas. Sem dados ou pesos adicionais. Sem parecer jurídico.

## F01.1 — Conferência dos registos de construção e assinatura

Revisão técnica por agente — não independente. [Reserva](https://github.com/croquete1/BioLab-Workbench/issues/7#issuecomment-7947705049), base 65023d4f31b68e5dd8ac1406159e11b603d89aa1. O proprietário autorizou a publicação da [pergunta aos mantenedores do OpenMM](https://github.com/openmm/openmm/discussions/5685). Aguardar indicação da licença aplicável a cada alteração. Conservar as exclusões e adiamentos da #526.

### Correção no comparador

A versão da #528 aceitava listas não vazias com a cadeia fixture no lugar dos objetos de assinatura e data. O teste positivo anterior reproduzia o problema. Agora cada assinatura precisa de sig em Base64 válido e não vazio e cada data de um timestamp UTC válido no formato observado. O formato de quatro blocos mantém-se disponível para exportações reais. Regenerar exportações incompletas com o verificador oficial. Não preencher campos à mão. Sem os registos adicionais a saída indica run_records_match falso.

O modo opcional `python -m scripts.f01_producer SISTEMA FICHEIRO_WORKFLOW SHA --runs JOB_BUILD JOB_ASSINATURA` compara as entregas com as duas tentativas observadas. Usar nomes de jobs completos da revisão aprovada, incluindo eventuais sufixos da matriz. A ordem dos oito blocos em stdin é a seguinte.

1. Resultados JSON das verificações externas A e B, conforme a #528.
2. Resposta da tentativa A e respetiva lista de jobs, depois o mesmo par para B. Para cada execução recolher separadamente os JSON de `repos/croquete1/BioLab-Workbench/actions/runs/ID/attempts/N` e do mesmo caminho com `/jobs?per_page=100`. Exigir lista completa com total_count. Se paginada, reunir todas as páginas, preservar o total e rejeitar IDs repetidos ou lacunas antes da comparação.
3. As entregas A e B descritas na #527.

Cada bloco tem prefixo de oito bytes big-endian. Cada JSON tem limite de 2 MiB. O perfil compara repositório, proprietário, origem da revisão, branch, evento, workflow, SHA, URI de execução e tentativa. Exige conclusão com sucesso, nomes sem ambiguidade, grupo GitHub Actions e etiqueta da plataforma do plano no build. Verifica a sequência temporal de construção, assinatura e registo da atestação. Para este ensaio restrito os quatro IDs de runner devem ser distintos. Diferenças de relógio, formatos ou nomes exigem análise separada. Sem confirmação de independência física ou de permissões a partir destes campos.

### Prova externa limitada

Windows, Python 3.14.4, gh 2.105.0. Repeti a verificação estrita do ZIP oficial da secção anterior. Comparei o resultado com a [tentativa 1](https://api.github.com/repos/cli/cli/actions/runs/44202191449/attempts/1) e os [cinco jobs](https://api.github.com/repos/cli/cli/actions/runs/44202191449/attempts/1/jobs) da publicação. O job windows terminou em 2026-11-17 às 23:57:07 UTC no runner 1024111031. O job release decorreu das 00:15:26 às 00:18:54 UTC do dia seguinte no runner 1024112686. O timestamp verificado de 00:16:49 está nesse intervalo. O comparador rejeitou separadamente a troca de tentativa, a contagem incompleta, a reutilização do runner e o início do job posterior à atestação.

Este controlo exercita uma só tentativa externa em windows-2022. Não é uma entrega BioLab. O percurso de oito blocos foi testado com entradas sintéticas em ambos os perfis. Os registos exportados podem ser adulterados. A sequência observada não prova a transferência imutável do produto entre jobs nem que apenas o job independente podia assinar. Exigir revisão da configuração efetiva, isolamento e permissões, prova de transferência por digest e verificação externa das duas entregas antes de qualificar o produtor. Sem mudança de política, novos acessos ou execução de upstreams.

## F01.1 — Conferência dos artefactos transferidos entre jobs

Revisão técnica por agente — não independente. [Reserva #7](https://github.com/croquete1/BioLab-Workbench/issues/7#issuecomment-7950754801), base 8113f60e58f2bbe06d8f0384a75ee4ecd7d0e52d. O [comentário na discussão OpenMM](https://github.com/openmm/openmm/discussions/5685#discussioncomment-20623833) apresenta a aplicação de MIT como inferência pessoal e sugere uma entrada específica no inventário de licenças. Não altera o adiamento da distribuição definido na #526.

### Transferir o ficheiro medido sem reempacotamento

O [contrato de upload-artifact v7.0.2](https://github.com/actions/upload-artifact/blob/cf430e030ddbb5b0abf93d22962f4752f3646cd9/action.yml) permite transmitir um ficheiro individual com `archive: false`. O nome vem do ficheiro. Para o perfil experimental usar o nome literal artifact, com os nove blocos da #527. Os ficheiros das duas execuções têm de ter IDs distintos e conteúdo idêntico. O digest de um ZIP intermédio pode diferir do digest do sujeito. Não aceitar essa diferença como equivalência nem traduzir hashes. Avaliar o modo sem arquivo, mantendo pendentes a revisão da action e a qualificação da cadeia de confiança.

Com `python -m scripts.f01_producer SISTEMA FICHEIRO_WORKFLOW SHA --transfers JOB_BUILD JOB_ASSINATURA` fornecer dez blocos com os mesmos limites e comprimentos de --runs. Começar pelas duas exportações verificadas externamente. Para A e depois B, fornecer a tentativa, os jobs e a [resposta REST de um artefacto](https://docs.github.com/en/rest/actions/artifacts#get-an-artifact) recolhida pelo respetivo ID. Terminar pelas duas entregas brutas. Os modos anteriores continuam disponíveis sem alegar correspondência das transferências.

O leitor confere IDs dos repositórios e da execução, branch, revisão, URL, nome, tamanho, digest, indicação de expiração e cronologia. A criação deve cair dentro do job de construção e a validade deve estender-se além do fim da tentativa. A indicação expired refere-se à exportação. Não há consulta ao relógio atual. Verificar externamente a disponibilidade quando se recolhe a entrega. Os registos não identificam por si só o job autor do upload. Dois jobs sobrepostos podem produzir registos temporalmente compatíveis. Não inferir que o job de assinatura descarregou o ID correto sem rever o workflow, permissões e evidência independente de receção. A saída preserva immutable_transfer_verified, producer_qualified, attestation_verified, execution_authorized e redistribution_authorized falsos.

### Controlo externo

Em Windows com Python 3.14.4, comparei em memória os bytes recebidos do [artefacto 11475405383](https://api.github.com/repos/actions/upload-artifact/actions/artifacts/11475405383) do [workflow de teste](https://github.com/actions/upload-artifact/blob/cf430e030ddbb5b0abf93d22962f4752f3646cd9/.github/workflows/test.yml). Apesar do sufixo /zip do endpoint, recebi diretamente report.html, 1 359 bytes, SHA-256 e85418a28846f798a84420d207865c21502f2abe042637a00584c12f50f3a04b. Não renderizei nem executei o conteúdo.

A criação em 2026-10-07 às 10:13:22 UTC coincide com o [job 112741190979](https://github.com/actions/upload-artifact/actions/runs/37604537230/job/112741190979) da tentativa 2, entre 10:13:03 e 10:13:24. A tentativa 1 terminou o job homónimo às 10:01:25. O comparador rejeitou essa janela, truncamento e alteração de um bit. Este controlo exercitou só a comparação de transferência com nome externo. O percurso de dez blocos usa dados sintéticos dos dois sistemas. O projeto ainda não dispõe de duas entregas OpenMM verificadas. Sem novos acessos, workflows, dados científicos ou execução de upstreams.

### Recibo do assinante

A igualdade dos produtos permite trocar entregas sem mudar o digest. Para distinguir as duas receções, avaliar um recibo por declaração no campo byproducts de [SLSA Provenance v1](https://slsa.dev/spec/v1.1/provenance).

```text
python -m scripts.f01_producer --measure-receipt SISTEMA RUN TENTATIVA JOB_BUILD_ID JOB_SIGN_ID ARTEFACTO_ID
python -m scripts.f01_producer SISTEMA WORKFLOW_FILE SHA --receipts JOB_BUILD_NAME JOB_SIGN_NAME
```

O primeiro comando lê uma vez os bytes brutos de artifact pela entrada padrão, sem o comprimento exterior, de 1 byte a 512 MiB. Não abre executáveis nem assina. Devolve subject e byproduct. O conteúdo deste último é JSON ASCII compacto com chaves ordenadas, codificado em base64 e acompanhado pelo SHA-256 do JSON. O esquema f01-signer-receipt-v1 liga repositório, execução, tentativa, jobs, ID do artefacto, plano, tamanho e SHA-256 à hora UTC de fim de leitura.

O job isolado teria de obter os IDs por canal autenticado, descarregar por ID, conferir o tamanho e digest publicados e construir o predicado em contexto de confiança. Usar a mesma medição em [subject-name e subject-digest](https://github.com/actions/attest/blob/1e69f48acb82d1966a394da916b4c1698aa569d6/src/subject.ts) com nome artifact e prefixo sha256:, sem reler um caminho mutável. Incluir o descritor como único elemento de predicate.runDetails.byproducts no [predicado personalizado](https://github.com/actions/attest/blob/1e69f48acb82d1966a394da916b4c1698aa569d6/src/predicate.ts). Não aceitar um predicado fornecido pelo construtor.

O segundo comando usa os dez blocos de --transfers. Reconstrói cada recibo e exige quatro IDs de jobs distintos e receção entre o início do respetivo job de assinatura e o primeiro carimbo verificado declarado. receipt_fields_match indica coerência. Os IDs fornecidos, relógio local e exportações podem ser falsos. Exigir verificação externa das assinaturas e identidades, revisão independente das permissões, isolamento e registos autenticados da transferência e duas entregas reais por sistema com mapas de ligação. Nenhum comando qualifica o produtor ou autoriza execução ou distribuição.

No controlo externo acima, a medição com IDs sintéticos coincidiu com o digest publicado. O truncamento para 1 358 bytes e a alteração de um bit deram digests divergentes. A medição isolada não rejeita esses fluxos. Os testes sintéticos exercitam a comparação completa, incluindo recibos trocados entre produtos idênticos.

### Perfis de produtor

A #539 exigia duas exportações individuais. Como os produtos reproduzíveis partilham o digest, o [gh attestation verify](https://cli.github.com/manual/gh_attestation_verify) pode devolver várias atestações numa consulta. Preservar a resposta integral. O perfil é uma proposta inativa para revisão, sem workflow instalado.

```text
python -m scripts.f01_producer --profile linux-x64 SHA
python -m scripts.f01_producer --profile windows-x64 SHA
python -m scripts.f01_producer --joint-receipts SISTEMA SHA
```

Usar o SHA completo da main revisto separadamente. Gerar um perfil por SO. Cada perfil prevê duas execuções distintas de workflow_dispatch do mesmo workflow, com apenas build e sign. Construção em ubuntu-24.04 ou windows-2025 conforme o plano. Assinatura separada em ubuntu-24.04 nos dois casos. O perfil declara os limites do plano. A aplicação dos limites requer prova própria.

Para cada cópia de artifact num diretório protegido, o responsável pela verificação deve aplicar os argumentos verify_args ao gh oficial em contexto de confiança e exigir sucesso. Conservar ambos os resultados originais, confirmar que identificam o mesmo par de declarações e guardar a evidência da consulta REST por ID. Usar uma resposta completa como primeiro bloco, seguida dos dois trios tentativa, jobs e artefacto REST e dos dois produtos na ordem dos trios. Mesma codificação de comprimentos de --transfers, nove blocos. O leitor associa por URI de execução e tentativa do certificado, rejeita duplicados, respostas ambíguas e jobs adicionais. Se houver mais de duas atestações, interromper e rever a seleção. A ordem do registo não determina a associação.

Em Windows, gh 2.105.0, verifiquei o ZIP oficial já identificado acima, guardado como artifact, com os argumentos do perfil adaptados à identidade, branch e revisão de cli/cli. A [tentativa 1](https://github.com/cli/cli/actions/runs/44202191449/attempts/1) passou. Substituir apenas o SHA do assinante por quarenta algarismos 4 falhou com BuildSignerDigest divergente. Sem extração ou execução do ZIP. Este controlo exercita a assinatura de um sujeito externo. As duas declarações com recibos são sintéticas.

Na consulta do projeto em 4426495, Actions permitia todas as ações sem exigir pins por SHA e as permissões por defeito eram de leitura. Só existia Document validation e havia zero artefactos. Antes de qualificar, rever independentemente os pins de todas as ações, permissões efetivas por job, isolamento e origem dos IDs. Exigir registos autenticados da leitura por ID e da medição que alimentou a assinatura, além dos mapas e entregas reais. A análise de JSON não prova essas condições. Nenhuma opção inicia processos externos ou altera permissões.

### Revisão de ativação

Revisão técnica por agente — não independente. Base 32b8a0643adbe55bf6870f51ba3b9d5fdf7e0468. O autor dos perfis da #540 reviu a configuração proposta e o estado do repositório a pedido do proprietário. Recomendo adiar a ativação.

| Observação em 2026-12-22 | Prova ainda necessária |
| --- | --- |
| A regra main guard 29015986 exige PR e resolução de conversas, aceita zero aprovações e não exige aprovação do último push. Só o proprietário consta como colaborador. | Revisão independente documentada no SHA exato do produtor e controlo de alterações subsequentes. Uma aprovação documental da F01.1 não cobre a ativação. |
| Actions permite todas as ações sem impor pins. Permissões por defeito de leitura. Nenhum ambiente listado. | Rever código e pins imutáveis de cada ação, permissões efetivas, proteção da assinatura e isolamento do construtor. A configuração global não prova as permissões por job. |
| Só Document validation ativo e zero artefactos Actions no projeto. Os perfis geram parâmetros, sem implementação dos jobs. | Avaliar separadamente uma implementação antes de a ativar. Conferir que o assinante obtém o ID por canal autenticado, mede os bytes e assina o recibo sem executar material do construtor. Exigir duas execuções distintas por sistema e verificação externa das assinaturas, mapas e dependências. |

Reproduzir as observações com gh api nos caminhos relativos a repos/croquete1/BioLab-Workbench para rules/branches/main, collaborators, actions/permissions, actions/permissions/workflow, environments, actions/workflows e actions/artifacts. O estado remoto pode mudar sem alteração do commit. Nenhuma proteção foi modificada.

### Alternativa conda-forge 8.6.1

A [receita do feedstock](https://github.com/conda-forge/openmm-feedstock/blob/10a1121dcf0363f65f86deed205753dbc25f58c8/recipe/meta.yaml) indica a revisão curta b399af4 e LGPL-3.0-or-later. Na [API da versão](https://api.anaconda.org/release/conda-forge/openmm/8.6.1), as 18 variantes linux-64 e as 18 win-64 declaram cuda-version. Para confrontar as duas plataformas escolhi Python 3.12, build 0, CUDA 12.9. A identidade do construtor não foi autenticada.

| Amostra obtida por HTTPS | Bytes | SHA-256 conferido com o catálogo | info/files |
| --- | ---: | --- | --- |
| [Linux](https://conda.anaconda.org/conda-forge/linux-64/openmm-8.6.1-py312h5a97af1_0.conda) | 14233152 | c07b936e74f972c47f143691b1a575bff683741882e9d4abf85bb306b4bbce8d | 690 entradas, lib/plugins/libOpenMMPME.so |
| [Windows](https://conda.anaconda.org/conda-forge/win-64/openmm-8.6.1-py312h6844119_0.conda) | 12422377 | 9804556f6ac64cb82b32362397d5948d69213962204feed4c1c344fff9cca2b8 | 669 entradas, Library/lib/plugins/OpenMMPME.dll |

Em Windows com Python 3.14.4, passar o pacote bruto por stdin a `python -m scripts.f01_conda_receipt SISTEMA` para linux-x64 ou windows-x64. O [leitor](../../scripts/f01_conda_receipt.py) verifica tamanho e digest antes de abrir apenas info, limitado a 8 MiB após descompressão. Exige compression.zstd e confere o hash do inventário. Os dois originais passaram. Truncar um byte ou inverter um bit falhou em ambos. Sem instalação, importação, abertura de pkg, execução ou retenção dos pacotes no Git.

Nenhum dos dois inventários lista ficheiros .map. Ambos declaram cuda-version >=12.9,<13 e incluem avisos GPL, LGPL e Licenses.txt. Não inferir os direitos dos componentes nem a composição efetiva a partir do inventário. As consultas GitHub de atestações por cada digest nos repositórios openmm/openmm e conda-forge/openmm-feedstock devolveram HTTP 404. Isto não exclui outros canais de assinatura. HTTPS e o catálogo do mesmo distribuidor permitem conferir os bytes recebidos localmente, sem provar a receção imutável pelo assinante.

Proposta de excluir estas duas amostras como entregas do perfil CPU. Manter a alternativa de um produtor externo revisto que forneça o perfil correto, declarações verificáveis e mapas. Não generalizar a inspeção dos dois inventários às outras 34 variantes. Sem integração de dados ou pesos, execução científica ou autorização de redistribuição.

### Entregas de terceiros

O leitor anterior fixava o BioLab como repositório de execução, inclusive nas URIs das tentativas e no recibo. Proponho avaliar um produtor GitHub Actions de outro proprietário por par. Fixar previamente por canal independente o nome completo, IDs numéricos de repositório e proprietário e SHA da main externa. Nunca retirar esses valores da entrega a avaliar. Não confiar apenas no nome do repositório. A identidade diferente não prova independência operacional.

```text
python -m scripts.f01_producer --external DONO/REPO REPO_ID DONO_ID --profile SISTEMA SHA
python -m scripts.f01_producer --external DONO/REPO REPO_ID DONO_ID --measure-receipt SISTEMA RUN TENTATIVA JOB_BUILD_ID JOB_SIGN_ID ARTEFACTO_ID
python -m scripts.f01_producer --external DONO/REPO REPO_ID DONO_ID --joint-receipts SISTEMA SHA
```

O perfil devolve os argumentos de verificação para a origem externa. A medição destina-se ao assinante externo. A comparação exige os nove blocos descritos acima, duas execuções distintas do mesmo workflow externo por SO e o recibo correspondente a cada entrega. Mantêm-se o buildType do contrato BioLab, plano, materiais, imagens, mapas e dependências dos três alvos. Os modos anteriores continuam locais. Conferir externamente a identidade do produtor, revisão independente, assinaturas, permissões, isolamento, cronologia e composição efetiva. O software só compara evidência offline. Não concede acesso nem ativa qualquer produtor.

#### Linux amd64

O [ensaio Debian](https://tests.reproducible-builds.org/debian/rb-pkg/unstable/amd64/openmm.html) de 2026-12-04 para 8.6.1+dfsg-3 reporta duas compilações reproduzíveis. O [registo](https://tests.reproducible-builds.org/debian/rbuild/unstable/amd64/openmm_8.6.1+dfsg-3.rbuild.log.gz) indica a remoção dos dois ficheiros .buildinfo.asc. O [segundo log](https://tests.reproducible-builds.org/debian/logs/unstable/amd64/openmm_8.6.1+dfsg-3.build2.log.gz) inclui a ligação de CPU e PME. Os cinco SHA-256 publicados no [ensaio](https://tests.reproducible-builds.org/debian/buildinfo/unstable/amd64/openmm_8.6.1+dfsg-3_amd64.buildinfo) coincidem com os do [buildinfo de distribuição](https://buildinfos.debian.net/buildinfo-pool/o/openmm/openmm_8.6.1+dfsg-3_amd64.buildinfo). SHA-256 dos dois documentos, respetivamente 30a6153a0759b8c5d3547177e72817564aee1281254f520579c59dba1554260e e 9b3cf33a9bd8085a5a537b0164e23073bb9207273bd673c2c29d1fdd678af8fc. A verificação individual do segundo ficou pendente por falta da chave E59235957BF95A38472158EC37C520CAEF5D4224.

Em Windows, Python 3.14.4 e gpgv do Git, conferi o [InRelease](https://deb.debian.org/debian/dists/unstable/InRelease) de 2026-12-22, SHA-256 ddc2481a0d5dc11b15d262308163368e8e05ded72e68a04b2caa71d16e559ee9, com as [chaves públicas Debian](https://ftp-master.debian.org/keys.html) 11 a 13 num chaveiro temporário. gpgv terminou com código 0 e VALIDSIG para as chaves primárias B8B80B5B623EAB6AD8775C45B7C5D7D6350947F8 e 04B54C3CDCA79751B16BC6B5225629DF75B188BD. Verifiquei o [Packages.xz por SHA-256](https://deb.debian.org/debian/dists/unstable/main/binary-amd64/by-hash/SHA256/63d064de51f278636ffe7df2ca386a9980234ff15da878e548c26363fb3b4253) e os bytes de dois pacotes. O índice é rotativo.

| Pacote 8.6.1+dfsg-3 amd64 | SHA-256 | Entradas em data.tar |
| --- | --- | ---: |
| libopenmm-dev | 142438723ffa37f369cfa544f74f1cc079a0e5f3dc4fc9f94737ba34bff83940 | 255 |
| libopenmm-plugins | 2360519534aa00af68e05aa55eeae64af5ce7240b360a5906fff22e232dceb7f | 18 |

Nenhum inventário contém .map. O segundo inclui libOpenMMCPU.so e libOpenMMPME.so. As duas assinaturas cobrem o mesmo índice. Não identificam duas execuções. Manter como controlo de reprodutibilidade, sem presumir equivalência da receita Debian, dos direitos ou dos materiais. Sem instalação ou execução dos pacotes.

#### Windows x64

Os [checks da receita](https://github.com/conda-forge/openmm-feedstock/commit/10a1121dcf0363f65f86deed205753dbc25f58c8/checks) incluem oito variantes win_64. Entre 37 execuções consultadas da definição Azure 8065, uma correspondia a este SHA, [1587343](https://dev.azure.com/conda-forge/84710dde-1620-425b-80d0-4cf5baca359d/_build/results?buildId=1587343). A [API de artefactos](https://dev.azure.com/conda-forge/84710dde-1620-425b-80d0-4cf5baca359d/_apis/build/builds/1587343/artifacts?api-version=7.1) devolveu zero. Variantes diferentes não constituem repetições da mesma receita. Nenhuma qualificação ou distribuição proposta. Procurar um fornecedor externo capaz de entregar as quatro compilações com os mapas originais e atestações verificáveis.

### Alternativas e validação dos mapas originais

Em 2026-12-22 consultei a [versão 8.6.1 no PyPI](https://pypi.org/pypi/OpenMM/8.6.1/json). Selecionei os dez nomes terminados em win_amd64.whl ou manylinux_2_34_x86_64.whl, CPython 3.10 a 3.14. Li apenas os últimos 262144 bytes por HTTPS com Range e resposta 206. Os diretórios centrais continham 566 entradas por wheel Windows e 571 por wheel Linux. Nenhum nome terminou em .map, .lldmap, .sig, .intoto.jsonl, .sigstore, .jws ou .p7s, sem distinguir maiúsculas. SHA-256 8f1ab7f88b8aa0e9a2d1db4b1593cf2413b85fdfefcf8a07eb8c35fc4fc62558 do JSON compacto da lista ordenada de tuplos com nome, contagem, lista de correspondências e SHA-256 hexadecimal do intervalo. Sem validar os bytes completos ou excluir provas publicadas separadamente.

A [receita Nixpkgs](https://github.com/NixOS/nixpkgs/blob/5230a0cd5aaa2490a28988fcc2abe9f55e2df634/pkgs/by-name/op/openmm/package.nix) fixa 8.6.1. Inclui AMOEBA, Drude, RPMD e wrappers adicionais. Não encontrei opções de mapas por alvo nessa receita. A pesquisa de código GitHub pelos nomes OpenMMCPU.map e OpenMMPME.map não devolveu resultados. A pesquisa não abrange todos os artefactos de CI. Proponho excluir estas entregas tal como publicadas do par exigido. Manter a via de um fornecedor externo com a receita fixada e mapas originais para os três alvos. Sem importar ou executar upstreams, alterar direitos ou contactar terceiros.

#### Compatibilidade do leitor

A comparação anterior aceitava nomes de objetos soltos. O leitor passa a exigir a tabela e os registos correspondentes ao linker do perfil, com base nos testes de LLVM 23.1.7 para [ELF](https://github.com/llvm/llvm-project/blob/llvmorg-23.1.7/lld/test/ELF/map-file.s) e [COFF](https://github.com/llvm/llvm-project/blob/llvmorg-23.1.7/lld/test/COFF/map.test).

- Linux, ld.lld -Map, tabela VMA/LMA com contribuição de tamanho positivo e secção de entrada do objeto .o.
- Windows, lld-link /MAP, tabela Publics by Value com endereço em secção diferente de zero, RVA mais base e proprietário .obj. O formato /lldmap é distinto.
- A lista de dependências deve usar a extensão do sistema. O limite é 65536 bytes por linha de mapa. Preservar os originais. Uma entrega antiga com meras listas de nomes necessita dos mapas originais e de nova atestação se os bytes mudarem.

As opções de ligação e os hashes de plano permanecem iguais. As provas sintéticas verificam o formato mínimo, sem estabelecer que os endereços correspondem ao binário ou que todas as entradas foram declaradas. A revisão independente da composição e a verificação de assinaturas permanecem obrigatórias.

### Endereços dos objetos

A #543 verificava a forma dos registos. Duas cópias idênticas com endereços fora da imagem podiam passar. O [leitor](../../scripts/f01_openmm_delivery.py) reutiliza as tabelas de [secções e segmentos](../../scripts/f01_openmm_composition.py) e verifica os registos reconhecidos dos objetos exigidos por alvo.

- COFF, lld-link 23.1.7. Recalcular a coluna Rva+Base pela base preferencial da imagem, RVA da secção indicada e deslocamento do símbolo, conforme o [emissor de mapas](https://github.com/llvm/llvm-project/blob/llvmorg-23.1.7/lld/COFF/MapFile.cpp). O deslocamento tem de caber na dimensão virtual e nos bytes presentes no ficheiro.
- ELF, ld.lld. Exigir o intervalo VMA e tamanho integralmente num único segmento PT_LOAD com bytes no ficheiro. Recusar tamanho em memória inferior ao tamanho em ficheiro e transbordo de 64 bits.

Este perfil conservador pode recusar símbolos apenas em memória, incluindo BSS. Guardar o mapa original para revisão. Nunca editar um mapa para passar a verificação. Um endereço dentro dos limites ainda pode pertencer a outro símbolo. A origem integral, a composição e as assinaturas continuam por demonstrar. Planos e recibos inalterados.

Em Windows, Python 3.14.4, li a extensão local _ssl como dados (SHA-256 06f51fbe150c831af619890eea2d9fca9ce8b49758bfe3f382883551c592e6b3). Para cada secção com bytes, o cálculo aceitou o endereço inicial e rejeitou uma divergência de um byte na coluna absoluta. Os registos deste controlo foram construídos para o teste. Os ensaios sintéticos dos dois sistemas incluem pares com hashes recalculados após adulteração.

A [receita Spack](https://github.com/spack/spack-packages/blob/b0e72a8d917211504c61c38c549d4583bd84293f/repos/spack_repo/builtin/packages/openmm/package.py) e o [catálogo EasyBuild](https://github.com/easybuilders/easybuild-easyconfigs/tree/eb6c953149e4d255daef52a3c14d2085e3a98460/easybuild/easyconfigs/o/OpenMM) incluem 8.5.2 e não listam 8.6.1. Proponho adiar estas duas vias até existir receita compatível e evidência das execuções com mapas. Sem mudar a versão, integrar dados, alterar licenças ou ativar o produtor.

### Nomes internos e dependências

As dependências diretas do núcleo e dos plugins não distinguem CPU de PME. O [leitor](../../scripts/f01_openmm_composition.py) exige o nome da DLL no diretório de exportação PE ou DT_SONAME na tabela dinâmica ELF. Compara o nome com OpenMM, OpenMMCPU ou OpenMMPME, com prefixo lib e sufixo .so em Linux ou sufixo .dll em Windows. A comparação Windows ignora maiúsculas. A ausência do nome ou uma divergência invalida a entrega. Preservar os binários originais para revisão. Não renomear nem alterar imagens para satisfazer o leitor. O nome interno pode ser falsificado e não substitui mapas, proveniência ou assinatura.

Em Windows, Python 3.14.4, obtive as duas wheels CPython 3.12 x64 do [catálogo PyPI](https://pypi.org/pypi/OpenMM/8.6.1/json). Conferi os SHA-256 completos antes de ler apenas as seis bibliotecas em memória. Sem instalação, importação, execução ou retenção no repositório. Mantém-se a exclusão aprovada na #543. Estes ficheiros servem apenas de controlo do leitor.

- manylinux_2_34_x86_64, 14413848 bytes, c198fa3a0cb236ab2e8c6405b59ee8acc4ffb6b1a54d001e29c4afb8419e959b.
- win_amd64, 13167407 bytes, 81d2db56d6cfc9d7ade0adc0039020cb995d3606915087fab3563499981e739a.

| Nome interno | Dependências diretas | SHA-256 da imagem |
| --- | ---: | --- |
| libOpenMM.so | 5 | ec5bd42778fdbb3c347cdd8acbc743cd00a53ba5ea1216da43bec878dfe60973 |
| libOpenMMCPU.so | 5 | 8681807a6f29d1ac272c1baf4a354dcad778c02c71f12331c052495550dd5df0 |
| libOpenMMPME.so | 6 | 3c0f5896d738e7c7d5c0e8ac86da7ff891437f09f8821d9877a244bd147efb54 |
| OpenMM.dll | 12 | 1f31f524c69ef6a712f198074fc7c4326b81bad456dd766891ee5dcfa5af7e4d |
| OpenMMCPU.dll | 10 | 63bffb059ba1a8208b22b18b3bd1181610af9be15512db835a11ee2565e6408c |
| OpenMMPME.dll | 10 | 4e9f44d358414f49e04939756613554a0ec55f76423b9495f535babee857676d |

As seis atribuições esperadas passaram e as doze alternativas falharam. Em cada SO ambos os plugins importam o núcleo. Nenhum núcleo declara esses plugins como dependências diretas. As três DLL importam MSVCP140.dll, VCRUNTIME140.dll e VCRUNTIME140_1.dll. Os três ELF dependem de libstdc++.so.6 e libgcc_s.so.1. A inspeção não estabelece ausência de código incorporado estaticamente, carregamento dinâmico, cobertura de licenças ou equivalência com o perfil aprovado. Para repetir, passar cada biblioteca bruta por stdin a `python -m scripts.f01_openmm_composition --image SISTEMA PAPEL` para core, cpu e pme.

Na [pesquisa Anaconda](https://api.anaconda.org/search?name=openmm) de 2026-12-22, dos 15 resultados com nome exato openmm, apenas conda-forge e donnelly_hpc listavam 8.6.1. A [segunda origem](https://api.anaconda.org/release/donnelly_hpc/openmm/8.6.1) só publicou dois pacotes linux-ppc64le, CUDA 12.4, Python 3.12 e 3.13. Proponho excluir essas duas variantes dos perfis x64. Sem alteração de direitos ou ativação do produtor.

### Revisão conjunta das quatro entregas

Para um fornecedor externo com o mesmo repositório e revisão nos dois sistemas, avaliar o seguinte modo offline.

```text
python -m scripts.f01_producer --external DONO/REPO REPO_ID DONO_ID --four-builds SHA
```

Usar os valores previamente revistos por canal independente. Concatenar na entrada padrão os nove blocos originais de --joint-receipts para linux-x64 e os nove de windows-x64, sem separadores. O [comparador](../../scripts/f01_producer.py) mantém as verificações de cada par e exige quatro IDs de execução, quatro IDs de artefacto, oito IDs de job e oito IDs de runner distintos dentro das respetivas categorias. Outros fornecedores ou revisões diferentes continuam sujeitos à conferência individual. Não misturar repositórios para comparar identificadores locais. Uma diferença entre sistemas é esperada. A igualdade de bytes é exigida dentro de cada par.

review_sha256 identifica os 18 blocos originais, incluindo comprimentos e exportações. Guardar o lote e a medição de forma protegida. Alterar a ordem ou reserializar JSON muda a impressão digital. A medição local não autentica o remetente.

O [inventário](../../scripts/f01_openmm_delivery.py) conserva mapped_objects por imagem do primeiro produto de cada par idêntico. Regista objetos .o e .obj reconhecidos, incluindo arquivo.a(membro.o) e biblioteca:membro.obj. Mantém nomes distintos ordenados e sem duplicados. Limites por imagem de 16384 nomes e 1 MiB de nomes UTF-8. Os caminhos podem conter dados locais e devem ser revistos antes de qualquer partilha. A presença de membros adicionais é informação para revisão. Apenas os objetos obrigatórios têm conferência de endereço. Membros de arquivos ELF não substituem os objetos diretos exigidos.

O revisor independente deve registar a sua identidade, revisão do produtor, review_sha256, resultados das verificações externas de assinatura e transferência e decisão por alvo. Confrontar cada objeto com a origem e licença, cruzar entradas do linker e dependências do compilador com os mapas, justificar entradas omitidas e identificar código incorporado por cabeçalhos, otimização ou bibliotecas estáticas. Um mapa parcial ou símbolos removidos deixam lacunas. A revisão técnica do autor não satisfaz este requisito.

A consulta dos artefactos Actions de BioLab, openmm/openmm e conda-forge/openmm-feedstock e dos anexos da release OpenMM 8.6.1 devolveu zero em cada caso. Nenhuma prova real foi substituída por fixtures. As opções de qualificação, revisão independente, execução e distribuição permanecem falsas.

### Dependências por objeto

Na #546, adicionar helper:extra.obj em COFF ou out/libhelper.a(extra.o) em ELF sem dependências correspondentes ainda permitia passar a comparação. Os nomes de cabeçalhos eram conferidos globalmente. A proposta openmm-link-evidence-v2 mantém nove blocos por produto e substitui o texto livre de dependências em cada alvo por JSON Lines UTF-8. Cada linha contém exatamente os seguintes campos.

| Campo | Conteúdo |
| --- | --- |
| owner | Identificador integral do mapa, incluindo arquivo e membro quando aplicável. Uma linha por identificador distinto. |
| source | Caminho relativo da unidade de compilação no índice fixado, separado por barras. |
| sha256 | Digest da fonte idêntico ao do índice. |
| headers | Objeto de caminhos relativos dos cabeçalhos e respetivos SHA-256 minúsculos. Até 1 MiB por linha e 32 MiB por bloco. |

O [leitor](../../scripts/f01_openmm_delivery.py) exige o mesmo conjunto de identificadores no mapa e no JSONL. Rejeita repetições, objetos sem registo, fontes desconhecidas e divergências de nome ou hash. Os cabeçalhos indexados são conferidos pelo digest. Para cabeçalhos externos só existe validação de formato, sujeita a revisão. Preservar registos originais do compilador para verificar a transformação. Não fabricar entradas nem omitir objetos da toolchain que não tenham fonte indexada. Neste caso a comparação fica bloqueada até revisão e ampliação dos materiais.

Em [8.6.1](https://github.com/openmm/openmm/tree/b399af4725573963b46d6c1083fdcf7a37615857), conferi as inclusões de [ReferenceConstantPotential](https://github.com/openmm/openmm/blob/b399af4725573963b46d6c1083fdcf7a37615857/platforms/reference/include/ReferenceConstantPotential.h) e [CpuConstantPotentialForce](https://github.com/openmm/openmm/blob/b399af4725573963b46d6c1083fdcf7a37615857/platforms/cpu/include/CpuConstantPotentialForce.h) para Cholesky e de [ReferenceRMSDForce](https://github.com/openmm/openmm/blob/b399af4725573963b46d6c1083fdcf7a37615857/platforms/reference/src/SimTKReference/ReferenceRMSDForce.cpp) e [ReferenceOrientationRestraintForce](https://github.com/openmm/openmm/blob/b399af4725573963b46d6c1083fdcf7a37615857/platforms/reference/src/SimTKReference/ReferenceOrientationRestraintForce.cpp) para Eigenvalue. Exigir o cabeçalho esperado no próprio registo do consumidor identificado.

Regenerar --proposal e --profile e obter novas medições, recibos e atestações. Preservar as provas anteriores para consulta com a revisão b9e99da. Não transferir aprovações nem converter declarações antigas sem recompilar com evidência adequada.

| Sistema | SHA-256 da proposta v2 |
| --- | --- |
| linux-x64 | 06be2e88eba6b610009811a1e6f8be7eef6bcf7a3b2933228af3d1315b53e3e0 |
| windows-x64 | b271ffc98922ff29558f840d604ad4d485a00cd39bb9916152a346616207bc76 |

A cobertura é limitada às linhas que o leitor reconhece nos mapas. A correspondência entre declarações não prova a sua autenticidade, a ausência de objetos omitidos, os direitos ou a ligação efetiva. Sem ativação ou execução de upstreams.

### Dois fornecedores externos por lote

Como alternativa a exigir um único fornecedor com ambos os sistemas, avaliar dois pares fornecidos por proprietários distintos. O modo anterior --four-builds permanece disponível. O novo modo só compara metadados e entregas locais. Não contacta produtores.

```text
python -m scripts.f01_producer --split-suppliers DONO_L/REPO_L REPO_ID_L DONO_ID_L SHA_L DONO_W/REPO_W REPO_ID_W DONO_ID_W SHA_W
```

Fixar separadamente a origem Linux e a origem Windows antes de receber as provas. Usar --external com --profile para cada origem e respetivo SHA. Manter a ordem dos 18 blocos, Linux primeiro. As duas compilações de cada par têm de pertencer à mesma revisão do respetivo fornecedor e cumprir o contrato v2. Os planos de cada SO e os materiais OpenMM permanecem fixos. Exigir revisão independente de ambos os produtores, assinaturas externas e conferência integral da composição.

O [comparador](../../scripts/f01_producer.py) rejeita a origem local, nomes de proprietário coincidentes sem distinguir maiúsculas, IDs de proprietário ou repositório partilhados e reutilização dos IDs de execução, artefacto, job ou runner entre pares. Este último teste é conservador e pode rejeitar colisões numéricas entre repositórios. Não inferir independência de IDs distintos. No modo dividido revision global fica nulo e cada par regista a sua origem e revisão. review_sha256 cobre os bytes originais do lote. As declarações externas continuam sujeitas a autenticação.

#### Pesquisa de 2026-12-22

Selecionei, entre os [100 forks mais recentes](https://api.github.com/repos/openmm/openmm/forks?sort=newest&per_page=100), os 72 com pushed_at desde 2026-09-11. SHA-256 da lista de full_name ordenada, UTF-8 com LF entre nomes e sem LF final, 5f4e064b2dcd864236cea697727db919bf2aa098d08f38c59a827a93ffef49c7. Consultei o total de artefactos Actions e os anexos das primeiras 30 releases de cada fork. Em 70 não encontrei entregas nesses canais. Para christasantiago6y7gq-max/openmm ambos os endpoints devolveram 404, resultado inconclusivo. A amostra é temporal e não cobre canais privados ou artefactos expirados.

O [fork Genesis](https://github.com/genesistherapeutics/openmm/releases/tag/genesis-v8.5.1-2) publicou o pacote CPU openmm-linux-64-cpu-py312.conda, 12340206 bytes, SHA-256 indicado fdd823e7f24b1f33e5b9ae93b095331c91bc32f44e219a7a8f92ae76d26650cd. O [workflow](https://github.com/genesistherapeutics/openmm/blob/7e3fd4056d2b6bdcc52b53de1ef5313936df0161/.github/workflows/build-conda.yml) cobre Linux. A consulta de atestações pelo digest devolveu 404. Os seis anexos são pacotes conda e a versão é 8.5.1. Não descarreguei os pacotes. A [receita Rise](https://github.com/riseproject-dev/python-wheels/blob/ec508bf6fa14ab3d04c1a1b72ab8ecaba3f3259d/.github/workflows/build-openmm.yml) usa riscv64 e a [execução consultada](https://github.com/riseproject-dev/python-wheels/actions/runs/50842565831) não apresentava artefactos disponíveis. Proponho excluir estas entregas dos perfis 8.6.1 x64. Nenhuma conclusão sobre outros produtos destes fornecedores ou direitos de redistribuição.

### Fontes por alvo

Em 2026-12-22 confrontei o índice de 747 ficheiros com a [árvore de 8.6.1](https://github.com/openmm/openmm/tree/b399af4725573963b46d6c1083fdcf7a37615857) e os grupos de fontes CMake. A resposta recursiva da árvore indicava truncated=false. O leitor anterior aceitava CpuPmeKernels.cpp, TestCpuPme.cpp e CpuPlatform.cpp no núcleo com os hashes certos. O [leitor atualizado](../../scripts/f01_openmm_delivery.py) restringe cada unidade de compilação à lista do alvo.

| Alvo | Candidatas | Critério de seleção no índice |
| --- | ---: | --- |
| [OpenMM](https://github.com/openmm/openmm/blob/b399af4725573963b46d6c1083fdcf7a37615857/CMakeLists.txt) | 287 | Grupos .cpp do núcleo, incluindo vecmath e os três diretórios de asmjit selecionados pelo CMake para x64 partilhado. Wrappers desligados. |
| [OpenMMCPU](https://github.com/openmm/openmm/blob/b399af4725573963b46d6c1083fdcf7a37615857/platforms/cpu/CMakeLists.txt) | 27 | .cpp e .c em platforms/cpu/src e descendentes. |
| [OpenMMPME](https://github.com/openmm/openmm/blob/b399af4725573963b46d6c1083fdcf7a37615857/plugins/cpupme/CMakeLists.txt) | 2 | CpuPmeKernelFactory.cpp e CpuPmeKernels.cpp em plugins/cpupme/src. |

Os grupos são disjuntos. libraries/sfmt/test.c e plugins/cpupme/tests/TestCpuPme.cpp ficam fora. Os 316 caminhos representam entradas possíveis. A seleção de ficheiros pelo CMake não demonstra quais os objetos ligados ou que código sobreviveu à otimização.

Cada imagem inclui object_sources, unobserved_sources e unindexed_headers. Conferir os caminhos ausentes com os comandos originais, ficheiros de resposta e mapas. Exigir prova separada dos cabeçalhos externos. O mesmo caminho externo com hashes diferentes no mesmo alvo invalida o relatório. Mesmo sem ausências, composition_verified permanece falso. O formato v2 e as medições não mudam. Conservar entregas rejeitadas para revisão, sem reatribuir objetos.

Ampliei a pesquisa dos forks de openmm/openmm às páginas 2 a 8 por ordem de criação decrescente, 100 por página, com pushed_at desde 2026-09-11. Excluí os nomes da primeira página. Nos 13 repositórios adicionais, zero artefactos Actions e zero anexos nas primeiras 30 releases consultadas por repositório. SHA-256 da lista ordenada de full_name em UTF-8 com LF entre nomes, 0b2ad0b439eb5da00083a3f91c7895136b844697cbb8f4e33ba8671f923812c3. A consulta não cobre canais privados ou artefactos expirados.

A [issue 5687](https://github.com/openmm/openmm/issues/5687) foi publicada com resumo humano traduzido e declaração de uso de IA. Mantém-se o adiamento da distribuição definido na #526. Sem novos acessos ou execução de upstreams.
