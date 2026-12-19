# F01.1 — Proveniência, composição e decisão sobre as distribuições prioritárias

**Revisão técnica por agente — não independente.** 2026-12-15. Base BioLab `152f16072bc623b7841e788d838ffe9c25b72ae7`. Dossier central [#7](https://github.com/croquete1/BioLab-Workbench/issues/7), decisão documental anterior [#111](https://github.com/croquete1/BioLab-Workbench/pull/111). Esta análise complementa as fotografias de [UPSTREAMS.md](UPSTREAMS.md) sem substituir as decisões do proprietário em [F01-REVIEW.md](F01-REVIEW.md). Não é parecer jurídico, aprovação de integração ou revisão científica. Nenhum pacote binário, modelo ou dataset foi descarregado, instalado, importado ou executado nesta ronda; consulta exclusivamente de código-fonte declarativo, documentos de licença, metadados e logs públicos de builds históricos. Os hashes dos ficheiros são confrontados entre fontes publicadas; não foram recalculados sobre os binários nesta ronda.

## Resultado de engenharia

A identidade de um release e a sua licença de raiz não constituem prova da cadeia de build nem do conteúdo redistribuído. As três distribuições anteriormente priorizadas continuam **não aprovadas** para integração, execução e redistribuição. Foi resolvida a correspondência documental entre seis wheels RDKit e os logs de um build concreto; foram identificadas as resoluções nativas desse build e a receita de empacotamento OpenMM. A cobertura declarativa do lock Mol* foi quantificada. Permanecem pendentes a composição efetiva, a verificação de avisos e a auditoria de segurança aplicável a cada distribuição, em vez de uma autorização genérica. A prioridade não deve deslocar o caminho crítico para F06/F07 antes de F01/F02.

| Candidato fixado | Evidência nova | Lacuna que altera a decisão |
|---|---|---|
| RDKit 2026.9.3 | Seis hashes finais coincidentes (CPython 3.13–3.15, Windows/Linux x64), revisão de build e resolução Conan/vcpkg identificadas | Falta composição e avisos efetivos, auditoria de segurança e verificação independente dos bytes; receita modifica código e usa dependências não totalmente fixadas |
| Mol* 5.13.1 | Lock npm: 825 entradas não raiz; as duas omissões de licença resolvidas documentalmente nos commits das versões exatas. Triagem de quatro avisos: sete correspondências em cinco entradas | Lock do projeto não é SBOM dos bytes publicados; build contém timestamp variável e não emite inventário do bundle nesse caminho |
| OpenMM 8.6.1 | Registo PyPI e bytes dos wheels x64 CPython 3.14 conferidos; tag resolvida para commit `b399af4725573963b46d6c1083fdcf7a37615857` | PyPI marca os wheels sem proveniência; wheel tem código nativo e dados de aplicação sem avisos de licença no arquivo; dependências binárias, direitos dos recursos e vínculo ao build continuam por provar; sem wheel CPython 3.15 estável |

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

### Textos de licença fixados por versão e revisão

Consulta dos documentos originais por tag, resolvida para SHA completo. As seis linhas representam quatro famílias e seis versões, não seis bibliotecas adicionais. O texto upstream não prova, por si só, a composição dos binários reparados ou os avisos efetivamente incluídos.

| Família/versão observada no build | Texto primário na revisão fixada | Blob Git | Termos principais declarados |
|---|---|---|---|
| libpng 1.6.43 | [LICENSE](https://github.com/pnggroup/libpng/blob/ed217e3e601d8e462f7fd1e04bed43ac42212429/LICENSE) | 25f298f0fcfd8757bbd9a6386d8fcb2d644cfce9 | PNG Reference Library License v2 |
| libpng 1.6.59 | [LICENSE](https://github.com/pnggroup/libpng/blob/cd952f49f95bb27154ae77dbb103032d95f6e580/LICENSE) | 1b765ae9f96abea77d3d9a88c543e3b5f4725813 | PNG Reference Library License v2 |
| Expat 2.7.5 | [COPYING](https://github.com/libexpat/libexpat/blob/f31adfd584b7f6c50bbf4d22eb928538ffc9145a/expat/COPYING) | c6d184a8aae845ce7bf4d195b214d8244d457f8f | MIT |
| Expat 2.10.0 | [COPYING](https://github.com/libexpat/libexpat/blob/a70841d9ffa64ddde29ab824ed6305035ebe4c47/expat/COPYING) | c6d184a8aae845ce7bf4d195b214d8244d457f8f | MIT; mesmo blob da versão 2.7.5 |
| Brotli 1.2.1 | [LICENSE](https://github.com/google/brotli/blob/db24a98aed38a16de78cc05ca15cdd8dc2a0d92d/LICENSE) | 33b7cdd2dbaeddce1e35aa1a13f63d71154dc42f | MIT |
| zlib 1.4 | [README, Copyright notice](https://github.com/madler/zlib/blob/99623ef7097352da7993ba614161fd6a311e046e/README) | 265c8b47d316c409ab970894c3c94f40796a2001 | Zlib; preservar as condições de origem, alterações e avisos |

O log Windows cp313 (job 140409611606, 09:09:31 UTC de 2026-11-27) regista ainda a instalação de ficheiros copyright pelos ports e um conjunto agregado de expressões SPDX, incluindo FTL ou GPL-2.0-or-later, LGPL-2.1-only ou MPL-1.1, GPL-3.0-or-later, MIT, Zlib, bzip2-1.0.6 e libpng-2.0. O resumo inclui ferramentas de build; **não atribuir uma licença desse conjunto a uma DLL por associação**, nem interpretar GPL-3.0-or-later como prova de ligação à wheel. Os ficheiros copyright do ambiente de build não são os avisos da wheel redistribuída. O resultado não resolve os direitos Microsoft nem os avisos efetivos de Boost modificado, Cairo, FreeType, Fontconfig, pixman e bzip2. As tentativas de obter os textos FreeType das tags exatas pelo conector devolveram 404, não ausência de licença.

### Triagem de segurança por versão observada (2026-12-15)

| Componente e versão no grafo de build | Aviso e fronteira corrigida | Decisão documental |
|---|---|---|
| libpng Linux 1.6.43 (Conan) | [Avisos oficiais libpng](https://www.libpng.org/pub/png/libpng.html), incluindo CVE-2025-64720 e CVE-2025-65018 (corrigidos em 1.6.51), CVE-2025-66293 (1.6.52), CVE-2026-33416 (1.6.56) | Versão observada abrangida; não aceitar o grafo como atualizado. Confirmar presença, ligação e correções aplicadas à distribuição efetiva. |
| libpng Linux 1.6.43 / Windows vcpkg 1.6.59 | [GHSA-qvg3-h654-xq3j / CVE-2026-46675](https://github.com/pnggroup/libpng/security/advisories/GHSA-qvg3-h654-xq3j), publicado 2026-09-29, afeta 1.6.0–1.6.58; corrigido em 1.6.59 | Linux abrangido pelo intervalo; Windows 1.6.59 fora **deste** intervalo. Não é declaração de segurança global da wheel Windows. |
| Expat 2.7.5 (Conan Linux e Windows) | [CVE-2026-56132](https://github.com/advisories/GHSA-425r-vwq2-26qv), anterior a 2.8.2; [changelog Expat 2.8.5 fixado](https://github.com/libexpat/libexpat/blob/4b3f0b06f39fb5529cead381694f8929901bc273/expat/Changes) documenta correções adicionais nas versões 2.8.2–2.8.5 | Versão observada abrangida; Expat Windows vcpkg 2.10.0 está fora deste intervalo, mas a cadeia Conan Windows também contém 2.7.5. Verificar qual código está ligado e patches. |

A evidência anterior de UPSTREAMS.md identificou no Linux cp313 as sete bibliotecas Boost embutidas; não identificou libpng ou Expat como bibliotecas separadas embutidas nessa wheel. Não é lícito inferir a ausência ou presença de código estaticamente ligado só a partir dos nomes de ficheiros. Os avisos acima são correspondências de **versões de build**, não provas de explorabilidade em RDKit ou no BioLab. Não foram efetuados testes de exploração. As versões Windows distintas não herdam automaticamente a conclusão Linux. Não se atribui CVE-2025-27363 a FreeType 2.13.2 apenas por a correção de algumas distribuições ter sido publicada em 2.13.3: confirmar primeiro o intervalo do aviso e os patches efetivos.

Não há revisão completa de CVEs para qualquer uma das wheels: bibliotecas nativas e dependências Python numpy/Pillow ainda não têm resolução efetiva integral por SO. A estratégia de correção proposta é selecionar uma distribuição com composição verificável e correções de segurança demonstradas, sem substituir DLLs ou bibliotecas do upstream por conta própria. As versões corrigidas acima são limites dos avisos específicos, não pins aprovados nem uma proposta de downgrade. A aceitação de uma alternativa requer nova correspondência de hashes, inventário, avisos e testes autorizados.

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

### Resolução das duas omissões de licença do lock

| Entrada em falta | Fonte primária da versão exata | Blob do texto | Resultado |
|---|---|---|---|
| glob2base 0.0.12 | [LICENSE em d3fadacea](https://github.com/yocontra/glob2base/blob/d3fadacea415f4676fd431c90cd2205a2f1e6b26/LICENSE), tag v0.0.12; package.json confirma versão e campo histórico licenses | 7cbe012c64573df69f4f24c943a6e9d79b175802 | MIT; dependência direta de cpx2 9.0.0 (dev) |
| union 0.5.0 | [LICENSE em b69c2c0e](https://github.com/flatiron/union/blob/b69c2c0eb95d48b49e72182e53c1788efa195cc0/LICENSE), tag 0.5.0; package.json confirma versão | b7e5560d77ff8111df561af239c451f89d2bc371 | MIT; dependência direta de http-server 14.1.1 (dev) |

Resultado: os dois campos omitidos têm agora evidência primária de licença no código-fonte das versões fixadas. Assim, 825/825 entradas têm uma declaração no lock ou referência documental de licença para a omissão; 823 são apenas declarações do lock, não licenças de tarballs individualmente verificadas. Não substituir o lock upstream nem afirmar que o conteúdo do bundle está auditado. Se os componentes forem efetivamente distribuídos, verificar os avisos dos tarballs exatos e preservar os copyrights aplicáveis.

### Triagem de segurança reproduzível da resolução npm

Foram selecionados quatro avisos concretos de componentes observados no lock e lidos os registos OSV do [GitHub Advisory Database fixado](https://github.com/github/advisory-database/tree/01d7863d9cdfb37342625aa59b0aedbb68bd0546). Em JavaScript, percorreu-se o objeto packages das 825 entradas não raiz e comparou-se o nome canónico de cada caminho com package.name de cada aviso npm, rejeitando avisos retirados. Para os intervalos selecionados (exatamente introduced/fixed e versões x.y.z numéricas), compararam-se os três componentes numericamente: introduced inclusivo, fixed exclusivo, união de intervalos. Sem instalar npm, correr código de dependências ou transmitir o lock a terceiros. Resultado: **7 pares entrada/aviso, 5 caminhos únicos, 4 avisos**.

| Caminho no lock (prefixo node_modules/) | Versão | Aviso | Fronteira corrigida do intervalo observado |
|---|---|---|---|
| glob | 13.0.6 | [GHSA-3g3m-2fjr-6pw4](https://github.com/advisories/GHSA-3g3m-2fjr-6pw4) | 13.0.7; existe também intervalo 14.0.0–antes de 14.0.2 |
| test-exclude/node_modules/glob | 10.5.0 | GHSA-3g3m-2fjr-6pw4 | 13.0.7 |
| minimatch | 10.2.5 | [GHSA-g3hv-75wg-m249](https://github.com/advisories/GHSA-g3hv-75wg-m249) | 11.0.1 |
| test-exclude/node_modules/glob/node_modules/minimatch | 9.0.9 | GHSA-g3hv-75wg-m249 | 11.0.1 |
| minimatch | 10.2.5 | [GHSA-c859-jr93-m5j4](https://github.com/advisories/GHSA-c859-jr93-m5j4) | 11.0.8 |
| test-exclude/node_modules/glob/node_modules/minimatch | 9.0.9 | GHSA-c859-jr93-m5j4 | 11.0.8 |
| qs | 6.16.0 | [GHSA-6pq8-jhm2-2vcw](https://github.com/advisories/GHSA-6pq8-jhm2-2vcw) | 6.16.1 |

Os registos fixados são de 2026/10 (GHSA-3g3m, blob 2ce069dc44f48b2a5db05012b03a1e195fdbb752; GHSA-g3hv, 6c3b72e683ced5fccd22a50d88624335d840be1b; GHSA-6pq8, 62078f0a8f3edad59a11787c4fbc972a8a91eecf) e 2026/12 (GHSA-c859, 54005aa39611fd819ea6e23e5615df2de1ddc378). O primeiro glob tem vários consumidores de desenvolvimento (Jest, cpx2); o glob aninhado é de test-exclude. As quatro entradas glob/minimatch são dev. A entrada qs é não-dev, utilizada nas cadeias declaradas de express e union; não está comprovada a presença/utilização no viewer offline. Estes avisos exigem verificação da composição real e da árvore de build. A alteração major de glob/minimatch pode quebrar consumidores; não forçar overrides nem declarar que uma fronteira de um aviso resolve os demais. Para um build futuro aprovado, exigir que o inventário resolvido completo não contenha estas versões afetadas ou que a não aplicabilidade específica seja comprovada e revista; substituir/atualizar consumidores quando necessário, com regressões. Para um bundle publicado, confirmar presença e uso dos componentes antes de atribuir risco de runtime.

**Limite da cobertura:** foram avaliados quatro avisos selecionados contra as 825 entradas, não todos os avisos do ecossistema. A consulta em lote ao endpoint global /advisories não foi permitida pelo conector disponível; sem auditoria integral, sem instalação e sem scanner executado. Não declarar as 820 restantes seguras. A proposta R2 passa a incluir esta lacuna material de segurança de build/runtime.

### Escolha técnica proposta

| Alternativa | Vantagem | Limitação |
|---|---|---|
| Consumir o bundle publicado, com avisos próprios completos | Menor custo de manutenção e preservação do artefacto original | Precisa de provar a relação com o lock, componentes, licenças e recursos efetivamente distribuídos; o inventário anterior não é suficiente |
| Build local do viewer a partir do commit estável | Permite produzir inventário de entradas efetivamente ligadas e delimitar os recursos a distribuir | Exige aprovação específica, ambiente isolado e resolução de dependências verificadas; timestamp variável impede prometer reprodução byte a byte sem controlar essa fonte de variação; a fonte continua externa |

**Recomendação R2 (pendente):** limitar a avaliação documental à aplicação viewer offline, excluindo servidores, MVS stories, CLI, imagens de direitos incertos e recursos que não forem necessários. Preferir estudar a viabilidade de uma distribuição produzida a partir da release fixada, com mapa das entradas reais e avisos completos, em vez de incorporar o tarball integral. A decisão de produzir um build só pode ocorrer após os gates aplicáveis; não é autorização para executar npm ou criar um bundle agora. A resolução candidata deve endereçar as sete correspondências de avisos acima, inclusive cópias aninhadas e a dependência não-dev qs, e produzir evidência do âmbito efetivo. Se a opção do bundle publicado puder apresentar a mesma prova de composição, compará-la antes de manter um build próprio. Não antecipar F06 nem prometer equivalência entre distribuições.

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

## 4. Alternativas de distribuição: decisão comparativa (2026-12-15)

A disponibilidade de uma versão posterior não prova que os findings anteriores ficaram resolvidos. Foram consultados registos públicos e receitas fixadas; nenhuma instalação, resolução de ambiente por solver, compilação ou execução de upstream. Não alterar versões do Python do BioLab nem introduzir gestores de pacotes no produto. Nenhuma alternativa abaixo é aprovada para instalação ou execução.

### RDKit: comparar distribuição modular conda-forge, sem alterar a versão científica

A consulta ao [PyPI RDKit](https://pypi.org/project/rdkit/) continua a identificar 2026.9.3 como release estável. A [2026.9.3a1](https://pypi.org/project/rdkit/2026.9.3a1/) é uma distribuição alpha posterior, com ABI distinta; não há prova de que resolva as bibliotecas em causa. Não usar uma pré-release como correção automática.

O [feedstock conda-forge/rdkit](https://github.com/conda-forge/rdkit-feedstock/tree/0d4f686ae075bc05edf39602b3217340ebaf0a9e) prepara a versão 2026.09.3, a mesma versão de origem com normalização diferente no nome. A [receita meta.yaml](https://github.com/conda-forge/rdkit-feedstock/blob/0d4f686ae075bc05edf39602b3217340ebaf0a9e/recipe/meta.yaml), blob `a40cf79ec219683faaa2ac3a5c74d950e7d293ac`, declara o SHA-256 do arquivo de fonte `3c7c113ccd3e9196f7914d895839e23a3c937da1228b9e0c1c4b50558fe17d75` e dois patches (pg_regress.patch, pyproject.patch). É o hash declarado da fonte, não de um pacote instalado. Divide a distribuição em librdkit, librdkit-dev, rdkit, rdkit-dev e rdkit-postgresql. O binding Python declara dependência exata do subpacote librdkit e dependências próprias numpy, pandas, matplotlib-base, Pillow, pycairo, reportlab e sqlalchemy. O núcleo nativo declara Cairo, FreeType, Expat, Boost e Eigen no host de build. A separação melhora a possibilidade de auditar as bibliotecas por pacote, mas aumenta o número de componentes a rever e não demonstra quais versões o solver selecionará. Não assumir que os pacotes conda resolvem os CVEs da wheel.

| Plataforma x64 / Python 3.15 | Ficheiro publicado no canal conda-forge main | Configuração do build no feedstock |
|---|---|---|
| Windows | win-64/rdkit-2026.09.3-py315h5b87cfc_0.conda | [.ci_support/win_64_python3.15.____cp315.yaml](https://github.com/conda-forge/rdkit-feedstock/blob/0d4f686ae075bc05edf39602b3217340ebaf0a9e/.ci_support/win_64_python3.15.____cp315.yaml), blob f448ab51c522e1998356fa5a95af3a4e380afca2, VS2022 |
| Linux | linux-64/rdkit-2026.09.3-py315h3591770_0.conda | [.ci_support/linux_64_python3.15.____cp315.yaml](https://github.com/conda-forge/rdkit-feedstock/blob/0d4f686ae075bc05edf39602b3217340ebaf0a9e/.ci_support/linux_64_python3.15.____cp315.yaml), blob 06f94619eba611d13f9c0749b2ebbc4cf04119f8, GCC 15 |

Fonte de publicação: [lista de ficheiros 2026.09.3](https://anaconda.org/conda-forge/rdkit/files/manage?page=0&version=2026.09.3). As duas configurações declaram Boost 1.90, Python 3.15, NumPy 2, Expat e FreeType major 2, Cairo major 1. Existe ainda uma pinagem de configuração librdkit 2026.03.2, enquanto a receita declara pin exata do subpacote produzido. Esta divergência fica esclarecida ao nível dos metadados publicados dos dois bindings: ambos exigem librdkit 2026.09.3 com build exato, conforme a tabela seguinte. Não é prova de ambiente instalado. Em 2026-12-17, o endpoint API e os índices de canal com SHA-256 estavam inacessíveis; a consulta só de leitura de 2026-12-19 à API oficial passou a devolver os metadados dos quatro artefactos cp315 x64 descritos abaixo. Sem pacotes descarregados. O licenciamento do canal, dos pacotes e dos binários efetivos continua sujeito a revisão; não requerer um canal comercial.

### Reconciliação dos metadados dos bindings cp315 publicados

Consulta GET só de leitura, em 2026-12-19, às APIs oficiais [librdkit 2026.09.3](https://api.anaconda.org/release/conda-forge/librdkit/2026.09.3) e [rdkit 2026.09.3](https://api.anaconda.org/release/conda-forge/rdkit/2026.09.3). As entradas `distributions` identificam nome, plataforma, build, data de publicação, tamanho e SHA-256 declarado pelo registo para os quatro artefactos abaixo; todos indicam upload em 2026-11-27 e licença BSD-3-Clause.

| Plataforma x64 | Artefacto `.conda` | Tamanho (bytes) | SHA-256 declarado pela API |
|---|---|---:|---|
| Linux | `librdkit-2026.09.3-h61648e3_0.conda` | 10 930 008 | `edd93f470fcdcb947fa0ed0a6b5290619cf40abe432804dfafcc90ac406641ea` |
| Linux | `rdkit-2026.09.3-py315h3591770_0.conda` | 20 668 871 | `1b0330428475c1a05f137508428f9c4d1ea624a6b07a0e1ff5dc8e68bafc22e4` |
| Windows | `librdkit-2026.09.3-h1f2d52e_0.conda` | 13 206 263 | `0181a801ebe152f3c42af25c6fcaa62107f5ace82195788df3a75d22f272b256` |
| Windows | `rdkit-2026.09.3-py315h5b87cfc_0.conda` | 17 880 043 | `69beeca9592937ddba64151787da0eeaac358f74b76656167e489fdba349dddb` |

As fichas dos bindings cp315 publicadas pela [Anaconda para Windows](https://anaconda.org/conda-forge/rdkit/files/modal/info/6b09184db2d9a2968da2d1ca) e [Linux](https://anaconda.org/conda-forge/rdkit/files/modal/info/6b0909b1263dbb5bc444b22b) declaram, respetivamente, `librdkit 2026.09.3 h1f2d52e_0` e `librdkit 2026.09.3 h61648e3_0`, em concordância com as quatro entradas da API. Os metadados dos bindings cp313 ([Windows](https://anaconda.org/conda-forge/rdkit/files/modal/info/6b09167a883d6697e756a692), [Linux](https://anaconda.org/conda-forge/rdkit/files/modal/info/6b090955dd70c8b36744b234)) confirmam os mesmos builds nativos para outra ABI Python. A receita fixada em `0d4f686` declara pin exata de `librdkit` no `run_exports` e no binding. Isto reconcilia a configuração de build que ainda referia 2026.03.2 ao nível da receita e dos metadados publicados. A identidade dos dois arquivos nativos e o `run_exports` interno foram verificados posteriormente, conforme abaixo; isso não prova um ambiente instalado.

Os SHA-256 da tabela continuam a ser valores declarados pela API para os quatro artefactos; nesta ronda foram recalculados apenas sobre os dois arquivos nativos `librdkit`, sem descarregar os bindings. A API de release não devolve `info/run_exports.json`; a leitura estática dos arquivos nativos confirmou que o `run_exports` Linux publicado contém o `weak` `h9b810ca_0`, enquanto Windows contém `h1f2d52e_0`. O log do build oficial mostra o mesmo `h9b810ca_0` na receita renderizada, mas regista o pacote final `librdkit` como build `h61648e3_0`, igual à pinagem do binding cp315. Isto localiza a discrepância no percurso de renderização/build/publicação; continua por explicar por que a pinagem exata renderizada não coincide com o build final. Não inferir incompatibilidade do binário ou sucesso/falha de resolução sem uma prova separada. A proveniência prefix.dev continua sem verificação criptográfica.

| Restrição publicada | Windows e Linux cp315 |
|---|---|
| Python | >=3.15,<3.16.0a0; python_abi 3.15.* *_cp315 |
| Cairo | >=1.18.6,<2.0a0 |
| Boost | libboost e libboost-python >=1.90.0,<1.91.0a0 |
| Expat | libexpat >=2.11.0,<3.0a0 |
| FreeType | libfreetype e libfreetype6 >=2.14.3 |
| PostgreSQL client | libpq >=18.7,<19.0a0 |
| NumPy | >=1.25,<3 |
| Restantes dependências Python declaradas | matplotlib-base, pandas, Pillow, pycairo, reportlab, sqlalchemy |
| Específicas Windows | ucrt >=10.0.20348.0, vc >=14.3,<15, vc14_runtime >=14.44.35211 |
| Específicas Linux | __glibc >=2.17,<3.0.a0, libgcc e libstdcxx >=15 |

**Resultado material:** a restrição direta de Expat 2.11 ou superior exclui 2.7.5 e 2.10.0 para essa dependência do binding e fica acima da fronteira corrigida 2.8.2 de CVE-2026-56132. Não prova que o pacote não incorpora outra cópia estática. Não se encontrou uma restrição direta de libpng no binding; Cairo e outras dependências podem introduzi-lo transitivamente. Exigir no grafo futuro libpng fora dos intervalos dos avisos selecionados (incluindo a fronteira 1.6.59), sem assumir que basta Cairo 1.18.6. A presença de libpq é uma dependência direta mesmo excluindo a saída rdkit-postgresql: acrescenta superfície de manutenção que deve entrar na auditoria, sem implicar instalação de um servidor de base de dados. Boost 1.90 difere da wheel PyPI 1.85; equivalência científica não é presumida.

As entradas oficiais de release disponibilizam agora metadados primários e SHA-256 declarados para os quatro artefactos, mas não houve recálculo sobre bytes nem leitura do `info/run_exports.json`. Os índices completos de repodata e o fecho transitivo não foram recuperados. Não há solver executado, SBOM efetiva ou verificação de binários. A recomendação documental ganha evidência sobre identidade e requisitos diretos, não autorização. Aceitar apenas após revisão do grafo transitivo efetivo, licenças e avisos, composição dos pacotes e findings; se não for possível, adiar.

**Proposta R1 revista:** avaliar documentalmente conda-forge como primeira alternativa à wheel monolítica, sem selecionar ainda a distribuição. Preservar os seis hashes PyPI comprovados como referência. Exigir, por SO, metadados imutáveis dos pacotes, vínculo à receita e resolução completa das dependências nativas e Python, exclusão de saídas dev/PostgreSQL desnecessárias, avisos e auditoria de segurança. Uma alternativa com versões corrigidas demonstradas é preferível a substituir bibliotecas dentro de uma wheel existente. Se não houver evidência suficiente, manter RDKit adiado. Estado da alternativa: BLOCKED_EVIDENCE, não PASS.

### Metadados dos núcleos nativos — 2026-12-17

Revisão técnica por agente — não independente. Consolidam-se os dados registados na [issue #7](https://github.com/croquete1/BioLab-Workbench/issues/7#issuecomment-7790978191). O [espelho público prefix.dev](https://prefix.dev/channels/conda-forge/packages/librdkit), com sincronização indicada a 2026-12-17 00:02 UTC, apresenta os dois núcleos exatos exigidos pelos bindings cp315. É uma fonte secundária de metadados de canal, não uma atestação de build. A associação indicada a 0d4f686 não tem verificação criptográfica.

| SO | Núcleo nativo (2026.09.3) | Tamanho aproximado reportado | Pinagem weak run export mostrada |
|---|---|---:|---|
| Linux x64 | h61648e3_0 | 10,42 MB | h9b810ca_0 — divergente |
| Windows x64 | h1f2d52e_0 | 12,59 MB | h1f2d52e_0 — coincidente |

A licença declarada é BSD-3-Clause, sem prova dos avisos internos. Ambos declaram Cairo >=1.18.6,<2.0a0, libboost >=1.90.0,<1.91.0a0, libexpat >=2.11.0,<3.0a0, libfreetype/libfreetype6 >=2.14.3. As dependências específicas incluem eigen-abi >=5.0.1.80,<5.0.1.81.0a0 e libgcc/libstdcxx >=15 e __glibc >=2.17,<3.0.a0 em Linux; eigen-abi >=5.0.1.100,<5.0.1.101.0a0 e ucrt, vc, vc14_runtime em Windows. São restrições, não versões resolvidas nem comprovação de ligação.

**Reconciliação independente das fontes de metadados:** a [receita fixada](https://github.com/conda-forge/rdkit-feedstock/blob/0d4f686ae075bc05edf39602b3217340ebaf0a9e/recipe/meta.yaml), blob a40cf79ec219683faaa2ac3a5c74d950e7d293ac, declara pinagem exata do subpacote librdkit no run export e no binding. As fichas primárias dos bindings Linux [cp311](https://anaconda.org/conda-forge/rdkit/files/modal/info/6b090b38d006260c7b320756), [cp312](https://anaconda.org/conda-forge/rdkit/files/modal/info/6b0909743d65fb81d86d1256), [cp313](https://anaconda.org/conda-forge/rdkit/files/modal/info/6b090955dd70c8b36744b234), [cp314](https://anaconda.org/conda-forge/rdkit/files/modal/info/6b0909dcf6209beae644b23a) e [cp315](https://anaconda.org/conda-forge/rdkit/files/modal/info/6b0909b1263dbb5bc444b22b) referem h61648e3_0; a ficha adicional [Windows cp312](https://anaconda.org/conda-forge/rdkit/files/modal/info/6b0917c25b6314e65cda9ee0) refere h1f2d52e_0, tal como cp313 e cp315 já documentados. A fotografia de prefix.dev indicava Linux h9b810ca_0. A verificação direta subsequente do arquivo Linux confirmou que esse valor está no `run_exports` publicado, embora divirja da receita, do build e dos bindings. A mesma divergência foi reportada no espelho para 2026.09.2, mas não permite identificar a causa da inconsistência atual.

Na consulta de 2026-12-19, os endpoints primários de release forneceram SHA-256 declarado para os quatro artefactos; os bytes dos dois arquivos nativos foram recalculados e coincidiram com a API. A leitura interna confirma o `run_exports` divergente Linux e o coincidente Windows, como detalhado a seguir. As restrições Expat não provam ausência de cópias incorporadas nem resolvem libpng. Mantêm-se por provar a composição binária, o fecho transitivo, avisos e licenças dos artefactos e a causa da divergência Linux. A seleção continua BLOCKED_EVIDENCE. R1 não passa de proposta documental; R2/R3 mantêm-se inalteradas.

### Verificação direta dos arquivos nativos `librdkit` — 2026-12-19

Foram consultados os dois arquivos oficiais do [registo conda-forge librdkit 2026.09.3](https://api.anaconda.org/release/conda-forge/librdkit/2026.09.3), servidos por [conda-forge Linux](https://conda.anaconda.org/conda-forge/linux-64/librdkit-2026.09.3-h61648e3_0.conda) e [conda-forge Windows](https://conda.anaconda.org/conda-forge/win-64/librdkit-2026.09.3-h1f2d52e_0.conda). O tamanho e SHA-256 declarado foram obtidos primeiro pela API; os bytes foram lidos em memória e o SHA-256 recalculado antes de abrir o contentor. Os dois valores coincidiram. Sem extração do payload para disco, instalação, importação, execução ou solver. Foram interpretados apenas `info/index.json`, `info/run_exports.json`, `info/about.json` e `info/paths.json`; `info/licenses/license.txt` foi lido em memória só para registar tamanho e digest, sem comparação com a licença-fonte ou análise jurídica.

| SO x64 | Tamanho (bytes) | Build em `info/index.json` | SHA-256 declarado e recalculado | `weak` em `info/run_exports.json` | Resultado |
|---|---:|---|---|---|---|
| Linux | 10 930 008 | `h61648e3_0` | `edd93f470fcdcb947fa0ed0a6b5290619cf40abe432804dfafcc90ac406641ea` | `librdkit 2026.09.3 h9b810ca_0` | Diverge do build do próprio arquivo e da pinagem do binding. |
| Windows | 13 206 263 | `h1f2d52e_0` | `0181a801ebe152f3c42af25c6fcaa62107f5ace82195788df3a75d22f272b256` | `librdkit 2026.09.3 h1f2d52e_0` | Coincide com o build do arquivo e com a pinagem do binding. |

O [manifesto fixado](https://github.com/conda-forge/rdkit-feedstock/blob/0d4f686ae075bc05edf39602b3217340ebaf0a9e/recipe/meta.yaml), blob `a40cf79ec219683faaa2ac3a5c74d950e7d293ac`, aplica `pin_subpackage('librdkit', exact=True)` ao `run_exports` e o binding fixa `librdkit` exatamente. O `info/about.json` Linux identifica o feedstock `0d4f686ae075bc05edf39602b3217340ebaf0a9e` e o fluxo `github_45938475795`; são metadados internos, não uma atestação assinada do conteúdo. O [run oficial](https://github.com/conda-forge/rdkit-feedstock/actions/runs/45938475795), HEAD `0d4f686ae075bc05edf39602b3217340ebaf0a9e`, terminou com sucesso. No [job Linux x64 CPython 3.15](https://github.com/conda-forge/rdkit-feedstock/actions/runs/45938475795/job/140307052651), o log imprime a receita renderizada com `run_exports` e host do binding em `h9b810ca_0`; mais tarde regista `BUILD START` e `Packaging librdkit-2026.09.3-h61648e3_0.conda`. O arquivo verificado contém o mesmo `run_exports` renderizado, mas o seu `info/index.json` identifica `h61648e3_0`. Isto confirma que a diferença não surgiu apenas no espelho secundário nem na API de publicação. O ponto exato da divergência está entre a pinagem renderizada e a identidade do pacote final; o log não explica a causa. O sucesso do workflow não valida esta coerência, e não foi executado um solver. Isto permanece um finding e impede selecionar a distribuição.

O `info/paths.json` Linux lista 296 caminhos do payload, incluindo 39 sob `share/RDKit/Data/`: fontes de funcionalidades, fontes tipográficas, exemplos de estruturas/dados e fixtures. O pacote inclui `info/licenses/license.txt` (1 580 bytes; SHA-256 `daeb8d194502cbcf34c05c39541a0d02be65bc9bada5b891c1974cd24e9fca30`); `info/index.json` declara BSD-3-Clause. A presença dessa licença principal não resolve os direitos dos recursos incorporados, nem o texto foi comparado com a licença-fonte. O `info/about.json` regista libpng 1.6.59, libexpat 2.11.0 e FreeType 2.14.3 no ambiente de build; isto não prova ligação dinâmica/estática nem ausência de cópias renomeadas. A lista de caminhos não é análise de dependências binárias. Não foi feita inspeção ELF/PE nem do payload. A composição, os direitos dos recursos e os findings libpng/Expat continuam abertos.

### Diagnóstico de vínculos DSO no run oficial — Linux x64 CPython 3.15

Leitura dirigida do log do [run oficial conda-forge 45938475795](https://github.com/conda-forge/rdkit-feedstock/actions/runs/45938475795), job [Linux x64 CPython 3.15, 140307052651](https://github.com/conda-forge/rdkit-feedstock/actions/runs/45938475795/job/140307052651), identificado também no `info/about.json` do arquivo. O log contém 825 anotações `Needed DSO`, agrupadas pelo nome de output do build:

Os identificadores reproduzem o campo `found in`; salvo indicação, o prefixo de canal é `conda-forge/linux-64::`. `sysroot_linux-64` vem do `CDT/compiler package conda-forge/noarch`; `librdkit` é identificado como `local/linux-64` no próprio run.

| Output no log | Anotações | Provedores DSO nomeados pelo log (versão e build) |
|---|---:|---|
| `librdkit` | 320 | `cairo==1.18.6=h3c89d7e_0`; `libboost==1.90.0=h1101c1b_3`; `libexpat==2.11.0=hd2095e1_0`; `libfreetype6==2.14.3=h5e6c136_2`; `libgcc==16.2.0=ha9f2e26_7`; `libstdcxx==16.2.0=h934c35e_7`; `sysroot_linux-64==2.17=h0157908_18` |
| `rdkit` | 482 | `local/linux-64::librdkit==2026.09.3=h61648e3_0`; `libboost-python==1.90.0=py315h13da942_3`; `libboost==1.90.0=h1101c1b_3`; `cairo==1.18.6=h3c89d7e_0`; `libgcc==16.2.0=ha9f2e26_7`; `libstdcxx==16.2.0=h934c35e_7`; `sysroot_linux-64==2.17=h0157908_18` |
| `rdkit-postgresql` | 23 | `local/linux-64::librdkit==2026.09.3=h61648e3_0`; `libboost==1.90.0=h1101c1b_3`; `libgcc==16.2.0=ha9f2e26_7`; `libstdcxx==16.2.0=h934c35e_7`; `sysroot_linux-64==2.17=h0157908_18` |

Em particular, o log associa `lib/libRDKitChemDraw.so.1.2026.09.3` e `lib/libRDKitRDChemDrawLib.so.1.2026.09.3` a `lib/libexpat.so.1` do build `libexpat` 2.11.0 (`hd2095e1_0`). Esta é observação do diagnóstico de build; não é inspeção independente do arquivo publicado nem fecho transitivo. Não identifica ligações estáticas, não percorre recursivamente os provedores, não cobre Windows e não confere avisos/licenças. `libpng` não aparece nestas anotações; isso não prova ausência de cópia ou ligação direta/indireta fora da cobertura do diagnóstico. A associação dos outputs do log aos dois arquivos nativos verificados continua sem hash de build correspondente. O finding de composição binária e os findings de segurança permanecem abertos; não concluir segurança, compatibilidade, solução do `run_exports` ou seleção de distribuição.

### Mol*: versão mais recente da branch v5 não resolve todos os findings

O registo npm consultado [molstar](https://www.npmjs.com/package/molstar) identifica 5.13.1; não se confirmou publicação de 5.14.0 (página da versão inacessível). A [branch v5](https://github.com/molstar/molstar/tree/1c8f9006168ce7a4d0e4fa590a4d413ec13eead7), fixada nesta ronda, declara 5.14.0 no [package.json](https://github.com/molstar/molstar/blob/1c8f9006168ce7a4d0e4fa590a4d413ec13eead7/package.json), blob aaeab953f40b4b7d42a48a2b1f86d70cf89a2ba3. O [package-lock.json](https://github.com/molstar/molstar/blob/1c8f9006168ce7a4d0e4fa590a4d413ec13eead7/package-lock.json), blob 251df40273d6e809f6d479ff27769e1baf5b25f7, foi comparado programaticamente com o lock 5.13.1 usando os mesmos quatro registos de avisos e o mesmo algoritmo descrito na secção 2.

| Medida no lock | 5.13.1 release | 5.14.0 branch v5 |
|---|---:|---:|
| Entradas não raiz | 825 | 835 |
| Correspondências entrada/aviso | 7 | 11 |
| Caminhos únicos abrangidos | 5 | 6 |
| Caminhos abrangidos marcados não-dev | 1 | 0 |

No lock 5.14.0, as entradas de raiz glob 15.0.3, minimatch 11.0.12 e qs 6.17.2 estão fora dos intervalos dos quatro avisos selecionados. Mas permanecem as seguintes cópias:

| Caminho (prefixo node_modules/) | Versão | Avisos selecionados aplicáveis |
|---|---|---|
| @jest/reporters/node_modules/minimatch | 10.2.6 | GHSA-g3hv-75wg-m249, GHSA-c859-jr93-m5j4 |
| jest-config/node_modules/minimatch | 10.2.6 | mesmos dois |
| jest-runtime/node_modules/minimatch | 10.2.6 | mesmos dois |
| test-exclude/node_modules/minimatch | 10.2.6 | mesmos dois |
| test-exclude/node_modules/glob/node_modules/minimatch | 9.0.9 | mesmos dois |
| test-exclude/node_modules/glob | 10.5.0 | GHSA-3g3m-2fjr-6pw4 |

Os seis caminhos estão marcados dev; zero correspondências não-dev nestes quatro avisos **não** significa runtime seguro nem prova que os componentes não entram no viewer. A contagem maior não mede gravidade ou explorabilidade. A branch master de desenvolvimento no SHA `e6918d9ee9a7e165e648e7936cc1973113677c5a` usa pnpm-lock.yaml e reorganiza o workspace; não foi aplicada a esta estrutura uma comparação npm inválida. A migração v6 seria outra avaliação, não uma correção direta de 5.x.

**Proposta R2 revista:** manter viewer offline como âmbito documental, rejeitar a promoção automática do snapshot 5.14.0 como alternativa corrigida. Exigir revisão da árvore completa do candidato seguinte, incluindo as cópias aninhadas; atualizar ou substituir os consumidores afetados de forma compatível, sem overrides cegos, e verificar a composição do viewer e recursos reais. Para estes quatro avisos, a aceitação documental requer zero correspondências não resolvidas ou evidência de não aplicabilidade específica, além de auditoria integral posterior. Estado: BLOCKED_FINDINGS. Nenhum npm foi instalado, lock alterado ou bundle compilado.

### OpenMM: manter estabilidade e separar compatibilidade do runtime BioLab

O [registo OpenMM do PyPI](https://pypi.org/project/OpenMM/8.6.1/) e o JSON atual do projeto, consultados em 2026-12-19, identificam 8.6.1 como versão corrente; a matriz x64 tem wheels CPython 3.14, mas não publica wheel cp315:

| Plataforma | Ficheiro | SHA-256 publicado |
|---|---|---|
| Windows | openmm-8.6.1-cp314-cp314-win_amd64.whl (13 166 129 bytes) | `291e40e9977e4c02c116d91d6dae586a8668135f3dece50a682c47b129b2cc8c` |
| Linux | openmm-8.6.1-cp314-cp314-manylinux_2_34_x86_64.whl (14 413 401 bytes) | `85fa5b75a16f57b3a6d98341653071f0fce1ae7b0864d99e4b0b6daf36aa1ae2` |

Em Windows com Python 3.14.4, `urllib.request` obteve os dois ficheiros dos URLs publicados pelo endpoint JSON da release; `hashlib` recalculou tamanhos e SHA-256 e `zipfile` enumerou os membros em memória. Em 2026-12-19, o tamanho e SHA-256 recalculados coincidiram com `size` e `digests.sha256` do PyPI. Os valores anteriormente registados nesta tabela estavam errados para estes nomes de ficheiro e foram corrigidos: `b32f55a3f2c3285208c3b360b7fd3dd5dbb23a6c7fc8688bc6d6e250e1a60999` pertence ao wheel macOS universal2 cp314; `cbf75e64bc1350857c07c67bad71264fb270a15ed8ee7fa59ba0bd106af32589` pertence ao wheel Linux aarch64 cp312. Não se escreveram os arquivos em disco, nenhum membro foi extraído para disco, instalado, importado ou executado; não houve resolução de dependências nem smoke test. Esta correspondência confirma os bytes face ao digest publicado pelo mesmo registo, mas não os liga a uma execução de build nem constitui atestação independente de proveniência. A página PyPI classifica ambos os wheels x64 como “Without provenance”.

A inspeção estática em memória do contentor ZIP registou 571 membros no wheel Linux e 566 no Windows; cada wheel contém 16 ficheiros nativos `.so`/`.pyd`/`.dll` e 103 membros sob `openmm/app/data/`, incluindo estruturas PDB e parâmetros XML. O cabeçalho `METADATA` declara `License: Python Software Foundation License (BSD-like)`, uma dependência base `numpy` e extras para pacotes CUDA/HIP; não existe membro com caminho `LICENSE` ou `NOTICE` em nenhum dos dois arquivos. O tag 8.6.1 resolve para o commit `b399af4725573963b46d6c1083fdcf7a37615857`; o [`setup.py` nesse commit](https://github.com/openmm/openmm/blob/b399af4725573963b46d6c1083fdcf7a37615857/wrappers/python/setup.py) define o mesmo campo de licença. A [documentação de licenças nesse commit](https://github.com/openmm/openmm/blob/b399af4725573963b46d6c1083fdcf7a37615857/docs-source/usersguide/library/01_introduction.rst) distribui a API pública, API baixa, plataformas Reference e CPU e camada de aplicação sob MIT, e CUDA, HIP e OpenCL sob LGPL; a [documentação de instalação](https://github.com/openmm/openmm/blob/b399af4725573963b46d6c1083fdcf7a37615857/docs-source/usersguide/application/01_getting_started.rst) indica que o pacote pip base inclui Reference, CPU e OpenCL. Portanto o campo único do wheel não demonstra os direitos de cada componente incorporado e o arquivo observado não transporta os avisos por componente. A enumeração não analisou dependências binárias, conteúdo/direitos de cada recurso ou origem exata do build; esses pontos permanecem BLOCKED_EVIDENCE. Nenhum conteúdo foi extraído para disco ou executado.

A pré-release [8.7.0b0](https://pypi.org/project/OpenMM/8.7.0b0/), publicada em 2026-11-18 segundo o registo, disponibiliza wheels cp315 x64 nos dois SO, mas não é release estável. O feedstock conda-forge OpenMM também anuncia build 8.7 beta no commit `586ddc807a943cc5fbabefa9320d7956b42e55fd`. A [listagem de ficheiros OpenMM](https://anaconda.org/channels/conda-forge/packages/openmm/files) coloca os builds cp315 beta na label openmm_rc, enquanto a [página estável do canal](https://anaconda.org/channels/conda-forge/packages/openmm) identifica 8.6.1. As fichas [Windows cp315](https://anaconda.org/conda-forge/openmm/files/modal/info/6afdf40d8652d5c410237ffd) e [Linux cp315](https://anaconda.org/conda-forge/openmm/files/modal/info/6afdf32b093ec3558f718941) declaram dependências CUDA e OpenCL; a segunda também declara rocm-core. Não são uma alternativa estável comprovada para 3.15 nem uma distribuição exclusiva CPU. A documentação oficial [OpenMM 8.6 — instalação](https://docs.openmm.org/latest/userguide/application/01_getting_started.html) esclarece que o pacote pip base inclui Reference, CPU e OpenCL; escolher apenas CPU numa futura avaliação não transforma a distribuição num pacote exclusivamente MIT. Não selecionar beta ou mudar canal.

**Proposta R3 revista:** não alterar o Python 3.15 do BioLab por causa de uma dependência científica externa. Manter OpenMM adiado no ambiente 3.15 enquanto não houver alternativa estável comprovada. Comparar documentalmente uma futura avaliação em ambiente externo separado CPython 3.14 com aguardar uma release estável cp315. Em ambos os casos permanecem os gates de isolamento, proveniência, direitos de recursos e segurança. Não instalar um runtime adicional nem usar a beta para contornar os gates. A disponibilidade 3.14 não prova adequação a CPU ou ao hardware do proprietário. Estado: BLOCKED_EVIDENCE e BLOCKED_APPROVAL.

### Aceitação das alternativas num único lote futuro

| Candidato | Requisito material que falta | Evidência necessária antes da seleção |
|---|---|---|
| RDKit conda-forge | Grafo efetivo e composição dos artefactos | A API declara os SHA-256 dos quatro artefactos cp315 x64; os dois arquivos nativos foram recalculados e confirmados. O `run_exports` Linux publicado diverge da receita e do binding; falta explicar/corrigir a inconsistência, resolver o fecho transitivo, confirmar licenças/avisos efetivos e inspecionar bibliotecas incorporadas; findings libpng/Expat mantêm-se |
| Mol* viewer | Cópias vulneráveis e composição | Lock fixado revisto, resolução dos quatro avisos e auditoria integral; mapa do bundle e recursos com direitos demonstrados |
| OpenMM | Distribuição estável compatível e comprovada | CPython 3.14 x64 confirmado; hashes dos bytes conferidos com PyPI, sem proveniência publicada; não há wheel cp315 estável. Faltam proveniência de build, grafo binário, avisos/licenças por componente, direitos dos 103 recursos por wheel e ambiente externo aprovado |

Estas propostas substituem as recomendações de distribuição R1–R3 apenas para decisão documental do proprietário; não alteram a escolha já documentada da arquitetura, a política de segurança ou o caminho crítico. Não há evidência suficiente nesta ronda para declarar qualquer alternativa pronta a integrar. Se não existir alternativa demonstrada, adiar o componente é uma decisão tecnicamente válida, não fechar um critério em falta.

## 5. Critérios residuais e sequência de decisão

| Prioridade | Lacuna residual | Evidência de aceitação exigida | Estado |
|---|---|---|---|
| P0 RDKit | Associação documental das seis wheels ao build histórico | SHA-256 final coincidente nos logs e no PyPI, checkout e receita identificados | DOCUMENTARY_MATCH (6/6; não atestação) |
| P0 RDKit | Bibliotecas ligadas, licenças e avisos efetivos | Inventário por artefacto/SO, direitos e revisão de versões, incluindo cadeias Conan/vcpkg distintas | BLOCKED_EVIDENCE |
| P0 RDKit alternativa | Restrições diretas cp315 e identificação do núcleo conda-forge | Bindings e builds nativos identificados na API primária; SHA-256 dos dois arquivos nativos recalculados; o log oficial mostra `h9b810ca_0` renderizado e o build final `h61648e3_0`; causa por explicar, Windows coincide; não constitui grafo transitivo | DOCUMENTARY_INVENTORY + BLOCKED_FINDINGS |
| P0 RDKit alternativa | Seleção da distribuição corrigida | Verificação independente dos artefactos, composição e fecho transitivo, avisos e licenças sem findings não resolvidos, incluindo libpng e código estaticamente ligado | BLOCKED_EVIDENCE |
| P0 Mol* | Resolução declarada no lock da release e omissões de licença | 825 entradas examinadas, 823 com licença declarada, 2 omissões documentadas por fontes MIT das versões exatas | DOCUMENTARY_INVENTORY |
| P0 Mol* | Quatro avisos selecionados contra a resolução do lock | Sete correspondências em cinco caminhos, incluindo cópias aninhadas; árvore corrigida ou não aplicabilidade por componente | BLOCKED_FINDINGS |
| P0 Mol* | Bundle ↔ resolução exata e recursos | Manifesto das entradas realmente distribuídas, versões/avisos e proveniência de recursos; decisão bundle/build | BLOCKED_EVIDENCE |
| P0 OpenMM | Empacotador e matriz de distribuição | Tag 8.6.1 e `setup.py` consultados; PyPI publica CPython 3.14 x64 e não CPython 3.15; ambos os artefactos x64 são apresentados sem proveniência | DOCUMENTARY_INVENTORY |
| P0 OpenMM | Hashes e composição dos artefactos | SHA-256 e tamanho dos bytes recalculados em memória e coincidentes com o JSON PyPI. Cada wheel tem 16 ficheiros nativos e 103 caminhos `app/data`; `METADATA` tem um único campo PSF e os arquivos não contêm caminhos LICENSE/NOTICE. Build, dependências binárias, direitos dos componentes e recursos permanecem por provar | HASH_MATCHED_TO_PYPI + BLOCKED_EVIDENCE |
| P0 RDKit | Triagem de segurança de libpng/Expat nos grafos de build | Versões abrangidas por avisos identificados; provar ligação, patches e alternativa corrigida | BLOCKED_FINDINGS |
| P0 F01.1 | Segurança integral de dependências concretas | Revisão das dependências diretas/transitivas e incorporadas com versões reais, fontes e riscos; triagens parciais acima não constituem auditoria integral | NOT_RUN (integral) |
| P0 F01.2/F02.3 | Isolamento, aprovação humana e prova autorizada | Revisão independente e provas exigidas no ROADMAP/AGENTS | BLOCKED_APPROVAL |
| P0 F01.3 | Transporte real do contrato | Provas autorizadas de processo, limites, erros e recuperação; opção B já decidida documentalmente | BLOCKED_APPROVAL |

Não são novos critérios do roadmap. Os estados distinguem ausência de prova de decisão negativa e de falha executada. Sem garantia de que os três candidatos venham a ser selecionados. Os oito candidatos restantes mantêm as decisões documentais da #111, sem alteração de prioridade ou exclusão definitiva de fases.

### Decisões do proprietário registadas no issue #7 (regime F01 assistido)

No comentário [7873764266](https://github.com/croquete1/BioLab-Workbench/issues/7#issuecomment-7873764266), o proprietário aprovou explicitamente, para o dossier revisto no SHA `cc6abc0e11f8d80cd6ec78fe359d5b10a47b3ff0`:

- **R1 — RDKit:** priorizar a comparação documental da distribuição conda-forge, mantendo a seleção bloqueada pelas lacunas de evidência.
- **R2 — Mol*:** manter o âmbito de viewer offline e exigir resolução dos findings antes de promover 5.14.0.
- **R3 — OpenMM:** usar 8.6.1 como referência e comparar documentalmente avaliação externa em CPython 3.14 com aguardar uma release estável compatível com CPython 3.15.

Estas aprovações definem apenas prioridades documentais e o âmbito proposto. Não selecionam distribuições nem autorizam download, instalação, importação, resolução de pacotes, build, execução, uso de dados/pesos ou integração. O dossier recebeu depois a correção dos hashes OpenMM acima; a revisão e qualquer autorização de integração continuam vinculadas ao SHA efetivamente apresentado para aprovação. As lacunas de composição, direitos, dependências e segurança mantêm-se. A F01.1, F01.2 e F01.3 continuam abertas; a checklist mantém 3/47 critérios e 1/14 fases. Inventários documentais e correspondências de hashes não fecham critérios por si só.
