# Estado e continuidade

2026-12-07 — BioLab Workbench.

## Estado oficial
- Main: `d03a5aa805b4c2376bdce5a9e1463ccf7e5a203c`. 0/39 critérios encerrados; 0/13 fases encerradas.
- Nome, proprietário e visibilidade confirmados. Aprovação da licença Apache-2.0 original, responsabilidades e proteção da main ainda por confirmar.
- Nenhum upstream, motor científico, modelo, dataset ou interface 3D integrado. Não antecipar execução nem reduzir gates.

## Lotes e evidência anterior à consolidação

| Lote | HEAD observado | CI | Âmbito |
|---|---|---|---|
| #4 | `f6718e377e59a1f02749cc4d8581e1e2136922db` | [47903902190](https://github.com/croquete1/BioLab-Workbench/actions/runs/47903902190) PASS Windows/Ubuntu | Fundação, roadmap 0.2, governação, engenharia e fotografia documental |
| #8 | `77b22a713a7656437d22cfc10cb2f9144237dfb1` | [47907925817](https://github.com/croquete1/BioLab-Workbench/actions/runs/47907925817) PASS Windows/Ubuntu | Coerência interna de 11 referências de proveniência |
| #10 | `4296d3b8b100d62aae0675a9bad132bf2f91eae9` | [47917776701](https://github.com/croquete1/BioLab-Workbench/actions/runs/47917776701) PASS Windows/Ubuntu | Diagnóstico de hardware sem cargas |
| #12 | `1e249c9b5d424acdf91e3de535f396baa6814875` | [47921806448](https://github.com/croquete1/BioLab-Workbench/actions/runs/47921806448) PASS 4 jobs | Contrato Rust de metadados, 40 testes por SO |

A fundação #4 foi atualizada no commit `4443626e86a6b16caf5904493d11317a68c0e459`: rejeição de marcadores de evidência duplicados, incluindo malformados, e verificação de ancestralidade sem refs Git de substituição. CI [47925137798](https://github.com/croquete1/BioLab-Workbench/actions/runs/47925137798) aprovado. A candidata reconciliada d2fd088 passou no [run 47925346261](https://github.com/croquete1/BioLab-Workbench/actions/runs/47925346261). A fundação atualizada no commit `e05040dc1064bf206964e7d5d9d91f4307e279d0` isola variáveis Git herdadas, ignora grafts e exige a raiz de um checkout; inclui quatro testes adicionais. As provas anteriores não substituem o CI do novo SHA.

A candidata de integração #12 reúne os lotes #8, #10 e #12 sobre a mesma fundação #4, preservando os commits originais como pais. Os resultados anteriores não validam a candidata combinada. As PRs #8 e #10 foram encerradas administrativamente, sem merge ou eliminação de branches, após CI combinado [47922928629](https://github.com/croquete1/BioLab-Workbench/actions/runs/47922928629) aprovado no SHA c0da263 (Python 109/108 PASS, Rust 40 por SO). A #4 continua separada, pois é o gate de fundação.

## Limites e próximos passos
- F00: obter revisão independente e confirmar licença/responsabilidades/proteções, autorização aplicável e CI pós-merge.
- F01.1: rever direitos, dependências, componentes e âmbito. A fotografia documental e o validador não constituem prova jurídica, funcional ou científica.
- F02.1/F09.1: protótipos de metadados e inventário preparados; capacidades físicas e quotas não verificadas. Falta decisão arquitetural e restante aceitação. Nenhum critério fechado.
- CI da fundação e05040d: [47926104970](https://github.com/croquete1/BioLab-Workbench/actions/runs/47926104970), 20 testes aprovados por SO. CI combinado c5f1f6c: [47926295680](https://github.com/croquete1/BioLab-Workbench/actions/runs/47926295680), quatro jobs aprovados, 115/114 testes Python e 40 Rust por SO. Novo lote: fixação dos 11 SHAs de proveniência e regressões contra alterações coordenadas; CI [47929505093](https://github.com/croquete1/BioLab-Workbench/actions/runs/47929505093) aprovado nos quatro jobs do commit 6c389d5. Novo lote de robustez: grupos CPU Linux disjuntos com armazenamento partilhado e leitura VRAM AMD limitada antes da análise; quatro regressões definidas. CI [47931483173](https://github.com/croquete1/BioLab-Workbench/actions/runs/47931483173) aprovado nos quatro jobs do commit 5345eba. Novo lote: captura limitada em memória para as duas consultas fixas de inventário gráfico, sem recolher stderr; sete regressões definidas. CI [47932509285](https://github.com/croquete1/BioLab-Workbench/actions/runs/47932509285) aprovado nos quatro jobs do commit cb252e1. Novo lote: limites de leitura dos atributos PCI e de /proc/meminfo, quatro regressões definidas; CI do novo SHA pendente. Revisão independente continua pendente. Não integrar na main sem os gates aplicáveis.
- Registo histórico: CI de consolidação F00 no SHA 85b07834 falhou antes dos jobs (run 47900635123); repetição HTTP 403, causa não confirmada. CI posterior do SHA f6718e3 aprovado. Não confundir recuperação do CI com resolução de causa.

Os validadores verificam formato/coerência e, no roadmap, ancestralidade Git; não comprovam mérito científico. A CLI Rust não verifica conteúdo, não aprova resultados e não executa adaptadores.
