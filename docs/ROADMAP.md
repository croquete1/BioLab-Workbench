# Roadmap — BioLab Workbench

**Revisão 0.4 · 2026-12-08 · 14 fases / 47 critérios**

Estado desta checklist: **6/47 critérios encerrados; 2/14 fases encerradas (F00, F01)**.

O estado oficial é o da checklist na main, com referência à evidência integrada e ao CI pós-merge. O resumo inicial é verificado automaticamente: deve refletir as contagens e identificar todas as fases integralmente encerradas (ou `nenhuma`), na ordem da checklist. `[x]` só com referência à evidência na main e validação pós-merge; `[ ]` significa aberto. Cada critério fechado termina com um único marcador `Evidência:` seguido do URL canónico do commit na main (SHA de 40 caracteres hexadecimais minúsculos); não incluir texto posterior nem esse marcador de fecho em critérios abertos. A validação sintática não é um renderizador Markdown nem prova do mérito da evidência. O validador aceita quebras LF, CRLF e CR; separadores Unicode ou de controlo não podem criar critérios. Não medir avanço por número de commits. Não antecipar autonomia/distribuição para compensar critérios em falta.

Os títulos das fases e as descrições dos critérios usam texto simples, com pelo menos uma letra ou número. Coloca endereços web, endereços de e-mail, ligações, ênfase e outros elementos Markdown nas notas fora da checklist. O sufixo canónico `Evidência:` dos critérios fechados mantém-se.

## F00 — Fundação e governação
- [x] F00.1 Nome, proprietário, visibilidade e licença do código original aprovados; repo publicado. Evidência: https://github.com/croquete1/BioLab-Workbench/commit/8d80928d798323a38fa7861c3dd34d5a9598e5ea
- [x] F00.2 Roadmap, limites de utilização e arquitetura revistos; responsabilidade e processo de revisão definidos. Evidência: https://github.com/croquete1/BioLab-Workbench/commit/8d80928d798323a38fa7861c3dd34d5a9598e5ea
- [x] F00.3 Validador documental e regras de proteção verificadas na main. Evidência: https://github.com/croquete1/BioLab-Workbench/commit/8d80928d798323a38fa7861c3dd34d5a9598e5ea

## F01 — Auditoria e seleção de upstreams
- [x] F01.1 Fixar SHA/tag, licença, requisitos, dependências e riscos de DrugClaw, ToolUniverse, Biomni, DeepMol, Mol*, RDKit e candidatos de execução; inventário verificável, sem importar recursos não autorizados. Evidência: https://github.com/croquete1/BioLab-Workbench/commit/5b27172adfe3e231842c2f233aaff37c2b81608e
- [x] F01.2 Compilar/executar smoke tests mínimos dos candidatos em Windows/Linux, com ambiente isolado, sem APIs pagas; medir RAM/VRAM/disco/tempo e falhas; registar incompatibilidades. Evidência: https://github.com/croquete1/BioLab-Workbench/commit/c32eb378a76947fa47aff3fbbb2c2df4075e9f03
- [x] F01.3 Comparar fork DrugClaw vs núcleo Rust mínimo com adaptadores externos, provar contrato de integração e decidir em ADR; não confundir compatibilidade documental com testes. Evidência: https://github.com/croquete1/BioLab-Workbench/commit/d280a5a7bda70be6f7116f69ee1801e4862b9232

## F02 — Núcleo local e isolamento
- [ ] F02.1 Núcleo Rust, CLI local e contrato de adaptador versionado incluindo requisitos de recursos/backend e inventário CPU/GPU/RAM/VRAM; teste de contrato com fixture sem valor biológico.
  - A [conferência do eco da fila transitória](ADAPTERS.md#conferir-o-eco-da-fila-transitória) liga o contrato e os recursos à tentativa publicada. A [prova entre processos](F02.md#ver-o-resultado-da-entrega-limitada) distingue cancelamento, sucesso, falha e limites inferiores ao pedido. A [perda depois de continuar](F02.md#perder-a-abertura-após-continuar) conserva a distinção entre o recibo do lote e a saída de uma única tentativa. Pares guardados não restituem a observação nativa.
  - A [comparação local](F02.md#comparar-com-esta-máquina) usa a mesma leitura de inventário e dos limites do processo para todo o catálogo ou para as mensagens conferidas. Mantém explícitas as medições indisponíveis e a falta de confirmação da capacidade.
  - A [conferência por tentativa](ADAPTERS.md#conferir-as-tentativas-de-uma-fila) relaciona mensagens, estado persistido, catálogo e inventário. Com a guarda e o recibo original pode conferir os bytes de entrada e saída. A fotografia sozinha só permite confrontar metadados.
  - A [conferência de um lote](ADAPTERS.md#conferir-o-descritor-de-um-lote-com-o-catálogo) verifica os pares, a correspondência integral do descritor e os requisitos perante o inventário. A descrição guardada não atesta a execução.
  - Os [relatórios A2 e do catálogo](ENGINEERING.md#supervisão-da-fila) não partilham descritores, observações ou limites mutáveis com a origem nem entre comparações. As opções inválidas são recusadas mesmo se faltar inventário estruturado.
  - A [comparação A2 de pedidos e observações](METADATA.md#variações-de-requisitos-e-de-recursos-observados) usa apenas exportações verificadas. Mantém em aberto o contrato operacional e a comprovação de recursos efetivos.
  - O [diagnóstico de limites do processo](METADATA.md#limites-visíveis-do-processo) distingue as quotas observáveis de um cgroup v2 ou Job Object das contagens do inventário. A observação é local e não concede autorização.
  - O [relatório A2 com limites](METADATA.md#limites-do-processo-no-relatório-a2) mantém a projeção do inventário e os tetos do grupo na mesma observação. O verificador recalcula as diferenças numéricas. A capacidade efetiva e a admissão permanecem por avaliar.
  - A [matriz declarativa](ADAPTERS.md#matriz-com-limites-do-processo) confronta até 32 descritores com a mesma observação do grupo. Cada linha coincide com a consulta individual. As distribuições de VRAM das fontes guardadas permanecem separadas.
  - A [comparação portátil do catálogo](METADATA.md#comparação-portátil-do-catálogo) conserva duas projeções e permite recalcular as margens em cada descritor. A conferência local não atesta a máquina ou o produtor.
  - A [validação local](VALIDATION.md) exige pelo nome as provas do catálogo, dos limites de processo e das projeções A2. A referência exige também as dez regressões recentes de identidade Linux, independência de projeções e coerência de fila (973 nomes unitários na #597). A [PR #600](https://github.com/croquete1/BioLab-Workbench/pull/600) eleva a referência a 979 e verifica a correspondência por módulo nas execuções paralelas. A simples conservação dos totais por módulo não permite substituir esses testes. A #597 exige ainda três provas de transporte no filho (982 nomes), sem alterar os gates. Os [produtores](../tests/metadata_build.py) são conferidos na pasta efetiva de compilação. Esta revisão exige 1018 nomes unitários e 42 integrações de metadados, incluindo a execução direta de testes do dossier e da fila. O CI local Windows/Linux passou na revisão `d989ffe5`. A nova revisão exige validação própria.
- [ ] F02.2 Fila persistente, idempotência e estados explícitos; recuperação após interrupção, cancelamento e falha de processo.
  - A [publicação inicial](QUEUE.md#publicação-inicial-das-três-filas) impede adotar uma criação incompleta. A [reconciliação da saída](F02.md#resolver-a-saída-com-processos-ainda-por-confirmar) exige observação da tentativa original e conserva o prazo mesmo se faltar confirmar os processos.
  - A [cópia privada da decisão](F02.md#guardar-a-prova-antes-de-alterar-a-fila) liga a revisão da fila ao confronto após perda do recibo. A [prova de queda](QUEUE.md#cópia-privada-antes-da-decisão) conserva as tarefas alheias e permite decidir apenas as fases pendentes.
  - A [paragem da entrega parcial](QUEUE.md#paragem-depois-de-perder-o-dono) conserva a decisão de cancelamento se a fila desaparecer antes ou depois do sinal. A [prova de perda abrupta](F02.md#cancelar-uma-entrega-se-a-fila-desaparecer) exige o filho original, o fim dos canais e a libertação do volume antes de publicar o resultado.
  - O [percurso de recuperação](F02.md#recuperar-uma-fila-transitória-no-terminal) confere uma decisão por tentativa e distingue a interrupção já gravada do cancelamento por confirmar. A [retoma supervisionada](QUEUE.md#recuperação-supervisionada-da-fila-transitória) exige a testemunha original e preserva as restantes tarefas. A perda simultânea da observação de saída e da guarda continua a impedir a retoma.
  - Na [fila simples](F02.md#rever-uma-fila-simples), distinguir criação de reabertura, prever as interrupções antes de gravar e conferir depois todas as tarefas. Uma revisão desatualizada ou um registo transitório incompatível impede a gravação. Preservar saídas sob guarda quando a fila divergir antes da reconciliação em lote.
  - O [diagnóstico local](F02.md#inspecionar-a-fila-antes-de-reabrir) distingue uma publicação pendente de uma estabilizada, sinaliza referências incompatíveis e compara todas as tarefas após a reabertura. Não altera filas antigas nem atribui custódia.
  - A [confirmação da testemunha](QUEUE.md#retoma-do-eco-depois-de-perder-a-fila-aberta) tem de chegar dentro do prazo original. A perda da observação mantém a retoma bloqueada, mesmo depois de recolher os processos de teste.
  - O [eco com uma única fila](QUEUE.md#eco-com-uma-única-fila) liga a reserva ao contrato e rejeita respostas antigas. As provas nos dois sistemas perdem o dono e o supervisor em ambas as ordens, incluindo uma reabertura com o trabalhador ainda vivo. A [retoma após perda das guardas](QUEUE.md#retoma-do-eco-depois-de-perder-a-fila-aberta) exige a testemunha original e uma revisão atual. A perda da testemunha bloqueia a repetição.
  - A [publicação da fila transitória](QUEUE.md#publicação-da-fila-transitória) confere a identidade e os bytes na reabertura. Os testes cobrem a perda durante a substituição, a reposição de uma fila antiga e a recusa de um registo em falta. A [CLI](F02.md#identificar-as-tarefas-de-uma-publicação-interrompida) identifica as tarefas e tentativas de uma publicação interrompida e distingue as alterações visíveis das que ficaram por aplicar. A [reabertura após revisão](F02.md#reabrir-apenas-a-publicação-revista) recusa a decisão se outro dono tiver alterado a publicação.
  - A [fila para escritas transitórias](QUEUE.md#escritas-transitórias-após-perda-do-dono) recupera após terminação forçada sem reutilizar bytes nem apagar por nome. Permite desistir quando não se consegue confirmar a saída. As áreas históricas com nome e sem guarda continuam preservadas.
  - O [contrato por tentativa](QUEUE.md#contrato-sintético-por-tentativa) associa o catálogo, a chave, o pedido e a saída declarada. A retoma usa outro ID de pedido. Há [um exercício local](F02.md#experimentar-o-ciclo-de-uma-tarefa) e provas com processos próprios. A associação original em memória não é recuperável por nome.
  - A [conferência agregada de fila](METADATA.md#conferência-de-agregados-de-fila) rejeita a perda ou o aparecimento de tarefas esgotadas sem alterações compatíveis de tentativas e a mudança da indicação da cabeça FIFO quando se preservam as mesmas tarefas em espera. Os estados sem contador explícito, conflitos e exclusivos são tratados como intervalos, não como certezas; a matriz limita a capacidade de conservar esgotados nas correspondências possíveis, sem compensação por estados de destino não ligados.
  - O [resumo A2 de fila](ENGINEERING.md#supervisão-da-fila) e a secção atual da comparação são fotografias independentes. A alteração de uma delas não pode mascarar uma incoerência na conferência do relatório.
  - A [conferência de reabertura](QUEUE.md#conferência-de-reabertura) confronta dois TSV no Rust ou duas descrições JSON no diagnóstico local. A [vista de leitura A2](METADATA.md#vista-de-leitura-a2) associa o diagnóstico a agregados coincidentes.
  - A [prova nativa de supervisão e retoma](QUEUE.md#supervisão-e-retoma-observada) cobre árvores de teste em Linux e Windows, inclusive perda do supervisor, prazo e falha de observação. A retoma explícita por observação fica ligada à abertura e à tentativa. A aceitação requer ainda revisão independente do isolamento, integração autorizada e prova da contenção e libertação de recursos no ambiente de execução real.
  - A [retoma com guarda de temporários](QUEUE.md#retoma-com-guarda-de-temporários) associa o plano à primeira tarefa antes de registar o arranque. A [custódia pelo observador](QUEUE.md#custódia-pelo-observador) permite voltar a confirmar a limpeza depois de perder a abertura da fila. Exige nova observação da árvore e a guarda original. Continua em falta a reconciliação quando se perde também essa guarda.
  - A [retoma em lote](QUEUE.md#retoma-em-lote-sob-custódia) confere todas as tentativas, árvores e áreas antes da primeira remoção. A publicação da fila é conjunta. Uma falha de remoção exige reconciliar os restos, sem restaurar automaticamente ficheiros já apagados.
  - A [prova de perda das guardas](../tests/recovery/loss.rs) exige que a segunda abertura preserve o estado interrompido, sem rearranque automático. A adoção ou eliminação de áreas órfãs continua fora deste percurso.
  - Revalidação local de 27/12/2026: Rust/Cargo 1.100.1 passou a matriz Linux offline no SHA `ca005e44144548392f3e063a40aee24aa678e9f5`, com 302 aprovações Rust, 51 testes F02/distribuição, 67 testes de CI/documentação (um skip Windows previsto), 22 integrações metadata e 70/70 casos repetidos de supervisão. Isto remove a indisponibilidade local de Rust 1.100.1; não fecha a reconciliação após perda da guarda nem substitui 1.89.0, 1.90.0, revisão independente ou qualificação do isolamento.
  - O comando `biolab-core describe-workspaces 1 caminho` oferece um inventário limitado e sem mutações dos candidatos a área órfã. Não associa um diretório a uma tarefa, não observa a árvore de processos e nunca autoriza retoma ou eliminação. Serve para localizar evidência a rever. Com uma captura anterior, a [conferência de associações](QUEUE-RECOVERY.md#perda-de-todas-as-guardas-de-áreas-com-nome) valida os cancelamentos exatos e a ausência de libertações. O [diagnóstico de associações](QUEUE-RECOVERY.md#detetar-identidades-repetidas) localiza tentativas que declaram o mesmo objeto na mesma fotografia, incluindo conflitos com o armazenamento local. A custódia física das áreas antigas permanece por resolver.
  - A [fila com áreas registadas](QUEUE-RECOVERY.md) conserva a associação por tentativa, confronta duas fotografias e produz um relatório local. O cancelamento explícito após perda da guarda preserva as áreas. Ainda falta demonstrar como resolver as áreas pendentes sem a guarda original e sem presumir posse, saída dos processos ou autorização de limpeza. F02.2 permanece aberta.
  - A [custódia fora do observador](QUEUE.md#custódia-fora-do-observador) conserva as guardas desde o início da tentativa. O [percurso de recuperação](F02.md#conservar-as-áreas-quando-se-perde-o-observador) exige uma nova observação por árvore e recusa repetir uma entrega perdida. A perda do último dono continua a impedir a adoção das áreas antigas.
  - A [verificação do armazenamento](QUEUE-RECOVERY.md#continuidade-do-armazenamento) abrange a criação, a escrita por blocos e a publicação. As guardas sobreviventes recusam a troca do bloqueio entre aberturas. Sem essas guardas continua a faltar a prova de continuidade.
  - O [percurso do operador](QUEUE-RECOVERY.md#decisões-no-terminal) permite pré-visualizar interrupções, registá-las e cancelar tentativas interrompidas sem remover as áreas. A comparação posterior verifica cada transição nas duas fotografias. A prova de saída dos processos e de posse dos ficheiros continua separada.
  - A [seleção de guardas e reconciliação mista](QUEUE.md#seleção-de-guardas-e-reconciliação-mista) distingue as tentativas sem guarda das que ainda podem ser conferidas. As respostas pertencem a um pedido específico, mesmo com IDs iguais em filas diferentes. Retomas e limpezas terminais podem produzir uma só substituição da fila. Uma remoção física parcial continua a exigir preservação e revisão.
  - O [histórico de recuperação](QUEUE-RECOVERY.md#histórico-de-recuperação) conserva a sequência de fotografias e compara a fila completa a cada passo. A [revisão administrativa](QUEUE-RECOVERY.md#preservar-a-revisão-durante-a-decisão) exige os originais até à confirmação. A [conferência entre históricos](QUEUE-RECOVERY.md#conferir-a-sequência-das-decisões) assinala a primeira divergência mesmo quando coincidem os estados finais. A perda efetiva do observador e a perda de todas as guardas têm [provas distintas](../tests/exchange_process/tracked/observer.rs). Mesmo uma testemunha que confirme a saída dos processos conhecidos não restitui a guarda. Falta a avaliação independente da continuidade de custódia e da contenção no ambiente real.
  - Se faltar o recibo, a [comparação das fotografias finais](QUEUE-RECOVERY.md#comparar-sem-repetir-uma-decisão) permite identificar o que mudou, mesmo sem saber que operação procurar. Uma alteração compatível continua a exigir confirmação da origem pelo operador. A [inspeção conjunta](QUEUE-RECOVERY.md#conferir-a-fila-e-as-áreas-em-conjunto) mantém visíveis as pastas em falta mesmo quando a fila não mudou ou quando outra tarefa foi cancelada.
  - A [entrega partilhada](QUEUE.md#entrega-vinculada-ao-supervisor) exige a decisão e os canais do processo original também na conclusão normal. A interrupção após um prefixo no trabalhador confinado permite cancelar sem consumir a reserva de outra tarefa. O teste recusa respostas válidas trocadas entre filas.
  - O [cancelamento durante a entrega](QUEUE.md#limites-nativos-do-processo-de-eco) exige correspondência da tentativa, da fila e do bloqueio antes do sinal. A prova de eco parcial conserva as outras tarefas e recusa um identificador anterior depois da retoma. A [perda do dono e da testemunha](F02.md#provar-a-saída-da-árvore-com-a-quota-ocupada) exige a recolha dos processos do eco mesmo quando já não se pode confirmar a tentativa.
  - O [registo de pedidos](QUEUE.md#continuidade-do-pedido-após-reabertura) compara a fila reaberta com as chaves, tentativas e decisões que o contrato sintético conserva em memória. Uma cópia anterior à retoma ou à limpeza não pode servir de comprovativo para as repetir.
  - A [continuidade da guarda](QUEUE.md#continuidade-após-uma-recusa-do-sistema) permite reabrir após uma publicação incerta e conferir o inventário restante depois de uma recusa do SO. A continuação exige a guarda original e novas observações. A perda de todas as guardas continua a impedir a limpeza.
- [ ] F02.3 Sandboxing, allowlist de ações/saídas, quotas, temporários exclusivos e limpeza segura; testes negativos de escape, concorrência e falha.
  - Antes da entrega, o [supervisor da prova](QUEUE.md#isolamento-do-eco-fixo) observa as políticas do processo suspenso em Windows e o filtro adicional no filho de Linux. A preparação e a entrega usam o mesmo prazo.
  - No [perfil partilhado](QUEUE.md#fila-e-supervisor-no-mesmo-volume), a fila e o supervisor repartem 2 MiB de conteúdo. Antes de continuar, a fila verifica a identidade e a atribuição de cada extensão com os dois escritores ativos. A prova mede a libertação em ambas as ordens de perda. A exclusão do supervisor mantém-se após perda da fila.
  - As [reservas do eco](QUEUE.md#reservas-físicas-do-eco-confinado) medem a atribuição no sistema de ficheiros, exigem recusa de crescimento pelo SO e conferem a libertação das 32 extensões depois da perda do dono. Uma segunda prova limita o conjunto a uma extensão de 2 MiB e volta a medir as 32 vistas. A [medição no escritor Rust](QUEUE.md#abertura-e-reserva) cobre a sobrealocação por crescimento em Windows. A [fila de eco](QUEUE.md#medição-obrigatória-na-fila-de-eco) exige a cobertura das identidades reais antes de reservar, emitir e confirmar. O teto do objeto não estabelece a quota de um volume do produto.
  - A [prova de capacidade física](F02.md#esgotar-um-volume-descartável) exige recusas `ENOSPC` na reserva e na publicação, preservação das tentativas na recuperação e reutilização integral após libertação. O âmbito é a fila transitória num `tmpfs` limitado, sem autorização de execução nem garantia de quota para um adaptador real.
  - O [eco confinado](QUEUE.md#isolamento-do-eco-fixo) exige filtro do kernel em Linux e AppContainer com zero capacidades em Windows para uma operação fixa. A perda real do supervisor tem observação exterior e a remoção do perfil de teste é conferida. A cobertura não se estende ao produto ou a programas arbitrários.
  - A [prova nativa do eco](QUEUE.md#limites-nativos-do-processo-de-eco) exerce os limites de memória, CPU, processos e resposta com a fila em Windows e Linux. Não demonstra o confinamento geral de rede e sistema de ficheiros nem a quota física de disco do produto.
  - O [controlo do conteúdo original](QUEUE.md#conferência-dos-bytes-originais) protege também ecos e prefixos alterados sem mudar o tamanho. A referência fica com a guarda original e é limitada a 2 MiB por lote.
  - As [saídas declaradas e a remoção seletiva](QUEUE.md#saídas-declaradas-e-remoção-seletiva) limitam a recolha e a limpeza a entradas verificadas. A [escrita por blocos](QUEUE.md#escrita-por-blocos) limita os bytes e os nomes antes de criar a saída e entre entregas. Faltam quotas físicas e contenção efetiva de processos, rede e sistema de ficheiros, incluindo proteção contra substituições concorrentes.

### Acompanhamento da F02

A fase permanece aberta. A [reserva #596](https://github.com/croquete1/BioLab-Workbench/issues/596) e a [PR #597](https://github.com/croquete1/BioLab-Workbench/pull/597) concentram a integração técnica. As issues #9 e #11 estão encerradas apenas como preparação; não provam F02.1. A [#536](https://github.com/croquete1/BioLab-Workbench/issues/536) continua aberta para a limpeza do contentor sintético; a [PR #537](https://github.com/croquete1/BioLab-Workbench/pull/537) já integrou a correção de identidade e confirmação de ausência, com CI pós-merge aprovado. Separar essa entrega da aceitação residual da F02.2 e não duplicar a implementação.

| Critério | Prova técnica existente e lacuna residual |
|---|---|
| F02.1 | [Contrato e inventário](F02.md#conferir-requisitos-e-recursos) com descritores e observações sintéticas. Falta a aceitação do contrato e a operação autorizada no ambiente de destino. |
| F02.2 | [Recuperação da fila](F02.md#experimentar-a-perda-do-dono), [decisões por tentativa após uma queda](F02.md#decidir-por-tentativa-depois-de-uma-queda) e [associações antigas](QUEUE-RECOVERY.md#perda-de-todas-as-guardas-de-áreas-com-nome). A [integração da fila com o supervisor e a CLI](F02.md#integrar-a-fila-e-o-supervisor) observa processos reais do eco sintético. Falta validar a custódia e a ausência de órfãos na operação de produto aprovada. |
| F02.3 | [Limites do processo sintético](F02.md#exercitar-os-limites-do-processo), [quota por volume da aplicação em Windows](F02.md#orçamento-por-volume-em-windows) e [volume cheio em Linux](F02.md#esgotar-um-volume-descartável). Faltam o ensaio físico em NTFS, o isolamento e as quotas físicas de todo o produto e a revisão independente aplicável. |

Os resultados locais das PRs não substituem a evidência integrada na main. Os workflows remotos foram desativados por decisão do proprietário; as condições de aceitação não foram alteradas. Consultar a [matriz de cobertura](F02.md#cobertura-e-limites-da-f02), o [estado](STATUS.md#fase-atual-f02--núcleo-local-e-isolamento) e a [validação](VALIDATION.md#supervisão-nativa-da-fila) para distinguir as provas já obtidas dos resultados em falta.

## F03 — Evidência bibliográfica
- [ ] F03.1 Integração seletiva de ToolUniverse e fontes públicas (PubMed/Europe PMC), com registo de licença, versão/data, cache e limites de acesso.
- [ ] F03.2 Pesquisa, deduplicação, referências resolúveis e distinção entre texto integral, resumo, pré-print e artigo revisto; tratamento de retratações quando disponível.
- [ ] F03.3 Benchmark de extração/citações em artigos públicos autorizados; medir cobertura, erros e citações inexistentes; falhas e incerteza visíveis.

## F04 — Modelos locais
- [ ] F04.1 Verificar cartões e termos dos modelos MedGemma/TxGemma candidatos, respetivas versões e hardware; escolher modelo com execução efetivamente medida.
- [ ] F04.2 Adaptador local sem chaves pagas; testes offline, limites de memória, cancelamento e saída estruturada.
- [ ] F04.3 Avaliação cega de respostas com fontes, recusa fora de âmbito e incerteza; revisão humana; nenhum resultado clínico automático.

## F05 — Dados e química computacional
- [ ] F05.1 Registo de datasets públicos permitidos, hashes, versão, unidades, licenças e proveniência; usar apenas dados aprovados e não clínicos pessoais.
- [ ] F05.2 Integração RDKit/DeepMol em processo isolado para análise descritiva e reprodução de benchmarks públicos benignos; verificar dados inválidos, unidades e limites.
- [ ] F05.3 Reproduzir pelo menos um resultado público permitido, com separação treino/teste, baseline, métricas e tolerâncias pré-definidas; relatar desvios.

## F06 — Visualização 3D científica
- [ ] F06.1 Integrar Mol* para carregar estruturas públicas aprovadas e fixtures; rotação, zoom, superfícies e representações moleculares.
- [ ] F06.2 Reprodução de trajetórias públicas autorizadas, ligada a frames reais; indicar fonte, unidades e qualidade; distinguir animação ilustrativa de simulação.
- [ ] F06.3 Painel de experiências com estados, falhas, incerteza e proveniência; acessibilidade básica e testes de desempenho Windows/Linux.

## F07 — Simulações e rastreabilidade
- [ ] F07.1 Avaliar OpenMM/GROMACS e Vina apenas em benchmarks públicos benignos autorizados; selecionar adaptador por evidência, custo e licença.
- [ ] F07.2 Registar versão, parâmetros, sementes quando aplicáveis, inputs/outputs e checksums; reexecução independente dentro de tolerâncias pré-definidas.
- [ ] F07.3 Comparar resultados com referências publicadas; estados de execução separados de interpretação científica; sem aprovação automática de candidatos.

## F08 — Orquestração científica assistida
- [ ] F08.1 Avaliar integração seletiva de Biomni e capacidades do DrugClaw escolhido; planeamento estruturado sem execução arbitrária.
- [ ] F08.2 Aprovação humana de âmbito e ações; permitir apenas ferramentas e dados autorizados; testes de tentativas de fuga do âmbito e injeção de instruções.
- [ ] F08.3 Revisão independente de relatórios, contradições, fontes e limitações; benchmark de rastreabilidade e qualidade face a processo manual.

## F09 — Desempenho e produto local
- [ ] F09.1 Inventário de hardware e matriz de capacidades medidas por SO/backend; CPU e NVIDIA inicialmente, AMD/Intel e multi-GPU condicionados a suporte real. Benchmark sintético de débito, latência, RAM/VRAM, temperatura/energia quando disponíveis e disco; equivalência numérica e baseline na máquina inicial de desenvolvimento (Ryzen 7 5800X, RTX 3070 8 GiB VRAM, 16 GiB RAM instalada, aumento previsto sem capacidade definida) e no portátil de referência adicional (Core Ultra 9 185H, RTX 4070 Laptop 8 GB, Intel Arc, 32 GB RAM). Registar indisponibilidades.
- [ ] F09.2 Gestor adaptativo: perfis económico/equilibrado/desempenho máximo opt-in/personalizado/pausa; reservas atómicas, prioridades, quotas, retenção, controlo térmico quando suportado, proteção de bateria e responsividade. Testar contenção, cancelamento, recuperação, falta de memória/disco, GPU indisponível e telemetria degradada com cargas sintéticas; preservar evidências e limites científicos.
- [ ] F09.3 Instalação local Windows/Linux, configuração clara, desinstalação e execução sem serviços pagos obrigatórios; seleção explícita de dispositivos/backends, diagnóstico de incompatibilidades, fallback CPU quando válido e revisão de segurança das dependências. Validar perfis e métricas sem prometer ganhos universais.

## F10 — Validação externa e utilidade
- [ ] F10.1 Obter feedback de investigadores qualificados sobre um caso benigno e concreto; documentar necessidade e comparação com alternativas existentes.
- [ ] F10.2 Executar reprodução independente com critérios definidos antes do teste; publicar resultados negativos e limitações; revisão externa registada.
- [ ] F10.3 Decisão explícita de continuar, contribuir upstream ou parar; não avançar para rede distribuída sem ganho demonstrado e revisão de segurança.

## F11 — Computação distribuída (condicional)
- [ ] F11.1 Modelo de ameaças e consentimento explícito; apenas workloads públicos, benignos, revisados e aprovados; nenhuma tarefa arbitrária de terceiros.
- [ ] F11.2 Prova de conceito com workers isolados, identidade, integridade, quotas e revogação; sem execução remota de código arbitrário.
- [ ] F11.3 Validação de resultados, falhas de rede e recursos, transparência de tarefas e auditoria independente; autorização específica antes de disponibilização pública.

## F12 — Distribuição e manutenção
- [ ] F12.1 Documentação de instalação, uso permitido, limitações, licenças e contribuição; política de segurança e reporte de incidentes.
- [ ] F12.2 Release reproduzível com SBOM, checksums e validações Windows/Linux; sem modelos/dados não redistribuíveis.
- [ ] F12.3 Plano de manutenção, atualização de upstreams, regressões, custos e revisão científica periódica; critérios de suspensão do serviço.

## F13 — BioLab Compute Hub: redes científicas externas (condicional)
- [ ] F13.1 Auditoria das fontes oficiais, licenças, termos, interfaces suportadas e âmbito dos projetos; decisão documentada por plataforma.
- [ ] F13.2 Folding@home: integração condicionada do componente oficial, proveniência verificável e identidade preservada.
- [ ] F13.3 BOINC: integração condicionada do componente oficial por interface suportada.
- [ ] F13.4 Catálogo restrito a projetos e tarefas aprovados, com consentimento; sem inscrição automática ou tarefas arbitrárias.
- [ ] F13.5 Gestão comum de recursos, prioridades e prevenção de conflitos, subordinada a F09 e limites do operador.
- [ ] F13.6 Monitorização, histórico, créditos atribuídos pela plataforma e erros explícitos.
- [ ] F13.7 Identidade, equipas e computadores consentidos; instalação única Windows/Linux, atualização e desinstalação seguras.
- [ ] F13.8 Validação independente de segurança e interoperabilidade, autorização dos projetos e provas Windows/Linux antes da release.

## Referências de hardware e evolução

Por decisão do proprietário em 2026-12-08, a máquina Ryzen 7 5800X/RTX 3070 é a configuração inicial de desenvolvimento. O portátil anterior mantém-se como referência adicional, não substituída nem validada por esta decisão. O inventário deve refletir novas observações após alterações de RAM ou outros recursos, sem constantes dependentes destas máquinas. Os valores observados não são reservas, quotas ou capacidade de cálculo comprovada. A futura gestão adaptativa da F09.2 continua subordinada aos requisitos originais, aprovação e revisão aplicável; não é autorizada nesta preparação. A evidência de diagnóstico inicial está na issue #9.

### Seleção adaptativa independente da máquina (F09.2)

Requisito do proprietário: a configuração de execução deve adaptar-se automaticamente ao hardware e SO de cada participante ou operador, não aos dois equipamentos de referência. Na fase autorizada, comparar apenas combinações de motor/backend/dispositivo previamente validadas para a tarefa, com equivalência numérica dentro das tolerâncias aprovadas. A presença de um dispositivo ou a memória total não comprovam que um backend é utilizável.

- Objetivo condicionado ao perfil: melhor desempenho útil medido, respeitando limites de memória, disco, responsividade, energia e temperatura quando disponíveis; no perfil económico, privilegiar eficiência. Desempenho máximo continua opt-in.
- Considerar CPU, GPU individual e combinações/multi-GPU apenas quando o motor, SO e dispositivos suportarem essa configuração com evidência. Não somar VRAM como se fosse memória partilhada nem privilegiar marcas.
- Reavaliar perante alterações de hardware, drivers, recursos disponíveis ou perfil; nenhuma configuração histórica constitui autorização de admissão. Aplicar alternativa já validada se elegível; caso contrário, indicar indisponibilidade, sem presumir recursos desconhecidos.
- Explicar a escolha e as limitações ao operador, preservar rastreabilidade e equivalência dos resultados. Validar com configurações distintas, mudanças de recursos e indisponibilidades, sem depender de serviços pagos.

Estes requisitos clarificam a futura aceitação F09.2; não concedem autorização de execução, admissão, seleção de backend ou gestão de cargas à vertente A. A F09.1/F09.2 mantêm-se abertas, sujeitas aos gates originais.

## Caminho crítico de aceitação
F00 → F01 → F02 → F03/F04/F05/F06 (independentes quando os contratos estiverem estáveis) → F07 → F08 → F09 → F10 → decisão F11/F13 → F12. F13 é condicional e não constitui requisito da primeira release local; respeitar F01/F02/F09/F10 e os requisitos de F11 quando aplicáveis. F11 é opcional para a primeira release local; se abandonada, documentar revisão formal do âmbito sem contar critérios como concluídos. MVP científico: F00–F07, condicionado à reprodução de um resultado e à aceitação dos gates. Sem promessa de descobertas terapêuticas.

## Ordem de desenvolvimento — duas vertentes

Replaneamento solicitado pelo proprietário em 2026-12-08, por indisponibilidade de revisor humano qualificado. O caminho acima continua a reger a aceitação e integração científicas. A ordem de preparação técnica deixa de exigir que toda a F01 esteja encerrada para trabalhar em componentes próprios autónomos sem função de execução. AGENTS.md e VALIDATION.md mantêm precedência; esta secção não concede autorizações, não altera a revisão independente aplicável e não aprova a arquitetura final.

### Vertente A — preparação de software próprio

Até três frentes independentes, com reservas por issue/branch. Cada entrega deve ser utilizável como software isolado de metadados ou diagnóstico, testável com fixtures sem significado biológico e sem capacidade de iniciar tarefas externas. Priorizar funcionalidade observável e critérios, não a quantidade de PRs. Não implementar mecanismos de execução, admissão, autorização, isolamento ou distribuição ao abrigo desta preparação.

| Ordem | Frente e critério de referência | Entrega técnica preparatória | Evidência e fronteira |
|---|---|---|---|
| 1 | [#11](https://github.com/croquete1/BioLab-Workbench/issues/11) — F02.1 | Consolidar metadados locais e contratos puramente declarativos; validar formato e estados desconhecidos | Testes Windows/Linux com fixtures, erros explícitos; sem executor, ligação a adaptadores ou aceitação do contrato científico |
| 2 | [#9](https://github.com/croquete1/BioLab-Workbench/issues/9) — F02.1/F09.1 | Consumidor local de inventário de leitura, com apresentação coerente de estados e unidades | Fixtures e diagnóstico existente; sem cargas novas, seleção de backend, reservas, quotas ou afirmações de capacidade física |
| 3 | F06.3 | Protótipo local de painel de metadados sintéticos, quando os contratos de apresentação estiverem estáveis | Testes de estados, acessibilidade e Windows/Linux; dados fictícios assinalados; sem motores, modelos, resultados científicos ou recursos externos |

As frentes 1 e 2 podem ser preparadas em paralelo se os caminhos forem disjuntos; a terceira depende apenas das interfaces de apresentação preparadas e de reserva própria. Propostas de trabalho com impacto de segurança, autorização, isolamento ou execução não entram nesta vertente. Nenhuma subtarefa preparatória equivale automaticamente a um critério concluído. F02.1, F09.1 e F06.3 continuam abertos até todas as provas originais e gates aplicáveis estarem satisfeitos.

### Entregas funcionais consolidadas — prioridade imediata

A partir de 2026-12-08, interromper a sequência de microcorreções de apresentação. Cada lote deve alcançar um resultado utilizável com provas integradas. Manutenção só bloqueia uma entrega quando existe regressão material, quebra de contrato, segurança ou perda de dados/evidência. Agrupar os restantes findings e não ocupar frentes artificialmente. Não substituir o caminho crítico por trabalho cosmético.

| Entrega | Resultado técnico | Aceitação residual |
|---|---|---|
| A1 — [#55](https://github.com/croquete1/BioLab-Workbench/issues/55) | Demonstração offline portátil com HTML, instruções, licença e hashes | ZIP reproduzível, extração, testes reais Windows/Linux e CI pós-merge; não equivale a uma release ou prova científica |
| A2 — #11/#9 | Consolidar o contrato descritivo de metadados e inventário num fluxo local coerente, sem execução | Contratos de dados e fixtures partilhadas, saídas verificáveis; contrato executável, recursos efetivos e gates científicos continuam bloqueados |
| A3 — #7 | Dossier de evidência e decisões F01 assistidas, encerradas em 27/12/2026 | A aceitação da F01 não autoriza integração, execução científica, redistribuição ou novos direitos; manter as limitações e os gates das fases seguintes |

A1–A3 são entregas preparatórias, não novos critérios. As próximas frentes só abrem após reserva e matriz de aceitação; respeitar dependências e o máximo de três frentes independentes. F02.1/F06.3/F09.3/F12.2 continuam abertas. Se não existir funcionalidade autónoma útil elegível, reportar o bloqueio em vez de acumular PRs.

### Vertente B — aceitação e validação científica

Manter o dossier [#7](https://github.com/croquete1/BioLab-Workbench/issues/7) como ponto único de decisão F01.1–F01.3. As decisões documentais F01.1/F01.3 seguem o regime assistido registado em AGENTS.md: revisão técnica identificada como não independente e aprovação explícita do proprietário por item e SHA. Isto não equivale a licença nem a autorização de execução. Para F01.2, a revisão humana qualificada do harness sintético no SHA 7306c5be5cf4f3a7dc98f03c805fe6c80311b127 foi registada; a prova continua sintética. Os smoke tests mínimos aprovados para RDKit, OpenMM e Mol* passaram nos dois sistemas e a F01 encerrou em 27/12/2026. Para novos smoke tests upstream continua a exigir-se aprovação humana separada do âmbito, comandos e recursos por sistema operativo, além de direitos e inputs elegíveis. Desde 2026-12-26, essa aprovação pode seguir o regime de smoke tests F01.2 assistidos de AGENTS.md (revisão técnica por agente e aprovação do proprietário por candidato, versão, SO e SHA), limitado a CPU, sem rede na execução e entradas sintéticas; não é revisão independente. Não instalar, executar ou distribuir recursos não autorizados. F02.3, F08.2 e F11 conservam os respetivos gates de revisão independente, autorização e isolamento.

### Medição de progresso

Manter o denominador de 47 critérios e 14 fases. Reportar separadamente entregas preparatórias, evidência residual e critérios integralmente encerrados; não somar percentagens de subtarefas à checklist. A aceitação da F01 elevou o total para 6/47. A [F02](STATUS.md) é a prioridade atual. Manter as entregas úteis da vertente A sem reclassificar critérios nem baixar os requisitos. Prosseguir a vertente B com a evidência já produzida, mantendo separados aprovação documental, autorização de execução e validação científica.

## Âmbito e dependências do BioLab Compute Hub

Decisão do proprietário de 2026-12-08, registada na [issue #73](https://github.com/croquete1/BioLab-Workbench/issues/73): uma única instalação e interface BioLab para investigação própria e contribuição voluntária para projetos científicos externos aprovados, sem instalação manual adicional de clientes. Preferir componentes oficiais geridos pelo BioLab, quando licenciados e autorizados; não reimplementar protocolos por defeito. O operador mantém controlo e consentimento explícito.

Referências iniciais: [BOINC — desenvolvimento](https://boinc.berkeley.edu/develop.php), [gestores alternativos](https://boinc.berkeley.edu/addons.php), [controlo local](https://boinc.berkeley.edu/gui_rpc.php), [Folding@home — guia](https://www.foldingathome.org/guides) e [regras](https://www.foldingathome.org/faq/rules). BOINC documenta interfaces RPC e licença LGPL; Folding@home documenta a separação de backend e interface, e recomenda obter binários diretamente de fontes oficiais. Rosetta@home e World Community Grid são candidatos a avaliar via BOINC, sem presumir disponibilidade, direitos ou aprovação. Esta consulta não constitui auditoria integral ou decisão de integração.

Dependências: F01/F02/F09/F10 e revisão independente aplicável à execução externa/distribuída, incluindo requisitos de F11 quando aplicáveis. Nenhum download, instalação, contacto com servidores de trabalho, execução, alteração de política ou autorização decorre desta proposta. Na ausência de aprovação, manter indisponível. Não antecipar a execução em relação ao caminho crítico.

A F13 acrescenta oito critérios abertos; não altera a aceitação de F00–F12 nem autoriza execução. Se a integração externa não for viável, documentar revisão formal do âmbito sem contar critérios como concluídos.
