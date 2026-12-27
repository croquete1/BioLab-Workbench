# Núcleo Rust — contrato preliminar de referência

## Âmbito
Protótipo isolado da F02.1 que implementa a opção B aprovada no ADR-001: núcleo Rust mínimo. A decisão de arquitetura não conclui, por si só, a aceitação da F01.3 nem seleciona adaptadores. Não importa nem executa motores, modelos ou datasets. Regista tarefas numa fila persistente (secção própria abaixo), mas não as executa nem gere recursos, permissões ou decisões científicas.

## Contrato v1
- Versão de referência: exatamente `1`.
- Identificador: 1–64 bytes ASCII, minúsculas, dígitos e hífen, início/fim alfanumérico; não é caminho de ficheiro.
- SHA-256: exatamente 64 caracteres hexadecimais minúsculos; o marcador composto apenas por zeros é rejeitado. A validação não calcula o digest nem comprova a existência do conteúdo.
- Erros explícitos: versão, identificador ou digest inválido. Os erros de manifesto e comparação preservam a causa tipificada através de std::error::Error::source, distinguindo o lado afetado, a linha e a causa de referência sem incluir a entrada nos diagnósticos. Nenhuma aprovação ou execução decorre da validação.

## Utilização (fixture sem significado biológico)

Num checkout novo, preparar primeiro a toolchain e a cache com `cargo fetch --locked`, quando a rede estiver autorizada. Ver [INSTALL.md](INSTALL.md). Com os componentes disponíveis, executar offline:

```sh
cargo run --locked --offline -- check-reference 1 fixture-1 abcdef0123456789abcdef0123456789abcdef0123456789abcdef0123456789
```

Uma referência com formato válido devolve código 0 e um objeto JSON com `format_valid: true`, `content_verified: false` e `review_verified: false`. Entrada inválida devolve código 2 quando o diagnóstico no stderr é escrito e sincronizado por flush com sucesso. Uma falha de transporte na leitura, escrita ou flush (stdout ou stderr) devolve código 1, sem repetir o diagnóstico. Os testes unitários exercitam falhas de escrita e flush do diagnóstico e falhas de transporte na descrição da fila. Em caso de falha de escrita, podem existir bytes parciais no destino; consumir a resposta apenas se o código de saída for 0. Não lê ficheiros, não acede à rede nem interpreta comandos externos.

## Manifestos de referências (v1)

O comando `check-manifest 1` recebe TSV por stdin: identificador, tabulação e SHA-256, uma referência por linha. Aceita LF e CRLF, com ou sem terminador final. Não admite cabeçalho, linhas vazias, campos adicionais ou identificadores repetidos, mesmo com digest igual. Limites: 65 536 bytes e 256 referências. A biblioteca valida o conjunto integral antes de devolver resultados; a CLI devolve contagem e mantém `content_verified` e `review_verified` falsos. Em caso de erro, não imprime sucesso parcial; os diagnósticos de linha não incluem dados fornecidos. Não lê ficheiros por caminho nem acede à rede. Uma falha de leitura após um prefixo válido continua a devolver código 1 sem resposta de sucesso. A entrada requer EOF (ou atingir o limite); não é um protocolo de execução de tarefas.

## Descrição de manifestos (v1)

O comando `describe-manifest 1` aceita exatamente o mesmo TSV e limites de `check-manifest 1`. A resposta JSON inclui as referências declaradas (identificador e SHA-256), na ordem de entrada, além da contagem. Não modifica a saída de `check-manifest`. A descrição só é produzida depois da validação integral; uma linha inválida, uma versão desconhecida ou um limite excedido não publicam referências parciais. O código de saída e o contrato de I/O são os mesmos: consumir apenas após saída 0. Os campos são serializados a partir dos tipos canónicos validados, não do texto bruto.

Exemplo com fixture sem significado biológico (o TSV entra por stdin):

```text
fixture-1	abcdef0123456789abcdef0123456789abcdef0123456789abcdef0123456789
```

```sh
biolab-core describe-manifest 1
```

```json
{"schema_version":1,"format_valid":true,"reference_count":1,"references":[{"identifier":"fixture-1","sha256":"abcdef0123456789abcdef0123456789abcdef0123456789abcdef0123456789"}],"content_verified":false,"review_verified":false}
```

A apresentação de digests declarados não calcula hashes, não lê ficheiros associados, não confere autorização, não inicia tarefas nem valida resultados. Frente preparatória #11, no âmbito do ROADMAP 0.3. F02.1 continua aberta.

## Comparação de manifestos (v1)

`compare-manifests 1` recebe dois manifestos TSV em stdin, separados por uma linha composta exclusivamente por `---` (LF ou CRLF). Ambos têm de cumprir integralmente o contrato de manifesto; não admite secções vazias. O limite total é 131 077 bytes, mantendo os limites individuais. O resultado distingue referências adicionadas, removidas, alteradas (mesmo identificador, digest diferente) e inalteradas. A ordem das linhas não afeta as contagens. Após validar ambos os manifestos, o núcleo ordena as referências emprestadas in-place e percorre a união em ordem canónica, sem árvore temporária de comparação nem segunda ordenação dos detalhes próprios. A descrição conjunta mantém a ordem de origem do manifesto atual. A fusão compara a ordem uma vez por par enquanto ambos os lados têm entradas; conta e percorre as caudas separadamente. A descrição reserva espaço inicial para o maior dos dois manifestos (limite inferior da união), evitando crescimento desde zero, sem garantir menor pico de memória em todos os casos. Os testes cobrem as 36 combinações de permutações de três referências por lado, a união máxima e os 4096 pares de subconjuntos de seis identificadores, incluindo caudas e fatias internas vazias; o contrato público continua a recusar manifestos vazios. Ganhos reais de tempo e memória por medir. Não infere identidade de conteúdo a partir de identificadores diferentes. Nenhum resultado é emitido quando qualquer secção é inválida. A comparação é de metadados declarados, não de ficheiros, conteúdo, integridade ou revisão; mantém ambos os indicadores de verificação falsos.

## Detalhes da comparação (v1)

`describe-comparison 1` usa o transporte e limites de `compare-manifests 1`. Além das quatro contagens, devolve `entries`: uma entrada por identidade da união dos manifestos (máximo 512), ordenada lexicograficamente pelo identificador canónico, independentemente da ordem de entrada. Cada entrada inclui `identifier`, `state` (`added`, `removed`, `changed`, `unchanged`), `previous_sha256` e `current_sha256`. Um digest ausente é `null`, não um hash nulo ou igual. A classificação é partilhada com o comando de contagens, cuja resposta permanece inalterada. A entrada é validada integralmente antes de construir o relatório; a saída mantém `content_verified` e `review_verified` falsos. Consumir apenas após código 0. Não lê nem compara conteúdo, não calcula hashes, não autoriza operações; preparação técnica F02.1 ainda aberta.

## Descrição conjunta dos manifestos (v1)

`describe-pair 1` recebe o mesmo documento TSV separado por `---` e os mesmos limites de `describe-comparison 1`. Produz um objeto JSON com `schema_version: 1`, `references` (resposta de `describe-manifest 1` para o lado atual, conservando a ordem original) e `comparison` (resposta de `describe-comparison 1`, ordenada canonicamente). Ambos os objetos derivam da mesma leitura e validação integral; não se relê nem se reconstrói o manifesto atual a partir da ordenação das diferenças. Os comandos anteriores conservam os seus contratos. Erro em qualquer lado devolve código 2 e stdout vazio; falhas de transporte devolvem 1. Consumir apenas após código 0. Não calcula hashes, não lê ficheiros associados, não confere autorização nem constitui verificação científica. Ver METADATA.md para compor o envelope A2.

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

Cada mensagem tem um cabeçalho TSV (`campo`, tabulação, `valor`, terminado em LF; CR rejeitado), a linha `---` e depois exatamente `payload_bytes` bytes opacos (podem ser binários e conter `---`). Limites: cabeçalho até 1 024 bytes, payload até 65 536 bytes.

| Mensagem | Campos, na ordem canónica |
|---|---|
| Pedido | `contract` (`1`), `request_id` (1–4 294 967 295, inteiro canónico), `adapter_id`, `adapter_version`, `operation`, `payload_bytes` |
| Resposta | os mesmos cinco primeiros campos, `status` (`ok` ou `rejected`), `payload_bytes` |

Regras fail-closed: o pedido tem de nomear o mesmo `adapter_id` e `adapter_version` do descritor v1 já validado; a única operação v1 é `fixture-echo`, sintética, e qualquer outra é "fora do âmbito"; a resposta tem de repetir `request_id`, adaptador, versão e operação do pedido; `rejected` não leva payload; `ok` em `fixture-echo` devolve exatamente o payload do pedido. São rejeitados com erro tipificado: versão do contrato diferente de 1 (parâmetro ou campo), mensagem ou payload acima do limite (incluindo tamanho declarado excessivo), mensagem vazia, separador em falta, payload truncado em qualquer ponto, bytes depois do payload, cabeçalho inválido (campos trocados, em falta, extra, tabulações, UTF-8 inválido) e respostas que não correspondem ao pedido. Os diagnósticos citam só nomes do esquema, nunca valores nem payload. A validação do comprimento trabalha sobre uma fatia emprestada; a comparação de echo e a recusa de payload em `rejected` antecedem a cópia para a resposta própria. O identificador usa a gramática canónica comum, sem digest fictício. Os testes cobrem o limite de 64 KiB, a fatia original, divergência no último byte e precedência de erros. Não altera o protocolo nem autoriza execução.

Evidência: nove testes unitários com fixtures sem significado biológico (`cargo test --lib exchange`), incluindo ida e volta com payload vazio, binário e no limite, e corte do pedido em todas as posições. Limitações: prova o formato e a correspondência pedido/resposta dentro do processo; não prova transporte entre processos, isolamento, timeouts, cancelamento nem um adaptador real. Esses passos dependem da F02.3 e dos gates aplicáveis. F01.3 e F02.1 continuam abertas.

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

A prova de integração `cargo test --locked --offline --test exchange_log_cli` constrói o envelope com fixtures próprias, testa pares mistos, limites, duplicação, troca e truncamento, e invoca a CLI Rust como processo de teste, não um adaptador. F01.3/F02.1 continuam abertas: o diagnóstico não prova transporte de um adaptador externo, isolamento, recuperação, autorização ou ciência.

## Propriedades de forma canónica (regressão por mutação)

`tests/canonical_properties.rs` gera, em cada parser de texto do núcleo, 20 000 variantes de uma entrada válida, com substituições, inserções, remoções e truncagens. Usa um gerador determinístico com semente fixa, por isso não há dependências nem resultados variáveis no CI. Verifica estas propriedades:

- **Mensagens de adaptador:** um pedido ou uma resposta aceites são byte a byte iguais à serialização canónica do resultado (`encode_request`, `encode_response`).
- **Descritor de adaptador e manifesto:** uma entrada aceite é igual à forma canónica do resultado, depois de normalizar só o que o contrato admite (CRLF e LF final opcional).
- **Manifesto:** `count_manifest` e `parse_manifest` aceitam e recusam exatamente as mesmas entradas, com a mesma contagem.
- **Comparação:** `compare_document`, `describe_document` e `describe_pair` aceitam e recusam as mesmas entradas, com as mesmas contagens, e o número de entradas descritas é igual à soma das contagens.
- **Fila:** um documento aceite por `parse_document` é byte a byte a serialização canónica das tarefas. Numa em cada 20 variantes aceites (contadas entre as aceites), o documento é gravado e aberto. `Queue::open` tem de devolver as tarefas com `running` passado a `interrupted`, e os bytes persistidos têm de ser a serialização desse resultado. Depois de uma segunda abertura, os bytes persistidos ficam inalterados (o teste compara conteúdo, não observa se houve escritas ou renomeações idênticas). Na fixture sem `running`, os bytes persistidos são os gravados. Como as mutações não conseguem formar `running`, há uma segunda fixture com uma tarefa `running` para exercitar a recuperação. Cada fixture recebe 20 000 variantes (40 000 no total para a fila). Os dois testes exigem pelo menos uma abertura, e o segundo exige pelo menos uma recuperação.
- **Diretório temporário dos testes:** o guarda cria um nome exclusivo com `create_dir`, tenta o candidato seguinte em `AlreadyExists` e só remove o que criou. Nunca apaga um caminho preexistente. A regressão trabalha dentro de um diretório pai adquirido pelo mesmo guarda, com um candidato preexistente e uma sentinela preservada, e com limpeza em pânico; se uma asserção falhar, o pai remove tudo. O guarda não protege contra outro processo que apague ou substitua o diretório depois de criado: é um diretório de teste, não uma fronteira de segurança.

Nenhuma entrada pode provocar pânico. Os testes também confirmam que as mutações produzem variantes aceites, e não só recusas. Uma execução local com 1 000 000 de variantes por propriedade passou sem falhas. As mutações são locais e não provam a ausência de erros; verificam as propriedades nas variantes exercitadas.

## Diretório de trabalho exclusivo por tarefa (F02.3, proposta)

Esta proposta local da F02.3 aguarda revisão independente do modelo de contenção. O AGENTS.md exclui o isolamento do regime de manutenção individual. As operações de `src/workspace.rs` tratam do sistema de ficheiros. Não constituem uma sandbox.

- `TaskWorkspace::create` exige uma raiz que seja um diretório real, sem ligações simbólicas ou reparse points. Cria `<raiz>/<tarefa>-<sufixo>` com exclusividade e, em Unix, permissões `0700`. Se já existir, tenta outro sufixo. A [preparação](../src/workspace/creation.rs) guarda o token e as identidades do diretório e do ficheiro `_biolab-owner`. Lê a identidade do marcador diretamente do ficheiro criado com exclusividade. Usa dispositivo e inode em Unix e número de série do volume e índice do ficheiro em Windows.
- Se a abertura exclusiva do marcador falhar, só se tenta remover o diretório identificado e vazio. Depois da abertura, um erro ou pânico só permite limpar se o ficheiro original continuar identificado, for a única entrada e contiver um prefixo exato do token. A entrega exige a escrita completa, sincronização e nova conferência. Um marcador copiado para outro objeto é recusado ainda que o token seja o mesmo. Conservar eventuais restos de identidade incerta. As verificações pressupõem uma raiz estável e não impedem a reutilização posterior de identificadores pelo sistema de ficheiros.
- **Identidade incerta nunca conta como igual:** `output_path`, `collect_outputs` e `finish` (e `Drop`, por melhor esforço) confirmam primeiro que o caminho é um diretório real (sem ligação nem reparse point), que a identidade do diretório coincide (identidade não observável conta como diferente) e que o marcador existe, é um ficheiro regular com uma única ligação física e tem o token esperado (lido até 257 bytes, no máximo). Caso contrário, ou se a observação falhar, os três métodos públicos devolvem `IdentityChanged` e não criam, não recolhem nem apagam nada. Se o diretório já não existir devolvem `Missing`, que `finish` trata como limpeza concluída.
- `output_path` aceita apenas caminhos relativos com até 259 bytes (verificado antes de dividir) e 1 a 4 componentes `[a-z0-9._-]`, sem `.` inicial nem final (o Windows ignora pontos finais), sem nomes reservados do Windows e sem o nome do marcador em qualquer componente; `parse_output_path` (contrato público) e `output_path` aplicam exatamente a mesma regra. Recusa intermédios que não sejam diretórios reais e um destino existente que não seja ficheiro regular (diretório, ligação, reparse point ou ficheiro com mais de uma ligação física, que pode ser o mesmo ficheiro de outro sítio). Em Unix a contagem vem de `nlink`; no Windows, de um handle aberto sem seguir reparse points, que volta a confirmar que a entrada não é um reparse point. Qualquer falha ao observar conta como recusa.
- `collect_outputs` percorre o diretório sem seguir ligações. O marcador na raiz não é devolvido como saída, mas conta como uma entrada visitada em `max_entries`; o mesmo nome noutro nível é recusado (`ForbiddenEntry`). Falha por inteiro perante ligação simbólica, reparse point Windows, ficheiro com mais de uma ligação física, ficheiro especial, nome fora da allowlist, profundidade acima de 4 ou mais entradas visitadas, ficheiros ou bytes do que os limites (soma verificada, sem saturação). Os limites aplicam-se à recolha (trabalho e resultado); **não são quotas de escrita**. Os diagnósticos não citam nomes encontrados.
- `finish` remove o diretório e **devolve** o erro. `Drop` tenta o mesmo **por melhor esforço** em erro ou pânico, sem poder comunicar falhas; nada corre se o processo terminar abruptamente, o que exige uma recuperação à parte (por exemplo a partir da fila da F02.2).

- **Pontos de montagem (pré-condição):** a raiz e o diretório de trabalho não devem conter sistemas de ficheiros montados, incluindo bind mounts. Em Unix, a recolha, `output_path` e a limpeza recusam (`ForbiddenEntry`) qualquer entrada noutro dispositivo (`st_dev`) antes de recolher, escrever ou apagar; a limpeza percorre a árvore antes de `remove_dir_all`, que não promete parar em montagens. Isto **não deteta bind mounts do mesmo dispositivo**, que ficam excluídos só pela pré-condição. No Windows, pastas de montagem de volumes são reparse points e já são recusadas. A política é provada com um dispositivo esperado sintético, sem montar nada.

Os testes de integração de `workspace` incluem 27 comuns, quatro só em Unix e dois só em Windows. Executam-se 31 em Linux e 29 em Windows. Por SO há 15 testes unitários de temporários. Cobrem a preparação, a conservação do marcador, a escrita, o inventário e os limites de bytes, incluindo uma verificação específica de dispositivos em Unix ou handles em Windows. Um substituto com cópia exata do marcador, com o original mantido vivo, é recusado nos dois SO pela identidade observada. Usam conteúdo sintético; as ligações físicas (para um ficheiro exterior e para o marcador) e as junções Windows são fixtures descartáveis no mesmo volume. Os testes de identidade incerta (marcador ausente, alterado ou substituído por diretório; diretório substituto sem marcador; entrada substituída por ficheiro) correm em Windows e Linux e confirmam que os dados ficam intactos. Os testes concorrentes provam criações independentes e exclusivas, não contenção de um processo. Limitações: as verificações são por caminho e **não protegem contra substituição concorrente** (TOCTOU) nem contra um processo com as mesmas permissões que copie o marcador; o token não é segredo; não há isolamento de processos, rede, CPU, RAM ou GPU. Não se promete preservação geral de dados de terceiros, só a recusa de apagar quando a identidade não é confirmada. Os testes de ligações simbólicas e sockets correm só em Unix. A identidade observada (inode ou índice de ficheiro) distingue diretórios substitutos, mas não é proteção contra substituição concorrente entre a verificação e o uso. No Windows, o índice de 64 bits de `GetFileInformationByHandle` é único em NTFS, mas a Microsoft não o garante em ReFS (que usa identificadores de 128 bits). Aí a identidade do diretório fica mais fraca, e o marcador continua a ser exigido. Um ficheiro aberto por outro processo sem partilha não pode ser inspecionado e é recusado (`ForbiddenEntry`): falha fechada. F02.3 continua aberta.

### Saídas declaradas e remoção seletiva

O [plano de saídas](../src/workspace.rs) fixa a quota e até 256 nomes canónicos. Só admite os diretórios necessários para chegar a esses destinos. Nomes repetidos e colisões entre ficheiro e diretório são inválidos em qualquer ordem. `collect_allowed` aceita um subconjunto, pois uma tarefa interrompida pode não ter acabado de escrever. Recusa ficheiros adicionais, diretórios vazios alheios, trocas de tipo, ligações, entradas especiais e excesso de quota. Um plano sem saídas precisa de admitir uma entrada para o marcador.

A [remoção coordenada](../src/workspace/removal.rs) segue estes passos.

1. Verificar a identidade da área e recolher o inventário completo dentro das quotas. Guardar a identidade do marcador, dos ficheiros e dos diretórios, o tipo e o tamanho de cada ficheiro. Uma recusa nesta fase preserva todos os nomes.
2. Antes de retirar cada entrada, conferir novamente a raiz, o marcador, os diretórios ascendentes e a própria entrada. Remover apenas os nomes observados, dos filhos para os pais, sem remoção recursiva. Uma entrada tardia pode bloquear a limpeza mesmo que o plano admitisse esse nome. O marcador sai em último lugar antes do diretório vazio.
3. Confirmar a ausência do caminho sem seguir ligações. A partir do início da remoção, um erro ou pânico pode deixar uma área parcial. A guarda recusa novas saídas, outro inventário e qualquer confirmação de libertação. Preservar os restos para reconciliação.

O dono tem de garantir uma raiz privada e estável, sem montagens internas, escritores concorrentes ou limpeza recursiva por outro dono. Os testes introduzem alterações determinísticas entre a recolha e a remoção. As operações continuam separadas por caminho. Ficam por provar contenção contra substituições concorrentes, quotas físicas de escrita e limpeza após perda da própria guarda. O inventário não verifica o conteúdo científico dos ficheiros.

**Dependência Windows (aprovada pelo proprietário na #122, 2026-12-12):** `winapi-util` =0.1.11 (`Unlicense OR MIT`), só em `cfg(windows)`, com as transitivas `windows-sys` 0.61.2 e `windows-link` 0.2.1 (`MIT OR Apache-2.0`, Microsoft, `rust-version` 1.71). Nenhuma tem script de build. Serve só para ler, a partir de um handle, o número de ligações físicas, os atributos e a identidade do ficheiro, porque a std estável mantém `windows_by_handle` instável e este crate proíbe `unsafe`. O `unsafe` fica confinado à dependência (`GetFileInformationByHandle`). Em Linux nada disto é compilado. O CI descarrega com as checksums do `Cargo.lock` (`cargo fetch --locked`) e corre o resto offline. Um passo falha se o **conjunto de pacotes e versões** de todas as plataformas mudar; não verifica as arestas da árvore nem vulnerabilidades. A auditoria de avisos de segurança continua a ser manual e proporcional, revista a cada alteração de versão.

### Escrita por blocos

O [escritor por tentativa](../src/recovery/output.rs) recebe bytes do supervisor e guarda o ficheiro numa área exclusiva. A API `queue.start_custodied(&expected, root, plan)` devolve a guarda ao observador. O produtor não recebe por esta via um caminho nem um ficheiro aberto. O TSV v1 e o percurso anterior por caminho mantêm-se disponíveis. Para usufruir do limite preventivo, encaminhar todas as saídas desta tentativa pela nova API.

| Operação | Condição e efeito |
|---|---|
| `owner.begin_output(&queue, name, size)` | Exigir a mesma abertura e tarefa em curso, o plano inicial e um destino novo. Reservar a dimensão exata em bytes. Contar ficheiros, marcador e diretórios em falta antes de criar qualquer entrada. |
| `writer.append(&queue, block)` | Aceitar de 1 a 65 536 bytes por bloco, até ao total reservado. Voltar a conferir a tentativa, o inventário e a identidade do ficheiro aberto. O excesso recusa o bloco inteiro. |
| `writer.complete(&queue)` | Conferir de novo a tarefa e o tamanho, sincronizar, fechar e conferir o inventário. Para zero bytes, concluir sem enviar blocos. Devolver apenas o nome relativo e a dimensão. |
| `owner.write_output(&queue, name, data)` | Aplicar os mesmos passos a dados já em memória. Para receber dados de um produtor, preferir os blocos sem acumular toda a saída. |

Cada tentativa tem no máximo uma escrita em curso. A fila fica disponível entre chamadas. O mesmo observador pode interromper uma tentativa sem perturbar a escrita noutra área. As verificações impedem acrescentar dados após cancelamento, troca da abertura ou falha de sincronização da fila. Um ficheiro concluído não altera o estado da tarefa. Não se promete publicação atómica de resultados nem durabilidade depois de uma falha de energia.

O [inventário de escrita](../src/workspace/writing.rs) conserva as identidades desde a criação. Recusa até um destino declarado que surja fora deste percurso. A criação do ficheiro é exclusiva e os diretórios novos são privados na raiz de confiança. Em Unix os modos pedidos são `0700` e `0600`. Em Windows aplicam-se as permissões herdadas da raiz e o handle de escrita só admite partilha para leitura.

Após erro de escrita, abandono ou conclusão curta, a guarda bloqueia novas saídas e a retoma. Se o inventário identificar exatamente o prefixo efetivo, `owner.finish(tree)` pode descartá-lo após confirmação da árvore vazia. Se o prefixo for incerto, preserva-se a pasta. A verificação de nome, tamanho e identidade não deteta alterações de conteúdo do mesmo tamanho no mesmo objeto.

Os [testes por blocos](../tests/recovery/stream.rs) cobrem concorrência entre tarefas, excesso de bytes, truncagem e cancelamento. O limite é lógico e aplica-se apenas aos dados entregues por esta API. Não limita outros processos, blocos de disco ocupados, metadados, rede ou recursos da máquina. A proteção contra trocas concorrentes de caminhos continua dependente de isolamento externo.

## Fila persistente de tarefas (F02.2, primeira fatia)

`src/queue.rs` guarda tarefas num ficheiro TSV com cabeçalho `biolab-queue<TAB>1` e uma linha por tarefa: `id`, `key` (chave de idempotência), `adapter_id`, `state` e `attempts`. Não executa nada: é o registo de estado que um executor futuro terá de usar.

- **Estados explícitos e transições fechadas:** `queued → running | cancelled`; `running → succeeded | failed | cancelled | interrupted`; `interrupted → queued | cancelled`. `succeeded`, `failed` e `cancelled` são terminais. Qualquer outra transição dá erro tipificado. A API `interrupt(id)` regista uma interrupção conhecida de uma tarefa running sem fechar a fila. `interrupt_batch(&[id, ...])` regista até 10 000 IDs de tarefas running numa única substituição, aceita repetições internas, recusa estados/IDs inválidos antes de escrever e conserva tentativas. Não altera outras tarefas, não confirma nem controla processos reais. A retoma exige uma chamada explícita a `requeue` ou `requeue_batch`. Aplicam-se as mesmas garantias pré/pós-rename do cancelamento em lote.
- **Resultados por tentativa:** `record_attempt_outcome(id, attempt, outcome)` aceita apenas succeeded/failed/interrupted para a tentativa atual de uma tarefa running; uma resposta anterior ou futura é recusada com `StaleAttempt` sem escrever, mesmo que o ID volte a estar running após requeue. O contador é persistido e não aumenta ao registar resultados; só aumenta em start. Os métodos por ID continuam disponíveis para alterações explícitas de metadados, mas não devem receber resultados atrasados. Não autentica a origem, não distingue filas distintas e não confirma execução de processos. Testes cobrem reabertura, tentativas divergentes, estados inválidos e falhas pré/pós-rename.
- **Idempotência:** submeter a mesma chave com o mesmo adaptador devolve a tarefa existente, também depois de reabrir; a mesma chave com outro adaptador é conflito. Chaves e adaptadores seguem as regras canónicas v1.
- **Gravação atómica e durabilidade:** cada mutação é escrita num temporário ao lado do ficheiro, sincronizada (`sync_all`) e colocada por `rename`. Uma falha antes da substituição preserva o estado anterior em memória e no ficheiro; após a substituição, memória e próximo ID acompanham os dados visíveis. Em Unix tenta-se então sincronizar o diretório; no Windows não se efetua essa sincronização pela std. Uma falha nesta última fase devolve `DurabilityUncertain`: a substituição ocorreu, mas a durabilidade não foi confirmada. A instância conserva o bloqueio e recusa todas as novas mutações com `ReopenRequired`, mesmo uma submissão repetida ou um pedido de início sem tarefas. Fechar e reabrir permite reconciliar o conteúdo visível, não comprova durabilidade histórica. A gravação adquire um temporário exclusivo com `create_new`, ao lado da fila, tentando até 128 nomes por PID. Ficheiros, diretórios e links preexistentes são preservados; se todos os nomes estiverem ocupados, devolve erro sem alterar a fila. Temporários antigos não são removidos automaticamente. Após falha de gravação ou substituição, tenta limpar apenas o candidato adquirido. O caminho da fila é convertido em absoluto antes de adquirir o bloqueio, mantendo escrita e libertação do bloqueio no destino original mesmo se o processo mudar de diretório de trabalho. Pressupõe um diretório local de confiança, sem substituição concorrente de caminhos; não constitui isolamento.
- **Retoma em lote.** Após reabrir, usar `queue.requeue_batch(&[9, 2, 9])?` para recolocar as tarefas interrompidas 2 e 9 numa única substituição. O FIFO segue o ID original, incluindo as restantes tarefas em espera. Cada ID repetido tem efeito uma vez. O limite de 10 000 entradas conta repetições. Um lote vazio não grava. Um ID desconhecido, estado incompatível ou tentativa esgotada impede toda a operação. O contador só avança no início seguinte. Uma falha antes da substituição preserva a fila anterior. Uma falha de sincronização posterior mantém o lote visível e exige reabertura antes de nova alteração. Não repetir o pedido sem consultar o estado recuperado.
- **Recuperação:** ao abrir, as tarefas `running` passam a `interrupted` e isso é gravado. Se falhar a sincronização posterior ao `rename`, a abertura devolve `DurabilityUncertain` e liberta o bloqueio, preservando o resultado visível. Uma tarefa interrompida nunca é dada como concluída nem retomada sem pedido explícito. `attempts` conta cada passagem a `running`. A milésima tentativa é válida; depois dela, `requeue` de uma tarefa interrompida devolve `TooManyAttempts` sem alterar memória nem disco. Documentos v1 legados com tarefa `queued` e 1 000 tentativas continuam legíveis e canceláveis: `start_next` devolve o mesmo erro se essa for a primeira tarefa, até cancelamento explícito, sem saltar a ordem de submissão nem alterar estados automaticamente.
- **Fail-closed na leitura:** cabeçalho, número de campos, estados desconhecidos, ids não crescentes ou com zeros à esquerda, chaves repetidas, CRLF, UTF-8 inválido, ausência de `\n` final e tentativas incoerentes rejeitam o ficheiro inteiro, que nunca é reescrito. A leitura do ficheiro é limitada a 2 MiB mais um byte para detetar excesso, independentemente do tamanho observado antes da abertura. A análise de cada linha consulta apenas os campos necessários, sem construir um vetor de separadores; as chaves repetidas são detetadas com `HashSet`. Limites: 10 000 tarefas, 2 MiB, 1 000 tentativas e ids até 2^53 − 1 (exatos como números JSON); esgotado o intervalo, novas submissões dão `Full` e os ids nunca são reutilizados.

- **Custo das mutações:** ids ordenados permitem pesquisa binária, inclusive com lacunas; submissão, transição e recuperação preparam a serialização sem clonar registos existentes: projetam estado/tentativas sobre referências emprestadas, conservando as alocações de identificadores. O cancelamento em lote prepara apenas um conjunto de IDs. A formatação escreve diretamente na String final e a validação de ids usa diretamente a gramática canónica comum, sem criar nem verificar digests auxiliares. O formato v1 e o protocolo de sincronização mantêm-se. A recuperação projeta running para interrupted e aplica a alteração em memória só após rename. Regressões cobrem a fila máxima com estados mistos, recuperação após falha pré-rename e identidade das alocações de strings nas transições. A reescrita integral continua linear; os índices residentes descritos abaixo eliminam as pesquisas lineares de chave e FIFO. Não há garantia de melhoria 10×. Regressões adicionais cobrem ids não contíguos, bytes exatos e falha de durabilidade numa transição.
- **Índices residentes:** o índice de chave para posição evita a pesquisa linear de idempotência; o conjunto ordenado de IDs `queued` preserva FIFO, inclusive após requeue de tarefas antigas. Ambos são reconstruídos na abertura a partir do TSV validado e atualizados após rename, antes da sincronização posterior. Uma falha pré-rename conserva os índices; após rename os índices refletem o estado visível, mesmo que a sincronização falhe. O índice de chaves ocupa memória adicional limitada por MAX_JOBS; ganho real e memória por medir. A reescrita integral permanece. Os lotes só mantêm um índice transitório das chaves novas.
- **Submissão atómica em lote:** `Queue::submit_batch(&[(key, adapter_id), ...])` aceita até 10 000 pedidos e devolve IDs na ordem de entrada. Os índices residente e transitório detetam repetições idempotentes e conflitos, inclusive dentro do lote; os limites de tarefas e ID são verificados antes de qualquer escrita. Uma submissão inválida não deixa prefixo persistido nem consome IDs; se houver tarefas novas, todo o lote usa uma única substituição e o protocolo de sincronização existente. Lote vazio ou totalmente idempotente não escreve. Após falha pós-rename, todas as tarefas visíveis ficam registadas e novas mutações são bloqueadas até reabertura; a repetição do lote resolve IDs por idempotência. API de metadados, sem execução, não altera a submissão individual. `queue_batch_baseline_manual` compara 10/100 pedidos individuais com lote equivalente, uma amostra de aquecimento, 31 medidas, ordem alternada e igualdade de bytes fora do cronómetro; não há limiar temporal no CI. Em Windows x86_64, Rust/Cargo 1.100.1, perfil release (18/12/2026), 10 pedidos: individual mediana/p95 49,62/53,00 ms, lote 5,16/5,37 ms; 100: individual 370,39/601,22 ms, lote 3,06/3,60 ms. A medição inclui escrita, sincronização do ficheiro e substituição no diretório temporário NTFS local; os valores descrevem apenas este host.
- **Início FIFO em lote:** `start_batch(limit)` regista até 10 000 tarefas queued em ordem de ID numa única substituição, sem clonar tarefas. Devolve pares (ID, número da tentativa) só após commit confirmado; o consumidor de resultados deve usar `record_attempt_outcome`. Limite zero ou fila vazia não escreve. Se uma tarefa selecionada tiver esgotado as tentativas, recusa todo o lote, sem saltar o bloqueador; um prefixo menor explicitamente pedido continua possível. Uma falha pré-rename conserva tudo; após falha pós-rename, nenhuma lista de inícios é devolvida e a instância exige reabertura/inspeção, com recuperação interrupted das tarefas running. Não inicia processos nem reserva recursos. Redução de N substituições para uma, sem medição de tempo. O início individual mantém o contrato anterior.
- **Cancelamento atómico em lote:** `Queue::cancel_batch(&[id, ...])` valida até 10 000 IDs pela tabela de transições, admite repetições dentro do pedido e recusa estados terminais, tal como o cancelamento individual. Não grava um prefixo se um ID ou estado for inválido. Um lote não vazio válido usa uma única substituição; o lote vazio não escreve. Tentativas, chaves e ordem FIFO são preservadas; após falha pré-rename nada muda, após falha pós-rename o lote visível permanece e a instância exige reabertura e inspeção (não há garantia de repetição idempotente do cancelamento). Não cancela processos reais: só altera metadados. As regressões comparam bytes com cancelamentos individuais, verificam índices e falhas de persistência.
- **Saída abrupta do dono:** os testes de subprocesso exercitam `process::exit` sem Drop e terminação forçada por `Child::kill` depois de uma tarefa running persistida. A contenda é recusada enquanto o dono vive; depois de o SO fechar o handle, reabrir recupera `interrupted`, preserva tentativas e o sidecar, sem remoção manual nem retoma automática. São processos de teste da fila de metadados; não simulam perda de energia nem prova de contenção ou cancelamento de adaptadores.
- **Benchmark manual:** `cargo test --release --locked --offline --test queue -- --ignored --exact queue_baseline_manual --nocapture --test-threads=1`. Filas sintéticas de 100/1 000/9 999 tarefas, uma amostra de aquecimento e 31 medidas por tamanho; mediana e p95 de 1 024 pesquisas, uma submissão e um cancelamento (mutações incluem escrita e sincronização). Criação da fixture, abertura e verificação de equivalência ficam fora da medição. Em Windows x86_64, Rust/Cargo 1.100.1, release (18/12/2026), para 100/1 000/9 999 tarefas, mediana/p95: pesquisa 1,4/1,5; 1,5/2,8; 1,6/1,7 μs; submissão 3,03/3,85; 3,49/3,74; 4,21/5,92 ms; cancelamento 2,98/3,16; 3,13/3,49; 4,02/4,20 ms. É uma amostra local sintética, sem generalização temporal entre sistemas; não há limiar no CI.
- **Transições FIFO e cancelamento em lote (#150):** `cargo test --release --locked --offline --test queue -- --ignored --exact queue_transition_batch_baseline_manual --nocapture --test-threads=1` compara `start_next` repetido com `start_batch`, e `cancel` repetido com `cancel_batch`, para 10/100 tarefas queued. Uma amostra de aquecimento, 31 pares medidos em ordem alternada; preparação, reabertura e comparação de estado/bytes TSV idênticos ficam fora do cronómetro. As chamadas medidas incluem criação do temporário, escrita, sincronização e substituição reais. Em Windows x86_64, Rust/Cargo 1.100.1, release (18/12/2026), 10 tarefas: start individual mediana/p95 52,19/62,71 ms e lote 5,40/6,61 ms; cancelamento individual 52,25/66,75 ms e lote 5,28/6,46 ms. Com 100 tarefas: start individual 342,86/609,46 ms e lote 3,64/4,08 ms; cancelamento individual 338,10/380,96 ms e lote 3,47/5,23 ms. A fixture temporária reside em volume NTFS local; resultados representam apenas este host. Sem limiar temporal em CI.

- **Dono único e recuperação automática do handle (protocolo lateral v2, #156):** `Queue::open` cria `<fila>.lock` exclusivamente ou abre um sidecar existente reconhecido. Mantém um handle exclusivo nativo `File::try_lock` durante a sessão; concorrência devolve `Locked`. A saída normal (incluindo falhas após aquisição) liberta explicitamente o lock antes de fechar o handle. Em Unix, isto evita depender do fecho da última referência à descrição aberta, que pode subsistir temporariamente num fork concorrente antes de exec. Em caso de morte abrupta, o SO liberta o lock quando a última referência é fechada; **o ficheiro não é apagado**. O unlock explícito em Drop é por melhor esforço, com fecho do handle como salvaguarda; não força a remoção de bloqueios alheios. #361 regista a intermitência Linux observada e a regressão determinística com uma referência duplicada; a causa exata das ocorrências no CI não foi comprovada. O marcador exato `biolab-queue-lock<TAB>2<LF>` é escrito pelo criador sob lock, confirmado por sincronização do ficheiro e, em Unix, do diretório. Reaberturas validam o marcador integral sob lock e repetem a sincronização antes de permitir mutações. Um sidecar legado (PID), vazio, parcial, de tamanho excessivo ou versão desconhecida é recusado (`LockNeedsReview`) sem conversão, truncagem ou remoção. A inspeção do tamanho antes de disputar o handle impede que uma abertura concorrente bloqueie o criador durante a janela vazia. Se o processo morrer antes de completar o primeiro marcador, o lote mantém-se conservadoramente bloqueado até reconciliação explícita. A recuperação automática aplica-se a sidecars v2 válidos, não a todos os estados de inicialização.
- **Migração e compatibilidade:** os dados da fila continuam TSV v1, sem conversão. Antes da atualização, encerrar todos os escritores antigos; um sidecar legado residual exige confirmação operacional do dono e decisão de migração, nunca remoção automática baseada em PID/idade. O escritor antigo tenta `create_new` e é recusado pela existência permanente do sidecar v2, inclusive entre sessões. O novo escritor recusa o marcador antigo. Não apagar, renomear, substituir nem restaurar sidecars v2 isoladamente; não fazer downgrade de escritor sobre a mesma fila sem migração deliberada com todos os escritores parados. Nomes de fila com sufixo reservado .lock (incluindo variantes de caixa e sufixos de ponto/espaço) são recusados; no Windows também nomes finais com ponto/espaço ou ':' (fluxos alternativos). Usar um nome estável por fila em diretório local confiável, sem hardlinks, aliases DOS 8.3, fluxos alternativos, manipulação concorrente de caminhos ou partilhas de rede. Links observados no sidecar são recusados; a inspeção por caminho não é proteção contra TOCTOU. Não é sandbox, autorização, exclusão contra escritores não cooperantes ou prova de durabilidade perante perda de energia.
- **Descrição só de leitura:** `describe-queue 1` lê o ficheiro da fila por stdin (até 2 MiB), aplica a mesma validação e devolve as tarefas pela ordem do ficheiro, contagens por estado e os indicadores fixos `execution_authorized` e `review_verified` a `false`. Não abre, não bloqueia e não altera a fila; códigos de saída iguais aos restantes comandos.
- **Consumidor de diagnóstico:** `python -m scripts.queue_summary --input fila-descrita.json --output resumo-fila.json` valida a resposta guardada e projeta contagens, tentativas e esgotamento FIFO sem republicar identidades. `metadata_report --queue` integra o resumo no JSON/HTML/ZIP A2. Não confirma identidade da fila, processos ativos, resultados nem autorização. Contrato e limites em [METADATA.md](METADATA.md); F02.2/F06.3 continuam abertas.

```sh
biolab-core describe-queue 1 < fila.tsv
```

O alvo `queue` tem 48 testes ativos em Linux e 46 em Windows, três auxiliares executados em subprocessos e três medições manuais. O alvo `queue_cli` tem 19 testes. O alvo `recovery` tem 64 em Linux e 63 em Windows. Cobrem reabertura e mudança de diretório, 14 documentos corrompidos, 10 000 tarefas, limites de tentativas, idempotência, conflito entre oito aberturas e preservação do bloqueio e de temporários alheios. As duas provas de ligações simbólicas da fila só correm em Unix. A prova de persistência injeta falhas antes e depois do `rename` e verifica também a memória e os índices FIFO.

O bloqueio só coordena escritores cooperantes sobre o mesmo sidecar estável. A substituição exige o mesmo sistema de ficheiros local. As provas não simulam um corte de energia nem abrangem partilhas de rede.

### Conferência de reabertura

O comando `biolab-core check-queue-recovery 1` lê dois TSV v1 canónicos por stdin. Cada documento tem cabeçalho, linhas terminadas em LF, no máximo 10 000 tarefas e 2 MiB. Entre o LF final do primeiro documento e o cabeçalho seguinte, inserir a linha ASCII `---` terminada em LF. Máximo total de 4 194 308 bytes. Trabalhar sobre cópias guardadas, sem capturar o ficheiro durante uma escrita. Nunca normalizar uma captura truncada.

O núcleo verifica primeiro ambos os documentos. Sobre a primeira lista em memória aplica a mesma função de transformação de estados de `Queue::open`. Exige igualdade integral dos registos, incluindo ordem, ID, chave de idempotência, adaptador e tentativa. Uma tarefa em curso passa a interrompida. As restantes conservam o estado. Isto inclui tarefas canceladas e falhadas. O comando não recebe caminhos, não adquire o bloqueio e não grava dados.

| Código | Interpretação no comando Rust |
|---|---|
| 0 | Projeção compatível. JSON v1 `declared_queue_reopening_check` com número de tarefas, mudanças de `running` para `interrupted`, tentativas, cancelamentos e falhas. |
| 1 | Falha de transporte. Descartar qualquer saída parcial. |
| 2 | Argumentos, versão, limites, separador ou pelo menos um documento inválido. |
| 3 | Documentos válidos com divergência. Diagnóstico genérico em stderr. |

Após `cargo build --locked --offline`, este exemplo Python envia ao binário uma cópia sintética e a projeção prevista. A conversão de CRLF aplica-se exclusivamente à fixture versionada, que pode ter sido convertida pelo Git no checkout Windows.

```python
from pathlib import Path
import subprocess
import sys

binary = Path("target/debug") / ("biolab-core.exe" if sys.platform == "win32" else "biolab-core")
before = Path("tests/fixtures/queue-before-v1.tsv").read_bytes().replace(b"\r\n", b"\n")
after = before.replace(b"\trunning\t", b"\tinterrupted\t")
result = subprocess.run([binary, "check-queue-recovery", "1"],
                        input=before + b"---\n" + after, timeout=10)
raise SystemExit(result.returncode)
```

O [diagnóstico de descrições guardadas](../README.md#5-conferir-a-reabertura-de-uma-fila) aceita o JSON v1 integral de `describe-queue 1` com até 3 MiB por documento. Proteger essas entradas, que incluem chaves e identificadores. Os resultados só contêm agregados. Com `--before` isolado o resultado é `projection`, sem alegar verificação. Com `--after` a saída distingue `consistent` de `divergent`. O diagnóstico separa tarefas em falta, novas, com conflito de identidade, com mais ou menos tentativas e com transição imprevista. Não somar estas categorias. Uma tarefa pode surgir em mais de uma.

Em Python, `--format json` é o formato predefinido e `--format html` acrescenta a apresentação para leitura. `--synthetic` assinala exemplos. `--output` publica exclusivamente num novo destino. `--verify` exige os mesmos argumentos e compara todos os bytes sem abrir a página no navegador. O código 3 acompanha um relatório válido com divergências, mesmo quando reproduzido exatamente. Uma falha de transporte prevalece com 1. Um relatório alterado devolve 2.

A comparação só descreve o intervalo imediato entre a interrupção e a abertura seguinte. Qualquer intervenção posterior, mesmo legítima, pode produzir divergência. Não comprova identidade da fila, cronologia, saída de processos, persistência após perda de energia ou autorização de retoma. A [vista A2](METADATA.md#vista-de-leitura-a2) pode reunir a conferência e os metadados que tenham os mesmos agregados.

### Ciclo de vida observado por tentativa

Para resultados assíncronos usar `record_process_reports(&[ProcessReport { id, attempt, adapter_id, end }])`. Obter o par ID e tentativa em `start_batch` depois da gravação. Conservar a associação com a fila, o adaptador e o handle original. A API confere cada tentativa em running antes de publicar o lote inteiro. Recusa IDs repetidos, desconhecidos, adaptadores trocados e tentativas antigas ou futuras sem gravar um prefixo. Mantém o documento v1 e as operações administrativas anteriores.

| Observação do supervisor | Estado persistido |
|---|---|
| Falha ao criar o processo | failed |
| Saída com sucesso e resposta validada pelo contrato com estado Ok | succeeded |
| Saída sem sucesso, mesmo com resposta Ok | failed |
| Resposta rejeitada, ausente, truncada ou inválida | failed |
| Cancelamento confirmado com estado de saída recolhido | cancelled |
| Interrupção confirmada após atingir o prazo | interrupted |

Antes de pedir cancelamento, conferir `check_process_cancellation(id, attempt, adapter_id)`. Esta leitura não reserva a tarefa. Se o processo já terminou, usar a saída observada. Um pedido pendente ou uma falha de espera não confirmam paragem. Conservar o handle até recolher o estado de saída. A gravação volta a validar a tentativa. Usar `cancel(id)` apenas como alteração administrativa explícita, nunca para uma confirmação assíncrona. A recuperação após perda do proprietário mantém running → interrupted e exige retoma explícita. Confirmar a ausência do processo anterior antes de o substituir.

Prova local com `cargo test --locked --offline --test exchange_process --test queue`. Dois testes adicionais de comunicação usam apenas a fixture Python própria. Cobrem saída 23 com resposta válida, saída zero com resposta truncada, paragem e espera de filhos bloqueados em stdin, prazo monotónico, reabertura e confirmação antiga depois de nova tentativa. A falha de criação e a rejeição são observações sintéticas. Um terceiro teste cobre troca de adaptador, repetição, excesso de entradas, validação antes do cancelamento e falha de escrita sem alterações parciais.

A regressão de morte abrupta liga dois processos de teste por um pipe. O teste conserva os dois handles. Após terminar à força o proprietário da fila, verifica que o trabalhador cooperante recebe EOF, sai com sucesso e é recolhido antes de reabrir a fila em interrupted. O prazo de segurança termina o trabalhador se não sair. Os dois processos são filhos do teste. Não se demonstrou controlo de descendentes arbitrários.

A biblioteca não inicia, sinaliza ou espera processos. A classificação recebe a causa da paragem do supervisor, sem a inferir de um código de saída. Não autentica a origem, não identifica árvores de processos nem deteta filhos órfãos. Uma saída técnica bem-sucedida não valida resultados científicos. A integração de um executor continua sujeita às condições de revisão e isolamento do roadmap.

### F02.2 — Revisão técnica do isolamento de processos

Base b6a6c96, [reserva #534](https://github.com/croquete1/BioLab-Workbench/issues/534). Revisão por agente, não independente. A saída do proprietário liberta o bloqueio da fila. A reabertura converte running em interrupted. Nenhuma destas observações confirma a saída dos descendentes. A nova [prova sintética](../tests/test_process_tree.py) usa uma [fixture fixa](../tests/fixtures/process_tree.py) que cria um descendente e termina com código 37. O descendente sobrevive ao EOF, sinaliza que está ativo e tem vida limitada a 30 segundos. Nenhum PID é persistido na fila.

| Fronteira | Prova e limite |
|---|---|
| Windows | O líder aguarda sinal após associação ao Job Object da sonda existente. Depois da saída do líder, conferir um processo ativo e um handle ainda não sinalizado. Num ensaio, terminar o Job Object, exigir zero processos e conferir o handle. Noutro, fechar o último handle do job com KILL_ON_JOB_CLOSE e observar o fim pelo handle do descendente. O próprio teste não configura AppContainer. |
| Linux | Um intérprete de teste separado recebe o papel de subreaper. Depois de recolher o líder, confirma por waitpid que o órfão é seu filho vivo. Usa pidfd para sinalizar a mesma identidade. O trabalhador ignora TERM. Após KILL, exigir o estado de saída pelo sinal esperado e ausência de filhos por waitpid. Não demonstra confinamento por cgroup nem morte do próprio subreaper. |
| Falha de limpeza | Uma contagem positiva após o prazo Windows tem de devolver erro. A [#537](https://github.com/croquete1/BioLab-Workbench/pull/537) corrigiu a identidade e a verificação de remoção do contentor na sonda Linux em `78e3285`. O desaparecimento da listagem do Docker, por si só, não prova a saída de todos os processos no anfitrião. |

### Supervisão e retoma observada

O [ensaio de perda do supervisor](../tests/fixtures/supervisor_loss.py) mantém um observador exterior, um supervisor, um líder e um trabalhador. Depois de confirmar o líder e o trabalhador vivos, o observador termina à força o supervisor pelo handle original. A prova decorre em duas árvores simultâneas. A segunda tem de continuar viva depois de recolher a primeira.

- **Linux.** O observador e o supervisor descartáveis são subreapers. O observador abre dois pidfds antes da perda, verifica que ainda não é o pai e confirma cada adoção com `waitid(P_PIDFD)`. Só sinaliza filhos seus pelos descritores originais. O trabalhador sobrevive a TERM. Confirmam-se KILL, recolha individual com `waitpid` e ausência de filhos, incluindo zombies. Na falha de observação, o processo de teste só recolhe filhos diretos que lhe pertencem.
- **Windows.** O [supervisor](../tests/fixtures/windows_supervision.py) cria o líder suspenso, verifica a pertença ao Job Object antes de retomar a thread, confirma também o trabalhador e exige dois membros ativos. O observador guarda apenas handles de sincronização dos processos. A perda do último handle do job aciona `KILL_ON_JOB_CLOSE`. Os dois handles têm de ficar sinalizados. A prova separada de terminação explícita exige contagem final zero.
- **Recusas.** A perda do canal de arranque em Linux ou a falha da associação em Windows impedem a entrada na tarefa de teste. Há ainda um prazo monotónico sem pedido de paragem e uma falha real de observação por descritor fechado ou handle inválido. A limpeza de emergência nunca produz uma confirmação positiva.

Na [fila Rust](../src/queue.rs), `interrupted_attempt(id, attempt, adapter_id)` identifica a tentativa interrompida e a abertura em memória. Chamar antes de observar. A referência não mantém o ficheiro bloqueado. Fechar e reabrir a mesma fila invalida as observações anteriores, mesmo com bytes idênticos.

| Entrada de `requeue_observed` | Efeito nos metadados |
|---|---|
| `ProcessesRemaining` ou `Unconfirmed` | Recusar todo o lote. Preservar estados, tentativas e ficheiro. |
| Outra abertura, tentativa antiga, repetição, cancelamento ou limite esgotado | Recusar antes de publicar qualquer prefixo. |
| Todas as observações `ConfirmedEmpty`, atuais e únicas | Recolocar explicitamente na ordem FIFO. Só `start_batch` ou `start_next` incrementa tentativas. |
| Falha de sincronização após substituição | Manter o estado visível, devolver `DurabilityUncertain` e exigir reabertura. |

O TSV v1 e as operações administrativas `requeue` e `requeue_batch` não mudam. Não usar essas operações para respostas assíncronas. A nova API aceita declarações do chamador, não autentica uma observação do SO e não inicia processos. O [teste integrado](../tests/exchange_process.rs) reabre o TSV enquanto a árvore está viva. Só aceita a confirmação exata do observador de teste com saída zero. Uma falha de observação mantém a tentativa 1 interrompida mesmo após nova abertura.

#### Retoma com guarda de temporários

A [API coordenada](../src/recovery.rs) acrescenta uma condição à retoma para tarefas com temporários próprios. É opcional e conserva o TSV v1.

| Operação | Invariante |
|---|---|
| `queue.start_guarded(&expected, root, plan)` | A cópia integral de `Job` tem de coincidir com a primeira tarefa FIFO. Criar uma área exclusiva e conferir o plano antes de registar o arranque. Só entregar a guarda depois da gravação. |
| `area.output_path(relative)` | Recusar nomes fora do plano antes de criar diretórios. O caminho entregue ao supervisor não impõe limites de escrita ao processo. |
| `area.recovery(&queue)` | Antes de observar a saída, conferir o caminho da fila, chave, ID, adaptador, tentativa e estado interrompido. Vincular a observação à abertura atual. A guarda original tem de sobreviver à reabertura. |
| `pending.release(tree)` | Exigir `ConfirmedEmpty` e a [remoção seletiva](#saídas-declaradas-e-remoção-seletiva). Só então produzir uma confirmação opaca em memória. Não gravar na fila. |
| `queue.requeue_released(&[&receipt])` | Conferir o lote inteiro antes de publicar a transição. Rejeitar repetição, cancelamento, troca de abertura e tentativa antiga. Uma falha anterior à substituição permite repetir a gravação. Incerteza posterior exige reabertura e invalida a confirmação. |
| `area.finish(tree)` | Exigir a mesma prova para limpar uma tarefa cancelada, terminada ou esgotada. Não produzir confirmação de retoma. |

Uma falha de criação não consome tentativa. Se a persistência falhar após a substituição, o estado visível pode já ser `running`. Bloquear novas escritas até reabrir. A área ainda não entregue é limpa por melhor esforço. Depois da entrega, abandonar a guarda preserva a área mesmo em pânico ou se a reabertura falhar. Não há adoção automática por caminho. No teste de falha de reabertura, o observador conserva os dois processos de teste vivos enquanto se descarta a guarda. Só o dono exterior da fixture elimina a área após confirmar a saída.

O [ensaio de morte forçada do dono](../tests/queue.rs) cobre a perda da guarda em memória. O processo que a detém escreve uma saída parcial e termina por ordem do teste. O segundo processo recebe o fim do canal e sai. O pai recolhe ambos pelos handles que conserva. A reabertura, o cancelamento e a limpeza da tarefa seguinte na mesma raiz preservam a pasta anterior. A limpeza final pertence exclusivamente à fixture exterior. Continua por resolver a reconciliação autorizada dessa pasta fora do ensaio.

O supervisor de confiança continua responsável pela associação à árvore e pelo valor de `ProcessCleanup`. É possível limpar temporários próprios após um cancelamento concorrente, mas a tarefa cancelada não regressa à fila. A comparação do caminho e dos campos da tarefa pressupõe armazenamento protegido. Nem a origem do TSV nem a autorização para iniciar processos são atestadas pela API.

Reproduzir com o [protocolo nativo](VALIDATION.md#supervisão-nativa-da-fila). Os ensaios usam exclusivamente programas fixos do projeto, sem identificadores de processo ou comandos fornecidos pelo utilizador.

#### Custódia pelo observador

Conservar `CustodiedAttempt` no observador que sobrevive à perda do supervisor. A [prova integrada](../tests/exchange_process.rs) separa a pasta de controlo dos processos da área de saídas. As duas formas de guarda verificam o marcador inicial, a identidade da raiz e a ausência do destino no momento da recolocação. Antes de entregar a guarda, uma falha de arranque só permite remover o marcador original e a pasta vazia.

1. Reabrir a fila e chamar `owner.recovery(&queue)`. Exigir a mesma fila estável, chave, ID, adaptador e tentativa interrompida. Uma escrita incompleta impede obter esta observação.
2. Confirmar a saída de todos os processos associados através dos handles conservados. Só `pending.release(ProcessCleanup::ConfirmedEmpty)` permite remover a área. A chamada consome esta observação. Perda de sinal ou processos vivos mantêm os ficheiros.
3. Usar `queue.requeue_released(&[&receipt])` na abertura observada. A fila volta a validar o lote e a ausência de cada destino. Uma entrada reaparecida, mesmo uma ligação pendente, ou uma raiz já não identificável revogam a confirmação partilhada. Não apagar a nova entrada.
4. Se a fila fechar entre a remoção e a publicação, descartar a confirmação anterior. Só a guarda em custódia permite repetir os passos 1 a 3 após reabertura e nova observação da árvore. Neste caso, confirmar a ausência sob a mesma raiz sem repetir remoções. Um cancelamento, tentativa diferente ou estado já recolocado impedem nova transição.

As [provas de custódia](../tests/recovery/custody.rs) distinguem a perda de uma abertura da perda do próprio observador. A ausência de uma pasta, um marcador ou o conteúdo do TSV não recriam a prova em memória. Se desaparecer também a guarda, preservar a área e não iniciar a tentativa seguinte por este percurso. As operações administrativas do TSV não são um mecanismo de reconciliação de processos.

Após a perda da guarda, `biolab-core describe-workspaces 1 <raiz-local>` produz um inventário de leitura das entradas diretas cujo nome corresponde à convenção de criação do projeto. Examina até 10 000 entradas e lista no máximo 256 candidatos, contando os omitidos. Para cada candidato, só consulta se o diretório e `_biolab-owner` continuam observáveis como objetos regulares; não lê o marcador nem os ficheiros de saída. Entradas sem nome reconhecido são contadas sem publicar o nome ou o caminho.

O resultado marca a amostra, a posse, a ausência de processos, a retoma, a limpeza e a execução como não comprovadas ou não autorizadas. Um marcador presente pode ter sido copiado e não liga a pasta a uma tarefa ou tentativa da fila. A chamada não reabre a fila, não observa processos, não adota nem remove áreas e não cria uma confirmação. É uma pista para revisão humana local, não uma reconciliação. Em caso de omissão, mudança ou observação inconclusiva, conservar os dados.

Para produção, a revisão independente deve cobrir a associação antes da primeira instrução não confiável, a continuidade da supervisão se o proprietário morrer, a terminação de toda a árvore e a prova de ausência de processos antes de libertar recursos ou retomar. Testar falha de captura, perda do supervisor, falha de observação, cancelamento concorrente, timeout e falha de limpeza. Uma observação inconclusiva não autoriza retoma. A API atual só regista metadados. O executor e alterações de isolamento estão fora da vertente A do [roadmap](ROADMAP.md).

#### Fila com áreas registadas

O documento e o bloqueio ficam sempre fora da raiz das áreas. A criação exige dois destinos novos e a reabertura exige o par existente. As [regras para pares incompletos](QUEUE-RECOVERY.md#continuidade-do-armazenamento) aplicam-se à API direta e ao terminal. Cada guarda conserva a identidade do bloqueio e da pasta em que foi criada a fila. A comparação por blocos volta a conferir os bytes antes de aceitar dados e a publicação exige uma nova conferência depois da sincronização. A guarda continua a exigir confirmação da árvore de processos antes de libertar as áreas.

Para novas tarefas, [o formato opcional com áreas registadas](QUEUE-RECOVERY.md) conserva no mesmo documento o estado, a tentativa e os identificadores da pasta e do marcador. A [persistência](../src/queue/storage.rs) recusa documentos alterados por fora da abertura atual. A [conferência](../src/queue/review.rs) usa nomes observados na enumeração da raiz local. A [comparação](../src/queue/diff.rs) identifica os campos divergentes de cada ID mesmo quando as contagens coincidem.

Neste formato, `Queue::start_custodied_batch` prepara o prefixo de uma vez. Para uma libertação individual usar `Queue::release_custodied` e para uma conclusão terminal usar `Queue::finish_custodied`. As chamadas diretas `pending.release` e `owner.finish` continuam disponíveis para o TSV legado. Se a guarda desaparecer, `Queue::cancel_reviewed` permite registar o cancelamento de tarefas interrompidas sem remover áreas. A conferência de uma fotografia atualizada não restaura a guarda.

O [percurso administrativo](QUEUE-RECOVERY.md#decisões-no-terminal) usa `ChangeReview::prepare` para fazer uma leitura protegida pelo bloqueio já existente, sem aplicar a recuperação implícita de `Queue::open_tracked`. A revisão não devolve uma fila com tarefas em curso que possa ser usada para outras operações. `ChangeReview::record` consome a decisão, volta a abrir o ficheiro, reconfere a observação e limita a publicação a uma das duas transições. `check_tracked_cancellation` verifica separadamente duas fotografias. A prova de decisão não é uma confirmação de posse, saída ou limpeza.

#### Retoma em lote sob custódia

Se várias tentativas só puderem regressar juntas à fila, usar [`Queue::recover_custodied`](../src/recovery.rs) em vez de chamar `release` para cada tarefa antes de conhecer os restantes resultados. Manter as guardas originais no observador. O formato TSV v1 não muda.

1. Obter uma observação pendente por guarda com `owner.recovery(&queue)`. Depois de a obter, observar a árvore associada àquela tarefa pelos handles originais. A associação continua a ser responsabilidade do supervisor de confiança.
2. Entregar os pares em `queue.recover_custodied(vec![(first, tree_a), (second, tree_b)])`. A fila exige a mesma abertura, tentativas interrompidas atuais e distintas, dentro do limite de 10 000 tarefas. Qualquer árvore viva ou inconclusiva recusa o lote antes de inspecionar as áreas.
3. Conferir todos os inventários e, para áreas já removidas, confirmar a ausência sob a mesma raiz. Só depois de todos passarem, revalidar cada área durante a remoção e voltar a conferir a ausência de todas antes da gravação única. A ordem dos pares não altera a ordem FIFO. A contagem de tentativas só aumenta no arranque seguinte.

| Momento da falha | Consequência e recuperação |
|---|---|
| Validação inicial | Nenhum ficheiro removido pela chamada. Conservar as guardas e repetir a captura e a observação quando a situação estiver esclarecida. |
| Remoção iniciada | Pode haver áreas já libertadas ou parcialmente removidas. Nenhuma transição na fila. Conservar os restos para reconciliação. A operação não oferece uma transação do sistema de ficheiros. |
| Gravação recusada antes da substituição | A fila conserva as tentativas interrompidas. A guarda original pode confirmar de novo a ausência de uma área integralmente removida depois de nova observação da árvore. |
| Sincronização recusada após substituição | A fila visível pode já incluir o lote inteiro. Bloquear mutações até reabrir e observar o estado persistido. Não repetir a operação por suposição. |

Os [testes do lote](../tests/recovery/batch.rs) simulam também a mudança de abertura entre capturas e a substituição da última saída. A [prova com dois processos](../tests/exchange_process.rs) utiliza dois programas de eco sem descendentes e conserva os dois ficheiros até à confirmação do último processo. Os testes separados de supervisão cobrem árvores com descendentes. A proteção contra escritores concorrentes e a continuidade após perda de todas as guardas permanecem por demonstrar.

#### Seleção de guardas e reconciliação mista

A [seleção em memória](../src/recovery/batch.rs) aplica-se apenas à fila com áreas. Um detentor pode conservar guardas de algumas tentativas e ter perdido outras. Use `queue.inspect_custody(root, &owners)` para confrontar as associações com as guardas disponíveis. O [diagnóstico](../src/recovery/assessment.rs) mostra cada `AttemptId`, o estado atual, a observação da área e a condição da guarda, sem divulgar caminhos. O diagnóstico não altera a fila.

| Condição | Interpretação |
|---|---|
| `NoGuard` | Não foi apresentada guarda desta tentativa. Preservar a associação e os ficheiros. Uma guarda da tentativa anterior não serve. |
| `Running` | Ainda em curso. A operação de recuperação não escolhe o desfecho. |
| `WriteUnconfirmed` | Escrita incompleta ou sem confirmação. Não há retoma. Um descarte posterior exige estado terminal, inventário conferido e nova observação. |
| `AttemptsExhausted` | O limite de tentativas impede a recolocação. Uma eventual decisão de cancelamento é separada. |
| `InconsistentGuard` ou `InventoryUnverified` | A tarefa, a associação, o marcador ou os ficheiros não foram integralmente conferidos. Preservar os restos. |
| `AwaitingObservation` | A guarda admite a preparação da ação indicada. `already_removed` só é verdadeiro se a própria guarda registou a remoção e confirmou a ausência. A observação dos processos continua em falta. |

1. Selecione explicitamente os pares `AttemptId` e `ReconcileAction` com `ReconcileRequest`. `Retry` destina-se a uma interrupção retomável. `Finish` destina-se a uma tarefa terminal. Prepare `queue.prepare_reconciliation(root, &mut owners, &choices)?`. A operação recusa guardas de outra origem, alvos repetidos, ausentes ou incompatíveis. Os índices dos vetores não identificam as tentativas.
2. Opcionalmente, associe `with_history(Some(previous), destination)` ao pedido antes de observar. A seleção determina a linha de reconciliação. O histórico anterior tem de corresponder à abertura atual. Abandonar o pedido não grava nem remove nada.
3. Para cada membro de `batch.requests()` obtenha `batch.begin_observation(request.id)?`. Entregue esse objeto ao observador responsável pela árvore identificada de forma independente. Ele devolve `pending.complete(tree)`. Cada objeto pertence a um único pedido, mesmo entre duas filas com números iguais. Não é serializável pela API. A correlação em memória não comprova que o chamador observou a árvore correta.
4. Entregue todas as respostas a `batch.record(&mut queue, observations)?`. A ordem de chegada é livre. A fila não fica emprestada durante a espera. Outra abertura, uma alteração a qualquer tarefa, uma resposta de outro lote, um duplicado ou uma confirmação em falta impedem a remoção. A nova tentativa de reconciliação exige outro pedido e novas observações.
5. O [núcleo de reconciliação](../src/recovery/reconcile.rs) confere de novo as associações e os inventários. Remove primeiro as áreas das retomas e depois as das tarefas terminais. Confere a ausência de todas e publica uma única projeção da fila. Mantém o FIFO por ID, os contadores, os estados terminais e as ligações alheias. O método direto `Queue::reconcile_custodied` aceita as duas coleções de guardas pendentes quando o chamador já assegura a correlação individual. Os métodos anteriores de um único tipo de operação continuam disponíveis.

Uma falha de remoção do SO deixa a guarda afetada sem prova de remoção, mesmo que o marcador ainda pareça intacto. A [prova nativa](../tests/fixtures/custody_blocked.rs) volta a verificar a outra guarda e permite um novo pedido só para essa tentativa. Se a fila já tiver sido substituída, a confirmação do histórico ainda pode falhar. `BatchError::PublishedWithoutHistory` exige inspeção posterior sem repetir a reconciliação. Também se mantém `DurabilityUncertain` quando a substituição da própria fila carece de confirmação. Consulte o [percurso de recuperação](QUEUE-RECOVERY.md#recuperar-uma-confirmação-em-falta).

O [exemplo compilável](../examples/recovery_history.rs) mostra a operação completa com dados sintéticos e sem produtores. O [ensaio de perda de observadores](../tests/exchange_process/tracked/observer.rs) usa processos de teste fixos. A testemunha adquire descritores de duas identidades conhecidas antes da perda do supervisor e do observador interior. A falha de observação permanece inconclusiva mesmo que o teste acabe por recolher os processos. Perder também as guardas Rust conserva as duas áreas, incluindo a escrita parcial. Nenhum destes ensaios demonstra a contenção de uma árvore arbitrária ou permite adotar uma área órfã.

## Serialização das descrições — redução de alocações temporárias

Os três comandos de descrição constroem a resposta JSON diretamente num buffer `String` após validação integral. A descrição conjunta acrescenta ambos os objetos ao mesmo buffer, sem materializar uma resposta JSON separada para cada lado, vetor de strings por entrada, concatenação intermédia ou strings de digests. O transporte continua a receber a resposta integral antes da escrita; limites, ordem, códigos de saída, campos e bytes do contrato v1 mantêm-se. Esta alteração elimina estruturas temporárias identificadas por inspeção do código; não constitui medição de tempo ou memória, nem otimização de um motor científico.

Dois novos testes confrontam os bytes completos dos três comandos com expectativas independentes: quatro estados numa fixture pequena e união máxima de 512 diferenças/256 referências com identificadores de 64 caracteres e ordens distintas. As provas de I/O e integração Rust/Python anteriores continuam obrigatórias. CI do SHA correspondente exigido; sem dependências adicionais ou execução científica.

## Validação e comparação — referências emprestadas

O parser aplica uma única validação canónica a todas as representações. `check-reference` e `check-adapter` usam as funções públicas `validate_reference` e `validate_descriptor`, sem materializar identificadores ou digests próprios; as APIs de descrição continuam a produzir tipos próprios com o mesmo validador. A CLI de referência não cria um vetor auxiliar de argumentos. `describe-queue` distingue argumentos com codificação inválida de versões não suportadas, tal como os restantes comandos, antes de ler stdin. Não há alteração de limites, formato, autorização ou prova científica; ganho temporal por medir. `check-manifest` conta referências sem criar strings próprias por linha. Enquanto os identificadores forem estritamente crescentes, a deteção de duplicados usa apenas o anterior, sem alocar uma árvore auxiliar. Na primeira inversão, indexa uma única vez o prefixo já validado e mantém a deteção de duplicados em qualquer ordem, incluindo a primeira linha duplicada e a precedência dos erros. O caminho desordenado tem o custo adicional de reler esse prefixo limitado a 256 referências; não altera a ordem de saída nem os limites. Ganhos temporais e custo efetivo do fallback por medir com o mesmo protocolo. As comparações usam fatias da entrada UTF-8 validada para ambos os manifestos. Apenas os resultados públicos que necessitam de posse (descrição de referências e detalhes das diferenças) materializam strings; `describe-pair` conserva a ordem do manifesto atual. A API pública anterior, os limites, a precedência e cadeia de erros e a serialização permanecem iguais. A redução de cópias é estrutural; não foi medido tempo, número efetivo de alocações ou pico de memória. Não é uma otimização de cálculo científico.

## Baseline local de desempenho dos metadados

A prova `tests/metadata_baseline.rs` inclui uma validação determinística da fixture, executada nos testes Rust existentes, e uma medição explicitamente opt-in, omitida por defeito. São três dimensões (1, 64 e 256 referências por manifesto), identificadores sintéticos de 64 caracteres e estados de comparação previstos. O teste confronta as contagens dos caminhos próprios/emprestados e da descrição antes de cronometrar. Sem dados externos, GPU, rede, dependências ou execução de adaptadores.

Para medir numa máquina de desenvolvimento, na raiz do checkout:

```sh
git rev-parse HEAD
rustc --version
cargo test --release --locked --offline --test metadata_baseline -- --ignored --nocapture --test-threads=1
```

Registar o SHA, toolchain, hardware e condições da máquina, sem divulgar informação pessoal. A saída METADATA_BASELINE indica SO, arquitetura, debug_assertions, dimensão, operação, oito aquecimentos, 31 amostras de oito chamadas, mediana e p95 do lote em nanossegundos (dividir por oito para obter o tempo médio por chamada de cada lote). O relógio monotónico mede as chamadas e libertação do resultado, excluindo criação da fixture, validação prévia, ordenação dos tempos e I/O; black_box reduz elisão pelo compilador. Repetir em condições comparáveis e reportar variação, sem impor thresholds temporais no CI.

`count_manifest` e `parse_manifest_len` são duas maneiras de obter a mesma contagem na versão atual; a comparação mede o custo de materialização adicional, não demonstra por si só o ganho histórico da #76. `compare_manifests` e `describe_comparison` têm saídas diferentes e são medidas separadas, não speedup equivalente. Uma comparação antes/depois de SHAs distintos exige o mesmo protocolo, fixture, compilador, perfil e máquina, com APIs equivalentes. Não mede alocações efetivas, memória de pico, energia, throughput científico ou desempenho frente ao Folding@home. Primeira medição release registada abaixo; F02.1 continua aberta.

### Medições registadas — SHA `4d5fde1997b90829bf4fe7598d478a0eee65c457` (2026-12-09)

Protocolo e comando acima, `--locked --offline`, Rust 1.100.1 (`20ddd0171 2026-11-25`), código de saída 0 em todas as execuções. Valores: mediana do lote de oito chamadas em nanossegundos (p95 entre parênteses). Duas execuções seguidas no Windows; uma em Linux.

| Referências | Operação | Windows 11 x86_64, exec. 1 | Windows 11 x86_64, exec. 2 | Linux x86_64 (contentor) |
|---|---|---|---|---|
| 1 | count_manifest | 1 400 (1 500) | 1 400 (1 500) | 1 060 (1 117) |
| 1 | parse_manifest_len | 2 500 (2 500) | 2 500 (2 700) | 1 368 (1 434) |
| 1 | compare_manifests | 4 400 (4 600) | 4 300 (4 500) | 2 716 (2 881) |
| 1 | describe_comparison | 6 400 (6 500) | 5 900 (6 200) | 3 162 (3 321) |
| 64 | count_manifest | 89 400 (112 000) | 89 700 (103 800) | 78 531 (95 759) |
| 64 | parse_manifest_len | 125 900 (127 800) | 125 100 (134 300) | 105 969 (123 719) |
| 64 | compare_manifests | 222 900 (241 900) | 225 100 (235 400) | 181 732 (202 013) |
| 64 | describe_comparison | 292 600 (342 000) | 295 400 (353 700) | 261 179 (317 344) |
| 256 | count_manifest | 398 700 (405 800) | 397 900 (406 700) | 369 760 (402 373) |
| 256 | parse_manifest_len | 549 000 (581 900) | 589 500 (974 600) | 494 046 (511 030) |
| 256 | compare_manifests | 1 024 200 (1 035 000) | 1 038 100 (1 058 500) | 882 265 (900 748) |
| 256 | describe_comparison | 1 745 600 (1 875 900) | 1 722 700 (2 589 200) | 1 219 019 (1 303 132) |

- Windows: máquina de referência do proprietário, Windows 11 Pro 10.0.26200, MSVC, 22 CPUs lógicas e cerca de 32 GiB de RAM observados; configuração compatível com a referência adicional do roadmap, identidade do equipamento não verificada. A resolução do relógio aparenta ser de 100 ns (valores múltiplos de 100). Ausência de outras cargas não confirmada.
- Linux: contentor de desenvolvimento partilhado, 4 CPUs e cerca de 15 GiB visíveis; não é uma máquina de referência e o hardware subjacente é desconhecido.
- Entre as duas execuções Windows, as medianas diferem no máximo cerca de 8 % (describe_comparison, 1 referência; 7 % em parse_manifest_len, 256). Os p95 de 256 referências na segunda execução têm picos (+67 % e +38 %) que não alteram a mediana; atribuição a ruído do sistema não demonstrada.
- `parse_manifest_len` custa cerca de 1,3× a 1,8× `count_manifest` nas três execuções; é o custo da materialização adicional na versão atual, não o ganho histórico da #76. Não comparar Windows e Linux como speedup: máquinas, SO e condições diferem.
- Repetição em condições controladas continua em falta. Não mede alocações, memória de pico ou energia.

### Configuração inicial — SHA `5897121a5df5289ee779dc87efc9e42dbcc0aea4` (2026-12-09)

Desktop de referência inicial (Ryzen 7 5800X, RTX 3070, 16 GiB), Windows 11 Pro 10.0.26300 x86_64, Rust 1.100.1 com host `x86_64-pc-windows-gnu` (sem MSVC instalado; rustup oficial com SHA-256 confrontado com o publicado, instalado com autorização do proprietário). Mesmo comando, perfil release por omissão, duas execuções com código 0. Cerca de 2,2 GB de RAM livre antes de cada execução: havia outras cargas.

| Referências | Operação | Exec. 1 | Exec. 2 |
|---|---|---|---|
| 1 | count_manifest | 2 000 (2 100) | 1 800 (1 800) |
| 1 | parse_manifest_len | 3 400 (3 500) | 3 300 (3 400) |
| 1 | compare_manifests | 6 300 (6 400) | 5 800 (5 900) |
| 1 | describe_comparison | 8 100 (8 200) | 7 700 (7 800) |
| 64 | count_manifest | 110 500 (120 900) | 110 100 (115 700) |
| 64 | parse_manifest_len | 163 200 (183 900) | 164 900 (192 300) |
| 64 | compare_manifests | 279 600 (289 600) | 280 200 (299 300) |
| 64 | describe_comparison | 391 800 (532 400) | 395 400 (425 300) |
| 256 | count_manifest | 509 200 (550 100) | 511 100 (540 000) |
| 256 | parse_manifest_len | 829 800 (940 400) | 847 600 (1 095 700) |
| 256 | compare_manifests | 1 266 200 (1 372 300) | 1 261 800 (1 308 500) |
| 256 | describe_comparison | 2 118 900 (2 283 000) | 2 144 700 (2 337 300) |

As medianas diferem até cerca de 11 % com 1 referência (resolução de 100 ns) e menos de 3 % com 64/256. `parse_manifest_len` custa cerca de 1,5× a 1,8× `count_manifest`. Toolchain GNU, SO, carga e SHA diferem da medição do portátil (MSVC, `4d5fde1`); não comparar as duas máquinas como speedup. `cargo test --locked --offline`: 66 PASS/1 ignorado, apenas com o contorno abaixo.

### Toolchain GNU no Windows com caminho de perfil não ASCII

No desktop acima, o perfil de utilizador tem um carácter não ASCII e a code page ANSI é 1252. Com `x86_64-pc-windows-gnu`, `cargo test`/`cargo build` em perfil debug falharam (código 101, `linking with x86_64-w64-mingw32-gcc failed`; o `ld` não encontrou `crt2.o` num caminho mal codificado, embora o ficheiro exista). O perfil release ligou sem erro. Hipótese não confirmada: o caminho é corrompido quando os argumentos passam por ficheiro de resposta, usado com mais unidades de codegen; caminhos 8.3 não resolveram. Contorno local, sem alterar o repositório: `set CARGO_INCREMENTAL=0`, `set CARGO_PROFILE_DEV_CODEGEN_UNITS=1` e `set CARGO_PROFILE_TEST_CODEGEN_UNITS=1`. Com ele, `cargo test` e `e2e_metadata` passaram. A toolchain MSVC (usada pelo CI) não foi afetada no portátil; instalar Build Tools ou usar um perfil com caminho ASCII são alternativas não testadas aqui.

## Validação
Toolchain de desenvolvimento fixada em 1.100.1 (release estável de 2026-11-27). Por aprovação explícita do proprietário na #156, Cargo.toml passa a declarar `rust-version = "1.89"`, primeira versão estável com File::try_lock. A matriz candidata usa 1.89.0, 1.90.0 (versão intermédia; não existe release 1.89.1) e 1.100.1. Mantém os três conjuntos de build/testes Windows/Ubuntu, Clippy, formatação, provas Python e os nomes dos checks existentes. A alteração substitui o contrato de compatibilidade 1.85, não reutiliza resultados antigos. Cargo.lock e dependências mantêm-se. A instalação de toolchains e cargo fetch --locked podem necessitar de rede; as validações usam --locked --offline. A prova de compatibilidade do novo mínimo requer o CI do SHA candidato.

A [#32](https://github.com/croquete1/BioLab-Workbench/pull/32) validou 1.100.1 e 1.85.1 ([pré-merge 48093297530](https://github.com/croquete1/BioLab-Workbench/actions/runs/48093297530), [pós-merge 48094361840](https://github.com/croquete1/BioLab-Workbench/actions/runs/48094361840), 4/4 PASS). A [#38](https://github.com/croquete1/BioLab-Workbench/pull/38) acrescentou e comprovou a versão mínima 1.85.0: HEAD `27e9914a473cd25f7f8889a95f32e102cbe2a794`, [CI pré-merge 48100368101](https://github.com/croquete1/BioLab-Workbench/actions/runs/48100368101); merge `c5a2d33812e2d30f413629640571f8fb3c1e71c1`, [CI pós-merge 48100850319](https://github.com/croquete1/BioLab-Workbench/actions/runs/48100850319). Ambos 4/4 PASS. Nos logs de cada execução, 44 testes em cada combinação de SO e versão (264 execuções, não testes únicos), build nas três versões e fmt/Clippy na toolchain atual. A prova refere-se aos SHAs identificados; não equivale a uma auditoria de vulnerabilidades nem fecha F02.1.

```sh
# Preparação inicial, apenas se o acesso à rede estiver autorizado:
cargo fetch --locked
cargo fmt --all -- --check
cargo clippy --locked --offline --all-targets -- -D warnings
cargo build --locked --offline
cargo test --locked --offline
rustc +1.90.0 --version
cargo +1.90.0 build --locked --offline
cargo +1.90.0 test --locked --offline
rustc +1.89.0 --version
cargo +1.89.0 build --locked --offline
cargo +1.89.0 test --locked --offline
```

As versões de compatibilidade atuais requerem instalação prévia via `rustup toolchain install 1.90.0 --profile minimal` e `rustup toolchain install 1.89.0 --profile minimal`. O mínimo exato 1.89.0 foi publicado em 2025-08-07 e estabiliza [File::try_lock](https://doc.rust-lang.org/std/fs/struct.File.html#method.try_lock). As provas históricas de 1.85 acima permanecem evidência dos SHAs anteriores, não de compatibilidade da nova implementação. Não prometer melhoria de tempo com a alteração de toolchain.

CI do contrato inicial, commit a2a2b4de9585769a371d6cd59fd639ffe18091aa: [47918923270](https://github.com/croquete1/BioLab-Workbench/actions/runs/47918923270), quatro jobs aprovados, incluindo fmt, Clippy, build e testes Rust em Windows e Ubuntu. O ambiente desta sessão não disponibiliza cargo/rustc; a validação de manifestos passou nos quatro jobs do [run 47919950241](https://github.com/croquete1/BioLab-Workbench/actions/runs/47919950241), commit e72ff4d. A comparação de manifestos passou nos quatro jobs do [run 47920888496](https://github.com/croquete1/BioLab-Workbench/actions/runs/47920888496), commit 483eaf5. A consolidação do tratamento de I/O passou no [run 47921806448](https://github.com/croquete1/BioLab-Workbench/actions/runs/47921806448), commit 1e249c9, com 40 testes Rust aprovados em cada SO, incluindo leitura/escrita/flush e argumentos inválidos. Validação local Rust NOT_RUN. A validação conjunta com o diagnóstico Python e o validador de proveniência passou no [CI 47933602714](https://github.com/croquete1/BioLab-Workbench/actions/runs/47933602714), SHA 6f955e3721d1b076de6e4178a79b6d924714bb15: 40 testes Rust por SO, fmt, Clippy e build aprovados. A prova refere-se a esse SHA; o CI do lote documental é independente. F02.1 permanece aberta: faltam contrato de adaptador, integração do inventário, decisão arquitetural, gates anteriores, revisão independente e validação pós-merge.

Lote F02.1 — cadeia de erros da biblioteca e falhas de transporte: quatro regressões acrescentadas, incluindo ambas as origens da comparação, codificação inválida e falha após prefixo válido. A interface de comandos, versão 1, limites e indicadores de verificação não mudam. CI do primeiro SHA falhou em formatação; a correção `58f4276` passou nos quatro jobs do [run 48054891373](https://github.com/croquete1/BioLab-Workbench/actions/runs/48054891373). Compilador Rust indisponível localmente.

CI do primeiro SHA do lote `ba7a3ac` ([48054694787](https://github.com/croquete1/BioLab-Workbench/actions/runs/48054694787)): fmt falhou nos dois SO antes dos restantes gates Rust. Corrigidas as duas diferenças de formatação indicadas nos logs; o novo SHA requer validação própria.

## ADR-001 — Núcleo mínimo ou fork integral

**Critério:** F01.3. **Estado:** opção B aprovada pelo proprietário em regime F01 assistido, 2026-12-10, com base na [revisão técnica por agente — não independente](F01-REVIEW.md) ([#111](https://github.com/croquete1/BioLab-Workbench/pull/111), merge `12c4bf35a789c68e9515c8802929785991b009a2`). A opção A (fork integral DrugClaw) fica rejeitada. Não é revisão científica independente nem parecer jurídico, e fica sujeita a revisão posterior quando houver revisor elegível. **Data da proposta:** 2026-12-08.

### Contexto e evidência disponível

- DrugClaw: [Cargo.toml no SHA fixado](https://github.com/DrugClaw/DrugClaw/blob/960a6e0e5935533099dcd1774f6d1280e7d59d55/Cargo.toml), blob Git `76f83c5f718d7aa7d70d7d13f2804a59c95830a1`. O manifesto raiz declara sete crates internas além do pacote raiz; declara também clientes de comunicação, HTTP/TLS, armazenamento e observabilidade. As features por defeito vazias não tornam opcionais essas dependências diretas. Esta observação não prova comportamento em execução, tráfego de rede ou vulnerabilidades.
- Protótipo próprio: [Cargo.toml](https://github.com/croquete1/BioLab-Workbench/blob/61242a28b3d6ec97d3295967dad92c617879ded8/Cargo.toml), [Cargo.lock](https://github.com/croquete1/BioLab-Workbench/blob/61242a28b3d6ec97d3295967dad92c617879ded8/Cargo.lock) e toolchain 1.85.1. O manifesto não declara crates de terceiros; o lockfile contém apenas o pacote biolab-core. [CI 48055672786](https://github.com/croquete1/BioLab-Workbench/actions/runs/48055672786): quatro jobs aprovados, incluindo formatação, Clippy, build e testes do protótipo em Windows e Ubuntu. Não constitui prova de instalação em máquinas de utilizadores, isolamento ou integração de adaptadores.
- A comparação reutiliza a fotografia documental e os testes existentes. Não foi compilado, instalado ou executado código DrugClaw; não foram incorporados componentes externos.

### Alternativas

| Aspeto | A — fork integral DrugClaw | B — núcleo Rust mínimo próprio |
|---|---|---|
| Superfície declarada | Runtime mais abrangente, com dependências de comunicação e serviços; fronteiras por verificar | CLI de metadados limitada; sem crates de terceiros nesta fotografia |
| Manutenção | Potencial reutilização de componentes, mas divergência do fork e atualizações transitivas por medir | Manutenção direta do código próprio; custo de implementar o que falta ainda não medido |
| Licença | Documento principal Apache-2.0; componentes e dependências por rever | Manutenção da licença original autorizada; ausência atual de crates externas não dispensa auditoria futura |
| Windows/Linux | NOT_RUN para o candidato fixado | PASS de CI do protótipo de metadados, não de produto completo |
| Operação offline e custos | Não demonstrados; não inferir a partir do manifesto | Build/testes Cargo offline observados em CI; instalação da toolchain pode exigir rede; custo total não medido |
| Isolamento, consentimento e quotas | Não demonstrados | Não implementados no protótipo; nenhum comando de execução de adaptadores |
| Contrato de integração | Não demonstrado | Referências, manifestos, comparação e descritor declarativo v1; contrato de mensagens v1 comprovado por seis testes de processo com fixture sintética na #457, sem executar upstreams |

### Evidência complementar de resolução (2026-12-08)

A leitura estática dos lockfiles de raiz acrescenta uma medida de dimensão declarada, não uma comparação de execução: DrugClaw tem 595 blocos de pacote (587 com origem no registo e checksum declarado; oito sem source); o lockfile do protótipo na base `e638bd048` tem apenas biolab-core. Ver blobs e limites em [UPSTREAMS.md](UPSTREAMS.md#conteúdo-e-âmbito-dos-lockfiles--2026-12-08). O conjunto de dependências realmente ativo, as obrigações de licença e o custo de manutenção permanecem por medir; por isso, a decisão B não afirma equivalência funcional ou menor custo total.

### Decisão registada

O proprietário aprovou a opção B e rejeitou o fork integral A no regime F01 assistido (#111, decisão registada no SHA então revisto). O núcleo mínimo é a arquitetura escolhida para a base do produto; isto não afirma melhor desempenho, menor custo total de manutenção ou equivalência funcional com DrugClaw. Reutilização seletiva só pode ser considerada com necessidade demonstrada, direitos confirmados e os gates aplicáveis. A decisão não autoriza execução científica nem seleciona qualquer upstream para integração.

### Condições de decisão final

Usar o [lote consolidado](F01-REVIEW.md) para reconciliar receitas e âmbitos com os resultados por sistema. A escolha B permanece aprovada. A aceitação final da F01.3 continua pendente enquanto não existirem resultados reais elegíveis para comparar com o contrato. Uma decisão de adiar todas as distribuições não satisfaz esta condição.

| Prova residual | Estado | Aceitação exigida |
|---|---|---|
| F00 | Evidência na main | Fundação integrada em `8d80928`, CI pós-merge 2/2 PASS; reconciliação no roadmap desta árvore. Não autoriza execução científica |
| F01.1 | Incompleta | Componentes selecionados e direitos, dependências e riscos auditados |
| F01.2 | NOT_RUN para upstreams | Evidência autorizada de compatibilidade e custos de recursos em Windows/Linux, com ambiente isolado e sem serviços pagos |
| Equivalência do contrato de integração | Seis testes de processo passaram em Windows/Linux nas três toolchains Rust no HEAD `403489e1b1a30e5b8d843611eb732eb3fc2786c9`; CI pré-merge [50633736610](https://github.com/croquete1/BioLab-Workbench/actions/runs/50633736610) e pós-merge [50634379279](https://github.com/croquete1/BioLab-Workbench/actions/runs/50634379279) passaram 8/8; integrado por squash em `d65568204a43de741487b680cc7396376f1d4c4a` | A prova cobre o descritor v1 e ida e volta do protocolo por stdin/stdout, rejeições antes de I/O, respostas truncadas/versão incorreta, saída não zero e stdout excedente com término do fixture. É sintética; não prova isolamento F02.3, autorização, compatibilidade científica ou funcionamento de upstream |
| Revisão do ADR | Aprovação explícita do proprietário em regime F01 assistido (#111) | A escolha arquitetural está registada com justificação, riscos e condições de reabertura; não é revisão independente nem aprovação de execução |
| Fecho do critério/publicação | Pendente | A matriz de aceitação F01 mantém F01.1 e F01.2 abertas; satisfazer os seus gates antes de declarar a fase concluída e atualizar o ROADMAP.md na main |

O [inventário dos perfis x64](F01-DISTRIBUTIONS.md) confirma que o âmbito do ensaio RDKit não fixa NumPy e Pillow. Manter a opção B da #111. As dependências específicas do adaptador ficam fora do núcleo Rust. O contrato sintético não resolve dependências nem concede autorização. Para aceitar a integração, associar a cada sistema o âmbito revisto, o resultado real do ensaio e as medições exigidas na F01.2.

Enquanto F01.1/F01.2 ou os gates de integração aplicáveis estiverem abertos, manter o núcleo no âmbito de metadados e não integrar adaptadores científicos. O replaneamento (#40, ROADMAP.md) permite preparar software próprio autónomo e testes sintéticos sem função de execução. A decisão B é final para a arquitetura-base, mas não representa integração, autorização de adaptadores, equivalência funcional ou fecho da F01.3/F02.1.

## Codec de streams de adaptador (F02.1/F01.3)

`src/exchange_io.rs` acrescenta quatro operações tipificadas: read_request, read_response, write_request e write_response sobre Read/Write fornecidos pelo chamador. Cada stream contém exatamente um frame v1, aceite só após EOF; ler até MAX_FRAME_BYTES + 1, nunca aceitar um prefixo válido após falha de transporte. Antes de escrever, validar versão, campos variáveis e limites antes da serialização, e reutilizar o parser canónico; a resposta tem de corresponder ao pedido. write_all e flush distinguem erros de escrita e de sincronização; os diagnósticos expõem apenas o tipo de erro, não payloads. Uma falha pode deixar um prefixo ou os bytes completos sem flush confirmado: descartar o stream, não repetir nele. O EOF deve ser assegurado pelo futuro chamador; não há framing para múltiplos pedidos num canal persistente, prazos, cancelamento, abertura de processos, rede ou isolamento. Seis testes sintéticos propostos para fragmentação, interrupção, limites, EOF/falha, validação antes de I/O, correspondência e escritas parciais. O contrato científico e a prova de transporte externo autorizada continuam pendentes; F01.3/F02.1 abertas.

**F01.3 — prova de transporte por processo de teste:** `tests/exchange_process.rs` chama `write_request` e `read_response` através de stdin/stdout de `tests/fixtures/adapter-process.py`, iniciado diretamente com Python em modo isolado, sem shell nem dependências adicionais. Seis testes cobrem payload vazio/binário e máximo, rejeição de versão e excesso antes de escrever, resposta truncada ou com versão errada, saída não zero e stdout excedente com término/recolha do fixture. Um watchdog de 10 segundos só protege o fixture de teste; não é garantia de prazo nem de cancelamento do produto. Em Windows local, o teste de processo passou 6/6, Clippy e rustfmt passaram, e as 15 regressões do validador Python passaram. CI [50633736610](https://github.com/croquete1/BioLab-Workbench/actions/runs/50633736610) passou 8/8 no HEAD da PR `403489e1b1a30e5b8d843611eb732eb3fc2786c9`; a PR foi integrada por squash em `d65568204a43de741487b680cc7396376f1d4c4a` e o CI pós-merge [50634379279](https://github.com/croquete1/BioLab-Workbench/actions/runs/50634379279) passou 8/8. Estes testes não provam isolamento, autorização ou compatibilidade científica; F01.3 permanece aberta.

## Diagnóstico quantitativo de requisitos e inventário (F02.1)

```sh
python -m scripts.adapter_resources --adapter descritor.json --inventory inventario.json --format json --output requisitos.json
```

O descritor é a saída declarativa de describe-adapter 1; selecionar inventário v6 ou, explicitamente, --inventory-kind summary para resumo v1. A comparação calcula observado menos pedido em threads ou bytes (MiB multiplicado por 1 048 576), sem arredondar. CPU observável não é substituída pelo total; RAM total/disponível e espaço no diretório de trabalho são apresentados separadamente. Null é desconhecido, não zero. VRAM total por distribuição observada, não somada nem ligada a dispositivos; em backend CPU não se calcula diferença VRAM. O backend, o prazo, a VRAM disponível e a correspondência máquina/volume não são verificados. Não há classificação global, seleção, capacidade física, quota, reserva, admissão ou autorização. O comando aceita --output para publicação exclusiva em filesystem com hard links; stdout permanece disponível. Não contém nomes de dispositivos, caminhos ou identificador/digest do adaptador. Cinco testes candidatos com fixtures próprias, incluindo fronteiras, desconhecidos, coerência, CLI e preservação dos originais. F02.1/F09.1 continuam abertas.

## Publicação exclusiva do inventário e comparação

`hardware_summary` e `hardware_compare` aceitam `--output NOVO_FICHEIRO`, após validação e geração completas, sem alterar a saída binária stdout anterior. Esta opção evita a truncagem antecipada de uma entrada por redireção do shell. Usa o publicador comum de ficheiros novos: escrita e fsync de temporário exclusivo, publicação por hard link no mesmo diretório, sem substituição. Exige sistema de ficheiros com hard links e diretório estável; não constitui isolamento, nem garante persistência da entrada de diretório após corte de energia. Código 1 em falha de transporte/publicação, 2 para documentos inválidos, 0 em sucesso. Não usar redireção para o próprio ficheiro de entrada.

## Validação de lotes sintéticos Rust em streaming (F02.1)

`check-exchange-log 1` passa a usar `exchange_log::check_log_reader` sobre o stream já fornecido. O limite total é o mesmo (MAX_LOG_BYTES + 1 para distinguir excesso), a API de fatia `check_log` mantém-se sem cópia. O percurso de stream reutiliza dois buffers de MAX_FRAME_BYTES (133 120 bytes em conjunto), um descritor de até 4096 bytes, linhas de 64 bytes e leitura/descarga de 8192 bytes; não conserva os até cerca de 4,27 MB (4,07 MiB) do envelope nem payloads anteriores. Estes são limites de buffers do algoritmo, não medição RSS ou latência. Após erro de contrato, continua a consumir até primeira EOF ou excesso global, preservando a precedência de falha de leitura e limite sobre erro interno; após falha de I/O, não tenta ler novamente. A versão é rejeitada antes de leitura. O resultado continua a ser escrito só após validação integral; formato, códigos de saída, campos e flags v1 inalterados. Três regressões candidatas com comparação diferencial para todos os prefixos e mutações unitárias, lote máximo, fragmentação, Interrupted, excesso global, falha tardia e EOF. Nenhuma abertura de processos/canais, rede, execução, isolamento ou garantia de prazo; F01.3/F02.1 abertas.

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

## Publicação exclusiva de diagnósticos de fila e envelopes

`queue_summary`, `queue_compare` e `exchange_log_pack` aceitam `--output NOVO_FICHEIRO` em Windows e Linux. Validam os documentos ou limites de enquadramento antes de publicar, não substituem destinos existentes e conservam stdout sem a opção. O produtor de envelopes não valida a semântica dos frames: a conferência continua no núcleo Rust. O publicador comum requer uma pasta estável com suporte a hard links; sem suporte, falha sem fallback destrutivo. Não usar redireção do shell para entradas. Sem alteração de estado da fila ou execução de adaptadores.

## Catálogo de descritores e matriz declarativa de recursos (F02.1/F09.1)

```sh
biolab-core describe-adapter-catalog 1 < tests/fixtures/adapter-catalog-v1.tsv > catalogo.json
python -m scripts.adapter_catalog --catalog catalogo.json --inventory inventario.json --format json --output matriz.json
```

Usar o primeiro redirecionamento apenas para um destino novo, distinto das entradas. O primeiro comando recebe 1–32 descritores TSV completos v1 separados por uma linha `---` (LF/CRLF). Limite por bloco 4096 bytes; limite global 131227 bytes. Recusa separador inicial/final/repetido, descritores inválidos e identidade declarada (ID, versão numérica) duplicada, mesmo com conteúdo igual. O resultado JSON v1 ordena por ID e pelos três inteiros da versão, não por preferência. A fixture JSON comum é confrontada byte a byte pelo teste da CLI Rust. O consumidor Python valida o catálogo fechado e compara cada descritor com o mesmo inventário v6 guardado (ou `--inventory-kind summary` v1), através da comparação aritmética existente. Não agrega pedidos de adaptadores, não soma VRAM de dispositivos, não substitui desconhecidos por zero e não classifica ou seleciona hardware. A matriz não republica digests, mas conserva ID e versão declarados. JSON/texto e publicação exclusiva; código 0 só para diagnóstico completo, 1 para transporte/publicação, 2 para contrato inválido. Nenhuma operação de localização, instalação, admissão, reserva ou execução. F02.1/F09.1 e gates F01 continuam abertos. Testes candidatos, sem medição de desempenho ou capacidade científica.

A comparação do catálogo reutiliza a projeção de inventário e a distribuição gráfica imutável apenas durante uma chamada. Todos os descritores continuam validados antes da projeção; as APIs públicas mantêm a validação de entradas externas. Os resultados de cada descritor são independentes, sem cache entre chamadas. A redução de validações repetidas é uma contagem estrutural; não é uma medição de latência ou desempenho científico.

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
