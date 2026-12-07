# BioLab Workbench

**Investigação biomédica computacional · fase inicial**

Plataforma local-first para coordenar ferramentas científicas existentes, reproduzir resultados publicados e apresentar estruturas e simulações moleculares reais numa interface 3D. A prioridade é a utilidade científica demonstrável, não a autonomia ou o aspeto visual isoladamente.

## Estado

- F00: fundação documental publicada; revisão independente e gates ainda pendentes.
- F01: auditoria executável dos upstreams, por iniciar.
- Nenhum motor científico, modelo, dataset ou interface 3D está ainda integrado.
- Apenas investigação computacional; não é um dispositivo médico, sistema de diagnóstico ou método de aprovação de medicamentos.

## Arranque

1. Ler [AGENTS.md](AGENTS.md), [roadmap](docs/ROADMAP.md) e [arquitetura](docs/ARCHITECTURE.md).
2. Consultar [inventário de upstreams](docs/UPSTREAMS.md) e [protocolo de validação](docs/VALIDATION.md).
3. Num checkout Git com histórico completo, sincronizar `origin/main` com `git fetch origin main` e executar `python scripts/check_roadmap.py` (Python 3 e Git, sem pacotes externos).
4. Executar `python -m unittest discover -s tests`.
5. Iniciar F01 sem importar código ou descarregar modelos/dados antes de verificar licenças, versões e requisitos.

## Princípios

Núcleo em Rust, adaptadores científicos em Python/processos isolados, visualização Mol* candidata. Windows e Linux. Sem APIs pagas obrigatórias. Sem dados de pacientes, sem resultados fabricados, sem decisões terapêuticas automáticas. A interface distingue visualizações de resultados computacionais, resultados experimentais e evidência clínica. O acesso externo é explicitamente autorizado.

Licença do código original: Apache-2.0, proposta inicial a confirmar pelo proprietário. Licenças de código, dados e pesos de terceiros são independentes.

## Engenharia

[Aprendizagem aplicada e critérios de engenharia](docs/ENGINEERING.md) — execução lean, persistência, concorrência, validação, desempenho e interface. Consultar juntamente com AGENTS.md antes de implementar.
