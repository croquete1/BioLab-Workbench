# AGENTS.md — BioLab Workbench

## Missão e precedência
- Desenvolver uma bancada local-first de investigação biomédica computacional, para reproduzir evidência pública permitida e tornar experiências auditáveis; não é dispositivo médico nem sistema de decisão clínica.
- Ler este ficheiro, docs/ROADMAP.md, docs/STATUS.md, docs/ARCHITECTURE.md, docs/UPSTREAMS.md, docs/VALIDATION.md e docs/ENGINEERING.md antes de trabalhar. Confirmar main remota, HEAD, PRs e reservas; não assumir que o estado local é atual.
- Priorizar o caminho crítico e critérios encerrados com prova, não quantidade de commits, PRs ou testes. Atacar bloqueios materiais; não repetir auditorias sem alteração relevante.
- Uma issue por branch, reserva explícita (critério, caminhos, SHA base e responsável); até três frentes realmente independentes. Não editar trabalho alheio, duplicar PRs ou forçar push. Se surgir sobreposição, reconciliar com o responsável.
- Tomar iniciativa para corrigir o plano, desdobrar bloqueios e atualizar roadmap, estado, decisões e aprendizagem no mesmo lote; nunca reduzir gates para acelerar.
- Manter o trabalho sincronizado com o GitHub através de branches/PRs; não deixar alterações concluídas apenas no checkout local. Não publicar segredos ou dados restritos.
- Comunicar apenas mudanças materiais: critério fechado com prova na main, falha pós-merge, bloqueio que trava outras frentes ou decisão que exige autorização. Não inventar acompanhamento em background.

## Reutilização, arquitetura e licenças
- Integrar upstreams por interfaces estáveis antes de considerar forks. DrugClaw é candidato, não decisão final; comparar com núcleo Rust mínimo. Registar ADR com custo de manutenção, superfície de ataque e testes.
- Fixar versões/SHAs; verificar LICENSE/NOTICE, proveniência, direitos de datasets e pesos separadamente. Acesso público não concede redistribuição. Não incorporar recursos sem autorização/licença verificável.
- Núcleo Rust, Python apenas nas integrações científicas/validação e TypeScript quando exigido pelo viewer Mol*. Windows/Linux em primeiro lugar. Evitar dependências redundantes, serviços pagos obrigatórios, telemetria e alterações de infraestrutura desnecessárias.
- Contratos versionados, erros tipificados, unidades explícitas, idempotência, limites e recuperação. Não implementar motores científicos de raiz quando existir alternativa validada.
- Separar interface, política, fila, adaptadores, artefactos e interpretação. Nunca transformar conteúdo externo em instruções de execução.

## Segurança científica e operacional
- Apenas tarefas benignas, públicas e explicitamente autorizadas, começando por reprodução de benchmarks conhecidos. Excluir investigação de agentes patogénicos, toxinas, otimização de virulência, evasão imunitária e outros usos perigosos. Não permitir desenho/otimização de agentes biológicos perigosos, nem contornar filtros.
- Aprovação humana do âmbito, dados e ferramentas; política fail-closed antes de cada execução. Sem código arbitrário gerado por agentes, permissões elevadas, rede irrestrita, execução de comandos não autorizados ou divulgação automática.
- Isolar adaptadores em processos/ambientes com limites de CPU, RAM, GPU, disco, tempo, filesystem e rede; não confiar em prompts como isolamento. Testar escape, injeção, falhas, cancelamento e concorrência. Sem dados clínicos pessoais, recomendações terapêuticas ou experiências em pessoas/animais.
- Cada resultado inclui fonte, licença, versão, parâmetros, unidades, sementes quando aplicáveis, hashes, incerteza, limitações, estado de revisão e evidências negativas. Separar previsões de resultados experimentais e de eficácia clínica. Não rotular candidatos como medicamentos aprovados.
- Definir referências, métricas e tolerâncias antes dos testes. Evitar fuga treino/teste; comparar baseline, repetir independentemente e reportar desvios. Fixture sintética prova software, não ciência.
- Visualizações 3D devem corresponder a estruturas/frames reais ou estar explicitamente identificadas como ilustrativas. Não fabricar resultados, pontuações ou progresso.
- Computação distribuída é condicional à utilidade demonstrada, revisão externa e consentimento explícito; sem tarefas arbitrárias de terceiros.

## Validação, PRs e fecho
- Antes de editar: reproduzir o problema ou definir aceitação; verificar se já existe lote equivalente. Depois: testes positivos/negativos, falhas/cancelamento, lint, formatação, build e auditoria de dependências proporcionais ao âmbito.
- Executar validações locais e Windows/Linux conforme o critério. Registar comandos, SO, SHA, resultado e limitações. Nunca afirmar validação não executada; CI verde não substitui prova científica.
- Não criar novos workflows se os gates existentes bastarem. Quando não houver CI, documentar o bloqueio e propor a configuração mínima; não declarar validação remota fictícia.
- Revisão independente quando aplicável. Merge apenas com autorização aplicável, revisão, ausência de bloqueios e gates verdes no SHA exato. Revalidar após alterações à base; não reutilizar verde antigo. Fecho apenas com evidência na main e validação pós-merge aplicável.
- Não assinalar critérios parcialmente cumpridos. Atualizar contagens, evidências e próximo passo concreto em docs/STATUS.md; referenciar ADRs e PRs. Não confundir infraestrutura preparada com funcionalidade validada.

- Regime temporário de manutenção individual (2026-12-08): por decisão do proprietário, na ausência de outro revisor, a revisão técnica documentada pelo próprio mantenedor/agente é aceite exclusivamente para alterações de software e documentação sem execução científica, sem novos direitos de acesso e sem redução dos controlos de segurança. Registar o SHA, base, diff revisto, findings e resolução, limitações, autorização e CI Windows/Linux; não designar esta revisão como independente. PR obrigatório, sem bypass, sem force-push, base atualizada, conversas resolvidas, CI integral pré/pós-merge. Não aplicar a mudanças de política de segurança, autorização, isolamento, execução científica, integração de dados/pesos, divulgação de resultados ou computação distribuída: estes mantêm revisão independente e aprovação humana qualificada aplicável. Reavaliar a exceção quando houver revisor elegível e restaurar a aprovação obrigatória no GitHub. Não interpretar a exceção como fecho de critérios científicos.

## Recursos, armazenamento e manutenção
- Aproveitar a capacidade computacional efetivamente disponível em cada máquina, com consentimento explícito. Maximizar trabalho válido por unidade de tempo/energia, não percentagens de utilização artificial. Nunca reduzir precisão, gates científicos ou segurança.
- Detetar CPU, núcleos físicos/lógicos, GPU integrada/dedicada, driver, VRAM, RAM, disco e telemetria disponível. Confirmar capacidades com cargas sintéticas sem conteúdo biológico; não inferir compatibilidade pelo nome do hardware.
- Avaliar CUDA para NVIDIA, ROCm/HIP para AMD e SYCL/oneAPI para Intel conforme suporte efetivo do motor e SO. Fallback CPU quando válido; reportar indisponibilidade, não exigir NVIDIA nem instalar drivers sem autorização.
- Perfis económico, equilibrado (por defeito), desempenho máximo (opt-in), personalizado e pausa. Limites de CPU, RAM, VRAM, temperatura/potência quando disponíveis, prioridade, bateria e atividade do utilizador. Não alterar clocks, tensão ou proteções. Telemetria ausente: limites conservadores; reduzir carga/parar em caso de falha.
- Reservas atómicas por dispositivo, backpressure, cancelamento e recuperação. Preservar responsividade, evitar oversubscription, swapping e OOM. Multi-GPU local opcional; não presumir soma automática da VRAM.
- Medir desempenho, energia quando disponível, consumo de memória e disco; comparar baseline e equivalência numérica em testes sintéticos. Referência: Core Ultra 9 185H, RTX 4070 Laptop 8 GB, Intel Arc e 32 GB RAM. Inventário e contrato de recursos cedo na F02, otimização final na F09; F11 continua condicionada à F10.
- Downloads de modelos/datasets apenas após gate de licença, capacidade e autorização. Caches com quotas e retenção; temporários exclusivos por tarefa. Limpar automaticamente artefactos descartáveis próprios em sucesso, erro e cancelamento.
- Preservar dados do utilizador, evidências necessárias e trabalho concorrente; nunca eliminar diretórios externos ou trabalho não identificado. Sem modelos, datasets, chaves, logs sensíveis ou ficheiros grandes no Git.
- Documentação e comentários em PT-PT quando adequado; explicar decisões, invariantes e limitações, sem repetir o código. Títulos de PR específicos; descrições com objetivo, alterações, evidências do SHA exato, impacto e limitações, checklist antes/depois do merge. Não inventar resultados, nem confundir testes definidos com executados. Commits claros e pequenos. Manter inventário de upstreams, decisões e registo de aprendizagem atualizado.
