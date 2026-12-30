# Recuperação da fila com áreas registadas

A fila opcional da [F02.2](ROADMAP.md) conserva a relação entre a tentativa e a área temporária mesmo que o processo termine sem executar os destrutores. O diagnóstico funciona sem rede e sem abrir a fila para escrita. Uma correspondência de metadados não demonstra posse, fim de processos, identidade do produtor ou integridade do conteúdo.

Se a saída se destina apenas a verificação transitória, escolha uma [fila com libertação pelo SO](QUEUE.md#escritas-transitórias-após-perda-do-dono) **antes** da primeira tentativa. Esta opção não adota as áreas antigas. Para uma área com nome que já perdeu todas as guardas, preserve a área. A decisão sobre o estado da tarefa continua separada da autorização para remover ficheiros.

## Ver uma recuperação

Na raiz do projeto, com a toolchain e as dependências já em cache, escolha um nome de saída novo. Use uma consola que preserve os bytes da saída de um programa nativo. O [exemplo em Python](#fotografias-locais) mostra como guardar bytes sem depender do redirecionamento da consola.

```sh
cargo run --quiet --locked --offline --example recovery_review > recuperacao.html
```

Abra o ficheiro localmente. A [demonstração](../examples/recovery_review.rs) cria uma fila temporária de cinco tarefas sintéticas, prepara quatro áreas e reabre a fila. A terceira tarefa perdeu a confirmação de libertação. A segunda ficou cancelada com área pendente. Uma pasta adicional não consta da fila. A demonstração remove a sua própria árvore de teste antes de emitir o HTML. Os nomes mudam entre ensaios. Não há produtor externo ou resultado científico.

Os três grupos do resumo dão acesso direto às áreas. Use Tab e Enter para ir a um grupo e «Voltar ao resumo» para regressar. A impressão inclui todas as linhas. Nomes de pastas, IDs locais e tentativas podem identificar trabalho interno. Guarde o relatório em privado.

## Decisões no terminal

Para experimentar sem usar uma fila sua, corra o primeiro comando num terminal interativo. O segundo produz a pré-visualização da segunda etapa sem pedir confirmação. Escolha um nome novo para o HTML.

```sh
cargo run --quiet --locked --offline --example recovery_review -- --practice
cargo run --quiet --locked --offline --example recovery_review -- --preview > proposta.html
```

Na primeira etapa, as tentativas `1/1` e `4/1` passam de em curso a interrompidas. Na segunda, o exercício propõe cancelar essas duas tentativas. A tarefa 3 continua interrompida e a tarefa 5 continua em espera. Se confirmar ambas as propostas, o exemplo relê a fila e a saída sintética da tarefa 1. Em qualquer retorno normal, incluindo desistência, o exemplo limpa a sua árvore temporária. Um encerramento forçado do próprio exemplo pode deixar restos.

### Fila existente

Use `cargo build --locked --offline --release --bin biolab-core`. Nos exemplos seguintes, `biolab-core` designa o binário em `target/release`. Substitua `fila.tsv` e `areas` pelo ficheiro e pela raiz privada da fila com áreas. Os IDs abaixo são ilustrativos. A versão antiga da fila não é convertida.

| Objetivo | Comando |
|---|---|
| Conferir as interrupções propostas em HTML | `biolab-core preview-recovery 1 fila.tsv areas interrupt > interrupcoes.html` |
| Rever no terminal e registar as interrupções | `biolab-core record-recovery 1 fila.tsv areas interrupt` |
| Ver a proposta de cancelamento em HTML | `biolab-core preview-recovery 1 fila.tsv areas cancel 1/1 4/1 > selecao.html` |
| Rever no terminal e registar os cancelamentos | `biolab-core record-recovery 1 fila.tsv areas cancel 1/1 4/1` |

1. Estabilize o armazenamento local. O ficheiro da fila, o seu `.lock` e a raiz têm de existir. No percurso administrativo, a fila e o bloqueio ficam fora da raiz das áreas, para impedir a substituição de saídas que também pareçam filas válidas. Guarde em privado uma cópia binária da fila antes e depois de cada decisão se precisar de a confrontar mais tarde. Nunca redirecione a saída para a própria fila, para o bloqueio ou para uma área.
2. Se ficaram tarefas em curso, escolha `interrupt`. A operação abrange todas as tarefas em curso, tal como a abertura normal do núcleo. A pré-visualização lê o ficheiro sem registar essas interrupções. Não é preciso repetir a operação se já não houver tarefas em curso.
3. Use `cancel` apenas com tentativas interrompidas. Escreva `ID/tentativa`, em decimal, sem zeros iniciais. A lista tem de ser não vazia e sem repetições. A tentativa deve estar entre 1 e 1 000, inclusive. Tanto `cancel` como `check-recovery-hold` recusam valores impossíveis antes de consultar a fila. Um ID inválido, uma tentativa diferente ou uma tarefa ainda em curso bloqueia todo o pedido. O limite do núcleo é de 10 000 pares. A consola e o SO podem impor uma linha de comando mais curta.
4. O HTML é uma leitura auxiliar. `record-recovery` reconstrói a proposta a partir da fila atual e mostra até 20 transições por página. Confirme a seleção que aparece no terminal. Use Enter para avançar, `q` para desistir ou a frase completa no último passo. Entrada e saída redirecionadas não servem para confirmar. O terminal não autentica o operador.
5. A gravação altera apenas os estados. Conserva as tentativas, as associações às pastas e os ficheiros. Não envia sinais, não confirma a saída de processos e não recoloca uma tarefa na fila. O cancelamento é terminal. Se não puder confirmar a decisão, deixe a tarefa interrompida.

O [núcleo de revisão](../src/queue/change.rs) liberta o bloqueio durante a decisão. Ao readquiri-lo, confere o diretório da fila, a identidade do ficheiro e do `.lock`, todos os registos, a raiz e uma nova leitura do inventário. Compara todos os nomes nativos em memória, até 8 MiB e 10 000 entradas. Conserva a identidade observável de cada pasta candidata, mesmo quando falta o marcador. As restantes entradas não são abertas e os seus nomes não aparecem no relatório. Mudanças de conteúdo, alterações revertidas ou duas falhas de observação indistinguíveis podem não ser detetadas. A aplicação da decisão continua a exigir armazenamento protegido contra escritores concorrentes. Depois da substituição, o núcleo confere os bytes gravados e a projeção de todos os estados.

| Código de `record-recovery` | Resultado |
|---|---|
| 0 | A fila foi gravada e relida. |
| 1 | Falha de comunicação ou de E/S anterior à gravação confirmada. Confira o estado antes de agir novamente. |
| 2 | Seleção, argumentos, modo de entrada ou condições de leitura inválidos. |
| 3 | Conflito de utilização ou divergência na revisão. Refaça a leitura. |
| 4 | Desistência, fim de entrada ou frase incompleta. A decisão não foi gravada. |
| 5 | Já ocorreu uma substituição. Pode faltar confirmação de durabilidade, releitura ou entrega do recibo. Volte a inspecionar sem repetir automaticamente. |

### Preservar a revisão durante a decisão

O operador pode desistir sem gravar. Enquanto decide, o núcleo mantém referências ao documento, ao marcador de bloqueio e às pastas originais da fila e das áreas. Se houver histórico, conserva também a entrada e as pastas da entrada e do destino. Isto evita confundir um ficheiro removido com uma cópia idêntica que recebeu o mesmo número. O bloqueio exclusivo permanece livre. As referências em Linux e Windows permitem consultar atributos sem conservar acesso de leitura aos dados. Se outro processo reservar o documento, o histórico ou o ficheiro de bloqueio em exclusivo, a aplicação tem de voltar a obter acesso ou recusar a decisão. Ao confirmar, o núcleo volta a ler os originais e a conferir a seleção, os caminhos, os bytes e o inventário.

- Em Linux, as [referências de atributos](../src/workspace/reference.rs) conservam também cada pasta candidata identificada e cada marcador regular observado, no máximo duas por candidato até ao limite de 10 000 entradas. Não servem para ler dados. Se faltarem descritores, a revisão para antes de gravar. Feche outras revisões e recomece com uma leitura nova.
- Em Windows, manter aberto um descendente impede renomear a raiz. O núcleo conserva a referência da raiz e compara os índices de ficheiro e os atributos disponíveis dos candidatos em duas enumerações. Uma alteração observável da criação ou da última escrita do marcador invalida a revisão em ambos os sistemas.

A revisão não mantém abertos ficheiros de saída. As datas observadas não autenticam o conteúdo. Se houver uma troca, preserve os originais e refaça a proposta. Mesmo com estes controlos, use armazenamento local protegido contra alterações concorrentes.

## Histórico de recuperação

A [demonstração de sete tentativas](../examples/recovery_history.rs) mostra o percurso completo. Na raiz do projeto, com as dependências em cache, gere o relatório numa pasta privada. Use um nome novo. O redirecionamento da consola pode substituir um ficheiro existente.

```sh
cargo run --quiet --locked --offline --example recovery_history > historico.html
cargo run --quiet --locked --offline --example recovery_history -- --compare > comparacao.html
cargo run --quiet --locked --offline --example recovery_history -- --inspect > inspecao.html
```

Abra `historico.html` localmente. Cinco tarefas em curso passaram a interrompidas. Duas foram canceladas. Depois, uma voltou à fila e três tarefas terminadas ficaram sem associação. Restam três áreas pendentes, uma delas sem pasta observável. Reapareceu um nome antigo e há outro candidato sem associação. O exemplo usa apenas as suas próprias pastas descartáveis e não inicia produtores. Os filtros «Mostrar só os casos a conferir» e os atalhos do resumo funcionam por teclado. A impressão inclui os registos ocultos pelos filtros.

### Registar e conferir decisões

Os exemplos seguintes partem de uma fila com áreas já existente, duas tentativas em curso `1/1` e `2/1` e uma pasta privada `provas` fora da raiz `areas`. Substitua os nomes e pares pelos seus. O ficheiro da fila e o bloqueio também têm de ficar fora da raiz. A CLI usa o binário de `cargo build --locked --offline`.

1. Feche os outros acessos à fila e confirme a estabilidade da pasta e dos seus antecessores. Crie uma fotografia inicial. A leitura não regista interrupções.
2. Confira a proposta no terminal. Em caso de dúvida, desista com `q`. Para continuar, confirme a frase que aparece depois da última página. A confirmação de `interrupt` muda o estado de todas as tarefas em curso. A de `cancel` é terminal para a seleção indicada.
3. Guarde cada versão com outro nome. O resultado de cada passo já inclui o histórico anterior. Os ficheiros anteriores continuam intactos.

```sh
biolab-core capture-recovery-history 1 --output provas/inicio.tsv fila.tsv areas begin
biolab-core record-recovery 1 --input provas/inicio.tsv --output provas/interrupcao.tsv fila.tsv areas interrupt
biolab-core record-recovery 1 --input provas/interrupcao.tsv --output provas/cancelamento.tsv fila.tsv areas cancel 2/1
```

Cada linha depende do sucesso da anterior. Pare perante uma recusa, desistência ou falta de confirmação. Com `record-recovery`, indicar apenas `--output` começa um histórico com a fotografia revista em memória. Nesse modo, uma falha depois da gravação da fila pode perder a fotografia inicial. Conservar a fotografia anterior em disco permite a recuperação descrita abaixo. A opção `--input` exige `--output` neste comando.

| Pergunta | Leitura sem alterar a fila |
|---|---|
| Todas as alterações descritas produzem exatamente as fotografias fornecidas? | `biolab-core check-tracked-history 1 --input provas/cancelamento.tsv` |
| O histórico conserva todos os passos da referência na mesma ordem? | `biolab-core review-recovery-chain 1 --input provas/cancelamento.tsv --since provas/interrupcao.tsv 0` |
| Qual era o percurso de cada tentativa, sem consultar o armazenamento atual? | `biolab-core describe-recovery-history 1 --input provas/cancelamento.tsv --archive 0` |
| A fila ainda corresponde à última fotografia e que nomes são observáveis agora? | `biolab-core describe-recovery-history 1 --input provas/cancelamento.tsv fila.tsv areas 0` |
| Como guardar uma vista HTML só das fotografias? | `biolab-core review-recovery-history 1 --input provas/cancelamento.tsv --output provas/passos.html` |
| Como incluir a inspeção local no HTML? | `biolab-core review-recovery-history 1 --input provas/cancelamento.tsv --output provas/inspecao.html fila.tsv areas` |

`check-tracked-history` apresenta apenas agregados. `describe-recovery-history` inclui até 256 tentativas por página, em ordem de ID, e até 64 KiB de JSON com o LF final. Comece em zero e use `next_offset` até `null`. A verificação cobre sempre o documento todo. Cada pedido com fila e raiz faz uma nova observação. Não trate páginas recolhidas em momentos diferentes como um inventário único. Os relatórios JSON admitem `--output` com um nome novo terminado em `.json`. O HTML está limitado a 8 MiB.

A captura TSV contém chaves, adaptadores, nomes de pastas e identidades do sistema de ficheiros. Mantenha-a fora do Git e de diretórios partilhados. Os relatórios omitem esses campos, mas IDs e estados ainda podem revelar atividade interna. Nos comandos que admitem stdin, `--input` substitui a leitura desses bytes. Quando disponível, `--output` publica o resultado num ficheiro. A conferência de sequências exige dois ficheiros de entrada. As opções vêm depois da versão, antes dos caminhos posicionais. `begin` não aceita histórico de entrada. A CLI recusa emitir uma captura privada diretamente para um terminal. Em pipes use UTF-8 sem BOM, sem tradução de linhas.

### Detetar identidades repetidas

Uma fotografia pode conter nomes diferentes para duas associações que declaram a mesma pasta ou o mesmo marcador. Um marcador também pode aparecer no lugar de uma pasta. A origem da coincidência pode ser uma alteração dos metadados ou a reutilização de um identificador depois de perder a guarda. Preserve o original. Use o [diagnóstico de associações](../src/queue/tracked/identities.rs) antes de qualquer decisão.

```sh
biolab-core review-tracked-bindings 1 < fotografia.tsv
biolab-core inspect-tracked-bindings 1 fila.tsv areas
```

O primeiro comando recebe apenas um TSV v1 da fila com áreas. Em Windows use redirecionamento binário. O segundo exige os ficheiros locais, o bloqueio existente e a raiz de áreas correspondente. Confere também a pasta de estado, o bloqueio e o documento. Não percorre áreas nem lê saídas. Nenhum dos comandos inicia a reabertura ou altera a fila.

| Campo | Interpretação |
|---|---|
| `outcome` | `ambiguous_claims` se algum par de dispositivo e identificador aparecer em mais de uma função. `distinct_claims` quando esses pares são distintos no âmbito observado. |
| `repeated_objects` e `affected_attempts` | Número de identidades repetidas e de tentativas afetadas na fotografia completa. Uma tentativa que aparece em dois grupos conta uma vez. |
| `conflicts` | Cada linha indica a tarefa, a tentativa e os grupos de conflito da pasta e do marcador. Um campo de grupo a `null` significa que não se detetou repetição nessa função. |
| `storage` | `null` na cópia. Na inspeção local, os grupos associados à pasta de estado, ao bloqueio e ao documento. |

Os números de grupo são locais ao relatório. Por exemplo, `directory_group: 1` na tarefa 1 e `marker_group: 1` na tarefa 2 indicam o mesmo objeto declarado em duas funções. O relatório omite nomes, chaves, caminhos e identificadores do sistema de ficheiros. Cada página mostra até 256 tentativas. Acrescente o valor de `next_offset` ao comando se houver mais resultados. Use sempre a mesma fotografia. Cada consulta local repete a leitura.

O código 0 indica que a observação foi concluída, incluindo quando há conflitos. O código 2 significa entrada inválida, fila ocupada ou observação inconclusiva. As verificações estritas, a abertura operacional e a preparação de novos lotes recusam as associações ambíguas. A verificação de histórico confere cada fotografia separadamente. Um identificador pode reaparecer num passo posterior quando já não existe a associação antiga. Uma coincidência numérica em dispositivos diferentes também não constitui conflito.

**Compatibilidade e retoma.** Mantém-se o formato v1. Se uma fila antiga for recusada, não edite os identificadores nem reconstrua uma guarda. Conserve a fila, o bloqueio, as áreas e as capturas, confronte-os com a última referência de confiança e trate qualquer trabalho novo numa fila e raiz distintas. Mesmo um relatório sem conflitos não confirma custódia, integridade das saídas ou saída dos processos.

### Reutilização de um identificador ao gravar

Depois de remover uma área, pode faltar a confirmação da libertação. O sistema de ficheiros pode atribuir de imediato o número da pasta ou do marcador a um temporário da fila. A escolha tem de excluir os identificadores da versão atual e da versão proposta, incluindo os que se pretendem libertar. Se faltar a confirmação da sincronização, a versão anterior ainda pode ser observada. Uma gravação posterior já pode reutilizar os números libertados.

A [publicação](../src/queue/storage/replacement.rs) confere o objeto antes de escrever. Se o número estiver reservado, retira só o nome do temporário próprio depois de confirmar a identidade e o conteúdo vazio. Mantém o ficheiro aberto até escolher outro objeto ou esgotar os 128 nomes, contando também os ocupados. Uma alteração, falha de remoção ou falta de candidato impede a gravação. Nenhuma decisão é repetida. O documento escolhido volta a ser conferido antes da substituição.

A tarefa cuja área falta continua assinalada. O cancelamento de outra tarefa conserva essa associação. Um identificador repetido num documento já publicado continua a impedir a reabertura.

### Conferir a sequência das decisões

Uma fila pode acabar no mesmo estado por caminhos diferentes. Compare as duas capturas privadas completas antes de usar uma delas como continuação da referência. O exemplo usa os [ficheiros anteriores](#registar-e-conferir-decisões).

```sh
biolab-core review-recovery-chain 1 --input provas/cancelamento.tsv --since provas/interrupcao.tsv 0
```

`--since` identifica a referência conservada à parte. `--input` identifica o histórico a conferir. A posição é opcional e começa em zero. Este comando só emite JSON. Não aceita `--output`, não consulta a fila nem abre áreas. Valida ambos os históricos e exige a mesma raiz, pasta da fila e marcador de bloqueio declarados. Confere a identidade e os bytes dos dois ficheiros antes de devolver o resultado. O código 2 indica argumentos, ficheiros ou conteúdo inválidos. Um contexto incompatível impede a comparação com código 3.

O código 0 indica que a comparação terminou. Consulte `outcome` para interpretar o resultado.

| Resultado | Significado |
| --- | --- |
| `identical` | A fotografia inicial e todos os passos coincidem. |
| `extended` | O histórico conserva a referência inteira e acrescenta pelo menos um passo. |
| `shorter` | Faltam passos no fim do histórico face à referência. |
| `different_initial` | A primeira fotografia já difere. Não há base comum para emparelhar tentativas. |
| `different_decision` | A primeira diferença está na decisão, incluindo a ordem dos pares. |
| `different_snapshot` | A decisão coincide mas a fotografia desse passo difere. |

No exemplo, após uma interrupção e um cancelamento bem-sucedidos, a referência contém um passo e o histórico contém dois. Espere `extended`, `common_steps: 1` e `first_difference: 2`. A [comparação](../src/queue/history/chain.rs) usa os bytes completos de cada passo. Só o contador do cabeçalho pode variar com uma extensão. A primeira diferença é `null` para históricos iguais e zero para fotografias iniciais diferentes. Neste último caso, `common_steps` e `changed_attempts` são `null` e a página está vazia.

`last_snapshot` compara apenas as [fotografias finais](#comparar-sem-repetir-uma-decisão). Cancelar duas tentativas por ordem inversa pode deixar `last_snapshot` em `unchanged`. Se apenas mudar a ordem dentro de uma decisão, até `changed_attempts` pode ser zero. A diferença continua assinalada em `outcome`.

Cada página mostra até 128 tentativas com mudança de estado ou do passo de interrupção, cancelamento ou libertação. Use `next_offset` até obter `null`. Conserve os dois ficheiros inalterados entre páginas. Os números indicam posições na sequência declarada. A comparação não demonstra cronologia, autoria, posse, saída de processos ou limpeza. Para conferir também as associações atuais, use a [verificação de conservação](#perda-de-todas-as-guardas-de-áreas-com-nome).

### Perda de todas as guardas de áreas com nome

#### Prova física com supervisor externo

A [prova Rust](../src/queue/fixture/retirement.rs) cria uma sessão privada descartável antes de lançar o único produtor sintético, sem descendentes. Enquanto o filho ainda detém a fila, o supervisor conserva referências abertas à pasta, ao bloqueio, ao documento, à raiz, às duas áreas, aos marcadores e às saídas. Conhece previamente os dois conteúdos permitidos, incluindo o prefixo da escrita interrompida. Nenhum destes dados vem de uma instrução do produtor.

Depois de terminar e recolher o filho pelo identificador original do processo, o supervisor verifica o documento anterior à reabertura e os dois cancelamentos explícitos. Confere o lote completo antes da primeira remoção. Recusa saída incerta, tentativa ainda interrompida, objeto trocado, bytes diferentes ou entrada adicional. Retira cada ficheiro identificado e só depois a pasta vazia. Confirma a ausência física antes de retirar as duas associações numa publicação. A reabertura tem de preservar as chaves, as tentativas e os cancelamentos.

Este percurso só é compilado nos testes. Não acrescenta uma operação de limpeza à CLI. A bancada pressupõe diretórios privados estáveis, sem outros escritores. Se falhar uma remoção, não existe reversão física. Preservar os restos e o registo para revisão. Uma sessão antiga sem referências externas anteriores à perda continua sem prova de posse. O procedimento abaixo aplica-se a essas sessões.

**Suspensão de arranques.** A fila registada mantém em memória as tentativas com guarda nesta abertura. Antes de preparar novas áreas e novamente antes de publicar, recusa o lote inteiro com `CustodyRequired` se faltar uma guarda. A segunda conferência e a publicação usam o mesmo bloqueio local que a destruição das guardas. Se o arranque obtiver o bloqueio primeiro, a guarda mantém o inventário até a publicação terminar. Se a guarda sair primeiro, o lote fica por iniciar. A saída de uma guarda antiga não invalida a tentativa seguinte da mesma tarefa. O registo não prova a saída dos processos. A fila simples e as saídas transitórias mantêm os respetivos contratos.

Uma reabertura começa sem sinais. As guardas originais sobreviventes continuam a poder reconciliar as suas próprias tentativas com novas observações. Mesmo um trabalho já recolocado na fila aguarda a libertação das restantes associações herdadas. Sem a guarda original, a associação permanece registada e o arranque continua suspenso após cancelamento e reabertura. Não há migração do TSV, adoção de pastas ou alteração das saídas. Versões anteriores do programa não aplicam esta suspensão.

**Objetivo.** Deixar de repetir uma entrega incerta e documentar o destino de cada tentativa. Conservar todas as associações, mesmo quando há um cancelamento terminal. Nenhum passo deste procedimento autoriza remover, mover ou reutilizar áreas. Para novas saídas descartáveis escolha à partida a [fila transitória](QUEUE.md#escritas-transitórias-após-perda-do-dono).

1. Suspenda as novas entregas na fila afetada. Preserve a pasta da fila, o bloqueio, a raiz e as capturas na localização original. Confirme à parte o estado do supervisor e da árvore de processos. A ausência de uma pasta ou de um PID não prova a saída. Se não puder garantir armazenamento estável, não grave decisões.
2. Parta da última captura de confiança guardada à parte antes da decisão. Se faltar uma captura anterior à perda, uma nova captura só documenta o que acontece a partir dessa leitura. Não reconstrua uma guarda, uma confirmação de saída ou um histórico anterior a partir dos nomes.
3. [Compare sem gravar](#comparar-sem-repetir-uma-decisão) a fila atual e o inventário com a captura. Pare perante substituições, áreas ausentes, marcadores divergentes ou entradas não explicadas. Preserve a evidência. Se uma decisão já estiver visível mas faltar a respetiva captura, siga a [recuperação de confirmação](#recuperar-uma-confirmação-em-falta).
4. Para a fila e os pares do [exemplo anterior](#registar-e-conferir-decisões), reveja `interrupt` no terminal se ainda houver tarefas em curso. Deixe as tentativas interrompidas. Só registe `cancel` se o responsável decidir desistir das tentativas selecionadas. O exemplo desiste apenas de `2/1`.
5. Confira a decisão com o comando correspondente à etapa atingida. O primeiro só é aplicável enquanto a interrupção for a última alteração. Depois do cancelamento, use o segundo.

```sh
biolab-core check-recovery-hold 1 --input provas/interrupcao.tsv --since provas/inicio.tsv fila.tsv areas interrupt
biolab-core check-recovery-hold 1 --input provas/cancelamento.tsv --since provas/inicio.tsv fila.tsv areas cancel 2/1
```

O [verificador](../src/queue/history/hold.rs) exige ambos os ficheiros privados fora da raiz. A referência completa, com exceção da contagem de passos, tem de ser o prefixo exato do histórico. Tem de existir pelo menos uma decisão posterior. A projeção de todos os passos tem de coincidir com as fotografias e com a fila aberta sob bloqueio. Uma libertação, uma retoma ou um cancelamento diferente dos pares indicados **desde a referência** impedem a confirmação. A conferência exige também que não reste qualquer tarefa em curso.

O JSON do segundo exemplo indica duas novas interrupções, um novo cancelamento, uma tentativa interrompida, uma terminal pendente e duas associações conservadas. O código 0 confirma apenas essas associações e os metadados observados. O código 2 assinala entrada inválida ou leitura indisponível. O código 3 assinala divergência, incluindo áreas em falta e entradas adicionais. Uma falha de comunicação não serve de prova. O comando não aceita `--output`, não lê saídas nem divulga nomes.

Durante a conferência, `check-recovery-hold` compara dois inventários da mesma raiz sob o bloqueio da fila. Entre as enumerações volta a ler ambas as capturas e conserva a referência à raiz. Em Linux retém também descritores das áreas e dos marcadores. Em Windows compara os identificadores e metadados observáveis nas duas passagens. Uma divergência do inventário devolve código 3. Se não conseguir obter as referências ou concluir a leitura, devolve código 2. Uma alteração totalmente revertida entre observações pode não ser detetada.

**Limites.** A referência é fornecida pelo operador. O programa não prova quando foi recolhida nem autentica quem a produziu. Não atesta integridade dos conteúdos, posse, ausência de processos ou isolamento. Mantenha os ficheiros sob preservação até haver resolução de custódia independente. Trabalho novo e confirmado usa outro conjunto de fila, bloqueio e raiz privada. Não transfira tentativas pendentes nem volte a submeter as mesmas chaves para simular uma recuperação.

Para experimentar os dois passos com uma saída completa e uma parcial, execute `cargo run --quiet --locked --offline --example recovery_review -- --practice-hold`. Pode desistir com `q` em qualquer pergunta. Só a demonstração conhece e confere os bytes das suas próprias saídas. Limpa a sua árvore ao terminar.

### Comparar sem repetir uma decisão

Se uma operação perdeu a confirmação, comece pela última captura de confiança. Pode consultar a fila atual, comparar duas capturas guardadas ou gerar uma vista HTML. A demonstração `comparacao.html` mostra o passo em que sete áreas pendentes passaram a três.

```sh
biolab-core compare-recovery-history 1 --input provas/interrupcao.tsv fila.tsv areas
biolab-core compare-recovery-history 1 --input provas/interrupcao.tsv --against provas/cancelamento.tsv 0
biolab-core compare-recovery-history 1 --input provas/interrupcao.tsv --output provas/diferencas.html fila.tsv areas --html
```

O [comparador](../src/queue/history/comparison.rs) valida cada histórico completo, depois compara as últimas fotografias sem supor uma reabertura. A consulta da fila adquire o bloqueio existente, preserva os estados e não inspeciona o conteúdo das áreas. A comparação exige as mesmas identidades declaradas da pasta da fila, do bloqueio e da raiz. A falta de um desses vínculos impede o relatório. O identificador de um ficheiro pode ser reutilizado pelo sistema operativo.

| Resultado | Como interpretar |
|---|---|
| `unchanged` | Os registos e a identidade do documento coincidem. Pode ter havido alterações entre as leituras. |
| `same_contents_new_identity` | O documento tem outra identidade e os mesmos registos. Confira a origem da cópia. |
| `same_identity_new_contents` | Os registos mudaram sob a mesma identidade. Preserve as duas versões para revisão. |
| `compatible_interruption`, `compatible_cancellation` ou `compatible_reconciliation` | A projeção integral de um único passo coincide com a outra fotografia. Reúna a prova do que efetivamente aconteceu antes de descrever o passo. |
| `other_changes` | Um só passo não explica as diferenças. Verifique também as tarefas que estavam fora da seleção. |

O JSON apresenta até 128 diferenças por página, dentro de 64 KiB, com estado e tentativa antes e depois. Um valor `null` indica que a tarefa só existe de um lado. Siga `next_offset` até `null`. Para uma comparação repetível entre páginas, use duas capturas inalteradas com `--against`. Escolha `--html` em vez da posição para ver todos os grupos num só documento. Os valores de chaves, adaptadores, nomes e identificadores do armazenamento ficam omitidos.

O código de saída 0 significa que a comparação terminou. Consulte `outcome` mesmo em caso de sucesso. Nenhum resultado comprova a ordem, a causa, a autoria ou a saída de processos. A comparação não produz um passo de histórico nem permite repetir uma decisão.

### Conferir a fila e as áreas em conjunto

Uma recusa do sistema operativo durante a limpeza pode ocorrer depois de desaparecer uma pasta e antes de mudar a fila. Se existir essa dúvida, use `--inspect`. A [inspeção conjunta](../src/queue/history/inspection.rs) compara as fotografias e enumera os metadados das áreas com o mesmo bloqueio da fila. Não lê saídas nem constrói caminhos a partir dos nomes presentes nas capturas.

```sh
biolab-core compare-recovery-history 1 --input provas/interrupcao.tsv --inspect fila.tsv areas 0
biolab-core compare-recovery-history 1 --input provas/interrupcao.tsv --output provas/inspecao-conjunta.html --inspect fila.tsv areas --html
```

Na demonstração `inspecao.html`, a tarefa 1 voltou à fila e o nome anterior reapareceu. A tarefa 3 conserva a associação, mas a pasta não foi localizada. O relatório destaca as duas antes das outras alterações. Cada tarefa aparece uma vez. O número de tarefas a conferir pode ser inferior à soma dos alertas.

O JSON tem o âmbito `tracked_recovery_inspection`. `outcome` e `queue_changes` descrevem apenas a fila. Mesmo com `unchanged`, verifique `pending_attention`, `former_names_seen`, `reassigned_names`, `other_unassigned` e `unclassified_entries`. A lista `jobs` reúne as diferenças, as associações atuais e os nomes anteriores a conferir, por ID, até 128 linhas por página. Use `next_offset` na leitura seguinte. Cada página implica uma nova observação. O HTML reúne todos os registos de uma única observação.

- `fields` vazio indica que os registos da tarefa não mudaram. `area` descreve os metadados da associação atual ou vale `null` se não há associação.
- `previous_name` com estado `unassigned` indica que o nome apareceu sem uma associação atual. `reassigned` identifica a tarefa e a tentativa que agora o referem, mesmo se a pasta não estiver presente. `null` significa que não há um alerta deste tipo.
- As pastas podem mudar durante a leitura. Guarde os documentos e as áreas em caso de dúvida. O diagnóstico não prova integridade, posse ou remoção e não prolonga a série. Para exigir igualdade com a última fotografia, mantenha `review-recovery-history` ou `describe-recovery-history` com a fila e a raiz.

### Recuperar uma confirmação em falta

Se `record-recovery` devolver 5, **não repita a decisão**. Confira a fila visível, o bloqueio, a captura anterior e a existência do destino. Se o destino existir, valide-o e compare-o com a fila. Se a alteração já estiver visível e não existir captura utilizável, o exemplo seguinte tenta documentar o cancelamento anterior num nome novo.

```sh
biolab-core capture-recovery-history 1 --input provas/interrupcao.tsv --output provas/reconstituicao.tsv fila.tsv areas cancel 2/1
```

`capture-recovery-history` só regista uma transição já ocorrida. Também aceita `interrupt` e, para uma reconciliação já publicada pelo núcleo, por exemplo `reconcile retry/1/1 finish/2/1`. O verbo `retry` descreve uma recolocação em espera e `finish` descreve a retirada de uma associação terminal. A CLI não executa nenhuma destas duas operações. Uma mudança alheia ou uma tentativa incompatível impede a extensão. Sem fotografia anterior, conserve as evidências disponíveis e comece uma nova série identificada como tal.

A gravação de uma captura ou relatório exige uma pasta privada estável, suporte de ligações físicas e um destino novo. O [publicador](../src/queue/history/files.rs) cria um temporário exclusivo, sincroniza os bytes, cria a ligação final sem substituir o destino, retira o nome temporário e relê o resultado. Em Unix o temporário é criado com permissões até 0600. Em Windows proteja o diretório com as permissões adequadas. A aplicação recusa entradas com ligações adicionais e nomes de dispositivos reservados. Não altere a pasta durante a operação. Uma interrupção abrupta pode deixar um temporário ou duas ligações ao mesmo ficheiro. Preserve os vestígios para revisão.

Os comandos de histórico usam 0 para uma leitura ou operação concluída, 1 para falha de transporte, 2 para argumentos, conteúdo ou localização inválidos ou indisponíveis e 3 para conflito ou divergência. O código 5 indica publicação com confirmação incompleta ou falha ao entregar o recibo. O destino pode já existir. As substituições da fila e a publicação da captura não constituem uma transação única.

### Formato e alcance da prova

O [formato v1](../src/queue/history/protocol.rs) aceita no máximo 32 MiB e 32 passos, além da fotografia inicial. O cabeçalho contém `biolab-recovery-history`, `1` e o número de passos. Cada fotografia começa com `storage` e três pares de dispositivo e ID, pela ordem diretório da fila, bloqueio e documento. Segue-se o documento completo da fila com áreas. A linha de separação começa com `===`, o verbo e os eventuais pares ou ações. Os campos são separados por TAB e todas as linhas terminam em LF. A plataforma segue o formato da fila com áreas.

O verificador calcula a alteração sobre a fotografia anterior e compara todos os campos, incluindo tarefas alheias. O diretório, o bloqueio e a raiz têm de continuar iguais e o documento tem de ser outro após cada substituição. A divergência de uma tarefa indica passo, ID e primeiro campo afetado, sem mostrar o valor. Ao atingir um limite, guarde a série e crie uma nova fotografia inicial. A ferramenta não atesta a continuidade entre séries.

`baseline` indica só a fotografia inicial e `consistent` uma sequência internamente coerente. Os campos `interrupted_at`, `cancelled_at` e `released_at` indicam números de passo a partir de 1. A observação local é opcional. `former_name_seen` indica que um nome retirado foi visto outra vez. A ausência de um nome também não comprova remoção. Identificadores do SO podem ser reutilizados e uma série pode ser fabricada ou incompleta. A verificação não prova autenticidade, cronologia, custódia, fim dos processos ou revisão humana. Nenhum ficheiro permite reconstruir uma guarda.

## Fotografias locais

Use cópias binárias de duas fotografias, antes e imediatamente depois da abertura administrativa ou do cancelamento a conferir. A segunda tem de ser capturada antes de qualquer outra alteração. Os comandos da tabela só leem stdin e, quando indicado, a raiz local. Nunca inferem caminhos do TSV.

| Comando depois de `biolab-core` | Entrada e resultado |
|---|---|
| `describe-tracked-queue 1` | Uma fotografia. Emite o JSON com tarefas de `describe-queue 1` após validar também as áreas. Inclui chaves e adaptadores. A projeção serve os consumidores A2 e perde os registos de áreas. |
| `check-tracked-recovery 1` | Um par. Só aceita a passagem de cada `running` a `interrupted` mantendo as restantes tarefas, tentativas, raiz e associações. Emite apenas contagens. |
| `check-tracked-cancellation 1 1/1 4/1` | Um par capturado imediatamente antes e depois do cancelamento. Confere a passagem de `interrupted` a `cancelled` em todas e apenas as tentativas indicadas. As restantes tarefas, todos os identificadores e todas as associações têm de coincidir. Emite apenas contagens e limites da prova. |
| `describe-recovery-diff 1 [posição]` | Um par. Mostra o resultado, a divergência da raiz e os IDs com diferenças por campo. Não emite valores, chaves ou nomes das pastas. |
| `describe-recovery 1 RAIZ [posição]` | Uma fotografia. Cruza todas as associações com as entradas diretas da raiz e emite uma página JSON. |
| `review-recovery 1 RAIZ` | Uma fotografia. Produz HTML autónomo, sem scripts ou ligações externas, numa só leitura da raiz. |
| `review-recovery 1 RAIZ --pair` | Um par. Só inspeciona a raiz após confirmar a coerência do par. Usa a segunda fotografia e inclui o número de transições observadas. |

Um par contém o primeiro documento completo, a linha `===` terminada por LF e o segundo documento completo. Não converter LF em CRLF. Código 0 significa que a operação pedida terminou. Código 1 indica falha de transporte e 2 entrada inválida ou inspeção impossível. Na conferência estrita ou no HTML com `--pair`, duas fotografias válidas mas incompatíveis dão 3 e stdout vazio. A descrição de diferenças devolve 0 também para `outcome="divergent"`. Uma troca de raiz sem diferenças por ID produz `root_changed=true` e `total=0`.

Uma seleção de cancelamento inválida na primeira fotografia dá 2. Uma seleção válida seguida de qualquer alteração diferente das previstas dá 3. Por exemplo, depois de cancelar `1/1` e `4/1` pode passar `[core, "check-tracked-cancellation", "1", "1/1", "4/1"]` a `subprocess.run` com `input=pair` e `check=True`. Use o par imediatamente em torno desse cancelamento. O diagnóstico de diferenças de reabertura não serve para verificar um cancelamento.

Para usar o binário de `cargo build --locked --offline` com cópias locais já guardadas numa pasta privada e estável, o exemplo Python seguinte exige um destino novo. Em caso de divergência de reabertura, imprime as páginas do diagnóstico e preserva a recusa da conferência estrita.

```python
from pathlib import Path
import json
import os
import subprocess

core = Path("target/debug") / ("biolab-core.exe" if os.name == "nt" else "biolab-core")

def read_copy(name):
    with Path(name).open("rb") as stream:
        data = stream.read(4 * 1024 * 1024 + 1)
    if len(data) > 4 * 1024 * 1024:
        raise ValueError("Fotografia acima do limite")
    return data

pair = read_copy("antes.tsv") + b"===\n" + read_copy("depois.tsv")
result = subprocess.run([core, "review-recovery", "1", "areas", "--pair"],
                        input=pair, stdout=subprocess.PIPE)
if result.returncode == 3:
    position = 0
    while position is not None:
        page = subprocess.run([core, "describe-recovery-diff", "1", str(position)],
                              input=pair, stdout=subprocess.PIPE, check=True)
        detail = json.loads(page.stdout)
        print(detail)
        position = detail["next_offset"]
result.check_returncode()
with Path("revisao.html").open("xb") as destination:
    destination.write(result.stdout)
```

### Interpretar a leitura

As páginas têm até 256 linhas e 65 536 bytes. Comece em zero e use `next_offset` até `null`. A descrição das áreas apresenta primeiro os IDs em ordem crescente e depois os outros nomes por ordem ASCII. Cada chamada repete a leitura completa. Para comparar páginas é preciso conservar o documento e estabilizar a raiz. O HTML tem um limite de 8 MiB e inclui até 20 000 linhas numa única leitura. O inventário não é uma fotografia atómica do sistema de ficheiros.

| Estado de uma área | Significado |
|---|---|
| `metadata_match_unverified` | Os identificadores locais de pasta e marcador e o tamanho do marcador coincidem. O conteúdo não foi lido. |
| `metadata_changed` | Pelo menos um dos metadados observados mudou. |
| `area_not_seen` | A enumeração não encontrou o nome registado. Pode ter sido movido. |
| `marker_missing` | A pasta existe e não foi encontrado o marcador. |
| `unsafe_or_changed` | Objeto inadequado, ligação, mudança de identidade ou outra inconsistência observável. |
| `unobservable` | Não foi possível completar a observação. |
| `unassigned` | O nome segue a convenção do projeto mas falta a associação nesta fila. Pode pertencer a outro trabalho. |

`pending_terminal` conta as tarefas finais que ainda conservam uma associação, incluindo cancelamentos. `unclassified_entries` conta entradas fora da convenção sem divulgar os nomes. Não somar contagens de estado às de observação. A mesma área pode estar pendente e ter metadados coincidentes.

Na comparação, `added` e `missing` referem-se ao ID da tarefa. Para IDs presentes em ambas as fotografias, `key`, `adapter`, `state` e `attempt` identificam diferenças na tarefa face à reabertura prevista. `area_added` e `area_missing` indicam mudança de associação. `area_name`, `directory`, `marker` e `marker_bytes` identificam campos alterados numa associação presente em ambas. Uma linha pode incluir vários campos. Não é feita qualquer consulta ao sistema de ficheiros nesta comparação.

## Integração no núcleo

1. Crie uma raiz privada, estável e de preferência exclusiva para as áreas, separada do ficheiro. Use `Queue::create_tracked(path, root)` com um destino novo. `Queue::open_tracked(path)` exige um documento existente, adquire o bloqueio e regista as interrupções. Nunca converte uma fila antiga. Para ler sem alterar nada, use `TrackedSnapshot::parse` ou `TrackedSnapshot::parse_reopening`.
2. Submeta as tarefas por chave. Passe a `start_custodied_batch` o prefixo FIFO de cópias completas dos registos e planos de saída. A preparação confere as tentativas e a capacidade da raiz, cria as áreas e verifica os marcadores antes de gravar tarefas e associações numa substituição. `start_custodied` faz o mesmo para uma tarefa. Nenhum destes métodos cria processos.
3. Guarde cada `CustodiedAttempt` no observador de confiança, fora do produtor. A escrita por blocos continua sujeita ao plano original e à mesma abertura. `start_guarded`, `start_next`, `start_batch` e a recolocação por ID ou só por observação estão indisponíveis nesta fila.
4. Para uma interrupção com a guarda original, capture `owner.recovery(&queue)` antes de observar toda a árvore. Entregue a prova nova e a captura a `recover_custodied`. Para uma libertação separada use `queue.release_custodied` seguido de `requeue_released` na mesma abertura. O recibo é opaco e não se grava. A retoma volta a colocar a tarefa na fila sem a executar.
5. Para concluir, registe o resultado terminal e capture `owner.terminal(&queue)` antes de confirmar a árvore. `finish_custodied` aceita as capturas das guardas originais com as novas observações. Rejeita outra abertura, mesmo com bytes idênticos. Verifica todo o lote antes de remover a primeira área, incluindo escritas parciais conhecidas. Só retira as associações depois de confirmar todas as ausências. O estado terminal permanece.
6. Se a guarda se perdeu, a única decisão sobre uma tarefa interrompida neste percurso é mantê-la ou cancelá-la explicitamente com `cancel_reviewed(&snapshot, ids)`. A fotografia tem de coincidir com a fila reaberta inteira. A seleção tem de conter apenas IDs interrompidos, únicos e existentes. O cancelamento conserva os registos e os ficheiros. Não prova saída dos processos. Nenhum comando de diagnóstico toma essa decisão.

### Continuidade do armazenamento

Para criar uma fila com áreas, escolha um nome novo fora da raiz das áreas, incluindo fora das suas subpastas. Os dois destinos, por exemplo `fila.tsv` e `fila.tsv.lock`, têm de estar livres. A criação dos dois ficheiros é sequencial. Uma interrupção pode deixar o primeiro no disco. Se encontrar apenas uma parte do par, preserve-a para diagnóstico. Não repita a criação no mesmo destino, não use a abertura legada para reparar a falta e não copie um bloqueio de outra fila.

A reabertura requer os dois ficheiros originais. Antes de registar uma interrupção, o núcleo confere os antecessores resolvidos, o bloqueio e o documento. Um documento válido dentro da raiz também é recusado. Se tiver guardado uma fila de uma versão de desenvolvimento anterior sem o bloqueio ou dentro da raiz, use `TrackedSnapshot::parse` sobre uma fotografia para a inspecionar. Mantenha os materiais antigos separados. Use um novo par e uma nova raiz para trabalho novo. A migração automática de tentativas pendentes permanece indisponível.

Durante uma abertura, o núcleo guarda até 4 MiB de bytes canónicos. Antes de cada bloco, da confirmação da saída e da libertação coordenada, compara o documento em blocos de 16 KiB e volta a conferir a pasta e o ficheiro de bloqueio. Uma alteração alheia à seleção também impede a escrita. Uma entrega interrompida deixa o prefixo para diagnóstico. Não reinicie a escrita sobre esse ficheiro.

Uma gravação legítima substitui o documento. A pasta e o bloqueio mantêm a identidade. Cada guarda original conserva estas duas identidades também entre aberturas. Uma cópia do bloqueio com o mesmo conteúdo não serve à guarda antiga. Uma abertura nova **sem guarda** não consegue autenticar um par completo apenas pelos bytes.

### Falhas e limites de confiança

- O bloqueio coordena escritores cooperantes. Antes de publicar e antes da remoção coordenada, a fila verifica os bytes canónicos e a identidade do ficheiro da abertura. Uma substituição por uma cópia com os mesmos bytes também é recusada quando a identidade muda. Exigem-se armazenamento local, antecessores protegidos e ausência de escritores concorrentes. Não há proteção contra todas as corridas entre verificações, reutilização de IDs do SO ou falsificação integral do documento.
- Antes de publicar um arranque, só se limpam áreas próprias ainda vazias e com marcador verificável. Uma falha após a substituição pode tornar o lote visível mesmo sem entregar as guardas. O núcleo volta a conferir o documento e o bloqueio após a sincronização. Se falhar essa confirmação, conservar as áreas, tratar `DurabilityUncertain` como bloqueio de escrita e verificar o par antes de voltar a abrir. A sincronização de diretório disponível em Unix não equivale a uma garantia de durabilidade em Windows.
- A remoção de ficheiros não é transacional. Se falhar uma remoção, podem faltar entradas e continuar a existir associações para todo o lote. Uma remoção parcial não permite reconstruir o inventário. Quando a guarda original conserva o resto exato, a [continuação após recusa](QUEUE.md#continuidade-após-uma-recusa-do-sistema) exige uma nova seleção explícita e nova observação. Se só falhar a publicação depois de remoções completas, as guardas sobreviventes permitem reconfirmar as ausências e voltar a observar os processos. Não repetir automaticamente.
- A verificação local não aprova a recuperação de áreas órfãs, a execução de adaptadores ou alterações de isolamento. Preservar entradas desconhecidas. A [conferência administrativa](#perda-de-todas-as-guardas-de-áreas-com-nome) não resolve a custódia física. Faltam a prova de contenção no ambiente real e a revisão independente aplicável.

## Formato persistido

O [formato com áreas](../src/queue/tracked.rs) tem versão própria. Aceita UTF-8 canónico com TAB entre campos e LF no fim de cada linha. O máximo é 4 MiB por documento e 8 MiB mais quatro bytes por par. Não gravar este ficheiro no Git.

- Cabeçalho com `biolab-tracked-queue`, versão `1`, plataforma `windows` ou `unix` da leitura, dispositivo da raiz, ID da raiz e número de associações.
- TSV v1 completo, incluindo o seu cabeçalho, até 2 MiB e 10 000 tarefas. A linha `---` separa as associações.
- Uma linha por associação em ordem estritamente crescente de ID. Os oito campos são ID da tarefa, tentativa, nome local `attempt-PID-TEMPO-CONTADOR`, dispositivo e ID da pasta, dispositivo e ID do marcador e tamanho do marcador em bytes. Os três componentes do nome são hexadecimais minúsculos sem zeros redundantes. Os inteiros das colunas são decimais canónicos.
- Nomes únicos, tentativa positiva igual à da tarefa, objetos distintos entre si e da raiz, no mesmo dispositivo. As associações não podem coincidir com os [objetos de armazenamento](#detetar-identidades-repetidas) observados. Cada tarefa em curso ou interrompida exige associação. Uma tarefa em espera nunca a admite. Uma tarefa terminal pode conservá-la até à libertação confirmada. O registo não contém o segredo do marcador, a árvore de processos ou o plano de saídas.

O TSV v1 mantém a API `Queue::open` e o inventário legado `describe-workspaces`. Não se pode inferir retroativamente a associação de pastas antigas a partir de nomes, marcas temporais ou proximidade no disco. Para adotar o novo formato, mantenha a fila antiga no seu percurso original e crie uma fila distinta para novas tarefas.
