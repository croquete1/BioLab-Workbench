# Contrato e descritores de adaptadores

Descritores, mensagens e comparação de requisitos com o inventário. O núcleo só valida metadados declarados e não executa adaptadores científicos. Os manifestos de referências estão em [CORE.md](CORE.md) e a decisão de arquitetura em [ADR-001.md](ADR-001.md).

## Descritor declarativo de adaptador (v1)

Primeira parte do contrato de adaptador exigido pela F02.1: `check-adapter 1` e `describe-adapter 1` recebem por stdin um descritor TSV (`campo`, tabulação, `valor`), com exatamente dez linhas na ordem canónica abaixo. Aceita LF e CRLF, com ou sem terminador final; rejeita CR isolado, linhas vazias, campos repetidos, trocados, desconhecidos ou em falta, conteúdo adicional, espaços, sinais, zeros à esquerda e maiúsculas. Limite: 4 096 bytes. Não há texto livre, para não transportar instruções.

| Campo | Valor aceite | Unidade |
|---|---|---|
| `adapter_id` | Identificador canónico das referências v1 (não é caminho) | — |
| `adapter_version` | `MAJOR.MINOR.PATCH`, inteiros canónicos 0–999 999, sem sufixos | — |
| `backend` | `cpu`, `cuda`, `rocm` ou `sycl` | — |
| `cpu_threads` | 1–1 024 | threads |
| `memory_mib` | 1–1 048 576 | MiB de RAM |
| `vram_mib` | 0 se e só se `backend` = `cpu`; caso contrário 1–1 048 576 | MiB por dispositivo |
| `disk_mib` | 0–16 777 216 | MiB temporários |
| `timeout_s` | 1–604 800 | segundos |
| `network` | apenas `none` (fail-closed em v1) | — |
| `artifact_sha256` | SHA-256 canónico das referências v1 | — |

Os limites são de plausibilidade do formato, não quotas, reservas nem capacidade observada. `describe-adapter` devolve os campos validados e quatro indicadores fixos: `artifact_verified`, `resources_reserved`, `execution_authorized` e `review_verified`, sempre `false`; `check-adapter` devolve apenas a validade e os mesmos indicadores. Os diagnósticos citam linha e nome do campo, nunca o valor fornecido. Códigos de saída e transporte iguais aos restantes comandos (2 entrada inválida com stdout vazio, 1 falha de leitura/escrita). Exemplo com a fixture sem significado biológico:

```sh
biolab-core describe-adapter 1 < tests/fixtures/adapter-descriptor-v1.tsv
```

```json
{"schema_version":1,"format_valid":true,"adapter_id":"fixture-adapter","adapter_version":"1.2.3","backend":"cuda","requirements":{"cpu_threads":4,"memory_mib":2048,"vram_mib":1024,"disk_mib":512,"timeout_s":600},"network":"none","artifact_sha256":"abcdef0123456789abcdef0123456789abcdef0123456789abcdef0123456789","artifact_verified":false,"resources_reserved":false,"execution_authorized":false,"review_verified":false}
```

Limitações: `network none` é uma declaração, não isolamento; o digest não é calculado nem confrontado com qualquer ficheiro; não há comparação com o inventário de hardware, seleção de backend, admissão ou execução. Falta ainda, para a F02.1, o protocolo de invocação, a ligação aos requisitos observados e a prova de contrato com um adaptador real autorizado; esses passos dependem dos gates F01/F02.3 e da revisão aplicável. F02.1 continua aberta.

## Contrato de mensagens de adaptador (v1)

Segunda parte do contrato de integração da opção B do ADR-001: o formato dos pedidos do núcleo a um adaptador externo e das respostas, em `src/exchange.rs`. A biblioteca valida bytes já recebidos: não cria processos, não abre canais, não localiza nem executa adaptadores. O comando de diagnóstico offline abaixo reutiliza esta biblioteca sem alterar o contrato das mensagens.

No [percurso com custódia](QUEUE.md#custódia-fora-do-observador), o supervisor só transmite o pedido v1. A tentativa, a correlação local e as guardas nunca integram o frame. O leitor usa a cópia imutável do pedido para classificar a resposta completa. O dono confronta a devolução com o registo em memória e só pode guardar os bytes originais de um eco confirmado. A perda da resposta deixa a tentativa sem recibo. A comparação posterior de mensagens não substitui esse recibo.

Cada mensagem tem um cabeçalho TSV (`campo`, tabulação, `valor`, terminado em LF; CR rejeitado), a linha `---` e depois exatamente `payload_bytes` bytes opacos (podem ser binários e conter `---`). Limites: cabeçalho até 1 024 bytes, payload até 65 536 bytes.

| Mensagem | Campos, na ordem canónica |
|---|---|
| Pedido | `contract` (`1`), `request_id` (1–4 294 967 295, inteiro canónico), `adapter_id`, `adapter_version`, `operation`, `payload_bytes` |
| Resposta | os mesmos cinco primeiros campos, `status` (`ok` ou `rejected`), `payload_bytes` |

Regras fail-closed: o pedido tem de nomear o mesmo `adapter_id` e `adapter_version` do descritor v1 já validado; a única operação v1 é `fixture-echo`, sintética, e qualquer outra é "fora do âmbito"; a resposta tem de repetir `request_id`, adaptador, versão e operação do pedido; `rejected` não leva payload; `ok` em `fixture-echo` devolve exatamente o payload do pedido. São rejeitados com erro tipificado: versão do contrato diferente de 1 (parâmetro ou campo), mensagem ou payload acima do limite (incluindo tamanho declarado excessivo), mensagem vazia, separador em falta, payload truncado em qualquer ponto, bytes depois do payload, cabeçalho inválido (campos trocados, em falta, extra, tabulações, UTF-8 inválido) e respostas que não correspondem ao pedido. Os diagnósticos citam só nomes do esquema, nunca valores nem payload. A validação do comprimento trabalha sobre uma fatia emprestada; a comparação de echo e a recusa de payload em `rejected` antecedem a cópia para a resposta própria. O identificador usa a gramática canónica comum, sem digest fictício. Os testes cobrem o limite de 64 KiB, a fatia original, divergência no último byte e precedência de erros. Não altera o protocolo nem autoriza execução.

Evidência: nove testes unitários com fixtures sem significado biológico (`cargo test --lib exchange`), incluindo ida e volta com payload vazio, binário e no limite, e corte do pedido em todas as posições. Limitações: prova o formato e a correspondência pedido/resposta dentro do processo; não prova transporte entre processos, isolamento, timeouts, cancelamento nem um adaptador real. Esses passos dependem da F02.3 e dos gates aplicáveis. A F02.1 continua aberta.

### Diagnóstico offline de lotes de mensagens

O validador agregado usa vistas emprestadas dos frames já carregados, sem alocar identificadores ou copiar payloads de pedidos/respostas aceites; a API pública que devolve objetos próprios mantém-se. Para 32 pares ok com payload máximo de 65 536 bytes por mensagem, são evitadas 4 194 304 bytes de cópias de payload ao longo do lote (não memória residente simultânea). O envelope original permanece em memória; tempo e RSS por medir. Os mesmos parsers, limites, precedência de erros e comparação integral de bytes continuam a aplicar-se.

`biolab-core check-exchange-log 1` valida um conjunto de mensagens sintéticas guardadas, por stdin binário. Não cria canais, processos ou pedidos, nem executa um adaptador. O envelope v1 contém um descritor único e 1–32 pares de pedidos/respostas `fixture-echo`, sem alteração ao contrato de mensagens existente.

Formato exato, com linhas de enquadramento ASCII terminadas em LF:

```text
biolab-exchange-log<TAB>1<LF>
descriptor_bytes<TAB>N<LF>
pair_count<TAB>P<LF>
[N bytes do descritor]
request_bytes<TAB>R<LF>
response_bytes<TAB>S<LF>
[R bytes do pedido][S bytes da resposta]
... repetir P vezes ...
```

Os parênteses retos e marcadores são explicativos, não fazem parte do envelope. Não acrescentar separadores nem novas linhas entre os blocos: os comprimentos em bytes delimitam tudo, inclusive payloads binários com LF, NUL ou texto semelhante ao enquadramento. Comprimentos decimais canónicos positivos, linhas de até 64 bytes, descritor até 4 096 bytes, mensagens até 66 560 bytes; limite total calculado a partir dos limites existentes (aproximadamente 4,3 MB). IDs de pedido únicos dentro do lote, sem requisito de ordenação. Cada resposta é validada exclusivamente contra o pedido do seu par, incluindo identidade/versão/operação e igualdade dos bytes para ok; rejected tem payload vazio. A validação falha integralmente perante par inválido, truncamento, ID repetido, versão, comprimento ou bytes extra. Não infere identidade real ou cronologia entre lotes.

A saída JSON v1 contém pair_count, ok, rejected e somas de bytes dos payloads de pedidos/respostas (não tamanhos dos frames); transport_verified, artifact_verified, execution_authorized e review_verified são sempre false. Não republica identificadores, digests nem payloads. Erros: 2 para contrato inválido e stdout vazio, 1 para falha de transporte, 0 apenas após resposta completa. Um rejected válido não é erro do validador nem confirmação de falha de processo. Consumir apenas após código 0.

#### Preparar e validar sem construir o envelope manualmente

A ferramenta Python própria produz apenas o enquadramento; não interpreta nem valida a semântica das mensagens. A demonstração fixa permite experimentar o fluxo completo sem preparar ficheiros de mensagens nem executar um adaptador. Após compilar o núcleo com `cargo build --locked --offline`, em Linux:

```sh
python -m scripts.exchange_log_pack --demo --output lote.bin
target/debug/biolab-core check-exchange-log 1 < lote.bin
```

Em Windows cmd.exe, usar `target\\debug\\biolab-core.exe` e a mesma redireção; em PowerShell usar cmd.exe para a saída binária. Confirmar código 0 de cada comando separadamente. A demonstração contém três pares (dois ok, um rejected), incluindo payload binário e vazio, sem dados reais.

Para preparar mensagens próprias sintéticas já guardadas, indicar os caminhos explicitamente; repetir `--pair PEDIDO RESPOSTA` até 32 vezes:

```sh
python -m scripts.exchange_log_pack --descriptor descritor.tsv --pair pedido1.bin resposta1.bin --pair pedido2.bin resposta2.bin --output lote.bin
target/debug/biolab-core check-exchange-log 1 < lote.bin
```

O produtor preserva todos os bytes e a ordem, sem converter CRLF, interpretar payloads ou consultar caminhos indicados nos dados. Aceita apenas ficheiros regulares locais estáveis, com limites por bloco; rejeita argumentos incompatíveis, blocos vazios/excessivos ou falhas de leitura sem publicar um lote parcial. Código 0 do produtor confirma apenas enquadramento e transporte: **a validação integral é feita pelo segundo comando Rust**. O lote bruto contém os dados originais e não deve ser publicado; só o diagnóstico é agregado. Não há proteção contra alterações concorrentes dos ficheiros nem execução de adaptadores. Eliminar apenas o ficheiro descartável próprio depois de utilizado.

A prova de integração `cargo test --locked --offline --test exchange_log_cli` constrói o envelope com fixtures próprias, testa pares mistos, limites, duplicação, troca e truncamento, e invoca a CLI Rust como processo de teste, não um adaptador. A F02.1 continua aberta. O diagnóstico não prova transporte de um adaptador externo, isolamento, recuperação, autorização ou ciência.

## Conferir o descritor de um lote com o catálogo

`describe-exchange-log 1` lê o mesmo envelope binário de `check-exchange-log 1`. O JSON tem `schema_version` igual a 1 e três componentes.

| Componente | Garantia de formato |
| --- | --- |
| `descriptor` | A projeção de `describe-adapter 1` para o descritor que veio no envelope. Inclui os requisitos, o backend, a política de rede declarada e o digest declarado. |
| `summary` | O mesmo agregado de `check-exchange-log 1`. Continua disponível isoladamente para os consumidores antigos. |
| `pairs` | Um a 32 pares pela ordem de entrada. O identificador, operação, estado e dois tamanhos em bytes são visíveis. O conteúdo de pedidos e respostas fica de fora. |

O núcleo compara cada eco com o pedido antes de descartar os bytes. Valida o lote numa passagem e só emite JSON depois de chegar ao fim sem erros. A descrição pode revelar o identificador do adaptador, o digest e atividade interna. Conserve-a em armazenamento privado.

`python -B -m scripts.adapter_catalog --exchange` recebe esta descrição guardada, um catálogo e um inventário ou resumo. Volta a calcular as contagens, exige identificadores distintos, recusa campos extras e exige igualdade de **todos** os campos do descritor com uma entrada do catálogo. Um agregado isolado não contém esta informação. A origem do JSON e o conteúdo dos ecos não podem ser comprovados a partir da projeção.

A saída `declared_adapter_exchange_resources` v1 indica a posição no catálogo a partir de 1, preserva a descrição e compara os requisitos de uma instância com os recursos observados. Não soma pedidos sem conhecer a sua simultaneidade. Os tetos do processo, VRAM por dispositivo e medições opcionais mantêm os limites do diagnóstico individual. As indicações de autorização, execução verificada, origem e reserva continuam negativas. Sem `--exchange` ou `--attempts`, a matriz mantém o formato anterior.

### Uma leitura local para todo o catálogo

`--observe-local` pede explicitamente o [inventário local e os limites do processo](F02.md#comparar-com-esta-máquina). É uma alternativa a `--inventory`. Só o ficheiro guardado recebe `--inventory-kind`. O diagnóstico usa o mesmo produtor que `scripts.hardware_inventory --process-limits` e a mesma validação que uma observação guardada. Em Windows, este produtor inclui a consulta de ecrãs ao sistema. Não há deteção automática de backends nem chamadas a ferramentas de fornecedores para medir cargas. As opções `--nvidia` e `--telemetry` continuam a ler apenas consultas guardadas, independentes da observação local.

O programa valida o catálogo, as mensagens e as consultas opcionais antes de recolher o inventário. Há uma só leitura por invocação. A saída JSON conserva os campos e a versão da comparação com uma fotografia equivalente. Não comprova onde ou quando uma tentativa decorreu. Para voltar a usar a mesma leitura, arquive o inventário original.

Escreva os nomes das opções por extenso. `--exchange -` e `--attempts -` leem um único documento até 16 KiB e exigem fim de entrada confirmado. Para um ficheiro literalmente chamado `-`, indique o caminho absoluto. Um pipe temporariamente sem dados é uma falha de transporte se a leitura não puder terminar. Não há relatório parcial nem substituição de um destino existente.

### Exemplo sintético completo

Na raiz do projeto, com nomes de saída livres, usar Bash ou a Linha de Comandos do Windows para preservar os bytes no redirecionamento. No PowerShell pode executar diretamente os testes indicados abaixo.

```sh
python -B -m scripts.exchange_log_pack --demo --output lote.bin
cargo run --quiet --locked --offline -- describe-exchange-log 1 < lote.bin > lote.json
cargo run --quiet --locked --offline -- describe-adapter-catalog 1 < tests/fixtures/exchange-demo-v1.tsv > catalogo.json
python -B -m scripts.adapter_catalog --catalog catalogo.json --exchange lote.json --inventory tests/fixtures/catalog-observation-1.json --inventory-kind process
```

O exemplo devolve dois ecos, uma recusa e uma comparação. Substituir na terceira linha o catálogo por `tests/fixtures/adapter-catalog-v1.tsv` deve provocar código 2 **na quarta linha**, sem relatório. A entrada de nome, versão e digest iguais declara CUDA e requisitos diferentes. Os dados são fictícios. Para reproduzir os dois casos em temporários exclusivos, incluindo a recusa de substituir uma saída, usar o seguinte.

```sh
cargo build --locked --offline
python -B -m unittest discover -s tests -p e2e_metadata.py -k real_exchange_contract
```

## Conferir as tentativas de uma fila

`biolab-core check-fixture-log 1 fila.tsv` lê de stdin um [lote binário](#diagnóstico-offline-de-lotes-de-mensagens) de `fixture-echo`. A fotografia tem de usar o formato da fila com áreas do mesmo sistema operativo. O ficheiro tem de ser regular, único, com até 4 MiB e fora da raiz de trabalho. O [leitor](../src/queue/history/files.rs) volta a verificar a identidade, o diretório e os bytes do ficheiro depois de ler a última resposta. Não abre a fila para edição, não cria um bloqueio nem converte tarefas em curso.

1. Preparar o envelope com `scripts.exchange_log_pack --descriptor ... --pair ...` usando as mensagens de uma mesma versão e descritor. Incluir apenas pares completos de tentativas atuais, até 32. O `--demo` desse utilitário demonstra o transporte genérico. Os seus IDs não identificam três tarefas da fila.
2. Em Bash ou na Linha de Comandos do Windows, usar `biolab-core check-fixture-log 1 fila.tsv < lote.bin | python -B -m scripts.adapter_catalog --attempts - --catalog catalogo.json --inventory inventario.json`. Para uma observação do grupo, acrescentar `--inventory-kind process`. O [exemplo sem dados externos](F02.md#ver-as-tentativas-e-os-recursos-no-mesmo-relatório) funciona também em PowerShell.
3. Conferir os dois estados de cada linha. O núcleo deriva a tarefa e a tentativa de `(id - 1) × 1000 + tentativa` e exige a mesma identificação do adaptador. Uma recusa exige `failed`. Com um eco válido, tanto `succeeded` como `failed` são possíveis. Uma saída do processo diferente de zero impede o sucesso. Uma tarefa que aguarda, foi interrompida ou cancelada ou ainda está em curso não tem associação final aceite.

A fotografia não contém os bytes originais, o digest do artefacto, a versão do adaptador ou o estado de saída nativo. O relatório `declared_fixture_attempts` v1 identifica a fonte declarada como `saved_log` ou `local_simulation`. Omite chaves, caminhos, nomes das áreas e conteúdo. `area_registered` indica só a associação persistida. A saída da comparação `declared_fixture_attempt_resources` repete a validação de IDs, ordem, estados, campos negativos e descritor integral. As opções `--attempts` e `--exchange` são mutuamente exclusivas. `--attempts` aceita um JSON até 16 KiB, por ficheiro ou por stdin com `-`.

O núcleo devolve 0 para compatibilidade dos documentos, 1 para falha de leitura ou escrita, 2 para formato inválido e 3 para divergência. Não produz um prefixo de relatório se o último par divergir. Um resultado compatível não autentica os ficheiros nem estabelece a origem de um pedido. Guarde todos os documentos numa pasta privada e estável.

Com acesso ao observador original, [`check_recorded_log`](../src/queue/fixture/review.rs) compara ainda o descritor, o estado recebido e todos os bytes do pedido, incluindo pedidos recusados. Exige uma seleção exata das tentativas já publicadas e as guardas ainda em memória. Revalida o armazenamento, a fila e os ficheiros de saída. As mensagens podem chegar fora de ordem. Uma publicação com confirmação incerta não gera um recibo recuperável pelo TSV. A conferência ocorre antes de entregar as guardas à reconciliação e não autoriza qualquer operação.

## Conferir o eco da fila transitória

A [fila de eco](QUEUE.md#eco-com-uma-única-fila) usa um descritor CPU fixado no núcleo. O comando de leitura `check-echo-log 1 fila raiz` confronta o [lote binário](#diagnóstico-offline-de-lotes-de-mensagens) de 1 a 32 pares com a publicação v2 local estabilizada. Feche primeiro o dono da fila. Na fila simples indique a pasta das reservas. Na partilhada indique a pasta que contém `slots` e `delivery`. Conserve a fila, o registo de publicação e os diretórios nas localizações originais, sem os editar.

Para conferir ficheiros privados já existentes em Bash, use uma pasta de trabalho privada e escolha um nome novo para o catálogo. A primeira linha ativa a deteção de falhas na cadeia e impede a substituição de um ficheiro existente por redirecionamento.

```bash
set -o pipefail -o noclobber
biolab-core describe-adapter-catalog 1 < tests/fixtures/adapter-bounded-v1.tsv > catalogo.json &&
biolab-core check-echo-log 1 fila raiz < lote.bin | python -B -m scripts.adapter_catalog --deliveries - --catalog catalogo.json --inventory tests/fixtures/catalog-observation-2.json --inventory-kind process
```

O núcleo confirma a identidade da publicação antes e depois de ler a entrada sem reter o bloqueio durante a leitura. Exige o descritor completo, o pedido fixo de 65 536 bytes por tentativa, a versão atual e respostas compatíveis. Uma recusa implica falha. Um eco válido admite falha por saída não nula só na fila simples. Cancelamentos e interrupções não são pares. Uma divergência no fim invalida o lote inteiro. Os códigos são 0 para compatibilidade, 1 para falha de E/S, 2 para entrada mal formada e 3 para divergência.

O relatório `declared_echo_outcomes` omite chaves, conteúdo e caminhos. Os [percursos de leitura](QUEUE.md#observações-da-entrega) distinguem a informação disponível.

| Origem | O que pode ser confrontado |
| --- | --- |
| `observed_delivery` | Entregas confirmadas pelo dono, incluindo cancelamento. Saída do supervisor e intervalo observado em nanossegundos. Bytes capturados apenas no sucesso. |
| `observed_after_loss` | [Abertura perdida após a continuação](QUEUE.md#interromper-depois-de-enviar-a-continuação). Uma única interrupção observada, ainda que a fila registe outras. Sem captura. |
| `saved_pairs` | Pares completos e estados compatíveis. Os três campos da observação nativa são nulos. Nem pedidos idênticos demonstram a origem. |

A origem `observed_after_loss` exige a versão 2, perfil partilhado, uma só linha, resposta `ok` de 65 536 bytes, saída zero, estado `interrupted` e `captured_bytes` nulo. O campo obrigatório `tree_recheck_ns` fica nulo se a árvore for confirmada à primeira leitura. Se houver nova leitura, verificar a mesma ordem e o mesmo prazo das outras entregas. Rejeitar origens desconhecidas.

**Compatibilidade da entrega.** As observações diretas de `observed_delivery` e os pares guardados conservam a versão 1. Para `observed_delivery` com [nova confirmação da árvore](QUEUE.md#confirmar-a-árvore-depois-da-saída), o relatório e a comparação usam a versão 2. Cada linha acrescenta `tree_recheck_ns`. A leitura direta tem valor nulo. Pelo menos uma linha tem de indicar um intervalo desde a ligação, igual ou superior a `observation_ns` e estritamente inferior ao prazo. Essa linha só admite cancelamento sem resposta com saída 25 ou interrupção de uma entrega com saída zero, sempre sem captura. `deadline_minus_tree_recheck_ns` apresenta a margem por pedido. Os consumidores que só aceitam a versão 1 devem recusar a 2 até atualizarem a leitura. Na API Rust experimental, preencher o novo campo `EchoOutcome::tree_recheck` com `None` para leituras diretas.

A opção `--deliveries` aceita este JSON por ficheiro ou por stdin com `-`, até 16 KiB. Escolha apenas uma entre `--exchange`, `--attempts` e `--deliveries`. O [consumidor](../scripts/echo_outcomes.py) volta a conferir os campos, as versões, a identificação dos pedidos e o [perfil fixado](../tests/fixtures/adapter-bounded-v1.tsv) antes de consultar o inventário. Com `--format json`, a comparação `declared_echo_resources` apresenta diferenças por instância, tetos inferiores ao pedido, margens desconhecidas, ausência explícita de teto local e o prazo menos a observação. O valor `max` de um cgroup não dispensa limites superiores. O intervalo não mede a execução integral. A descrição guardada não autentica o supervisor nem concede autorização. [Exercício com duas entregas](F02.md#ver-o-resultado-da-entrega-limitada).

## Codec de streams de adaptador (F02.1/F01.3)

`src/exchange_io.rs` acrescenta quatro operações tipificadas: read_request, read_response, write_request e write_response sobre Read/Write fornecidos pelo chamador. Cada stream contém exatamente um frame v1, aceite só após EOF; ler até MAX_FRAME_BYTES + 1, nunca aceitar um prefixo válido após falha de transporte. Antes de escrever, validar versão, campos variáveis e limites antes da serialização, e reutilizar o parser canónico; a resposta tem de corresponder ao pedido. write_all e flush distinguem erros de escrita e de sincronização; os diagnósticos expõem apenas o tipo de erro, não payloads. Uma falha pode deixar um prefixo ou os bytes completos sem flush confirmado: descartar o stream, não repetir nele. O EOF deve ser assegurado pelo futuro chamador; não há framing para múltiplos pedidos num canal persistente, prazos, cancelamento, abertura de processos, rede ou isolamento. Seis testes sintéticos propostos para fragmentação, interrupção, limites, EOF/falha, validação antes de I/O, correspondência e escritas parciais. O contrato científico e a prova de transporte externo autorizada continuam pendentes. A F02.1 permanece aberta.

**F01.3 — prova de transporte por processo de teste:** `tests/exchange_process.rs` chama `write_request` e `read_response` através de stdin/stdout de `tests/fixtures/adapter-process.py`, iniciado diretamente com Python em modo isolado, sem shell nem dependências adicionais. Seis testes cobrem payload vazio/binário e máximo, rejeição de versão e excesso antes de escrever, resposta truncada ou com versão errada, saída não zero e stdout excedente com término/recolha do fixture. Um watchdog de 10 segundos só protege o fixture de teste; não é garantia de prazo nem de cancelamento do produto. Em Windows local, o teste de processo passou 6/6, Clippy e rustfmt passaram, e as 15 regressões do validador Python passaram. CI [50633736610](https://github.com/croquete1/BioLab-Workbench/actions/runs/50633736610) passou 8/8 no HEAD da PR `403489e1b1a30e5b8d843611eb732eb3fc2786c9`; a PR foi integrada por squash em `d65568204a43de741487b680cc7396376f1d4c4a` e o CI pós-merge [50634379279](https://github.com/croquete1/BioLab-Workbench/actions/runs/50634379279) passou 8/8. Estes testes não provam isolamento, autorização ou compatibilidade científica. A F01.3 encerrou com a decisão do [ADR-001](ADR-001.md).

## Validação de lotes sintéticos Rust em streaming (F02.1)

`check-exchange-log 1` passa a usar `exchange_log::check_log_reader` sobre o stream já fornecido. O limite total é o mesmo (MAX_LOG_BYTES + 1 para distinguir excesso), a API de fatia `check_log` mantém-se sem cópia. O percurso de stream reutiliza dois buffers de MAX_FRAME_BYTES (133 120 bytes em conjunto), um descritor de até 4096 bytes, linhas de 64 bytes e leitura/descarga de 8192 bytes; não conserva os até cerca de 4,27 MB (4,07 MiB) do envelope nem payloads anteriores. Estes são limites de buffers do algoritmo, não medição RSS ou latência. Após erro de contrato, continua a consumir até primeira EOF ou excesso global, preservando a precedência de falha de leitura e limite sobre erro interno; após falha de I/O, não tenta ler novamente. A versão é rejeitada antes de leitura. O resultado continua a ser escrito só após validação integral; formato, códigos de saída, campos e flags v1 inalterados. Três regressões candidatas com comparação diferencial para todos os prefixos e mutações unitárias, lote máximo, fragmentação, Interrupted, excesso global, falha tardia e EOF. Nenhuma abertura de processos/canais, rede, execução, isolamento ou garantia de prazo. A F02.1 permanece aberta.

## Diagnóstico quantitativo de requisitos e inventário (F02.1)

```sh
python -m scripts.adapter_resources --adapter descritor.json --inventory inventario.json --format json --output requisitos.json
```

O descritor é a saída declarativa de describe-adapter 1; selecionar inventário v6 ou, explicitamente, --inventory-kind summary para resumo v1. A comparação calcula observado menos pedido em threads ou bytes (MiB multiplicado por 1 048 576), sem arredondar. CPU observável não é substituída pelo total; RAM total/disponível e espaço no diretório de trabalho são apresentados separadamente. Null é desconhecido, não zero. VRAM total por distribuição observada, não somada nem ligada a dispositivos; em backend CPU não se calcula diferença VRAM. O backend, o prazo, a VRAM disponível e a correspondência máquina/volume não são verificados. Não há classificação global, seleção, capacidade física, quota, reserva, admissão ou autorização. O comando aceita --output para publicação exclusiva em filesystem com hard links; stdout permanece disponível. Não contém nomes de dispositivos, caminhos ou identificador/digest do adaptador. Cinco testes candidatos com fixtures próprias, incluindo fronteiras, desconhecidos, coerência, CLI e preservação dos originais. F02.1/F09.1 continuam abertas.

## Comparação de VRAM NVIDIA declarada (F02.1/F09.1)

```sh
python -m scripts.adapter_resources --adapter descritor.json --inventory inventario.json --nvidia nvidia.json --format json --output requisitos.json
```

A consulta guardada de nvidia_inventory é validada e reduzida à distribuição de VRAM total, sem endereços PCI, driver ou ordem de dispositivos. A comparação v2 acrescenta `nvidia_vram`, uma distribuição independente do campo `vram` do inventário geral. Nunca combinar os registos, preencher os desconhecidos de uma fonte com a outra, somar memória de dispositivos ou atribuir identidade. Cada diferença é apenas total reportado menos pedido, em bytes; para backend CPU, diferença null. Zero registos observados não equivale a indisponível. Sem consulta NVIDIA o contrato v1 mantém-se. Não confirma VRAM livre, correspondência de máquina, backend, capacidade, admissão ou autorização. Quatro provas candidatas abrangem CLI, versões, estados e percurso A2; sem novas dependências/workflows.

## VRAM livre observada (F02.1/F09.1)

```sh
python -m scripts.adapter_resources --adapter descritor.json --inventory inventario.json --telemetry observacao.json --format json --output requisitos.json
```

A opção lê exclusivamente a observação v1 já guardada de `nvidia_telemetry`; não inicia uma sondagem. A projeção v3 acrescenta distribuição marginal da VRAM livre, com diferenças exatas por valor observado e multiplicidades, sem incluir temperatura, potência, identidades ou relações entre métricas. A fonte pode estar parcial por outra métrica; zero observado não significa desconhecido. Não associar nem somar dispositivos, não substituir o inventário geral ou consulta NVIDIA total, não inferir atualidade, disponibilidade garantida ou compatibilidade. Sem telemetria, v1/v2 inalteradas; a consulta NVIDIA total continua opcional. Nenhuma reserva, seleção, admissão ou execução. F02.1/F09.1 abertas.

## Catálogo de descritores e matriz declarativa de recursos (F02.1/F09.1)

```sh
biolab-core describe-adapter-catalog 1 < tests/fixtures/adapter-catalog-v1.tsv > catalogo.json
python -m scripts.adapter_catalog --catalog catalogo.json --inventory inventario.json --format json --output matriz.json
```

Usar o primeiro redirecionamento apenas para um destino novo, distinto das entradas. O primeiro comando recebe 1–32 descritores TSV completos v1 separados por uma linha `---` (LF/CRLF). Limite por bloco 4096 bytes; limite global 131227 bytes. Recusa separador inicial/final/repetido, descritores inválidos e identidade declarada (ID, versão numérica) duplicada, mesmo com conteúdo igual. O resultado JSON v1 ordena por ID e pelos três inteiros da versão, não por preferência. A fixture JSON comum é confrontada byte a byte pelo teste da CLI Rust. O consumidor Python valida o catálogo fechado e compara cada descritor com o mesmo inventário v6 guardado (ou `--inventory-kind summary` v1), através da comparação aritmética existente. Não agrega pedidos de adaptadores, não soma VRAM de dispositivos, não substitui desconhecidos por zero e não classifica ou seleciona hardware. A matriz não republica digests, mas conserva ID e versão declarados. JSON/texto e publicação exclusiva; código 0 só para diagnóstico completo, 1 para transporte/publicação, 2 para contrato inválido. Nenhuma operação de localização, instalação, admissão, reserva ou execução. F02.1/F09.1 e gates F01 continuam abertos. Testes candidatos, sem medição de desempenho ou capacidade científica.

A comparação do catálogo reutiliza a projeção de inventário e a distribuição gráfica imutável apenas durante uma chamada. Todos os descritores continuam validados antes da projeção; as APIs públicas mantêm a validação de entradas externas. Os resultados de cada descritor são independentes, sem cache entre chamadas. A redução de validações repetidas é uma contagem estrutural; não é uma medição de latência ou desempenho científico.

**Medição isolada (#437/#438, 17/12/2026):** Linux CPython 3.13.5; percurso de catálogo antes/depois reconstruído a partir das funções dos SHAs `1230f14a` e `96c0e5f3`, sem os ramos NVIDIA opcionais (inativos neste percurso), não checkout integral. 21 pares alternados por cenário, mediana por chamada, igualdade de relatório integral e entradas intactas nos oito cenários (1/32 descritores, 1/256 dispositivos, inventário/resumo). Inventário, N=1/G=1: 17,30→10,80 µs; N=1/G=256: 173,13→93,33 µs; N=32/G=1: 453,64→190,46 µs; N=32/G=256: 3238,47→269,91 µs. Resumo, N=32/G=256: 3266,57→278,65 µs. Pico rastreado `tracemalloc` numa chamada N=32/G=256: 176960→126904 bytes. Fixtures sintéticas com quatro tamanhos VRAM, estados conhecidos/desconhecidos e descritores CPU/CUDA. Não é RSS, execução científica, benchmark end-to-end nem prova de velocidade noutro SO. Repetir com checkouts exatos e toolchain autorizada para aceitação temporal; regressão adicional dos limites 32/256 com quatro backends e 205 tamanhos distintos, sem limiar temporal em CI. Não fecha F02.1/F09.1.

**Comparação de revisões Git exatas:** a partir de um checkout confiável que contém a ferramenta, executar `python -B -m scripts.benchmark_adapter_catalog --baseline CAMINHO_BASE --baseline-sha SHA_BASE_COMPLETO --candidate CAMINHO_CANDIDATO --candidate-sha SHA_CANDIDATO_COMPLETO --samples 21`. Usar dois checkouts locais confiáveis, distintos e limpos (não indicar código externo não revisto). O comando verifica HEAD e estado antes/depois, lança a mesma versão Python com `-I -B` em processos separados, alterna a ordem por par, aquece cada cenário e mede a chamada `build` sem incluir arranque/importação/serialização/projeção prévia. Confronta a saída JSON canónica integral em cada par e entradas antes/depois; publica SHA dos resultados, revisões, ambiente, medianas/p95 e máximo dos picos rastreados em chamadas separadas. Oito cenários (1/32 descritores, 1/256 registos, inventário/resumo), quatro backends e dados exclusivamente sintéticos. Não garante integridade contra alterações concorrentes ou código local hostil, não mede RSS, hardware, capacidade científica ou CLI completa. Uma execução local é registada abaixo. Os testes incluem worker real e controlos de alternância, divergência e mutação, sem limiares temporais; a falha histórica da fixture e a validação subsequente são descritas abaixo. Nenhum fecho F02.1/F09.1.

**F09.1 — integridade da comparação Git:** o benchmark recusa entradas do índice ocultas/não regulares, transformações de conteúdo explícitas no índice/worktree (incluindo valores ambíguos), ficheiros ignorados e alterações normais; mantém conversão EOL/CRLF. Usar dois worktrees novos, sem cache local, e `python -B -m scripts.benchmark_adapter_catalog` para não criar bytecode. No CI 50179707957, Git reportou ` M a.py` depois da reescrita manual da fixture CRLF; a fixture passou a materializar o ficheiro e atualizar o índice com `checkout-index`, sem alterar a validação de produção. No HEAD `a43819f3`, CI 50180983134 passou os oito jobs Windows/Linux. Não é garantia contra mutação concorrente ou código hostil; sem novos workflows, dependências ou fecho de critérios.

**Medição em checkouts reais (#438):** Linux x86_64, CPython 3.12.16; base `1230f14a6bc5a7a43908a3c0a3cdfe78a99bd187`, candidato `033f77595a0a0d1a882b79a1456bb5f4163e9134`, 21 pares alternados e oito relatórios integrais iguais. Para 32 descritores e 256 registos, mediana de `build`: inventário 2309,46→182,60 µs, resumo 2168,85→183,76 µs; pico `tracemalloc` máximo 180012→129956 bytes. São dados sintéticos e uma medição local apenas da construção do catálogo, sem RSS, execução científica ou garantia noutros computadores. A aceitação temporal F09.1 continua por demonstrar em hardware de referência.

### Matriz com limites do processo

Para [guardar o resumo do grupo](METADATA.md#limites-do-processo-no-relatório-a2), usar `hardware_summary --process-limits --format json`. Os dois comandos seguintes leem esse resumo. O exemplo usa o catálogo sintético do projeto e o seu primeiro descritor. Escolher ficheiros de saída novos.

```sh
python -B -m scripts.adapter_resources --adapter tests/fixtures/adapter-describe-v1.json --inventory grupo.json --inventory-kind process-summary --format json --output pedido.json
python -B -m scripts.adapter_catalog --catalog tests/fixtures/adapter-catalog-v1.json --inventory grupo.json --inventory-kind process-summary --format json --output matriz.json
```

O primeiro resultado coincide com a primeira `comparison` da matriz. Para ler a observação completa do processo que deu origem ao resumo, usar `--inventory-kind process` e indicar esse ficheiro. As duas representações da mesma observação produzem bytes idênticos. Os comandos não aceitam limites num ficheiro separado do inventário.

| Observações guardadas | Versão da matriz | Versão de cada comparação autónoma |
|---|---|---|
| Inventário v6 ou resumo v1 | 1 | 1 |
| Anterior com `--nvidia` | 2 | 2 |
| Inventário ou resumo com `--telemetry`, com ou sem `--nvidia` | 2 | 3 |
| `process` ou `process-summary`, com qualquer combinação das consultas opcionais | 2 | 4 |

A comparação v4 inclui `process_limits` v1. A memória pedida é convertida de MiB para bytes e subtraída a cada teto numérico aplicável. Por exemplo, com 2 048 MiB pedidos e um teto de 96 MiB no cgroup, a diferença é −2 046 820 352 bytes. Um teto ausente ou `max` fica sem diferença calculada. A taxa de CPU do Job Object continua em unidades de 1/10 000. Apenas o cgroup apresenta a fração entre quota e período.

As opções `--nvidia` e `--telemetry` aceitam as observações originais guardadas por `nvidia_inventory` e `nvidia_telemetry`, respetivamente. As distribuições de VRAM total e livre têm contagens de desconhecidos próprias. Uma leitura de zero permanece zero. Nenhuma linha associa dispositivos entre fontes, infere atualidade ou seleciona equipamento. O catálogo inteiro é recusado se algum descritor ou fonte falhar a validação.

O relatório A2 conserva `process_limits` e `resource_comparison` em secções separadas. A comparação autónoma v4 e a matriz v2 são resultados de consulta. Para verificar um relatório ou ZIP usar `a2_verify` sobre a exportação A2 original.

**Medição isolada (#437/#438, 17/12/2026):** Linux CPython 3.13.5; percurso de catálogo antes/depois reconstruído a partir das funções dos SHAs `1230f14a` e `96c0e5f3`, sem os ramos NVIDIA opcionais (inativos neste percurso), não checkout integral. 21 pares alternados por cenário, mediana por chamada, igualdade de relatório integral e entradas intactas nos oito cenários (1/32 descritores, 1/256 dispositivos, inventário/resumo). Inventário, N=1/G=1: 17,30→10,80 µs; N=1/G=256: 173,13→93,33 µs; N=32/G=1: 453,64→190,46 µs; N=32/G=256: 3238,47→269,91 µs. Resumo, N=32/G=256: 3266,57→278,65 µs. Pico rastreado `tracemalloc` numa chamada N=32/G=256: 176960→126904 bytes. Fixtures sintéticas com quatro tamanhos VRAM, estados conhecidos/desconhecidos e descritores CPU/CUDA. Não é RSS, execução científica, benchmark end-to-end nem prova de velocidade noutro SO. Repetir com checkouts exatos e toolchain autorizada para aceitação temporal; regressão adicional dos limites 32/256 com quatro backends e 205 tamanhos distintos, sem limiar temporal em CI. Não fecha F02.1/F09.1.

**Comparação de revisões Git exatas:** a partir de um checkout confiável que contém a ferramenta, executar `python -B -m scripts.benchmark_adapter_catalog --baseline CAMINHO_BASE --baseline-sha SHA_BASE_COMPLETO --candidate CAMINHO_CANDIDATO --candidate-sha SHA_CANDIDATO_COMPLETO --samples 21`. Usar dois checkouts locais confiáveis, distintos e limpos (não indicar código externo não revisto). O comando verifica HEAD e estado antes/depois, lança a mesma versão Python com `-I -B` em processos separados, alterna a ordem por par, aquece cada cenário e mede a chamada `build` sem incluir arranque/importação/serialização/projeção prévia. Confronta a saída JSON canónica integral em cada par e entradas antes/depois; publica SHA dos resultados, revisões, ambiente, medianas/p95 e máximo dos picos rastreados em chamadas separadas. Oito cenários (1/32 descritores, 1/256 registos, inventário/resumo), quatro backends e dados exclusivamente sintéticos. Não garante integridade contra alterações concorrentes ou código local hostil, não mede RSS, hardware, capacidade científica ou CLI completa. Uma execução local é registada abaixo. Os testes incluem worker real e controlos de alternância, divergência e mutação, sem limiares temporais; a falha histórica da fixture e a validação subsequente são descritas abaixo. Nenhum fecho F02.1/F09.1.

**F09.1 — integridade da comparação Git:** o benchmark recusa entradas do índice ocultas/não regulares, transformações de conteúdo explícitas no índice/worktree (incluindo valores ambíguos), ficheiros ignorados e alterações normais; mantém conversão EOL/CRLF. Usar dois worktrees novos, sem cache local, e `python -B -m scripts.benchmark_adapter_catalog` para não criar bytecode. No CI 50179707957, Git reportou ` M a.py` depois da reescrita manual da fixture CRLF; a fixture passou a materializar o ficheiro e atualizar o índice com `checkout-index`, sem alterar a validação de produção. No HEAD `a43819f3`, CI 50180983134 passou os oito jobs Windows/Linux. Não é garantia contra mutação concorrente ou código hostil; sem novos workflows, dependências ou fecho de critérios.

**Medição em checkouts reais (#438):** Linux x86_64, CPython 3.12.16; base `1230f14a6bc5a7a43908a3c0a3cdfe78a99bd187`, candidato `033f77595a0a0d1a882b79a1456bb5f4163e9134`, 21 pares alternados e oito relatórios integrais iguais. Para 32 descritores e 256 registos, mediana de `build`: inventário 2309,46→182,60 µs, resumo 2168,85→183,76 µs; pico `tracemalloc` máximo 180012→129956 bytes. São dados sintéticos e uma medição local apenas da construção do catálogo, sem RSS, execução científica ou garantia noutros computadores. A aceitação temporal F09.1 continua por demonstrar em hardware de referência.
