# BioLab Workbench

**Investigação biomédica computacional · fase inicial**

Plataforma local-first para coordenar ferramentas científicas existentes, reproduzir resultados publicados e apresentar estruturas e simulações moleculares reais numa interface 3D. A prioridade é a utilidade científica demonstrável, não a autonomia ou o aspeto visual isoladamente.

## Estado

- F00: fundação inicial na main e melhorias na candidata #4; proteção confirmada, regime individual temporário para software elegível e integração pendente; revisão científica independente permanece obrigatória.
- F01: auditoria executável dos upstreams, por iniciar.
- Nenhum motor científico, modelo, dataset ou interface 3D está ainda integrado.
- Apenas investigação computacional; não é um dispositivo médico, sistema de diagnóstico ou método de aprovação de medicamentos.

## Arranque

1. Ler [AGENTS.md](AGENTS.md), [roadmap](docs/ROADMAP.md) e [arquitetura](docs/ARCHITECTURE.md).
2. Consultar [inventário de upstreams](docs/UPSTREAMS.md) e [protocolo de validação](docs/VALIDATION.md).
3. Num checkout Git com histórico completo, sincronizar `origin/main` com `git fetch origin main` e executar `python scripts/check_roadmap.py` (Python 3 e Git, sem pacotes externos).
4. Executar `python -m unittest discover -s tests`.
5. Concluir os gates F00 antes de avançar para F01; não importar código nem descarregar modelos/dados sem verificar licenças, versões, requisitos e autorização.

## Princípios

Núcleo em Rust, adaptadores científicos em Python/processos isolados, visualização Mol* candidata. Windows e Linux. Sem APIs pagas obrigatórias. Sem dados de pacientes, sem resultados fabricados, sem decisões terapêuticas automáticas. A interface distingue visualizações de resultados computacionais, resultados experimentais e evidência clínica. O acesso externo é explicitamente autorizado.

Licença do código original: [Apache-2.0](LICENSE), cuja manutenção foi autorizada pelo proprietário por delegação em 2026-12-08. Licenças de código, dados e pesos de terceiros são independentes.

## Engenharia

[Aprendizagem aplicada e critérios de engenharia](docs/ENGINEERING.md) — execução lean, persistência, concorrência, validação, desempenho e interface. Consultar juntamente com AGENTS.md antes de implementar.
