# Inventário preliminar de upstreams

Verificação documental em 2026-12-07 e 2026-12-08; sem instalação, build ou execução. Os commits observados e documentos de licença estão identificados abaixo; não são versões aprovadas para integração. Rever os componentes efetivamente selecionados. Nenhuma dependência foi ainda incorporada.

| Projeto | Licença de código (preliminar) | Utilização proposta | Gate |
|---|---|---|---|
| [DrugClaw](https://github.com/DrugClaw/DrugClaw) | Apache-2.0 | Runtime Rust candidato, não fork automático | build Windows/Linux, isolamento, comparação custo/benefício |
| [ToolUniverse](https://github.com/mims-harvard/ToolUniverse) | Apache-2.0 | MCP/SDK seletivo | ferramentas permitidas, serviços externos e custos |
| [Biomni](https://github.com/snap-stanford/Biomni) | Apache-2.0 | avaliação de agentes e benchmarks | execução isolada, [licenças dos dados](https://github.com/snap-stanford/Biomni/blob/77488682d7f687486742a19f5177a1ea37cfb698/license_info.md) |
| [DeepMol](https://github.com/BioSystemsUM/DeepMol) | BSD-2-Clause | análise computacional e benchmarks | dependências, licenças dos datasets, reprodução |
| [Mol*](https://github.com/molstar/molstar) | MIT | visualização 3D | desempenho e trajetórias públicas |
| [RDKit](https://github.com/rdkit/rdkit) | BSD-3-Clause (documento principal) | química computacional | dependências e formatos |
| [MedGemma](https://github.com/google-health/medgemma) | Apache-2.0 (código); pesos por rever | leitura e análise científica | termos e VRAM, execução local |
| [OpenMM](https://github.com/openmm/openmm) | MIT/LGPL e componentes; âmbito por rever | motor candidato | benchmark benigno e compatibilidade |
| [GROMACS](https://github.com/gromacs/gromacs) | LGPL-2.1 (texto COPYING); componentes por rever | motor candidato | benchmark benigno e compatibilidade |
| [AutoDock Vina](https://github.com/forlilab/AutoDock-Vina) | Apache-2.0 (documento principal) | benchmark público permitido | licença, limites de aplicação |
| [TDC](https://github.com/mims-harvard/TDC) | MIT (código); datasets por rever | referências de avaliação | origem, direitos, independência e âmbito |

A coluna de licença identifica apenas o documento principal do código no commit fixado. Não concede aprovação de integração, não caracteriza a licença de todos os componentes e não cobre automaticamente pesos ou datasets.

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

## Auditoria estática dos manifestos — evidência consolidada

Registo originalmente publicado na [issue #7, comentário 7493479574](https://github.com/croquete1/BioLab-Workbench/issues/7#issuecomment-7493479574). A tabela consolida essa inspeção anterior dos manifestos nos commits fixados; não representa uma nova auditoria, aprovação de dependências ou execução.

| Candidato | Manifesto observado | Observação de engenharia | Decisão provisória |
|---|---|---|---|
| DrugClaw | [Cargo.toml](https://github.com/DrugClaw/DrugClaw/blob/960a6e0e5935533099dcd1774f6d1280e7d59d55/Cargo.toml) | O binário raiz inclui clientes Telegram, Discord e Matrix, além de rede e serviços, mesmo com features por defeito vazias. | Não adotar o runtime integral por conveniência; ver ADR-001 preliminar em [CORE.md](CORE.md). |
| ToolUniverse | [pyproject.toml](https://github.com/mims-harvard/ToolUniverse/blob/60296045c6cee8e72c899e7b727e2f153847c6fa/pyproject.toml) | Python >=3.10; dependências de rede e bibliotecas nativas na base, extras com condições distintas. | Não presumir instalação leve, funcionamento offline ou custo zero. |
| Biomni | [pyproject.toml](https://github.com/snap-stanford/Biomni/blob/77488682d7f687486742a19f5177a1ea37cfb698/pyproject.toml) | Python >=3.11; dependências incluem LangChain, Pydantic e dotenv. | Não presumir independência de fornecedores ou dados externos; não executar agentes. |
| DeepMol | [setup.cfg](https://github.com/BioSystemsUM/DeepMol/blob/6aeeb4047e15219c981b56f217167dc04abb8ca8/setup.cfg), [setup.py](https://github.com/BioSystemsUM/DeepMol/blob/6aeeb4047e15219c981b56f217167dc04abb8ca8/setup.py) | Python >=3.10; dependências nativas e referência Git não fixada nos metadados. | Não aprovar referências móveis nem assumir que a referência é utilizada na instalação. |
| Mol* | [package.json](https://github.com/molstar/molstar/blob/a1748dced5c8643b5d4f22285d1543de0ba35408/package.json) | Manifesto raiz privado, Node >=22.13.0. | Distinguir requisitos de desenvolvimento dos artefactos distribuídos. |

Os restantes seis candidatos eram inicialmente abrangidos apenas pela fotografia de proveniência; a inspeção complementar dos seus manifestos encontra-se no último registo deste documento. Não extrapolar esta tabela para requisitos transitivos, CVEs, licenças de componentes, compatibilidade ou custos efetivos.

A hipótese preferencial de engenharia continua a ser um núcleo próprio mínimo, sem importar runtime de terceiros. O protótipo Rust atual valida exclusivamente metadados; não decide a F01.3, não substitui a avaliação de segurança nem autoriza qualquer integração científica. F01.1–F01.3 permanecem abertas.

Regra de apresentação da fotografia: o documento tem formato Markdown restrito, sem HTML bruto nem blocos delimitados de código. Aceitam-se terminações LF, CRLF e CR; separadores Unicode ou de controlo não podem criar linhas de tabela. A tabela deve ser contínua, precedida de linha vazia e terminar antes de um cabeçalho Markdown válido; referências invisíveis ou linhas soltas não contam como inventário. A verificação continua estritamente documental.

## Verificação adicional de licenciamento — 2026-12-08

Foram consultadas as árvores de raiz dos onze commits fixados e os documentos principais de licença dos onze candidatos, em dois lotes de consulta. Os cinco documentos inicialmente identificados apenas pela árvore foram consultados no segundo lote; os blobs devolvidos pela API coincidem com os pins. A identificação do texto principal não equivale a revisão jurídica integral. A ausência de um NOTICE autónomo na raiz não prova a sua inexistência em subdiretórios ou dependências. Os identificadores abaixo são blobs Git observados, não hashes SHA-256 de distribuição. Nenhum pacote, peso ou dataset foi descarregado, instalado ou executado.

| Candidato | Documento principal — blob Git | Observação documental |
|---|---|---|
| DrugClaw | `b21f1ce9050ab1ffa5a5e6d18a6ba7fa9381a121` | Texto Apache-2.0 consultado; preservar avisos e condições de redistribuição aplicáveis. |
| ToolUniverse | `7a25c9590b413d27ec5022c0db3ac7fc78b6a84d` | Texto Apache-2.0 consultado; confirmar avisos dos componentes selecionados. |
| Biomni | `261eeb9e9f8b2b4b0d119366dda99c6fd7d35c64` | Texto Apache-2.0 consultado; [license_info.md](https://github.com/snap-stanford/Biomni/blob/77488682d7f687486742a19f5177a1ea37cfb698/license_info.md) identificado; tem blob `a1854628db667ac59485478a023c1b10f3add80f`; documento consultado posteriormente (ver revisão de direitos de dados); direitos concretos ainda por verificar. |
| DeepMol | `592b31d63342831ccba9198579166886b05d56a1` | Texto BSD-2-Clause consultado; preservar avisos, condições e exclusões de garantia. |
| Mol* | `28cd5a5a9fa4ddcf561eaab15bfcd47b0d0b71cc` | Texto MIT consultado; preservar avisos de copyright e licença. |
| RDKit | `a44b4f5514d036de96f06f3cded34f634fd14cde` | BSD-3-Clause: preservar avisos, condições e exclusões de garantia; sem endosso implícito. O setup.cfg da raiz contém configuração de formatação, não um inventário de dependências. |
| GROMACS | `58af0d3787aec7d6f8d833535d64879156e7ec23` | COPYING contém LGPL-2.1; rever obrigações por componente antes de distribuir. CMakeLists.txt identificado, não inspecionado. |
| OpenMM | `e87905a0f3a46cc8a3c3b2cd0cba6405b5ae5516` | Documento de licenças em docs-source/licenses: licenças distintas por componente e bibliotecas incorporadas. Não atribuir uma licença única à distribuição. CMakeLists.txt identificado, não inspecionado. |
| AutoDock Vina (forlilab) | `d645695673349e3947e8e5ae42332d0ac3164cd7` | Texto Apache-2.0; confirmar avisos e dependências da distribuição concreta. Não foi identificado manifesto de empacotamento na raiz pelos nomes pesquisados. |
| MedGemma (código) | `d645695673349e3947e8e5ae42332d0ac3164cd7` | Texto Apache-2.0 do código; não concede automaticamente direitos sobre pesos. Não foi identificado manifesto de empacotamento na raiz pelos nomes pesquisados. |
| TDC (código) | `2a7316d89723c9117c73eba2686db20bbc752968` | MIT do código; preservar avisos. requirements.txt, setup.py e setup.cfg observados na raiz; dependências não auditadas. Direitos de datasets separados. |

Nos onze commits não foi observado um ficheiro NOTICE ou COPYRIGHT autónomo na raiz com esses nomes. A pesquisa inicial foi não recursiva; o levantamento complementar abaixo explicita os resultados da árvore completa devolvida pela API. Este levantamento de licenças, isoladamente, não conta como inspeção de manifestos. O registo complementar de manifestos distingue as duas evidências e não resolve licenças transitivas, vulnerabilidades, compatibilidade ou instalação.

O validador documental exige ainda que a tabela-resumo contenha os onze projetos, os repositórios e os rótulos de licença revistos, incluindo as ressalvas de pesos e dados. Rejeita colunas adicionais e linhas soltas, incluindo linhas indentadas, malformadas ou sem delimitador externo após as tabelas-resumo e de blobs, até à secção seguinte. A prosa contextual sem estrutura de tabela e as tabelas de outras secções continuam permitidas. Não interpreta a adequação jurídica das propostas. Confirma também a correspondência exata entre os onze candidatos e os blobs Git registados nesta tabela. Um blob pode ser partilhado por candidatos distintos; a unicidade exigida é por candidato. Não consulta o Git remoto nem verifica o mérito das observações jurídicas.

**Decisão de aceitação:** manter F01.1 aberta. Antes de qualquer incorporação, exigir identificação dos componentes realmente selecionados, avisos aplicáveis, inventário transitivo e revisão de direitos e segurança. Não autorizar execução por esta fotografia documental.

## Levantamento recursivo de avisos e licenças — 2026-12-08

Consulta da árvore Git recursiva de cada um dos onze commits da fotografia. Todas as respostas indicaram que não foram truncadas. Foram contadas entradas do tipo blob cujo nome final, sem distinguir maiúsculas de minúsculas, corresponde a LICENSE, LICENCE, COPYING, NOTICE, COPYRIGHT, AUTHORS, LGPL ou GPL, incluindo plurais e variantes com sufixos iniciados por ponto, hífen ou underscore. Este filtro inclui documentação, traduções, scripts e outros ficheiros; o número não é uma contagem de licenças distintas. Não deteta avisos inseridos em código ou ficheiros com outros nomes.

| Candidato | Entradas correspondentes | Resultado relevante para a revisão |
|---|---|---|
| DrugClaw | 1 | Documento principal; sem outros nomes correspondentes. |
| ToolUniverse | 8 | Documentação, traduções e três avisos em fixtures; não redistribuir fixtures por inferência da licença do código. |
| Biomni | 2 | Documento principal e license_info.md consultados; direitos concretos dos recursos continuam por verificar. |
| DeepMol | 1 | Documento principal; sem outros nomes correspondentes. |
| Mol* | 79 | Todos os 79 caminhos devolvem o mesmo blob do documento principal; inclui aplicações, exemplos e distribuição. Não implica licença uniforme das dependências. |
| RDKit | 3 | Dois documentos adicionais de componentes; um aviso de demonstração Qt consultado, com condições próprias de atribuição. |
| GROMACS | 21 | Avisos e licenças em bibliotecas incorporadas, documentação e empacotamento; inclui NOTICE de clFFT, consultado. |
| OpenMM | 8 | Documentos MIT/LGPL/GPL e licenças adicionais em bibliotecas incorporadas; manter revisão por componente. |
| AutoDock Vina (forlilab) | 2 | Dois caminhos com o mesmo blob de licença; não comprova os direitos de dependências externas. |
| MedGemma (código) | 4 | Três blobs distintos; inclui licença adicional do cookbook e NOTICES de terceiros, consultado. |
| TDC (código) | 5 | Documento principal e quatro documentos adicionais de exemplos de terceiros; excluir exemplos e dados não aprovados. |
| Total | 134 | Entradas correspondentes, não 134 licenças distintas. |

### Evidências adicionais consultadas

- [NOTICE de clFFT](https://github.com/gromacs/gromacs/blob/05a553da8ab70cec2657bb669adbc3927ba42d64/src/external/clFFT/NOTICE), blob `edd332628c488defb1d1d3df784129a763bd2f02`: atribuição a AMD. Preservar se o componente for selecionado para distribuição.
- [Licença da demonstração Qt](https://github.com/rdkit/rdkit/blob/1566c608bf27b20629b3f5c3c6390c5ae247c12d/Code/GraphMol/MolDraw2D/Qt/Demo/LICENSE), blob `d9b32fd81edb8607fe23c05ceb055f5caf80ff8a`: aviso próprio de copyright e condições de redistribuição; não substituir pelo documento principal.
- [NOTICES de terceiros](https://github.com/Google-Health/medgemma/blob/311b0458271d1b632995b1167ac7475741ed8415/cookbook/edge_care/NOTICES), blob `f93b6bfc029424c03708859ed3f2fda8db476ba0`: distingue código, recursos incluídos e recursos externos com termos separados. Não tomar as afirmações desse ficheiro como autorização; confirmar os termos e os documentos aplicáveis a cada recurso antes de qualquer utilização.

**Limite:** esta pesquisa não constitui SBOM, auditoria transitiva, verificação de vulnerabilidades ou revisão jurídica dos 134 ficheiros. Foram lidos três documentos adicionais, sem executar scripts ou instalar componentes. F01.1 permanece aberta. Selecionar apenas componentes explicitamente aprovados; não redistribuir uma árvore integral por conveniência.

## Inspeção complementar de manifestos — 2026-12-08

Consulta estática dos seis candidatos que ainda não tinham inspeção de manifestos registada. Os caminhos e blobs abaixo foram confirmados nas referências fixadas. Nenhum comando de configuração, instalação ou execução foi realizado. As observações são exclusivamente de engenharia de software; não constituem recomendações de execução.

| Candidato | Manifesto e blob Git | Risco de integração observado |
|---|---|---|
| RDKit | [CMakeLists.txt](https://github.com/rdkit/rdkit/blob/1566c608bf27b20629b3f5c3c6390c5ae247c12d/CMakeLists.txt), `bed98c16be2c1b1f8149284520e63c83afb9688c` | Declara requisitos de compilador e bibliotecas externas, incluindo aquisição por FetchContent. Não presumir compilação offline nem dependências fixadas. |
| GROMACS | [CMakeLists.txt](https://github.com/gromacs/gromacs/blob/05a553da8ab70cec2657bb669adbc3927ba42d64/CMakeLists.txt), `f47d85ccd65e91e9e8aa17ccf5f2ba15ca0dae0e`; [pyproject.toml](https://github.com/gromacs/gromacs/blob/05a553da8ab70cec2657bb669adbc3927ba42d64/python_packaging/gmxapi/pyproject.toml), `a3b4c2c4d3ae35e91dab87377b089e860f70b7c3` | Compilação nativa e empacotamento Python têm requisitos distintos; o manifesto Python declara dependências de build sem resolução integral fixada. |
| OpenMM | [CMakeLists.txt](https://github.com/openmm/openmm/blob/62e7bb9d171a8aad2934d08c6fa0e73e99edf6a4/CMakeLists.txt), `1d8521ded6425296258843ad94a07126c0694f7e`; [setup.py](https://github.com/openmm/openmm/blob/62e7bb9d171a8aad2934d08c6fa0e73e99edf6a4/wrappers/python/setup.py), `356e6deb39c7a774744ae97a771a4e650240eab4` | Distinguir bibliotecas nativas e wrapper Python; requisitos declarados não comprovam compatibilidade de binários nem resolução reproduzível. |
| AutoDock Vina (forlilab) | [setup.py](https://github.com/forlilab/AutoDock-Vina/blob/bb64e5e26b520569a86360d69248069b5e665b3f/build/python/setup.py), `6ba1a117a0cfe596f4c4c27028a12f6ea8d136c5`; [requirements.txt](https://github.com/forlilab/AutoDock-Vina/blob/bb64e5e26b520569a86360d69248069b5e665b3f/build/python/requirements.txt), `0e7287299d95cb849599afdea389994405451369` | Script de empacotamento usa processos externos e extensão nativa. Não tratar a instalação como simples leitura de metadados. |
| MedGemma (código) | [requirements.txt](https://github.com/Google-Health/medgemma/blob/311b0458271d1b632995b1167ac7475741ed8415/python/requirements.txt), `1da461936e05812d627f65f307b16fd6a6328999`; [manifesto de serving](https://github.com/Google-Health/medgemma/blob/311b0458271d1b632995b1167ac7475741ed8415/python/serving/requirements.txt), `3ff3321e865dbad40db2edf8a52f57fa87ec35fd` | O primeiro ficheiro contém uma referência a outro recurso; o segundo contém numerosas entradas com versões fixadas. Não presumir equivalência entre ambientes, licença de pesos ou validação de dependências transitivas. |
| TDC (código) | [setup.py](https://github.com/mims-harvard/TDC/blob/c310c35f27e3f506411018ac43d97b8ba23ca652/setup.py), `ae4261eef27d155cfb9d85b210c53618b913a7f1`; [requirements.txt](https://github.com/mims-harvard/TDC/blob/c310c35f27e3f506411018ac43d97b8ba23ca652/requirements.txt), `b0001814332a4ae17b7d1fe6d04b0d62b5204f8f` | O script lê requisitos com intervalos de versões; a resolução depende do ambiente e do índice. Direitos dos dados permanecem independentes. |

Cobertura: onze candidatos com inspeção inicial de manifestos, cinco no registo anterior e seis neste lote. Inspeção parcial de ficheiros declarativos e scripts de empacotamento, não inventário transitivo. Não foram avaliadas todas as opções condicionais nem os ficheiros aninhados. F01.1 permanece aberta: seleção de componentes, revisão de segurança, direitos e resolução das dependências requerem aceitação humana antes de qualquer incorporação.


## Revisão de direitos de dados — 2026-12-08

Consultado o documento [license_info.md do Biomni no commit fixado](https://github.com/snap-stanford/Biomni/blob/77488682d7f687486742a19f5177a1ea37cfb698/license_info.md), blob Git `a1854628db667ac59485478a023c1b10f3add80f`. O próprio projeto identifica recursos com condições não comerciais, licenciamento proprietário e necessidade de acordos separados para certas utilizações comerciais. Há também condições de atribuição e partilha sob a mesma licença. A licença Apache-2.0 do código não se estende automaticamente a esses recursos. O documento é uma descrição secundária, não substitui os termos oficiais de cada titular; não atribui direitos ao BioLab Workbench.

**Decisão documental:** nenhum recurso de dados, peso ou componente de terceiro está selecionado ou autorizado por este lote. A ausência de direitos verificados implica exclusão de instalação, utilização e redistribuição; eventual seleção exige verificação das condições primárias, âmbito permitido e revisão aplicável. Nenhum recurso foi descarregado, instalado ou executado. Esta consulta não encerra a F01.1 e não autoriza smoke tests de upstreams.

## Inventário de ficheiros de resolução — 2026-12-08

Pesquisa de metadados (árvore Git recursiva dos onze commits fixados; todas as respostas com truncated=false). Foram contados blobs pelo nome final, sem distinguir maiúsculas de minúsculas, para Cargo.lock, package-lock.json, npm-shrinkwrap.json, pnpm-lock.yaml, yarn.lock, bun.lock/bun.lockb, poetry.lock, uv.lock, Pipfile.lock, pdm.lock, conda-lock e variantes YAML, pixi.lock, requirements.lock, composer.lock, Gemfile.lock e go.sum. Este filtro deteta apenas nomes convencionais; não prova inexistência de outros mecanismos de resolução, nem integridade, atualidade ou abrangência dos ficheiros.

| Candidato | Entradas observadas | Âmbito documental |
|---|---|---|
| DrugClaw | 4 | Cargo.lock na raiz e três lockfiles em interfaces/subprojetos. |
| ToolUniverse | 35 | Ficheiros de resolução em ambientes de subcomponentes; nenhum lock de raiz observado por este filtro. Não tratar como resolução do SDK completo. |
| Biomni | 0 | Nenhuma correspondência pelo filtro. |
| DeepMol | 0 | Nenhuma correspondência pelo filtro. |
| Mol* | 2 | pnpm-lock.yaml na raiz e um em subdiretório. |
| RDKit | 0 | Nenhuma correspondência pelo filtro. |
| GROMACS | 0 | Nenhuma correspondência pelo filtro. |
| OpenMM | 0 | Nenhuma correspondência pelo filtro. |
| AutoDock Vina (forlilab) | 0 | Nenhuma correspondência pelo filtro. |
| MedGemma (código) | 0 | Nenhuma correspondência pelo filtro; a inspeção anterior identificou requisitos com versões declaradas, que não foram contados. |
| TDC (código) | 0 | Nenhuma correspondência pelo filtro. |
| Total | 41 | Três candidatos com correspondências, oito sem correspondências. |

Evidência dos dois lockfiles de raiz identificados: [DrugClaw Cargo.lock](https://github.com/DrugClaw/DrugClaw/blob/960a6e0e5935533099dcd1774f6d1280e7d59d55/Cargo.lock), blob Git `d6af600d715f596762ab10991d0925c9d769e30a`; [Mol* pnpm-lock.yaml](https://github.com/molstar/molstar/blob/a1748dced5c8643b5d4f22285d1543de0ba35408/pnpm-lock.yaml), blob Git `b635a6d231b4cbe5b87b84ca5c27cef92810af09`. Identificados por metadados, não lidos nem executados. Os caminhos e blobs referem-se aos commits da fotografia, não a versões flutuantes.

**Conclusão de engenharia:** não equiparar um commit fixado à resolução transitiva de dependências. Um lockfile de subprojeto não cobre automaticamente o projeto inteiro, e a ausência de um nome convencional não prova instalação irreproduzível. Antes de aprovar qualquer componente, rever o âmbito selecionado, dependências diretas/transitivas, direitos e avisos, proveniência e riscos da distribuição efetiva. Não é uma SBOM, auditoria de vulnerabilidades ou validação de instalação. Sem seleção, instalação, downloads de recursos científicos ou execução. F01.1 permanece aberta.

## Conteúdo e âmbito dos lockfiles — 2026-12-08

Leitura estática integral dos dois blobs de raiz identificados no lote anterior; os SHAs devolvidos coincidem com o inventário. Nenhum pacote foi obtido ou executado. Contagens por estrutura textual, não por instalação nem por grafo de dependências ativo.

| Candidato | Evidência do conteúdo | Limite da interpretação |
|---|---|---|
| DrugClaw | Cargo.lock v4, blob `d6af600d715f596762ab10991d0925c9d769e30a`: 595 blocos de pacote, 587 com origem no registo crates.io e checksum SHA-256 declarado, oito sem campo source. | Entradas incluem versões e dependências condicionais; não são 595 crates externas únicas nem uma SBOM da distribuição. Checksums não foram verificados contra pacotes. |
| Mol* | pnpm-lock.yaml, blob `b635a6d231b4cbe5b87b84ca5c27cef92810af09`: dois documentos YAML v9.0, o primeiro com resolução do gestor pnpm 12.15.0 e o segundo com configurações, catálogos, importadores e resolução do workspace. | Ler apenas o primeiro documento omitiria o workspace. Não equiparar resolução de todo o workspace à distribuição de um componente. O segundo lockfile identificado por nome continua por inspecionar. |
| BioLab Workbench | [Cargo.lock próprio na base](https://github.com/croquete1/BioLab-Workbench/blob/e638bd048f6af812748b70146f036f3f13301497/Cargo.lock), blob `80497502e2fd4d9b26c0b66ab05866a0556c22e7`: v4, um bloco do pacote biolab-core, sem crates de terceiros. | A ausência de crates externas não prova menor custo total, melhor desempenho ou ausência de riscos na toolchain. |

**Encaminhamento para revisão:** manter o protótipo próprio e os candidatos externos sem aprovação de integração. A próxima decisão deve delimitar os componentes concretos necessários e excluir os restantes da distribuição; só então comparar dependências efetivamente aplicáveis, avisos, direitos e riscos. Não presumir que os 595 blocos sejam todos necessários ao produto, nem usar a contagem como indicador de vulnerabilidade. Nenhuma seleção de componentes, licença adicional ou autorização de execução resulta deste lote. F01.1 e F01.3 abertas.

## Delimitação do candidato de apresentação Mol* — 2026-12-08

Oito ficheiros declarativos consultados no pin já fixado. O workspace raiz privado não é o pacote de distribuição. A distinção abaixo é necessária antes de avaliar o custo e os direitos de uma eventual apresentação 3D local. Não foi selecionado um componente, executado um build nem obtida uma distribuição.

| Ficheiro no pin | Blob Git | Evidência declarativa |
|---|---|---|
| [pnpm-workspace.yaml](https://github.com/molstar/molstar/blob/a1748dced5c8643b5d4f22285d1543de0ba35408/pnpm-workspace.yaml) | `e51cea2e668c42a3746473cbccb2813ed8b3e443` | Catálogo e múltiplas famílias de pacotes (apps, servidores, testes e distribuições); distingue peers opcionais e autorização de builds; não equivale à distribuição. |
| [packages/struct/viewer/package.json](https://github.com/molstar/molstar/blob/a1748dced5c8643b5d4f22285d1543de0ba35408/packages/struct/viewer/package.json) | `eadd2f547daddf52f1bde07ae7f5a0ddd2df38b4` | @molstar/struct-viewer, privado, versão 6.0.0-dev.0; cinco dependências internas workspace:* e tslib por catálogo. |
| [packages/core/package.json](https://github.com/molstar/molstar/blob/a1748dced5c8643b5d4f22285d1543de0ba35408/packages/core/package.json) | `88c6ca5e418aabc538acd94e1aa8ded4e467809e` | Cinco entradas diretas por catálogo; não inferir a composição do bundle. |
| [packages/graphics/package.json](https://github.com/molstar/molstar/blob/a1748dced5c8643b5d4f22285d1543de0ba35408/packages/graphics/package.json) | `1b196728119228274c0a7cbeaf05e32cd29ffaee` | Três dependências internas e quatro por catálogo; peer gl com intervalo >=6 e inferior a 9. |
| [packages/seq/viewer/package.json](https://github.com/molstar/molstar/blob/a1748dced5c8643b5d4f22285d1543de0ba35408/packages/seq/viewer/package.json) | `b14a046346b567823164667d0a91e054bba854d0` | Pacote privado; três dependências internas e tslib. |
| [packages/struct/plugin/package.json](https://github.com/molstar/molstar/blob/a1748dced5c8643b5d4f22285d1543de0ba35408/packages/struct/plugin/package.json) | `20bf16385271c3225e287efa188f57a255922a09` | Pacote privado; dez dependências internas e duas por catálogo. |
| [packages/ui/package.json](https://github.com/molstar/molstar/blob/a1748dced5c8643b5d4f22285d1543de0ba35408/packages/ui/package.json) | `e93f336fb0fc45db72f8b57f47ea79388e4c0a0a` | Uma dependência interna, tslib e peer React >=18. |
| [distributions/molstar/package.json](https://github.com/molstar/molstar/blob/a1748dced5c8643b5d4f22285d1543de0ba35408/distributions/molstar/package.json) | `e1896ed9b84e80835b7956a57821f9c273ae134a` | Pacote molstar 6.0.0-dev.0; declara build/viewer, build/mvs-stories e build/esm como conteúdo; não declara dependencies. Não prova ausência de código de terceiros no bundle. |

Os seis manifestos de componentes (viewer e cinco dependências internas diretas) declaram MIT, versão de desenvolvimento 6.0.0-dev.0 e Node >=22.13.0. O manifesto da distribuição também declara MIT e a mesma versão de desenvolvimento, mas não declara esse requisito de Node. A ausência de dependencies na distribuição não equivale a uma distribuição sem dependências incorporadas. O catálogo fixa, entre outros, tslib, React e bibliotecas usadas pelos componentes; não comprova quais chegam ao artefacto final. Os caminhos declarados de distribuição não foram verificados como artefactos existentes. Não confundir dependências de desenvolvimento, peers e dependências em execução.

**Decisão para revisão, não adoção:** manter o viewer como candidato, sem escolher o pacote privado, o workspace completo ou o manifesto de distribuição como solução aprovada. Falta a identidade de uma distribuição concreta, proveniência dos bytes, avisos e dependências efetivamente incluídos, revisão de segurança, direitos e necessidade aprovada. Nenhum pacote, estrutura, dado ou peso foi descarregado, instalado ou executado. F01.1 permanece aberta; F06 não antecipada.

Manutenção da identidade do resumo (#7): as referências de projeto da tabela-resumo usam a representação ASCII revista, aceitando apenas variações ASCII de maiúsculas/minúsculas. Caracteres Unicode distintos que colidem após casefold são rejeitados. A regra não se aplica à prosa portuguesa ou aos rótulos de licença revistos; não confirma a resolução remota de URLs nem altera pins, licenças ou direitos.

## Distribuições concretas dos candidatos com prioridade documental — 2026-12-10

Seguimento da decisão do proprietário em regime F01 assistido (#111): RDKit, Mol* e OpenMM têm prioridade documental. Esta secção fixa uma distribuição concreta por candidato e regista o que ela contém, lendo apenas metadados publicados (API JSON do PyPI, ficheiros `.metadata` PEP 658, registo npm) e o diretório central das wheels por pedidos HTTP Range (cerca de 50–90 KB lidos por wheel, sem descarregar o ficheiro inteiro). Nada foi instalado, importado, extraído ou executado. É revisão técnica por agente — não independente; não é parecer jurídico nem aprova versões para uso.

| Candidato | Distribuição fixada | Origem do build | Fonte a montante |
|---|---|---|---|
| RDKit | PyPI `rdkit` 2026.9.3 (2026-11-30); wheels cp313 [win_amd64](https://pypi.org/project/rdkit/2026.9.3/#files) sha256 `2d7fe9740b39b784e30b32637dc0da312d4c2e3ce26118db9e49ef1bf1cd30e4` e manylinux_2_28_x86_64 sha256 `12543fa43e5aba0188e6bce9275cc9230cc93894fc161de6c50f5d7f31260a8d` | Terceiro: [kuelumbus/rdkit-pypi](https://github.com/kuelumbus/rdkit-pypi) (autor dos metadados), não o projeto RDKit | Tag `Release_2026_09_3` → `2b54009e0b381fa12447402412dd0701d16f8138`; `license.txt` com o blob já registado `a44b4f5514d036de96f06f3cded34f634fd14cde` |
| Mol* | npm `molstar` 5.13.1 (dist-tag `latest`, 2026-10-08); integrity `sha512-iExD98bJN2P4JK6+pVMwdJlPePldBH8oNT0pZhs8ucxOp086NU2b/gThKwYMC3SWkdmv++a1g4fGwKfu4Glx1w==`; 6 508 ficheiros, 84 403 410 bytes desempacotados | Projeto Mol* (gitHead declarado) | Tag `v5.13.1` → `a4e9cc79415213263090ee47bf380d2a33e0118e`, igual ao gitHead; `LICENSE` MIT com o blob já registado `28cd5a5a9fa4ddcf561eaab15bfcd47b0d0b71cc` |
| OpenMM | PyPI `openmm` 8.6.1 (2026-09-11); wheels cp313 win_amd64 sha256 `fe4d1acfb0278c9591f1f4c247b1b7d3d236b49e7a7d6d464e1c547f406d8af9` e manylinux_2_34_x86_64 sha256 `b6295b1cfe63eac11c013cda90b9988fd74a1ec863522a1480affdaed3f20d7a` | Projeto OpenMM (autor dos metadados) | Tag `8.6.1` → `b399af4725573963b46d6c1083fdcf7a37615857`; `docs-source/licenses/Licenses.txt` com o blob já registado `e87905a0f3a46cc8a3c3b2cd0cba6405b5ae5516` |

### Composição observada e lacunas

- **RDKit 2026.9.3.** A wheel declara `License: BSD-3-Clause`, um único `License-File: LICENSE.md` e dependências `numpy` e `Pillow`. Contém `rdkit/license.txt`, avisos de tipos de letra (o [aviso Amadeus](F01-DISTRIBUTIONS.md) declara ausência de licença) e bibliotecas de terceiros embutidas: no Linux, sete bibliotecas Boost 1.85.0 (`iostreams`, `numpy313`, `python313`, `random`, `regex`, `serialization`, `wserialization`); no Windows, quatro Boost e ainda `brotlicommon`, `brotlidec`, `bz2`, `cairo-2`, `fontconfig-1`, `freetype`, `libexpat`, `libpng16`, `libz`, `msvcp140` e `pixman-1-0`. **Lacuna:** a wheel não inclui textos de licença dessas bibliotecas embutidas, e a composição difere entre sistemas operativos. As licenças de cada biblioteca, incluindo a do runtime Microsoft, têm de ser confirmadas na fonte do build antes de qualquer redistribuição.
- **Mol\* 5.13.1.** O pacote declara MIT. As dependências diretas incluem componentes de servidor e documentação (`express`, `cors`, `compression`, `swagger-ui-dist`, `h264-mp4-encoder`, entre outros), e as dependências peer incluem `gl`, `canvas` e `@google-cloud/storage`. **Lacuna:** o pacote serve aplicações, servidores e bundles. O viewer da F06 deve usar apenas o bundle do viewer, e os avisos desse bundle não foram revistos, porque o tarball não foi descarregado. É uma versão estável diferente do workspace 6.0.0-dev.0 inventariado antes.
- **OpenMM 8.6.1.** Os metadados da wheel declaram `License: Python Software Foundation License (BSD-like)`, o que **não corresponde** ao documento de licenças a montante: MIT para a API e as plataformas Reference e CPU, LGPL para as plataformas CUDA e OpenCL, e licenças próprias de componentes incorporados. A wheel não contém nenhum ficheiro de licença. Inclui, nos dois sistemas operativos, as plataformas Reference, CPU e OpenCL e os plugins Amoeba, Drude, RPMD e PME. As plataformas CUDA e HIP vêm em pacotes extra separados (`OpenMM-CUDA-12/13`, `OpenMM-HIP-6/7`). **Consequência:** uma futura avaliação "apenas CPU" a partir desta wheel recebe também as plataformas OpenCL (LGPL). As obrigações têm de ser revistas por componente, e a falta de textos de licença na wheel tem de ser resolvida, por exemplo com outra distribuição ou com os textos a montante, antes de qualquer redistribuição.

### Avisos nos pacotes descarregados para leitura — 2026-12-10

Com autorização do proprietário ("sim, sê autónomo", 2026-12-10), foram descarregados só para leitura o tarball npm `molstar-5.13.1.tgz` (17 782 753 bytes, integrity sha512 igual à do registo, sha256 `08e9292fb427bbebe9e1ecaef9e1b1066e2323dc4327e83692c4a5c3f14fff4e`) e a wheel RDKit cp313 win_amd64 (sha256 igual ao da tabela acima). Foram lidos com `tarfile`/`zipfile` num diretório isolado e apagados no fim. Nada foi instalado, importado ou executado.

- **Mol\* 5.13.1, bundle do viewer.** `build/viewer/molstar.js` (5 268 685 bytes) e `build/mvs-stories/mvs-stories.js` são os únicos bundles. O source map do viewer lista 1 549 fontes, das quais 299 vêm de `node_modules`, de 77 pacotes de terceiros: React/ReactDOM/scheduler, rxjs, immutable, io-ts/fp-ts, mutative, tslib e o ecossistema react-markdown/remark/micromark/unified (GFM). Pelo campo `license` atual de cada pacote no registo npm, 74 são MIT, `rxjs` é Apache-2.0, `tslib` é 0BSD e `@ungap/structured-clone` é ISC. As versões exatas não constam do source map, por isso esta contagem é indicativa. **Lacuna:** o pacote só traz `LICENSE` (MIT do Mol\*). O bundle preserva apenas os comentários `@license` do React e não inclui um ficheiro de avisos de terceiros. Uma redistribuição do bundle tem de acrescentar os avisos MIT/ISC/0BSD e o texto Apache-2.0 do rxjs. As imagens do viewer (`cells.jpg` e o fundo `nebula_*`) não têm proveniência declarada no pacote: por verificar, ou excluir do bundle.
- **RDKit 2026.9.3, wheel Windows.** Foi construída por cibuildwheel no build de terceiro (Conan para o Boost; bibliotecas Windows de `vcpkg_installed`) e reparada por delvewheel 1.13.2, que embutiu as DLLs. Pelos recursos de versão das DLLs, sem as executar, foram identificadas freetype 2.15.0, zlib 1.4, expat 2.10.0 e o runtime `msvcp140` 14.44.35230.0 da Microsoft. As restantes (Boost, brotli, bz2, cairo, fontconfig, libpng, pixman) não declaram versão. **Lacuna confirmada:** nenhum texto de licença destas bibliotecas está na wheel. As obrigações dependem das licenças de cada uma, incluindo os termos de redistribuição do runtime Microsoft, que ficam por confirmar nas fontes do vcpkg/Conan do build. Para uso local sem redistribuição, isto não bloqueia uma futura avaliação autorizada; para empacotar a bancada, bloqueia até haver avisos completos.

### Estado

As versões ficam fixadas para avaliação documental, não aprovadas para uso. Nenhuma instalação, importação ou execução decorre desta secção, e a F01.2 mantém os gates originais. Próximo passo documental: confirmar as licenças das bibliotecas embutidas na wheel RDKit nas fontes vcpkg/Conan do build, decidir se o viewer usa o bundle publicado (com um ficheiro de avisos próprio) ou um build local, e rever a composição das wheels OpenMM por plataforma.

### Continuação da revisão de distribuições — 2026-12-15

Consultar [F01-DISTRIBUTIONS.md](F01-DISTRIBUTIONS.md) para a cadeia de build RDKit, resolução do viewer Mol*, composição OpenMM, mapa de licenças e decisões documentais residuais. A proposta não altera as aprovações anteriores, não aprova a utilização de qualquer componente e não encerra a F01.
