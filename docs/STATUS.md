# Estado do projeto

Atualizado a 2026-12-27. A fonte oficial dos critérios é o [roadmap](ROADMAP.md); as entregas e provas anteriores estão no [histórico](HISTORICO.md).

**6 de 47 critérios e 2 de 14 fases encerrados (F00 e F01).**

## Fases encerradas

- **F00 — Fundação e governação.** Encerrada com evidência na main.
- **F01 — Auditoria e seleção de upstreams.** RDKit, OpenMM e Mol* passaram nos smoke tests em Linux e Windows, e o proprietário aceitou a arquitetura de núcleo mínimo com adaptadores externos ([ADR-001, opção B](ADR-001.md#adr-001--núcleo-mínimo-ou-fork-integral)). As decisões seguiram o regime F01 assistido do [AGENTS.md](../AGENTS.md): revisão técnica por agente, não independente, sujeita a revisão posterior. Não autorizam integração, execução científica nem redistribuição.

## Fase atual: F02 — Núcleo local e isolamento

| Critério | O que existe | O que falta |
| --- | --- | --- |
| F02.1 | CLI de metadados, inventário de hardware, descritor de adaptador e contrato de mensagens v1, provado com um processo sintético (`fixture-echo`) | Operações reais e aceitação integral do contrato; nenhum candidato foi chamado através dele |
| F02.2 | [Fila persistente](QUEUE.md#fila-persistente-de-tarefas-f022-primeira-fatia) com estados explícitos, recuperação, cancelamento e retoma em lote | Integração supervisionada com isolamento revisto e prova de ausência de processos órfãos |
| F02.3 | [Diretório de trabalho exclusivo](QUEUE.md#diretório-de-trabalho-exclusivo-por-tarefa-f023-proposta) por tarefa, com lista de saídas permitidas e limites | Isolamento do produto, quotas e testes de escape; exige revisão independente |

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
