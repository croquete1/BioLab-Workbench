# Inventário preliminar de upstreams

Verificação documental em 2026-12-07; sem instalação, build ou execução. Os commits observados e documentos de licença estão identificados abaixo; não são versões aprovadas para integração. Rever os componentes efetivamente selecionados. Nenhuma dependência foi ainda incorporada.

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
| [AutoDock Vina](https://github.com/forlilab/AutoDock-Vina) | A confirmar no SHA | benchmark público permitido | licença, limites de aplicação |
| [TDC](https://github.com/mims-harvard/TDC) | A confirmar por dataset | referências de avaliação | origem, direitos, independência e âmbito |

## Fontes candidatas
PubMed, Europe PMC, PubChem, ChEMBL, UniProt, RCSB PDB, Open Targets, ClinicalTrials.gov. Acesso público não equivale a direito de redistribuição; aprovar cada recurso e excluir dados pessoais. Começar por PubMed/Europe PMC.

## Ficha obrigatória de auditoria
Para cada candidato: URL, SHA/tag, licença/NOTICE, licença de dados/pesos, dependências e vulnerabilidades, instalação reproduzível, comandos executados, SO e hardware, tempo/memória/disco, resultado real, custos externos, limites e decisão. Não usar versões flutuantes na integração final.

## Fotografia de proveniência (2026-12-07)

Consolidada da issue [#7](https://github.com/croquete1/BioLab-Workbench/issues/7). As onze entradas têm referência de código e documento de licença; licenças de dependências, dados e pesos não estão aprovadas. Nenhum pacote, modelo ou dataset instalado. Não executar ferramentas científicas nesta etapa.

| Upstream | Commit observado | Documento de licença |
|---|---|---|
| DrugClaw | `960a6e0e5935533099dcd1774f6d1280e7d59d55` | [Apache-2.0](https://github.com/DrugClaw/DrugClaw/blob/960a6e0e5935533099dcd1774f6d1280e7d59d55/LICENSE) |
| ToolUniverse | `60296045c6cee8e72c899e7b727e2f153847c6fa` | [Apache-2.0](https://github.com/mims-harvard/ToolUniverse/blob/60296045c6cee8e72c899e7b727e2f153847c6fa/LICENSE) |
| Biomni | `77488682d7f687486742a19f5177a1ea37cfb698` | [Apache-2.0](https://github.com/snap-stanford/Biomni/blob/77488682d7f687486742a19f5177a1ea37cfb698/LICENSE) |
| DeepMol | `6aeeb4047e15219c981b56f217167dc04abb8ca8` | [BSD-2-Clause](https://github.com/BioSystemsUM/DeepMol/blob/6aeeb4047e15219c981b56f217167dc04abb8ca8/LICENSE) |
| Mol* | `a1748dced5c8643b5d4f22285d1543de0ba35408` | [MIT](https://github.com/molstar/molstar/blob/a1748dced5c8643b5d4f22285d1543de0ba35408/LICENSE) |
| RDKit | `1566c608bf27b20629b3f5c3c6390c5ae247c12d` | [BSD-3-Clause](https://github.com/rdkit/rdkit/blob/1566c608bf27b20629b3f5c3c6390c5ae247c12d/license.txt) |
| GROMACS | `05a553da8ab70cec2657bb669adbc3927ba42d64` | [LGPL-2.1 (texto COPYING)](https://github.com/gromacs/gromacs/blob/05a553da8ab70cec2657bb669adbc3927ba42d64/COPYING) |
| OpenMM | `62e7bb9d171a8aad2934d08c6fa0e73e99edf6a4` | [Licenciamento misto, MIT/LGPL e componentes](https://github.com/openmm/openmm/blob/62e7bb9d171a8aad2934d08c6fa0e73e99edf6a4/docs-source/licenses/Licenses.txt) |
| AutoDock Vina (forlilab) | `bb64e5e26b520569a86360d69248069b5e665b3f` | [Apache-2.0](https://github.com/forlilab/AutoDock-Vina/blob/bb64e5e26b520569a86360d69248069b5e665b3f/LICENSE) |
| MedGemma (código) | `311b0458271d1b632995b1167ac7475741ed8415` | [Apache-2.0](https://github.com/Google-Health/medgemma/blob/311b0458271d1b632995b1167ac7475741ed8415/LICENSE); não abrange automaticamente pesos |
| TDC (código) | `c310c35f27e3f506411018ac43d97b8ba23ca652` | [MIT](https://github.com/mims-harvard/TDC/blob/c310c35f27e3f506411018ac43d97b8ba23ca652/LICENSE); não abrange automaticamente datasets |

### Pendências da F01.1

O validador local fixa também os onze SHAs observados nesta fotografia. Alterar simultaneamente a coluna e a ligação não é suficiente para atualizar uma referência: uma nova fotografia exige revisão documental explícita e atualização coordenada dos valores fixados. A verificação local não confirma existência remota, validade jurídica ou direitos de utilização.

- Confirmar avisos e licenças de componentes e dependências efetivamente selecionados, termos de dados/pesos e direitos de redistribuição.
- Revisão humana de segurança e âmbito autorizado antes de qualquer integração ou execução.
- A fotografia não constitui aprovação de versões, validação funcional ou fecho de critério.
