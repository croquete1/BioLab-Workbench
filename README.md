# BioLab Workbench

**Investigação biomédica computacional · fase inicial**

Plataforma local-first para coordenar ferramentas científicas existentes, reproduzir resultados publicados e apresentar estruturas e simulações moleculares reais numa interface 3D. A prioridade é a utilidade científica demonstrável, não a autonomia ou o aspeto visual isoladamente.

## Estado

A fundação foi integrada pela #4; os módulos de software foram inicialmente integrados pela [#12](https://github.com/croquete1/BioLab-Workbench/pull/12). Ainda não existe uma release instalável nem um laboratório funcional.

- F00: fundação integrada, CI pós-merge aprovado; checklist reconciliada nesta árvore. Regime individual limitado a software, revisão científica independente obrigatória.
- F01: fotografia documental dos 11 candidatos e validação de coerência preparadas; auditoria executável, direitos e decisão arquitetural pendentes.
- F02/F09: esta entrega inclui uma CLI Rust de metadados e um diagnóstico de hardware exclusivamente de leitura. Não são um executor científico nem comprovam capacidade de cálculo.
- Preparação técnica: descrição de referências (#42), relatório local de inventário (#43) e painel de demonstração com fixtures próprias ([PANEL.md](docs/PANEL.md)). O painel não é uma interface científica nem executa tarefas.
- Estado oficial, evidências e bloqueios: [STATUS.md](docs/STATUS.md).
- Nenhum motor científico, modelo, dataset ou interface 3D está ainda integrado.
- Apenas investigação computacional; não é um dispositivo médico, sistema de diagnóstico ou método de aprovação de medicamentos.

## Demonstração portátil

Gerar o pacote ZIP da demonstração com o procedimento em [DEMO.md](docs/DEMO.md). O pacote contém o painel HTML fictício, instruções, licença e hashes; o computador de destino não precisa de Python. Não é uma release instalável nem executa experiências.

## Comparação de inventários

Consultar [HARDWARE.md](docs/HARDWARE.md#comparar-dois-inventários-declarados) para comparar dois inventários v6 guardados, distinguindo valores conhecidos, diferenças e ausência de observação. Não mede hardware, não associa dispositivos nem seleciona backends.

## Relatório local consolidado

Consultar [METADATA.md](docs/METADATA.md) para reunir a descrição e comparação de manifestos e um inventário v6 num relatório JSON coerente, sem execução de tarefas. O exemplo utiliza exclusivamente fixtures próprias. O mesmo envelope pode ser exportado para HTML estático com `--format html`, sem servidor, e o JSON permanece o formato por defeito. Com `--inventory FICHEIRO`, o relatório aceita diretamente a saída de `describe-pair 1` e um inventário v6 local guardado, sem montagem manual do envelope.

## Validação local do software

Os comandos seguintes pressupõem um checkout que contenha os módulos da entrega #12. Não requerem a instalação de motores científicos, modelos ou datasets.

1. Ler [AGENTS.md](AGENTS.md), [roadmap](docs/ROADMAP.md) e [arquitetura](docs/ARCHITECTURE.md).
2. Consultar [inventário de upstreams](docs/UPSTREAMS.md) e [protocolo de validação](docs/VALIDATION.md).
3. Num checkout Git com histórico completo, sincronizar `origin/main` com `git fetch origin main` e executar `python scripts/check_roadmap.py` (Python 3 e Git, sem pacotes externos; CI usa Python 3.13 para cobrir as APIs CPU introduzidas nessa série).
4. Executar `python -m unittest discover -s tests`.
5. Executar `python scripts/check_upstreams.py` para validar a coerência da fotografia documental.
6. Consultar [diagnóstico de hardware](docs/HARDWARE.md) e [contrato Rust](docs/CORE.md); executar apenas os comandos de diagnóstico/validação descritos, sem dados biológicos.
7. Com a toolchain Rust indicada em [CORE.md](docs/CORE.md) já instalada, executar os gates offline aí documentados.
8. A F00 está concluída. A integração de ferramentas externas, modelos ou datasets continua dependente dos critérios aplicáveis da F01 e de revisão independente.

## Princípios

Núcleo em Rust, adaptadores científicos em Python/processos isolados, visualização Mol* candidata. Windows e Linux. Sem APIs pagas obrigatórias. Sem dados de pacientes, sem resultados fabricados, sem decisões terapêuticas automáticas. A interface distingue visualizações de resultados computacionais, resultados experimentais e evidência clínica. O acesso externo é explicitamente autorizado.

Licença do código original: [Apache-2.0](LICENSE), cuja manutenção foi autorizada pelo proprietário por delegação em 2026-12-08. Licenças de código, dados e pesos de terceiros são independentes.

## Engenharia

[Aprendizagem aplicada e critérios de engenharia](docs/ENGINEERING.md) — execução lean, persistência, concorrência, validação, desempenho e interface. Consultar juntamente com AGENTS.md antes de implementar.

## Contribuições e segurança

Consultar [CONTRIBUTING.md](CONTRIBUTING.md) para reservas, testes e revisão de PRs, e [SECURITY.md](SECURITY.md) para reporte responsável. Estes documentos definem o processo; não comprovam que um canal privado esteja configurado.
