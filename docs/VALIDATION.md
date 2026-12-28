# Protocolo de validação

1. Definir o benchmark permitido, pergunta, referência, métrica, tolerância e critérios de falha antes de executar. Começar com exemplos públicos benignos e não sensíveis; revisão de âmbito antes de cálculos.
2. Registar origem e licença dos dados; congelar versão e hashes. Evitar fuga treino/teste e seleção retrospetiva de resultados.
3. Executar em ambiente isolado, com limites e sem depender de serviços pagos; capturar versão do motor, ambiente, parâmetros e artefactos.
4. Comparar com baseline/referência, repetir independentemente e reportar desvios, incerteza e falhas. Não alterar tolerâncias para obter aprovação.
5. Verificar se fontes sustentam afirmações, se a visualização deriva dos dados reais e se as conclusões excedem o âmbito do modelo. Revisão humana obrigatória antes de divulgação científica.
6. Guardar metadados e evidências necessárias, eliminar temporários da própria operação e respeitar políticas de retenção e quotas.

## Separação entre software e ciência
O regime individual temporário de AGENTS.md permite apenas revisão técnica de alterações elegíveis de software/documentação. Não altera este protocolo, a aprovação humana, a revisão independente científica, os limites de execução, os direitos de dados ou as condições de divulgação.

## Critérios de abandono/reorientação
Não avançar para uma plataforma geral ou rede distribuída se o MVP não demonstrar reprodução confiável, vantagem de usabilidade/reprodutibilidade em relação a ferramentas existentes e interesse de pelo menos um investigador externo. Considerar contribuir diretamente para upstream.

## Evidência de aceitação
Cada critério encerrado inclui referência ao commit/PR, comando, resultado, ambiente, limitações e revisão. Resultados sintéticos só provam comportamento de software; não validam ciência. CI verde não substitui revisão científica.

### Verificação da checklist
Para marcar um critério, acrescentar exatamente uma referência `Evidência: https://github.com/croquete1/BioLab-Workbench/commit/<SHA completo>` na linha correspondente. O commit deve já existir na main. Não é permitido acrescentar um segundo marcador de evidência, mesmo malformado. A checklist usa Markdown restrito: não admite blocos delimitados por três ou mais acentos graves ou tils, nem comentários HTML, para evitar contabilizar critérios ou referências ocultos. O validador não é um renderizador Markdown completo. O validador ignora referências Git de substituição (`refs/replace`) e grafts, isola as variáveis de ambiente `GIT_*` herdadas e exige a raiz de um checkout para impedir o redirecionamento acidental para outro repositório ou para um repositório pai. Não constitui uma fronteira de segurança contra um checkout local adulterado; a configuração e os objetos locais devem ser de confiança. O validador verifica tipo de objeto e ancestralidade face à referência local sincronizada `refs/remotes/origin/main`; atualizar essa referência antes do comando local. O CI usa histórico completo. Esta verificação não comprova que o commit contém evidência suficiente, nem substitui revisão humana, CI pós-merge ou proteção da branch.

Manutenção do validador da checklist (#19): apenas as linhas de tarefa canónicas são contabilizadas; variantes com outros marcadores de lista, indentação, lista numerada ou citação são rejeitadas, evitando divergência entre apresentação e contagem. Confirmar a estrutura integral e a sintaxe de todas as referências antes das consultas de evidência Git. Mantêm-se a verificação de ancestralidade, a revisão humana e os restantes gates. Não é um renderizador Markdown completo.

Manutenção (#29): preservar também a rejeição de critérios explicitamente identificados com checkbox malformado (por exemplo, colchetes excedentes ou separadores Unicode após o checkbox). A deteção complementa as variantes de tarefa já rejeitadas e ocorre antes das consultas de evidência. A prosa portuguesa e o formato canónico mantêm-se; não altera estados, política de aprovação ou verificação de ancestralidade.

## Supervisão nativa da fila

Validar o mesmo commit em duas cópias completas e descartáveis, cada uma com os objetos Git alcançáveis e sem remotos de rede. Usar ferramentas e dependências já presentes. A prova de empacotamento recusa clones parciais. Para a cópia offline, transportar os objetos alcançáveis com `git pack-objects --revs --stdout` e conferir com `git index-pack --stdin --strict` num repositório vazio, `git fsck --full --strict` e `git rev-parse HEAD`. A referência local de main só comprova a ancestralidade até à fotografia disponível.

Exigir Rust 1.100.1, rustfmt, Clippy, linker nativo, CPython e a resolução integral de `Cargo.lock` na cache local. Em Linux usar `python3`. Em Windows substituir `python3` por `python` e usar o diretório do intérprete CPython instalado no início do PATH do processo de teste. Uma instalação com gestor de aliases pode tentar descobrir outros intérpretes. Não instalar nada durante o ensaio. Definir `CARGO_NET_OFFLINE=true`, `RUSTUP_AUTO_INSTALL=0`, `GIT_NO_LAZY_FETCH=1`, `PYTHONUTF8=1` e `PYTHONDONTWRITEBYTECODE=1` no processo pai.

```sh
git rev-parse HEAD
rustc -Vv
cargo tree --locked --offline --target all -e normal,build
cargo fmt --all -- --check
cargo clippy --locked --offline --all-targets -- -D warnings -D clippy::incompatible_msrv
cargo build --locked --offline
cargo build --release --locked --offline
python3 -X utf8 -m scripts.run_ci_rust --toolchain 1.100.1
cargo test --locked --offline --release --test exchange_process --test queue --test queue_cli --test recovery --test workspace
python3 -W error -m unittest -v tests.test_process_tree tests.test_dependency_lock tests.test_queue_recovery
python3 -W error -m unittest tests.test_ci_runner tests.test_ci_rust tests.test_docs_links
python3 -X utf8 -m scripts.run_ci_tests metadata
python3 -X utf8 -m scripts.check_roadmap
```

Os dois módulos `run_ci_*` são validadores locais de relatórios. Estes comandos não iniciam GitHub Actions. A bateria Python alargada é `python3 -X utf8 -m scripts.run_ci_tests unit`. Exige também um Chromium compatível com a sandbox ativa. Registar uma falha se o navegador faltar. Não retirar os testes da descoberta.

| Controlo | Resultado exigido |
|---|---|
| Binário nativo | Host de rustc, SO de execução e arquitetura do executável coerentes. Executar os testes nesse SO. |
| Resolução | Conferir as três crates fixadas, respetivas arestas e checksums. Em Linux, a dependência exclusiva de Windows só participa na resolução para todos os alvos. |
| Cobertura total com a fila simples e transitória | Aos mínimos da linha «Cobertura» somam-se 25 identidades obrigatórias da [fila simples](F02.md#rever-uma-fila-simples) e 15 da [publicação transitória](QUEUE.md#publicação-da-fila-transitória). Exigir **552 sucessos em Linux e 549 em Windows** nos mesmos 15 alvos. Substituir cada um dos 40 nomes isoladamente, sem alterar a contagem, e exigir recusa nos dois sistemas. |
| Reabertura após revisão | Em duas observações simultâneas, recuperar e iniciar uma nova tentativa com a primeira. A segunda não pode interrompê-la. Recusar cópia com os mesmos bytes, chave alterada com as mesmas contagens, alteração apenas da alternativa invisível ou da presença de entradas e mistura de perfis. Demonstrar os dois lados da substituição e manter a exigência de confirmação exterior para a retoma. |
| Leitura antes da reabertura | Conferir as mesmas tarefas e contadores na cópia e na observação local após perda do dono de ambos os lados da substituição. Recusar lotes mistos, incompletos ou excessivos. Exigir `change: null` após estabilização, omissão de chaves e uma única resposta para 10 000 tarefas. Não repetir a operação, inclusive se falhar uma retoma ou desistência. |
| Coerência da publicação transitória | Recusar identidades incompatíveis em qualquer imagem e contadores impossíveis na v2. Em caso de divergência, a inspeção e a abertura preservam a fila, o registo e a pasta. Repetir a prova com uma entrada tardia depois de adquirir a pasta e com substituição da pasta de entrega no perfil partilhado. Aceitar um cancelamento sem tentativa, a retoma em espera e números de ficheiro iguais em volumes diferentes. |
| Continuidade da fila simples | Exigir um único vencedor entre oito criadores. Recusar criação sobre um marcador órfão, mudança de fila, de marcador ou de temporário e presença de um registo transitório. Sem gravação na pré-visualização, confrontar a última de 10 000 tarefas após a reabertura. Distinguir a divergência anterior à primeira remoção, a falha de gravação depois de duas remoções e a incerteza após substituição. |
| Produtores de metadados | Exigir 35 testes de integração. Numa cópia sem binários em `target/debug`, usar um `CARGO_TARGET_DIR` local e exclusivo, incluindo espaços. Conferir os cinco executáveis indicados pelo Cargo. Recusar saída truncada, alvo em falta ou repetido, outro projeto, caminho divergente ou compilação falhada, mesmo se existir uma versão anterior. Verificar os dois lados da publicação e o exemplo de reabertura sem resíduos. |
| Catálogo local | Validar uma única leitura por catálogo, lote ou conjunto de tentativas. Confrontar a comparação com a mesma observação guardada. Recusar dados incoerentes antes de consultar o sistema. Exigir fim de entrada confirmado, incluindo um pipe não bloqueante com o escritor ainda aberto em Linux. |
| Cobertura | 15 alvos, pelo menos 512 aprovações Rust em Linux e 509 em Windows, oito omissões com nomes e motivos fixados. Recusar omissão, substituição de nomes ou filtragem. |
| Cobertura Python | Na bateria unitária exigir [987 testes por nome](../scripts/ci_python_baseline.py) em 89 módulos. Substituir isoladamente os 61 casos anteriores, os dez casos adicionais da F02, as seis provas da #600 e as três de transporte do filho da #597 acrescentados à referência, conservando a contagem por módulo. Repetir com as cinco provas da seleção de produtores e as duas novas integrações de metadados. O verificador deve recusar a bateria antes de iniciar qualquer teste. Manter a descoberta integral, incluindo casos posteriores à referência. |
| Diagnóstico da fila v2 | Interromper antes e depois da substituição e confirmar que a leitura não altera a publicação. Recusar troca da fila, registo ou diretório durante a inspeção, referência antiga na comparação, alteração da última tarefa e identidade incompatível com a reabertura. Exercitar 10 000 tarefas em páginas e preservar entradas desconhecidas. |
| Prazo da testemunha | Em `late_exit_confirmation_cannot_requeue_an_interrupted_attempt` deixar sair o filho com sucesso, aguardar o limite e só depois pedir a confirmação. Exigir recusa da retoma e conservação da fila e do registo. Em `test_echo_probe` forçar a perda da observação de um processo real e exigir recolha sem sucesso, incluindo remoção do perfil temporário em Windows. |
| [Capacidade física do eco](QUEUE.md#reservas-físicas-do-eco-confinado) | `test_echo_storage`. Confirmar atribuição nativa, recusa de crescimento, entrega única, libertação em erro e após terminação forçada das 32 reservas. Repetir com uma única extensão de 2 MiB. Exigir recusa do byte em excesso, reler todas as vistas com padrões distintos e recusar alteração tardia. Em `tmpfs` de 2 MiB medir também o regresso à capacidade inicial. Distinguir a medição adicional da bateria comum. |
| [Eco com uma fila](QUEUE.md#eco-com-uma-única-fila) | Conferir o descritor compilado e rejeitar mudança conjunta do catálogo e do artefacto. Perder o dono antes e depois do supervisor, mantendo o trabalhador vivo durante a primeira reabertura num dos casos. Recusar controlo em falta, tardio ou com bytes extra, emissão repetida, saída sem confirmação, resposta de outra tentativa e reabertura por outra API. Confirmar que 32 reservas são libertadas. Em Windows, medir enquanto abertas 2 097 152, 2 031 616 e 2 097 152 bytes atribuídos nas três etapas. Em ambos os sistemas, encurtar outra reserva ou alterar apenas a cauda e exigir recusa. Em Windows, retirar o medidor, alterar uma identidade ou perder a observação depois da escrita. Recusar qualquer confirmação e reabrir sem repetir. |
| [Entrega sob controlo da fila](QUEUE.md#entrega-vinculada-ao-supervisor) | Confirmar eco e cancelamento após o prefixo confinado. Recusar resposta de outra pasta, canais trocados entre duas filas com o mesmo ID, decisão invertida, truncada, excessiva ou ausente e árvore não confirmada. Exigir ausência de resposta e libertação da extensão do supervisor quando o prazo expira. |
| [Volume partilhado](QUEUE.md#fila-e-supervisor-no-mesmo-volume) | Em `contracts::disposable::shared::` confirmar a reserva de 31 extensões da fila e uma do supervisor. Recusar a 32.ª pela fila, outro supervisor, uma testemunha de outra pasta, prova de saída prematura, troca de identidade e abertura por contrato mais permissivo. Em Windows somar as atribuições sem repetir índices. No ensaio suplementar Linux exigir `ENOSPC` nas duas ordens de perda. Medir a libertação de cada escritor em separado. |
| [Perda das guardas do eco](QUEUE.md#retoma-do-eco-depois-de-perder-a-fila-aberta) | Em `contracts::disposable::` tentar retomar com uma indicação de árvore vazia enquanto o trabalhador permanece vivo. Recusar associação tardia, troca de canal, outra fila, revisão antiga e repetição. Recusar o lote inteiro com uma testemunha falhada. Perder também a testemunha e confirmar que só a desistência resolve a interrupção. |
| Preparação do eco | Recusar prazo esgotado durante leitura, verificação do descritor ou preparação do trabalhador. Confirmar que não se envia o pedido sem prova externa. Em Windows conferir políticas e decisões sobre o descritor de um ficheiro próprio. Em Linux exigir o filtro adicional e recusar capacidades, filiação errada, dados em falta ou duplicados. |
| Eco confinado | [Condições do ensaio](F02.md#exercitar-os-limites-do-processo). Verificar o descritor antes do arranque e o pedido antes de aceitar o eco. Exigir igualdade binária em vazio e no máximo. Recusar prova incompleta, confirmar a terminação após perda do supervisor e, no Windows, a remoção do perfil. Testes obrigatórios em `test_echo_probe` e `contracts::limits`. |
| [Publicação transitória](QUEUE.md#publicação-da-fila-transitória) | Terminar o dono nos dois lados da substituição. Recusar reposição isolada da fila, registo ausente, substituído durante a operação, partilhado ou divergente. Verificar os dois estados de intenção, o limite de tentativas, a reabertura obrigatória após falha e a leitura sem chaves nem alteração de estado. |
| Escritas transitórias | Terminar o dono sem destrutores em três pontos. Confirmar que os objetos desaparecem, as outras tarefas conservam o estado e as interrupções exigem decisão explícita. Recusar trocas da raiz, documentos não canónicos, revisão antiga, duplicação, mistura de filas e observação incompleta. Reabrir depois de falha de sincronização. Prova complementar de [volume cheio](F02.md#esgotar-um-volume-descartável) em Linux, fora da contagem Rust. |
| Continuidade do armazenamento | Criar e abrir diretamente dentro da raiz e numa subpasta. Exigir recusa sem criar o bloqueio ou alterar a cópia. Retirar separadamente cada metade do par, trocar pasta ou bloqueio e criar uma ligação física durante a sincronização. Na escrita de uma saída, alterar a última de 10 000 tarefas antes do bloco seguinte. Exigir a preservação do prefixo. Em Unix, alterar também o marcador mantendo o tamanho. |
| Decisão do operador | Pré-visualizar e desistir sem alterar o documento. Recusar leitura redirecionada, seleção repetida, ID ou tentativa antiga, fila ocupada, troca de bloqueio e mudança da raiz ou de um marcador alheio. Simular falhas de comunicação antes e depois da gravação. Exigir a comparação integral do cancelamento de 10 000 tentativas e recusar a omissão da última. |
| [Associações depois da perda](QUEUE-RECOVERY.md#perda-de-todas-as-guardas-de-áreas-com-nome) | Em `check-recovery-hold` comparar duas capturas e a fila após morte do dono. Recusar mudança de referência, cancelamento alheio, libertação, nomes inesperados, cópia da fila ou perda do marcador. Com a revisão em curso trocar nomes e identidades mantendo os totais. Conservar a fila e ambas as saídas. Exercitar `--practice-hold` incluindo as duas desistências. Em Linux a bateria de metadados usa um pseudoterminal apenas nas demonstrações sintéticas. |
| Terminal interativo | Exercitar os dois passos de `cargo run --locked --offline --example recovery_review -- --practice`. Com uma fila sintética do próprio teste, abandonar o primeiro pedido, voltar a rever, registar a interrupção e cancelar apenas a segunda de duas tentativas. Conferir ambas as saídas e os documentos completos entre passos. A prova de terminal é complementar aos testes de API e de redirecionamento. |
| Fila com áreas | Conferir em conjunto o estado e cada associação após saída sem destrutores, cancelamento e libertação antes da publicação. Trocar associações, substituir o ficheiro por cópia idêntica, editar os bytes, criar ligações e alterar o último registo de 10 000. Exigir a preservação das saídas perante perda de custódia. |
| Eco com limites | Exigir a condição inicial do [processo limitado](QUEUE.md#limites-nativos-do-processo-de-eco), a recusa de memória e processo adicional e a recolha observada. Confirmar dois trabalhadores simultâneos, saída em excesso, erro depois de eco válido, prazo com pipe cheio, perda da observação e recusa de fontes divergentes. A aprovação deste teste não valida isolamento do produto. |
| Contrato por tentativa | Em `tests/exchange_process/contracts.rs` exigir correspondência entre versão, chave, conteúdo, política de saída e guarda. Cobrir 32 tarefas, eco máximo e vazio, saída nativa de erro, paragem confirmada, leitura truncada, troca de abertura e repetição de um eco anterior. Injetar uma falha de confirmação depois de cada substituição da fila. A demonstração isolada usa estados simulados. |
| Contrato e inventário | Confrontar descritores CPU e CUDA com nome, versão e digest iguais. Recusar mudança de requisito ou artefacto, agregado sem pares, ecos divergentes, IDs repetidos, falha tardia e excessos. Confirmar dois ecos e uma recusa na demonstração e equivalência das projeções do processo nos dois sistemas. |
| Conferência por tentativa | Repetir um lote com a fotografia trocada durante a leitura, a tentativa anterior e o último intervalo de IDs incompleto. Verificar os bytes dos pedidos recusados com as guardas originais. Nenhuma divergência pode produzir o primeiro par isolado. |
| Diagnóstico da fila | Validar as 20 000 diferenças de duas listas disjuntas através da contagem integral e de páginas de fronteira. Confirmar os 36 pares de estados, a recusa de alterações ao marcador e o HTML da demonstração com a política de conteúdo e limpeza dos temporários. A suite de metadados exige pelo menos 33 integrações. |
| Retoma em lote | Manter os dois ficheiros quando o último processo continua ativo, uma observação é inconclusiva ou um inventário é recusado. Inverter a ordem das confirmações e exigir FIFO. Distinguir a falha de publicação antes da substituição e a falha de durabilidade posterior. |
| Seleção de guardas | Distinguir guarda em falta, escrita incompleta, tentativa esgotada, remoção anterior e inventário recusado. Com os mesmos números em duas filas, recusar a observação da outra fila e a de um pedido abandonado. Reabrir a fila, cancelar uma tentativa ou alterar uma tarefa alheia durante a espera. A primeira remoção fica bloqueada. |
| Reconciliação mista | Observar duas árvores sintéticas depois da perda do supervisor e do observador. Inverter as respostas. Exigir uma só publicação com uma retoma e uma retirada terminal. Perder uma confirmação e preservar ambas. Terminar também o dono Rust durante a escrita e conferir os bytes das áreas, mesmo quando a testemunha confirma a saída dos processos conhecidos. |
| Histórico | Conferir 10 000 tentativas e todas as páginas, cada truncatura da série de teste, um campo intermédio alterado, as identidades de diretório, bloqueio e documento, 32 passos e a recusa do 33.º. Rejeitar entradas superiores a 32 MiB antes de produzir uma resposta. Comparar a saída sintética dos dois sistemas e confirmar a ausência de campos privados nos relatórios. |
| Comparação de históricos | Exigir a validação de cada série antes de comparar os extremos. Distinguir as sete classificações, trocar só o bloqueio, preservar uma tarefa a correr, recusar alterações alheias no último de 10 000 registos e conferir 20 000 diferenças em HTML e páginas de 128 em JSON. Confrontar a saída do exemplo com a CLI e conferir o regresso ao resumo por teclado. |
| Matriz de dois registos | Com tentativa positiva fixa, enumerar as nove combinações válidas de estado e associação de cada tarefa. Cruzar as 81 filas de origem com as 81 de destino para o mesmo documento e para uma substituição. Exigir concordância nas 13 122 classificações e nos IDs das alterações com uma tabela separada. |
| Inspeção da fila e das áreas | Bloquear a primeira e depois a segunda remoção no SO. Com a fila intacta, exigir respetivamente zero e uma pasta não localizada. Noutra prova, perder uma confirmação e cancelar uma tarefa diferente. Exigir a apresentação das duas ocorrências e a recusa da verificação estrita. Distinguir um nome antigo sem associação de um nome atribuído a outra tentativa. Conferir os 20 000 registos de duas filas disjuntas com os mesmos nomes. |
| Publicação do histórico | Desistir, substituir o ficheiro de entrada por uma cópia, trocar o destino durante a revisão, recusar leitura pelo SO e provocar colisão depois da gravação da fila. A publicação tardia não substitui o ficheiro concorrente. Recriar a captura sem voltar a aplicar a decisão. Testar falhas de escrita e de sincronização da resposta ao operador. |
| Supervisão | Repetir dez vezes `python3 -W error -m unittest -v tests.test_process_tree`. Em cada ronda, verificar perda de líder e de supervisor, duas árvores vivas, prazo sem pedido de paragem, falha de captura, perda de observação, testemunha sobrevivente, confirmação inconclusiva e identidades inválidas. |
| Limpeza | Exigir a observação nativa descrita no [núcleo](QUEUE.md#supervisão-e-retoma-observada). Complementar com contagem de tarefas do cgroup dedicado antes e depois em Linux ou enumeração restrita aos processos Python da pasta da prova em Windows. Em caso de dúvida, registar falha e preservar o diagnóstico. |
| Recuperação | A reabertura com árvore viva mantém a tentativa 1 interrompida. Só depois de confirmar a limpeza se pode testar a retoma explícita. Rejeitar uma observação antiga, de outra abertura, incompleta ou concorrente com cancelamento. Verificar os bytes antes e depois de falhas de persistência. |
| Temporários sob guarda | Bloquear a reabertura com a árvore viva e verificar a preservação da área. No percurso positivo confirmar primeiro a saída e a remoção. Só o arranque seguinte deve incrementar a tentativa. Recusar troca da tarefa ou da pasta, substituição do marcador, ligações, saídas tardias e novo inventário após remoção parcial. |
| Perda da guarda | Terminar o dono depois de escrever a saída parcial. Recolher os dois processos da fixture, confirmar a passagem a interrompida e cancelar explicitamente. A tarefa seguinte na mesma raiz usa outra pasta. A sua limpeza deixa o marcador e a saída antiga intactos. Verificar a remoção final pelo dono exterior do teste. |
| Guarda conservada | O observador exterior mantém a guarda sem entregar o caminho das saídas ao produtor. Exigir ausência da área original e uma nova observação da árvore se a abertura se perder depois da remoção. Recusar raiz trocada, nome reaparecido e confirmação antiga. |
| Escrita por blocos | Verificar excesso antes de criar a pasta, prefixos comuns, limite de 65 536 bytes por bloco e dimensão exata. Interromper antes da sincronização e entre dois blocos, cancelar uma de duas tarefas simultâneas e simular falha de durabilidade da fila. Uma saída parcial nunca confere retoma. |
| Limpeza antes da entrega | Introduzir marcador preexistente, ligação física, diretório, conteúdo estranho, cópia, ficheiro adicional e falha de escrita ou pânico. Deixar intacta qualquer entrada inesperada. Limpar apenas a área própria quando se confirma o prefixo do marcador original como única entrada. Exercitar com `cargo test --locked --offline --lib workspace::`. |

Para repetir apenas os casos de escrita executar `cargo test --locked --offline --test recovery stream::` e `cargo test --locked --offline --lib workspace::writing::`. Para a recuperação com processos reais executar `cargo test --locked --offline --test exchange_process`. Os filtros de desenvolvimento não contam como aprovação dos 15 alvos.

A versão mínima 1.89.0 e a intermédia 1.90.0 mantêm as provas próprias de compatibilidade. A validação local de 1.100.1 não as substitui. Nenhum ensaio autoriza a criação de tarefas externas nem comprova a segurança de um executor de produção.

### Diagnóstico de recuperação

O [percurso com áreas registadas](QUEUE-RECOVERY.md) é opcional. Para isolar os testes locais, usar `cargo test --locked --offline --lib --test recovery --test exchange_process --test queue_cli tracked`. O ensaio adicional de recusa de remoção pelo SO deve cobrir as duas posições em tarefas interrompidas e terminais. Confirmar todos os nomes e estados após reabrir, incluindo uma pasta já ausente quando falha a segunda remoção. Nunca contar essa ausência como prova de libertação.

Na [demonstração](../examples/recovery_review.rs), confirmar cinco linhas, incluindo uma pasta não localizada e uma sem associação. Em ecrã largo e estreito, usar Tab e Enter do resumo para cada grupo e voltar ao resumo. Conferir que a impressão inclui as cinco linhas, sem scripts, pedidos externos, erros de consola ou conteúdo truncado. As provas com processos usam apenas fixtures locais do projeto.

Na [demonstração do histórico](../examples/recovery_history.rs), verificar três passos, sete tentativas, três áreas pendentes e quatro associações retiradas. Exigir uma divergência pendente e um nome antigo presente. Em cada grupo, selecionar o filtro pelo teclado, voltar a mostrar todas as tentativas e imprimir com os filtros ativos. Verificar os limites do ecrã, pedidos de rede, erros de consola, navegação e texto impresso. Conferir separadamente os modos de arquivo e de observação local. A geração não pode deixar a fila ou a captura bruta na pasta de saída.

### Versões locais de Rust

Trabalhar sem rede. Usar `RUSTUP_AUTO_INSTALL=0` e apontar `RUSTUP_DIST_SERVER` e `RUSTUP_UPDATE_ROOT` para o URI de um diretório local vazio. Para cada versão e SO, conferir `rustup which --toolchain VERSÃO rustc` e repetir para `cargo`. Registar `NOT_RUN` se faltar algum executável. Se estiverem presentes, conferir `rustc +VERSÃO -Vv` e `cargo +VERSÃO -Vv`, incluindo o host nativo e a versão exata. Com um `CARGO_TARGET_DIR` novo e exclusivo por versão, executar `cargo +VERSÃO build --locked --offline` e `python3 -X utf8 -m scripts.run_ci_rust --toolchain VERSÃO`. Antes de aceitar a matriz integral, executar também `python3 -X utf8 -m scripts.check_ci_rust_versions 1.100.1 1.90.0 1.89.0`. Clippy verifica usos de API incompatíveis com a versão mínima declarada e não prova compilação nas versões anteriores.

Na procura local, verificar também os seletores abreviados `1.89` e `1.90` sem instalar e conferir os manifestos e os componentes nativos. Uma instalação com nome abreviado pode conter a versão exata. Confirmar sempre os executáveis efetivos por `-Vv` num destino limpo. Um manifesto, binário de outro SO ou uma compilação com outra versão não prova a célula pedida. O validador integral de versões mantém os seletores canónicos.

Para isolar os casos de [retoma em lote](QUEUE.md#retoma-em-lote-sob-custódia) durante o desenvolvimento, executar os comandos seguintes. A prova de integração usa duas fixtures de eco locais.

```sh
cargo test --locked --offline --test recovery batch::
cargo test --locked --offline --test recovery loss::
cargo test --locked --offline --test recovery -- tracked::assessment:: tracked::history:: tracked::reconcile::
cargo test --locked --offline --test queue_cli -- history::
cargo test --locked --offline --test exchange_process -- tracked::observer::
cargo test --locked --offline --bin biolab-core -- lost_receipt interactive_history
cargo test --locked --offline --lib -- archive_collision
cargo test --locked --offline --test exchange_process live_second_child_blocks_disposal_of_both_custodied_areas -- --exact
cargo test --locked --offline --lib queue::tests::custodied_batch_sync_failure_requires_reopening_without_replaying -- --exact
```

A [prova nativa de recusa](../tests/fixtures/custody_blocked.rs) integra o alvo `recovery`. Usar uma cópia descartável sem privilégios num sistema de ficheiros que aplique permissões em Linux e partilha de ficheiros em Windows. Para repetir os casos isoladamente, executar na raiz do projeto

```sh
cargo test --locked --offline --test recovery -- refusal:: --test-threads=1 --nocapture
cargo test --locked --offline --lib uncertain_start_keeps_original_guards
```

Exigir `queue_unchanged=true` nos índices 0 e 1 com recusa de acesso em Linux ou violação de partilha em Windows. A repetição comum deve continuar recusada. Na [continuação explícita](QUEUE.md#continuidade-após-uma-recusa-do-sistema), observar outra recusa a meio, o avanço do inventário apenas por remoção confirmada e a recusa de respostas de outro lote. Confirmar que todas as alterações tardias preservam os restos e que a publicação de uma seleção mista produz uma só transição. Verificar a recusa de leitura do histórico e, em Linux, de escrita no destino sem permissões. Testar também a falha de sincronização da fila após a substituição, a conservação das guardas, a impossibilidade de nova escrita e a reconciliação após reabertura.

### Quatro percursos do caderno

Usar Python e um Chrome, Chromium ou Edge local compatível com DevTools, com sandbox ativa e perfil descartável. Conservar a recusa se o navegador faltar. Em Linux a descoberta procura também `chromium-browser` e os caminhos de instalação conhecidos. A prova lê a plataforma, a versão e os argumentos comunicados pelo navegador na página inicial em branco. Exige perfil próprio, depuração em loopback e as opções locais previstas. Rejeita opções conhecidas que desativem a sandbox ou alterem o proxy. A verificação de argumentos não atesta a contenção pelo kernel nem substitui o isolamento de rede.

Na ausência dos candidatos habituais, o [último passo da descoberta Linux](../tests/browser_support.py) verifica oito destinos de sistema fixos, incluindo `/opt/chrome-linux64/chrome`. Exigir executável ELF64 da arquitetura nativa suportada, ficheiro regular sem ligações adicionais e sem bits de elevação, caminho sem ligações simbólicas, com dono root e sem escrita pelo grupo ou outros utilizadores. A leitura limitada do cabeçalho confere o objeto aberto pelo descritor. O navegador continua a correr sem privilégios. A verificação de formato e permissões não garante a proveniência do instalador, a integridade de bibliotecas nem o funcionamento da sandbox. Não se escolhem versões em caches pessoais ou caminhos indicados por variáveis de ambiente neste passo.

```sh
python3 -W error -m unittest -v tests.e2e_demo_browser.BrowserPathTests tests.test_browser_support
python3 -W error -m unittest -v tests.test_workspace_notebook.WorkspaceNotebookTests.test_browser_workflow tests.test_workspace_notebook.WorkspaceNotebookTests.test_browser_imports_actual_local_file tests.test_workspace_notebook.WorkspaceNotebookTests.test_browser_exports_actual_local_file tests.test_workspace_package.WorkspacePackageTests.test_extracted_notebook_import_edit_and_dossier
python3 -X utf8 -m scripts.run_ci_tests browser
python3 -X utf8 -m scripts.run_ci_tests keyboard
```

Uma prova portátil adicional usa duas cópias completas do mesmo commit. No produtor executar `python3 -m scripts.workspace_package build` e guardar o ZIP como bytes. No SO do navegador entregar esses bytes por stdin a `python3 -W error -m tests.portable_workspace`. Usar transporte binário sem descodificação de texto, por exemplo `subprocess.run` com `input=payload, stdout=subprocess.PIPE, check=True`. A entrada está limitada a 1 MiB e tem de coincidir byte a byte com o ZIP produzido localmente antes de extrair ou abrir HTML. Só após os quatro percursos e a limpeza é publicada a exportação real em stdout. No produtor comparar os bytes com a saída de `python3 -m scripts.workspace_notebook validate --input export.json`. Indicar os três ambientes no relatório. Esta prova não dispensa nenhum dos quatro testes nativos no outro SO.

## Reabertura da fila e leitura A2

Executar na cópia local completa do projeto com Rust e dependências já disponíveis, Python e Chromium local. Usar a [conferência de reabertura](QUEUE.md#conferência-de-reabertura) para interpretar os códigos. O teste de empacotamento recusa clones parciais. Não desativar essa recusa.

```sh
cargo fmt --all -- --check
cargo clippy --locked --offline --all-targets -- -D warnings
cargo build --locked --offline
cargo test --locked --offline --test queue --test queue_cli --bin biolab-core
python -B -m unittest discover -s tests -p "test_queue_recovery.py"
python -B -m unittest discover -s tests -p "test_a2_view.py"
python -B -m unittest tests.e2e_metadata
python -B -m unittest tests.e2e_keyboard
```

Confrontar a abertura real da fila sintética com `queue-before-v1.tsv`, `queue-before-v1.json` e `queue-reopened-v1.json`. Exigir igualdade após segunda abertura, preservação dos estados finais, fila de espera e tentativas, e deteção de mutação no último registo de uma fila cheia. Verificar os 36 pares de estados, inclusivamente tarefas canceladas e falhadas. Uma interrupção abrupta ou forçada do processo de teste deve produzir o estado previsto após reabrir. Começar uma tarefa depois dessa abertura já altera a comparação.

Para a vista A2, verificar a reprodução a partir do JSON e do ZIP, integridade da geração anterior, recusa de conteúdo alterado com manifesto recalculado e de pares de fila incompatíveis. Cobrir divergência com contagens totais iguais, falha de transporte, destino ocupado e leitura de campos não fiáveis como texto. Verificar a navegação por teclado, acesso ao diagnóstico e retorno, rótulos e dimensões das tabelas no navegador. Nenhuma prova autoriza execução nem atesta a terminação de uma árvore de processos de produção.

## Catálogo portátil e navegação local

Na raiz do projeto, executar `python -B -m unittest discover -s tests -p "test_catalog*.py"` e os [comandos da comparação portátil](METADATA.md#comparação-portátil-do-catálogo). Conferir a recusa de membros alterados com hashes recalculados, formatos misturados, alterações de autorização, pacotes acima de 1 MiB e destinos já existentes. Usar `python -B -m unittest tests.e2e_keyboard.KeyboardTests.test_catalog_reflows_and_navigates_without_losing_values` com um Chromium local. O teste cobre 320, 375, 768 e 1 280 px, preservação de valores e navegação por Tab, Shift+Tab, Enter e Espaço.

Para o caso entre sistemas, comparar uma observação Linux e uma Windows. Verificar que os tetos de grupos distintos nunca produzem uma diferença conjunta. Repetir com as mesmas entradas em ambos os sistemas e comparar os bytes do JSON, HTML e ZIP. O navegador no Windows e o gerador no Linux fornecem provas distintas. Teclas sintetizadas e árvore de acessibilidade não certificam uso com leitor de ecrã nem validação física.

## Cobertura de browser dos diagnósticos e da distribuição de VRAM

O teste existente `python -m unittest discover -s tests -p e2e_keyboard.py -v` passa a gerar também o painel de diagnóstico de uma conferência real de 32 documentos sintéticos (11 coerentes, 11 inválidos, 10 indisponíveis) e a comparação de inventários com distribuição opcional de 512 valores distintos de VRAM. O primeiro painel é gerado depois de apagar os documentos de entrada; o segundo usa duas observações fictícias com 256 registos cada. Não executa cargas de cálculo nem recolhe hardware.

As páginas HTML reais, sem alteração ou instrumentação incorporada, são abertas em Chromium/Edge preexistente. Verificar todas as células das duas tabelas por página em 375 e 1280 px, 32 posições de auditoria, 19 campos de inventário e 512 valores de distribuição; referências internas válidas, ausência de elementos com recursos externos declarados e ausência de overflow do documento. Reutilizar Tab/Shift+Tab/Enter sintetizados no pipeline do browser, foco de secções e atalho para o conteúdo. Conferir separadamente cada região deslocável (quatro ensaios), com o mesmo prazo de estabilização e sem aceitar timeout como sucesso. Os logs DIAGNOSTIC_BROWSER e DIAGNOSTIC_SCROLL registam SO, dimensão, linhas e medições. O tempo de navegação até prontidão inclui DevTools, carregamento e frames: é diagnóstico exploratório, não benchmark de desempenho do programa, sem limiar temporal novo.

Sem novas dependências ou workflows. Não prova ausência de tráfego de fundo do browser, navegação física por teclado, tecnologia assistiva, avaliação visual humana ou autenticidade do diagnóstico. F06.3 permanece aberta; CI Windows/Linux da candidata obrigatório.

### F06.3 — prova de renderização em browser (#433)

A [PR #440](https://github.com/croquete1/BioLab-Workbench/pull/440) integrou o teste de abertura do HTML gerado a partir de dados sintéticos. No commit integrado `6938ea8cfdf62cc4815c93f7c2e1bfb8449f7bcb`, o [CI pós-merge 50342580286](https://github.com/croquete1/BioLab-Workbench/actions/runs/50342580286) passou 8/8. O teste `test_audit_comparison_cli_opens_and_reflows` executou sem skips no perfil de browser em [Ubuntu](https://github.com/croquete1/BioLab-Workbench/actions/runs/50342580286/job/155298753142) e [Windows](https://github.com/croquete1/BioLab-Workbench/actions/runs/50342580286/job/155298753668), ambos com 14/14 testes do perfil. É evidência de renderização e adaptação do HTML em Chromium, não de anúncios por leitor de ecrã.

O issue [#433](https://github.com/croquete1/BioLab-Workbench/issues/433) foi fechado depois da prova de browser integrada por #440 e da respetiva documentação em #444. Isto confirma a renderização do relatório de comparação, não a fala de um leitor de ecrã; F06.3 continua aberta.

Para a prova assistiva da [#44](https://github.com/croquete1/BioLab-Workbench/issues/44), usar apenas HTML sintético; registar SHA, sistema, browser, leitor de ecrã e idioma. Confirmar e transcrever o anúncio do título e cabeçalhos, a secção de destino após ativar uma âncora por teclado e o contexto das células ao navegar na tabela. Distinguir resultados observados, falhas e passos não executados. A nova regressão em `tests/e2e_keyboard.py` consulta a árvore de acessibilidade computada do Chromium pelo CDP e verifica landmarks, regiões, cabeçalhos, estados, incerteza, proveniência e zero/desconhecido. Complementa as verificações DOM; não observa fala, não substitui leitor de ecrã e não fecha F06.3.

### F06.3 — árvore de acessibilidade computada do painel (#445)

A [PR #445](https://github.com/croquete1/BioLab-Workbench/pull/445) foi integrada no commit `80a8f75db9efdc0f81288a5777aaa3c6a2d63003`. CI pré-merge [50507877177](https://github.com/croquete1/BioLab-Workbench/actions/runs/50507877177) e pós-merge [50508334429](https://github.com/croquete1/BioLab-Workbench/actions/runs/50508334429) passaram 8/8 em cada execução. Nos jobs docs pós-merge de [Ubuntu](https://github.com/croquete1/BioLab-Workbench/actions/runs/50508334429/job/155846784337) e [Windows](https://github.com/croquete1/BioLab-Workbench/actions/runs/50508334429/job/155846784565), a nova identidade concluiu 30/30 testes `keyboard`, sem skips não autorizados. Os logs `PANEL_AX_TREE` registam cinco regiões e 319/312 nós não ignorados, respetivamente.

A evidência limita-se à árvore AX computada pelo Chromium da fixture sintética. Não verifica fala de leitor de ecrã ou revisão visual humana; a prova assistiva da #44 e os restantes gates de F06.3 continuam abertos.
