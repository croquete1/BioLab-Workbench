# Revisão técnica F01 — recomendações para decisão do proprietário

## F01.2 — candidato a prova sintética de isolamento (2026-12-20)

**Revisão técnica por agente — não independente.** Base: merge da #453, `ba0bc7b4f4c9e08488c734bb211bbbe9849ed561`; issue e reserva: [#7, comentário da reserva F01.2](https://github.com/croquete1/BioLab-Workbench/issues/7#issuecomment-7876423335) e [aditamento dos testes do runner](https://github.com/croquete1/BioLab-Workbench/issues/7#issuecomment-7876943320). A implementação é apenas para cargas fixas sintéticas; não instala, importa, compila ou executa RDKit, Mol* ou OpenMM.

O perfil Linux usa imagem Ubuntu fixada por digest, rede desligada, raiz só de leitura, `tmpfs` de 32 MiB com `noexec`/`nosuid`/`nodev`, UID/GID sem privilégios, 1 CPU, 512 MiB de memória e 32 processos. Além da inspeção Docker, o probe confere `memory.max`, `cpu.max` e `pids.max` dentro do cgroup, provoca a recusa de escrita na raiz, excede o `tmpfs` e confirma a recusa do kernel por limite de processos; remove o container em `finally`.

O perfil Windows só aceita `pull_request`/`push` em runner GitHub-hosted descartável. Cria um VHDX NTFS de 128 MiB, aplica integridade baixa ao workspace, nega rede à imagem exata do Python com firewall e executa um probe sob token restrito e Job Object. O Job Object limita memória a 512 MiB, processos ativos a 32, tempo de CPU por processo e quota total equivalente a um CPU; a configuração é consultada de volta. O probe tenta reservar 768 MiB para provar que o teto de memória impede a alocação, tenta escrever numa guarda de integridade média, testa a rede e excede o limite de processos. Antes da limpeza, consulta a contagem de processos ativos; termina qualquer processo residual e falha se o Job Object não ficar vazio. Também confirma o fecho dos handles, remove a regra e desliga o VHDX. VRAM permanece indisponível neste runner e no Docker Linux sem GPU passthrough.

A revisão das APIs Win32 encontrou e corrigiu um erro: `CheckTokenMembership` exige token de impersonação, enquanto o token de lançamento é primário; o código agora duplica o token apenas para a verificação de pertença administrativa. Referência: [Microsoft Learn — CheckTokenMembership](https://learn.microsoft.com/en-us/windows/win32/api/securitybaseapi/nf-securitybaseapi-checktokenmembership). As métricas JSON têm esquema fechado e limites/tipos estritos; os testes de regressão estão registados como identidades obrigatórias no runner, sem dependências novas.

Validação local: `py_compile`, 11/11 testes F01.2, 31/31 testes do runner, verificadores de roadmap/upstreams e prova Linux passaram. A prova Linux executada no código de `bc2ede8` mediu pico cgroup de memória de 43 433 984 bytes, quota/period de CPU `100000/100000` µs, teto de memória de 536 870 912 bytes, `pids.max=32`, escrita até 33 554 432 bytes recusada pelo `tmpfs`, 10 eventos de recusa de processos e remoção confirmada do container após 15,7 s. A suite unitária completa foi executada, mas não passou neste checkout Windows: as fixtures Git falharam com configurações Git injetadas no ambiente, e os testes de publicação recusam corretamente este clone `blob:none`; após limpar apenas as variáveis `GIT_CONFIG_*`/`GIT_DIR`/`GIT_WORK_TREE`, as 13 regressões `GitEvidenceTests` passaram. Três testes locais de symlink continuam indisponíveis por falta do privilégio Windows.

CI [50558500455](https://github.com/croquete1/BioLab-Workbench/actions/runs/50558500455), HEAD `cb9b4766258a65c2992b3b1c72619afa8dde5fdc`: 7/8 jobs passaram. Em Windows, a suite unitária completa passou com 790/790 identidades registadas e 10 skips autorizados; o probe falhou ao remover o VHDX imediatamente após o detach (`WinError 32`, ficheiro ainda aberto). CI [50559202248](https://github.com/croquete1/BioLab-Workbench/actions/runs/50559202248), HEAD `0d55a38fbce1a2c741caec76e70d17805d989fe1`: 7/8 jobs passaram, a suite Windows passou com 791/791 identidades e os retries limitados não resolveram o lock. CI [50560160263](https://github.com/croquete1/BioLab-Workbench/actions/runs/50560160263), HEAD `b8d99d46cf66de071a6d221485679990a01c6d44`: a suite Windows passou com 792/792 identidades; a remoção do mount point foi confirmada, mas o DiskPart respondeu que o VHDX já estava destacado e o ficheiro continuou bloqueado. O novo candidato consulta o estado com `Get-DiskImage`, executa `Dismount-DiskImage` quando necessário e confirma o estado detached antes de apagar; também espera que o Job Object fique vazio antes de remover o volume em caminhos de falha. As regressões cobrem a ordem de limpeza, confirmação do estado e término dos filhos; falta validar este candidato no runner Windows.
CI [50558500455](https://github.com/croquete1/BioLab-Workbench/actions/runs/50558500455), HEAD `cb9b4766258a65c2992b3b1c72619afa8dde5fdc`: 7/8 jobs passaram. Em Windows, a suite unitária completa passou com 790/790 identidades registadas e 10 skips autorizados; o probe falhou ao remover o VHDX imediatamente após o detach (`WinError 32`, ficheiro ainda aberto). CI [50559202248](https://github.com/croquete1/BioLab-Workbench/actions/runs/50559202248), HEAD `0d55a38fbce1a2c741caec76e70d17805d989fe1`: 7/8 jobs passaram, a suite Windows passou com 791/791 identidades e os retries limitados não resolveram o lock. CI [50560160263](https://github.com/croquete1/BioLab-Workbench/actions/runs/50560160263), HEAD `b8d99d46cf66de071a6d221485679990a01c6d44`: a suite Windows passou com 792/792 identidades; a remoção do mount point foi confirmada, mas o DiskPart respondeu que o VHDX já estava destacado e o ficheiro continuou bloqueado. CI [50560901857](https://github.com/croquete1/BioLab-Workbench/actions/runs/50560901857), HEAD `f46955ecbf90f4eff4640c2b5fbb4b84626519a0`: a suite Windows passou com 794/794 identidades, mas a consulta/desmontagem Storage excedeu o timeout de 15 s. CI [50561496668](https://github.com/croquete1/BioLab-Workbench/actions/runs/50561496668), HEAD `ca40463af3485151aebaf7cbb13d68f0094724d1`: suite Windows 794/794; a montagem falhou porque a seleção da partição não encontra um disco selecionado numa nova sessão DiskPart. O candidato corrente mantém attach, criação da partição, formatação e atribuição do mount point na mesma sessão, dá até 60 s à consulta/desmontagem Storage e espera o Job Object ficar vazio antes de desmontar o volume em caminhos de falha. Falta validar este candidato no runner Windows.

O proprietário confirmou no chat que fará a revisão humana qualificada e independente do desenho/prova do isolamento, separada da aprovação de âmbito. **Essa revisão ainda está pendente.** O CI Windows/Linux da PR e a revisão humana do SHA exato precedem qualquer smoke test de upstream; ainda serão necessários comandos, recursos e aprovação de âmbito por sistema operativo. Esta prova sintética, mesmo aprovada, não fecha F01.2 nem a F01.

**Revisão técnica por agente — não independente.** Data: 2026-12-09. Base: main `140274f3de02585445d0801ad32c24b56aafa3a5`. Regime: decisão F01 assistida (AGENTS.md), em vigor desde o merge da #110 em `98c2e941890368b49bf17fa567769d00a4d0b383`. Este documento recomenda; não aprova nada. Cada linha fica **pendente** até o proprietário a decidir explicitamente num PR ou issue, com este SHA.

Fontes: inventário e fotografias por SHA em [UPSTREAMS.md](UPSTREAMS.md), [ADR-001 em CORE.md](CORE.md#adr-001--núcleo-mínimo-ou-fork-integral), dossier [#7](https://github.com/croquete1/BioLab-Workbench/issues/7), incluindo o parecer técnico de outra sessão de agente de 2026-12-09, que esta revisão segue sem o repetir. Não foram consultadas fontes novas, nem descarregado, instalado ou executado nenhum upstream.

## Critério da revisão

1. **Necessidade:** só entra quem resolve uma fase concreta do roadmap que o núcleo próprio não cobre.
2. **Direitos:** licença de código verificada por blob. Dados e pesos exigem os termos primários do titular; sem prova, ficam excluídos.
3. **Superfície e segurança:** são preferíveis bibliotecas com fronteira estreita a runtimes de agentes com rede, serviços ou execução de código gerado (AGENTS.md: "sem código arbitrário gerado por agentes").
4. **Âmbito benigno:** ferramentas de química/estrutura descritiva e reprodução de benchmarks públicos; nada orientado a agentes patogénicos, toxinas ou otimização de virulência.

## F01.3 — ADR-001: núcleo mínimo (B) ou fork integral DrugClaw (A)

**Recomendação: aprovar B (núcleo Rust mínimo próprio, com adaptadores externos em processo separado) e rejeitar A.**

- O lockfile de raiz do DrugClaw tem 595 blocos de pacote, dos quais 587 com origem no registo (não equivale a 595 dependências únicas ou ativas, nem a um custo de manutenção medido), e o manifesto declara clientes de comunicação, HTTP/TLS, armazenamento e observabilidade como dependências diretas. Um fork herdaria uma superfície declarada maior sem necessidade demonstrada. A preferência por B é tecnicamente razoável; não demonstra equivalência funcional nem constitui ADR final comprovado.
- O núcleo próprio já existe sem crates de terceiros, com CI Windows/Linux e provas nas duas máquinas de referência (#105, #107).
- A reutilização seletiva de componentes DrugClaw fica possível mais tarde, componente a componente, com necessidade e direitos comprovados.
- **Condição que continua aberta:** o critério F01.3 exige também "provar contrato de integração". A decisão de arquitetura pode ser registada já, mas o critério só fecha com uma prova do contrato de adaptador (processo externo, versão rejeitada, limites, falha de transporte), com fixtures sem significado biológico. Recomendo isso como próximo trabalho de software.

## F01.1 — priorização por candidato

Adiar significa ordem de avaliação, não eliminação: F05.2 (RDKit/DeepMol) e F07.1 (OpenMM/GROMACS/Vina) mantêm a aceitação do roadmap. "Prioridade documental" significa completar primeiro a verificação de direitos, versão e composição efetiva da distribuição concreta; não autoriza instalação, importação nem execução.

| Candidato | Fase | Recomendação | Motivo e condições |
|---|---|---|---|
| RDKit (BSD-3-Clause) | F05 | **Prioridade documental** | Biblioteca descritiva estabelecida, fronteira estreita. Condição: avisos da distribuição concreta (wheel PyPI) e versão fixada. |
| Mol* (MIT) | F06 | **Prioridade documental** | Viewer obrigatório pelo roadmap. Condição: escolher uma distribuição concreta (pacote npm `molstar` com versão estável, não o workspace dev 6.0.0-dev.0) e rever os avisos do bundle. |
| OpenMM (MIT/LGPL e componentes) | F07 | **Prioridade documental** | Motor validado e amplamente usado; o licenciamento misto exige identificar os componentes efetivamente ligados (apenas CPU, numa futura avaliação). |
| AutoDock Vina (Apache-2.0) | F07 | **Adiar** | Útil para F07, mas não é preciso antes de F05/F06. Rever quando F07 abrir. |
| GROMACS (LGPL-2.1) | F07 | **Adiar** | Adia-se só a ordem de avaliação; a F07.1 mantém a comparação OpenMM/GROMACS/Vina, sem pressupor equivalência entre motores. |
| DeepMol (BSD-2-Clause) | F05 | **Adiar** | Arrasta um stack de ML pesado; RDKit cobre a análise descritiva inicial. |
| ToolUniverse (Apache-2.0) | F03 | **Adiar, sem runtime integral** | SDK com dependências de rede e serviços externos. Hipótese a validar na F03: um cliente próprio das APIs públicas PubMed/Europe PMC pode ser suficiente; não está comprovado. |
| Biomni (Apache-2.0 código) | F08 | **Excluir por agora** | Runtime de agentes (LangChain) e recursos de dados com condições não comerciais ou proprietárias (license_info.md). Conflita com a regra de não executar código gerado por agentes. |
| DrugClaw (Apache-2.0) | F01.3 | **Excluir como fork** | Ver ADR acima. |
| MedGemma (código Apache-2.0; pesos com termos próprios) | F04 | **Excluir até verificação dos termos dos pesos** | A licença do código não cobre os pesos. Os termos primários e a VRAM necessária (8 GiB nas duas máquinas) têm de ser verificados antes de qualquer download. |
| TDC (código MIT; datasets separados) | F05 | **Adiar** | Os datasets têm direitos próprios; entra com o registo de datasets da F05.1. |

## F01.2 — sem alteração

Os smoke tests continuam sujeitos aos gates originais: isolamento avaliado e provado, revisão e aprovação aplicáveis. Esta revisão não propõe workflows, ambientes nem execuções. O próximo passo de software elegível é a prova do contrato de adaptador do ADR-001 com fixtures sem significado biológico, sem upstreams.

## Decisões pedidas ao proprietário

Marcar cada linha no PR desta revisão, sem alterar as recomendações no texto:

- [ ] ADR-001: aprovar B e rejeitar A (o critério F01.3 continua aberto até à prova do contrato).
- [ ] Dar prioridade documental a RDKit, Mol* e OpenMM (verificação de direitos, versão e composição efetiva; sem execução).
- [ ] Adiar a avaliação de Vina, GROMACS, DeepMol, ToolUniverse e TDC (sem alterar critérios do roadmap).
- [ ] Excluir Biomni, o fork DrugClaw e os pesos MedGemma até haver nova evidência.

Registo: as quatro decisões foram aprovadas pelo proprietário em regime F01 assistido a 2026-12-10, marcadas no [#111](https://github.com/croquete1/BioLab-Workbench/pull/111) (merge `12c4bf35a789c68e9515c8802929785991b009a2`).

Nenhum critério da checklist muda com esta revisão; a contagem mantém-se em 3/47.
