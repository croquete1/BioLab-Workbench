# Conferir documentos e diagnósticos guardados

Comandos locais para conferir relatórios, agregados e diagnósticos já guardados. Uma conferência coerente não prova autenticidade, origem nem conteúdo científico. A conferência de um pacote ZIP isolado está em [METADATA.md](METADATA.md#conferência-local-de-integridade-do-zip).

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

## Conferir agregados de fila guardados

```text
python -m scripts.queue_verify summary resumo-fila.json
python -m scripts.queue_verify comparison comparacao-fila.json
```

Consumidor offline de ficheiro regular até 64 KiB, com tipo explícito; não lê snapshots brutos, não abre a fila persistente nem executa tarefas. Partilha o contrato de estrutura, conservação e tentativas com o A2. Para comparações, verifica ainda condições necessárias dos totais de tentativas: limita as contribuições dos registos correspondentes e não correspondentes (incluindo conflitos) por estado, exaustão e total declarado; confronta o intervalo possível da diferença dos correspondentes com os sentidos e magnitudes declarados dos aumentos/diminuições. Não presume que todos os registos correspondem, nem reconstitui tentativas individuais. A matriz de correspondências também delimita os mínimos por estado, o custo mínimo dos sentidos de alteração/igualdade e a magnitude máxima por par. A escolha independente das parcelas relaxa a atribuição conjunta; não usa dados individuais e tem custo limitado aos 36 pares de estados. Os intervalos por estado derivados do total e da exaustão limitam ainda os sentidos possíveis por par; a capacidade de cada uma das sete uniões não vazias dos três sentidos evita atribuir o mesmo par a várias alterações. O trabalho adicional depende apenas dos seis estados, não do tamanho da fila. Os limites são necessários, não suficientes para provar a existência de snapshots compatíveis ou a identidade/cronologia real. O verificador A2 e o comparador de exportações aplicam o mesmo contrato, sem importar o consumidor A2 a partir da CLI autónoma. Código 0 para coerência das condições verificadas, 2 para dados inválidos, 1 para falha de transporte. Sem publicação de dados recebidos nos diagnósticos. Testes com produtor real sintético, pares de estados/fronteiras, casos de 10 000 registos, conflitos e mutações. F02.2/F06.3 abertas.

## Conferência de telemetria NVIDIA guardada

```text
python -m scripts.nvidia_telemetry verify-comparison comparacao.json
python -m scripts.report_audit --item nvidia-telemetry observacao.json --item nvidia-telemetry-comparison comparacao.json --format html
```

A comparação marginal guardada é conferida sem reler originais: unidades, limites, ordenação estrita, união de categorias não vazias, multiplicidades por lado, estados, conservação de valores conhecidos/desconhecidos e extremos. As contagens nulas de observações indisponíveis permanecem distintas de zeros conhecidos. O contrato não reconstitui associação entre métricas/dispositivos, nem comprova origem, energia, cronologia ou capacidade. Limites: 64 KiB por observação e 512 KiB por comparação; sem sondagem ou execução. O auditor aceita 17 tipos e até 32 documentos. O diagnóstico v3 exige pelo menos um dos dois novos tipos, mesmo se inválido/ilegível; seleções anteriores conservam exatamente v1/v2. O painel lê as três versões com o mesmo limite de 16 KiB, sem republicar caminhos, valores da telemetria ou conteúdos. Mantêm-se os códigos de saída 0/1/2 e a distinção entre relatório guardado e conferência atual.

## Painel de diagnósticos de conferência guardados

```text
python -m scripts.report_audit --item a2-zip relatorio.zip --item inventory-summary resumo.json --output diagnostico.json
python -m scripts.report_audit_view diagnostico.json --output diagnostico.html
```

O primeiro comando pode devolver 0, 1 ou 2 com um diagnóstico completo; confirmar o código de saída e a existência de um resultado novo, não confundir um ficheiro existente com publicação bem-sucedida. A falha de publicação devolve 1 e diagnóstico em stderr; não substitui ficheiros existentes. Escolher destinos novos numa pasta local estável com suporte a hard links. O auditor recusa também um destino que, após resolução do caminho, coincida com uma entrada selecionada ainda inexistente; não garante proteção contra alterações concorrentes de diretórios ou ligações. Sem `--output`, stdout permanece disponível, mas a redireção do shell pode truncar entradas ou resultados anteriores. O segundo lê apenas o diagnóstico explicitamente escolhido (ficheiro regular até 16 KiB), valida o contrato fechado v1–v7, posições consecutivas, tipos, estados, flags falsas e conservação das contagens antes de apresentar. Não relê os originais, não confirma que a conferência ocorreu e não reclassifica documentos. O HTML estático local tem resumo, distribuição por tipo derivada dos estados declarados, tabela por posição, cabeçalhos, regiões focáveis, navegação interna, estilos de impressão e limitações visíveis. Sem JavaScript, recursos externos ou caminhos/identificadores dos documentos. Alternativas: `--format text` ou `--format json` (canónico, sem modificar o conteúdo declarado). Código 0 significa apresentação completa de diagnóstico estruturalmente coerente, mesmo se o lote declara falhas; 2 diagnóstico inválido; 1 falha de transporte. Não confundir este código com o processo original. Provas do percurso a partir do auditor real com dados fictícios, originais removidos, limites, mutações, HTML estático e CLI. Testes estruturais de acessibilidade não substituem teste em browser ou revisão humana. F06.3 continua aberta.

### HTML direto da conferência

```text
python -m scripts.report_audit --item a2-zip relatorio.zip --item inventory-summary resumo.json --format html --output diagnostico.html
```

O painel pode ser produzido numa única invocação, sem gravar ou reler JSON intermédio. Reutiliza o mesmo contrato fechado e as mesmas tabelas da apresentação guardada; a proveniência visível distingue conferência desta invocação de diagnóstico recebido, e o código de diagnóstico apresentado não promete sucesso da escrita final. Mantêm-se os códigos do auditor 0/1/2, incluindo saída completa em caso de falhas individuais. A API e as saídas anteriores do visualizador permanecem disponíveis. O contrato partilhado valida também o resultado produzido antes de o publicar. Testes de equivalência das tabelas, códigos, erro de escrita e seleção inválida antes da leitura. Não acrescenta capacidades de execução ou autenticação.

### Diagnósticos com metadados nativos (v2)

O painel aceita diagnósticos v1 dos nove tipos anteriores e v2 com os seis tipos nativos adicionais. O produtor emite v2 apenas quando a seleção inclui pelo menos um tipo novo, mesmo que o documento falhe. O consumidor valida os tipos por versão e rejeita combinações incoerentes. O HTML identifica a versão e distingue integridade física A1 de correspondência com a fixture e licença do checkout corrente. Os diagnósticos v1 conservam os formatos existentes. Mantêm-se o limite de 32 documentos e a proveniência distinta entre conferência atual e diagnóstico guardado.

### Diagnósticos de documentos de origem (v4)

A conferência aceita também `inventory-projection` (inventário v6 guardado: apenas campos usados pela projeção do resumo, não validação integral de todos os campos), `nvidia-inventory` (consulta NVIDIA guardada) e `queue-snapshot` (descrição JSON v1 da fila). O relatório continua a conter apenas estados, tipos, posições e contagens, sem caminhos, chaves ou valores de hardware. A limitação da projeção é visível no HTML e texto. O painel aceita v1–v4 e a versão mínima necessária é determinada pelos tipos, independentemente da ordem ou de falhas de leitura. Os lotes antigos mantêm os formatos e textos anteriores. Não abre a fila real, recolhe hardware ou autoriza tarefas. Limites por documento: 1 MiB, 64 KiB e 3 MiB respetivamente; 32 documentos e diagnóstico até 16 KiB. F06.3/F02.1 permanecem abertas.

### Diagnósticos de comparação de inventários (v5)

`inventory-comparison` confere a comparação declarativa v1 guardada, incluindo distribuição de VRAM opcional, sem reler originais. O painel mostra apenas estado, tipo, posição e contagens do diagnóstico, não valores ou identidade. V5 exige esse tipo; sem ele mantêm-se os contratos v1–v4 e respetiva ordem. Limite de entrada da comparação 128 KiB; diagnóstico 16 KiB, até 32 documentos. Coerência não comprova observações, cronologia nem capacidade de cálculo.

### Diagnósticos guardados em lotes documentais (v6)

O tipo `audit-diagnostic` representa a conferência estrutural de um diagnóstico previamente guardado. O painel indica que os originais não são relidos nem as falhas internas reclassificadas. Uma entrada coerente não significa que o lote original foi bem-sucedido. O diagnóstico exterior continua limitado a 32 posições e 16 KiB; conserva a versão mínima necessária quando os tipos mais recentes não estão presentes. Sem recursão, caminhos privados ou recursos externos. F06.3 permanece aberta.

O painel v7 distingue os três tipos do caderno portátil: formato do caderno, integridade interna ZIP e correspondência com checkout local. A última não autentica a origem; a primeira não valida conteúdo das notas. A seleção de um tipo novo determina v7 mesmo com falhas; diagnósticos v1–v6 continuam suportados.

### Comparar diagnósticos guardados

```sh
python -m scripts.report_audit_compare compare lote-a.json lote-b.json --output diferencas.json
python -m scripts.report_audit_compare verify diferencas.json --format text
```

A comparação v1 reúne marginais por tipo e estado dos diagnósticos v1–v7 (até 32 posições e 16 KiB por entrada). A diferença é segundo menos primeiro, não uma transição de documento: não emparelha posições, não identifica originais, não estabelece cronologia nem reclassifica estados. Tipos ausentes num lado contribuem zero; todos os tipos presentes na união são representados em ordem canónica. O consumidor autónomo verifica contagens, diferenças, ordem, versões mínimas e conservação dos totais (limite 32 KiB). Não autentica a comparação nem confirma os originais. Código 0 significa comparação/apresentação coerente, mesmo com falhas declaradas; 1 leitura/publicação; 2 estrutura inválida. A saída explícita exige destino novo e hard links num diretório estável; sem execução científica. F06.3 permanece aberta.

### Diagnóstico v8: comparações guardadas

O tipo explícito `audit-comparison` confere a comparação de distribuições, sem reler originais ou os dois diagnósticos de origem. Exige diagnóstico exterior v8 mesmo em caso de falha; v1–v7 mantêm os tipos e versões anteriores. O comando de comparação aceita agora diagnósticos v8: a comparação passa a v2 apenas quando um lado é v8. Comparações v1 continuam limitadas a fontes v1–v7. O conteúdo é marginal, sem recursão ou emparelhamento. O painel e dossier apresentam o tipo e o estado declarado; não autenticam fontes. Limites anteriores mantidos. F06.3 aberta.

### Conferir correspondência e apresentar diferenças em HTML

```sh
python -m scripts.report_audit_compare verify diferencas.json --previous lote-a.json --current lote-b.json --format html --output diferencas.html
```

Sem fontes, `verify` confere apenas a estrutura. Com ambos os diagnósticos explicitamente escolhidos, recalcula a projeção e exige igualdade integral de marginais, versões, totais e diferenças. Igualdade marginal não prova identidade de documentos, ordem das posições ou cronologia. Um único argumento de fonte é seleção inválida; divergência devolve 2 sem publicar, falha de leitura 1. JSON conserva o contrato v1/v2 sem acrescentar uma prova persistente de correspondência. O texto do modo com fontes e o HTML distinguem a proveniência; `compare --format html` também apresenta as diferenças acabadas de calcular. HTML estático com tabelas, cabeçalhos, regiões focáveis, navegação local, impressão e sinais explícitos. Sem JavaScript ou recursos externos. A prova de browser real deste novo HTML permanece pendente; F06.3 aberta.
