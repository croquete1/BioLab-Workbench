# Revisão técnica F01 — recomendações para decisão do proprietário

**Revisão técnica por agente — não independente.** Data: 2026-12-09. Base: main `140274f3de02585445d0801ad32c24b56aafa3a5`. Regime: decisão F01 assistida (AGENTS.md), em vigor desde o merge da #110 em `98c2e941890368b49bf17fa567769d00a4d0b383`. Este documento recomenda; não aprova nada. Cada linha fica **pendente** até o proprietário a decidir explicitamente num PR ou issue, com este SHA.

Fontes: inventário e fotografias por SHA em [UPSTREAMS.md](UPSTREAMS.md), [ADR-001 em CORE.md](CORE.md#adr-001--núcleo-mínimo-ou-fork-integral), dossier [#7](https://github.com/croquete1/BioLab-Workbench/issues/7), incluindo o parecer técnico de outra sessão de agente de 2026-12-09, que esta revisão segue sem o repetir. Não foram consultadas fontes novas, nem descarregado, instalado ou executado nenhum upstream.

## Critério da revisão

1. **Necessidade:** só entra quem resolve uma fase concreta do roadmap que o núcleo próprio não cobre.
2. **Direitos:** licença de código verificada por blob. Dados e pesos exigem os termos primários do titular; sem prova, ficam excluídos.
3. **Superfície e segurança:** são preferíveis bibliotecas com fronteira estreita a runtimes de agentes com rede, serviços ou execução de código gerado (AGENTS.md: "sem código arbitrário gerado por agentes").
4. **Âmbito benigno:** ferramentas de química/estrutura descritiva e reprodução de benchmarks públicos; nada orientado a agentes patogénicos, toxinas ou otimização de virulência.

## F01.3 — ADR-001: núcleo mínimo (B) ou fork integral DrugClaw (A)

**Recomendação: aprovar B (núcleo Rust mínimo próprio, com adaptadores externos em processo separado) e rejeitar A.**

- O lockfile de raiz do DrugClaw tem 595 blocos de pacote, dos quais 587 com origem no registo (não equivale a 595 dependências únicas ou ativas, nem a um custo de manutenção medido), e o manifesto declara clientes de comunicação, HTTP/TLS, armazenamento e observabilidade como dependências diretas. Um fork herdaria uma superfície declarada maior sem necessidade demonstrada. A preferência por B é tecnicamente razoável; não demonstra equivalência funcional nem constitui ADR final comprovado.
- O núcleo próprio já existe sem crates de terceiros, com CI Windows/Linux e provas nas duas máquinas de referência (#105, #107).
- A reutilização seletiva de componentes DrugClaw fica possível mais tarde, componente a componente, com necessidade e direitos comprovados.
- **Condição que continua aberta:** o critério F01.3 exige também "provar contrato de integração". A decisão de arquitetura pode ser registada já, mas o critério só fecha com uma prova do contrato de adaptador (processo externo, versão rejeitada, limites, falha de transporte), com fixtures sem significado biológico. Recomendo isso como próximo trabalho de software.

**Prova sintética:** a reserva F01.3 acrescenta cinco testes de contrato entre o núcleo Rust e um processo Python descartável, cobrindo ida e volta, payload máximo, rejeição antes de I/O, respostas truncadas/versão incorreta e saída não zero. Os testes passaram em Windows/Linux nas toolchains Rust 1.100.1, 1.90.0 e 1.89.0; CI [50598446997](https://github.com/croquete1/BioLab-Workbench/actions/runs/50598446997) terminou 8/8 no SHA `bbf1bb6539b4a0e631c0d9e98a6815b723963f91`. A prova continua sintética e não demonstra isolamento, autorização ou compatibilidade científica. PR #457 permanece draft; F01.3 só fecha após revisão aplicável, merge e CI pós-merge.

## F01.1 — priorização por candidato

Adiar significa ordem de avaliação, não eliminação: F05.2 (RDKit/DeepMol) e F07.1 (OpenMM/GROMACS/Vina) mantêm a aceitação do roadmap. "Prioridade documental" significa completar primeiro a verificação de direitos, versão e composição efetiva da distribuição concreta; não autoriza instalação, importação nem execução.

| Candidato | Fase | Recomendação | Motivo e condições |
|---|---|---|---|
| RDKit (BSD-3-Clause) | F05 | **Prioridade documental** | Biblioteca descritiva estabelecida, fronteira estreita. Condição: avisos da distribuição concreta (wheel PyPI) e versão fixada. |
| Mol* (MIT) | F06 | **Prioridade documental** | Viewer obrigatório pelo roadmap. Condição: escolher uma distribuição concreta (pacote npm `molstar` com versão estável, não o workspace dev 6.0.0-dev.0) e rever os avisos do bundle. |
| OpenMM (MIT/LGPL e componentes) | F07 | **Prioridade documental** | Motor validado e amplamente usado; o licenciamento misto exige identificar os componentes efetivamente ligados (apenas CPU, numa futura avaliação). |
| AutoDock Vina (Apache-2.0) | F07 | **Adiar** | Útil para F07, mas não é preciso antes de F05/F06. Rever quando F07 abrir. |
| GROMACS (LGPL-2.1) | F07 | **Adiar** | Adia-se só a ordem de avaliação; a F07.1 mantém a comparação OpenMM/GROMACS/Vina, sem pressupor equivalência entre motores. |
| DeepMol (BSD-2-Clause) | F05 | **Adiar** | Arrasta um stack de ML pesado; RDKit cobre a análise descritiva inicial. |
| ToolUniverse (Apache-2.0) | F03 | **Adiar, sem runtime integral** | SDK com dependências de rede e serviços externos. Hipótese a validar na F03: um cliente próprio das APIs públicas PubMed/Europe PMC pode ser suficiente; não está comprovado. |
| Biomni (Apache-2.0 código) | F08 | **Excluir por agora** | Runtime de agentes (LangChain) e recursos de dados com condições não comerciais ou proprietárias (license_info.md). Conflita com a regra de não executar código gerado por agentes. |
| DrugClaw (Apache-2.0) | F01.3 | **Excluir como fork** | Ver ADR acima. |
| MedGemma (código Apache-2.0; pesos com termos próprios) | F04 | **Excluir até verificação dos termos dos pesos** | A licença do código não cobre os pesos. Os termos primários e a VRAM necessária (8 GiB nas duas máquinas) têm de ser verificados antes de qualquer download. |
| TDC (código MIT; datasets separados) | F05 | **Adiar** | Os datasets têm direitos próprios; entra com o registo de datasets da F05.1. |

## F01.2 — sem alteração

Os smoke tests continuam sujeitos aos gates originais: isolamento avaliado e provado, revisão e aprovação aplicáveis. Esta revisão não propõe workflows, ambientes nem execuções. O próximo passo de software elegível é a prova do contrato de adaptador do ADR-001 com fixtures sem significado biológico, sem upstreams.

## Decisões pedidas ao proprietário

Marcar cada linha no PR desta revisão, sem alterar as recomendações no texto:

- [ ] ADR-001: aprovar B e rejeitar A (o critério F01.3 continua aberto até à prova do contrato).
- [ ] Dar prioridade documental a RDKit, Mol* e OpenMM (verificação de direitos, versão e composição efetiva; sem execução).
- [ ] Adiar a avaliação de Vina, GROMACS, DeepMol, ToolUniverse e TDC (sem alterar critérios do roadmap).
- [ ] Excluir Biomni, o fork DrugClaw e os pesos MedGemma até haver nova evidência.

Registo: as quatro decisões foram aprovadas pelo proprietário em regime F01 assistido a 2026-12-10, marcadas no [#111](https://github.com/croquete1/BioLab-Workbench/pull/111) (merge `12c4bf35a789c68e9515c8802929785991b009a2`).

Nenhum critério da checklist muda com esta revisão; a contagem mantém-se em 3/47.

## F01.3 — limite de saída do fixture (PR #457)

Na revisão técnica da prova entre processos, `finish_fixture` usava `read_to_end` sem limite. Um fixture defeituoso podia emitir stdout indefinidamente antes do watchdog e esgotar a memória do executor. O commit `56e03d1ebea2740ad0efe69de4bd24661f070c7c` limita a captura a `MAX_FRAME_BYTES + 1`, termina e recolhe o filho ao detetar excesso, e acrescenta um único ID de regressão que produz saída contínua; os cinco casos anteriores continuam com as mesmas identidades. Validação local em Windows: teste Rust de processo 6/6, Clippy com `-D warnings`, rustfmt, validador Python da referência 15/15, compilação sintática do fixture e `git diff --check` passaram. O CI cross-platform da PR no SHA documental final ainda é necessário. A prova continua sintética: não demonstra limites do transporte de produção, isolamento, autorização ou compatibilidade científica. PR #457 permanece draft; F01.3 não fecha sem revisão aplicável, CI, integração e CI pós-merge. Esta é revisão técnica do agente, não revisão independente.
