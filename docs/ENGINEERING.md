# Engenharia — aprendizagem aplicada

Referência complementar de implementação e aceitação. AGENTS.md rege a autoridade e o ROADMAP.md é a única checklist de progresso. Estas regras adaptam padrões de projetos anteriores ao BioLab Workbench; não comprovam que qualquer funcionalidade esteja implementada. Sem copiar código, dados ou regras de negócio de outros projetos.

## Execução lean e fecho
- Um preflight por lote: HEAD, base, issue/PR, reserva, consumidores e dependências. Reutilizar provas inalteradas; expandir auditoria só por risco concreto. Até três frentes independentes, sem preencher vagas artificialmente.
- Definir matriz curta antes de editar: critério, caminho real, invariante, prova positiva/negativa, bloqueio. Agrupar variantes da causa-raiz e fechar o critério; não abrir sucessivas PRs de documentação em substituição de funcionalidade.
- Testes focados durante edição; gates aplicáveis no SHA final. Estados PASS, FAIL, NOT_RUN e BLOCKED_ENVIRONMENT distintos. RED→GREEN quando viável; declarar quando não executado. Não confundir rerun verde com resolução de instabilidade.
- Revisão independente quando exigida; no regime individual autorizado em AGENTS.md, revisão técnica documentada para software elegível, nunca apresentada como independente. CI exato, integração autorizada e CI pós-merge. Reconciliar a checklist diretamente a partir da main e não usar totais históricos. Evidência inclui comando, ambiente, SHA, resultado e limitações.
- Corrigir findings materiais no mesmo lote; adiar melhorias não bloqueantes com risco e condição de retoma. Se não houver fecho repetidamente, identificar lacuna residual e mudar estratégia sem baixar gates.
- Distinguir a ordem de preparação técnica da ordem de aceitação: seguir as duas vertentes do ROADMAP.md. Na ausência de revisão qualificada, preparar apenas software próprio autónomo sem função de execução e provas sintéticas; não transformar esta frente em autorização de integração ou execução. O regime individual, as restrições de AGENTS.md e as condições de aceitação originais mantêm-se. Agrupar entregas funcionais de metadados/diagnóstico, não repetir auditorias nem contar subtarefas como critérios.

## Entregas funcionais consolidadas
- Antes de abrir PR, definir o resultado utilizável e respetivas provas de aceitação; agrupar implementação, consumidores, regressões e documentação do mesmo resultado. Não dividir uma causa-raiz em várias PRs sucessivas.
- Manter até três frentes realmente independentes, sem alterar trabalho reservado. Integrar cada entrega completa com CI exato; usar o tempo de CI em tarefas disjuntas e não em repetição de auditorias.
- Congelar melhorias cosméticas e otimizações especulativas enquanto não houver resultado funcional. Corrigir regressões materiais no próprio lote, adiar restantes findings com condição de retoma.
- Quando o caminho crítico estiver bloqueado por revisão qualificada, limitar preparação aos resultados autónomos autorizados; não fabricar avanço por quantidade de entregas. Reavaliar a estratégia se nenhuma frente elegível produzir utilidade concreta.

## Eficiência do CI sem reduzir cobertura

- Consolidar implementação, regressões e documentação da mesma causa antes de atualizar a PR. Evitar novos commits enquanto o SHA candidato está em validação, salvo finding material; não repetir um CI verde apenas para atualizar texto da PR.
- Integrar uma candidata de cada vez com base atual e CI exato. Depois do merge, selecionar a próxima candidata e sincronizá-la com a main; evitar atualizar todas as branches a cada integração quando isso só provocaria novos CI ultrapassados. Manter as reservas e a prova pós-merge de cada entrega.
- O workflow existente agrupa execuções por workflow, evento e número da PR, cancelando execuções anteriores dessa PR quando há uma revisão nova. Cada push na main usa o seu run_id, sem cancelamento por outro push. Cancelado nunca equivale a aprovado; a revisão atual tem de passar nos quatro jobs. Ver [concorrência no GitHub Actions](https://docs.github.com/en/actions/how-tos/write-workflows/choose-when-workflows-run/control-workflow-concurrency).
- Não usar cache de executáveis, toolchains ou diretórios target por defeito, nem eliminar provas de build/test/MSRV. Medir antes de adotar cache: incluir descarga, restauro, escrita, armazenamento e proveniência. As três toolchains, os dois SO e as provas de integração mantêm-se.
- Baseline #77, [CI 48190218984](https://github.com/croquete1/BioLab-Workbench/actions/runs/48190218984): Rust Ubuntu (147915777188) 38,880 s entre primeira e última linha do log, 21,153 s desde a primeira instalação até à verificação rustc; Rust Windows (147915776729) 56,204 s e 26,302 s, respetivamente. Diferença entre os inícios dos logs: 9m34,639s, não tempo individual de fila. O gargalo observado é a disponibilidade de runners, não a compilação. Registar nos próximos lotes tempos efetivos de fila quando disponíveis, duração e cancelamentos; não prometer reduções sem prova.

### Atualização de versões — 2026-12-15

- CI de referência: [#158 / 49510566757](https://github.com/croquete1/BioLab-Workbench/actions/runs/49510566757), 8/8 PASS. Os logs mostram Python 3.14.10 e 3.15.2 nos dois SO; Python 3.13.18 em Linux e 3.13.17 em Windows. A seleção de uma série não garante a revisão de manutenção mais recente.
- Fixar as revisões atuais 3.14.11 e 3.15.3 ([anúncio oficial](https://blog.python.org/2026/12/python-3153-31411/)); manter a cobertura 3.13 com 3.13.18 Linux/3.13.17 Windows. O [manifesto oficial de binários](https://github.com/actions/python-versions/blob/main/versions-manifest.json) confirma disponibilidade de 3.14.11/3.15.3 x64 nos dois SO, mas não de 3.13.18 Windows. A integração real Rust/Python é repetida também em 3.15.3 no job obrigatório existente. Não retirar as provas em 3.13, nem alterar nomes dos quatro checks obrigatórios.
- Rust 1.100.1, checkout 7.0.1 e setup-python 7.1.0 continuam atuais; preservar pins e compatibilidade Rust 1.85.0/1.85.1. A única crate direta, [winapi-util 0.1.11](https://docs.rs/crate/winapi-util/0.1.11), limita windows-sys a <=0.61; windows-sys 0.101.0 e windows-link 0.101.0 são versões posteriores, mas fora da resolução compatível. Manter Cargo.lock e o gate de versões exatas; não adicionar bindings ou dependências só para forçar versões.
- Não existem manifestos próprios de pacotes Python/Node adicionais. Candidatos científicos não integrados não são dependências de runtime e não devem ser instalados ou repinados sem os gates F01. A auditoria de versões não é uma auditoria integral de vulnerabilidades. CI deste lote ainda por validar; rever as versões efetivas nos logs, sem afirmar ganho de desempenho.

## Núcleo e persistência (F02)
- Separar contratos, política, fila, persistência, adaptadores e apresentação. Um proprietário por invariante; tipos e erros explícitos. Sem panic/unwrap sobre entradas externas, sucesso fictício, placeholders em caminhos entregues, ou supressões indiscriminadas de lint. Fixar toolchain e dependências no momento de adoção.
- Base de dados é autoridade de integridade: transações, constraints, migrações versionadas e imutáveis após publicação. Testar base real descartável, instalação limpa, migração, rollback, concorrência, indisponibilidade e recuperação.
- Estado de UI ou cache nunca concede autorização. Reserva, admissão e limpeza devem respeitar uma coordenação comum por destino. Falha de leitura ou inventário desatualizado não autoriza efeitos. Evitar bloqueio global de operações independentes.
- Idempotência: persistir reserva e resultado com identidade imutável, verificar leitura de confirmação; não repetir efeito incerto sem reconciliação. Cancelamento e falhas libertam apenas recursos da operação proprietária. Testar concorrência entre instâncias, temporários exclusivos e publicação atómica ou recuperável.
- Usar relógio monotónico para prazos, limites de filas, buffers, retries, armazenamento e logs; evitar bloqueio de executor e locks através de I/O não relacionado.
- Registos de execução e evidências versionados e imutáveis; correções por nova revisão ligada à anterior. Distinguir ausência confirmada, erro de leitura, dados obsoletos, cancelamento e resultado inconclusivo. Hash e identidade do objeto observado, não do solicitado.

## Validação, desempenho e interface (F03–F09)
- Aplicar testes aos consumidores reais; mocks são apoio, não prova de transações, concorrência ou hardware. Usar fixtures sintéticas sem significado biológico e ambientes descartáveis para infraestrutura. Nunca extrapolar provas de software a validade científica.
- Medir CPU/GPU, memória, latência, débito, energia quando disponível e armazenamento com cargas sintéticas. Otimizar bottlenecks medidos, não percentagem de ocupação. Preservar equivalência, limites e responsividade. Não alterar hardware ou baixar gates para ganhar velocidade.
- Distinguir fonte incompleta, dados não suportados, informação obsoleta e falha de aquisição; não apresentar zero ou sucesso por omissão. Validar entradas antes de efeitos, preservar proveniência e incerteza.
- UI: contratos tipificados, componentes partilhados, navegação e seleção coerentes, estados de loading/erro/vazio, layout adaptável, acessibilidade e verificação visual em dimensões diferentes. Não duplicar lógica científica na UI.
- Sem dados clínicos pessoais, ações externas arbitrárias, serviços pagos obrigatórios, ou alterações de autorização não aprovadas. Manter as restrições de uso do AGENTS.md.

## Registo de aprendizagem
Quando surgir uma lição realmente reutilizável, registar data, problema, causa-raiz, invariante, teste preventivo e critério afetado; referenciar evidência verificável. Não criar relatórios repetitivos ou reproduzir dados internos de outros projetos. Rever estas regras quando um padrão falhar, preservando a autoridade de AGENTS.md e os gates científicos.

- 2026-12-08, #9 — Topologia CPU Linux: respostas sysfs idênticas repetiam a análise e a expansão da mesma lista. Reutilizar apenas o último grupo interpretado no mesmo levantamento, sem dispensar nenhuma leitura nem a confirmação final das CPUs online. A regressão sintética verifica 4 098 leituras e apenas 3 interpretações para 4 096 CPUs; não é uma medição de desempenho em hardware.

- 2026-12-09, #85 — Publicação Python: uma escrita sem buffering pode devolver uma contagem inferior ao payload ou None, sem exceção; flush isolado não comprova completude. Confirmar a contagem antes do flush e devolver erro de transporte sem repetir uma escrita curta. Preservar os bytes nos casos de sucesso. Regressões por streams simulados e pipe POSIX real; CI do candidato obrigatório.

- 2026-12-09, #87 — Leitura Python: um prefixo JSON válido recebido de pipe não bloqueante não confirma EOF. Usar readinto com limite+1, distinguir None de zero, interromper sem resultado em falha de transporte. Sem alterar formatos ou limites. Regressões por streams fragmentados e processos POSIX reais; CI do candidato obrigatório.

- 2026-12-09, #89 — Diagnósticos Python: TextIOWrapper pode ocultar a ausência de progresso de stderr não bloqueante. Usar a mesma primitiva de publicação completa de stdout, UTF-8/LF para diagnósticos operacionais; código 2 só após escrita e flush confirmados, falha de transporte código 1 sem recursão. Não alterar argparse. Prova isolada Linux executada, CI do candidato obrigatório.

- 2026-12-09, #89 — Revisão após CI RED: o contrato de biblioteca permite stderr textual sem buffer; preservar esse caso com contagem de caracteres e flush. Preferir objetos de I/O reais a mocks sem semântica de escrita. CI inicial 48322229161 falhou em dois jobs docs; não reutilizar aprovação parcial.

- 2026-12-09, #107 — Ambientes locais reais divergem do CI: as duas máquinas de referência não tinham Python 3.13 (3.14 e 3.15), uma não tinha Chrome (só Edge) nem MSVC, e o perfil com carácter não ASCII partia a ligação Rust GNU em debug. Provar no hardware real antes de declarar portabilidade; detetar alternativas já presentes no sistema em vez de exigir instalações; documentar contornos locais sem os impor ao repositório. Job Python recente informativo no CI e guia INSTALL.md; nenhum critério afetado.
