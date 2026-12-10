# BioLab Compute Hub — dossier de decisão F13.1

**Estado:** levantamento preliminar, sem aprovação de integração. **Consulta:** 2026-12-09.
**Referência:** [roadmap F13](ROADMAP.md), [AGENTS.md](../AGENTS.md), [issue #83](https://github.com/croquete1/BioLab-Workbench/issues/83).

A F13 prevê uma interface própria para componentes oficiais, quando a integração for licenciada, autorizada e validada. A possibilidade técnica de comunicar com um cliente não demonstra que o BioLab possa redistribuí-lo, controlar o trabalho recebido ou aplicar a sua política científica. Nenhum componente foi obtido, instalado ou executado neste levantamento. As páginas públicas abaixo são mutáveis; a consulta não fixa uma release nem comprova direitos de distribuição de todos os artefactos.

## Fontes primárias e observações

| Plataforma | Fonte oficial consultada | Evidência inicial | Lacuna |
|---|---|---|---|
| Folding@home | [Guia v8.5](https://www.foldingathome.org/guides/v8-5), [repositório Bastet](https://github.com/FoldingAtHome/fah-client-bastet), [manifesto do cliente](https://github.com/FoldingAtHome/fah-client-bastet/blob/master/package.json) | Cliente e interface Web Control distintos; seleção de recursos e controlo pelo cliente oficial; manifesto consultado declara GPL-3.0-or-later | Fixar release/commit, verificar licença de cada componente, binários, dependências, avisos e termos aplicáveis; confirmar interface suportada para aplicações externas |
| Folding@home | [Regras](https://www.foldingathome.org/faq/rules), [privacidade](https://www.foldingathome.org/about/privacy) | Consentimento do proprietário, participação transparente, restrições de manipulação da atribuição e tratamento de metadados do participante | Confirmar termos específicos da distribuição e do controlo por terceiros, âmbito de tarefas elegíveis e mecanismo de consentimento verificável |
| BOINC | [Desenvolvimento](https://boinc.berkeley.edu/develop.php), [repositório](https://github.com/BOINC/boinc), [licença do código](https://github.com/BOINC/boinc/wiki/SourceCodeGit), [controlo de acesso](https://boinc.berkeley.edu/gui_rpc.php) | Cliente, GUI e serviços comunicam por RPC; documentação identifica LGPL-3.0-or-later para o código; o repositório identifica também GPL-3.0. O acesso local tem mecanismo próprio de autenticação | Fixar versão, rever licença por componente e pacote, comprovar contrato GUI RPC suportado e fronteiras de acesso em ambos os SO. Não presumir que o cliente ou as aplicações dos projetos partilham a mesma licença |
| Rosetta@home | [Página do projeto](https://boinc.bakerlab.org/), [regras e políticas](https://boinc.bakerlab.org/info.php) | Projeto separado que utiliza BOINC; declara políticas próprias e não garante o âmbito ou segurança dos restantes projetos BOINC | Rever termos, aplicações, âmbito de trabalho, direitos e mecanismo de seleção/recusa de tarefas individualmente |
| World Community Grid | [Termos de utilização](https://worldcommunitygrid.org/endUser.t), [atualização dos termos e privacidade](https://worldcommunitygrid.org/about_us/article.s?articleId=737) | Participação e software necessário sujeitos a termos e licenças próprios; exigência de dispositivo próprio ou consentido; restrições à reprodução de conteúdo do site | Rever termos vigentes, privacidade, direitos de cada aplicação e projeto e condições de integração antes de qualquer decisão |

A documentação BOINC não constitui autorização de adesão automática aos seus projetos. A disponibilidade pública de código não constitui autorização de uso de marcas, redistribuição de binários, recolha de dados ou operação de uma conta em nome de terceiros.

## Fotografia de proveniência fixada — 2026-12-09

Consulta pela API GitHub dos três repositórios oficiais. Os SHAs abaixo fixam os documentos examinados, **não releases escolhidas para instalação**. Não foram obtidos binários, dependências ou código para execução.

| Componente | Commit observado | Versão declarada | Evidência primária |
|---|---|---|---|
| Folding@home backend | [7c4363ae7981ece320047e26200fc244442a91bf](https://github.com/FoldingAtHome/fah-client-bastet/tree/7c4363ae7981ece320047e26200fc244442a91bf) (master) | 8.5.7 no manifesto; não prova release | [package.json](https://github.com/FoldingAtHome/fah-client-bastet/blob/7c4363ae7981ece320047e26200fc244442a91bf/package.json), blob 761537d804c79b4de335d459e6d76b8e78d0873b; [LICENSE](https://github.com/FoldingAtHome/fah-client-bastet/blob/7c4363ae7981ece320047e26200fc244442a91bf/LICENSE), blob f288702d2fa16d3cdf0035b15a9fcbc552cd88e7 |
| Folding@home Web Control | [c54888af2a261d79270a390f289a4972965cedb4](https://github.com/FoldingAtHome/fah-web-client-bastet/tree/c54888af2a261d79270a390f289a4972965cedb4) (main) | 8.5.7 no manifesto; não prova release | [package.json](https://github.com/FoldingAtHome/fah-web-client-bastet/blob/c54888af2a261d79270a390f289a4972965cedb4/package.json), blob d1ef5903ff2fa332222ecc7bbbc4dcd8acb53344; [LICENSE](https://github.com/FoldingAtHome/fah-web-client-bastet/blob/c54888af2a261d79270a390f289a4972965cedb4/LICENSE), blob f288702d2fa16d3cdf0035b15a9fcbc552cd88e7 |
| BOINC | [353bb4245d65a97e95ea64dfd19da23eaa3f80c9](https://github.com/BOINC/boinc/tree/353bb4245d65a97e95ea64dfd19da23eaa3f80c9) (master) | 8.3.0, BOINC_PRERELEASE=1 | [version.h](https://github.com/BOINC/boinc/blob/353bb4245d65a97e95ea64dfd19da23eaa3f80c9/version.h), blob e9b3a903dff6288de5c97533dcb74e8be2c36c55; [README](https://github.com/BOINC/boinc/blob/353bb4245d65a97e95ea64dfd19da23eaa3f80c9/README.md), blob cfdc29712fca9ce3889ad5940f4b86729e3245d5; [COPYING](https://github.com/BOINC/boinc/blob/353bb4245d65a97e95ea64dfd19da23eaa3f80c9/COPYING), blob 94a9ed024d3859793618152ea559a168bbcbb5e2; [COPYING.LESSER](https://github.com/BOINC/boinc/blob/353bb4245d65a97e95ea64dfd19da23eaa3f80c9/COPYING.LESSER), blob cca7fc278f5c81ce23a2687208f0d63a6ea44009 |

### Findings e consequências

- Backend Folding@home: manifesto GPL-3.0-or-later e texto GPLv3. O [README fixado](https://github.com/FoldingAtHome/fah-client-bastet/blob/7c4363ae7981ece320047e26200fc244442a91bf/README.md) identifica cbang e frontend como partes do processo de build e indica que o serviço Linux pode iniciar automaticamente após instalação. Logo, instalação não deve ser tratada como operação passiva. Verificar os componentes e comportamento do instalador da futura release escolhida; nenhuma instalação agora.
- Web Control: o manifesto não contém campo license; existe texto GPLv3 na raiz. Não inferir a cláusula «ou posterior» apenas por igualdade do ficheiro LICENSE. O manifesto declara cinco dependências diretas e cinco de desenvolvimento com intervalos de versão. Consulta ao caminho raiz package-lock.json devolveu 404; não demonstra ausência de outros lockfiles nem permite enumerar transitivos. Rever árvore, avisos e dependências da release selecionada.
- O [changelog fixado do backend](https://github.com/FoldingAtHome/fah-client-bastet/blob/7c4363ae7981ece320047e26200fc244442a91bf/CHANGELOG.md) inclui correções de verificação de origem de pedidos de controlo. Isto evidencia uma fronteira de segurança em evolução, não uma API de terceiros estável. Não alterar origens permitidas nem relaxar autenticação para integrar o BioLab.
- BOINC: README e cabeçalho [lib/gui_rpc_client.h](https://github.com/BOINC/boinc/blob/353bb4245d65a97e95ea64dfd19da23eaa3f80c9/lib/gui_rpc_client.h) (blob f4ce4c8e6e5ae55cd5c2340ee9f195acbe4499e3) declaram LGPL-3.0-or-later; os dois textos de licença são consistentes com essa declaração, não prova de licenciamento uniforme de todos os componentes. O [contrato GUI RPC](https://github.com/BOINC/boinc/wiki/GuiRpc), [protocolo](https://github.com/BOINC/boinc/wiki/GuiRpcProtocol) e [autenticação](https://github.com/BOINC/boinc/wiki/RpcAuth) são documentação pública mutável; rever compatibilidade e suporte na release selecionada. O commit observado é explicitamente pré-release; não propor como binário de produção.
- Não selecionar release por «latest» global: BOINC publica tipos de release distintos (cliente, servidor, wrappers). A escolha deve partir da distribuição oficial do cliente em Windows/Linux e reconciliar os respetivos tags/SHAs, hashes/assinaturas publicados, componentes e direitos. A fotografia fixada não fornece essa correspondência.

### Alternativas a avaliar, sem decisão

| Modelo | Questão a resolver antes de aprovação |
|---|---|
| Gestão de cliente oficial instalado separadamente | Interface documentada, consentimento e capacidade efetiva de aplicar os limites; sem presumir direitos de redistribuição |
| Distribuição de componentes oficiais num instalador BioLab | Proveniência, obrigações de licença e código-fonte, marcas, efeitos de instalação/atualização, consentimento e revisão jurídica/técnica aplicável |
| Fork ou integração de código | Só se necessidade demonstrada e licenças compatíveis com o modelo pretendido; custo de divergência, dependências e manutenção auditados |

Nenhum destes modelos está aprovado. Não incorporar dependências, copiar código dos clientes ou executar comandos de gestão externa durante esta auditoria.

## Distribuições públicas e reconciliação de versões — 2026-12-09

Pesquisa documental complementar à fotografia de desenvolvimento acima. Não foi transferido qualquer instalador, binário, aplicação de projeto ou unidade de trabalho; as referências seguintes identificam páginas e código para revisão, não componentes autorizados.

| Plataforma / canal | Versão observada e evidência | Consequência para revisão |
|---|---|---|
| Folding@home público | O [fórum de suporte](https://forum.foldingathome.org/index.php) identifica 8.5.6 como release pública Windows/Linux/macOS; o [índice oficial Linux x64](https://download.foldingathome.org/releases/public/fah-client/debian-10-64bit/release/) lista três artefactos 8.5.6, datados de 13-07-2026 | Não tomar 8.5.7 do manifesto de desenvolvimento como release pública. A [página de download](https://www.foldingathome.org/download) carrega a lista dinamicamente; não foi possível confirmar os artefactos Windows nessa página textual. O índice comprova publicação, não a correspondência binária com o código. |
| BOINC Windows x64 | [Página oficial](https://boinc.berkeley.edu/download_all.php?platform=winx64): 8.2.11 recomendada (20-04-2026); 8.2.15 de desenvolvimento (15-06-2026) | Não confundir a versão de teste com a recomendada. |
| BOINC Linux x64/ARM64 | [Página oficial](https://boinc.berkeley.edu/download_all.php?platform=linuxx64): 8.2.11 recomendada (30-04-2026); [documentação Linux](https://boinc.berkeley.edu/linux_install.php?os_num=1) distingue pacotes por distribuição e mecanismos de instalação | A versão indicada não identifica todos os pacotes efetivamente disponíveis em cada distribuição. Não pressupor que instalação, arranque e permissões são equivalentes. |

Os nomes dos três ficheiros Linux Folding@home no índice são `fah-client_8.5.6-64bit-release.tar.bz2`, `fah-client_8.5.6_amd64.deb` e `fah_client-8.5.6-1.x86_64.rpm`; os tamanhos listados são 3996562, 3205180 e 3215688 bytes, respetivamente. São metadados do índice, não medições de ficheiros recebidos. Os aliases latest não são referências imutáveis. Não foram obtidos ou verificados hashes ou assinaturas dos artefactos.

### Tags de código confrontados pela API GitHub

| Repositório / tag | Commit resolvido | Manifesto e licença de raiz |
|---|---|---|
| Folding@home backend — v8.5.6 | [93b96817a82ade9769fba3571ac697788f13357a](https://github.com/FoldingAtHome/fah-client-bastet/tree/93b96817a82ade9769fba3571ac697788f13357a) | [package.json](https://github.com/FoldingAtHome/fah-client-bastet/blob/93b96817a82ade9769fba3571ac697788f13357a/package.json), blob 4e0b31f2f471663c8a79dc78c111a880656b0a8d: versão 8.5.6, GPL-3.0-or-later; LICENSE blob f288702d2fa16d3cdf0035b15a9fcbc552cd88e7 |
| Folding@home Web Control — v8.5.6 | [92a73d06959051f671ecc8445cb57045c96ee6ab](https://github.com/FoldingAtHome/fah-web-client-bastet/tree/92a73d06959051f671ecc8445cb57045c96ee6ab) | [package.json](https://github.com/FoldingAtHome/fah-web-client-bastet/blob/92a73d06959051f671ecc8445cb57045c96ee6ab/package.json), blob c3cf5c0cf666b502da14452e57061983fa564563: **versão declarada 8.5.5**, sem campo license; LICENSE blob f288702d2fa16d3cdf0035b15a9fcbc552cd88e7 |
| BOINC — client_release/8.2/8.2.11 | [5511380b8980935c25c3ea41df3980445419e59e](https://github.com/BOINC/boinc/tree/5511380b8980935c25c3ea41df3980445419e59e) | [version.h](https://github.com/BOINC/boinc/blob/5511380b8980935c25c3ea41df3980445419e59e/version.h), blob abfcee06a3e4340b54995c30ab28ab044300036d: 8.2.11, macro BOINC_PRERELEASE comentada; COPYING blob 94a9ed024d3859793618152ea559a168bbcbb5e2 e COPYING.LESSER blob cca7fc278f5c81ce23a2687208f0d63a6ea44009 |

**Finding material de proveniência:** o tag v8.5.6 do Web Control aponta para um manifesto que declara 8.5.5. Não inferir erro de empacotamento nem identidade do frontend servido; exigir confirmação do mapeamento do artefacto efetivamente distribuído. Não alterar versões upstream nem propor um fork para corrigir uma divergência que pode ser apenas documental.

A [lista oficial de releases BOINC](https://github.com/BOINC/boinc/releases) inclui versões de servidor, wrappers e cliente, incluindo correções específicas Linux 8.2.12/8.2.13. Por isso, nem a ordenação global das releases nem a presença de um tag substituem a seleção da distribuição adequada. A release 8.2.11 é referência documental para futura avaliação, não uma decisão de instalação.

### Proveniência das dependências diretas de distribuição

O [README do backend 8.5.6](https://github.com/FoldingAtHome/fah-client-bastet/blob/93b96817a82ade9769fba3571ac697788f13357a/README.md), blob d2c4f298d9594e804cda69b0c3c5a42db214cacc, identifica o Cbang e o frontend como componentes da preparação do cliente. O [SConstruct](https://github.com/FoldingAtHome/fah-client-bastet/blob/93b96817a82ade9769fba3571ac697788f13357a/SConstruct), blob d009e4b239174c0175149a3b2df323b7ae3ff6e0, confirma utilização de ferramentas de build Cbang e configurações de empacotamento específicas por plataforma. Não é uma especificação dos componentes efetivamente presentes nos binários públicos.

| Componente | Evidência fixada | Limite da conclusão |
|---|---|---|
| Cbang | Tag `bastet-v8.5.6` resolvido pela API GitHub para [20224041bbf5e5f1ed6a3e4cd1a9e10dd08b1f1d](https://github.com/cauldrondevelopmentllc/cbang/tree/20224041bbf5e5f1ed6a3e4cd1a9e10dd08b1f1d). [README.md](https://github.com/cauldrondevelopmentllc/cbang/blob/20224041bbf5e5f1ed6a3e4cd1a9e10dd08b1f1d/README.md), blob dad2b44c93c898c109ed79af9028df2f9854b003, identifica biblioteca C++ e pré-requisitos obrigatórios/opcionais. [LICENSE](https://github.com/cauldrondevelopmentllc/cbang/blob/20224041bbf5e5f1ed6a3e4cd1a9e10dd08b1f1d/LICENSE), blob 86cd459cd2b367ce13ac57d1e58d2f590fc0cb39, contém LGPL 2.1. | Não atribuir licença uniforme, cláusula «ou posterior» ou compatibilidade jurídica apenas pelo texto de raiz. Confirmar avisos dos componentes utilizados, ligação e distribuição efetivas. |
| Web Control | Manifesto fixado no tag v8.5.6 (versão declarada 8.5.5) confirma cinco entradas dependencies e cinco devDependencies, todas com intervalos de versão. Consulta de `package-lock.json`, `yarn.lock` e `pnpm-lock.yaml` na raiz desse commit devolveu 404 em cada caminho. | Não há resolução transitiva demonstrada neste levantamento; não significa que não existam lockfiles noutros caminhos ou registos da construção oficial. Não inferir composição de produção a partir da classificação do manifesto. |
| BOINC cliente 8.2.11 | [README.md](https://github.com/BOINC/boinc/blob/5511380b8980935c25c3ea41df3980445419e59e/README.md), blob 8ddd302871eb253e39a0614acd0f0b5e3d3fd619, declara LGPL-3.0-or-later; textos GPLv3 e LGPLv3 já confrontados. Consulta de `.gitmodules` e `vcpkg.json` na raiz desse commit devolveu 404. | Não é inventário de dependências, SBOM, nem prova de licença de todas as aplicações de projetos BOINC. |

Para a futura revisão de distribuição, confrontar a composição efetiva de cada artefacto aprovado com os pins, avisos e dependências aplicáveis. Separar ferramenta de construção, biblioteca ligada, recursos incorporados e componentes distribuídos; não pressupor equivalência entre licenças de código, binários, projetos e aplicações. O novo pin Cbang é exclusivamente evidência documental; não acrescenta dependência ao BioLab. Nenhum pacote foi obtido ou construído.

### Decisões residuais

- Reconciliar a distribuição exata de cada SO com tag/commit, código-fonte correspondente, componentes, hashes e assinaturas quando publicados; a consulta de manifests e licenças de raiz não prova correspondência binária ou direitos transitivos.
- Pedir confirmação qualificada da discrepância Web Control e da correspondência entre versões de frontend/backend, sem implementar protocolos ou utilizar interfaces internas.
- Documentar condições da distribuição, efeitos de instalação e atualização, termos do projeto e suporte oficial; revisão de âmbito e direitos permanece obrigatória.
- Nenhuma alteração ao modelo de distribuição ou seleção definitiva de plataforma. F13.1 mantém-se aberta e os gates seguintes continuam bloqueados.

## Termos de participação, distribuição e privacidade — revisão documental 2026-12-09

Consulta adicional de fontes primárias públicas, sem aceitar termos em nome de utilizadores, criar contas, contactar serviços de trabalho, transferir executáveis ou realizar tarefas. Os documentos são mutáveis; os termos e a distribuição concretos terão de ser revistos de novo na decisão qualificada.

| Plataforma | Evidência documental | Consequência para o dossier |
|---|---|---|
| Folding@home | [Rules & Policies](https://www.foldingathome.org/faq/rules): participação exige permissão do proprietário; instalação agregada sem conhecimento/consentimento não é permitida. As regras indicam instaladores Windows/macOS assinados, pacotes Linux não assinados e recomendam canais oficiais. Declaram comunicação de características do hardware ao servidor e publicação de identidade estatística e contributos. | Não distribuir através de espelhos nem presumir autorização de agregação. A declaração de assinatura não equivale à verificação de um artefacto específico; para Linux, a ausência de assinatura declarada exige avaliação da proveniência e integridade por mecanismo oficial. Rever consentimento e exposição de informação antes de qualquer proposta. |
| Rosetta@home | [Acordo de licença oficial](https://boinc.bakerlab.org/rosetta/rah/rah_license.php), secções Restrictions e Distribution: proíbe redistribuir o software Rosetta recebido para participação, alterar o software ou os dados associados e utilizar os dados do projeto para outros fins. [Regras e privacidade](https://boinc.bakerlab.org/info.php): aplicações podem mudar; informação de hardware e contributo pode ser publicada. | **Excluir a redistribuição do Rosetta@home no instalador BioLab ao abrigo destes termos.** Não confundir a licença do cliente BOINC com a da aplicação Rosetta nem incorporar dados/resultados recebidos para reutilização própria. A gestão externa, mesmo sem redistribuição, continua sem aprovação e sujeita à revisão de âmbito, consentimento e suporte. |
| World Community Grid | [Termos de utilização](https://www.worldcommunitygrid.org/endUser.t), em vigor desde 20-09-2021 na página consultada: secções 1–2 (idade mínima, autoridade de representação, credenciais e direitos do conteúdo do site), 8–11 (alteração de condições, termos adicionais, cessação e licenças de software), 12 (custos do participante). [Declaração de privacidade](https://www.worldcommunitygrid.org/viewPrivacyStatement.do), mesma data: identifica recolha de características da máquina e preferências, e possível publicação/exportação de estatísticas, identificadores e nomes de dispositivos. | Não tratar a licença BOINC como licença do conteúdo do site ou das aplicações WCG. Não reproduzir o site nem assumir autorização para gerir contas de terceiros. Rever separadamente licenças de cada componente e obrigações de cessação. Não presumir anonimato de estatísticas; exigir informação transparente ao participante, consentimento e revisão de privacidade antes de qualquer decisão. |

A proibição de distribuição indicada pelo Rosetta@home refere-se à aplicação distribuída para participação nesse projeto; não é uma conclusão sobre todos os produtos com o nome Rosetta nem sobre o código BOINC. No Folding@home, a restrição de agregação sem consentimento não é uma autorização positiva para empacotar: permanecem pendentes os direitos por artefacto e a confirmação dos responsáveis. No WCG, distinguir conteúdo do site, software necessário e aplicações de investigação. Estas são consequências documentais dos termos consultados, não parecer jurídico nem decisões de participação.

**Aceitação residual:** confirmação dos responsáveis, direitos de distribuição por componente, correspondência com releases e artefactos, revisão de privacidade e âmbito, e decisão qualificada independente continuam pendentes. Não implementar interfaces, automatizar adesão nem alterar gates.

## Matriz de decisão provisória

| Candidata | Estado | Condição de retoma |
|---|---|---|
| Folding@home | CANDIDATA; sem implementação | Confirmar com responsáveis uma interface de terceiros suportada e condições de uso/distribuição do cliente oficial; demonstrar que o âmbito autorizado pode ser aplicado sem alterar atribuições ou contornar controlos |
| BOINC | CANDIDATA; sem implementação | Fixar cliente oficial e contrato de gestão; provar fronteiras de autenticação, controlo e isolamento, incluindo comportamento perante tarefas não aprovadas |
| Rosetta@home | NÃO APROVADA; redistribuição excluída nos termos consultados | Revisão específica do projeto e das aplicações; não incorporar a aplicação ou os dados recebidos; gestão externa sujeita à confirmação dos responsáveis e à revisão de âmbito |
| World Community Grid | NÃO APROVADA | Revisão específica de termos, aplicações e seleção de projetos/tarefas, sem pressupor direitos derivados de BOINC |

Não há prioridade de integração definitivamente escolhida. A interface de gestão BOINC está documentada, mas isso não torna os seus projetos elegíveis. A documentação Folding@home comprova funcionalidades do cliente oficial, não a estabilidade de uma API externa. Interfaces internas e alterações de configuração não são alternativas a uma interface autorizada.

## Critérios transversais antes da implementação

- Confirmar versão, proveniência e licença de cada componente; documentar obrigações de redistribuição, alterações, avisos, código-fonte e marcas. Distinguir instalação consentida de inclusão no instalador BioLab.
- Obter confirmação documentada do âmbito autorizado e do suporte da interface por plataforma. Não gerir credenciais de terceiros sem revisão específica, nem conservar segredos em logs ou repositório.
- Demonstrar que o catálogo de projetos e tarefas aprovados pode ser respeitado de forma verificável antes de qualquer trabalho externo; se a plataforma não permitir essa restrição, manter a integração bloqueada.
- Preservar identidade e créditos do participante e da plataforma. Sem inscrição automática, redirecionamento de créditos, manipulação de atribuições ou falsificação de resultados.
- Exigir autorização do operador por máquina e projeto, gestão de recursos e limites validados (F09), política de falha fechada, isolamento, cancelamento e recuperação. Não confundir recursos observados com recursos reservados.
- Confirmar interoperabilidade Windows/Linux, atualização/desinstalação e ausência de efeitos não autorizados em ambiente aprovado. F01/F02/F09/F10 e F11 quando aplicável mantêm precedência.

## Estado da aceitação

| Prova F13.1 | Estado |
|---|---|
| Fontes públicas e distinção entre plataforma/projeto | Levantamento inicial |
| Fotografia de três commits e documentos de licença raiz | PARCIAL — SHAs e blobs registados; não são releases selecionadas |
| Releases, licenças/avisos por artefacto, transitivos e direitos de distribuição | PARCIAL — canais públicos, três tags dos clientes/frontend e pin Cbang confrontados; correspondência binária, assinaturas, composição transitiva e direitos por artefacto NOT_RUN |
| Interfaces suportadas, termos e confirmação dos responsáveis | PARCIAL — termos de participação/distribuição/privacidade revistos documentalmente; confirmação de suporte, termos por artefacto e decisão qualificada BLOCKED |
| Âmbito científico, consentimento e capacidade de aplicar política | BLOCKED — revisão e aprovação aplicáveis |
| Decisão por plataforma e revisão independente | BLOCKED — sem revisor elegível |
| Instalação, execução, integração ou testes de clientes | NOT_RUN; fora do âmbito deste dossier |

O próximo passo é a revisão do dossier por responsável qualificado, com resolução das lacunas de direitos, âmbito e suporte. F13.1 permanece aberta. Nenhuma decisão deste documento autoriza F13.2–F13.8. A checklist mantém 3/47 critérios e 1/14 fases concluídos. Não se alteram os gates originais.
