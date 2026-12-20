# Revisão técnica F01 — recomendações para decisão do proprietário

## F01.2 — candidato a prova sintética de isolamento (2026-12-20)

**Revisão técnica por agente — não independente.** Base: main `ba0bc7b4f4c9e08488c734bb211bbbe9849ed561`; issue e reserva: [#7, comentário da reserva F01.2](https://github.com/croquete1/BioLab-Workbench/issues/7#issuecomment-7876423335) e [aditamento dos testes do runner](https://github.com/croquete1/BioLab-Workbench/issues/7#issuecomment-7876943320). A implementação é apenas para cargas fixas sintéticas; não instala, importa, compila ou executa RDKit, Mol* ou OpenMM.

O perfil Linux usa imagem Ubuntu fixada por digest, rede desligada, raiz só de leitura, `tmpfs` de 32 MiB com `noexec`/`nosuid`/`nodev`, UID/GID sem privilégios, 1 CPU, 512 MiB de memória e 32 processos. Além da inspeção Docker, o probe confere `memory.max`, `cpu.max` e `pids.max` dentro do cgroup, provoca a recusa de escrita na raiz, excede o `tmpfs` e confirma a recusa do kernel por limite de processos; remove o container em `finally`.

O perfil Windows só aceita `pull_request`/`push` em runner GitHub-hosted descartável. O candidato remove a firewall por executável e cria um AppContainer efémero sem capacidades de rede, com token de integridade baixa e Job Object. O guia Win32 da Microsoft confirma que, sem a capacidade de rede, um AppContainer não acede diretamente à rede e que o SID de pacote e as ACLs controlam o acesso a recursos ([Launch an AppContainer](https://learn.microsoft.com/en-us/windows/win32/secauthz/implementing-an-appcontainer)); processos descendentes também permanecem no AppContainer ([AppContainer or Medium IL](https://learn.microsoft.com/en-us/windows/apps/get-started/intro-pack-dep-proc)). Concede ao SID do AppContainer apenas travessia na pasta temporária que contém o ponto de montagem, modificação no VHDX NTFS de 128 MiB e leitura/execução na instalação Python fixada; a guarda de escrita fica com integridade média. Antes de aceitar o acesso, confirma a ACE de travessia na saída de `icacls`. O probe testa escrita no volume, leitura e escrita fora dele, TCP direto do Python e de um processo PowerShell filho, a fronteira de integridade, memória de 768 MiB contra teto de 512 MiB e limite de 32 processos. As métricas fechadas também exigem a confirmação do token AppContainer e das duas recusas ao exterior. O Job Object confirma CPU, memória, processos e encerramento de descendentes; a limpeza fecha handles, destaca o VHDX e elimina o perfil. VRAM não está disponível nesta prova.

A CI [50567268906](https://github.com/croquete1/BioLab-Workbench/actions/runs/50567268906), no HEAD `ced9d1a213beb52f1c9a65e2e064bb9721140571`, executou 795/795 identidades com dez skips autorizados e falhou no probe ao escrever o marcador na raiz NTFS (`PermissionError`, fase `process-startup`). A tentativa [50571077745](https://github.com/croquete1/BioLab-Workbench/actions/runs/50571077745) também executou os 795 testes, mas o probe parou porque `powershell.exe` herdou um `PSModulePath` do PowerShell 7 que não permitiu carregar `Microsoft.PowerShell.Security`. A tentativa [50572140068](https://github.com/croquete1/BioLab-Workbench/actions/runs/50572140068) passou nos outros sete jobs, mas falhou na verificação conjunta das ACLs pela saída de `icacls`. A tentativa [50572927695](https://github.com/croquete1/BioLab-Workbench/actions/runs/50572927695) passou a validação detalhada das ACLs, mas o processo de confirmação da integridade média da guarda excedeu o timeout local de 15 segundos. A tentativa [50573467558](https://github.com/croquete1/BioLab-Workbench/actions/runs/50573467558) passou a aplicação da etiqueta média, mas a consulta `Get-Acl` sem `-Audit` devolveu apenas a DACL e não a etiqueta obrigatória da SACL; consultar a SACL inteira exige `SeSecurityPrivilege`, que o job não tem. A correção proposta na PR #454 consulta só `LABEL_SECURITY_INFORMATION` com `GetNamedSecurityInfoW`, converte o descritor para SDDL e exige a ACE exata `(ML;;NW;;;ME)`. A Microsoft documenta que esta consulta isolada requer `READ_CONTROL`, ao contrário da SACL integral ([SECURITY_INFORMATION](https://learn.microsoft.com/en-us/windows/win32/secauthz/security-information), [GetNamedSecurityInfo](https://learn.microsoft.com/en-us/windows/desktop/api/aclapi/nf-aclapi-getnamedsecurityinfoa)). O executável e o caminho de módulos do Windows PowerShell continuam fixados; as operações administrativas têm timeout de 60 segundos. A nova prova no runner Windows continua pendente. As versões anteriores também tiveram falhas de arranque e timeouts da firewall, registados na atualização de 2026-12-19 de [STATUS.md](STATUS.md).

CI [50574817643](https://github.com/croquete1/BioLab-Workbench/actions/runs/50574817643), SHA `093456f0f6be1628c25383fd480fc1e206d88db0`: sete dos oito jobs passaram, incluindo a suíte Windows com 796 testes e dez skips autorizados; o probe falhou com `WinError 203` sem indicar a operação que o devolveu. A correção seguinte acrescenta contexto de fase e de API/PowerShell às falhas, para distinguir preparação da etiqueta, criação do processo e restantes operações; nova CI necessária.

CI [50575798489](https://github.com/croquete1/BioLab-Workbench/actions/runs/50575798489), SHA `7113493a335ac882fc6f9fea0c2da8038be81892`: sete jobs passaram; a fase identificada foi `CreateProcessAsUserW`, com `ERROR_ENVVAR_NOT_FOUND` 203. O bloco de ambiente AppContainer não tinha `LOCALAPPDATA`, necessário para localizar o perfil. A correção seguinte define `LOCALAPPDATA` dentro do VHDX e inclui `SYSTEMDRIVE`; `TEMP`/`TMP` continuam no mesmo volume. A documentação Win32 descreve o uso de `LOCALAPPDATA` no perfil AppContainer e os requisitos do ambiente de `CreateProcessAsUserW` ([Launch an AppContainer](https://learn.microsoft.com/en-us/windows/win32/secauthz/implementing-an-appcontainer), [CreateProcessAsUserW](https://learn.microsoft.com/en-us/windows/win32/api/processthreadsapi/nf-processthreadsapi-createprocessasuserw)). CI completa do novo candidato pendente.

CI [50576698591](https://github.com/croquete1/BioLab-Workbench/actions/runs/50576698591), SHA `20340df6e90e7614712936564092142bbf265c59`: os jobs Python Windows passaram com 796 testes e dez skips; os jobs Python Ubuntu falharam numa asserção que usava `Path` do sistema para comparar uma localização Windows. O probe Windows iniciou o AppContainer e falhou ao criar o primeiro marcador no VHDX. A documentação Win32 exige que o acesso ao recurso seja concedido tanto à identidade de utilizador/grupo como ao Package SID AppContainer ([Launch an AppContainer](https://learn.microsoft.com/en-us/windows/win32/secauthz/implementing-an-appcontainer)). O candidato seguinte normaliza o teste com `ntpath` e concede/verifica nos três caminhos apenas os pares mínimos de direitos: travessia no pai, modificação no VHDX e leitura/execução na Python fixada. A reprodução local de ACLs temporárias confirmou ambas as identidades; a prova runner Windows continua pendente.

CI [50577407377](https://github.com/croquete1/BioLab-Workbench/actions/runs/50577407377), SHA `88759ecb0af5ae47b15928a504c6034d9861d1f6`: quatro dos oito jobs passaram (Rust em ambos os sistemas e Python em Windows). Os jobs Python Ubuntu encontraram que `TEMP`/`TMP` ainda usavam barras POSIX enquanto `LOCALAPPDATA` já estava normalizada como caminho Windows. A prova Windows chegou à validação ACL e terminou com `AppContainer/user parent traversal ACL verification failed`; a condição agregada não distinguia se faltava a ACE mínima do Package SID ou o direito exigido ao utilizador. A correção candidata separa os diagnósticos, normaliza todos os caminhos Windows do bloco de ambiente e reutiliza um único snapshot ACL por caminho; mantém a máscara exata do Package SID e exige ao SID do utilizador os direitos e a herança necessários, sem exigir que a representação da ACE seja idêntica. Também regista a identidade adicional no baseline e atualiza o piso para 796 testes unitários. Esta correção ainda não tem CI.

Na validação local de `88759ec`, os 44 testes de sandbox e runner passaram; o helper ACL também passou numa pasta temporária, sem alterar a instalação Python. O `py_compile`, `check_roadmap.py`, `check_upstreams.py` e `git diff --check` passaram. A suíte integral local não foi aprovada: o clone promisor `blob:none` é recusado corretamente pelos testes de release e três testes de symlink requerem um privilégio indisponível nesta sessão. A CI integral é necessária para o novo SHA. A prova Linux anterior passou em `bc2ede8`; o código Linux não mudou nesta correção.

O proprietário confirmou no chat que fará a revisão humana qualificada e independente do desenho/prova do isolamento, separada da aprovação de âmbito. **Ambas continuam pendentes para o SHA final.** O CI Windows/Linux da PR e a revisão humana do SHA exato precedem qualquer smoke test de upstream; ainda serão necessários comandos, recursos e aprovação de âmbito por sistema operativo. Esta prova sintética, mesmo aprovada, não fecha F01.2 nem a F01.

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
