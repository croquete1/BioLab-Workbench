# Estado e continuidade

2026-12-07 — fundação inicial em croquete1/BioLab-Workbench. 0/39 critérios e 0/13 fases encerrados. Nenhum upstream instalado ou validado. Nome e visibilidade confirmados no repositório público; licença inicial proposta e revisão pendente.

Próximo trabalho: concluir os gates F00 e iniciar F01.1–F01.3, pela auditoria mínima do DrugClaw e ToolUniverse, sem abrir implementação de funcionalidades. Registar evidências e decisão de arquitetura antes de importar código. Não descarregar modelos ou datasets por defeito.

Validação local do roadmap original: `python scripts/check_roadmap.py` PASS (0/39); `python -m unittest discover -s tests` PASS (3 testes). Sem validação Windows, CI remoto ou build científico. Revalidar a versão publicada antes de encerrar F00.3.

Revisão 0.2 — prioridade de aproveitamento adaptativo CPU/GPU explicitada em F02/F09, sem alterar contagens nem antecipar F11. Apenas alterações documentais; testes reais de hardware, backend, gestão térmica e CI permanecem pendentes.
