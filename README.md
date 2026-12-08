# BioLab Workbench

**Investigação biomédica computacional · fase inicial**

Plataforma local-first para coordenar ferramentas científicas existentes, reproduzir resultados publicados e apresentar estruturas e simulações moleculares reais numa interface 3D. A prioridade é a utilidade científica demonstrável, não a autonomia ou o aspeto visual isoladamente.

## Estado

A main contém a fundação inicial. Os módulos descritos abaixo encontram-se na candidata [#12](https://github.com/croquete1/BioLab-Workbench/pull/12), dependente da [#4](https://github.com/croquete1/BioLab-Workbench/pull/4). Não são uma release instalada ou um laboratório funcional. Consultar STATUS.md para o estado oficial e os bloqueios.

- F00: fundação inicial na main e melhorias na candidata #4; proteção confirmada, revisão independente e integração pendentes.
- F01: fotografia documental dos 11 candidatos e validação de coerência preparadas; auditoria executável, direitos e decisão arquitetural pendentes.
- F02/F09: nesta candidata de integração existem uma CLI Rust de metadados e um diagnóstico de hardware exclusivamente de leitura. Não são um executor científico nem comprovam capacidade de cálculo.
- Estado oficial, evidências e bloqueios: [STATUS.md](docs/STATUS.md).
- Nenhum motor científico, modelo, dataset ou interface 3D está ainda integrado.
- Apenas investigação computacional; não é um dispositivo médico, sistema de diagnóstico ou método de aprovação de medicamentos.

## Validação local da candidata #12

Os comandos seguintes pressupõem um checkout da candidata de integração, não da main inicial. Não requerem a instalação de motores científicos, modelos ou datasets.

1. Ler [AGENTS.md](AGENTS.md), [roadmap](docs/ROADMAP.md) e [arquitetura](docs/ARCHITECTURE.md).
2. Consultar [inventário de upstreams](docs/UPSTREAMS.md) e [protocolo de validação](docs/VALIDATION.md).
3. Num checkout Git com histórico completo, sincronizar `origin/main` com `git fetch origin main` e executar `python scripts/check_roadmap.py` (Python 3 e Git, sem pacotes externos; CI da candidata usa Python 3.13 para cobrir as APIs CPU introduzidas nessa série).
4. Executar `python -m unittest discover -s tests`.
5. Executar `python scripts/check_upstreams.py` para validar a coerência da fotografia documental.
6. Consultar [diagnóstico de hardware](docs/HARDWARE.md) e [contrato Rust](docs/CORE.md); executar apenas os comandos de diagnóstico/validação descritos, sem dados biológicos.
7. Com a toolchain Rust indicada em [CORE.md](docs/CORE.md) já instalada, executar os gates offline aí documentados.
8. Concluir F00/F01 e revisão independente antes de qualquer integração de ferramentas externas, modelos ou datasets.

## Princípios

Núcleo em Rust, adaptadores científicos em Python/processos isolados, visualização Mol* candidata. Windows e Linux. Sem APIs pagas obrigatórias. Sem dados de pacientes, sem resultados fabricados, sem decisões terapêuticas automáticas. A interface distingue visualizações de resultados computacionais, resultados experimentais e evidência clínica. O acesso externo é explicitamente autorizado.

Licença do código original: [Apache-2.0](LICENSE), cuja manutenção foi autorizada pelo proprietário por delegação em 2026-12-08. Licenças de código, dados e pesos de terceiros são independentes.

## Engenharia

[Aprendizagem aplicada e critérios de engenharia](docs/ENGINEERING.md) — execução lean, persistência, concorrência, validação, desempenho e interface. Consultar juntamente com AGENTS.md antes de implementar.

## Contribuições e segurança

Consultar [CONTRIBUTING.md](CONTRIBUTING.md) para reservas, testes e revisão de PRs, e [SECURITY.md](SECURITY.md) para reporte responsável. Estes documentos são propostas de processo na candidata; não comprovam que um canal privado esteja configurado.
