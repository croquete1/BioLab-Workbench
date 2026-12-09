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

## Matriz de decisão provisória

| Candidata | Estado | Condição de retoma |
|---|---|---|
| Folding@home | CANDIDATA; sem implementação | Confirmar com responsáveis uma interface de terceiros suportada e condições de uso/distribuição do cliente oficial; demonstrar que o âmbito autorizado pode ser aplicado sem alterar atribuições ou contornar controlos |
| BOINC | CANDIDATA; sem implementação | Fixar cliente oficial e contrato de gestão; provar fronteiras de autenticação, controlo e isolamento, incluindo comportamento perante tarefas não aprovadas |
| Rosetta@home | NÃO APROVADA | Revisão específica do projeto e das aplicações, incluindo a possibilidade de restringir tarefas ao âmbito permitido |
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
| Releases e SHAs, licenças/avisos por artefacto e direitos de distribuição | NOT_RUN |
| Interfaces suportadas, termos completos e confirmação dos responsáveis | BLOCKED — confirmação necessária |
| Âmbito científico, consentimento e capacidade de aplicar política | BLOCKED — revisão e aprovação aplicáveis |
| Decisão por plataforma e revisão independente | BLOCKED — sem revisor elegível |
| Instalação, execução, integração ou testes de clientes | NOT_RUN; fora do âmbito deste dossier |

O próximo passo é a revisão do dossier por responsável qualificado, com resolução das lacunas de direitos, âmbito e suporte. F13.1 permanece aberta. Nenhuma decisão deste documento autoriza F13.2–F13.8. A checklist mantém 3/47 critérios e 1/14 fases concluídos. Não se alteram os gates originais.
