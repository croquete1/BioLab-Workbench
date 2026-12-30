# Engenharia — aprendizagem aplicada

Referência complementar de implementação e aceitação. AGENTS.md rege a autoridade e o ROADMAP.md é a única checklist de progresso. Estas regras adaptam padrões de projetos anteriores ao BioLab Workbench; não comprovam que qualquer funcionalidade esteja implementada. Sem copiar código, dados ou regras de negócio de outros projetos.

## Supervisão da fila

No CI paralelo, a validação do JSON pelo pai não prova a escrita integral do log no filho. Um `TextIOWrapper` pode devolver o total de caracteres apesar de escrita binária curta. Conferir os bytes e o flush no produtor, conservar as identidades observadas e publicar falha mesmo se os testes tiverem passado. A escrita do relatório exige contagem e flush sem repetir a operação. O pai deve conservar resultados dos outros módulos e assinalar o filho sem sucesso. Isto é integridade de evidência sintética, não uma fronteira de segurança nem autoriza execução.

### Guardar a entrada e conferir o volume

Em `a18afc6c` a entrega por outro dono guardava a entrada, mas a entrega local já a tinha retirado quando a fila conferia o processo. Conservar os três pipes na emissão e exigir [a mesma publicação até à decisão](QUEUE.md#entrega-vinculada-ao-supervisor). Um resumo inalterado não prova a igualdade do documento e do registo de controlo. Para reabrir, comparar ambos e conservar as referências locais.

Duas filas em pastas diferentes podem consumir o mesmo volume. Identificar o volume por um handle aberto e [reservar antes da primeira escrita](F02.md#orçamento-por-volume-em-windows). Na perda da testemunha, a pasta de entrega já deve estar vazia enquanto as 31 extensões da fila ainda ocupam espaço. Na perda do controlador, observar o processo da fila de fora. Uma guarda com terminação automática no observador esconderia órfãos.

### Limites e perda de processos no mesmo ensaio

Em `40e906dc` a entrega aceitava EOF depois da prontidão e uma indicação de árvore vazia do chamador. A [contraprova](../tests/exchange_process/contracts/shared/live.rs) conserva o eco completo e a saída zero e retira apenas o recibo da testemunha. Exigir recusa. Ao acrescentar um observador de teste, distinguir o pai direto do supervisor do processo que observa a testemunha. Conferir cada relação em vez de procurar todos os descendentes entre os filhos diretos.

No ensaio local de Windows, uma reserva de memória recusada também fez o pico contabilizado pelo Job exceder o teto. A [prova negativa](../tests/fixtures/echo_quota.py) usa outro Job com os mesmos limites. O mesmo pedido individual tem de caber antes e depois do compromisso concorrente e falhar durante esse compromisso. Nunca aceitar um pico acima do teto no Job de entrega. Em Linux provar separadamente a divisão dos limites de espaço de endereços e a recusa em ambos os processos.

A ocupação antes da emissão e a pasta vazia no fim não descrevem o intervalo entre os dois momentos. [Medir em simultâneo](QUEUE.md#fila-e-supervisor-no-mesmo-volume) com o prefixo já entregue. Recusar duas identidades iguais, uma entrada desconhecida, uma medição incompleta ou uma reserva diferente depois da decisão. Um cancelamento pode cortar o trabalho mesmo se faltar a medição. Nesse caso a fila não pode publicar uma conclusão sem recuperar a prova.

A revisão do protocolo revelou três pressupostos nos testes. Uma decisão recusada termina sem recibo. Uma notificação de outra pasta deve invalidar definitivamente o canal sem o fechar antes de observar o desfecho. Na prova de descritor alterado, mudar um algarismo do resumo efetivo, independentemente do seu valor inicial. Manter a exigência de saída nativa, os dois canais e o descritor fixado.

Em Windows, a perda da testemunha podia depender da leitura de EOF pelo supervisor. Atribuir-lhe um Job que o termina no fecho do último handle, com a guarda do perfil fora desse Job. No [ensaio local](../tests/fixtures/echo_witness_loss.py), a terminação pelo Job chegou a devolver zero. Um conjunto de códigos de saída sem correspondência com os processos não prova limpeza. Exigir os handles de cada processo, a contagem final e o desaparecimento do perfil. Antes da prontidão, `exit_status` da entrega tem de recusar a observação. O teste recolhe o filho diretamente e mantém a escrita aberta até esse momento.

Em Linux com Git 2.47.3, os testes de catálogo, roadmap e pacote descartável passaram em `708cfcf9` mas a [observação exterior](F02.md#verificar-os-processos-da-bateria-completa) encontrou filhos Git já terminados por recolher. A manutenção automática separava-se do pai. O problema reapareceu ao repor a configuração inicial e persistiu com `gc.auto=0`. Usar [manutenção síncrona](../tests/fixtures/local_git.py) por comando, sem alterar a configuração do utilizador. Confirmar a recolha antes de qualquer limpeza de emergência.

### Produtores efetivamente testados

Em `dc09050b`, uma compilação com `CARGO_TARGET_DIR` privado passou, mas as 33 provas de metadados procuraram o binário em `target/debug`. Compilar nesse local fez passar as mesmas 33 provas. Se existisse um executável antigo no destino fixo, a bateria podia avaliar outra compilação.

A [preparação dos produtores](../tests/metadata_build.py) usa uma única compilação offline com a versão fixada e nomes de alvo explícitos. Compara os artefactos declarados pelo Cargo com o manifesto, fontes e destinos previstos antes de invocar qualquer produtor. Conserva a compilação independente do pacote de fonte. A pasta de destino e a cache têm de ser locais, privadas e de confiança. A confirmação dos caminhos não autentica uma ferramenta ou cache alterada.

### Coerência das imagens transitórias

Em `477f9c96`, a reabertura aceitava uma segunda imagem que declarava outro volume e descartava essa diferença ao estabilizar a fila. A validação também aceitava uma tarefa v2 à espera com 1 000 tentativas. Os [testes da CLI](../tests/queue_cli/scratch.rs) e a [prova de reabertura](../src/queue/storage/checkpoint/tests.rs) reproduziram as falhas. Validar as duas imagens antes de reclamar a pasta, mesmo quando só uma coincide com a fila. Uma tarefa que nunca arrancou e continua em espera impede o início das seguintes. Uma tarefa que regressou à espera pode preceder tarefas já iniciadas.

Em `ff4373e5`, uma entrada surgida depois de adquirir a guarda da pasta ainda permitia alterar o registo antes da recusa final. A [regressão](../src/queue/scratch/tests.rs) introduz uma entrada nesse intervalo. Repetir a verificação antes de cada gravação de recuperação, preservando também a alternativa de uma publicação pendente. No perfil partilhado, conferir a identidade de `delivery` sem exigir a libertação do supervisor para observar a interrupção.

A [decisão de reabertura](../tests/recovery/scratch/review.rs) não pode depender da igualdade de relatórios anónimos. Uma chave pode mudar sem alterar totais, tentativas pendentes ou o intervalo proposto. Conservar os originais durante a decisão, libertar o bloqueio e comparar a publicação inteira quando o dono regressa. O exemplo de perda do dono usa a revisão em memória. Uma nova tentativa continua a exigir confirmação específica.

Usar a própria verificação da transição para produzir o [relatório anónimo](../src/recovery_cli/scratch.rs). A soma das tentativas pode permanecer igual numa desistência ou retoma. Conservar os IDs das tarefas alteradas e os dois contadores. Quando só resta uma imagem, não inferir a operação anterior.

### Identidades durante a decisão

Em [`8af12541`](https://github.com/croquete1/BioLab-Workbench/pull/597#issuecomment-8153757788), a remoção e a recriação de ficheiros idênticos ou pastas vazias num volume Linux podiam permitir que uma decisão antiga alterasse a fila. A renomeação para uma cópia ainda existente não reproduzia a reutilização. Testar também a remoção completa antes da reposição. Conservar as referências ao armazenamento e ao histórico sem reter o bloqueio. Quando faltar capacidade, recusar a proposta e devolver os recursos adquiridos.

No Linux os descritores `O_PATH` dos candidatos permitem conferir atributos sem ler dados. No Windows, até um descendente aberto sem acesso a dados impediu renomear a raiz. Manter a referência da raiz e voltar a comparar índices e atributos observáveis dos candidatos. A mesma revisão também tem de permitir que outro processo abra em exclusivo o documento, o histórico ou o marcador de bloqueio. Um leitor de dados aberto em Windows impedia o próprio ensaio de recusa. Obter uma referência de atributos enquanto o leitor ainda está aberto e fechar o leitor antes de apresentar a decisão. Exigir a [mudança real da raiz](../tests/recovery/tracked/changes.rs), a recusa da decisão desatualizada e a possibilidade de o dono terminar a sua área durante a revisão.

Uma comparação das fotografias finais pode omitir uma mudança na ordem de cancelamento. Para determinar se uma captura prolonga outra, validar ambas e comparar a fotografia inicial e todos os passos já conservados. Distinguir um passo novo, uma decisão diferente e a alteração da fotografia resultante. O diagnóstico e a verificação de conservação partilham a [comparação da sequência](../src/queue/history/chain.rs). Só a segunda exige também a fila e o inventário atuais.

### Quando a fila se perde após uma decisão

Em 28/12/2026, a prova de cancelamento de `4d8d728d` permitia reconfirmar a árvore mas omitia no relatório a segunda medição. O sinal de continuação também não deixava um percurso para conservar a observação de saída depois da perda da abertura. Unificar a [confirmação da árvore e da publicação](QUEUE.md#interromper-depois-de-enviar-a-continuação) conserva o mesmo prazo, a atribuição ao processo original e a distinção entre uma resposta observada e uma saída guardada. Um único processo não atesta um lote.

### Falha ao criar e ao confirmar uma fila

Em 28/12/2026, sobre `cb843fa3`, bastavam duas páginas livres no volume de teste para a criação transitória apresentar nomes finais sem conseguir completar o registo. Preparar os dois documentos antes de publicar resolveu a escrita parcial. Um segundo teste com todos os temporários ocupados mostrou que a abertura histórica ainda aceitava o marcador v2 isolado como fila vazia. A [publicação inicial](QUEUE.md#publicação-inicial-das-três-filas) reserva agora o destino com um marcador provisório até confirmar o conjunto. Não sobrescrever um destino que surja entretanto, remover o marcador ou tentar concluir uma criação alheia.

Contabilizar também o espaço dos metadados e dos originais abertos por leitores. Libertar o armazenamento de uma resposta pode não chegar para gravar a transição da fila. A [prova com 2 048 pedidos](F02.md#esgotar-um-volume-descartável) exige nova abertura e conserva os contadores sem declarar sucesso ou entregar novamente.

### Continuidade da fila simples

Em 28/12/2026, na F02.2, as provas sobre `f41e1263` reproduziram uma gravação desatualizada depois de outro dono recuperar a fila. Outra prova detetou remoções antes de o lote reconhecer que o TSV tinha mudado. O bloqueio opera sobre o objeto aberto. Uma troca de nome pode deixar dois donos com objetos diferentes. Verificar a pasta, o marcador e a imagem completa da fila antes da decisão. Conservar o objeto aberto evita a reutilização do seu identificador enquanto houver uma revisão.

Para testar a recusa antes de remover, altere o TSV depois da observação. Para testar uma falha de gravação depois das remoções, mantenha o TSV intacto e ocupe os 128 nomes temporários da gravação. Uma prova não substitui a outra. A injeção de troca do candidato usa uma abertura de teste que permite a troca também em Windows. A publicação normal mantém a partilha restrita do escritor.

Uma fila transitória que perdeu o documento ainda pode ter o registo de publicação. Preservar esse registo e recusar o uso do destino por outra modalidade. A [revisão da fila simples](QUEUE.md#criação-e-reabertura-da-fila-simples) exige os dois ficheiros originais. A ausência de um deles não constitui um pedido de criação.

### Agregados e supervisão

Na F02.2, a conservação global de tarefas esgotadas não bastava: uma capacidade de exaustão num estado de destino sem pares com a origem podia mascarar uma diminuição necessária. Confrontar as correspondências queued/interrupted e a sua união com os destinos alcançáveis na matriz, nos dois sentidos. Validar o limite contra contagens efetivas em pares sintéticos. Não inferir transições legais, identidade real nem execução a partir dos agregados.

Na F02.2, pares de filas com os mesmos totais podiam declarar todas as tentativas inalteradas, mesmo quando uma tarefa esgotada desaparecia entre as correspondências ou a cabeça FIFO passava de esgotada a não esgotada. O validador agregado confere limites inferiores e superiores de exaustão por correspondência, considera exclusivos, conflitos e estados sem contador próprio, e só exige o sentido da mudança da cabeça quando a pertença da fila de espera fica fixa. As condições necessárias devem aceitar as projeções reais: verificar casos de fronteira, contraprovas e um oráculo diferencial de contagem, sem inferir a identidade de tarefas nem autorizar recuperação.

A projeção A2 da F02.1/F02.2 conserva separadamente as referências, o descritor, as distribuições de VRAM e a comparação agregada. A mutação do resumo da fila não pode alterar em simultâneo a secção atual da comparação; a conferência deve continuar a detetar discrepâncias. A comparação de limites conserva duas fotografias, mesmo quando recebe o mesmo modelo duas vezes. Validar as opções booleanas antes de decidir se existe inventário estruturado, para que uma opção inválida não desapareça quando faltam observações. As três regressões são de metadados, sem alterar a fila ou a execução.

Na comparação de recursos da F02.1, os relatórios declarativos partilhavam o descritor, os pares e as tentativas recebidos do chamador. A alteração de um relatório podia alterar a declaração de origem e outro relatório já calculado, deixando os totais incoerentes. As projeções anterior e atual também partilhavam limites e distribuições quando recebiam a mesma observação. Conservar fotografias independentes depois da validação e testar alterações nos dois sentidos. Não altera permissões, capacidades ou formato de saída.

Ao ampliar as provas de inventário, catálogo e limites, verificar também a [referência do validador Python](../scripts/run_ci_tests.py). Substituir 61 casos da F02 por outros nomes nos mesmos módulos preservou os totais e passou no controlo anterior. Fixar os nomes após revisão e testar cada troca isoladamente. Manter a descoberta aberta a novos casos sem os tornar obrigatórios de forma automática. Após revisão técnica das dez regressões adicionais da F02, fixar os seus nomes e ajustar apenas os sete pisos de módulo correspondentes. A troca individual pelo mesmo módulo deve falhar antes da execução.

Na reabertura, uma recusa antes da escrita da fila ainda podia alterar a data da pasta em Windows. A criação e remoção de `scratch.active` já tinham ocorrido. Medir também o diretório, além do conteúdo e identidade de cada ficheiro. Separar a leitura da publicação, a aquisição da guarda da pasta e a confirmação final sob as duas guardas.

Uma atualização do trabalhador pode deixar um par de publicação coerente com uma referência que a nova compilação já não aceita. Na F02.2, verificar a [compatibilidade](QUEUE.md#diagnóstico-local-da-fila-transitória) antes de usar a reabertura que grava interrupções. Nos testes, conservar os dois lados de uma substituição interrompida e trocar também um ficheiro por uma cópia com os mesmos bytes. Comparar a última tarefa e as restantes, mesmo se as contagens coincidirem.

Em 27/12/2026, na F02.2, o filho da testemunha terminou a tempo mas a confirmação só foi apresentada depois do prazo. A [regressão](../tests/exchange_process/contracts/disposable.rs) reproduziu a retoma em Windows e Linux. Verificar o relógio monotónico também no último passo da confirmação. Separar essa decisão da limpeza obrigatória. Em Linux a testemunha mantém o canal de entrada aberto até à saída do trabalhador, como no [PR #598](https://github.com/croquete1/BioLab-Workbench/pull/598). Registar o fecho dos dois descritores antes de iniciar o supervisor. A [falha injetada](../tests/fixtures/echo_observation_failure.py) verifica a libertação em caso de falha de arranque e a recolha dos filhos adotados mesmo quando não se pode confirmar a saída normal.

Na [execução do PR #597 em Linux com Rust 1.90](https://github.com/croquete1/BioLab-Workbench/actions/runs/52125016738/job/161178442479), duas substituições sucessivas antecederam uma falha na asserção de divergência da quarta tarefa. Nesse cenário o SO pode reutilizar o inode do primeiro documento e o histórico pode recusar a identidade antes de comparar os registos. Manter o documento inicial aberto até ao fim do teste de divergência. Em separado, impor a mesma identidade com os novos bytes e exigir a recusa de armazenamento. A prioridade dos erros de produção mantém-se.

Um bloqueio libertado permite reabrir o TSV enquanto os descendentes ainda estão vivos. Conservar a identidade de cada processo por handle ou pidfd. Verificar a pertença antes de intervir e observar o fim de toda a árvore. Uma falha de consulta continua inconclusiva mesmo que uma segunda via de limpeza resulte. A retoma assíncrona deve voltar a conferir a abertura da fila, a tentativa e o estado quando grava, sem bloquear a fila enquanto espera por processos.

No ensaio local, Debian disponibilizava `python3` sem o alias `python`. O compilador, o formato e o Clippy passaram e os oito testes de intercâmbio falharam ao criar o processo. Validar o nome efetivo do intérprete por SO com as mesmas restrições de ambiente da fixture. Conservar os nomes dos testes obrigatórios nos relatórios para que a substituição de um caso não passe só porque o total coincide.

Na fila com áreas, um estado ainda válido em memória pode já não corresponder ao ficheiro ou ao bloqueio. Conferir os dois antes de comunicar uma paragem e outra vez ao gravar. Na prova em Windows, os dois extremos em Python permitiam alterar o modo do pipe. Com um extremo em Rust, essa operação falhou com acesso negado. A consulta de bytes disponíveis com `PeekNamedPipe` preserva o acesso só de leitura. Manter a prova entre linguagens e distinguir falta de dados, fim do canal e erro.

Um eco válido e a falha da tarefa podem coexistir. Conservar separadamente o estado do contrato e o da fila. A [verificação com originais](../tests/exchange_process/contracts/review.rs) altera em conjunto pedido e resposta, troca os bytes de um pedido recusado e muda o descritor sem alterar o identificador. O envelope continua coerente nesses casos. Só a comparação com a entrega original permite detetar todas as divergências.

### Observações que chegam fora de ordem

A combinação de ID e tentativa só identifica trabalho dentro da sua fila. Duas filas podem ter `1/1` em simultâneo. Também é possível abandonar um pedido e preparar outro para a mesma tentativa. Os [testes de correlação](../tests/recovery/tracked/assessment.rs) exigem que o segundo pedido recuse uma resposta do primeiro, inclusive quando chega de outra thread. Manter a correlação no processo, sem transformar um identificador gravado num comprovativo. Reter as guardas durante a espera e deixar a fila disponível. Voltar a conferir a abertura e a fotografia completa antes da primeira remoção.

A fila pode mudar mesmo que o operador nunca receba a confirmação. Testar separadamente a gravação da fila, a publicação exclusiva do histórico e a entrega do recibo. Simular o aparecimento de um destino alheio depois da substituição e recuperar a prova a partir da fotografia anterior e do documento visível. Repetir a decisão pode produzir uma segunda alteração indevida. A [conferência do histórico](QUEUE-RECOVERY.md#histórico-de-recuperação) não outorga direitos sobre os ficheiros.

Ao comparar duas capturas, conservar os estados que o operador observou. A projeção automática de uma reabertura ocultaria precisamente a transição de em curso para interrompida. Na [comparação de históricos](../src/queue/history/comparison.rs), usar as diferenças para formular uma hipótese e validar a projeção sobre o documento inteiro antes de paginar. A última tarefa pode invalidar uma explicação que parece compatível com as primeiras 128.

Uma cópia da fila pode ser válida e corresponder ao mesmo caminho, bloqueio e raiz, mas anteceder uma entrega. Confrontar as chaves já reservadas, a tentativa, o estado publicado e a presença da associação à área. Testar a reposição antes e depois da limpeza do mesmo estado terminal. Uma retoma tem dois momentos distintos. Primeiro desaparece a área e só a substituição da fila publica a decisão. A [regressão da continuidade](../tests/exchange_process/contracts/continuity.rs) cobre ambos.

A leitura de um pipe com `read(limite + 1)` pode devolver um documento completo enquanto o escritor ainda tem bytes por enviar. No [catálogo](../scripts/adapter_catalog.py), usar `read_stdin` com EOF confirmado e conferir o descritor antes da observação. O teste de integração mantém o escritor aberto em Linux e confirma que nenhum relatório é publicado.

### Temporários de uma tentativa

Se a pasta continuar sujeita a limpeza automática até à reabertura da fila, um erro de bloqueio pode apagar dados enquanto o trabalhador ainda corre. Criar a guarda antes de entregar o caminho e conservar a mesma guarda durante a interrupção. O desaparecimento prévio do caminho pode significar uma deslocação. Só confirmar a libertação depois de conferir a identidade, remover as entradas observadas e verificar a ausência final.

Uma validação seguida de remoção recursiva pode abranger ficheiros surgidos depois da validação. Testar alterações entre os dois passos, incluindo a cópia do marcador e a troca de diretório com o mesmo ficheiro. Se a remoção já começou, preservar qualquer resto e exigir reconciliação. Em particular, impedir que uma segunda tentativa de limpeza aceite um novo inventário. A ausência de escritores concorrentes continua a ser uma pré-condição.

### Continuidade da escrita

O nome de uma fila pode voltar a apontar para os mesmos bytes com outro bloqueio, ou até para os mesmos dois ficheiros numa pasta diferente. Na fila com áreas, capturar os identificadores da pasta e do bloqueio na guarda original. O documento muda com cada substituição legítima. Manter a sua identidade por abertura e voltar a comparar o conteúdo em cada entrega, mesmo quando a tarefa em memória continua em curso.

Testar também a divergência posterior ao `rename`. Uma nova ligação física ao bloqueio durante a sincronização deixa uma alteração visível cuja confirmação falhou. Exigir reconciliação antes de gravar outra vez. A [prova com 10 000 tarefas](../tests/recovery/tracked/storage.rs) altera o último registo entre entregas da primeira tarefa e exige que a escrita conserve só os bytes anteriores.

Uma falha de confirmação depois do arranque lógico pode deixar a nova fila visível. O erro tem de permitir conservar as guardas já criadas sem as entregar para novas escritas. Se o sistema recusar a remoção de uma saída, conservar o inventário original menos as entradas cuja remoção foi confirmada. O [ensaio de continuação](../tests/fixtures/custody_continuation.rs) bloqueia uma saída depois de apagar outra e repete a recusa mais tarde, na pasta ou no marcador. Qualquer divergência bloqueia a continuação. A ausência do nome não prova quem o removeu.

### Identificação após a perda das guardas

A abertura normal grava interrupções. Uma pré-visualização que a reutilizasse já teria alterado a fila quando o operador desistisse. Abrir o documento para revisão sem criar o bloqueio, libertá-lo antes de aguardar pela decisão e conferir o estado completo na abertura seguinte. Uma falha ao exibir o recibo pode surgir depois da substituição. Nesse caso indicar que a gravação já ocorreu e exigir nova leitura antes de repetir.

Uma pasta reconhecível e uma contagem correta de tarefas não detetam a troca de duas associações. Publicar o vínculo por tentativa e o estado na mesma substituição. Conferir os pares completos antes de os projetar para consumidores antigos. Se o processo morrer após remover uma pasta mas antes de publicar a libertação, a ausência observada não prova a causa. Mostrar a discrepância e conservar o registo.

Mesmo com o bloqueio cooperativo, uma cópia no mesmo nome pode substituir o ficheiro aberto. Comparar a identidade do objeto e os bytes antes de publicar e antes de iniciar uma limpeza. A identidade isolada não deteta edição no mesmo ficheiro. Os bytes isolados não detetam a substituição por uma cópia. Estas verificações não dispensam diretórios estáveis e protegidos.

Uma decisão antiga permaneceu aplicável depois de mudar o nome de uma entrada desconhecida ou de substituir uma pasta sem marcador. A contagem e o estado de erro não mudaram. Na revisão interativa guardar os nomes nativos apenas em memória e reter a identidade observável da pasta mesmo sem marcador. Depois de perder a guarda, [conferir as associações](QUEUE-RECOVERY.md#perda-de-todas-as-guardas-de-áreas-com-nome) a partir da referência anterior, incluindo as decisões e a fila completa. No código que distingue todas as variantes de `HistoryError` tratar `InvalidHold` como entrada inválida e `HoldConflict` e `UnresolvedAreas` como divergências. Nenhuma destas situações permite limpar.

### Escrita e retoma com custódia

Uma falha na abertura exclusiva de um marcador nunca dá posse do nome que causou o conflito. Conservar a identidade do ficheiro aberto desde a criação. Exercitar também uma cópia com os mesmos bytes, uma escrita curta e um pânico antes da entrega. Em caso de dúvida, preservar a entrada e impedir a retoma.

Uma quota na recolha permite descobrir o excesso tarde demais. Fixar o tamanho antes de criar a saída, contando o marcador e apenas os diretórios em falta. Voltar a conferir o dono e a tentativa entre blocos. O cancelamento pode chegar depois do último byte, antes da sincronização. Um prefixo conhecido pode ser descartado em segurança após a saída da árvore. Nunca o apresentar como entrega completa.

Separar a remoção da área e a recolocação na fila. Se a fila fechar entre estes passos, recusar a confirmação antiga. Apenas a guarda original pode associar a remoção já efetuada a uma nova observação do supervisor. Uma raiz substituída, uma entrada que reapareça ou uma falha de inspeção revogam a prova. A pasta de uma tarefa interrompida cujo dono desapareceu continua reservada para reconciliação explícita.

Uma escrita no mesmo ficheiro pode mudar os bytes sem alterar o nome, o tamanho ou a identidade. A regressão em Windows mostrou a eliminação do eco alterado. Para saídas pequenas, conservar uma referência limitada dos bytes entregues pelo escritor e verificar também o fim do ficheiro. Nunca usar o próprio destino para reconstruir essa referência após erro. Uma escrita curta que deixa o tamanho previsto mas bytes diferentes deve preservar o ficheiro.

Um ficheiro Windows de 64 KiB chegou a ocupar 128 KiB em NTFS ao crescer em blocos. A sonda de armazenamento escrevia de outra forma e não reproduzia o problema. Medir também os ficheiros reais do escritor Rust, enquanto estão abertos. Fixar o fim antes de escrever não dispensa a materialização, a verificação de posições nem a releitura da zona não usada.

O total correto não prova a quota de cada tentativa. Rejeitar uma extensão de 65 535 bytes e outra de 65 537, mesmo com a soma esperada. Exigir também a cobertura única das identidades observadas nos handles originais. Medir a reserva antes da publicação, antes da emissão e antes de publicar sucesso.

Ao dividir uma extensão em várias vistas, reler apenas a última escrita pode esconder uma sobreposição. Conferir os padrões distintos das vistas em conjunto, incluindo as caudas ainda intactas. Fechar os identificadores capazes de criar mais vistas antes da primeira entrega e verificar a libertação após morte sem destrutores.

### Limpeza de um lote

Verificar os metadados só na gravação final é tarde para proteger os ficheiros. O último membro do lote pode estar cancelado, ter um processo vivo ou conter uma entrada desconhecida. Conferir primeiro todas as observações e todos os inventários. Revalidar cada objeto no momento da remoção. Não confundir a publicação conjunta da fila com a possibilidade de desfazer uma remoção.

### Identidade da plataforma de teste

Os nomes das instalações podem omitir a versão de correção. Verificar os seletores exatos e abreviados localmente e conferir a versão efetiva e o host de cada binário. Um seletor abreviado que coincide com outra versão não satisfaz o requisito. A prova deve conservar também as células sem ferramentas e o motivo da recusa.

Registar separadamente o produtor do ZIP, o processo do navegador e o validador da exportação. Antes da navegação, conferir a plataforma e os argumentos que o processo comunica. Para Rust, observar compilador e Cargo em cada versão, com destinos de compilação separados. Um resultado portátil ou uma análise estática de compatibilidade não conta como execução nativa em falta.

## Transições e totais da fila

Duas tarefas podem trocar estados ou números de tentativa sem alterar uma única contagem agregada. Para conferir uma reabertura, comparar os registos completos e publicar apenas os desvios agregados. Validar o segundo documento até ao fim antes de classificar uma diferença. Reutilizar a regra do núcleo e confrontá-la com a persistência observada, incluindo uma interrupção real do processo de teste. Distinguir cuidadosamente o estado registado da existência de processos ou descendentes.

Para preservar exportações verificadas, usar uma vista de leitura separada e voltar a derivá-la do modelo validado. Uma alteração de apresentação não deve invalidar os pacotes canónicos anteriores.

## Relatórios responsivos e reprodução local

Uma tabela com rolagem própria pode esconder cinco das sete colunas sem alargar o documento. Medir a largura do documento, da tabela e das células. Verificar os cabeçalhos na árvore de acessibilidade, o foco após seguir cada ligação e o conteúdo com detalhes expandidos. Testar também o catálogo máximo com nomes longos. No pacote portátil, calcular tabela e JSON a partir das mesmas projeções validadas. Recalcular todos os membros ao conferir, mesmo com manifesto válido.

## Limites do grupo e dependências de plataforma

Um processo com afinidade para 22 processadores lógicos teve uma quota de 50 000 µs por período de 100 000 µs. A memória reportada pelo sistema também excedeu o limite de 96 MiB. Separar os [limites do grupo](METADATA.md#limites-visíveis-do-processo) da capacidade declarada e nunca os tratar como recursos reservados. Recolher duas observações e descartar valores instáveis. Não inferir capacidade livre quando faltam dados sobre os outros membros e grupos superiores.

O Linux mínimo permitia consultar procfs e sysfs. O carregamento antecipado de extensões necessárias apenas no Windows impedia essa leitura. Manter as importações de plataforma no ramo que as utiliza e testar as formas direta e modular num intérprete novo.

Em [A2 com limites](METADATA.md#limites-do-processo-no-relatório-a2), calcular as diferenças de quota por frações inteiras. Subtrair diretamente os microssegundos quando o período também mudou pode inverter a conclusão. No Windows, a ordem de inserção dos dois tetos de memória divergia da ordem das chaves do JSON canónico. Fixar a ordem visual pelas unidades e pelo âmbito dos limites. Testar a regeneração do HTML a partir dos bytes do ZIP, incluindo alterações com hashes recalculados.

A [matriz do catálogo](ADAPTERS.md#matriz-com-limites-do-processo) pode apresentar até 32 linhas para as mesmas observações. Validar todas as entradas antes da primeira comparação, calcular a distribuição comum uma vez e copiar os campos mutáveis na saída de cada linha. Testar a independência alterando uma linha já entregue. Confrontar as restantes com a consulta individual e as secções correspondentes do relatório A2.

Nos testes Windows, repor `os.environ` por inteiro pode eliminar valores vazios do ambiente nativo enquanto o Python ainda os mostra. Isso invalidou a configuração numerada do Git no teste que correu a seguir. Para simular o ambiente lido em Python, usar `probe_environment` com uma cópia privada. Confirmar também o comportamento de um processo novo e repetir os testes noutra ordem.

## Comparação de recursos guardados

Uma mudança na diferença entre recursos observados e pedidos pode ter origem em qualquer das duas parcelas. Mostrar as duas variações com as respetivas unidades. Conservar nas [comparações A2](METADATA.md#variações-de-requisitos-e-de-recursos-observados) a distinção entre dimensão desconhecida, distribuição conhecida sem registos e projeção ausente. As consultas de memória livre e total não identificam o mesmo dispositivo.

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
- O workflow existente agrupa execuções por workflow, evento e número da PR, cancelando execuções anteriores dessa PR quando há uma revisão nova. Cada push na main usa o seu run_id, sem cancelamento por outro push. Cancelado nunca equivale a aprovado. Antes de integrar, confirmar **8/8 jobs aprovados na mesma tentativa do SHA exato da PR**: `docs` e `rust` em Windows e Ubuntu, mais `python-recent` em ambos os sistemas nas duas versões fixadas pelo workflow. Depois, confirmar os oito jobs no push do SHA integrado na `main`. Ver [concorrência no GitHub Actions](https://docs.github.com/en/actions/how-tos/write-workflows/choose-when-workflows-run/control-workflow-concurrency).
- Desde 2026-12-20, o [ruleset ativo da main](https://github.com/croquete1/BioLab-Workbench/rules/29015986) exige os oito contextos de GitHub Actions, incluindo as quatro combinações `python-recent` ([#318](https://github.com/croquete1/BioLab-Workbench/issues/318)). A regra não substitui a revisão do SHA, da tentativa e do CI pós-merge. Um job ausente, ignorado, cancelado ou de outro SHA não conta como aprovado.
- Não usar cache de executáveis, toolchains ou diretórios target por defeito, nem eliminar provas de build/test/MSRV. Medir antes de adotar cache: incluir descarga, restauro, escrita, armazenamento e proveniência. As três toolchains, os dois SO e as provas de integração mantêm-se.
- Baseline #77, [CI 48190218984](https://github.com/croquete1/BioLab-Workbench/actions/runs/48190218984): Rust Ubuntu (147915777188) 38,880 s entre primeira e última linha do log, 21,153 s desde a primeira instalação até à verificação rustc; Rust Windows (147915776729) 56,204 s e 26,302 s, respetivamente. Diferença entre os inícios dos logs: 9m34,639s, não tempo individual de fila. O gargalo observado é a disponibilidade de runners, não a compilação. Registar nos próximos lotes tempos efetivos de fila quando disponíveis, duração e cancelamentos; não prometer reduções sem prova.

### Atualização de versões — 2026-12-15

- CI de referência: [#158 / 49510566757](https://github.com/croquete1/BioLab-Workbench/actions/runs/49510566757), 8/8 PASS. Os logs mostram Python 3.14.10 e 3.15.2 nos dois SO; Python 3.13.18 em Linux e 3.13.17 em Windows. A seleção de uma série não garante a revisão de manutenção mais recente.
- Fixar as revisões atuais 3.14.11 e 3.15.3 ([anúncio oficial](https://blog.python.org/2026/12/python-3153-31411/)); manter a cobertura 3.13 com 3.13.18 Linux/3.13.17 Windows. O [manifesto oficial de binários](https://github.com/actions/python-versions/blob/main/versions-manifest.json) confirma disponibilidade de 3.14.11/3.15.3 x64 nos dois SO, mas não de 3.13.18 Windows. A integração real Rust/Python é repetida também em 3.15.3 no job obrigatório existente. Não retirar as provas em 3.13, nem alterar os nomes dos checks já protegidos.
- Rust 1.100.1, checkout 7.0.1 e setup-python 7.1.0 continuam atuais; preservar pins; a #156, aprovada pelo proprietário, eleva o mínimo Rust para 1.89.0 para usar bloqueios nativos, com 1.90.0 intermédio e 1.100.1 atual, mantendo os três conjuntos de build/testes nos dois SO. A única crate direta, [winapi-util 0.1.11](https://docs.rs/crate/winapi-util/0.1.11), limita windows-sys a <=0.61; windows-sys 0.101.0 e windows-link 0.101.0 são versões posteriores, mas fora da resolução compatível. Manter Cargo.lock e o gate de versões exatas; não adicionar bindings ou dependências só para forçar versões.
- Não existem manifestos próprios de pacotes Python/Node adicionais. Candidatos científicos não integrados não são dependências de runtime e não devem ser instalados ou repinados sem os gates F01. A auditoria de versões não é uma auditoria integral de vulnerabilidades. CI deste lote ainda por validar; rever as versões efetivas nos logs, sem afirmar ganho de desempenho.

- Complementar o gate de conjunto de versões do Cargo com `tests/test_dependency_lock.py`: comparar os blocos completos do lockfile (origem, checksum declarado, versões e arestas), multiplicidade e dependência direta exclusivamente Windows; recusar novos âmbitos dev/build, targets ou overrides sem revisão. Usar a suite Python existente, sem novos pacotes ou workflow. As atualizações deliberadas revêm este snapshot no mesmo PR. O teste não substitui `cargo fetch --locked`, a árvore Cargo real ou auditoria de vulnerabilidades; não verifica o conteúdo dos pacotes por si só.

## Núcleo e persistência (F02)

Ao alterar uma fonte de `BUNDLE` ou `INTEGRATION` na [sonda de eco](../tests/fixtures/echo_probe.py), rever o diff e comparar `fixture_descriptor()` com o [descritor fixado](../tests/fixtures/adapter-bounded-v1.tsv) em LF. Em `4165aa69`, os testes dirigidos da fila e do armazenamento passaram mas a prova integrada recusou localmente o hash anterior. Incluir antes do push `python -B -X utf8 -m unittest tests.test_echo_probe.EchoProbeTests.test_bundle_is_pinned_and_content_changes_require_another_descriptor`. O teste exige a correspondência e a recusa de cada alteração simulada. Nunca gerar a referência durante a validação.

- Na [entrega partilhada](QUEUE.md#entrega-vinculada-ao-supervisor), testar a troca de resultados entre duas filas reais com pedidos idênticos. Um estado de saída e os bytes esperados não ligam a resposta à pasta. Conservar os canais do processo original e ler a resposta limitada antes de esperar pela saída, pois o pipe pode encher.
- Para o [volume partilhado](QUEUE.md#fila-e-supervisor-no-mesmo-volume), testar a soma enquanto o trabalhador e os dois escritores estão presentes. A medição isolada de cada escritor não revela a ocupação simultânea. Reservar uma extensão ao supervisor e comprovar a exclusão mútua em ambos os sentidos, incluindo a perda do dono da fila. No Windows, comparar a identificação do volume pelas mesmas APIs nos dois processos. O valor de `st_dev` de Python nesta máquina era de 64 bits, diferente do número de série de 32 bits usado pelo leitor Rust.
- Conferir o estado antes do primeiro byte do pedido. Em Windows, medir a [política efetiva](QUEUE.md#isolamento-do-eco-fixo) pelo handle do filho suspenso. No Windows 11 build 26200 a política de assinatura devolveu `0x5`. Exigir os dois indicadores ativos e recusar bits desconhecidos. Em Linux confrontar a contagem de filtros com a do pai. Um filtro herdado do contentor não demonstra que o trabalhador instalou o próprio.
- Uma confirmação de escrita e uma confirmação de processo em filas separadas deixam uma janela de falha entre publicações. O [eco transitório](QUEUE.md#eco-com-uma-única-fila) mantém a reserva e o pedido na mesma tentativa. Testar a perda em ambas as ordens, incluindo o caso em que todas as guardas da fila desapareceram mas o trabalhador continua vivo. A testemunha deve conferir a presença antes de confirmar a saída. Um valor de enumeração isolado deixou repetir tarefas interrompidas após a reabertura. A [correção](QUEUE.md#retoma-do-eco-depois-de-perder-a-fila-aberta) exige os canais do filho original, continuidade da publicação e uma revisão recente. Testar também a perda da testemunha e a recusa integral de um lote com uma única confirmação em falta.
- Em Linux, reutilizar a libertação explícita do bloqueio também na pasta de reservas. O fecho isolado do descritor não basta durante um `fork` concorrente. A [regressão determinística](../src/queue/scratch/tests.rs) conserva a mesma descrição aberta e exige que a segunda abertura continue exclusiva.
- [Eco confinado](QUEUE.md#isolamento-do-eco-fixo) em Windows 11, build 26200. Uma identidade derivada sem perfil falhou na criação. A opção `CREATE_NO_WINDOW` impediu a inicialização das DLL (`0xc0000142`). Conservar a consola como na prova F01 e ocultar a janela. A consulta `TokenIsLessPrivilegedAppContainer` devolveu erro 87. Exigir a política explícita na criação e verificar as três decisões de acesso em memória, sem inferir proteção de uma chamada falhada. Falta de observação é sempre recusa.
- Quando a saída é descartável, reservar objetos de duração limitada pelo SO evita ter de reconstruir a posse após falha. Distinguir bytes declarados, espaço materializado e recusa do SO. No [ensaio de capacidade](F02.md#esgotar-um-volume-descartável), uma reserva em uso continua a aceitar a escrita depois de o volume recusar as seguintes.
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
- 2026-12-15, #177 — Robustez do contrato de streams: rejeitar limites de leitura não inteiros ou negativos e contagens devolvidas não inteiras (incluindo bool), negativas ou superiores à janela. Só zero inteiro confirma EOF; uma escrita só é completa se a contagem inteira coincidir com o comprimento, antes do flush. Não repetir nem publicar prefixo após falha. Regressões de contagens malformadas e janela final, stdout/stderr binário e diagnóstico textual. Não se trata de um defeito demonstrado no FileIO nativo; é uma proteção do contrato de biblioteca. CI do candidato obrigatório.

- 2026-12-09, #89 — Diagnósticos Python: TextIOWrapper pode ocultar a ausência de progresso de stderr não bloqueante. Usar a mesma primitiva de publicação completa de stdout, UTF-8/LF para diagnósticos operacionais; código 2 só após escrita e flush confirmados, falha de transporte código 1 sem recursão. Não alterar argparse. Prova isolada Linux executada, CI do candidato obrigatório.

- 2026-12-09, #89 — Revisão após CI RED: o contrato de biblioteca permite stderr textual sem buffer; preservar esse caso com contagem de caracteres e flush. Preferir objetos de I/O reais a mocks sem semântica de escrita. CI inicial 48322229161 falhou em dois jobs docs; não reutilizar aprovação parcial.

- 2026-12-09, #107 — Ambientes locais reais divergem do CI: as duas máquinas de referência não tinham Python 3.13 (3.14 e 3.15), uma não tinha Chrome (só Edge) nem MSVC, e o perfil com carácter não ASCII partia a ligação Rust GNU em debug. Provar no hardware real antes de declarar portabilidade; detetar alternativas já presentes no sistema em vez de exigir instalações; documentar contornos locais sem os impor ao repositório. Job Python recente informativo no CI e guia INSTALL.md; nenhum critério afetado.

- 2026-12-23, #7 — Direitos transitivos: fixar um texto de licença por versão documenta termos possíveis, mas não demonstra que o componente está no binário nem que o build selecionou aquela opção. Ligar primeiro a revisão e o texto à versão observada; exigir mapa do artefacto e avisos efetivos antes de concluir redistribuição.

## Revisão local da resolução Cargo e da distribuição

Usar `cargo update --offline --dry-run` e `cargo tree --locked --offline --target all` para distinguir os pacotes da cache que o grafo admite das versões apenas disponíveis. Conferir os hashes dos arquivos contra o índice local e o lock. Sem consulta externa, a atualidade global continua desconhecida.

O produtor e o verificador de fonte partilham a validação do manifesto. A distribuição recusa scripts de compilação explícitos ou implícitos na raiz, secções adicionais e opções de compilação ou publicação divergentes. A fixture histórica mínima mantém os valores opcionais ausentes. O teste do checkout exige os valores explícitos atuais e o canal Rust fixado. Uma alteração intencional requer revisão conjunta do manifesto, validador, lock, licenças e testes de distribuição. Executar estes testes num checkout completo, sem remotos de objetos em falta.
