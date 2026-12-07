# Estado e continuidade

2026-12-07 — fundação inicial em croquete1/BioLab-Workbench.

- Estado oficial: 0/39 critérios encerrados; 0/13 fases encerradas. Nome, proprietário e visibilidade confirmados; aprovação da licença Apache-2.0 original ainda pendente.
- Lote de fundação na PR #4: integra os contributos de #2 (gestão adaptativa CPU/GPU, roadmap 0.2), #4 (validador de evidência e CI Windows/Linux) e #6 (engenharia aplicada). Histórico preservado. AGENTS.md referencia ENGINEERING.md.
- Evidência anterior à consolidação: #4, HEAD 0987456ad3ee6653773bf331117e95453e935849, CI Windows e Ubuntu PASS, https://github.com/croquete1/BioLab-Workbench/actions/runs/47897308940. Não reutilizar como evidência do novo HEAD. CI do lote 85b07834a35fad99d2ef7769ef7713ec338e32ed: startup_failure (run 47900635123), zero jobs; tentativa de repetição rejeitada com HTTP 403. Causa não confirmada. CI posterior f6718e377e59a1f02749cc4d8581e1e2136922db aprovado em Windows/Ubuntu ([47903902190](https://github.com/croquete1/BioLab-Workbench/actions/runs/47903902190)). Correção adicional: rejeitar marcadores de evidência duplicados mesmo malformados e desativar refs Git de substituição na verificação. CI do novo SHA pendente; revisão independente, autorização aplicável, proteção da main e CI pós-merge continuam por confirmar.
- F01.1: fotografia documental dos 11 candidatos consolidada em UPSTREAMS.md; findings de manifestos na issue #7. Nenhum upstream, modelo ou dataset instalado, importado ou executado. Não confundir licença de código com direitos de pesos/dados.
- Próximo bloqueio: integrar o lote F00 após gates; confirmar aprovação da licença, responsabilidades e proteções. Depois completar a F01.1 com revisão de âmbito, direitos e componentes. Não avançar para execução de ferramentas sem os gates aplicáveis.

O validador verifica estrutura, formato e ancestralidade de evidência na main sincronizada, não mérito científico. As capacidades de hardware são requisitos, não resultados medidos.
