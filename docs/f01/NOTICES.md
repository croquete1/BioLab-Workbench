# Avisos de licença dos componentes avaliados

Índice dos textos de licença guardados em [notices](notices/). Documenta avisos e não autoriza redistribuição.

## RDKit — textos de licença das dependências nativas observadas

Revisão técnica por agente — não independente. Base `e026f98b33e68eac7137fbb10349bee40364a9b0`, consulta documental de 2026-12-23. Os `.txt` preservam os bytes dos documentos nas revisões de origem indicadas; cada digest SHA-256 foi recalculado antes de guardar e coincide com o nome registado abaixo. Nenhum upstream foi instalado, importado ou executado.

As versões são sinais de receitas de build ou de strings de recursos das wheels PyPI RDKit cp315, conforme [o inventário existente](DISTRIBUTIONS.md). Uma versão na receita ou numa string não demonstra que código dessa dependência esteja no binário. A fonte pode apresentar opções de licença sem identificar qual foi escolhida no build. Este inventário não prova a composição, os avisos que acompanham a wheel ou a satisfação de obrigações de redistribuição.

| Componente e versão observada | Revisão de origem e texto | SHA-256 do texto | Condição documental encontrada |
|---|---|---|---|
| Boost 1.85.0, receita Conan modificada | [ab7968a0bbcf574a7859240d1d8443f58ed6f6cf — LICENSE_1_0.txt](https://github.com/boostorg/boost/blob/ab7968a0bbcf574a7859240d1d8443f58ed6f6cf/LICENSE_1_0.txt) · [cópia](notices/rdkit/LICENSE-boost-bsl-1.0.txt) | `c9bff75738922193e67fa726fa225535870d2aa1059f91452c411736284ad566` | Boost Software License 1.0. O texto não resolve direitos de alterações da receita nem prova quais bibliotecas Boost entram nas wheels. |
| Cairo 1.18.0, receita Linux | [5151edd312e0885f1d60bcfd2aa88674f1d67007 — COPYING](https://gitlab.freedesktop.org/cairo/cairo/-/blob/5151edd312e0885f1d60bcfd2aa88674f1d67007/COPYING); cópia local [`COPYING`](notices/rdkit/LICENSE-cairo-copying.txt) | `67228a9f7c5f9b67c58f556f1be178f62da4d9e2e6285318d8c74d567255abdf` | O texto permite optar por LGPL-2.1 ou MPL-1.1 para os ficheiros da implementação; a opção aplicada ao binário continua por provar. |
| Cairo 1.18.6, string Windows | [95c620da6f1d85ce261b9c6cb149a062f48e4d03 — COPYING](https://gitlab.freedesktop.org/cairo/cairo/-/blob/95c620da6f1d85ce261b9c6cb149a062f48e4d03/COPYING) | `67228a9f7c5f9b67c58f556f1be178f62da4d9e2e6285318d8c74d567255abdf` | O mesmo texto de seleção de licença da versão 1.18.0. |
| Cairo, textos das opções | [COPYING-LGPL-2.1](https://gitlab.freedesktop.org/cairo/cairo/-/blob/95c620da6f1d85ce261b9c6cb149a062f48e4d03/COPYING-LGPL-2.1) · [cópia](notices/rdkit/LICENSE-cairo-lgpl-2.1.txt) · [COPYING-MPL-1.1](https://gitlab.freedesktop.org/cairo/cairo/-/blob/95c620da6f1d85ce261b9c6cb149a062f48e4d03/COPYING-MPL-1.1) · [cópia](notices/rdkit/LICENSE-cairo-mpl-1.1.txt) | `9e9e8608c4cdda51a78cc3a385f4ec9a2e4c96d5ecad74ac8bca5fca3e563b7d` · `53692a2ed6c6a2c6ec9b32dd0b820dfae91e0a1fcdf625ca9ed0bdf8705fcc4f` | São dois textos alternativos; não os tratar como prova de que ambos foram escolhidos ou incluídos. |
| FreeType 2.13.2, receita Linux | [920c5502cc3ddda88f6c7d85ee834ac611bb11cc — FTL.TXT](https://github.com/freetype/freetype/blob/920c5502cc3ddda88f6c7d85ee834ac611bb11cc/docs/FTL.TXT) · [cópia](notices/rdkit/LICENSE-freetype-ftl-2.13.2.txt) | `08c135755dd589039470f1fdbb400daaabaaa50d0b366d19cebff4d22986baa1` | Texto FTL da revisão. O build não prova escolha FTL. |
| FreeType 2.15.0, string Windows | [37515cf56ba3349656049edbed89ffc6f6466f2d — FTL.TXT](https://github.com/freetype/freetype/blob/37515cf56ba3349656049edbed89ffc6f6466f2d/docs/FTL.TXT) · [cópia](notices/rdkit/LICENSE-freetype-ftl-2.15.0.txt) | `5a5ee54c5001bbad1cdc1a57cc3dd4c42199b2da09d39c7ee41fab002d02967f` | Texto FTL da revisão 2.15.0. |
| FreeType, alternativa GPLv2 | [GPLv2.TXT 2.13.2](https://github.com/freetype/freetype/blob/920c5502cc3ddda88f6c7d85ee834ac611bb11cc/docs/GPLv2.TXT) · [GPLv2.TXT 2.15.0](https://github.com/freetype/freetype/blob/37515cf56ba3349656049edbed89ffc6f6466f2d/docs/GPLv2.TXT) · [cópia](notices/rdkit/LICENSE-freetype-gplv2.txt) | `c4120c6752c910c299e3bd9cb3a46ff262c268303ca2069b61f92f10a5656c18` | O texto GPLv2 também existe nas duas origens; não atribuir esta opção ao artefacto sem prova do build. |
| pixman 0.43.4, receita Linux | [28417ff5bdc65744f18e7caff9c54e6dd6d94cc6 — COPYING](https://gitlab.freedesktop.org/pixman/pixman/-/blob/28417ff5bdc65744f18e7caff9c54e6dd6d94cc6/COPYING) · [cópia](notices/rdkit/LICENSE-pixman-mit.txt) | `fac9270f0987b96ff4533fca3548c633e02083cbba4a0172a3b149b2e4019793` | MIT. |
| pixman 0.46.4, string Windows | [3f63e263be9e7c17962918f9372600b5668b6856 — COPYING](https://gitlab.freedesktop.org/pixman/pixman/-/blob/3f63e263be9e7c17962918f9372600b5668b6856/COPYING) | `fac9270f0987b96ff4533fca3548c633e02083cbba4a0172a3b149b2e4019793` | MIT; texto idêntico ao da versão 0.43.4. |
| Fontconfig 2.15.0, receita Linux | [00fbdb00e3efafbde7cac84d70678ff87dbed866 — COPYING](https://gitlab.freedesktop.org/fontconfig/fontconfig/-/blob/00fbdb00e3efafbde7cac84d70678ff87dbed866/COPYING) · [cópia](notices/rdkit/LICENSE-fontconfig-copying.txt) | `51a51aa9823704fd90bccc616cdd17ebabb5b2b3e9cbde886ca02c7002288067` | O ficheiro contém permissões e avisos de vários autores/componentes; o rótulo MIT do pacote não reduz o texto agregado. |
| Fontconfig 2.17.1, string Windows | [908149a10cc221f78c075c570a9e2e6b7d39496e — COPYING](https://gitlab.freedesktop.org/fontconfig/fontconfig/-/blob/908149a10cc221f78c075c570a9e2e6b7d39496e/COPYING) | `51a51aa9823704fd90bccc616cdd17ebabb5b2b3e9cbde886ca02c7002288067` | O texto completo é idêntico ao da versão 2.15.0. |
| bzip2 1.0.8, string Windows | [75a94bea3918e612b879d6a11ca64b8689526147 — LICENSE](https://sourceware.org/git/?p=bzip2.git;a=blob_plain;f=LICENSE;hb=75a94bea3918e612b879d6a11ca64b8689526147) · [cópia](notices/rdkit/LICENSE-bzip2-1.0.8.txt) | `c6dbbf828498be844a89eaa3b84adbab3199e342eb5cb2ed2f0d4ba7ec0f38a3` | Preservar o texto e as suas condições específicas; não substituir por um identificador SPDX genérico. |
| Brotli 1.2.1, receita e strings Windows | [db24a98aed38a16de78cc05ca15cdd8dc2a0d92d — LICENSE](https://github.com/google/brotli/blob/db24a98aed38a16de78cc05ca15cdd8dc2a0d92d/LICENSE) · [cópia](notices/rdkit/LICENSE-brotli-1.2.1.txt) | `3d180008e36922a4e8daec11c34c7af264fed5962d07924aea928c38e8663c94` | MIT; conservar aviso de copyright e autorização em todas as cópias ou partes substanciais. O texto não prova inclusão no binário. |
| Expat 2.10.0, string Windows; 2.7.5 no grafo Conan | [a70841d9ffa64ddde29ab824ed6305035ebe4c47 — expat/COPYING](https://github.com/libexpat/libexpat/blob/a70841d9ffa64ddde29ab824ed6305035ebe4c47/expat/COPYING) · [cópia](notices/rdkit/LICENSE-expat-2.10.0.txt) | `31b15de82aa19a845156169a17a5488bf597e561b2c318d159ed583139b25e87` | MIT; conservar avisos de copyright e autorização. O texto coincide com o aviso observado para 2.7.5; não identifica qual código foi ligado. |
| zlib 1.4, grafo Conan | [99623ef7097352da7993ba614161fd6a311e046e — LICENSE](https://github.com/madler/zlib/blob/99623ef7097352da7993ba614161fd6a311e046e/LICENSE) · [cópia](notices/rdkit/LICENSE-zlib-1.4.txt) | `e32ff4e00d9d94930537635291da39e7e612703334bf6fde8c7f1686fe8a45a2` | zlib; preservar a origem, identificar alterações no código-fonte alterado e conservar o aviso na distribuição de fonte. |
| libpng 1.6.59, string Windows | [cd952f49f95bb27154ae77dbb103032d95f6e580 — LICENSE](https://github.com/pnggroup/libpng/blob/cd952f49f95bb27154ae77dbb103032d95f6e580/LICENSE) · [cópia](notices/rdkit/LICENSE-libpng-1.6.59.txt) | `bdb0a645ea18c60507d0368379b1ac5474b92255fcc2d115e07486a7672ba526` | PNG Reference Library License v2; conservar avisos, não falsear origem e marcar versões-fonte alteradas. |

Os textos completos estão em [rdkit/](notices/rdkit/). A cópia Fontconfig preserva os avisos agregados; o diretório usa `-text` para impedir normalização dos bytes.

### Runtime Microsoft observado na wheel Windows

A tabela de dependências em [DISTRIBUTIONS.md](DISTRIBUTIONS.md) identifica o DLL `msvcp140-19e7201c25bff372ad918022fb62814a.dll`, com `FileVersion` 14.44.35230.0. A documentação da [redistribuição Visual C++](https://learn.microsoft.com/en-us/cpp/windows/redistributing-visual-cpp-files) limita a distribuição do pacote, merge modules e DLLs individuais a utilizadores licenciados e aos termos aplicáveis. A [lista REDIST do Visual Studio 2022](https://learn.microsoft.com/en-us/visualstudio/releases/2022/redistribution) permite, sob os termos de uma cópia validamente licenciada, distribuir sem modificação ficheiros na árvore `VC\redist`. A [FAQ de versões](https://learn.microsoft.com/en-us/lifecycle/faq/visual-c-faq) associa a família 14.44 a V143 e ao Visual Studio 2022 v17.14, mas lista 14.44.35211 como a versão de runtime aí fornecida; não prova a origem nem a identidade por bytes da DLL 14.44.35230 observada.

Continuam por obter o caminho e hash do DLL de origem permitido, a correspondência binária com o membro da wheel e evidência da licença/termos do produtor e distribuidor concretos. Não inferir direito de redistribuição da presença do DLL, de uma versão de ficheiro ou da imagem do runner. Esta revisão documental não é parecer jurídico nem autoriza distribuição.

**Estado:** os quatro textos acrescentados vêm da revisão de origem indicada e fecham a lacuna de cópia destes avisos já inventariados. Isto não completa o inventário de dependências nem demonstra que qualquer componente esteja presente ou ausente nas wheels. Continuam sem prova a composição efetiva, o fecho de código estaticamente ligado, as opções escolhidas de Cairo/FreeType, avisos empacotados, direitos de alterações do Boost, aplicabilidade dos avisos Fontconfig e condições contratuais Microsoft. As wheels RDKit permanecem excluídas de redistribuição conforme a decisão já aprovada; nenhuma execução ou distribuição nova é autorizada.

## Mol* 5.14.0 — avisos dos componentes atribuídos ao perfil JS/CSS

Índice de pacotes: [`f01-viewer-notices.json`](data/f01-viewer-notices.json), SHA-256 `326553c729c4ed1b67c7b0e9bd6da1e1320e853d5af55e50ac6f499bfe4958ab` do blob Git com LF.
Os ficheiros `.txt` reproduzem bytes completos dos avisos do tarball. Para cada um dos 26 conteúdos, confirmou-se o tamanho comprimido e o SRI do tarball npm, a identidade e versão em `package.json`, o caminho regular e o SHA-256 do aviso. Os 78 registos foram agrupados pelo digest fixado. Nenhum pacote foi instalado, importado ou executado.
Os 78 pacotes atribuídos referem-se ao perfil de fontes conhecido. A composição de uma futura compilação continua sujeita a metafile e artefactos reais atestados.
Este conjunto documenta avisos; não é parecer jurídico, prova de composição final ou autorização de redistribuição.

| SHA-256 | Licença declarada | Pacotes | Texto |
|---|---|---:|---|
| `05811400116ed61f1a7693b78fe8ca6598c155a12f3978e609db4df648a4cb3d` | `MIT` | 2 | [`NOTICE-05811400116ed61f1a7693b78fe8ca6598c155a12f3978e609db4df648a4cb3d.txt`](notices/viewer/NOTICE-05811400116ed61f1a7693b78fe8ca6598c155a12f3978e609db4df648a4cb3d.txt) |
| `210b19e543130388c68654b7497e967119ce17145f66ab7d85688fbd70f08751` | `0BSD` | 1 | [`NOTICE-210b19e543130388c68654b7497e967119ce17145f66ab7d85688fbd70f08751.txt`](notices/viewer/NOTICE-210b19e543130388c68654b7497e967119ce17145f66ab7d85688fbd70f08751.txt) |
| `395c95f20598da653ff1eb1cb9d74947c7fac689697147f1d192fd0242a0e635` | `MIT` | 1 | [`NOTICE-395c95f20598da653ff1eb1cb9d74947c7fac689697147f1d192fd0242a0e635.txt`](notices/viewer/NOTICE-395c95f20598da653ff1eb1cb9d74947c7fac689697147f1d192fd0242a0e635.txt) |
| `413654b0a78b98661dce96d2aff2e4d075603d220b8483e28b1aa010ccc138b4` | `MIT` | 1 | [`NOTICE-413654b0a78b98661dce96d2aff2e4d075603d220b8483e28b1aa010ccc138b4.txt`](notices/viewer/NOTICE-413654b0a78b98661dce96d2aff2e4d075603d220b8483e28b1aa010ccc138b4.txt) |
| `52412d7bc7ce4157ea628bbaacb8829e0a9cb3c58f57f99176126bc8cf2bfc85` | `MIT` | 3 | [`NOTICE-52412d7bc7ce4157ea628bbaacb8829e0a9cb3c58f57f99176126bc8cf2bfc85.txt`](notices/viewer/NOTICE-52412d7bc7ce4157ea628bbaacb8829e0a9cb3c58f57f99176126bc8cf2bfc85.txt) |
| `52f370a37c4d388559a2e7743e16300ec6cf570f1a3f47ce39b05a0c11041352` | `MIT` | 1 | [`NOTICE-52f370a37c4d388559a2e7743e16300ec6cf570f1a3f47ce39b05a0c11041352.txt`](notices/viewer/NOTICE-52f370a37c4d388559a2e7743e16300ec6cf570f1a3f47ce39b05a0c11041352.txt) |
| `536804b3adbff17dbbb9ed0d2bf9655b78f07640278581e37e3d7475282d5e61` | `MIT` | 5 | [`NOTICE-536804b3adbff17dbbb9ed0d2bf9655b78f07640278581e37e3d7475282d5e61.txt`](notices/viewer/NOTICE-536804b3adbff17dbbb9ed0d2bf9655b78f07640278581e37e3d7475282d5e61.txt) |
| `5c932d88256b4ab958f64a856fa48e8bd1f55bc1d96b8149c65689e0c61789d3` | `MIT` | 2 | [`NOTICE-5c932d88256b4ab958f64a856fa48e8bd1f55bc1d96b8149c65689e0c61789d3.txt`](notices/viewer/NOTICE-5c932d88256b4ab958f64a856fa48e8bd1f55bc1d96b8149c65689e0c61789d3.txt) |
| `5d0698266086f217bb11ea0499d33453e401fe479fb9126ad04e625e63d3557b` | `MIT` | 1 | [`NOTICE-5d0698266086f217bb11ea0499d33453e401fe479fb9126ad04e625e63d3557b.txt`](notices/viewer/NOTICE-5d0698266086f217bb11ea0499d33453e401fe479fb9126ad04e625e63d3557b.txt) |
| `63cb98b3f6abfb3c3592c16f88253c1bdc834087bf52671e8ce5609e4eb693cf` | `MIT` | 4 | [`NOTICE-63cb98b3f6abfb3c3592c16f88253c1bdc834087bf52671e8ce5609e4eb693cf.txt`](notices/viewer/NOTICE-63cb98b3f6abfb3c3592c16f88253c1bdc834087bf52671e8ce5609e4eb693cf.txt) |
| `6c03fd41cfd7c92d8aa8a2fa521b94b2683f059123281dcf921ddea9216b6254` | `MIT` | 1 | [`NOTICE-6c03fd41cfd7c92d8aa8a2fa521b94b2683f059123281dcf921ddea9216b6254.txt`](notices/viewer/NOTICE-6c03fd41cfd7c92d8aa8a2fa521b94b2683f059123281dcf921ddea9216b6254.txt) |
| `784fd7232e106901065a329b285ff9ba9ad98ff08ac1932b45b53a0b954974c5` | `MIT` | 1 | [`NOTICE-784fd7232e106901065a329b285ff9ba9ad98ff08ac1932b45b53a0b954974c5.txt`](notices/viewer/NOTICE-784fd7232e106901065a329b285ff9ba9ad98ff08ac1932b45b53a0b954974c5.txt) |
| `807a88522a850092aece49486207c17c313c4d5708ac276524840fe1caa0b0fa` | `MIT` | 1 | [`NOTICE-807a88522a850092aece49486207c17c313c4d5708ac276524840fe1caa0b0fa.txt`](notices/viewer/NOTICE-807a88522a850092aece49486207c17c313c4d5708ac276524840fe1caa0b0fa.txt) |
| `81c407ac717813b0e3795402960e04003c7bba8ba59b621624707028531c9ade` | `Apache-2.0` | 1 | [`NOTICE-81c407ac717813b0e3795402960e04003c7bba8ba59b621624707028531c9ade.txt`](notices/viewer/NOTICE-81c407ac717813b0e3795402960e04003c7bba8ba59b621624707028531c9ade.txt) |
| `82974dbf2639d13edab95c32ed9cb6c0867ede272cd2e07ce47ce8548fe55c05` | `MIT` | 1 | [`NOTICE-82974dbf2639d13edab95c32ed9cb6c0867ede272cd2e07ce47ce8548fe55c05.txt`](notices/viewer/NOTICE-82974dbf2639d13edab95c32ed9cb6c0867ede272cd2e07ce47ce8548fe55c05.txt) |
| `896c9fd6b5fc48ac31800b9d29a6e3ffcb0c2d534ed077ebfa5c2fa388cc38b7` | `MIT` | 1 | [`NOTICE-896c9fd6b5fc48ac31800b9d29a6e3ffcb0c2d534ed077ebfa5c2fa388cc38b7.txt`](notices/viewer/NOTICE-896c9fd6b5fc48ac31800b9d29a6e3ffcb0c2d534ed077ebfa5c2fa388cc38b7.txt) |
| `8a505a21f380e0eace06a8071900fce03dc93da017b01cb42853ffb97fc67be3` | `MIT` | 1 | [`NOTICE-8a505a21f380e0eace06a8071900fce03dc93da017b01cb42853ffb97fc67be3.txt`](notices/viewer/NOTICE-8a505a21f380e0eace06a8071900fce03dc93da017b01cb42853ffb97fc67be3.txt) |
| `8f0bab26b1edc2caedf89b889ef80305d660d876d240fba8ffb26b7acdfeab18` | `MIT` | 1 | [`NOTICE-8f0bab26b1edc2caedf89b889ef80305d660d876d240fba8ffb26b7acdfeab18.txt`](notices/viewer/NOTICE-8f0bab26b1edc2caedf89b889ef80305d660d876d240fba8ffb26b7acdfeab18.txt) |
| `97af7428f93afbab9bf79cd09254da1357161794f4255eb1b4599f04dd2d2e7c` | `MIT` | 1 | [`NOTICE-97af7428f93afbab9bf79cd09254da1357161794f4255eb1b4599f04dd2d2e7c.txt`](notices/viewer/NOTICE-97af7428f93afbab9bf79cd09254da1357161794f4255eb1b4599f04dd2d2e7c.txt) |
| `9f084fac69d8cf1e6ce983ba5a3499c7695ed74a26ec625c38f0fd19fddd5e10` | `MIT` | 2 | [`NOTICE-9f084fac69d8cf1e6ce983ba5a3499c7695ed74a26ec625c38f0fd19fddd5e10.txt`](notices/viewer/NOTICE-9f084fac69d8cf1e6ce983ba5a3499c7695ed74a26ec625c38f0fd19fddd5e10.txt) |
| `b6d1a4e1831b177acc96f22a817d4f0f4c18419355badc3125754445fc69e3a7` | `MIT` | 1 | [`NOTICE-b6d1a4e1831b177acc96f22a817d4f0f4c18419355badc3125754445fc69e3a7.txt`](notices/viewer/NOTICE-b6d1a4e1831b177acc96f22a817d4f0f4c18419355badc3125754445fc69e3a7.txt) |
| `ca4662cb5d1b738fbe5350c0d5485ba11773b4b7208974082ae6e129a52d631d` | `MIT` | 4 | [`NOTICE-ca4662cb5d1b738fbe5350c0d5485ba11773b4b7208974082ae6e129a52d631d.txt`](notices/viewer/NOTICE-ca4662cb5d1b738fbe5350c0d5485ba11773b4b7208974082ae6e129a52d631d.txt) |
| `dc6d4961d8b6ee747231582ae9c53ce1d66bf76bc9f5a28f554c0e97210953bf` | `ISC` | 1 | [`NOTICE-dc6d4961d8b6ee747231582ae9c53ce1d66bf76bc9f5a28f554c0e97210953bf.txt`](notices/viewer/NOTICE-dc6d4961d8b6ee747231582ae9c53ce1d66bf76bc9f5a28f554c0e97210953bf.txt) |
| `dd1081884a92952802f4803110a6bb543acea9a814c786d58605b4c1219b5ebb` | `MIT` | 38 | [`NOTICE-dd1081884a92952802f4803110a6bb543acea9a814c786d58605b4c1219b5ebb.txt`](notices/viewer/NOTICE-dd1081884a92952802f4803110a6bb543acea9a814c786d58605b4c1219b5ebb.txt) |
| `e18cf5173e928f808f0cd208097fee8fbec9d28fc0255213938e4c559e29ff58` | `MIT` | 1 | [`NOTICE-e18cf5173e928f808f0cd208097fee8fbec9d28fc0255213938e4c559e29ff58.txt`](notices/viewer/NOTICE-e18cf5173e928f808f0cd208097fee8fbec9d28fc0255213938e4c559e29ff58.txt) |
| `f6196c64e144f9a6fa9154c3a80bc8b89615a9567934b83a8951879f06ba2aef` | `MIT` | 1 | [`NOTICE-f6196c64e144f9a6fa9154c3a80bc8b89615a9567934b83a8951879f06ba2aef.txt`](notices/viewer/NOTICE-f6196c64e144f9a6fa9154c3a80bc8b89615a9567934b83a8951879f06ba2aef.txt) |

### Pacotes e caminhos

| Pacote | Aviso no tarball | SHA-256 do texto |
|---|---|---|
| `unified@11.0.5` | `package/license` | `05811400116ed61f1a7693b78fe8ca6598c155a12f3978e609db4df648a4cb3d` |
| `vfile@6.0.3` | `package/license` | `05811400116ed61f1a7693b78fe8ca6598c155a12f3978e609db4df648a4cb3d` |
| `tslib@2.9.1` | `package/LICENSE.txt` | `210b19e543130388c68654b7497e967119ce17145f66ab7d85688fbd70f08751` |
| `inline-style-parser@0.2.9` | `package/LICENSE` | `395c95f20598da653ff1eb1cb9d74947c7fac689697147f1d192fd0242a0e635` |
| `remark-parse@11.0.0` | `package/license` | `413654b0a78b98661dce96d2aff2e4d075603d220b8483e28b1aa010ccc138b4` |
| `react@18.3.1` | `package/LICENSE` | `52412d7bc7ce4157ea628bbaacb8829e0a9cb3c58f57f99176126bc8cf2bfc85` |
| `react-dom@18.3.1` | `package/LICENSE` | `52412d7bc7ce4157ea628bbaacb8829e0a9cb3c58f57f99176126bc8cf2bfc85` |
| `scheduler@0.23.2` | `package/LICENSE` | `52412d7bc7ce4157ea628bbaacb8829e0a9cb3c58f57f99176126bc8cf2bfc85` |
| `io-ts@2.2.22` | `package/LICENSE` | `52f370a37c4d388559a2e7743e16300ec6cf570f1a3f47ce39b05a0c11041352` |
| `estree-util-is-identifier-name@3.0.0` | `package/license` | `536804b3adbff17dbbb9ed0d2bf9655b78f07640278581e37e3d7475282d5e61` |
| `micromark-extension-gfm@3.0.0` | `package/license` | `536804b3adbff17dbbb9ed0d2bf9655b78f07640278581e37e3d7475282d5e61` |
| `micromark-extension-gfm-autolink-literal@2.1.0` | `package/license` | `536804b3adbff17dbbb9ed0d2bf9655b78f07640278581e37e3d7475282d5e61` |
| `micromark-extension-gfm-strikethrough@2.1.0` | `package/license` | `536804b3adbff17dbbb9ed0d2bf9655b78f07640278581e37e3d7475282d5e61` |
| `micromark-extension-gfm-task-list-item@2.1.0` | `package/license` | `536804b3adbff17dbbb9ed0d2bf9655b78f07640278581e37e3d7475282d5e61` |
| `is-plain-obj@4.1.0` | `package/license` | `5c932d88256b4ab958f64a856fa48e8bd1f55bc1d96b8149c65689e0c61789d3` |
| `mdast-util-find-and-replace/node_modules/escape-string-regexp@5.0.0` | `package/license` | `5c932d88256b4ab958f64a856fa48e8bd1f55bc1d96b8149c65689e0c61789d3` |
| `property-information@7.2.0` | `package/license` | `5d0698266086f217bb11ea0499d33453e401fe479fb9126ad04e625e63d3557b` |
| `bail@2.0.2` | `package/license` | `63cb98b3f6abfb3c3592c16f88253c1bdc834087bf52671e8ce5609e4eb693cf` |
| `ccount@2.0.1` | `package/license` | `63cb98b3f6abfb3c3592c16f88253c1bdc834087bf52671e8ce5609e4eb693cf` |
| `mdast-util-to-string@4.0.0` | `package/license` | `63cb98b3f6abfb3c3592c16f88253c1bdc834087bf52671e8ce5609e4eb693cf` |
| `unist-util-position@5.0.0` | `package/license` | `63cb98b3f6abfb3c3592c16f88253c1bdc834087bf52671e8ce5609e4eb693cf` |
| `trough@2.2.0` | `package/license` | `6c03fd41cfd7c92d8aa8a2fa521b94b2683f059123281dcf921ddea9216b6254` |
| `immutable@5.2.1` | `package/LICENSE` | `784fd7232e106901065a329b285ff9ba9ad98ff08ac1932b45b53a0b954974c5` |
| `micromark-extension-gfm-footnote@2.1.0` | `package/license` | `807a88522a850092aece49486207c17c313c4d5708ac276524840fe1caa0b0fa` |
| `rxjs@7.8.2` | `package/LICENSE.txt` | `81c407ac717813b0e3795402960e04003c7bba8ba59b621624707028531c9ade` |
| `unist-util-is@6.0.1` | `package/license` | `82974dbf2639d13edab95c32ed9cb6c0867ede272cd2e07ce47ce8548fe55c05` |
| `style-to-object@2.0.2` | `package/LICENSE` | `896c9fd6b5fc48ac31800b9d29a6e3ffcb0c2d534ed077ebfa5c2fa388cc38b7` |
| `fp-ts@2.16.11` | `package/LICENSE` | `8a505a21f380e0eace06a8071900fce03dc93da017b01cb42853ffb97fc67be3` |
| `mutative@1.3.0` | `package/LICENSE` | `8f0bab26b1edc2caedf89b889ef80305d660d876d240fba8ffb26b7acdfeab18` |
| `extend@3.0.2` | `package/LICENSE` | `97af7428f93afbab9bf79cd09254da1357161794f4255eb1b4599f04dd2d2e7c` |
| `longest-streak@3.1.0` | `package/license` | `9f084fac69d8cf1e6ce983ba5a3499c7695ed74a26ec625c38f0fd19fddd5e10` |
| `trim-lines@3.0.1` | `package/license` | `9f084fac69d8cf1e6ce983ba5a3499c7695ed74a26ec625c38f0fd19fddd5e10` |
| `mdast-util-phrasing@4.1.0` | `package/license` | `b6d1a4e1831b177acc96f22a817d4f0f4c18419355badc3125754445fc69e3a7` |
| `comma-separated-tokens@2.0.3` | `package/license` | `ca4662cb5d1b738fbe5350c0d5485ba11773b4b7208974082ae6e129a52d631d` |
| `hast-util-whitespace@3.0.0` | `package/license` | `ca4662cb5d1b738fbe5350c0d5485ba11773b4b7208974082ae6e129a52d631d` |
| `space-separated-tokens@2.0.2` | `package/license` | `ca4662cb5d1b738fbe5350c0d5485ba11773b4b7208974082ae6e129a52d631d` |
| `unist-util-stringify-position@4.0.0` | `package/license` | `ca4662cb5d1b738fbe5350c0d5485ba11773b4b7208974082ae6e129a52d631d` |
| `@ungap/structured-clone@1.4.0` | `package/LICENSE` | `dc6d4961d8b6ee747231582ae9c53ce1d66bf76bc9f5a28f554c0e97210953bf` |
| `decode-named-character-reference@1.3.0` | `package/license` | `dd1081884a92952802f4803110a6bb543acea9a814c786d58605b4c1219b5ebb` |
| `hast-util-to-jsx-runtime@2.3.7` | `package/license` | `dd1081884a92952802f4803110a6bb543acea9a814c786d58605b4c1219b5ebb` |
| `markdown-table@3.1.0` | `package/license` | `dd1081884a92952802f4803110a6bb543acea9a814c786d58605b4c1219b5ebb` |
| `mdast-util-find-and-replace@3.0.5` | `package/license` | `dd1081884a92952802f4803110a6bb543acea9a814c786d58605b4c1219b5ebb` |
| `mdast-util-from-markdown@2.1.0` | `package/license` | `dd1081884a92952802f4803110a6bb543acea9a814c786d58605b4c1219b5ebb` |
| `mdast-util-gfm@3.1.0` | `package/license` | `dd1081884a92952802f4803110a6bb543acea9a814c786d58605b4c1219b5ebb` |
| `mdast-util-gfm-autolink-literal@2.1.2` | `package/license` | `dd1081884a92952802f4803110a6bb543acea9a814c786d58605b4c1219b5ebb` |
| `mdast-util-gfm-footnote@2.1.0` | `package/license` | `dd1081884a92952802f4803110a6bb543acea9a814c786d58605b4c1219b5ebb` |
| `mdast-util-gfm-strikethrough@2.0.1` | `package/license` | `dd1081884a92952802f4803110a6bb543acea9a814c786d58605b4c1219b5ebb` |
| `mdast-util-gfm-table@2.0.1` | `package/license` | `dd1081884a92952802f4803110a6bb543acea9a814c786d58605b4c1219b5ebb` |
| `mdast-util-gfm-task-list-item@2.0.1` | `package/license` | `dd1081884a92952802f4803110a6bb543acea9a814c786d58605b4c1219b5ebb` |
| `mdast-util-to-hast@13.2.2` | `package/license` | `dd1081884a92952802f4803110a6bb543acea9a814c786d58605b4c1219b5ebb` |
| `mdast-util-to-markdown@2.2.6` | `package/license` | `dd1081884a92952802f4803110a6bb543acea9a814c786d58605b4c1219b5ebb` |
| `micromark@4.0.3` | `package/license` | `dd1081884a92952802f4803110a6bb543acea9a814c786d58605b4c1219b5ebb` |
| `micromark-core-commonmark@2.0.4` | `package/license` | `dd1081884a92952802f4803110a6bb543acea9a814c786d58605b4c1219b5ebb` |
| `micromark-extension-gfm-table@2.1.2` | `package/license` | `dd1081884a92952802f4803110a6bb543acea9a814c786d58605b4c1219b5ebb` |
| `micromark-factory-destination@2.0.1` | `package/license` | `dd1081884a92952802f4803110a6bb543acea9a814c786d58605b4c1219b5ebb` |
| `micromark-factory-label@2.0.1` | `package/license` | `dd1081884a92952802f4803110a6bb543acea9a814c786d58605b4c1219b5ebb` |
| `micromark-factory-space@2.1.0` | `package/license` | `dd1081884a92952802f4803110a6bb543acea9a814c786d58605b4c1219b5ebb` |
| `micromark-factory-title@2.0.1` | `package/license` | `dd1081884a92952802f4803110a6bb543acea9a814c786d58605b4c1219b5ebb` |
| `micromark-factory-whitespace@2.0.1` | `package/license` | `dd1081884a92952802f4803110a6bb543acea9a814c786d58605b4c1219b5ebb` |
| `micromark-util-character@2.1.1` | `package/license` | `dd1081884a92952802f4803110a6bb543acea9a814c786d58605b4c1219b5ebb` |
| `micromark-util-chunked@2.0.1` | `package/license` | `dd1081884a92952802f4803110a6bb543acea9a814c786d58605b4c1219b5ebb` |
| `micromark-util-classify-character@2.0.1` | `package/license` | `dd1081884a92952802f4803110a6bb543acea9a814c786d58605b4c1219b5ebb` |
| `micromark-util-combine-extensions@2.0.1` | `package/license` | `dd1081884a92952802f4803110a6bb543acea9a814c786d58605b4c1219b5ebb` |
| `micromark-util-decode-numeric-character-reference@2.0.2` | `package/license` | `dd1081884a92952802f4803110a6bb543acea9a814c786d58605b4c1219b5ebb` |
| `micromark-util-decode-string@2.0.1` | `package/license` | `dd1081884a92952802f4803110a6bb543acea9a814c786d58605b4c1219b5ebb` |
| `micromark-util-edit-map@1.0.0` | `package/license` | `dd1081884a92952802f4803110a6bb543acea9a814c786d58605b4c1219b5ebb` |
| `micromark-util-html-tag-name@2.0.1` | `package/license` | `dd1081884a92952802f4803110a6bb543acea9a814c786d58605b4c1219b5ebb` |
| `micromark-util-normalize-identifier@2.0.1` | `package/license` | `dd1081884a92952802f4803110a6bb543acea9a814c786d58605b4c1219b5ebb` |
| `micromark-util-resolve-all@2.0.1` | `package/license` | `dd1081884a92952802f4803110a6bb543acea9a814c786d58605b4c1219b5ebb` |
| `micromark-util-sanitize-uri@2.0.1` | `package/license` | `dd1081884a92952802f4803110a6bb543acea9a814c786d58605b4c1219b5ebb` |
| `micromark-util-subtokenize@2.1.0` | `package/license` | `dd1081884a92952802f4803110a6bb543acea9a814c786d58605b4c1219b5ebb` |
| `remark-gfm@4.0.1` | `package/license` | `dd1081884a92952802f4803110a6bb543acea9a814c786d58605b4c1219b5ebb` |
| `remark-rehype@11.1.2` | `package/license` | `dd1081884a92952802f4803110a6bb543acea9a814c786d58605b4c1219b5ebb` |
| `unist-util-visit@5.2.0` | `package/license` | `dd1081884a92952802f4803110a6bb543acea9a814c786d58605b4c1219b5ebb` |
| `unist-util-visit-parents@6.1.0` | `package/license` | `dd1081884a92952802f4803110a6bb543acea9a814c786d58605b4c1219b5ebb` |
| `vfile-message@4.0.4` | `package/license` | `dd1081884a92952802f4803110a6bb543acea9a814c786d58605b4c1219b5ebb` |
| `html-url-attributes@3.0.1` | `package/license` | `e18cf5173e928f808f0cd208097fee8fbec9d28fc0255213938e4c559e29ff58` |
| `react-markdown@10.1.0` | `package/license` | `f6196c64e144f9a6fa9154c3a80bc8b89615a9567934b83a8951879f06ba2aef` |
