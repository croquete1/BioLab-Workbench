# F01.1 — Proveniência, composição e decisão sobre as distribuições prioritárias

**Revisão técnica por agente — não independente.** 2026-12-15. Base BioLab `152f16072bc623b7841e788d838ffe9c25b72ae7`. Dossier central [#7](https://github.com/croquete1/BioLab-Workbench/issues/7), decisão documental anterior [#111](https://github.com/croquete1/BioLab-Workbench/pull/111). Esta análise complementa as fotografias de [UPSTREAMS.md](UPSTREAMS.md) sem substituir as decisões do proprietário em [F01-REVIEW.md](F01-REVIEW.md). Não é parecer jurídico, aprovação de integração ou revisão científica. Nenhum pacote binário, modelo ou dataset foi descarregado, instalado, importado ou executado nesta ronda; consulta exclusivamente de código-fonte declarativo, documentos de licença e registos públicos.

## Resultado de engenharia

A identidade de um release e a sua licença de raiz não constituem prova da cadeia de build nem do conteúdo redistribuído. As três distribuições anteriormente priorizadas continuam **não aprovadas** para integração, execução e redistribuição. Foram resolvidas lacunas de identificação do build e de resolução declarada; as lacunas de correspondência com binários, avisos e dependências transitivas ficaram delimitadas em critérios verificáveis, em vez de uma autorização genérica. A prioridade não deve deslocar o caminho crítico para F06/F07 antes de F01/F02.

| Candidato fixado | Evidência nova | Lacuna que altera a decisão |
|---|---|---|
| RDKit 2026.9.3 | Commit do empacotador da versão, receita Conan/vcpkg, diferenças face ao upstream | As wheels não estão demonstravelmente ligadas à receita exata e esta modifica código e usa dependências não totalmente fixadas |
| Mol* 5.13.1 | Lock npm da versão estável, entrada do build do viewer, sete versões candidatas de componentes do bundle | Lock do projeto não é SBOM dos bytes publicados; build contém timestamp variável e não emite inventário do bundle nesse caminho |
| OpenMM 8.6.1 | Configuração de build, wrapper Python e inventário de licenças no commit da distribuição | API Python depende de plugins adicionais; pacote também declara ficheiros de dados. Não é uma distribuição exclusiva CPU nem de licença única |

## 1. RDKit: cadeia de origem e dependências nativas

### Receita do empacotador correspondente à versão

A pesquisa de commits do empacotador `kuelumbus/rdkit-pypi` encontrou [555c515cc082c6e48460b0215047f990d90ab449](https://github.com/kuelumbus/rdkit-pypi/commit/555c515cc082c6e48460b0215047f990d90ab449), de 2026-11-30, que altera a tag de origem para `Release_2026_09_3`. Esta é evidência da intenção de build dessa versão, **não** prova que esse commit foi o produtor das wheels. O commit indica skip CI; as consultas de runs por push e workflow_dispatch nesse SHA devolveram listas vazias. Não inferir que não houve build noutro commit/evento. O [registo PyPI da versão](https://pypi.org/project/rdkit/2026.9.3/#files) confirma data e digests das duas wheels cp313 x64 já registadas em UPSTREAMS.md. O checksum do registo não substitui a verificação de bytes nem uma atestação do build.

| Documento no commit do empacotador | Blob Git | Evidência nova |
|---|---|---|
| [setup.py](https://github.com/kuelumbus/rdkit-pypi/blob/555c515cc082c6e48460b0215047f990d90ab449/setup.py) | aeaeeb15cd6e7aa8d4108be51a30bdb402d9e5e4 | Clona a tag RDKit, aplica alterações ao código, incluindo exportação de RecursiveLocker; configura visibilidade de símbolos, usa Boost 1.85.0 e recolhe bibliotecas nativas. A tag oficial isolada não representa toda a fonte compilada. |
| [conanfile.py](https://github.com/kuelumbus/rdkit-pypi/blob/555c515cc082c6e48460b0215047f990d90ab449/conanfile.py) | 8db51cecf26f6ae1bee418a22ccd21c64540121e | Boost 1.85.0 em receita modificada chris/mod_boost; expat 2.7.5 declarado. Para Linux/macOS nas condições do manifesto, pixman 0.43.4, Cairo 1.18.0, libpng 1.6.43, Fontconfig 2.15.0 e FreeType 2.13.2. Não é a resolução transitiva nem prova das versões ligadas. |
| [vcpkg.json](https://github.com/kuelumbus/rdkit-pypi/blob/555c515cc082c6e48460b0215047f990d90ab449/vcpkg.json) | 2f5f9dda649b716655f036bbfede680782780cf2 | Cairo e FreeType para Windows, sem versão/baseline neste manifesto. Não permite atribuir as versões das DLLs apenas a este ficheiro. |
| [pyproject.toml](https://github.com/kuelumbus/rdkit-pypi/blob/555c515cc082c6e48460b0215047f990d90ab449/pyproject.toml) | 0da8d792ba272b222070f1503d120bafa0cdc85d | Imagem manylinux com tag latest, atualização de pacotes do SO, várias dependências de build sem versão fixa; repair Linux auditwheel e Windows delvewheel com diretórios adicionais de bibliotecas. Os dois binários têm cadeias distintas. |

O inventário anterior da wheel Windows identificou expat 2.10.0 pelos recursos de versão; a receita Conan acima declara expat 2.7.5. A diferença é uma **discrepância de evidências**, não prova de vulnerabilidade ou falsificação: podem coexistir outras origens transitivas, reparação da wheel ou outros passos de build. Até confirmar a biblioteca efetivamente ligada e a origem do binário, não escolher uma das duas versões como base de auditoria. As versões declaradas para Linux/macOS não devem ser atribuídas às DLLs Windows. A receita modificada Boost e as alterações locais a RDKit exigem os avisos aplicáveis à distribuição efetiva.

### Mapa de licenças a confirmar por biblioteca

O mapa abaixo liga as famílias de bibliotecas identificadas no inventário anterior às fontes primárias. É uma **triagem**, não uma SBOM ou afirmação sobre todas as licenças das versões compiladas. Quando a versão não está ligada ao binário, os documentos de referência não permitem declarar conformidade.

| Família observada | Fonte primária / referência de licença | Prova residual |
|---|---|---|
| Boost (várias bibliotecas) | [Boost Software License](https://www.boost.org/users/license.html), versão 1.0; versão 1.85.0 na receita | Associar a receita modificada e bibliotecas compiladas às licenças e avisos efetivos; não assumir que todos os recursos incorporados se limitam à licença principal |
| Cairo | [Cairo](https://cairo.freedesktop.org/), escolha LGPL-2.1 ou MPL-1.1 declarada pelo projeto | Identificar versão, arquivos efetivamente ligados, opção de licença e obrigações de redistribuição |
| FreeType | [FreeType Licenses](https://freetype.org/license), FTL ou GPLv2 conforme os termos | Confirmar versão, opção e componentes de terceiros; preservar avisos |
| Brotli | [LICENSE oficial](https://github.com/google/brotli/blob/master/LICENSE), MIT | Identificar versão de brotlicommon/brotlidec e texto dessa versão |
| bzip2 | [Projeto oficial](https://sourceware.org/bzip2/), licença de estilo BSD | Fixar versão, texto e avisos aplicáveis |
| Expat | [COPYING oficial](https://github.com/libexpat/libexpat/blob/master/COPYING), MIT | Resolver discrepância de versão e auditar a versão efetivamente usada |
| zlib | [Licença oficial](https://zlib.net/zlib_license.html) | Vincular versão observada e origem ao binário |
| libpng | [Fontes oficiais por versão](https://www.libpng.org/pub/png/pngcode.html) | Obter texto aplicável à versão ligada, não o de outra release |
| Fontconfig | [Projeto oficial](https://www.freedesktop.org/projects/fontconfig/) | Versão, licença específica e dependências/fontes incorporadas ainda não vinculadas |
| pixman | Família identificada no inventário anterior e na receita Conan | Texto primário aplicável à versão Windows não confirmado; manter pendência |
| Microsoft VC Runtime (msvcp140) | [Microsoft: redistribuição Visual C++](https://learn.microsoft.com/en-us/cpp/windows/redistributing-visual-cpp-files) e [ficheiros redistribuíveis](https://learn.microsoft.com/en-us/visualstudio/releases/2026/redistribution) | A redistribuição tem condições contratuais para utilizadores licenciados. Confirmar toolset, edição/termos aplicáveis, origem e direitos do distribuidor; não presumir licença aberta |

Não há revisão completa de CVEs para qualquer uma das wheels: as bibliotecas nativas e as dependências Python numpy/Pillow não têm ainda uma resolução completa por SO associada aos artefactos. A análise de segurança tem de seguir a versão efetiva, inclusive de bibliotecas incorporadas, e não apenas o nome do pacote PyPI.

**Recomendação R1 (pendente):** manter RDKit como candidato documental da F05, mas não adotar as wheels atuais como componente redistribuível nem declarar instalação reproduzível. Solicitar evidência do empacotador associando o hash publicado à revisão de build, versões/avisos e resolução nativa; se não for possível, avaliar documentalmente uma distribuição alternativa ou uma receita com proveniência completa. A autorização posterior de uma avaliação local isolada é distinta de redistribuição. Nenhuma execução é autorizada por R1.

## 2. Mol*: delimitar a distribuição ao viewer

A release estável de código usada no dossier é `a4e9cc79415213263090ee47bf380d2a33e0118e`, não o workspace 6.0.0-dev.0 inventariado anteriormente. Foram lidos:

| Documento no SHA estável | Blob Git | Evidência |
|---|---|---|
| [package.json](https://github.com/molstar/molstar/blob/a4e9cc79415213263090ee47bf380d2a33e0118e/package.json) | 29273a209618a5474ed844207aa0175c8589706e | Versão 5.13.1, Node >=22, MIT, pacote inclui lib, viewer e MVS stories; binários CLI e servidores declarados. |
| [package-lock.json](https://github.com/molstar/molstar/blob/a4e9cc79415213263090ee47bf380d2a33e0118e/package-lock.json) | b6e806b431767e6df980f5bdfbe4bb92a718c340 | JSON lock v3, 826 entradas de packages incluindo a raiz. Cada entrada analisada abaixo tem versão e licença declarada; não são 825 componentes necessariamente distribuídos. |
| [scripts/build.mjs](https://github.com/molstar/molstar/blob/a4e9cc79415213263090ee47bf380d2a33e0118e/scripts/build.mjs) | 221e9130bbf1c9afb87c0a8684f3d1f85ab74c4d | esbuild agrupa aplicações individualmente, incluindo viewer, copia recursos através do plugin, usa source map por defeito e incorpora Date.now() através de uma constante de build. O caminho observado não solicita metafile. |
| [LICENSE](https://github.com/molstar/molstar/blob/a4e9cc79415213263090ee47bf380d2a33e0118e/LICENSE) | 28cd5a5a9fa4ddcf561eaab15bfcd47b0d0b71cc | MIT do projeto; não substitui avisos dos componentes incorporados. |

### Reconciliação parcial do bundle

A leitura anterior do source map indicou 77 nomes de pacotes de terceiros. O lock da release permite fixar **candidatos de versão** para sete nomes concretamente reconhecidos nessa análise. Não comprova que a instalação usada para produzir o tarball seguiu o lock, nem que a resolução de um caminho aninhado coincide com a entrada de raiz.

| Entrada node_modules no lock | Versão declarada | Licença declarada no lock |
|---|---|---|
| react | 18.3.1 | MIT |
| react-dom | 18.3.1 | MIT |
| rxjs | 7.8.2 | Apache-2.0 |
| tslib | 2.8.1 | 0BSD |
| @ungap/structured-clone | 1.3.3 | ISC |
| immutable | 5.1.9 | MIT |
| react-markdown | 10.1.0 | MIT |

O lock também distingue dependências de desenvolvimento, peers e dependências opcionais. Não usar apenas a classificação dev/runtime para determinar o conteúdo real do browser: um componente dev pode ser incorporado pelo bundler. A contagem de 77 famílias do source map e 826 entradas do lock não se pode subtrair para obter uma SBOM. O source map previamente analisado não trazia versões exatas. Recursos gráficos anteriormente identificados sem proveniência continuam fora da recomendação de redistribuição.

### Escolha técnica proposta

| Alternativa | Vantagem | Limitação |
|---|---|---|
| Consumir o bundle publicado, com avisos próprios completos | Menor custo de manutenção e preservação do artefacto original | Precisa de provar a relação com o lock, componentes, licenças e recursos efetivamente distribuídos; o inventário anterior não é suficiente |
| Build local do viewer a partir do commit estável | Permite produzir inventário de entradas efetivamente ligadas e delimitar os recursos a distribuir | Exige aprovação específica, ambiente isolado e resolução de dependências verificadas; timestamp variável impede prometer reprodução byte a byte sem controlar essa fonte de variação; a fonte continua externa |

**Recomendação R2 (pendente):** limitar a avaliação documental à aplicação viewer offline, excluindo servidores, MVS stories, CLI, imagens de direitos incertos e recursos que não forem necessários. Preferir estudar a viabilidade de uma distribuição produzida a partir da release fixada, com mapa das entradas reais e avisos completos, em vez de incorporar o tarball integral. A decisão de produzir um build só pode ocorrer após os gates aplicáveis; não é autorização para executar npm ou criar um bundle agora. Se a opção do bundle publicado puder apresentar a mesma prova de composição, compará-la antes de manter um build próprio. Não antecipar F06 nem prometer equivalência entre distribuições.

## 3. OpenMM: o wrapper Python não equivale a uma plataforma CPU isolada

A fonte estável fixada em UPSTREAMS.md é `b399af4725573963b46d6c1083fdcf7a37615857`. O [registo PyPI 8.6.1](https://pypi.org/project/OpenMM/8.6.1/#files) confirma os hashes das duas wheels cp313 x64 anteriormente registadas; para ambas, o registo indica ausência de Trusted Publishing e publicação por twine. Não interpretar isto como prova de pacote malicioso, nem como vínculo verificado do binário ao commit.

| Documento no SHA estável | Blob Git | Evidência |
|---|---|---|
| [docs-source/licenses/Licenses.txt](https://github.com/openmm/openmm/blob/b399af4725573963b46d6c1083fdcf7a37615857/docs-source/licenses/Licenses.txt) | e87905a0f3a46cc8a3c3b2cd0cba6405b5ae5516 | API/Reference/CPU sob MIT; CUDA/OpenCL sob LGPL; terceiros com avisos próprios. |
| [CMakeLists.txt](https://github.com/openmm/openmm/blob/b399af4725573963b46d6c1083fdcf7a37615857/CMakeLists.txt) | 3c6bcdeecbd654abd9bec2892bc701277160bc01 | Plataformas e plugins têm opções de build distintas. CPU e vários plugins ativados por defeito; CUDA/OpenCL/HIP dependem da deteção/configuração. |
| [wrappers/python/setup.py](https://github.com/openmm/openmm/blob/b399af4725573963b46d6c1083fdcf7a37615857/wrappers/python/setup.py) | 356e6deb39c7a774744ae97a771a4e650240eab4 | Licença genérica BSD-like nos metadados; numpy como requisito; extras GPU separados; wrapper liga OpenMM e plugins Amoeba, RPMD e Drude. Declara ainda dados XML/PDB e diretórios de parâmetros de aplicação. |
| [Introdução da documentação de biblioteca](https://github.com/openmm/openmm/blob/b399af4725573963b46d6c1083fdcf7a37615857/docs-source/usersguide/library/01_introduction.rst) | 52260233ab1e4acc61ef5203371c408c76accdb4 | Documentação distingue MIT, LGPL e licenças de terceiros; não reduz toda a biblioteca a uma licença BSD-like. |

### Direitos de componentes a conferir

| Componente no documento primário | Termos declarados / ação |
|---|---|
| API, Reference, CPU | MIT: preservar texto e copyright |
| CUDA/OpenCL | LGPL com documentos LGPL/GPL referenciados; não inferir que excluir o extra CUDA elimina todos os componentes LGPL do pacote |
| SFMT | Termos BSD de três condições; preservar avisos |
| Implementação Hilbert Curve | Termos próprios da Rice University, com requisito de aviso visível onde apropriado |
| AsmJit e irrXML | Termos próprios de estilo zlib, incluindo preservação de avisos de origem/modificação |
| PdbxReader | CC BY 3.0 Unported, segundo o documento OpenMM; atribuição e modificações aplicáveis |
| L-BFGS e VkFFT | Textos permissivos de estilo MIT/MIT declarados; avisos separados |

O mapa é de fonte, não uma afirmação de presença de cada biblioteca numa wheel. O manifesto do wrapper demonstra uma lacuna adicional: o pacote Python inclui potencialmente ficheiros de estruturas, parâmetros e dados de aplicação, cujos termos não ficam automaticamente demonstrados pela licença do motor. É necessário inventariar a composição efetiva e os direitos desses recursos ou excluí-los de qualquer distribuição BioLab. Não foram lidos dados científicos nem executados motores. A opção CPU é objetivo futuro, não comprovação de que basta desativar plugins que o wrapper liga.

**Recomendação R3 (pendente):** manter OpenMM como candidato documental posterior à F02, sem adoção da wheel atual para redistribuição. Avaliar separadamente a viabilidade de uma configuração de avaliação CPU que preserve os componentes necessários ao wrapper e cumpra as licenças efetivas; excluir extras GPU e dados de aplicação não revistos do âmbito inicial da avaliação documental. Não remover plugins por simples suposição; primeiro comprovar dependências e direitos. Nenhuma aprovação de execução, utilização de estruturas, dados ou parâmetros decorre desta recomendação.

## 4. Critérios residuais e sequência de decisão

| Prioridade | Lacuna residual | Evidência de aceitação exigida | Estado |
|---|---|---|---|
| P0 RDKit | Artefacto ↔ revisão de build ↔ código modificado ↔ bibliotecas ligadas | Proveniência verificável ou cadeia alternativa revista, inventário por SO, avisos e versões efetivas | BLOCKED_EVIDENCE |
| P0 Mol* | Bundle ↔ resolução exata e recursos | Manifesto das entradas realmente distribuídas, versões/avisos e proveniência de recursos; decisão bundle/build | BLOCKED_EVIDENCE |
| P0 OpenMM | Distribuição mista e direitos de dados | Inventário efetivo por SO, termos por componente, direitos de recursos e variante de avaliação definida | BLOCKED_EVIDENCE |
| P0 F01.1 | Segurança de dependências concretas | Revisão das dependências diretas/transitivas e incorporadas com versões reais, fontes e riscos; não basta contagem ou licença raiz | NOT_RUN |
| P0 F01.2/F02.3 | Isolamento, aprovação humana e prova autorizada | Revisão independente e provas exigidas no ROADMAP/AGENTS | BLOCKED_APPROVAL |
| P0 F01.3 | Transporte real do contrato | Provas autorizadas de processo, limites, erros e recuperação; opção B já decidida documentalmente | BLOCKED_APPROVAL |

Não são novos critérios do roadmap. Os estados distinguem ausência de prova de decisão negativa e de falha executada. Sem garantia de que os três candidatos venham a ser selecionados. Os oito candidatos restantes mantêm as decisões documentais da #111, sem alteração de prioridade ou exclusão definitiva de fases.

### Decisões residuais propostas ao proprietário (regime F01 assistido)

- R1: aprovar, rejeitar ou adiar a recomendação documental RDKit acima.
- R2: aprovar, rejeitar ou adiar o âmbito documental viewer offline e a comparação bundle/build.
- R3: aprovar, rejeitar ou adiar a delimitação documental OpenMM CPU e a exclusão de recursos sem direitos demonstrados.

Registar decisões no PR com SHA exato e autorização de merge, sem o agente marcar aprovações em nome próprio. Estas decisões só delimitam o trabalho de revisão documental; **não** autorizam instalação, execução, isolamento, dados/pesos, novos direitos ou integração. A F01.1, F01.2 e F01.3 continuam abertas. Contagem oficial permanece 3/47 e 1/14. A próxima prova material é a evidência indicada na primeira tabela, não uma nova ronda de micro-otimizações do núcleo.
