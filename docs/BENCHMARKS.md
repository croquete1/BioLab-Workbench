# Medir o desempenho do software

Benchmarks locais com dados sintéticos. Medem o software do projeto e não comprovam capacidade de cálculo nem resultados científicos. As medições já registadas estão no [histórico](HISTORICO.md#evidências-retiradas-dos-guias).

## Suite comparável de benchmarks de software offline (F09.1)

Executar no checkout local, sem novas dependências, em ambiente estável, com o SHA de 40 caracteres obtido pelo operador através de `git rev-parse HEAD`. Substituir SHA_A e SHA_B nos comandos pelos valores reais; o programa não consulta Git nem confirma a correspondência do código com o SHA declarado.

```text
python -m scripts.benchmark_suite run --revision SHA_A --samples 9 > baseline-a.json
python -m scripts.benchmark_suite run --revision SHA_B --samples 9 > baseline-b.json
python -m scripts.benchmark_suite compare baseline-a.json baseline-b.json > comparacao.json
```

A suite fixa `offline-software-v1` reúne os cinco benchmarks existentes: leitura limitada, empacotamento de mensagens sintéticas, comparação de filas, validação de filas e exportação ZIP A2. Executa sequencialmente as 33 cargas da matriz v1 fixada independentemente das predefinições dos produtores, com amostragem comum de 1–31 (9 por defeito), sem aceitar comandos ou caminhos de cargas externos. Cada benchmark confirma equivalência das suas saídas. Relatório JSON limitado a 128 KiB, com versão Python, implementação, SO, arquitetura, SHA declarado e resultados por carga/operação. Sem identificação automática da máquina, inventário bruto, temperatura, GPU, RSS, energia ou prova de capacidade física/científica. Guardar contexto experimental adicional separadamente; não interpretar rótulos iguais como prova da mesma máquina.

A comparação exige versão/matriz/ordem, parâmetros, dimensões observadas, amostragem, métricas e operações compatíveis. Mantém valores anteriores/atuais de cada operação, razão de medianas (anterior / atual, nulo para denominador zero), diferença de pico rastreado e ambos os contextos. Não calcula uma aceleração global, não soma picos, não atribui diferenças exclusivamente ao código. As medições individuais têm âmbitos diferentes; p95 só quando o produtor o disponibiliza. Para mudanças da matriz, versionar a suite em vez de aceitar comparações silenciosas. Relatórios são declarações locais, sem autenticação ou verificação de proveniência. Erro de validação/divergência dá 2; falha de transporte dá 1; não publicar relatório parcial após falha de medição/validação (uma falha de escrita pode deixar bytes parciais). CI testa o comando integral com uma amostra por cada uma das 33 cargas reais, incluindo os limites máximos, grava e compara a saída, além da matriz simulada e rejeições. Não há limiares temporais de desempenho. F09.1 permanece aberta: medições nas máquinas de referência e capacidade real dos backends ainda não demonstradas.

A validação distingue contagens inteiras de medianas (nanosegundos inteiros, ou meio ns para amostragem par); p95 é inteiro e, com uma única amostra, coincide com a mediana. Rejeita valores não finitos, frações impossíveis e dimensões acima dos limites dos formatos. Isto evita também razões infinitas decorrentes de denominadores positivos subnormais. A matriz não se altera quando mudam as listas de dimensões predefinidas dos produtores. Uma alteração do limite ou fragmentação internos do leitor impede a medição sob a versão v1; outras mudanças de metodologia devem ser identificadas e versionadas pelo mantenedor. Igualdade de dimensões não prova identidade de conteúdo ou metodologia entre revisões: a proveniência continua declarada.

## Contexto declarado de sessões de benchmark (F09.1)

Guardar separadamente observações de hardware antes e depois do ensaio com os comandos de inventário já documentados. Associar os três ficheiros apenas após a recolha; o novo consumidor não inicia consultas ou benchmarks. Usar dois inventários v6 ou dois resumos v1 (seleção explícita). Opcionalmente juntar duas respostas guardadas NVIDIA através de `--nvidia-before` e `--nvidia-after`; ambas ou nenhuma.

```text
python -m scripts.benchmark_evidence assemble --benchmark baseline-a.json --before antes.json --after depois.json --inventory-kind inventory > sessao-a.json
python -m scripts.benchmark_evidence verify sessao-a.json
python -m scripts.benchmark_evidence compare sessao-a.json sessao-b.json > diferencas.json
```

A associação valida a suite e as projeções de hardware antes de publicar; omite inventário bruto, nomes de dispositivo, endereços PCI e versões de driver. O documento conserva as 33 cargas, os dois resumos e as observações NVIDIA opcionais, até 256 KiB; limites de entrada por documento permanecem 128 KiB (suite), 1 MiB (inventário), 64 KiB (NVIDIA). A comparação, até 512 KiB, preserva a comparação individual de medições e quatro comparações de observações: dentro de cada sessão e entre as fases anterior/posterior das duas sessões. Desconhecido não é zero. As diferenças de distribuição NVIDIA são multiplicidades de valores reportados, nunca soma de VRAM ou associação física. Não há classificação automática de estabilidade ou explicação causal do desempenho.

A associação é uma declaração do operador: identidade, cronologia, revisão de código, capacidade e causalidade não verificadas. Mesmo observações iguais não comprovam que os recursos estiveram constantes durante o ensaio. Uma observação antes/depois não mede pico de RAM, energia, temperatura ou VRAM disponível durante a carga; não equivale a prova de backend. Guardar os relatórios localmente, pois os agregados também podem ser privados. Verificação confirma estrutura e coerência dos contratos, não autenticidade. Código 0 após saída completa, 2 incoerência, 1 falha de transporte; nenhum relatório parcial após falha declarativa. F09.1 permanece aberta. Testes usam apenas documentos fictícios e o produtor de consulta NVIDIA em memória.

Relatórios legíveis, com as mesmas projeções validadas:

```text
python -m scripts.benchmark_evidence describe sessao-a.json
python -m scripts.benchmark_evidence compare sessao-a.json sessao-b.json --format text
```

A descrição apresenta cada uma das 33 cargas, as operações, mediana, p95 quando disponível e pico rastreado, além da comparação antes/depois. O texto comparativo inclui as duas medições de cada operação, razão de medianas e diferença de pico, bem como as quatro comparações de observações, com rótulos explícitos e sem veredicto global. Mantém o JSON como formato por defeito do comparador. O CI passa a exercitar a suite real integral (uma amostra por carga) até à associação com contexto fictício e aos comandos de apresentação, sem hardware físico nem limiares temporais. Os valores medidos nesse teste são evidência de funcionamento do software, não baseline de referência.

## Matriz de benchmarks v2

```text
python -m scripts.benchmark_suite run --suite offline-software-v2 --revision SHA_A --samples 9 > baseline-v2-a.json
python -m scripts.benchmark_suite run --suite offline-software-v2 --revision SHA_B --samples 9 > baseline-v2-b.json
python -m scripts.benchmark_suite compare baseline-v2-a.json baseline-v2-b.json > comparacao-v2.json
```

A v2 preserva as 33 cargas v1 e agrega 30 casos dos benchmarks já integrados: 18 de correspondência de filas validadas (seis cenários em 1/100/10 000 registos), nove de leitura/decode/validação/correspondência (idênticos, parciais e disjuntos nas mesmas dimensões) e três de conferência integral ZIP A2 (1/32/256 referências por manifesto, até 512 na união). Total: 63 cargas, matriz e ordem fixas, sem derivar das listas predefinidas dos produtores. Não introduz cargas científicas, consultas de hardware ou novas capacidades de execução. A escolha explícita é feita com `--suite`; por compatibilidade, v1 continua por defeito e os relatórios v1 guardados mantêm o contrato anterior. A comparação exige a mesma versão: não trunca, cruza ou inventa resultados em falta. Para comparar revisões com v2, medir as duas com esta matriz. Mantêm-se o limite de 128 KiB, a amostragem comum e as condições de compatibilidade das dimensões observadas.

`benchmark_evidence` aceita v1 e v2, associa observações guardadas sem executar as cargas, e apresenta os rótulos e dimensões dos três novos grupos, indicando a versão v2 nos relatórios legíveis. As comparações de sessões exigem a mesma matriz, tal como a comparação de benchmarks. Os testes preservam o percurso CLI real v1 e exercitam o percurso integral v2 (63 cargas reais, uma amostra por carga), associação com contexto fictício, descrição, comparação, versões incompatíveis e dimensões adulteradas. Não há limiares temporais nem ganho global calculado. F09.1 continua aberta; executar medições nas máquinas de referência só prova o âmbito declarado das cargas de software, não capacidade de backend ou resultados científicos.

## Captura integrada de baseline sintética (F09.1)

Executar explicitamente, numa máquina de referência com o checkout pretendido e sem outras cargas relevantes. No PowerShell 7 ou numa shell Linux com Git e Python disponíveis:

```text
python -m scripts.benchmark_session --revision SHA_DO_CHECKOUT --samples 9 --suite offline-software-v2 > sessao.json
python -m scripts.benchmark_evidence verify sessao.json
python -m scripts.benchmark_evidence describe sessao.json --include-vram-distribution
```

Substituir SHA_DO_CHECKOUT pelo SHA completo de 40 caracteres obtido de `git rev-parse HEAD`. A revisão continua declarada, não verificada; registar alterações locais separadamente. A invocação é opt-in: valida opções, usa o inventário de leitura existente, mede sequencialmente apenas as 63 cargas sintéticas fixas e volta a observar o inventário. A opção `--include-nvidia` acrescenta as duas consultas NVIDIA de leitura existentes; por defeito não as inicia. Também admite `--suite offline-software-v1` para repetir uma matriz anterior. Não aceita comandos, caminhos de dados ou workloads externos, não instala software nem altera configurações ou autorizações. A sessão conserva apenas as projeções e a suite já suportada pelo contrato v1 de benchmark_evidence; identidade, cronologia, revisão, causalidade e capacidade continuam não verificadas. Não recolhe temperatura, energia ou VRAM disponível durante a carga nem prova capacidade de backend. Confirmar o código de saída antes de guardar como baseline: 0 saída completa, 2 incoerência ou falha da medição, 1 transporte/escrita. Não publica sessões parciais em caso de falha antes da escrita. Os testes simulam as observações, incluindo NVIDIA indisponível e falhas antes/depois da suite, e exercitam uma sessão integrada com a matriz real v1. A matriz v2 real é executada uma vez no teste de evidências; a cobertura v2 do orquestrador usa relatórios válidos simulados para evitar repetir as 30 cargas adicionais. Nenhum destes testes sonda hardware físico no CI. F09.1 permanece aberta até às medições e condições de aceitação originais.

### Telemetria opcional da sessão (v2)

```text
python -m scripts.benchmark_session --revision SHA_DO_CHECKOUT --samples 9 --include-telemetry > sessao.json
python -m scripts.benchmark_evidence describe sessao.json
```

A opção acrescenta uma consulta NVIDIA fixa antes e outra depois da suite sintética existente, independente de `--include-nvidia`. Por defeito continua v1, sem novas consultas nem alterações da saída. A v2 acrescenta somente um par obrigatório de observações de [telemetria](TELEMETRY.md); cada estado indisponível é preservado, nunca substituído por zeros. A associação também é possível com ficheiros guardados explícitos: acrescentar `--telemetry-before antes.json --telemetry-after depois.json` ao comando assemble. Um único lado é inválido antes de abrir entradas. As sessões v1/v2 são aceites pelo verificador, auditor de documentos, descrição e comparação, sem aumentar os limites de 256 KiB por sessão e 512 KiB por comparação. A comparação mista distingue telemetria omitida de observação indisponível, usando contagens e extremos marginais, não correlaciona GPUs; para distribuições completas usar o comparador autónomo. Não mede durante a carga nem calcula energia, não confirma cronologia, causalidade, identidade ou capacidade. F09.1 permanece aberta. Testes no CI usam observações fictícias.

### Validação do contexto durante a aquisição (#337)

Cada observação projetada e cada relatório de telemetria passa o respetivo contrato antes da operação seguinte. A presença NVIDIA tem de corresponder à mesma opção booleana nas duas fases; indisponibilidade declarada é uma observação, não ausência. O envelope é construído com campos e par fixos, sem revalidar todo o contexto no fim. A leitura de sessões externas conserva a validação integral. Não altera consultas, matrizes, amostras, formatos ou indicadores; falhas não publicam sessão parcial. A redução de chamadas de validação é verificável por regressões, mas não representa por si só uma aceleração medida da suite.

## Medir o diagnóstico offline de lotes (opt-in)

Comparar revisões na mesma máquina, SO e toolchain, com cargas externas reduzidas:

```text
python -m scripts.benchmark_exchange_log --samples 9
cargo test --release --locked --offline --test exchange_log_cli -- --ignored --exact exchange_log_baseline_manual --nocapture --test-threads=1
```

O produtor Python compara duas estratégias no mesmo processo, em ordem alternada: retenção de todos os frames antes da montagem e montagem par a par. Utiliza ficheiros sintéticos próprios e temporários, 1/8/32 pares, frames de 1/4096/66560 bytes, incluindo a leitura de ficheiros; o resultado é confrontado byte a byte fora da medição. O pico de alocações rastreadas por tracemalloc é medido separadamente, não é RSS. A cache de disco não é purgada; não representa I/O a frio. A montagem par a par mantém o envelope completo em memória e não publica um prefixo em caso de falha; só conserva os dois frames correntes além do envelope, em vez de todos os frames lidos. Se ainda houver pelo menos oito pares contando o atual e os dois frames correntes somarem pelo menos 32 KiB, reserva dois buffers reutilizáveis de 66 561 bytes para os pares seguintes; preserva o byte de margem e a confirmação de EOF. A estratégia de leitura anterior mantém-se nos lotes pequenos.

O benchmark Rust usa frames sintéticos válidos, 1/8/32 pares com payload de 0/4096/65536 bytes, cada terceiro par rejected. Verifica contagens e bytes antes da medição. Exclui a construção do envelope, I/O e arranque de processo; 8 aquecimentos, 31 amostras de 8 chamadas, mediana e p95 do lote em nanossegundos. Registar SHA, hardware e condições. Os testes normais verificam fixtures, sem exigir limiares temporais. Nenhum destes ensaios mede desempenho científico, isolamento ou capacidade física de cálculo.

## Medir validação de snapshots com adaptadores repetidos

```text
python -m scripts.benchmark_queue_validation --samples 31
```

A validação declarativa da fila reutiliza a verificação de identidades de adaptador repetidas no mesmo snapshot. A cache contém até 128 strings exatas já validadas, nunca ultrapassa a validação de tipos e não atravessa snapshots. Filas com menos de 32 tarefas usam diretamente a validação original. Ao encontrar uma 129.ª identidade distinta, a cache é abandonada e todos os identificadores seguintes voltam à validação direta, mesmo se forem repetições. A ordem de validação e a rejeição de tipos inválidos mantêm-se. IDs de tarefa, chaves, estados, tentativas, contagens e flags mantêm a validação integral. Não é uma cache de execução ou autorização.

O benchmark compara a validação integral em memória com e sem cache, comparando com a função original congelada no blob `8daeb44dd13f1210f4860db270ac18b5cae8ebaf`, sem substituir funções durante a medição. Usa 1/100/10 000 tarefas, com 1, até 32 ou todas as identidades distintas, alterna a ordem após aquecimento e confronta os agregados canónicos fora da medição. Mediana/p95 e pico de alocações rastreadas em execução separada; exclui leitura e JSON, não mede RSS ou ciência. O teste normal exerce os extremos e regista nove amostras exploratórias por caso em QUEUE_VALIDATION_BENCHMARK, sem limiares temporais. Os casos de elevada diversidade podem não beneficiar da cache; registar medições antes da integração e não generalizar os resultados.

## Medir a correspondência de filas já validadas

```text
python -m scripts.benchmark_queue_matching --samples 31
```

A comparação reaproveita as contagens validadas: exclusivos resultam da conservação por estado (total menos pares correspondentes e conflitos). Não percorre caudas exclusivas e ignora a correspondência quando os intervalos de IDs são disjuntos ou um lado está vazio, mas mantém a validação integral dos dois snapshots antes disso. A matriz conserva todos os pares e permite derivar mudanças de estado; tentativas inalteradas resultam da diferença entre correspondentes e aumentos/diminuições. Sem novas estruturas proporcionais à fila. O benchmark congela a função anterior de `272a0b50311f01509fdd3fed964dd60f68122f0a`, compara saídas canónicas, usa casos idênticos, sobreposição parcial, conflitos, intervalos disjuntos, IDs intercalados e lado vazio em 1/100/10 000 registos. Mediana e p95 de 31 amostras no CI e por defeito manual, ordem alternada e pico de alocações rastreadas separado. A fase medida exclui leitura, descodificação, validação, persistência e execução; não equivale a ganho global ou RSS. A matriz v1 da suite de benchmarks permanece inalterada. Testes diferenciais verificam os limites, 500 pares aleatórios, entradas inválidas mesmo em intervalos disjuntos e ausência de mutações. Resultados de desempenho ainda por confirmar antes de integrar.

```text
python -m scripts.benchmark_queue_matching --mode pipeline --samples 9
```

A baseline do percurso usa a mesma leitura e validação da main, substituindo apenas a correspondência pela função congelada. Ficheiros sintéticos temporários, cache quente, sem medir arranque do processo, stdout, persistência ou execução. O modo isolado não deve ser confundido com o ganho de ponta a ponta. Novas medições obrigatórias antes do merge.

## Desempenho da comparação de filas (opt-in)

A CLI autónoma valida cada descrição uma única vez: primeiro a anterior, antes de abrir a atual, e depois a atual. Reutiliza os dois resumos validados na comparação linear de IDs. Os bytes JSON brutos deixam de ficar retidos após a descodificação; não se altera a estrutura de saída, os limites nem as verificações de identidade e consistência. Não se muda a persistência Rust, nem se infere um histórico real.

```text
python -m scripts.benchmark_queue_compare --samples 31
```

O benchmark usa ficheiros temporários sintéticos com 1, 100 e 10 000 tarefas por lado, sobreposição parcial de IDs, conflitos de identidade e estados variados. Compara o caminho anterior (retenção dos bytes e segunda validação da descrição anterior) com o atual, alternando a ordem após aquecimento e verificando a igualdade canónica fora da medição. Mede leitura, descodificação, validação e comparação; exclui a criação de fixtures, arranque de processo e serialização final. Regista mediana e p95 em nanossegundos, e pico de alocações rastreadas em execução separada (não RSS). Cache de disco não purgada; não representa I/O a frio. Registar SHA, SO, Python e hardware antes de interpretar os resultados; testes normais não impõem tempos mínimos. Não mede trabalho científico ou execução de tarefas.

## Medir a conferência integral A2 sem segunda abertura ZIP

```text
python -m scripts.benchmark_a2_verify --samples 31
```

A conferência física mantém todos os predicados existentes, incluindo ordem, nomes, limites, cabeçalhos, CRC e SHA256SUMS. Só depois disponibiliza vistas de leitura dos membros do mesmo buffer imutável; a API `verify_package` continua sem devolver dados. O consumidor A2 deixa de abrir o ZIP uma segunda vez e de copiar o HTML recebido. Continua a conferir o README, JSON canónico, contrato declarativo e HTML correspondente. Entradas mutáveis são congeladas dentro do limite antes da conferência. Não extrai, executa ou autentica conteúdo. O benchmark compara o percurso anterior congelado de `f79c59d6a593e4e2ef806b59e1504567edf0c943` com o novo consumidor, usando pacotes reais do produtor sintético: 1/32/256 referências por manifesto e união disjunta de até 512 entradas. Mediana/p95 e pico de alocações rastreadas separado, ordem alternada, 31 amostras no CI e por defeito manual. Exclui leitura do ficheiro, criação do pacote, RSS e ciência. Resultados ainda por confirmar antes de integrar.

## Medição comparativa da exportação A2

```text
python -m scripts.benchmark_a2_export --samples 9
```

Comparar o percurso anterior (retenção dos buffers e documentos até terminar a serialização) com a leitura/projeção atual, em ficheiros temporários sintéticos com 1/100/10 000 tarefas por snapshot. Ambos usam as mesmas funções de contrato e serialização; o baseline é uma reprodução estrutural do caminho anterior para esta fixture válida, não um checkout separado. O ZIP resultante é confrontado byte a byte e verificado estruturalmente fora da medição. Mediana e p95 de leitura, descodificação, validação, comparação e serialização; pico tracemalloc em execução separada. Sem arranque de processo, escrita stdout, cache de disco a frio ou RSS. O teste normal exerce os casos de 1 e 10 000 tarefas com três amostras e regista uma linha A2_EXPORT_BENCHMARK por caso nos logs existentes, sem limiares temporais. Três amostras são evidência exploratória, não um benchmark de referência nem prova de 10×. Registar SHA, SO, Python e hardware antes de interpretar; resultados por confirmar.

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

## Comparação de sessões: validações reutilizadas

`python -m scripts.benchmark_evidence_compare --samples 31` mede a comparação de duas sessões sintéticas guardadas (63 cargas declaradas, 1/256 registos gráficos e NVIDIA por observação, com/sem distribuição geral de VRAM). Inclui leitura limitada, descodificação, validação e comparação; exclui a produção das fixtures, serialização de saída e arranque do processo. O percurso de referência reproduz as validações repetidas anteriores através das APIs públicas atuais; não é uma execução de outro SHA. Alterna a ordem, exige igualdade dos resultados antes e durante a medição, e mede o pico de alocações rastreadas separadamente. CI: 31 amostras por cenário, sem limiares temporais. O novo percurso valida duas matrizes, quatro inventários e quatro resumos NVIDIA, quando presentes, e reutiliza quatro projeções de inventário nas quatro comparações; nenhum predicado de validação é removido. Mantém precedência da validação anterior sobre leitura do segundo documento, formatos, estados e flags. Os resultados não medem RSS, capacidade física, ciência nem ganho global. F09.1 aberta; resultados do CI a confirmar antes do merge.

Primeira versão (#268, HEAD `76a3a62a3a6e0f6b0446c202ce96bb7bbf9f0a48`, CI 49761887290, job Linux/Python 3.13.18): nove amostras, medianas 35–48% inferiores nos quatro cenários, mas pico rastreado superior (aproximadamente +21 a +59 kB). Não integrar esta versão com base apenas na latência. Segunda versão prepara cada documento imediatamente após a validação, antes de ler o seguinte, conservando a matriz, as projeções agregadas e resumos NVIDIA, não as listas gráficas gerais recebidas. Reutiliza os mesmos quatro pares e não omite validações. Teste confirma a ordem de leitura/projeção, ausência de listas gerais na preparação e equivalência. Novo ensaio de 31 amostras; redução de pico e latência por confirmar.
