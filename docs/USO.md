# Uso permitido, limitações e licenças

Documento de referência para operadores e contribuidores (preparação F12.1). As regras de autoridade estão em [AGENTS.md](../AGENTS.md); o estado oficial dos critérios está no [roadmap](ROADMAP.md). Este documento não concede autorizações novas nem encerra critérios.

## Natureza do software

O BioLab Workbench é um protótipo técnico local de investigação computacional. **Não é** um dispositivo médico, um sistema de diagnóstico ou de decisão clínica, uma ferramenta de recomendação terapêutica, nem um método de aprovação de medicamentos. Não existe ainda release de produto, motor científico, modelo, dataset ou visualização 3D integrados.

## Usos permitidos nesta etapa

- Experimentar a demonstração offline com dados fictícios identificados como tal ([DEMO.md](DEMO.md)).
- Fazer o diagnóstico de leitura do próprio computador e comparar inventários guardados ([HARDWARE.md](HARDWARE.md)), com consentimento de quem usa a máquina.
- Validar, descrever e comparar metadados declarativos (referências, manifestos, descritores de adaptador) e gerar relatórios locais ([CORE.md](CORE.md), [METADATA.md](METADATA.md)).
- Contribuir com software e documentação dentro das reservas e gates descritos em [CONTRIBUTING.md](../CONTRIBUTING.md).

## Usos não permitidos

- Dados clínicos ou pessoais de saúde, dados de pessoas identificáveis, ou experiências em pessoas ou animais.
- Investigação sobre agentes patogénicos, toxinas, otimização de virulência, evasão imunitária ou qualquer desenho ou otimização de agentes biológicos perigosos; contornar filtros ou limites de âmbito.
- Executar código arbitrário, comandos não autorizados, ferramentas ou recursos de terceiros não aprovados, ou tarefas de terceiros através do projeto.
- Apresentar saídas como resultados experimentais, eficácia clínica, candidatos aprovados ou capacidade de cálculo comprovada.
- Fabricar, editar ou selecionar retrospetivamente resultados, pontuações ou progresso.
- Descarregar ou redistribuir modelos, datasets ou pesos sem verificação de licença, direitos e autorização.

Em caso de dúvida sobre o âmbito, não executar e pedir revisão (ver [SECURITY.md](../SECURITY.md#reporte-responsável)).

## Como interpretar as saídas

| Saída | O que significa | O que não significa |
|---|---|---|
| `format_valid: true` | A representação cumpre o contrato versionado | Conteúdo existente, correto ou revisto |
| `content_verified`, `review_verified`, `artifact_verified` sempre `false` | O software não verificou conteúdo, revisão nem artefacto | — |
| `resources_reserved`, `execution_authorized` sempre `false` | Nenhum recurso reservado nem execução autorizada | — |
| `compute_capabilities_verified: false` | O inventário descreve observações de leitura | Capacidade de cálculo, compatibilidade ou quotas |
| Estados `unsupported`, `unavailable`, `partial` | Informação ausente ou incompleta, distinguida explicitamente | Zero, sucesso ou ausência de hardware |
| SHA-256 em pacotes ZIP | Integridade dos bytes face à lista do próprio pacote | Autenticidade, assinatura ou origem |
| CI verde | Testes de software passaram no SHA indicado | Validação científica ou física |

Fixtures e demonstrações sintéticas provam comportamento de software, não ciência.

## Limitações conhecidas

- Diagnóstico de hardware: leitura do SO e consulta opcional a `nvidia-smi`; sem benchmark, sem medição de temperatura ou energia, sem seleção de backend nem gestão de cargas (F09 aberta).
- Metadados: o núcleo não calcula hashes de ficheiros, não lê caminhos indicados nos documentos e não executa adaptadores.
- Diretório de trabalho por tarefa (F02.3, em aberto): não é um sandbox nem impõe quotas de escrita. Pressupõe que não há montagens dentro da pasta de trabalho, não protege contra substituição concorrente de ficheiros durante as verificações (TOCTOU) e tem identidade mais fraca em ReFS. Não autoriza a execução de adaptadores. Ver [CORE.md](CORE.md#diretório-de-trabalho-exclusivo-por-tarefa-f023-proposta).
- Interface: HTML estático offline; tecnologia assistiva não avaliada; sem visualização molecular.
- Plataformas: Windows e Linux; macOS não testado. Problemas conhecidos de toolchain em [INSTALL.md](INSTALL.md).
- Sem release reproduzível, SBOM ou assinatura (F12.2 aberta).

## Dados e privacidade

O software trabalha localmente, sem telemetria nem serviços pagos obrigatórios. Inventários podem conter informação identificável da máquina. Preferir os resumos, que omitem nomes, endereços PCI e caminhos, e partilhá-los só quando necessário. Mesmo assim, **os resumos não garantem anonimização**: a combinação de contagens, capacidades e estados pode continuar a identificar uma máquina, por isso devem ser tratados como possivelmente privados (ver [HARDWARE.md](HARDWARE.md)). Não publicar inventários brutos, logs sensíveis, credenciais ou ficheiros grandes no Git. Limpar os ficheiros descartáveis criados nos exemplos.

## Licenças

- Código e documentação próprios: [Apache-2.0](../LICENSE). A demonstração portátil inclui o texto da licença. Esta licença não abrange as dependências.
- Dependências declaradas (não vendorizadas no repositório): o núcleo Rust declara `winapi-util` 0.1.11 apenas para Windows, com as transitivas `windows-sys` 0.61.2 e `windows-link` 0.2.1 fixadas no `Cargo.lock`. São descarregadas pelo Cargo com as checksums do lockfile e têm licenças próprias (`Unlicense OR MIT` e `MIT OR Apache-2.0`), registadas em [CORE.md](CORE.md#diretório-de-trabalho-exclusivo-por-tarefa-f023-proposta) ("Dependência Windows"). Em Linux não há dependências externas. Os scripts Python usam a biblioteca padrão.
- O repositório não inclui código vendorizado, modelos, datasets ou pesos de terceiros.
- Os candidatos externos e o estado da sua auditoria estão em [UPSTREAMS.md](UPSTREAMS.md). Acesso público não concede redistribuição: direitos de código, dados e pesos são verificados separadamente antes de qualquer integração.
- Ferramentas instaladas pelo operador (Python, Rust, navegador, drivers) têm licenças próprias e não são distribuídas pelo projeto.

## Segurança e incidentes

Vulnerabilidades seguem [SECURITY.md](../SECURITY.md). Um procedimento de incidentes está proposto à parte na #140, que é uma alteração de política de segurança e depende de revisão independente. Este documento não altera os gates de segurança nem a revisão independente exigida em AGENTS.md.

## Medir o diagnóstico offline de lotes (opt-in)

Comparar revisões na mesma máquina, SO e toolchain, com cargas externas reduzidas:

```text
python -m scripts.benchmark_exchange_log --samples 9
cargo test --release --locked --offline --test exchange_log_cli -- --ignored --exact exchange_log_baseline_manual --nocapture --test-threads=1
```

O produtor Python compara duas estratégias no mesmo processo, em ordem alternada: retenção de todos os frames antes da montagem e montagem par a par. Utiliza ficheiros sintéticos próprios e temporários, 1/8/32 pares, frames de 1/4096/66560 bytes, incluindo a leitura de ficheiros; o resultado é confrontado byte a byte fora da medição. O pico de alocações rastreadas por tracemalloc é medido separadamente, não é RSS. A cache de disco não é purgada; não representa I/O a frio. A montagem par a par mantém o envelope completo em memória e não publica um prefixo em caso de falha; só conserva os dois frames correntes além do envelope, em vez de todos os frames lidos. Se ainda houver pelo menos oito pares contando o atual e os dois frames correntes somarem pelo menos 32 KiB, reserva dois buffers reutilizáveis de 66 561 bytes para os pares seguintes; preserva o byte de margem e a confirmação de EOF. A estratégia de leitura anterior mantém-se nos lotes pequenos.

O benchmark Rust usa frames sintéticos válidos, 1/8/32 pares com payload de 0/4096/65536 bytes, cada terceiro par rejected. Verifica contagens e bytes antes da medição. Exclui a construção do envelope, I/O e arranque de processo; 8 aquecimentos, 31 amostras de 8 chamadas, mediana e p95 do lote em nanossegundos. Registar SHA, hardware e condições. Os testes normais verificam fixtures, sem exigir limiares temporais. Nenhum destes ensaios mede desempenho científico, isolamento ou capacidade física de cálculo.

### Evidência de desempenho do produtor (2026-12-15)

Linux x86_64, CPython 3.13.5, Intel Xeon Platinum 8573C, ambiente partilhado, ficheiros temporários, 31 amostras por estratégia/caso, cache de disco não purgada. Os quatro blobs da candidata inicial #222 foram reconstruídos e confrontados com os hashes Git antes das duas primeiras execuções. No lote máximo, o pico tracemalloc caiu de 8 532 156 para 4 458 727 bytes (47,74%), mas as medianas de tempo pioraram (3,713→4,041 ms e 3,039→3,771 ms). O resultado motivou a reutilização dos buffers no mesmo PR.

Após a alteração, três execuções do mesmo benchmark, com blobs de produção `a1fbb87373fb960ca88d77a22086e499a6c349bf` e `7a2dec112044cc0c3a8f14b3611c68ec564b3471` (produtor e leitor respetivamente), e benchmark inalterado `6f9dd882d16f8cf344b0c7828d7343aa26494e60`:

| Carga | Medianas retido → par a par (ms, três execuções) | Pico retido → par a par (bytes) |
| --- | --- | --- |
| 8 pares, frames 66 560 B | 0,423→0,288; 0,537→0,357; 0,407→0,312 | 2 189 424→1 257 764 |
| 32 pares, frames 66 560 B | 3,797→3,550; 1,746→1,108; 1,950→1,149 | 8 532 156→4 408 854 |

O lote máximo reduziu o pico rastreado em 48,33%; a aceleração observada variou entre 1,07× e 1,70×. Os casos pequenos e intermédios têm resultados temporais mistos, e o pico dos casos de 1 byte aumentou ligeiramente. Não generalizar a melhoria. Sem prova de 10×, RSS, I/O a frio, Windows, hardware de referência ou ganho científico; o ensaio manual Rust permanece por executar por indisponibilidade de cargo no ambiente local. CI testa a equivalência e os casos de falha, não limiares de tempo.

## Medir validação de snapshots com adaptadores repetidos

```text
python -m scripts.benchmark_queue_validation --samples 31
```

A validação declarativa da fila reutiliza a verificação de identidades de adaptador repetidas no mesmo snapshot. A cache contém até 128 strings exatas já validadas, nunca ultrapassa a validação de tipos e não atravessa snapshots. Filas com menos de 32 tarefas usam diretamente a validação original. Ao encontrar uma 129.ª identidade distinta, a cache é abandonada e todos os identificadores seguintes voltam à validação direta, mesmo se forem repetições. A ordem de validação e a rejeição de tipos inválidos mantêm-se. IDs de tarefa, chaves, estados, tentativas, contagens e flags mantêm a validação integral. Não é uma cache de execução ou autorização.

O benchmark compara a validação integral em memória com e sem cache, comparando com a função original congelada no blob `8daeb44dd13f1210f4860db270ac18b5cae8ebaf`, sem substituir funções durante a medição. Usa 1/100/10 000 tarefas, com 1, até 32 ou todas as identidades distintas, alterna a ordem após aquecimento e confronta os agregados canónicos fora da medição. Mediana/p95 e pico de alocações rastreadas em execução separada; exclui leitura e JSON, não mede RSS ou ciência. O teste normal exerce os extremos e regista nove amostras exploratórias por caso em QUEUE_VALIDATION_BENCHMARK, sem limiares temporais. Os casos de elevada diversidade podem não beneficiar da cache; registar medições antes da integração e não generalizar os resultados.

Evidência inicial do PR #232 (HEAD `2eeb0d518f5ac469c31175b182bd267d33483b28`, CI [49663972317](https://github.com/croquete1/BioLab-Workbench/actions/runs/49663972317), 8/8 PASS): seis ambientes Windows/Linux CPython 3.13–3.15, três amostras exploratórias, 10 000 tarefas. A cache inicial melhorou a mediana em aproximadamente 18–22% com um adaptador; com todos distintos, a mediana piorou cerca de 3,5–8,1%. Não integrar essa versão. A estratégia adaptativa elimina a alocação para filas pequenas e abandona a cache na primeira identidade distinta além do limite. O custo do ramo direto e os resultados do novo HEAD têm de ser medidos novamente. O benchmark passa a usar a função anterior completa, não uma fábrica substituída; não comparar os dois ensaios como se fossem idênticos. Acrescentado caso de 129 adaptadores distintos para medir o ponto de saturação.

Segunda medição do #232: HEAD `bf766828e5e5be3d840226f3a9f5bba42a1cc3e9`, CI [49666246977](https://github.com/croquete1/BioLab-Workbench/actions/runs/49666246977) 8/8 PASS. Seis ambientes, três amostras, 10 000 tarefas: com um adaptador, mediana 19,20–23,04% menor; com 32 adaptadores, 17,90–22,87% menor; com 129 adaptadores, 0,94–2,39% maior; com todos distintos, variação de -0,57% a +7,14%. Pico rastreado no caso de diversidade máxima aumentou 120 bytes, em vez de aproximadamente 8,6 KiB na versão inicial. O caso de uma tarefa teve pico idêntico, tempos mistos. Não declarar resolvida a regressão temporal. Nesta terceira versão, manter uma única estrutura de ciclo (sem duplicar validação), mas eliminar chamadas auxiliares de validação de predicados no caminho de sucesso, com as mesmas condições, tipos exatos e diagnóstico na falha. A consulta de estado usa o mapa local de contagens (mesmo conjunto fixo de estados); a condição de tentativa obrigatória só consulta os estados quando a tentativa é zero. Testes diferenciais com a função congelada, incluindo tipos/subclasses inválidos antes/depois da saturação. Nove amostras por caso no CI; o ensaio manual inclui 129 adaptadores. Novos resultados obrigatórios antes da integração.

## Conferir agregados de fila guardados

```text
python -m scripts.queue_verify summary resumo-fila.json
python -m scripts.queue_verify comparison comparacao-fila.json
```

Consumidor offline de ficheiro regular até 64 KiB, com tipo explícito; não lê snapshots brutos, não abre a fila persistente nem executa tarefas. Partilha o contrato de estrutura, conservação e tentativas com o A2. Para comparações, verifica ainda condições necessárias dos totais de tentativas: limita as contribuições dos registos correspondentes e não correspondentes (incluindo conflitos) por estado, exaustão e total declarado; confronta o intervalo possível da diferença dos correspondentes com os sentidos e magnitudes declarados dos aumentos/diminuições. Não presume que todos os registos correspondem, nem reconstitui tentativas individuais. A matriz de correspondências também delimita os mínimos por estado, o custo mínimo dos sentidos de alteração/igualdade e a magnitude máxima por par. A escolha independente das parcelas relaxa a atribuição conjunta; não usa dados individuais e tem custo limitado aos 36 pares de estados. Os intervalos por estado derivados do total e da exaustão limitam ainda os sentidos possíveis por par; a capacidade de cada uma das sete uniões não vazias dos três sentidos evita atribuir o mesmo par a várias alterações. O trabalho adicional depende apenas dos seis estados, não do tamanho da fila. Os limites são necessários, não suficientes para provar a existência de snapshots compatíveis ou a identidade/cronologia real. O verificador A2 e o comparador de exportações aplicam o mesmo contrato, sem importar o consumidor A2 a partir da CLI autónoma. Código 0 para coerência das condições verificadas, 2 para dados inválidos, 1 para falha de transporte. Sem publicação de dados recebidos nos diagnósticos. Testes com produtor real sintético, pares de estados/fronteiras, casos de 10 000 registos, conflitos e mutações. F02.2/F06.3 abertas.

## Medir a correspondência de filas já validadas

```text
python -m scripts.benchmark_queue_matching --samples 31
```

A comparação reaproveita as contagens validadas: exclusivos resultam da conservação por estado (total menos pares correspondentes e conflitos). Não percorre caudas exclusivas e ignora a correspondência quando os intervalos de IDs são disjuntos ou um lado está vazio, mas mantém a validação integral dos dois snapshots antes disso. A matriz conserva todos os pares e permite derivar mudanças de estado; tentativas inalteradas resultam da diferença entre correspondentes e aumentos/diminuições. Sem novas estruturas proporcionais à fila. O benchmark congela a função anterior de `272a0b50311f01509fdd3fed964dd60f68122f0a`, compara saídas canónicas, usa casos idênticos, sobreposição parcial, conflitos, intervalos disjuntos, IDs intercalados e lado vazio em 1/100/10 000 registos. Mediana e p95 de 31 amostras no CI e por defeito manual, ordem alternada e pico de alocações rastreadas separado. A fase medida exclui leitura, descodificação, validação, persistência e execução; não equivale a ganho global ou RSS. A matriz v1 da suite de benchmarks permanece inalterada. Testes diferenciais verificam os limites, 500 pares aleatórios, entradas inválidas mesmo em intervalos disjuntos e ausência de mutações. Resultados de desempenho ainda por confirmar antes de integrar.

Primeira medição, HEAD `791b5de5334402360f304bedaee34a915bf93efb`, CI [49689270933](https://github.com/croquete1/BioLab-Workbench/actions/runs/49689270933) 8/8 PASS, seis ambientes, nove amostras. Em 10 000 registos, mediana da fase isolada: idênticos 25–27% menor; parcial 9–29% menor; conflitos 18–21% menor; intercalados 43–57% menor; disjuntos e segundo lado vazio >99% menor. Pico rastreado dos casos sobrepostos cresceu até 88 bytes, nos disjuntos caiu 72–400 bytes. Contudo, um único ID comum teve mediana 1,6–2,1× maior (redução fixa da matriz). Não integrar esta versão. A segunda versão usa diretamente os dois estados quando só há um ID comum (correspondente ou conflito), preservando a redução geral para mais de um. Testa também um único ID comum entre filas longas, nos dois sentidos. CI passa a medir os 18 casos isolados com 31 amostras e o percurso de leitura/decode/validação/correspondência com nove amostras nos casos idênticos, parciais e disjuntos em 1 e 10 000 registos.

```text
python -m scripts.benchmark_queue_matching --mode pipeline --samples 9
```

A baseline do percurso usa a mesma leitura e validação da main, substituindo apenas a correspondência pela função congelada. Ficheiros sintéticos temporários, cache quente, sem medir arranque do processo, stdout, persistência ou execução. O modo isolado não deve ser confundido com o ganho de ponta a ponta. Novas medições obrigatórias antes do merge.

## Conferir lotes de documentos guardados

```text
python -m scripts.report_audit --item a2-zip relatorio.zip --item inventory-summary resumo.json --item benchmark-evidence sessao.json --format text
```

A conferência aceita entre 1 e 32 pares explícitos `--item TIPO FICHEIRO`, pela ordem fornecida. Tipos: `a1-zip` (integridade física A1), `a2-json` e `a2-zip` (contrato A2 integral), `queue-summary` e `queue-comparison`, `inventory-summary`, `nvidia-summary`, `benchmark` (v1/v2) e `benchmark-evidence`. Não procura ficheiros, não segue referências contidas nos documentos, não lê stdin, não executa produtores e não recolhe hardware. Reutiliza os validadores de cada formato, com o respetivo limite (até 1 MiB nos tipos iniciais, com limites próprios nas extensões, e um byte de deteção de excesso). Processa sequencialmente e conserva apenas tipo, posição e estado, não os bytes/modelos anteriores. Ficheiros regulares locais estáveis, escolhidos pelo operador; os leitores existentes não são isolamento contra substituição concorrente.

O relatório JSON (por defeito) ou texto inclui contagens e um resultado por posição: coerente, inválido/incoerente ou falha de leitura. Não contém nomes/caminhos, identificadores, digests nem conteúdo recebido. Uma seleção inválida é rejeitada antes de ler o primeiro ficheiro. Uma falha individual não impede conferir os restantes documentos. **Neste comando de diagnóstico**, ao contrário dos produtores, uma saída completa também é emitida para um lote com falhas: 0 se todos coerentes; 2 se algum inválido; 1 se houver apenas falhas de transporte ou se a escrita falhar. Não interpretar a presença de stdout como sucesso. Coerência não comprova autenticidade, conteúdo científico, identidade física, cronologia ou autorização. Os testes usam produtores e documentos sintéticos, mistura de formatos e falhas, limites e invocação CLI. F06.3/F09.1 abertas.

Para obter diretamente o painel HTML, usar `--format html` no auditor. Para guardar qualquer dos três formatos, indicar `--output NOVO_FICHEIRO`, numa pasta estável com suporte a hard links. O auditor pode publicar um diagnóstico completo com código 1/2 se o lote tiver falhas; uma falha de publicação também devolve 1, com diagnóstico em stderr. A apresentação de diagnóstico guardado devolve 0 se for coerente e publicado, mesmo que o lote original contenha falhas. Nenhum produtor substitui destinos existentes; stdout sem a opção continua compatível. A conferência e a apresentação decorrem no mesmo processo, com validação do contrato do diagnóstico antes da saída. Os códigos de saída, os limites de leitura e os formatos JSON/texto anteriores não mudam. O painel distingue explicitamente a conferência atual do diagnóstico guardado. Para visualizar um JSON guardado, manter `scripts.report_audit_view`.

### Conferir metadados nativos no mesmo lote

```text
python -m scripts.report_audit --item pair descricao-conjunta.json --item adapter descritor.json --item exchange-summary mensagens.json --item a1-fixture demonstracao.zip --format html
```

Além dos nove tipos iniciais, o auditor aceita `references`, `comparison`, `pair`, `adapter`, `exchange-summary` e `a1-fixture`, com os limites e a validação de `scripts.metadata_verify`. A seleção continua explícita e limitada a 32 documentos (15 tipos disponíveis). `a1-zip` apenas verifica o formato físico e os checksums; `a1-fixture` compara também com a demonstração, instruções e licença do checkout corrente. Se não for possível ler a licença local, o estado é falha de leitura, sem interromper os restantes documentos. Não comprova autenticidade nem compatibilidade com outras revisões. Os lotes que só contêm tipos anteriores continuam a produzir JSON v1, sem alterações de formato. Lotes com tipos novos produzem v2, incluindo falhas; o visualizador verifica ambas as versões, com o mesmo limite de 16 KiB, sem reler originais. A v2 requer pelo menos um tipo novo, a v1 não os admite. Os códigos 0/1/2, a privacidade e a distinção entre diagnóstico atual/guardado mantêm-se. Provas com metadados contraditórios, A1 alterado com checksums recalculados, licença em falta, limites e CLI.

## Conferência de telemetria NVIDIA guardada

```text
python -m scripts.nvidia_telemetry verify-comparison comparacao.json
python -m scripts.report_audit --item nvidia-telemetry observacao.json --item nvidia-telemetry-comparison comparacao.json --format html
```

A comparação marginal guardada é conferida sem reler originais: unidades, limites, ordenação estrita, união de categorias não vazias, multiplicidades por lado, estados, conservação de valores conhecidos/desconhecidos e extremos. As contagens nulas de observações indisponíveis permanecem distintas de zeros conhecidos. O contrato não reconstitui associação entre métricas/dispositivos, nem comprova origem, energia, cronologia ou capacidade. Limites: 64 KiB por observação e 512 KiB por comparação; sem sondagem ou execução. O auditor aceita 17 tipos e até 32 documentos. O diagnóstico v3 exige pelo menos um dos dois novos tipos, mesmo se inválido/ilegível; seleções anteriores conservam exatamente v1/v2. O painel lê as três versões com o mesmo limite de 16 KiB, sem republicar caminhos, valores da telemetria ou conteúdos. Mantêm-se os códigos de saída 0/1/2 e a distinção entre relatório guardado e conferência atual.

### Conferir documentos de origem sem gerar resumos intermédios

```text
python -m scripts.report_audit --item inventory-projection inventario.json --item nvidia-inventory nvidia.json --item queue-snapshot fila.json --format html
```

A seleção explícita aceita três tipos adicionais (20 no total): `inventory-projection` valida os campos consumidos pelo resumo de inventário v6 (até 1 MiB); `nvidia-inventory` confere a consulta NVIDIA v1 guardada (64 KiB); `queue-snapshot` valida a descrição JSON v1 de `describe-queue` (3 MiB, até 10 000 registos). Coerência não significa que todos os campos do inventário tenham sido validados, que o hardware esteja disponível ou que uma tarefa esteja ativa. São reutilizados os validadores existentes, sem sondar hardware, ler uma fila viva ou executar produtores. O diagnóstico v4 é obrigatório se houver qualquer um destes tipos, ainda que o documento falhe. A presença de telemetria/nativos não altera essa regra; seleções sem tipos novos continuam a emitir v1, v2 ou v3. O painel aceita as quatro versões e não republica conteúdo, chaves ou identificadores. Mantêm-se o limite de 32 documentos, a privacidade e os códigos 0/1/2.

### Conferir comparações de inventários guardadas

```text
python -m scripts.hardware_compare_verify comparacao.json
python -m scripts.report_audit --item inventory-comparison comparacao.json --format html
```

A comparação JSON v1, com ou sem distribuição de VRAM, pode ser conferida sem reler os inventários. Limite de 128 KiB; campos fechados, estados derivados, regras de CPU/topologia/RAM/disco, contagens gráficas e conservação das multiplicidades por lado (até 512 categorias). Ausência de observação não equivale a zero. Não reconstrói dispositivos ou inventários, não autentica origem nem confirma cronologia ou capacidade. A CLI standalone devolve 0/1/2 para coerência/transporte/incoerência. O auditor oferece 21 tipos; v5 apenas quando `inventory-comparison` é selecionado, mesmo se falhar. V1–v4 e 32 documentos preservados. Sem sondagem ou execução.

### Conferir diagnósticos guardados no mesmo lote (v6)

```sh
python -m scripts.report_audit --item audit-diagnostic diagnostico.json --item inventory-comparison comparacao.json --format html
```

O tipo explícito `audit-diagnostic` confere o contrato fechado v1–v7 de um diagnóstico guardado (até 16 KiB, 32 posições), sem reler originais ou seguir referências. Um diagnóstico estruturalmente coerente que declare falhas no lote original conta como um documento coerente nesta nova conferência; não comprova que a conferência original tenha ocorrido. Não republica as linhas ou contagens do documento original, apenas a posição, tipo e estado da nova conferência. V6 é usado se este for o tipo de versão mais alta selecionado, incluindo documento inválido ou ilegível. V1–v5 permanecem inalterados; mesmos códigos 0/1/2 e limites por documento. Sem recursão, execução ou autenticação.

Os tipos `workspace-notebook` (formato JSON do caderno, 128 KiB), `workspace-zip` (integridade interna do ZIP portátil, 1 MiB) e `workspace-fixture` (mesmo ZIP e correspondência exata dos membros com checkout local) introduzem v7 quando selecionados. Nenhum implica autenticidade, aprovação ou execução. O ZIP internamente coerente pode divergir da fixture local, incluindo após recálculo de hashes. O auditor não extrai nem apresenta conteúdos ou caminhos. São 25 tipos; sem os três novos, v1–v6 conservam o contrato anterior. Exemplo: `python -m scripts.report_audit --item workspace-notebook caderno.json --item workspace-fixture caderno-portatil.zip --format html`.
