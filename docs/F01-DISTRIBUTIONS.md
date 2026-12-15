# F01.1 — Proveniência, composição e decisão sobre as distribuições prioritárias

**Revisão técnica por agente — não independente.** 2026-12-15. Base BioLab `152f16072bc623b7841e788d838ffe9c25b72ae7`. Dossier central [#7](https://github.com/croquete1/BioLab-Workbench/issues/7), decisão documental anterior [#111](https://github.com/croquete1/BioLab-Workbench/pull/111). Esta análise complementa as fotografias de [UPSTREAMS.md](UPSTREAMS.md) sem substituir as decisões do proprietário em [F01-REVIEW.md](F01-REVIEW.md). Não é parecer jurídico, aprovação de integração ou revisão científica. Nenhum pacote binário, modelo ou dataset foi descarregado, instalado, importado ou executado nesta ronda; consulta exclusivamente de código-fonte declarativo, documentos de licença, metadados e logs públicos de builds históricos. Os hashes dos ficheiros são confrontados entre fontes publicadas; não foram recalculados sobre os binários nesta ronda.

## Resultado de engenharia

A identidade de um release e a sua licença de raiz não constituem prova da cadeia de build nem do conteúdo redistribuído. As três distribuições anteriormente priorizadas continuam **não aprovadas** para integração, execução e redistribuição. Foi resolvida a correspondência documental entre seis wheels RDKit e os logs de um build concreto; foram identificadas as resoluções nativas desse build e a receita de empacotamento OpenMM. A cobertura declarativa do lock Mol* foi quantificada. Permanecem pendentes a composição efetiva, a verificação de avisos e a auditoria de segurança aplicável a cada distribuição, em vez de uma autorização genérica. A prioridade não deve deslocar o caminho crítico para F06/F07 antes de F01/F02.

| Candidato fixado | Evidência nova | Lacuna que altera a decisão |
|---|---|---|
| RDKit 2026.9.3 | Seis hashes finais coincidentes (CPython 3.13–3.15, Windows/Linux x64), revisão de build e resolução Conan/vcpkg identificadas | Falta composição e avisos efetivos, auditoria de segurança e verificação independente dos bytes; receita modifica código e usa dependências não totalmente fixadas |
| Mol* 5.13.1 | Lock npm da versão estável auditado: 825 entradas não raiz, 823 com licença declarada, duas sem licença; sete versões candidatas de componentes do bundle | Lock do projeto não é SBOM dos bytes publicados; build contém timestamp variável e não emite inventário do bundle nesse caminho |
| OpenMM 8.6.1 | Repositório empacotador, duas execuções históricas de CI, patches e matriz Python identificados | Logs de build expirados, vínculo por hash não confirmado; sem wheel CPython 3.15 publicada; API depende de plugins e pacote inclui recursos de aplicação não revistos |

## 1. RDKit: cadeia de origem e dependências nativas

### Receita do empacotador correspondente à versão

A pesquisa de commits do empacotador `kuelumbus/rdkit-pypi` encontrou [555c515cc082c6e48460b0215047f990d90ab449](https://github.com/kuelumbus/rdkit-pypi/commit/555c515cc082c6e48460b0215047f990d90ab449), de 2026-11-30, que altera a tag de origem para `Release_2026_09_3`. O commit indica skip CI. O build relevante foi localizado antes do merge: [PR #174 do empacotador](https://github.com/kuelumbus/rdkit-pypi/pull/174), HEAD `7740f183898c8bf3b2f6fa758fba326a1c2c61b2`, run [45970542734](https://github.com/kuelumbus/rdkit-pypi/actions/runs/45970542734) de 2026-11-27, com checkout do merge de teste `245e983778c3b9d8c0f647be1abaaade23b4acab`. Compararam-se os blobs de setup.py, conanfile.py, vcpkg.json, pyproject.toml e .github/workflows/wheels.yml nesse checkout com os do commit integrado: 5/5 iguais. O [registo PyPI da versão](https://pypi.org/project/rdkit/2026.9.3/#files) publica os seis ficheiros abaixo em 2026-11-30. Os digests finais do cibuildwheel nos logs coincidem com os do registo para os seis; não se confundem com o hash do ZIP de artefactos do GitHub nem com o hash de uma wheel antes de repair. O registo não apresenta atestações de proveniência para estes ficheiros. A correspondência entre fontes públicas é evidência documental forte do build, não autenticação independente nem verificação local dos bytes.

| Documento no commit do empacotador | Blob Git | Evidência nova |
|---|---|---|
| [setup.py](https://github.com/kuelumbus/rdkit-pypi/blob/555c515cc082c6e48460b0215047f990d90ab449/setup.py) | aeaeeb15cd6e7aa8d4108be51a30bdb402d9e5e4 | Clona a tag RDKit, aplica alterações ao código, incluindo exportação de RecursiveLocker; configura visibilidade de símbolos, usa Boost 1.85.0 e recolhe bibliotecas nativas. A tag oficial isolada não representa toda a fonte compilada. |
| [conanfile.py](https://github.com/kuelumbus/rdkit-pypi/blob/555c515cc082c6e48460b0215047f990d90ab449/conanfile.py) | 8db51cecf26f6ae1bee418a22ccd21c64540121e | Boost 1.85.0 em receita modificada chris/mod_boost; expat 2.7.5 declarado. Para Linux/macOS nas condições do manifesto, pixman 0.43.4, Cairo 1.18.0, libpng 1.6.43, Fontconfig 2.15.0 e FreeType 2.13.2. Não é a resolução transitiva nem prova das versões ligadas. |
| [vcpkg.json](https://github.com/kuelumbus/rdkit-pypi/blob/555c515cc082c6e48460b0215047f990d90ab449/vcpkg.json) | 2f5f9dda649b716655f036bbfede680782780cf2 | Cairo e FreeType para Windows, sem versão/baseline neste manifesto. Não permite atribuir as versões das DLLs apenas a este ficheiro. |
| [pyproject.toml](https://github.com/kuelumbus/rdkit-pypi/blob/555c515cc082c6e48460b0215047f990d90ab449/pyproject.toml) | 0da8d792ba272b222070f1503d120bafa0cdc85d | Imagem manylinux com tag latest, atualização de pacotes do SO, várias dependências de build sem versão fixa; repair Linux auditwheel e Windows delvewheel com diretórios adicionais de bibliotecas. Os dois binários têm cadeias distintas. |

### Correspondência documental do build com a publicação

| ABI / plataforma x64 | Job original (2026-11-27) | SHA-256 final no log e no PyPI |
|---|---|---|
| cp313 / Windows | [140409611606](https://github.com/kuelumbus/rdkit-pypi/actions/runs/45970542734/job/140409611606) | `2d7fe9740b39b784e30b32637dc0da312d4c2e3ce26118db9e49ef1bf1cd30e4` |
| cp313 / manylinux_2_28 | [140409611779](https://github.com/kuelumbus/rdkit-pypi/actions/runs/45970542734/job/140409611779) | `12543fa43e5aba0188e6bce9275cc9230cc93894fc161de6c50f5d7f31260a8d` |
| cp314 / Windows | [140409611121](https://github.com/kuelumbus/rdkit-pypi/actions/runs/45970542734/job/140409611121) | `6741ffa134d2b7b43bda3ce56d42bb70dfca4583ba535757c7922da43e597713` |
| cp314 / manylinux_2_28 | [140409611718](https://github.com/kuelumbus/rdkit-pypi/actions/runs/45970542734/job/140409611718) | `da6635735c00cb015f373cbdeedc6e7075163d0555823db37948f1d347267c53` |
| cp315 / Windows | [140409611473](https://github.com/kuelumbus/rdkit-pypi/actions/runs/45970542734/job/140409611473) | `7cfd04e1a7460bd74e83f9cce2f2e3f50512f2975a4c76c9c706abc2c6830871` |
| cp315 / manylinux_2_28 | [140409611486](https://github.com/kuelumbus/rdkit-pypi/actions/runs/45970542734/job/140409611486) | `fe1be414fb8fe5854e073f9a79898fcae69cca53f5e832f645e193cdee3b75e5` |

**Resultado: 6/6 correspondências.** Os seis jobs upstream foram concluídos com sucesso. Estes resultados históricos não são smoke tests BioLab, não comprovam execução isolada na máquina do proprietário e não devem ser usados para encerrar F01.2. Preservam-se IDs, SHA e datas porque logs e artefactos upstream podem expirar.

### Resolução observada no build (não SBOM da wheel)

Os logs dos dois jobs cp313 contêm o grafo Conan e, no Windows, a resolução vcpkg; os jobs cp314/cp315 Windows repetem as nove versões vcpkg abaixo. As versões são de dependências preparadas para o build, não prova de que cada biblioteca foi incorporada ou ligada a um determinado módulo. Os sufixos #n em vcpkg são revisões de port.

| Família | Windows vcpkg | Linux Conan cp313 |
|---|---|---|
| Brotli | 1.2.1 | 1.2.1 |
| bzip2 | 1.0.8#6 | 1.0.8 |
| Cairo | 1.18.6 | 1.18.0 |
| Expat | 2.10.0 | 2.7.5 |
| Fontconfig | 2.17.1#2 | 2.15.0 |
| FreeType | 2.15.0 | 2.13.2 |
| libpng | 1.6.59#1 | 1.6.43 |
| pixman | 0.46.4#1 | 0.43.4 |
| zlib | 1.4 | 1.4 |

Boost 1.85.0, receita modificada, surge em ambos os grafos Conan cp313 com revisões distintas: Windows `0b626d622d2331ec64898b08eaaadd23`, Linux `e4d0f8905e87fdeb06b6ceb14981a808`. O grafo Conan Windows inclui também Expat 2.7.5, bzip2 1.0.8 e zlib 1.4, ao mesmo tempo que o vcpkg resolve a sua própria cadeia. A discrepância anterior Expat 2.7.5/2.10.0 está portanto explicada na resolução do build; a wheel Windows cp313 observada anteriormente declarou 2.10.0 na DLL. Ainda não está provada a ligação efetiva de cada biblioteca nem se existem duas cópias de código nas wheels. As versões Linux não são atribuídas às DLLs Windows. O log Linux cp313 também regista uma tentativa de download zlib com hash divergente; o job termina com sucesso, mas esta observação exige confirmar a origem final e o digest efetivamente aceite antes de declarar build reproduzível. Não inferir adulteração a partir de uma tentativa falhada.

A cadeia de evidência passa agora de candidato por versão para build identificado com correspondência de hash. Mantêm-se pendentes os avisos aplicáveis às versões efetivamente incorporadas, os termos Microsoft, as alterações locais a RDKit, a composição por artefacto e a auditoria de vulnerabilidades.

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

**Recomendação R1 (pendente):** manter RDKit como candidato documental da F05, mas não adotar as wheels atuais como componente redistribuível nem declarar instalação reproduzível. Preservar a associação documental já encontrada para as seis wheels e concentrar a avaliação residual no inventário efetivamente ligado, versões/avisos, direitos de redistribuição e auditoria de segurança; avaliar alternativa se estas provas não forem obtidas. Não reabrir a procura de um build para os seis hashes sem nova evidência contraditória. A autorização posterior de uma avaliação local isolada é distinta de redistribuição. Nenhuma execução é autorizada por R1.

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

### Auditoria integral do lock da release

A leitura programática do JSON lock v3 no blob fixado acima percorreu as 825 entradas não raiz. Todas têm campos de resolução e integridade declarados, com URL de resolução no domínio registry.npmjs.org. A distribuição dos campos de licença é: MIT 725; ISC 43; Apache-2.0 23; BSD-3-Clause 12; BlueOak-1.0.0 8; BSD-2-Clause 6; duas sem campo license; seis outras expressões individuais (Apache-2.0 AND BSD-3-Clause, Python-2.0, CC-BY-4.0, WTFPL OR MIT, 0BSD, MIT OR CC0-1.0). Total reconciliado: 825. As duas entradas sem licença declarada são `node_modules/glob2base` 0.0.12 e `node_modules/union` 0.5.0, ambas marcadas dev; ausência no lock não significa ausência de licença upstream nem comprova que não entram no bundle. Há 619 entradas marcadas dev e 87 marcadas optional (grupos não necessariamente disjuntos). Não se verificaram bytes dos tarballs nem assinaturas: campos de integridade e URLs são declarações do lock. Os identificadores de dependências devem ser reconciliados com o bundle efetivo antes de preparar avisos de redistribuição. A tentativa de recuperar o tarball npm nesta ronda foi bloqueada pelo acesso disponível, pelo que a análise anterior do source map não foi repetida.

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

### Origem do empacotamento e compatibilidade declarada

Foi identificado o repositório separado [openmm/openmm-build-wheels](https://github.com/openmm/openmm-build-wheels), [PR #51](https://github.com/openmm/openmm-build-wheels/pull/51), HEAD `ad1adc0ee6bcb7836c303358190ac9ee6b1e4c99`, integrado em `944f549a9329f57526319ed33977ccb1038c7546`. O workflow fixado [.github/workflows/BuildWheels.yml](https://github.com/openmm/openmm-build-wheels/blob/944f549a9329f57526319ed33977ccb1038c7546/.github/workflows/BuildWheels.yml), blob `178256f67ee85a7f29223a84d5766b7bcf408934`, indica GIT_REVISION b399af4, correspondente ao SHA estável de OpenMM acima, e aplica patches específicos do empacotador. A matriz original cobre CPython 3.10–3.14; o build Linux declara OpenCL ativo e empacotamento separado de extensões GPU, não uma distribuição exclusivamente CPU. Os runs [34623145612](https://github.com/openmm/openmm-build-wheels/actions/runs/34623145612) (PR) e [34641875867](https://github.com/openmm/openmm-build-wheels/actions/runs/34641875867) (push) de 2026-09-11 estão marcados success. Os artefactos já não constavam da lista do run push consultado; a consulta do log Windows cp313 devolveu HTTP 410. Não foi possível confrontar os hashes finais com o PyPI, ao contrário do RDKit. Isto mantém a associação exata como BLOCKED_EVIDENCE, não como erro de build.

| Ambiente x64 | CPython 3.13 | CPython 3.14 | CPython 3.15 |
|---|---|---|---|
| Windows | Wheel publicada | Wheel publicada | Sem wheel na release 8.6.1 |
| Linux | Wheel publicada (manylinux_2_34) | Wheel publicada (manylinux_2_34) | Sem wheel na release 8.6.1 |

Consulta ao registo PyPI em 2026-12-15. Disponibilidade de artefacto não é confirmação de compatibilidade física ou funcional. É uma incompatibilidade de distribuição relevante para o ambiente Python 3.15 de referência do BioLab; não obrigar a alterar o Python do projeto, instalar outro runtime ou compilar o motor para contornar este resultado. A futura escolha do ambiente externo fica condicionada à aprovação e prova de isolamento.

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
| P0 RDKit | Associação documental das seis wheels ao build histórico | SHA-256 final coincidente nos logs e no PyPI, checkout e receita identificados | DOCUMENTARY_MATCH (6/6; não atestação) |
| P0 RDKit | Bibliotecas ligadas, licenças e avisos efetivos | Inventário por artefacto/SO, direitos e revisão de versões, incluindo cadeias Conan/vcpkg distintas | BLOCKED_EVIDENCE |
| P0 Mol* | Resolução declarada no lock da release | 825 entradas examinadas, 823 com licença declarada, 2 sem campo; origem e integridade declaradas | DOCUMENTARY_INVENTORY |
| P0 Mol* | Bundle ↔ resolução exata e recursos | Manifesto das entradas realmente distribuídas, versões/avisos e proveniência de recursos; decisão bundle/build | BLOCKED_EVIDENCE |
| P0 OpenMM | Empacotador e matriz de distribuição | Fonte/receita e CI histórico identificados; ausência de wheel CPython 3.15 no registo da versão | DOCUMENTARY_INVENTORY |
| P0 OpenMM | Correspondência de hash, distribuição mista e direitos de dados | Recuperar evidência do build final ou alternativa revista, inventário por SO, termos por componente e recursos | BLOCKED_EVIDENCE |
| P0 F01.1 | Segurança de dependências concretas | Revisão das dependências diretas/transitivas e incorporadas com versões reais, fontes e riscos; não basta contagem ou licença raiz | NOT_RUN |
| P0 F01.2/F02.3 | Isolamento, aprovação humana e prova autorizada | Revisão independente e provas exigidas no ROADMAP/AGENTS | BLOCKED_APPROVAL |
| P0 F01.3 | Transporte real do contrato | Provas autorizadas de processo, limites, erros e recuperação; opção B já decidida documentalmente | BLOCKED_APPROVAL |

Não são novos critérios do roadmap. Os estados distinguem ausência de prova de decisão negativa e de falha executada. Sem garantia de que os três candidatos venham a ser selecionados. Os oito candidatos restantes mantêm as decisões documentais da #111, sem alteração de prioridade ou exclusão definitiva de fases.

### Decisões residuais propostas ao proprietário (regime F01 assistido)

- R1: aprovar, rejeitar ou adiar a recomendação documental RDKit acima.
- R2: aprovar, rejeitar ou adiar o âmbito documental viewer offline e a comparação bundle/build.
- R3: aprovar, rejeitar ou adiar a delimitação documental OpenMM CPU e a exclusão de recursos sem direitos demonstrados.

Registar decisões no PR com SHA exato e autorização de merge, sem o agente marcar aprovações em nome próprio. Estas decisões só delimitam o trabalho de revisão documental; **não** autorizam instalação, execução, isolamento, dados/pesos, novos direitos ou integração. A F01.1, F01.2 e F01.3 continuam abertas. Contagem oficial permanece 3/47 e 1/14. As correspondências e inventários documentais não são novas aprovações nem equivalem a critérios fechados. A próxima prova material é completar os itens residuais, não repetir as correspondências já resolvidas nem voltar a micro-otimizações do núcleo.
