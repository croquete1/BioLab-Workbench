# Estado do projeto

Atualizado a 2026-12-27. A fonte oficial dos critérios é o [roadmap](ROADMAP.md); as entregas e provas anteriores estão no [histórico](HISTORICO.md).

**6 de 47 critérios e 2 de 14 fases encerrados (F00 e F01).**

## Fases encerradas

- **F00 — Fundação e governação.** Encerrada com evidência na main.
- **F01 — Auditoria e seleção de upstreams.** RDKit, OpenMM e Mol* passaram nos smoke tests em Linux e Windows, e o proprietário aceitou a arquitetura de núcleo mínimo com adaptadores externos ([ADR-001, opção B](ADR-001.md#adr-001--núcleo-mínimo-ou-fork-integral)). As decisões seguiram o regime F01 assistido do [AGENTS.md](../AGENTS.md): revisão técnica por agente, não independente, sujeita a revisão posterior. Não autorizam integração, execução científica nem redistribuição.

## Fase atual: F02 — Núcleo local e isolamento

| Critério | O que existe | O que falta |
| --- | --- | --- |
| F02.1 | CLI Rust, inventário e [conferência do descritor, pedidos e respostas](ADAPTERS.md#conferir-o-descritor-de-um-lote-com-o-catálogo) com o catálogo e os limites do processo. Transporte sintético `fixture-echo` | Operações reais e aceitação integral do contrato; nenhum candidato foi chamado através dele |
| F02.2 | [Fila persistente](QUEUE.md#contrato-sintético-por-tentativa) com idempotência de pedidos, saídas por tentativa, recuperação, cancelamento e retoma em lote | Integração supervisionada com isolamento revisto e prova de ausência de processos órfãos |
| F02.3 | [Diretório de trabalho exclusivo](QUEUE.md#diretório-de-trabalho-exclusivo-por-tarefa-f023-proposta) por tarefa, com saídas permitidas e [provas nativas de limites](QUEUE.md#limites-nativos-do-processo-de-eco) | Confinamento do produto, quotas físicas e testes de escape; exige revisão independente |

### Desenvolvimento em curso

[Reserva #596](https://github.com/croquete1/BioLab-Workbench/issues/596) pelo agente em `codex/f02-nucleo-supervisao`. Base `3fe165864e1b462945108f52d96b500f66a8a243`. Integra a preparação anterior das #9 e #11 até `48495a7d77ada209e6339b45eff0d7bfa7c565d1`. Âmbito em `src/`, `examples/`, módulos de inventário e validação em `scripts/`, testes, documentação e cobertura. O proprietário solicitou a publicação no GitHub. Revisão técnica por agente, sem independência.

O [guia da F02](F02.md) cobre a comparação de requisitos, a revisão de interrupções, o cancelamento e a deteção de áreas divergentes. A [evidência local anterior](F02-HISTORICO.md) distingue a perda do supervisor, do observador e da guarda original. Só uma guarda conservada em memória pode conferir a limpeza. O histórico e a simples ausência de uma pasta não a substituem.

Aceitação técnica do lote em Windows e Linux

- F02.1 — ligar a identidade do contrato aos requisitos, inventário e respostas sem aceitar descritores trocados ou promover recursos desconhecidos.
- F02.2 — demonstrar conservação da custódia durante falhas de processo, de escrita e de confirmação. Provar cancelamento e reconciliação sem repetição de efeitos nem alteração de tarefas alheias.
- F02.3 — conferir saídas e quotas antes de produzir efeitos. Verificar concorrência, recusas reais e preservação de conteúdo sem prova de posse. Manter a revisão independente e a autorização aplicáveis antes de ativar isolamento ou execução de candidatos.

Na integração `0415377697b2adb81f0272bfe6b6ea284f822388` sobre `3fe165864e1b462945108f52d96b500f66a8a243`, o [CI da proposta #597](https://github.com/croquete1/BioLab-Workbench/actions/runs/52122842000) passou os oito jobs de software. O smoke científico não foi solicitado. A prova refere-se à integração inicial das frentes e não a alterações posteriores. A [continuação após recusa](QUEUE.md#continuidade-após-uma-recusa-do-sistema) acrescenta uma via explícita para o caso em que o observador ainda conserva o inventário.

O [CI de `388aaec089cb8d3d4ff3b225855a983ed9e044f9`](https://github.com/croquete1/BioLab-Workbench/actions/runs/52126447462) passou os oito jobs de software após a correção do [teste de histórico](ENGINEERING.md#supervisão-da-fila) e a ligação entre lote e inventário. A [demonstração de três tarefas](F02.md#experimentar-o-ciclo-de-uma-tarefa) e a integração de estados nativos são posteriores a esse SHA. A prova de cada revisão consta do [PR #597](https://github.com/croquete1/BioLab-Workbench/pull/597).

O [CI de `61c3251cd40a2d44ca2781ba6a724d5645f9c9a9`](https://github.com/croquete1/BioLab-Workbench/actions/runs/52127963162) passou os oito jobs de software com o contrato da fila e a recusa de respostas tardias. A prova posterior do processo limitado tem validação própria.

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

Avançar na F02 com o contrato de adaptador e a supervisão de processos, com reserva própria e os gates do [AGENTS.md](../AGENTS.md).
