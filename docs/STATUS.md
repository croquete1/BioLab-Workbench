# Estado do projeto

Atualizado a 2026-12-27. A fonte oficial dos critérios é o [roadmap](ROADMAP.md); as entregas e provas anteriores estão no [histórico](HISTORICO.md).

**6 de 47 critérios e 2 de 14 fases encerrados (F00 e F01).**

## Fases encerradas

- **F00 — Fundação e governação.** Encerrada com evidência na main.
- **F01 — Auditoria e seleção de upstreams.** RDKit, OpenMM e Mol* passaram nos smoke tests em Linux e Windows, e o proprietário aceitou a arquitetura de núcleo mínimo com adaptadores externos ([ADR-001, opção B](ADR-001.md#adr-001--núcleo-mínimo-ou-fork-integral)). As decisões seguiram o regime F01 assistido do [AGENTS.md](../AGENTS.md): revisão técnica por agente, não independente, sujeita a revisão posterior. Não autorizam integração, execução científica nem redistribuição.

## Fase atual: F02 — Núcleo local e isolamento

| Critério | O que existe | O que falta |
| --- | --- | --- |
| F02.1 | CLI Rust, [inventário local](F02.md#comparar-com-esta-máquina) e [conferência do descritor, pedidos e respostas](ADAPTERS.md#conferir-o-descritor-de-um-lote-com-o-catálogo) com o catálogo e os limites do processo. Transporte sintético `fixture-echo` | Operações reais e aceitação integral do contrato; nenhum candidato foi chamado através dele |
| F02.2 | [Fila persistente](QUEUE.md#contrato-sintético-por-tentativa) com idempotência de pedidos, saídas por tentativa, recuperação, cancelamento e [recuperação de escritas transitórias após perda do dono](F02.md#experimentar-a-perda-do-dono) | Integração supervisionada com isolamento revisto, ausência de órfãos e resolução das áreas antigas com nome após perda de todas as guardas |
| F02.3 | [Diretório de trabalho exclusivo](QUEUE.md#diretório-de-trabalho-exclusivo-por-tarefa-f023-proposta) por tarefa, com saídas permitidas, [limites de processo](QUEUE.md#limites-nativos-do-processo-de-eco) e provas de [volume cheio](F02.md#esgotar-um-volume-descartável) e [eco confinado](QUEUE.md#isolamento-do-eco-fixo) | Confinamento, quotas físicas e testes de escape no produto. Exige revisão independente |

### Desenvolvimento em curso

[Reserva #596](https://github.com/croquete1/BioLab-Workbench/issues/596) pelo agente em `codex/f02-nucleo-supervisao`. Base `3fe165864e1b462945108f52d96b500f66a8a243`. Integra a preparação anterior das #9 e #11 até `48495a7d77ada209e6339b45eff0d7bfa7c565d1`. Âmbito em `src/`, `examples/`, módulos de inventário e validação em `scripts/`, testes, documentação e cobertura. O proprietário solicitou a publicação no GitHub. Revisão técnica por agente, sem independência.

O [guia da F02](F02.md) cobre a comparação de requisitos, a revisão de interrupções, o cancelamento e a deteção de áreas divergentes. A [evidência local anterior](F02-HISTORICO.md) distingue a perda do supervisor, do observador e da guarda original. Nas áreas antigas com nome, só a guarda original pode conferir a limpeza. O histórico e a simples ausência de uma pasta não a substituem.

Aceitação técnica do lote em Windows e Linux

- F02.1 — ligar a identidade do contrato aos requisitos, inventário e respostas sem aceitar descritores trocados ou promover recursos desconhecidos.
- F02.2 — demonstrar conservação da custódia durante falhas de processo, de escrita e de confirmação. Provar cancelamento e reconciliação sem repetição de efeitos nem alteração de tarefas alheias.
- F02.3 — conferir saídas e quotas antes de produzir efeitos. Verificar concorrência, recusas reais e preservação de conteúdo sem prova de posse. Manter a revisão independente e a autorização aplicáveis antes de ativar isolamento ou execução de candidatos.

O [CI de `ded2522ef76e9c80154d75847c6ab07aafd8b86a`](https://github.com/croquete1/BioLab-Workbench/actions/runs/52150928343) passou as oito verificações em Windows e Linux. Inclui a perda de todas as guardas Rust perante um trabalhador ainda vivo e a ordem inversa no [eco com uma única fila](QUEUE.md#eco-com-uma-única-fila). O teste de volume cheio devolveu os 2 MiB em cinco rondas locais. Numa bateria adicional em modo otimizado no Windows falharam três dos sete casos de eco na quarta ronda concorrente. No mesmo SHA, doze rondas seguintes com oito threads passaram os 84 casos. A causa da falha inicial não ficou demonstrada.

A [verificação externa](QUEUE.md#isolamento-do-eco-fixo) acrescenta a leitura das políticas de Windows e dos filtros do filho de Linux. O prazo comum cobre a leitura, a preparação e a decisão de entrega. No [CI de `15be38a`](https://github.com/croquete1/BioLab-Workbench/actions/runs/52153349600), os quatro trabalhos Linux passaram mas o eco foi recusado no Windows Server 2025, mesmo com entradas válidas. A prova direta localiza os campos divergentes sem entregar dados do trabalhador. A [reserva agregada](QUEUE.md#reservas-físicas-do-eco-confinado) exercita separadamente a recusa pelo SO do byte 2 097 153 e o regresso da capacidade após morte. No [CI de `7b38ab7`](https://github.com/croquete1/BioLab-Workbench/actions/runs/52154409579) o teste usou a pasta das reservas em vez de procurar outra pasta temporária. O eco passou em ambos os sistemas. Sete trabalhos terminaram com sucesso. O oitavo foi cancelado durante a prova F01.2 de Windows. Não constitui CI integral. Localmente passaram cinco rondas de 33 casos de processos e cinco rondas de sete casos concorrentes por sistema, com ZIP de fontes idêntico.

A medição [das reservas Rust](QUEUE.md#abertura-e-reserva) revelou 131 072 bytes atribuídos para 65 536 bytes declarados em NTFS. A correção fixa o fim antes de materializar. Doze repetições locais em Windows confirmaram as três medições do lote por ronda. Em Linux, cinco rondas no volume de 2 MiB obtiveram duas recusas `ENOSPC` por ronda e devolveram a capacidade integral. Repetir os casos concorrentes em cada revisão e manter visíveis as recusas. O [PR #597](https://github.com/croquete1/BioLab-Workbench/pull/597) reúne a evidência. Falta a revisão independente antes de integrar. Não houve smoke científico.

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
