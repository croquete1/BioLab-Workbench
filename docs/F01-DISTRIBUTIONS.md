# F01.1 — Proveniência, composição e decisão sobre as distribuições prioritárias

**Revisão técnica por agente — não independente.** Atualização documental RDKit, Mol* e OpenMM em 2026-12-19; base BioLab `d55a5177e1dc614535e9bce6ff1efd18cfbe661f`, sobre a base de integração `cc6abc0e11f8d80cd6ec78fe359d5b10a47b3ff0`. Dossier central [#7](https://github.com/croquete1/BioLab-Workbench/issues/7), decisão documental anterior [#111](https://github.com/croquete1/BioLab-Workbench/pull/111). Esta análise complementa [UPSTREAMS.md](UPSTREAMS.md) sem substituir [F01-REVIEW.md](F01-REVIEW.md). As wheels PyPI cp314 e os ficheiros-fonte `openmm/app/data/` da auditoria anterior foram mantidos apenas em memória. Nesta atualização, quatro arquivos `.conda` RDKit cp315, quatro OpenMM cp315 e o tarball oficial Mol* 5.14.0 foram obtidos e analisados exclusivamente em memória; não foram gravados em ficheiro, extraídos para disco, instalados, importados ou executados. Foram consultados os logs públicos dos builds conda-forge, metadados NPM/Anaconda, os locks Mol* fixados e a API OSV; não foi executado solver, build ou código de upstream. As constatações distinguem declarações, hashes recalculados, inspeção estática e logs upstream. Esta recolha documental não autoriza instalações, importações ou execuções futuras.

## Resultado de engenharia

A identidade de um release e a licença de raiz não provam, por si sós, a cadeia de build nem os direitos de todo o conteúdo redistribuído. As três distribuições continuam **não aprovadas** para integração, execução e redistribuição. A ligação entre build e publicação dos quatro arquivos OpenMM cp315 ficou documentalmente confirmada por correspondência de SHA-256 entre logs oficiais, API conda-forge e bytes recalculados em memória (4/4; sem atestação assinada). A inspeção estática confirma os payloads nativos e os 97 recursos de aplicação nos quatro arquivos, mas não fecha a dependência transitiva, a adequação a hardware, os avisos por componente ou os direitos dos recursos. No candidato RDKit conda-forge, os hashes dos dois bindings correspondem aos logs, enquanto os dois `librdkit` publicados divergem dos hashes impressos pelo build; a causa permanece sem prova. Para Mol* 5.14.0, o tarball confere com os digests NPM e o manifesto/licença correspondem ao `gitHead`; source maps mostram parte da composição do viewer e não incluem os nomes `glob`/`minimatch`. A relação exata lock→bundle, a exposição na cadeia de build, os direitos dos recursos, a proveniência assinada e o comportamento offline continuam por provar. A F01.1 permanece aberta.

| Candidato fixado | Evidência nova | Lacuna que altera a decisão |
|---|---|---|
| RDKit 2026.9.3 | Seis wheels PyPI têm hashes coincidentes com os logs de build; no conda-forge cp315, os dois bindings coincidem com os logs e os dois `librdkit` não | Discrepância CI→publicação nos arquivos `librdkit` sem causa conhecida; faltam composição, avisos e direitos efetivos; a receita PyPI modifica código e as dependências não estão totalmente fixadas |
| Mol* 5.14.0 | Tarball NPM verificado por SHA-1/SHA-512; `package.json` e `LICENSE` byte-exatos ao `gitHead`; viewer prebuilt e source maps estáticos inventariados. Auditoria OSV da lock v3: 835 entradas, 8 correspondências par/aviso em 9 caminhos (18 pares caminho/aviso), todos `dev`; zero em 104 pares não-dev | Tarball não inclui lock nem manifesto/attestation de build; source maps não provam o grafo exato nem excluem exposição de build. Direitos dos recursos, divulgação de fontes e operação offline continuam por avaliar |
| OpenMM 8.6.1 | Wheels PyPI cp314 conferidas; quatro arquivos conda-forge cp315 com hash API/log/recalculado coincidente, origem ligada ao run oficial e os três textos de licença incluídos idênticos à origem fixada | Não há wheel PyPI estável cp315; a ligação documental conda não é atestação assinada. Fecho transitivo, compatibilidade efetiva com hardware e direitos dos recursos científicos continuam por provar |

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

**Proposta R1 revista (não aprovada):** priorizar a comparação documental entre as wheels PyPI RDKit já fixadas e os pacotes conda-forge `2026.09.3` para CPython 3.15. Os metadados publicados identificam os bindings e pins exatos do núcleo; a divergência `run_exports` é um finding de build downstream, não uma falha de instalação demonstrada. A comparação não pode recomendar o pacote nativo enquanto os hashes `librdkit` publicados divergirem dos hashes do build e a causa permanecer sem prova. Além disso, deve resolver composição binária e fecho transitivo por SO, avisos aplicáveis, licenças e direitos antes de qualquer seleção. Não adotar nenhuma distribuição nem declarar instalação reproduzível. Esta prioridade não autoriza solver, download, instalação ou execução.

## 2. Mol*: delimitar a distribuição ao viewer

A análise abaixo preserva a fotografia histórica Mol* 5.13.1 no commit `a4e9cc79415213263090ee47bf380d2a33e0118e`; deixou de representar a versão `latest`. Em 2026-12-19, o registo NPM indicava 5.14.0 como `latest`, publicada em 2026-12-12 e ligada ao commit `1c8f9006168ce7a4d0e4fa590a4d413ec13eead7`. A análise atual dessa versão encontra-se na secção 4. Foram lidos para a fotografia 5.13.1:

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

### Auditoria histórica do lock da release 5.13.1

A leitura programática do JSON lock v3 no blob fixado acima percorreu as 825 entradas não raiz. Todas têm campos de resolução e integridade declarados, com URL de resolução no domínio registry.npmjs.org. A distribuição dos campos de licença é: MIT 725; ISC 43; Apache-2.0 23; BSD-3-Clause 12; BlueOak-1.0.0 8; BSD-2-Clause 6; duas sem campo license; seis outras expressões individuais (Apache-2.0 AND BSD-3-Clause, Python-2.0, CC-BY-4.0, WTFPL OR MIT, 0BSD, MIT OR CC0-1.0). Total reconciliado: 825. As duas entradas sem licença declarada são `node_modules/glob2base` 0.0.12 e `node_modules/union` 0.5.0, ambas marcadas dev; ausência no lock não significa ausência de licença upstream nem comprova que não entram no bundle. Há 619 entradas marcadas dev e 87 marcadas optional (grupos não necessariamente disjuntos). Não se verificaram bytes dos tarballs nem assinaturas: campos de integridade e URLs são declarações do lock. Os identificadores de dependências devem ser reconciliados com o bundle efetivo antes de preparar avisos de redistribuição. A tentativa de recuperar o tarball npm nesta ronda foi bloqueada pelo acesso disponível, pelo que a análise anterior do source map não foi repetida.

### Resolução das duas omissões de licença do lock

| Entrada em falta | Fonte primária da versão exata | Blob do texto | Resultado |
|---|---|---|---|
| glob2base 0.0.12 | [LICENSE em d3fadacea](https://github.com/yocontra/glob2base/blob/d3fadacea415f4676fd431c90cd2205a2f1e6b26/LICENSE), tag v0.0.12; package.json confirma versão e campo histórico licenses | 7cbe012c64573df69f4f24c943a6e9d79b175802 | MIT; dependência direta de cpx2 9.0.0 (dev) |
| union 0.5.0 | [LICENSE em b69c2c0e](https://github.com/flatiron/union/blob/b69c2c0eb95d48b49e72182e53c1788efa195cc0/LICENSE), tag 0.5.0; package.json confirma versão | b7e5560d77ff8111df561af239c451f89d2bc371 | MIT; dependência direta de http-server 14.1.1 (dev) |

Resultado: os dois campos omitidos têm agora evidência primária de licença no código-fonte das versões fixadas. Assim, 825/825 entradas têm uma declaração no lock ou referência documental de licença para a omissão; 823 são apenas declarações do lock, não licenças de tarballs individualmente verificadas. Não substituir o lock upstream nem afirmar que o conteúdo do bundle está auditado. Se os componentes forem efetivamente distribuídos, verificar os avisos dos tarballs exatos e preservar os copyrights aplicáveis.

### Triagem histórica de quatro avisos na resolução npm 5.13.1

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

**Limite desta fotografia histórica:** foram avaliados quatro avisos contra as 825 entradas de 5.13.1, não todos os avisos. A auditoria mais abrangente da lock 5.14.0 está na secção 4 e também não prova a composição do bundle. Estes resultados de 5.13.1 não devem ser usados para decidir sobre a release atual.

### Escolha técnica proposta

| Alternativa | Vantagem | Limitação |
|---|---|---|
| Consumir o bundle publicado, com avisos próprios completos | Menor custo de manutenção e preservação do artefacto original | Precisa de provar a relação com o lock, componentes, licenças e recursos efetivamente distribuídos; o inventário anterior não é suficiente |
| Build local do viewer a partir do commit estável | Permite produzir inventário de entradas efetivamente ligadas e delimitar os recursos a distribuir | Exige aprovação específica, ambiente isolado e resolução de dependências verificadas; timestamp variável impede prometer reprodução byte a byte sem controlar essa fonte de variação; a fonte continua externa |

**Recomendação histórica de 5.13.1 — substituída:** os sete pares/aviso aqui descritos não são a triagem atual. A proposta vigente para Mol* está na secção 4 e usa a release publicada 5.14.0 e a consulta OSV de 2026-12-19.

## 3. OpenMM: proveniência parcial, dependências diretas e direitos dos recursos

**Revisão técnica por agente — não independente; 2026-12-19.** A referência de origem é OpenMM 8.6.1, commit `b399af4725573963b46d6c1083fdcf7a37615857`. O [registo PyPI 8.6.1](https://pypi.org/project/OpenMM/8.6.1/) disponibiliza wheels Windows e Linux x64 para CPython 3.14, sem wheel estável cp315:

| Plataforma | Ficheiro | Tamanho | SHA-256 recalculado e publicado |
|---|---|---:|---|
| Windows x64 | `openmm-8.6.1-cp314-cp314-win_amd64.whl` | 13 166 129 bytes | `291e40e9977e4c02c116d91d6dae586a8668135f3dece50a682c47b129b2cc8c` |
| Linux x64 | `openmm-8.6.1-cp314-cp314-manylinux_2_34_x86_64.whl` | 14 413 401 bytes | `85fa5b75a16f57b3a6d98341653071f0fce1ae7b0864d99e4b0b6daf36aa1ae2` |

Em Windows com Python 3.14.4, os bytes foram obtidos pelos URLs do JSON oficial PyPI e o tamanho e SHA-256 recalculados coincidiram com os valores da API. Os valores anteriormente associados às duas plataformas estavam errados: `b32f55a3f2c3285208c3b360b7fd3dd5dbb23a6c7fc8688bc6d6e250e1a60999` é do wheel macOS universal2 cp314; `cbf75e64bc1350857c07c67bad71264fb270a15ed8ee7fa59ba0bd106af32589` é do wheel Linux aarch64 cp312. A correspondência verifica os bytes contra o digest publicado pelo mesmo registo; não autentica o publicador nem liga o ficheiro a um run de build.

### Origem do build: receita e run conhecidos, ligação ao artefacto em falta

O repositório separado [openmm/openmm-build-wheels](https://github.com/openmm/openmm-build-wheels) contém o workflow [BuildWheels.yml fixado no commit `944f549a9329f57526319ed33977ccb1038c7546`](https://github.com/openmm/openmm-build-wheels/blob/944f549a9329f57526319ed33977ccb1038c7546/.github/workflows/BuildWheels.yml), blob `178256f67ee85a7f29223a84d5766b7bcf408934`. A receita define `GIT_REVISION: b399af4`, correspondente ao prefixo do commit 8.6.1, aplica patches do empacotador e constrói as wheels. O [run push 34641875867](https://github.com/openmm/openmm-build-wheels/actions/runs/34641875867), de 2026-09-11, terminou com sucesso; passaram o job Linux CPython 3.14 x86 (103403354386) e os dois jobs Windows CPython 3.14 x86 (103403354410 e 103403354493). O workflow configura retenção de artefactos por 10 dias. A API já não lista artefactos para esse run e o log consultado do job Windows 103403354410 responde HTTP 410. O [README do empacotador no mesmo commit](https://github.com/openmm/openmm-build-wheels/blob/944f549a9329f57526319ed33977ccb1038c7546/README.md) descreve a transferência manual dos artefactos e a publicação posterior com Twine.

O registo PyPI classifica os dois wheels x64 como “Without provenance”. A combinação do commit de origem, workflow, run bem-sucedido e instrução de publicação documenta uma cadeia plausível até ao PyPI, mas a API não lista artefactos e o log consultado expirou; não existe atestação que ligue os SHA-256 recalculados ao run. Estado: `BUILD_TRACE_DOCUMENTED` e `ARTIFACT_TO_BUILD_LINK_BLOCKED`; não inferir erro nem integridade do build a partir da falta de atestação.

### Conteúdo nativo e imports diretos

A leitura estática em memória encontrou 571 membros ZIP (536 ficheiros) no wheel Linux e 566 membros (532 ficheiros) no Windows. Cada wheel tem 16 ficheiros nativos. Os 16 incluem o núcleo OpenMM, extensões Python, plugins CPU, Reference e OpenCL; não incluem plugins CUDA ou HIP. Os extras CUDA/HIP declarados no `METADATA` são dependências opcionais separadas, não prova de que esses plugins estejam dentro destes wheels.

Foram lidas as entradas `DT_NEEDED` ELF e as tabelas normais e delay-load PE dos 32 ficheiros nativos. Não houve erro de parsing nem imports PE delay-load. Os imports OpenMM apontam para bibliotecas que estão dentro do próprio wheel. Fora do wheel, Linux referencia `libOpenCL.so.1`; Windows referencia `OpenCL.dll`, `python314.dll` e o runtime MSVC (`msvcp140.dll`, `vcruntime140.dll` e `vcruntime140_1.dll`), além de DLLs do sistema operativo. O loader/driver OpenCL e os runtimes do sistema não são fornecidos por estes arquivos. Este inventário cobre imports diretos declarados nas tabelas lidas; não resolve recursivamente o fecho do sistema, drivers, bibliotecas ligadas estaticamente ou carregamentos dinâmicos em runtime. Não houve importação nem execução das extensões.

O `METADATA` declara `License: Python Software Foundation License (BSD-like)`, dependência base `numpy` sem pin de versão e extras CUDA/HIP. Os wheels não contêm membro de caminho `LICENSE` ou `NOTICE`. O [`setup.py` na origem fixada](https://github.com/openmm/openmm/blob/b399af4725573963b46d6c1083fdcf7a37615857/wrappers/python/setup.py) tem o mesmo campo de metadados; a [documentação de licenças da origem](https://github.com/openmm/openmm/blob/b399af4725573963b46d6c1083fdcf7a37615857/docs-source/licenses/Licenses.txt) distingue MIT para a API, Reference, CPU e camada de aplicação, LGPL para CUDA/OpenCL, e licenças com avisos próprios para componentes terceiros. O pacote base inclui o plugin OpenCL; o campo PSF único e a ausência dos avisos no wheel não demonstram os direitos/obrigações de cada biblioteca incorporada.

### Recursos de aplicação: origem confirmada, direitos por recurso ainda em falta

Cada wheel contém 97 ficheiros regulares em `openmm/app/data/`: 84 XML e 13 PDB. Os 97 caminhos e conteúdos Linux coincidem byte a byte com blobs da árvore OpenMM no commit `b399af4725573963b46d6c1083fdcf7a37615857`. Os 97 ficheiros Windows coincidem com os mesmos ficheiros de origem após normalizar CRLF para LF. Isto confirma a origem do conteúdo; não determina os direitos de redistribuição.

Os XML incluem parâmetros e recursos identificados na [árvore de recursos da origem fixada](https://github.com/openmm/openmm/tree/b399af4725573963b46d6c1083fdcf7a37615857/wrappers/python/openmm/app/data/) como AmberTools, CHARMM36 e CHARMM Drude, além de entradas com referências científicas. A pesquisa dos 97 ficheiros não encontrou declarações explícitas de copyright, licença ou redistribuição. O documento upstream de licenças enumera código e bibliotecas, mas não atribui direitos a cada conjunto de parâmetros ou estrutura PDB. Correspondência com o repositório OpenMM e referência bibliográfica não substituem termos de distribuição dos conjuntos de origem. Exigir prova de direitos para cada conjunto efetivamente selecionado ou excluí-lo do âmbito redistribuído. Estado: `SOURCE_CONTENT_MATCHED`, `RESOURCE_RIGHTS_BLOCKED`.

### Compatibilidade e decisão documental R3 — estado atualizado em 2026-12-19

A release estável PyPI 8.6.1 continua sem wheel CPython 3.15. A [PR #187 do feedstock conda-forge](https://github.com/conda-forge/openmm-feedstock/pull/187) foi integrada no commit `1ad7774bf5f7c11690c1d0c242dde07f2d90db9f`, com a receita de [OpenMM 8.6.1](https://github.com/conda-forge/openmm-feedstock/blob/1ad7774bf5f7c11690c1d0c242dde07f2d90db9f/recipe/meta.yaml) a fixar `git_rev: b399af4`. O [run oficial 43277925604](https://github.com/conda-forge/openmm-feedstock/actions/runs/43277925604) foi executado a partir desse commit e terminou com sucesso. Os quatro jobs cp315 Linux/Windows e CUDA 12.9/13.4 registam `BUILD START`, `TEST START/END` e um `-- SHA256` para o `.conda` produzido. Cada SHA do log coincide com a API de publicação e com o SHA-256 recalculado sobre os bytes obtidos em memória. Os logs também mostram um digest separado do arquivo de artefacto carregado pelo CI; esse digest do contentor de upload não foi confundido com o hash do pacote `.conda`.

| Plataforma / build | Artefacto publicado | Job e hash no log | Tamanho | SHA-256 API = recalculado | Resultado |
|---|---|---|---:|---|---|
| Linux x64 / CUDA 13.4 | `openmm-8.6.1-py315ha2fd1d8_1.conda` | [131391200218](https://github.com/conda-forge/openmm-feedstock/actions/runs/43277925604/job/131391200218) | 14 796 597 | `c72130aad6765fab3a5a8b1a588c08c0aed2750a4ef0c014beb93f8ba871531f` | `BUILD_HASH_MATCHED` |
| Linux x64 / CUDA 12.9 | `openmm-8.6.1-py315h904a111_1.conda` | [131391200088](https://github.com/conda-forge/openmm-feedstock/actions/runs/43277925604/job/131391200088) | 14 015 335 | `31f9ff0ae7a33ab566d123be620ff90382d36f71b927d26af3abf2ffe47e521e` | `BUILD_HASH_MATCHED` |
| Windows x64 / CUDA 13.4 | `openmm-8.6.1-py315hcb6335c_1.conda` | [131391201053](https://github.com/conda-forge/openmm-feedstock/actions/runs/43277925604/job/131391201053) | 12 338 951 | `c13d5be4c5532767542ccc776eb5c469bf9a3e35351b4d22491d1d76f2228e81` | `BUILD_HASH_MATCHED` |
| Windows x64 / CUDA 12.9 | `openmm-8.6.1-py315hcadeba4_1.conda` | [131391200653](https://github.com/conda-forge/openmm-feedstock/actions/runs/43277925604/job/131391200653) | 12 413 031 | `79d2cccdf1c98ea79194594dc0d217d39ef542ad131068ac16f143a8f7401fcd` | `BUILD_HASH_MATCHED` |

Os quatro hashes são iguais nas três fontes (`API == log de build == recálculo local`), sem atestação assinada do fornecedor. Os testes `TEST START/END` são os testes de pacote executados pelo feedstock; não são smoke tests do BioLab nem confirmam compatibilidade com as máquinas-alvo. As quatro entradas declaram `LGPL-3.0-or-later`; também declaram dependências CUDA (`cuda-nvrtc`, `cuda-version`, `libcufft`) além de NumPy/SciPy. Linux declara `rocm-core` e OpenCL loader; Windows declara OpenCL loader e runtimes VC/UCRT. A existência dos builds elimina a lacuna de disponibilidade conda-forge cp315, mas não demonstra um pacote CPU-only, compatibilidade efetiva com hardware ou adequação para redistribuição. A lista `depends` não substitui composição binária nem resolução transitiva. A pré-release PyPI 8.7.0b0 continua beta e não é necessária para explicar a compatibilidade cp315.

### Inspeção estática dos quatro arquivos cp315

Os quatro arquivos foram lidos apenas em memória, sem escrever os bytes no workspace ou extrair membros para disco. O contentor `.conda` foi aberto em memória para ler `info/index.json`, `info/about.json`, `info/paths.json`, ficheiros de licença e nomes/conteúdos selecionados do payload. O SHA-256 foi recalculado antes da análise do contentor. Nenhum módulo OpenMM foi importado ou executado, e nenhum solver foi usado.

| Conteúdo por artefacto | Linux CUDA 12.9/13.4 | Windows CUDA 12.9/13.4 | Limite |
|---|---|---|---|
| Entradas no payload | 690 por arquivo | 669 por arquivo | Inventário de caminhos, não SBOM recursiva |
| Ficheiros nativos | 24 `.so` por arquivo | 20 `.dll`/`.pyd` por arquivo | Não foi feito parsing ELF/PE nem resolução de DLL/DSO |
| Plugins encontrados | CPU, Reference, CUDA, HIP e OpenCL | CPU, Reference, CUDA e OpenCL; sem HIP | Presença estática não prova carregamento, driver ou funcionamento |
| Dependências diretas declaradas | CUDA, OpenCL loader, ROCm, NumPy/SciPy e dependências do runtime | CUDA, OpenCL loader, NumPy/SciPy, VC/UCRT e dependências do runtime | Sem fechamento transitivo, drivers ou pacotes do sistema |
| Recursos `openmm/app/data/` | 97: 84 XML + 13 PDB | 97: 84 XML + 13 PDB | Origem conferida; direitos não demonstrados |

Em cada um dos quatro arquivos, os 97 recursos coincidem byte a byte com os ficheiros da origem no commit OpenMM `b399af4725573963b46d6c1083fdcf7a37615857`. Esta comparação reforça a correspondência do conteúdo, mas não é uma atestação de proveniência da distribuição. Os XML incluem marcadores de origem para AmberTools `24.8`, `22.0`, `17`/`17.6`, CHARMM (`toppar_c36_aug15.tgz`, `toppar_c36_jul24.tgz`) e Drude `2019`/`2023`; 40 dos 84 XML não têm `sourcePackage`. A maioria dos 13 PDB não tem cabeçalho `HEADER`/`TITLE`; apenas `test.pdb` tem cabeçalho. Estes campos permitem agrupar proveniências declaradas, mas não identificar os titulares ou os termos de cada recurso.

Cada pacote inclui `info/licenses/docs-source/licenses/Licenses.txt`, `GPL.txt` e `LGPL.txt`. Os três ficheiros foram extraídos apenas para memória dos metadados dos quatro arquivos cp315 e comparados byte a byte com os ficheiros em `docs-source/licenses/` no commit fixado. Os resultados foram idênticos nos quatro pacotes: `Licenses.txt` (9 305 bytes; SHA-256 `437b7168cc997abea3b5f2a9e0fb6894f96de77b9c69be428ccfcfe9bed58293`), `GPL.txt` (35 147 bytes; SHA-256 `8ceb4b9ee5adedde47b31e975c1d90c73ad27b6b165a1dcd80c7c545eb65b903`) e `LGPL.txt` (7 637 bytes; SHA-256 `9ccf26cfe845e0eb8bb58053e47366e7ab6b697ae010f7650978d4b71b7d1fc1`). As fontes são [Licenses.txt](https://github.com/openmm/openmm/blob/b399af4725573963b46d6c1083fdcf7a37615857/docs-source/licenses/Licenses.txt), [GPL.txt](https://github.com/openmm/openmm/blob/b399af4725573963b46d6c1083fdcf7a37615857/docs-source/licenses/GPL.txt) e [LGPL.txt](https://github.com/openmm/openmm/blob/b399af4725573963b46d6c1083fdcf7a37615857/docs-source/licenses/LGPL.txt). `Licenses.txt` atribui termos a componentes de código/bibliotecas, incluindo MIT para API/Reference/CPU e LGPL para plugins gráficos enumerados; não associa os 97 recursos científicos a licenças ou avisos por conjunto. A declaração de pacote `LGPL-3.0-or-later` e a presença de documentação de licenças não fecham os direitos dos dados. Exigir prova de direitos de cada recurso selecionado ou excluí-lo da distribuição.

**Estado OpenMM cp315:** `BUILD_HASH_MATCHED (4/4; sem atestação assinada)`, `STATIC_MANIFEST_INVENTORIED`, `SOURCE_CONTENT_MATCHED (97/97 por arquivo)`, `DEPENDENCY_CLOSURE_OPEN` e `RESOURCE_RIGHTS_BLOCKED`. Nenhum destes resultados valida importação, execução científica, smoke tests, adequação do hardware, instalação ou redistribuição.

**Proposta R3 revista (não aprovada):** priorizar a avaliação documental dos quatro builds conda-forge cp315 como candidatos para o runtime 3.15; manter as wheels PyPI cp314 como alternativa separada apenas se uma avaliação externa CPython 3.14 for escolhida. Esta comparação deve ponderar a dependência CUDA/OpenCL/ROCm, a declaração LGPL, a proveniência, o fecho transitivo, a composição e os direitos dos 97 recursos. Não aguardar por uma wheel PyPI cp315 como se não existisse candidato estável conda-forge. Nenhuma destas propostas seleciona ou autoriza download, solver, instalação, importação ou execução; os gates de âmbito, segurança, isolamento e aprovação continuam aplicáveis.

## 4. Alternativas de distribuição: decisão comparativa (2026-12-19)

A disponibilidade de uma versão posterior não prova que os findings anteriores ficaram resolvidos. Foram consultados registos públicos e receitas fixadas; nenhuma instalação, resolução de ambiente por solver, compilação ou execução de upstream. Não alterar versões do Python do BioLab nem introduzir gestores de pacotes no produto. Nenhuma alternativa abaixo é aprovada para instalação ou execução.

### RDKit: comparar distribuição modular conda-forge, sem alterar a versão científica

A consulta ao [PyPI RDKit](https://pypi.org/project/rdkit/) continua a identificar 2026.9.3 como release estável. A [2026.9.3a1](https://pypi.org/project/rdkit/2026.9.3a1/) é uma distribuição alpha posterior, com ABI distinta; não há prova de que resolva as bibliotecas em causa. Não usar uma pré-release como correção automática.

O [feedstock conda-forge/rdkit](https://github.com/conda-forge/rdkit-feedstock/tree/0d4f686ae075bc05edf39602b3217340ebaf0a9e) prepara a versão 2026.09.3, a mesma versão de origem com normalização diferente no nome. A [receita meta.yaml](https://github.com/conda-forge/rdkit-feedstock/blob/0d4f686ae075bc05edf39602b3217340ebaf0a9e/recipe/meta.yaml), blob `a40cf79ec219683faaa2ac3a5c74d950e7d293ac`, declara o SHA-256 do arquivo de fonte `3c7c113ccd3e9196f7914d895839e23a3c937da1228b9e0c1c4b50558fe17d75` e dois patches (pg_regress.patch, pyproject.patch). É o hash declarado da fonte, não de um pacote instalado. Divide a distribuição em librdkit, librdkit-dev, rdkit, rdkit-dev e rdkit-postgresql. O binding Python declara dependência exata do subpacote librdkit e dependências próprias numpy, pandas, matplotlib-base, Pillow, pycairo, reportlab e sqlalchemy. O núcleo nativo declara Cairo, FreeType, Expat, Boost e Eigen no host de build. A separação melhora a possibilidade de auditar as bibliotecas por pacote, mas aumenta o número de componentes a rever e não demonstra quais versões o solver selecionará. Não assumir que os pacotes conda resolvem os CVEs da wheel.

| Plataforma x64 / Python 3.15 | Ficheiro publicado no canal conda-forge main | Configuração do build no feedstock |
|---|---|---|
| Windows | win-64/rdkit-2026.09.3-py315h5b87cfc_0.conda | [.ci_support/win_64_python3.15.____cp315.yaml](https://github.com/conda-forge/rdkit-feedstock/blob/0d4f686ae075bc05edf39602b3217340ebaf0a9e/.ci_support/win_64_python3.15.____cp315.yaml), blob f448ab51c522e1998356fa5a95af3a4e380afca2, VS2022 |
| Linux | linux-64/rdkit-2026.09.3-py315h3591770_0.conda | [.ci_support/linux_64_python3.15.____cp315.yaml](https://github.com/conda-forge/rdkit-feedstock/blob/0d4f686ae075bc05edf39602b3217340ebaf0a9e/.ci_support/linux_64_python3.15.____cp315.yaml), blob 06f94619eba611d13f9c0749b2ebbc4cf04119f8, GCC 15 |

Fonte de publicação: [lista de ficheiros 2026.09.3](https://anaconda.org/conda-forge/rdkit/files/manage?page=0&version=2026.09.3). As duas configurações declaram Boost 1.90, Python 3.15, NumPy 2, Expat e FreeType major 2, Cairo major 1. Existe ainda uma pinagem de configuração librdkit 2026.03.2, enquanto a receita declara pin exata do subpacote produzido. Os metadados dos dois bindings publicados exigem `librdkit` 2026.09.3 com build exato; os hashes dos bindings e dos dois arquivos nativos foram recalculados em memória e comparados com a API e o log, conforme a tabela seguinte. Esta correspondência não prova um ambiente instalado. Em 2026-12-17, o endpoint API e os índices de canal com SHA-256 estavam inacessíveis; a consulta de 2026-12-19 à API oficial devolveu os metadados dos quatro artefactos cp315 x64. O licenciamento do canal, dos pacotes e dos binários efetivos continua sujeito a revisão; não requerer um canal comercial.

### Reconciliação dos metadados dos bindings cp315 publicados

Consulta GET só de leitura, em 2026-12-19, às APIs oficiais [librdkit 2026.09.3](https://api.anaconda.org/release/conda-forge/librdkit/2026.09.3) e [rdkit 2026.09.3](https://api.anaconda.org/release/conda-forge/rdkit/2026.09.3). As entradas `distributions` identificam nome, plataforma, build, data de publicação, tamanho e SHA-256 declarado pelo registo para os quatro artefactos abaixo; todos indicam upload em 2026-11-27 e licença BSD-3-Clause. Os bytes dos quatro arquivos foram lidos em memória e os hashes recalculados; não houve escrita em disco, extração, instalação ou importação.

| Plataforma x64 | Artefacto `.conda` | Tamanho (bytes) | SHA-256 declarado pela API |
|---|---|---:|---|
| Linux | `librdkit-2026.09.3-h61648e3_0.conda` | 10 930 008 | `edd93f470fcdcb947fa0ed0a6b5290619cf40abe432804dfafcc90ac406641ea` |
| Linux | `rdkit-2026.09.3-py315h3591770_0.conda` | 20 668 871 | `1b0330428475c1a05f137508428f9c4d1ea624a6b07a0e1ff5dc8e68bafc22e4` |
| Windows | `librdkit-2026.09.3-h1f2d52e_0.conda` | 13 206 263 | `0181a801ebe152f3c42af25c6fcaa62107f5ace82195788df3a75d22f272b256` |
| Windows | `rdkit-2026.09.3-py315h5b87cfc_0.conda` | 17 880 043 | `69beeca9592937ddba64151787da0eeaac358f74b76656167e489fdba349dddb` |

As fichas dos bindings cp315 publicadas pela [Anaconda para Windows](https://anaconda.org/conda-forge/rdkit/files/modal/info/6b09184db2d9a2968da2d1ca) e [Linux](https://anaconda.org/conda-forge/rdkit/files/modal/info/6b0909b1263dbb5bc444b22b) declaram, respetivamente, `librdkit 2026.09.3 h1f2d52e_0` e `librdkit 2026.09.3 h61648e3_0`, em concordância com as quatro entradas da API. Os metadados dos bindings cp313 ([Windows](https://anaconda.org/conda-forge/rdkit/files/modal/info/6b09167a883d6697e756a692), [Linux](https://anaconda.org/conda-forge/rdkit/files/modal/info/6b090955dd70c8b36744b234)) confirmam os mesmos builds nativos para outra ABI Python. A receita fixada em `0d4f686` declara pin exata de `librdkit` no `run_exports` e no binding. Isto reconcilia a configuração de build que ainda referia 2026.03.2 ao nível dos metadados declarados; não comprova que o núcleo publicado corresponda aos bytes usados no build.

Os SHA-256 da tabela são valores declarados pela API e recalculados sobre os quatro arquivos: os dois bindings coincidem com o log do build; os dois núcleos nativos não, como detalhado na secção seguinte. A API de release não devolve `info/run_exports.json`; a leitura estática confirmou que o `run_exports` Linux publicado contém o `weak` `h9b810ca_0`, enquanto Windows contém `h1f2d52e_0`. O log do build mostra `h9b810ca_0` na receita renderizada, mas regista o pacote final `librdkit` como build `h61648e3_0`, que é o pin exato declarado pelo binding cp315. A documentação oficial conda-forge explica que `run_exports` propaga compatibilidade ABI e restrições para pacotes construídos contra uma biblioteca ([pinned dependencies](https://conda-forge.org/docs/maintainer/pinning_deps/)); não é, por si só, a lista `depends` consumida ao instalar o binding pré-compilado. Por isso, a divergência fica classificada como finding de metadados para builds downstream separado do conflito entre os hashes do build e do arquivo `librdkit` publicado. O binding publicado declara a dependência direta exata `librdkit 2026.09.3 h61648e3_0`; não há evidência de que o `run_exports` impeça instalar esse par, nem prova de que qualquer ambiente resolva. Continua por esclarecer a correção do export e a origem da diferença dos arquivos. A proveniência prefix.dev não foi verificada criptograficamente.

| Restrições observadas na metadata dos pacotes cp315 | Windows e Linux cp315 |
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

**Resultado material:** para o candidato conda-forge observado, os metadados do pacote nativo `librdkit` declaram Expat `>=2.11.0` e o log associa `libexpat 2.11.0` a duas bibliotecas ChemDraw; estes valores ficam acima da fronteira corrigida 2.8.2 de CVE-2026-56132; não aplicar automaticamente a esta distribuição o finding Expat 2.7.5 das wheels RDKit PyPI. A observação do log não prova o conteúdo integral do arquivo nem exclui cópias estáticas. Não se encontrou pin direto de libpng; a sua ausência na anotação DSO não prova ausência de cópia ou caminho transitivo. Exigir a versão efetivamente resolvida e composição por SO. A presença de libpq é dependência direta mesmo excluindo a saída `rdkit-postgresql`, e Boost 1.90 difere da wheel PyPI 1.85; equivalência científica não é presumida.

Os hashes dos quatro artefactos foram recalculados em memória: os dois bindings coincidem com os logs do build e os dois `librdkit` divergem, conforme a secção seguinte. O `run_exports` interno dos dois pacotes nativos foi lido; os índices completos de repodata e o fecho transitivo continuam por recuperar. Não há solver executado, SBOM efetiva ou parsing ELF/PE dos bindings ou dos núcleos. A evidência documental aumentou, sem aprovar a distribuição. Antes de seleção, resolver o conflito dos arquivos nativos e rever o grafo transitivo efetivo, licenças/avisos e conteúdo binário; se esta prova não for obtida, adiar.

**Estado da comparação R1:** a evidência nova corrigiu a natureza do finding `run_exports` e confirmou a ligação dos bindings cp315 aos hashes de build. A divergência dos dois arquivos `librdkit`, a composição e o grafo transitivo continuam sem resolução. A proposta revista mantém a seleção bloqueada até que a discrepância seja esclarecida e versões, avisos, licenças e direitos sejam demonstrados por SO. Nenhum pacote foi selecionado.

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

Em particular, o log associa `lib/libRDKitChemDraw.so.1.2026.09.3` e `lib/libRDKitRDChemDrawLib.so.1.2026.09.3` a `lib/libexpat.so.1` do build `libexpat` 2.11.0 (`hd2095e1_0`). É observação do diagnóstico de build, não inspeção dos artefactos finais nem fecho transitivo. Não identifica ligações estáticas, não percorre recursivamente os provedores, não cobre Windows e não verifica avisos/licenças. `libpng` não aparece nestas anotações; isso não prova ausência de cópia ou ligação direta/indireta. A associação do binding cp315 Linux e Windows ao build está agora documentada por SHA-256; a associação dos pacotes `librdkit` fica em conflito, detalhado a seguir. Os outputs `librdkit-dev` e `rdkit-postgresql` não foram comparados com os artefactos publicados. O finding de composição binária mantém a seleção bloqueada; o `run_exports` permanece um finding separado para builds downstream.

### Reconciliação dos hashes do build e dos pacotes publicados — cp315

O [run conda-forge 45938475795](https://github.com/conda-forge/rdkit-feedstock/actions/runs/45938475795), HEAD `0d4f686ae075bc05edf39602b3217340ebaf0a9e`, terminou com sucesso. Para Linux cp315, o [job 140307052651](https://github.com/conda-forge/rdkit-feedstock/actions/runs/45938475795/job/140307052651) imprime hashes em `inspect_artifacts` para `librdkit` e `rdkit`; para Windows cp315, a verificação Azure do mesmo commit, [build 1636108/job 1437f12d-1840-555e-1d60-298e0be353dc](https://dev.azure.com/conda-forge/84710dde-1620-425b-80d0-4cf5baca359d/_build/results?buildId=1636108&view=logs&jobId=1437f12d-1840-555e-1d60-298e0be353dc), terminou com sucesso em 2026-11-27. Os hashes publicados foram recalculados sobre os arquivos oficiais lidos em memória. Os bindings coincidem; os núcleos nativos não:

| SO x64 / pacote | SHA-256 impresso pelo log de build | SHA-256 da API e dos bytes publicados | Tamanho publicado | Resultado |
|---|---|---|---:|---|
| Linux / `rdkit-2026.09.3-py315h3591770_0.conda` | `1b0330428475c1a05f137508428f9c4d1ea624a6b07a0e1ff5dc8e68bafc22e4` | `1b0330428475c1a05f137508428f9c4d1ea624a6b07a0e1ff5dc8e68bafc22e4` | 20 668 871 | `BUILD_HASH_MATCHED` |
| Windows / `rdkit-2026.09.3-py315h5b87cfc_0.conda` | `69beeca9592937ddba64151787da0eeaac358f74b76656167e489fdba349dddb` | `69beeca9592937ddba64151787da0eeaac358f74b76656167e489fdba349dddb` | 17 880 043 | `BUILD_HASH_MATCHED` |
| Linux / `librdkit-2026.09.3-h61648e3_0.conda` | `f221307f8b7c2c3c84edfcca8eff69a36486e93df18abd1a2d6c33f744057df9` | `edd93f470fcdcb947fa0ed0a6b5290619cf40abe432804dfafcc90ac406641ea` | 10 930 008 | `BUILD_HASH_MISMATCH` |
| Windows / `librdkit-2026.09.3-h1f2d52e_0.conda` | `2edb9ea002c0d1ee7cb9d3ae588b2d86c45e35ad4fbe122ec92a65e7248950e0` | `0181a801ebe152f3c42af25c6fcaa62107f5ace82195788df3a75d22f272b256` | 13 206 263 | `BUILD_HASH_MISMATCH` |

Para os dois `librdkit`, o SHA-256 atual publicado coincide entre API e bytes recalculados, mas diverge do hash que o log atribui ao pacote homónimo. Os logs e metadados internos associam o pacote ao run/feedstock fixado, mas não explicam se houve alteração, substituição ou outra diferença entre o arquivo inspecionado no build e o publicado. O inventário de artefactos retido no run GitHub e no build Azure está vazio, pelo que não foi possível recuperar os bytes originais do build para comparação. Não atribuir causa, adulteração, falha de integridade ou incompatibilidade sem essa evidência. Os hashes do binding são coerentes e não anulam o conflito do núcleo.

**Efeito na aceitação:** o vínculo de build/publicação fica confirmado para os dois bindings cp315, não para o par de núcleos. O hash correspondente em dois de quatro pacotes principais não fecha a distribuição modular completa; a divergência `librdkit` e o finding `run_exports` Linux mantêm a comparação RDKit conda-forge `BLOCKED_EVIDENCE`. Não se executou solver, instalação ou teste de compatibilidade. Contactar o upstream, obter novos artefactos ou selecionar uma publicação alternativa está fora desta reserva documental.

### Mol*: release estável 5.14.0 e consulta OSV integral da lock

Em 2026-12-19, o [registo oficial NPM](https://registry.npmjs.org/molstar) indicava `latest: 5.14.0`, publicada em 2026-12-12. O metadado da versão declara `gitHead` `1c8f9006168ce7a4d0e4fa590a4d413ec13eead7`, igual ao commit fixado abaixo. O [package-lock.json](https://github.com/molstar/molstar/blob/1c8f9006168ce7a4d0e4fa590a4d413ec13eead7/package-lock.json), blob `251df40273d6e809f6d479ff27769e1baf5b25f7`, é lock npm v3 com 835 entradas não raiz: 631 marcadas `dev` e 204 não marcadas `dev`. Todas têm `resolved` e `integrity`; 833 declaram `license` no lock e as duas omissões (`glob2base` 0.0.12 e `union` 0.5.0) mantêm a evidência de licença por código-fonte já descrita para as versões exatas. Isto não verifica os tarballs nem prova que a árvore corresponde aos bytes do pacote ou viewer publicado.

Foi feita uma consulta em lote ao endpoint [OSV querybatch](https://api.osv.dev/v1/querybatch) sobre os 328 pares únicos de nome canónico/versão retirados das entradas do lock, com a resposta recebida em 2026-12-19. O nome foi extraído do último segmento `node_modules/`, preservando os dois segmentos de nomes `@scope/package`; as versões foram comparadas com a resolução exata. O resultado contém 8 correspondências únicas par/aviso para cinco GHSAs, repetidas em 18 pares caminho/aviso e nove caminhos. Todos os caminhos correspondentes têm `dev: true`. Não houve correspondências OSV nos 104 pares únicos de nome/versão das 204 entradas não-dev. A resposta OSV é um retrato da base consultada nessa data, não uma base imutável nem certificação de segurança.

| Caminho no lock (prefixo `node_modules/`) | Versão | GHSAs aplicáveis no retrato OSV |
|---|---|---|
| `@jest/reporters/node_modules/glob` | 13.0.7 | [GHSA-c6wh-w8c3-cv3g](https://github.com/advisories/GHSA-c6wh-w8c3-cv3g), [GHSA-qxr8-q827-836c](https://github.com/advisories/GHSA-qxr8-q827-836c) |
| `jest-config/node_modules/glob` | 13.0.7 | GHSA-c6wh-w8c3-cv3g, GHSA-qxr8-q827-836c |
| `jest-runtime/node_modules/glob` | 13.0.7 | GHSA-c6wh-w8c3-cv3g, GHSA-qxr8-q827-836c |
| `test-exclude/node_modules/glob` | 10.5.0 | [GHSA-3g3m-2fjr-6pw4](https://github.com/advisories/GHSA-3g3m-2fjr-6pw4), GHSA-c6wh-w8c3-cv3g |
| `@jest/reporters/node_modules/minimatch` | 10.2.6 | [GHSA-g3hv-75wg-m249](https://github.com/advisories/GHSA-g3hv-75wg-m249), [GHSA-c859-jr93-m5j4](https://github.com/advisories/GHSA-c859-jr93-m5j4) |
| `jest-config/node_modules/minimatch` | 10.2.6 | GHSA-g3hv-75wg-m249, GHSA-c859-jr93-m5j4 |
| `jest-runtime/node_modules/minimatch` | 10.2.6 | GHSA-g3hv-75wg-m249, GHSA-c859-jr93-m5j4 |
| `test-exclude/node_modules/minimatch` | 10.2.6 | GHSA-g3hv-75wg-m249, GHSA-c859-jr93-m5j4 |
| `test-exclude/node_modules/glob/node_modules/minimatch` | 9.0.9 | GHSA-g3hv-75wg-m249, GHSA-c859-jr93-m5j4 |

A correção publicada de `glob` para os dois avisos novos é 14.0.6; os caminhos com 13.0.7 e 10.5.0 continuam afetados. O lock principal `glob` 15.0.3, `minimatch` 11.0.12 e `qs` 6.17.2 não coincide com estes cinco avisos. A ausência de findings nas dependências marcadas não-dev reduz a preocupação declarativa de runtime, mas os nove caminhos vulneráveis pertencem a ferramentas de desenvolvimento e a exposição na cadeia de build não foi demonstrada nem excluída.

### Proveniência e composição estática do tarball Mol* 5.14.0

O [registo NPM da versão](https://registry.npmjs.org/molstar/5.14.0) identifica `gitHead` `1c8f9006168ce7a4d0e4fa590a4d413ec13eead7`, versão 5.14.0, licença declarada MIT e o tarball [molstar-5.14.0.tgz](https://registry.npmjs.org/molstar/-/molstar-5.14.0.tgz). O arquivo foi mantido em memória; os 17 849 399 bytes deram SHA-1 `cc3d046cb8f0753b58e80121ce3f7aa6e3d89f78` e SRI `sha512-ApmUlkulVo7Op2ZyIqxsZyoJTvi4xhS012E8g09VnbPJ7YfGsxO9vkzkoBAxm+4jEiobgtbjrFgLTcjYqEXfYg==`, coincidentes com os valores do registo. A comparação byte a byte confirmou `package/package.json` e `package/LICENSE` com [package.json](https://github.com/molstar/molstar/blob/1c8f9006168ce7a4d0e4fa590a4d413ec13eead7/package.json) e [LICENSE](https://github.com/molstar/molstar/blob/1c8f9006168ce7a4d0e4fa590a4d413ec13eead7/LICENSE) no commit indicado. Isto liga a identidade do arquivo ao registo e a dois ficheiros de origem; não é verificação das assinaturas NPM nem atestação assinada do processo de build. O registo expõe dois objetos de assinatura, não usados nesta análise, e não fornece `dist.attestations`.

A inspeção encontrou 6 528 ficheiros regulares e 84 750 809 bytes descompactados. O tarball inclui o viewer pré-compilado `build/viewer/molstar.js` (5 279 856 bytes), aplicações MVS, estilos, HTML e recursos. Também publica binários para 11 comandos, incluindo utilitários e servidores; portanto, o pacote NPM integral é mais amplo que o âmbito pretendido de viewer offline. O manifesto declara Node >=22 e dependências diretas que incluem ferramentas/servidores; o pacote não contém `package-lock.json` nem um ficheiro separado `NOTICE`, `COPYING` ou inventário de licenças de terceiros. O lock v3 da origem no `gitHead` tem 835 entradas não-raiz e as dependências diretas da raiz coincidem com o manifesto publicado, mas essa igualdade não prova que o lock foi usado para produzir o tarball.

O tarball contém quatro source maps (36 083 418 bytes no total), todos com `sourcesContent`: `molstar.css.map` (25 fontes), `molstar.js.map` (1 552), `mvs-stories.css.map` (26) e `mvs-stories.js.map` (1 422). Os dois mapas JS enumeram 78 famílias de pacotes em fontes `node_modules`; por nome, todas existem no lock fixado, correspondendo a 80 caminhos do lock. Os caminhos mapeados declaram 77 licenças MIT, uma Apache-2.0, uma ISC e uma 0BSD; versões e caminhos exatos não foram reconciliados onde o nome aparece mais do que uma vez. `glob` e `minimatch`, que surgem nos nove caminhos `dev` com findings OSV acima, não aparecem nas fontes dos dois mapas JS. Isto delimita a evidência do bundle observado, mas não prova ausência de uso na cadeia de build, noutros artefactos, nem de exposição a findings; tampouco é um inventário completo de avisos. A inclusão de `sourcesContent` aumenta o conteúdo-fonte redistribuído e exige avaliar obrigações e necessidade de publicação.

**Resultado Mol* 5.14.0:** `TARBALL_DIGEST_MATCHED`, `SOURCE_MANIFEST_AND_LICENSE_MATCHED`, `VIEWER_STATICALLY_INVENTORIED`, `BUNDLE_NAMES_RECONCILED_BY_NAME`. Permanecem `BUILD_PROVENANCE_UNATTESTED`, `LOCK_TO_BUNDLE_PARTIAL`, `BUILD_FINDINGS_OPEN`, `RESOURCE_RIGHTS_OPEN`, `SOURCE_MAP_DISCLOSURE_REVIEW_OPEN` e `OFFLINE_BEHAVIOR_UNVERIFIED`. Nenhum pacote foi instalado, importado, resolvido, compilado ou executado.

**Proposta R2 revista (não aprovada):** manter como objetivo um viewer offline separado e usar Mol* 5.14.0 apenas como baseline documental. Não promover o pacote NPM integral nem declarar o bundle viewer aprovado: isolar um artefacto viewer-only com manifesto e avisos próprios, provar a cadeia de build e a exposição dos findings, estabelecer direitos dos recursos e do `sourcesContent`, e testar offline após a revisão humana exigida. O tarball contém um viewer prebuilt, mas a inspeção estática não demonstra execução offline nem adequação como distribuição mínima. Nenhuma instalação, build, incorporação ou execução é autorizada por esta proposta.

### Aceitação das alternativas num único lote futuro

| Candidato | Requisito material que falta | Evidência necessária antes da seleção |
|---|---|---|
| RDKit conda-forge | Vínculo entre build e publicação dos quatro pacotes cp315 | Hashes recalculados: os dois bindings coincidem com os logs; os dois `librdkit` divergem do hash de build. Os artefactos originais do CI não estão retidos. A causa não foi estabelecida; `run_exports` Linux divergente é finding separado. `PARTIAL_BUILD_LINK + BUILD_HASH_MISMATCH + DOWNSTREAM_METADATA_FINDING` |
| RDKit conda-forge | Grafo efetivo, composição e seleção | Repodata/solver, fecho transitivo e composição binária por SO não verificados. Expat 2.11 fica fora do finding de versão analisado; ligação efetiva, libpng e cópias incorporadas não estão excluídos. Estado: `BLOCKED_EVIDENCE` |
| Mol* viewer | Findings de build e composição | Tarball SHA-1/SHA-512 e manifesto/licença comparados com o `gitHead`; viewer e quatro mapas estáticos inventariados. 78 nomes de pacotes conciliados com 80 caminhos do lock por nome; `glob`/`minimatch` ausentes dos dois mapas JS. Exposição na cadeia de build, mapping exato nome/versão, avisos, direitos dos recursos e operação offline ainda em aberto |
| OpenMM conda-forge | Ligação documental build→publicação e composição estática cp315 | Run 43277925604, quatro jobs oficiais; hashes do log, API e recálculo em memória coincidem (4/4). Payload por SO, plugins e dependências diretas inspecionados; 97/97 recursos por arquivo coincidem com a origem fixada. Falta atestação assinada, fecho transitivo, compatibilidade efetiva com hardware e direitos de cada recurso |
| OpenMM PyPI | Wheel estável cp314 e cadeia de build | Os dois hashes de wheel foram recalculados; o run 34641875867 e a receita estão identificados, mas os artefactos expiraram e os logs consultados não ligam os hashes ao build. PyPI continua sem wheel estável cp315 |

Estas propostas substituem as recomendações de distribuição R1–R3 apenas para decisão documental do proprietário; não alteram a escolha já documentada da arquitetura, a política de segurança ou o caminho crítico. A atualização técnica de OpenMM não elimina a necessidade de decisão item a item no SHA candidato, e o conflito de `librdkit` impede recomendar essa alternativa enquanto não houver nova evidência primária que explique os hashes. Nenhuma distribuição está pronta para integrar. Se a prova não puder ser obtida, manter o candidato bloqueado é mais rigoroso do que fechar um critério sem evidência.

## 5. Critérios residuais e sequência de decisão

| Prioridade | Lacuna residual | Evidência de aceitação exigida | Estado |
|---|---|---|---|
| P0 RDKit | Associação documental das seis wheels ao build histórico | SHA-256 final coincidente nos logs e no PyPI, checkout e receita identificados | DOCUMENTARY_MATCH (6/6; não atestação) |
| P0 RDKit | Bibliotecas ligadas, licenças e avisos efetivos | Inventário por artefacto/SO, direitos e revisão de versões, incluindo cadeias Conan/vcpkg distintas | BLOCKED_EVIDENCE |
| P0 RDKit alternativa | Associação build→publicação cp315 | Os dois bindings coincidem com hash de build/API/bytes recalculados; os dois `librdkit` não coincidem com o log. O arquivo publicado bate com API e recálculo, mas os artefactos originais CI expiraram/não estão retidos. A causa permanece desconhecida | PARTIAL_BUILD_LINK + BUILD_HASH_MISMATCH |
| P0 RDKit alternativa | `run_exports`, resolução e grafo | Linux exporta `h9b810ca_0`, enquanto build/binding usam `h61648e3_0`; é um finding downstream separado. Repodata, solver e grafo transitivo não verificados | DOWNSTREAM_METADATA_FINDING + BLOCKED_EVIDENCE |
| P0 RDKit alternativa | Seleção da distribuição corrigida | Revisão documental no regime F01 assistido dos artefactos, composição/fecho transitivo por SO, avisos e licenças sem findings aplicáveis não resolvidos, incluindo libpng e código estaticamente ligado | BLOCKED_EVIDENCE |
| P0 Mol* | Resolução declarada no lock da release e omissões de licença | Release 5.14.0 publicada; 835 entradas, 833 com licença declarada e 2 omissões documentadas por fontes das versões exatas; sem verificação de tarballs | DOCUMENTARY_INVENTORY |
| P0 Mol* | Avisos OSV da resolução 5.14.0 | 8 correspondências por par/aviso, 18 por caminho/aviso em 9 caminhos `dev`, 5 GHSAs; zero em 104 pares não-dev. Exposição na cadeia de build e composição efetiva do viewer ainda por determinar | PARTIAL_SCAN + BUILD_FINDINGS_OPEN |
| P0 Mol* | Bundle ↔ resolução exata e recursos | Inventário estático parcial: tarball verificado por digest NPM; 78 famílias do mapa JS correspondem por nome a 80 caminhos lock, mas versões duplicadas não foram reconciliadas e o tarball não contém lock/attestation; quatro mapas têm `sourcesContent`. Faltam proveniência do build, manifesto/avisos completos, direitos dos recursos e decisão sobre fontes incluídas | PARTIAL_STATIC_RECONCILIATION + BUILD_AND_RIGHTS_OPEN |
| P0 OpenMM PyPI | Origem do build e ligação aos bytes publicados cp314 | Commit, workflow e run 34641875867 documentados; artefactos expiraram e os logs consultados não ligam os SHA-256 recalculados ao run | BUILD_TRACE_DOCUMENTED + ARTIFACT_TO_BUILD_LINK_BLOCKED |
| P0 OpenMM conda-forge | Origem do build e ligação aos bytes publicados cp315 | Feedstock PR #187, commit `1ad7774`, run 43277925604 e quatro jobs identificados; hashes do pacote coincidem entre log, API e recálculo em memória, sem atestação assinada | BUILD_HASH_MATCHED (4/4; DOCUMENTARY, NOT ATTESTED) |
| P0 OpenMM conda-forge | Inventário estático do pacote cp315 | 690 entradas/24 nativos por arquivo Linux e 669/20 por arquivo Windows; plugins e dependências diretas registados; não houve parsing ELF/PE nem resolução transitiva | STATIC_MANIFEST_INVENTORIED + DEPENDENCY_CLOSURE_OPEN |
| P0 OpenMM PyPI | Hashes, imports diretos e recursos | SHA-256 dos wheels cp314 conferidos com PyPI; 16 binários por wheel analisados sem erros de parsing; imports externos diretos incluem OpenCL e runtimes; 97 ficheiros (84 XML/13 PDB) coincidem com a origem fixada | HASH_MATCHED + DIRECT_IMPORTS_INVENTORIED + SOURCE_CONTENT_MATCHED; fecho transitivo não resolvido |
| P0 OpenMM conda-forge | Recursos e direitos de distribuição | 97/97 ficheiros de cada artefacto coincidem com a árvore-fonte; marcadores XML identificam alguns pacotes de origem, mas não atribuem direitos. `Licenses.txt` coincide com o upstream; termos não mapeiam cada parâmetro/estrutura. Excluir recursos sem direitos demonstrados ou obter termos por conjunto | SOURCE_CONTENT_MATCHED + RESOURCE_RIGHTS_BLOCKED |
| P0 OpenMM | Textos de licença incluídos no pacote | `Licenses.txt`, `GPL.txt` e `LGPL.txt` dos quatro arquivos cp315 coincidem byte a byte com os blobs na origem fixada; hashes registados acima. Confirma presença e identidade dos avisos, não a aplicabilidade por componente | LICENSE_TEXTS_MATCHED (12/12) |
| P0 OpenMM | Direitos dos dados e parâmetros | Os documentos de licença não atribuem termos aos 97 recursos de parâmetros/PDB nem comprovam os direitos dos respetivos titulares; não redistribuir esses recursos até obter prova ou excluí-los do âmbito | RESOURCE_RIGHTS_BLOCKED |
| P0 RDKit PyPI | Triagem de segurança de libpng/Expat nos grafos de build | Findings de versões de build PyPI permanecem; no candidato conda-forge, Expat direto observado é 2.11 e a versão efetivamente ligada/libpng transitivo continuam por confirmar | FINDINGS_SCOPE_REVISED |
| P0 F01.1 | Segurança integral dos candidatos e dos artefactos incorporados | Mol* tem consulta OSV exata ao lock 5.14.0; RDKit/OpenMM têm evidência documental adicional de build e conteúdo, não auditoria integral de CVEs, binários, dependências embutidas ou exposição de findings dev | PARTIAL_SECURITY_AUDIT |
| P0 F01.2/F02.3 | Isolamento, aprovação humana e prova autorizada | Revisão independente e provas exigidas no ROADMAP/AGENTS | BLOCKED_APPROVAL |
| P0 F01.3 | Transporte real do contrato | Provas autorizadas de processo, limites, erros e recuperação; opção B já decidida documentalmente | BLOCKED_APPROVAL |

Não são novos critérios do roadmap. Os estados distinguem ausência de prova de decisão negativa e de falha executada. Sem garantia de que os três candidatos venham a ser selecionados. Os oito candidatos restantes mantêm as decisões documentais da #111, sem alteração de prioridade ou exclusão definitiva de fases.

### Decisões delegadas pelo proprietário — avaliação F01.2

No comentário [7873764266](https://github.com/croquete1/BioLab-Workbench/issues/7#issuecomment-7873764266), o proprietário aprovou prioridades R1/R2/R3 apenas no SHA base `cc6abc0e11f8d80cd6ec78fe359d5b10a47b3ff0`; a revisão posterior pediu alterações. Em chat, a 2026-12-19, o proprietário instruiu o agente a decidir e corrigir as lacunas para fechar F01. Esta instrução é registada como delegação de decisão para este lote, não como aprovação científica independente, parecer jurídico ou licença de redistribuição. As decisões abaixo baseiam-se na evidência documentada no HEAD revisto `16cbba1aad701bf1791f40e140693c5ccf4fa5d1` e delimitam **candidatos de smoke test F01.2**, não seleções de integração:

- **R1 — RDKit:** usar a distribuição PyPI 2026.9.3 CPython 3.15 x64 como primeiro candidato de avaliação, porque os seis hashes de wheels coincidem com os logs oficiais e o par `librdkit` conda-forge tem conflito de hash sem causa demonstrada. Suspender a consideração dos dois arquivos `librdkit` conda-forge até explicação primária. A escolha para smoke test não aprova a wheel para integração; fecho transitivo, licenças de componentes, findings, proveniência atestada e compatibilidade continuam abertos.
- **R2 — Mol*:** limitar a avaliação ao viewer prebuilt 5.14.0 e excluir os 11 comandos, servidores, MVS stories e source maps do artefacto-alvo inicial. Os source maps contêm `sourcesContent`; a ausência de `glob`/`minimatch` nos mapas JS não limpa a cadeia de build. A distribuição final fica bloqueada por proveniência, resolução exata, avisos/avisos terceiros, direitos dos recursos e prova de funcionamento offline.
- **R3 — OpenMM:** usar os arquivos conda-forge estáveis 8.6.1 CPython 3.15 x64 como candidato de smoke test, pois os quatro hashes coincidem entre API, logs e bytes recalculados. Manter as wheels PyPI CPython 3.14 como alternativa comparativa externa, sem instalá-las neste lote. O smoke test deve usar somente sistema sintético, sem ler/redistribuir os 97 recursos; direitos desses recursos, avisos por componente, fecho transitivo e compatibilidade de hardware continuam abertos.

Estas decisões autorizam apenas preparar uma avaliação técnica isolada, sem uso de dados ou pesos. Não autorizam ainda instalação, importação ou execução: a F01.2 continua sujeita a revisão humana qualificada da implementação e prova de isolamento e a aprovação do âmbito de execução, conforme `AGENTS.md`. Nenhum upstream fica aprovado para integração ou redistribuição. F01.1 só pode fechar quando a auditoria e o registo de direitos/avisos das distribuições selecionadas estiverem completos; F01.3 requer a prova do contrato real depois da F01.2. A contagem da checklist não muda nesta atualização.

### Revisão técnica desta atualização

Revisão por agente — não independente, conforme exceção documental da manutenção. As alterações OpenMM anteriores foram feitas sob a reserva [#7874053431](https://github.com/croquete1/BioLab-Workbench/issues/7#issuecomment-7874053431) e a reserva complementar de estado [#7875703509](https://github.com/croquete1/BioLab-Workbench/issues/7#issuecomment-7875703509). Esta atualização Mol* foi feita sob a reserva [#7875839109](https://github.com/croquete1/BioLab-Workbench/issues/7#issuecomment-7875839109), com base `cc6abc0e11f8d80cd6ec78fe359d5b10a47b3ff0`; diffs revistos contra o HEAD anterior da PR #453. Finding Mol* delimitado por verificação in-memory do tarball, digests do registo, comparação dos ficheiros de origem, inventário de mapas e cruzamento de nomes com o lock. Não foram verificadas assinaturas, executado upstream, resolvido o lock, demonstrada proveniência de build ou apurados direitos de todos os componentes/recursos. Findings ainda abertos: divergência `librdkit`, direitos dos recursos OpenMM e Mol*, versões exatas lock→bundle, exposição na cadeia de build, source maps, composição transitiva, adequação a hardware, segurança integral e revisão/execução isolada F01.2. A decisão de candidatos para avaliação foi tomada pelo agente sob instrução expressa do proprietário no chat de 2026-12-19; não é aprovação de integração, parecer jurídico ou autorização de smoke tests. Nenhum critério foi fechado nesta atualização documental.
