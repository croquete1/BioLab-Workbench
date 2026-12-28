# Estado do projeto

Atualizado a 2026-12-28. Consulte os critérios no [roadmap](ROADMAP.md) e as entregas e provas anteriores no [histórico](HISTORICO.md).

**6 de 47 critérios e 2 de 14 fases encerrados (F00 e F01).**

## Fases encerradas

- **F00 — Fundação e governação.** Encerrada com evidência na main.
- **F01 — Auditoria e seleção de upstreams.** RDKit, OpenMM e Mol* passaram nos smoke tests em Linux e Windows, e o proprietário aceitou a arquitetura de núcleo mínimo com adaptadores externos ([ADR-001, opção B](ADR-001.md#adr-001--núcleo-mínimo-ou-fork-integral)). As decisões seguiram o regime F01 assistido do [AGENTS.md](../AGENTS.md): revisão técnica por agente, não independente, sujeita a revisão posterior. Não autorizam integração, execução científica nem redistribuição.

## Fase atual: F02 — Núcleo local e isolamento

| Critério | O que existe | O que falta |
| --- | --- | --- |
| F02.1 | CLI Rust, [inventário local](F02.md#comparar-com-esta-máquina) e [conferência do descritor, pedidos e respostas](ADAPTERS.md#conferir-o-descritor-de-um-lote-com-o-catálogo) com o catálogo e os limites do processo. Transporte sintético `fixture-echo` | Operações reais e aceitação integral do contrato; nenhum candidato foi chamado através dele |
| F02.2 | [Fila persistente](QUEUE.md#contrato-sintético-por-tentativa) com idempotência de pedidos, [custódia fora do observador](QUEUE.md#custódia-fora-do-observador), recuperação, cancelamento e [recuperação de escritas transitórias após perda do dono](F02.md#experimentar-a-perda-do-dono) | Integração supervisionada com isolamento revisto, ausência de órfãos e resolução das áreas antigas com nome após perda de todas as guardas |
| F02.3 | [Diretório de trabalho exclusivo](QUEUE.md#diretório-de-trabalho-exclusivo-por-tarefa-f023-proposta) por tarefa, com saídas permitidas, [limites de processo](QUEUE.md#limites-nativos-do-processo-de-eco) e provas de [volume cheio](F02.md#esgotar-um-volume-descartável) e [eco confinado](QUEUE.md#isolamento-do-eco-fixo) | Confinamento, quotas físicas e testes de escape no produto. Exige revisão independente |

### Desenvolvimento em curso

Na F02.2, o operador pode [guardar a publicação anterior](F02.md#guardar-a-prova-antes-de-alterar-a-fila) antes de alterar a fila. A comparação por ficheiro e a continuação usam a mesma prova. Uma publicação incompleta exige conferir a imagem visível. A perda da cópia ou da confirmação não autoriza repetir a decisão. A [paragem do supervisor](https://github.com/croquete1/BioLab-Workbench/pull/597#issuecomment-8158793041) passou na validação manual de `0ac31530` com 639 sucessos Rust em Windows e 642 em Linux, oito omissões por sistema. Estes resultados pertencem apenas a esse SHA.

Na F02.2 e F02.3, a [paragem da entrega após perda do dono](QUEUE.md#paragem-depois-de-perder-o-dono) conserva a decisão antes ou depois do sinal e impede um segundo envio. O [ensaio integrado](F02.md#cancelar-uma-entrega-se-a-fila-desaparecer) mantém os canais no observador e confere a saída do processo fixo. A perda do último observador não permite reconstruir a prova. Falta a avaliação independente da custódia e da contenção no ambiente de destino.

Na F02.1 o [diagnóstico de entregas](F02.md#ver-o-resultado-da-entrega-limitada) confronta o resultado da tentativa, o código do supervisor e as margens de recursos. A CLI de leitura [confronta pares guardados](ADAPTERS.md#conferir-o-eco-da-fila-transitória) sem inventar uma saída nativa. O [lote do contrato e inventário](https://github.com/croquete1/BioLab-Workbench/pull/597#issuecomment-8158129187) passou na validação manual do SHA `0b3ced9d` com 625 sucessos Rust em Windows e 628 em Linux, oito omissões por sistema e 42 integrações de metadados em ambos. Sem aceitação de operação real ou científica.

O [lote de recuperação por fases](https://github.com/croquete1/BioLab-Workbench/pull/597#issuecomment-8157594999) passou na validação manual do SHA `9c77c6fd` com 618 sucessos Rust em Windows e 621 em Linux, oito omissões por sistema e 40 integrações de metadados em ambos. O volume de teste recuperou os 2 097 152 bytes. A publicação seguinte exige validação própria.

Na F02.2 e F02.3, a [recuperação do lote partilhado](QUEUE.md#decisões-diferentes-no-mesmo-lote) liga a perda do dono, a saída confirmada do supervisor e o novo eco confinado. O [operador](F02.md#decidir-por-tentativa-depois-de-uma-queda) pode conservar uma interrupção e cancelar outras tarefas na mesma revisão. A [continuação após perda do recibo](F02.md#concluir-só-as-fases-pendentes) exclui o identificador da publicação inicial. Uma repetição em disco no candidato local `f2ef0436` reproduziu a reutilização desse número e a consequente recusa da comparação final. A retoma continua reservada ao supervisor que conserva a testemunha original. A prova de volume cheio usa um `tmpfs` de teste de 2 MiB. Falta a qualificação do produto e a revisão independente.

Na F02.1 e F02.2, o [dono dos contratos](QUEUE.md#custódia-fora-do-observador) mantém as guardas desde o início, inclusive se a publicação ficar incerta. O [exercício](F02.md#conservar-as-áreas-quando-se-perde-o-observador) conserva o histórico da reconciliação após a perda do observador. Onze novas provas Rust por sistema cobrem a custódia, incluindo leitura concorrente, interrupção de uma árvore, erros de gravação e remoção parcial. O [lote de custódia](https://github.com/croquete1/BioLab-Workbench/pull/597#issuecomment-8156312915) foi validado manualmente no SHA `91ad1360` com 602 sucessos Rust em Windows e 605 em Linux, oito omissões por sistema e 39 integrações de metadados em ambos. Mantêm-se a revisão independente e o CI pré e pós-merge.

Na F02.2, a [recuperação supervisionada](QUEUE.md#recuperação-supervisionada-da-fila-transitória) reúne a interrupção, a decisão por tentativa e a releitura da fila. O [operador](F02.md#recuperar-uma-fila-transitória-no-terminal) pode conservar a versão visível, cancelar e confrontar o resultado com a publicação anterior. A retoma do eco permanece limitada à aplicação que conserva a testemunha original. O [lote anterior](https://github.com/croquete1/BioLab-Workbench/pull/597#issuecomment-8155629328) foi validado manualmente no SHA `9198825f` com 591 sucessos Rust em Windows e 594 em Linux, oito omissões por sistema e 38 integrações de metadados em ambos.

No [PR #597](https://github.com/croquete1/BioLab-Workbench/pull/597), a [escolha do temporário](QUEUE-RECOVERY.md#reutilização-de-um-identificador-ao-gravar) preserva as duas imagens até à confirmação. Após a falha Linux de `2f581ccb`, a [prova manual de `8af12541`](https://github.com/croquete1/BioLab-Workbench/pull/597#issuecomment-8153757788) passou com Rust 1.100.1 em disco e em memória no Linux, além do Windows. Foram 570 aprovações por ambiente Linux e 567 em Windows, com oito omissões previstas em cada caso.

Na [revisão com decisão pendente](QUEUE-RECOVERY.md#preservar-a-revisão-durante-a-decisão), a reutilização imediata de identificadores ainda permitia alterar a fila depois de trocar originais. A proposta conserva as referências e volta a verificar os atributos das áreas. A [comparação das sequências](QUEUE-RECOVERY.md#conferir-a-sequência-das-decisões) identifica divergências entre passos que acabam na mesma fotografia. O [teste de seleção direta](../tests/test_ci_runner.py) cobre a execução a partir da raiz sem expor `tests/` como pasta global de módulos. A referência atual exige 1003 nomes unitários e 42 integrações de metadados. O HEAD desta alteração exige nova validação nos dois sistemas.

Na F02.2, o [PR #597](https://github.com/croquete1/BioLab-Workbench/pull/597) separa a [criação e a revisão da fila simples](F02.md#rever-uma-fila-simples). Uma abertura desatualizada podia sobrepor-se à recuperação de outro dono. A correção confere a origem e os bytes antes da gravação e da reconciliação em lote. O registo de uma fila transitória impede iniciar outra fila sobre o documento em falta. A [validação local](VALIDATION.md#supervisão-nativa-da-fila) exige mais 25 regressões da fila simples e 20 da fila transitória em ambos os sistemas. As contagens de fecho mantêm-se até à integração e validação na main.

[Reserva #596](https://github.com/croquete1/BioLab-Workbench/issues/596) pelo agente em `codex/f02-nucleo-supervisao`. Base inicial `3fe165864e1b462945108f52d96b500f66a8a243`, sincronizada com `13d5beb0998d1131dc41e383071279c00d15520a` após #603. Integra a preparação anterior das #9 e #11 até `48495a7d77ada209e6339b45eff0d7bfa7c565d1`. Âmbito em `src/`, `examples/`, módulos de inventário e validação em `scripts/`, testes, documentação e cobertura. O proprietário solicitou a publicação no GitHub. Revisão técnica por agente, sem independência.

O [guia da F02](F02.md) cobre a comparação de requisitos, a revisão de interrupções, o cancelamento e a deteção de áreas divergentes. A [evidência local anterior](F02-HISTORICO.md) distingue a perda do supervisor, do observador e da guarda original. Nas áreas antigas com nome, só a guarda original pode conferir a limpeza. O histórico e a simples ausência de uma pasta não a substituem.

Aceitação técnica do lote em Windows e Linux

- F02.1 — ligar a identidade do contrato aos requisitos, inventário e respostas sem aceitar descritores trocados ou promover recursos desconhecidos.
- F02.2 — demonstrar conservação da custódia durante falhas de processo, de escrita e de confirmação. Provar cancelamento e reconciliação sem repetição de efeitos nem alteração de tarefas alheias.
- F02.3 — conferir saídas e quotas antes de produzir efeitos. Verificar concorrência, recusas reais e preservação de conteúdo sem prova de posse. Manter a revisão independente e a autorização aplicáveis antes de ativar isolamento ou execução de candidatos.

Em 27/12/2026 o proprietário decidiu manter os workflows do GitHub desativados e publicar apenas resultados locais, no [PR #597](https://github.com/croquete1/BioLab-Workbench/pull/597). CI remoto para as novas revisões em `NOT_RUN`. Continuam obrigatórios a revisão independente, a autorização qualificada aplicável, CI integral no commit proposto, integração e validação na main. Não houve execução científica neste lote.

A [matriz de cobertura](F02.md#cobertura-e-limites-da-f02) separa as provas locais das exigências para o produto. O [histórico](F02-HISTORICO.md#f022-e-f023--isolamento-perda-e-capacidade-física) conserva as falhas anteriores e as medições por sistema.

- Na F02.2, a conferência de agregados limita a conservação da exaustão aos estados de destino alcançáveis nos pares declarados, incluindo o conjunto das duas origens com contador explícito. Rejeita divergências impossíveis de exaustão e da cabeça FIFO mesmo quando os totais coincidem. Mantém explícitas as limitações sobre tarefas não correspondentes e estados sem contador de exaustão.
- Na F02.1 e F02.2, a [projeção A2](ENGINEERING.md#supervisão-da-fila) conserva cópias independentes dos metadados originais, dos limites comparados e do resumo atual da fila. Opções de distribuição inválidas são recusadas mesmo sem inventário estruturado.
- Na F02.1, os [relatórios de contrato e catálogo](ENGINEERING.md#supervisão-da-fila) passam a conservar fotografias independentes dos descritores, pares, tentativas, limites e distribuições. Alterar uma projeção não modifica a entrada nem outra comparação. As regressões exercitam ambas as direções; não alteram o contrato nem a autorização.
- A [referência Python](../scripts/ci_python_baseline.py) passou a exigir pelo nome mais 61 testes da F02, incluindo os limites de processo, o catálogo e os relatórios A2. A substituição individual dos 61 foi recusada antes da execução em Windows e Linux. A descoberta local dessa revisão registou 1 265 identidades distintas, sem omissões na referência. Esse número mede a descoberta. Mais dez regressões da F02 passam a ser exigidas pelo nome na #597 (973 identidades obrigatórias); a sua troca por outro teste no mesmo módulo é recusada antes da execução. Na #600, a referência sobe a 979 e o [runner paralelo](CI.md#falhas-do-transporte-entre-módulos) rejeita relatórios inválidos, perdas de transporte e identidades/contagens compensadas entre módulos. Os dois estados `ci-local` passaram no HEAD `7f61b4b7`, sem relatório de VM ligado ao estado. Três regressões do transporte do filho elevaram a referência a 982. Ambos os estados `ci-local` passaram em `477f9c96`. As cinco regressões da [compilação dos produtores](../tests/metadata_build.py) elevam a referência unitária a 987. As duas novas provas da publicação e da reabertura elevam a integração de metadados a 35 testes. A leitura das associações do arquivo eleva-a a 36. A [comparação das sequências](QUEUE-RECOVERY.md#conferir-a-sequência-das-decisões) eleva-a a 37 e a seleção direta acrescenta o 988.º teste unitário obrigatório. A prática da fila transitória eleva o mínimo de metadados a 38. Cada novo SHA exige validação própria.
- A [revisão da publicação](F02.md#identificar-as-tarefas-de-uma-publicação-interrompida) identifica as tarefas alteradas antes da reabertura. A correção `344b2bea` preserva o registo quando a imagem alternativa é incompatível ou a fila v2 contém tentativas impossíveis. A [reabertura após revisão](F02.md#reabrir-apenas-a-publicação-revista) compara ambos os ficheiros antes de reclamar a pasta e recusa uma decisão desatualizada. No perfil partilhado, o dono conserva a identidade das três pastas para as decisões sobre a fila e para a publicação. Na fila com áreas, a [conferência de identidades repetidas](QUEUE-RECOVERY.md#detetar-identidades-repetidas) deteta associações ambíguas antes da interrupção automática e identifica as tentativas em conflito. Faltam a revisão aplicável e as validações do SHA a integrar e após integração.
- O [diagnóstico da fila v2](F02.md#inspecionar-a-fila-antes-de-reabrir) identifica tentativas pendentes, referências antigas e entradas visíveis antes da reabertura. A comparação posterior verifica a transição de cada tarefa. As duas filas sintéticas conservadas de `19be381` mantêm a referência anterior e permanecem fechadas. A [reabertura](QUEUE.md#publicação-da-fila-transitória) rejeita a versão incompatível antes de criar o bloqueio temporário na pasta de reservas.
- A [testemunha de saída](QUEUE.md#retoma-do-eco-depois-de-perder-a-fila-aberta) recusa a confirmação tardia que permitia repetir uma tentativa em Windows e Linux. Em Linux, a perda da observação já não deixa um filho por recolher no teste. Uma limpeza de emergência nunca confirma a retoma.
- A [entrega vinculada](QUEUE.md#entrega-vinculada-ao-supervisor) corrige a aceitação de um eco de outra pasta. Tanto a continuação como o cancelamento durante o primeiro bloco exigem os canais do processo original.
- O [volume partilhado](QUEUE.md#fila-e-supervisor-no-mesmo-volume) reserva 31 extensões à fila e uma ao supervisor. A medição por identidade é obrigatória na fila de eco. A soma de 2 MiB cobre o conteúdo destas reservas.
- A [retoma](QUEUE.md#retoma-do-eco-depois-de-perder-a-fila-aberta) exige a testemunha ligada antes do arranque. Sem ela só se pode preservar ou desistir explicitamente. Nas [áreas antigas](QUEUE-RECOVERY.md#perda-de-todas-as-guardas-de-áreas-com-nome) verifica-se a conservação das associações e os cancelamentos exatos. A custódia física não é recuperada.

## Preparação noutras fases

Entregas que não encerram critérios:

- **F06.3:** painel de demonstração, relatórios HTML e [caderno local](WORKSPACE.md). Faltam experiências reais autorizadas e validação com tecnologia assistiva.
- **F09.1:** [inventário](HARDWARE.md), [telemetria NVIDIA](TELEMETRY.md) e benchmarks sintéticos de software. Falta a matriz de capacidades medidas por sistema e backend.
- **F12.1:** guias de [instalação](INSTALL.md) e de [uso permitido](USO.md). A política de incidentes está na [#140](https://github.com/croquete1/BioLab-Workbench/pull/140), à espera de revisão independente.
- **F12.2:** pacote de fonte reproduzível com SBOM e checksums, sem release publicada.
- **F12.3:** [plano de manutenção](MANUTENCAO.md), com registo na [#477](https://github.com/croquete1/BioLab-Workbench/issues/477).
- **F13.1:** dossier de fontes e licenças na [#84](https://github.com/croquete1/BioLab-Workbench/pull/84).

## Limites em vigor

- Nenhum motor científico, modelo, dataset ou interface 3D está integrado.
- Os artefactos RDKit, OpenMM e Mol* usados nos smoke tests não têm atestação do publicador. O proprietário aceitou essa limitação por ficheiro, só para os testes.
- As alterações a isolamento, autorização, política de segurança e execução científica continuam a exigir revisão independente.

## Próximo passo

Submeter as provas de supervisão e limpeza do [PR #597](https://github.com/croquete1/BioLab-Workbench/pull/597) a revisão independente. Antes de ativar um adaptador, definir e aprovar o ambiente, os limites físicos, a custódia após falha do observador e a operação permitida por sistema operativo. Preservar os requisitos do [AGENTS.md](../AGENTS.md).
