# Inventário preliminar de upstreams

Verificação documental em 2026-12-07; sem instalação, build ou execução. Licenças de código indicadas nas fontes públicas; rever no SHA selecionado. Nenhuma dependência foi ainda incorporada.

| Projeto | Licença de código (preliminar) | Utilização proposta | Gate |
|---|---|---|---|
| [DrugClaw](https://github.com/DrugClaw/DrugClaw) | Apache-2.0 | Runtime Rust candidato, não fork automático | build Windows/Linux, isolamento, comparação custo/benefício |
| [ToolUniverse](https://github.com/mims-harvard/ToolUniverse) | Apache-2.0 | MCP/SDK seletivo | ferramentas permitidas, serviços externos e custos |
| [Biomni](https://github.com/snap-stanford/Biomni) | Apache-2.0 | avaliação de agentes e benchmarks | execução isolada, [licenças dos dados](https://github.com/snap-stanford/Biomni/blob/main/license_info.md) |
| [DeepMol](https://github.com/BioSystemsUM/DeepMol) | BSD-2-Clause | análise computacional e benchmarks | dependências, licenças dos datasets, reprodução |
| [Mol*](https://github.com/molstar/molstar) | MIT | visualização 3D | desempenho e trajetórias públicas |
| [RDKit](https://github.com/rdkit/rdkit) | A confirmar no SHA | química computacional | dependências e formatos |
| [MedGemma](https://github.com/google-health/medgemma) | verificar código/pesos separadamente | leitura e análise científica | termos e VRAM, execução local |
| [OpenMM](https://github.com/openmm/openmm) | A confirmar por componente | motor candidato | benchmark benigno e compatibilidade |
| [GROMACS](https://github.com/gromacs/gromacs) | A confirmar no SHA | motor candidato | benchmark benigno e compatibilidade |
| [AutoDock Vina](https://github.com/ccsb-scripps/AutoDock-Vina) | A confirmar no SHA | benchmark público permitido | licença, limites de aplicação |
| [TDC](https://github.com/mims-harvard/TDC) | A confirmar por dataset | referências de avaliação | origem, direitos, independência e âmbito |

## Fontes candidatas
PubMed, Europe PMC, PubChem, ChEMBL, UniProt, RCSB PDB, Open Targets, ClinicalTrials.gov. Acesso público não equivale a direito de redistribuição; aprovar cada recurso e excluir dados pessoais. Começar por PubMed/Europe PMC.

## Ficha obrigatória de auditoria
Para cada candidato: URL, SHA/tag, licença/NOTICE, licença de dados/pesos, dependências e vulnerabilidades, instalação reproduzível, comandos executados, SO e hardware, tempo/memória/disco, resultado real, custos externos, limites e decisão. Não usar versões flutuantes na integração final.
