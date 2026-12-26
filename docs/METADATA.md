# Relatório local consolidado — entrega A2

O relatório reúne três descrições declarativas existentes numa única saída JSON: referências v1, diferenças v1 e inventário v6 (ou resumo JSON v1 explicitamente selecionado). Não executa a CLI Rust, não recolhe hardware, não lê ficheiros indicados pelo documento e não executa tarefas. Usar apenas metadados fictícios ou próprios autorizados, sem dados biológicos ou clínicos.

## Contrato de entrada v1

O comando lê um objeto JSON UTF-8 por stdin ou por ficheiro local explícito (`--input FICHEIRO`), até 1 MiB, com exatamente quatro campos:

| Campo | Contrato |
|---|---|
| schema_version | Inteiro 1 |
| references | Saída de `describe-manifest 1` para o manifesto atual |
| comparison | Saída de `describe-comparison 1` que inclui esse mesmo manifesto como lado atual |
| inventory | Inventário v6 por defeito; resumo JSON v1 apenas com `--inventory-kind summary` |

As duas descrições devem coincidir em identidades e digests do manifesto atual, independentemente da ordem das referências. Não se admite uma descrição de um manifesto diferente, mesmo com a mesma contagem. Os validadores existentes rejeitam versões, duplicados, digests, estados e contagens incoerentes. Não se certifica a existência nem o conteúdo das referências.

## Experimentar sem observar hardware

A partir da raiz do checkout, criar uma entrada fictícia com este código Python (por exemplo, numa sessão interativa). Os dois ficheiros de fixture correspondem à mesma comparação; os testes Rust confirmam as descrições contra o executável real.

```python
import json
from pathlib import Path
from scripts.demo_panel import fixture_inventory

fixtures = Path("tests/fixtures")
data = {
    "schema_version": 1,
    "references": json.loads((fixtures / "a2-current-v1.json").read_text(encoding="utf-8")),
    "comparison": json.loads((fixtures / "panel-comparison-v1.json").read_text(encoding="utf-8")),
    "inventory": fixture_inventory(),
}
Path("entrada-a2.json").write_text(json.dumps(data), encoding="utf-8")
```

Em Linux ou Windows cmd.exe:

```sh
python scripts/metadata_report.py < entrada-a2.json > relatorio-a2.json
```

Em PowerShell:

```powershell
cmd /c "python scripts\metadata_report.py < entrada-a2.json > relatorio-a2.json"
```

Confirmar código de saída 0; não consumir ficheiros vazios ou parciais. Remover apenas os dois ficheiros descartáveis criados para este exemplo quando já não forem necessários. Não os publicar no Git.

## Produzir as duas descrições numa só leitura

Em alternativa aos comandos separados, `biolab-core describe-pair 1` recebe os dois manifestos TSV separados por uma linha `---` e devolve o objeto com `schema_version`, `references` e `comparison`. Os dois relatórios pertencem ao mesmo documento validado e preservam os contratos anteriores. Exemplo apenas com a fixture própria, depois de `cargo build --locked --offline`, em Linux:

```sh
target/debug/biolab-core describe-pair 1 < tests/fixtures/panel-comparison-v1.tsv > descricoes-a2.json
```

Em Windows cmd.exe, usar `target\debug\biolab-core.exe describe-pair 1 < tests\fixtures\panel-comparison-v1.tsv > descricoes-a2.json`. Confirmar código de saída 0. Para obter o envelope A2 sintético, em Python interativo:

```python
import json
from pathlib import Path
from scripts.demo_panel import fixture_inventory

data = json.loads(Path("descricoes-a2.json").read_text(encoding="utf-8"))
data["inventory"] = fixture_inventory()
Path("entrada-a2.json").write_text(json.dumps(data), encoding="utf-8")
```

O consumidor A2 continua a validar ambos os relatórios, independentemente do produtor. Os testes integrais comparam bytes JSON e HTML do fluxo conjunto e separado. Eliminar apenas os ficheiros descartáveis criados para este exemplo. A descrição conjunta não recolhe inventário, inicia processos externos ou autoriza tarefas.

## Consumir a descrição Rust e um inventário guardado diretamente

Com `--inventory FICHEIRO`, a entrada principal (stdin ou `--input`) contém apenas a resposta v1 de `describe-pair`; o ficheiro contém o inventário v6 previamente guardado. Não é necessário construir o envelope manualmente. Os dois documentos devem somar no máximo 1 MiB em bytes, incluindo espaços. A opção rejeita um envelope que já contenha inventário, em vez de substituir dados silenciosamente.

Exemplo, com ficheiros locais escolhidos pelo operador e dados próprios autorizados ou sintéticos (Linux ou cmd.exe):

```sh
python scripts/metadata_report.py --inventory "inventario-v6.json" --format html < descricoes-a2.json > relatorio-a2.html
```

Em PowerShell, usar a redireção do cmd.exe, como nos exemplos anteriores. Para JSON, omitir `--format html`. Confirmar primeiro o código 0 do produtor Rust e depois o código 0 do relatório. O modo envelope anterior continua disponível e ambos produzem os mesmos bytes para dados equivalentes.

O único caminho lido é o argumento explícito do operador; o documento nunca escolhe caminhos. Usar ficheiros regulares locais estáveis, sob controlo do operador, não dispositivos, pipes ou caminhos remotos. A verificação de tipo antes e após abertura é um diagnóstico, não isolamento nem proteção contra substituição concorrente maliciosa do caminho. Ficheiro ausente ou erro de leitura devolve 1, tipo não regular ou dados inválidos devolvem 2, sem stdout de sucesso. Nenhuma recolha nova de hardware ou processo adicional é iniciado.

### Abrir dois documentos guardados sem pipe

```sh
python scripts/metadata_report.py --input "descricoes-a2.json" --inventory "inventario-v6.json"
```

Também é possível fornecer o envelope completo por `--input`, sem `--inventory`. A opção explícita não consulta stdin, não executa produtores e conserva a mesma saída JSON/HTML/ZIP. Os ficheiros devem ser regulares, locais e estáveis, escolhidos pelo operador; o limite combinado mantém-se em 1 MiB. Não há proteção contra substituição concorrente do caminho. Ficheiro ausente ou falha de leitura devolve 1; tipo não regular, excesso ou conteúdo incoerente devolve 2, sem stdout de sucesso. A saída binária continua a exigir redireção adequada ao shell.

### Reutilizar o resumo JSON v1 sem conservar o inventário bruto

O resumo produzido por `hardware_summary --format json` também pode alimentar o A2:

```sh
python scripts/metadata_report.py --input "descricoes-a2.json" --inventory "resumo-atual.json" --inventory-kind summary --format zip
```

O mesmo modo aceita o envelope completo em stdin ou `--input`, com o resumo no campo `inventory`, e os formatos JSON, HTML e ZIP. O tipo é escolhido explicitamente pelo operador; o modo por defeito continua a exigir o inventário v6. Não se deteta automaticamente a versão nem se substitui um inventário presente no envelope. O resumo é validado integralmente pelo mesmo validador usado na comparação de resumos; as descrições de referências e diferenças continuam a ser confrontadas. A saída é equivalente byte a byte à do inventário correspondente. O limite combinado, os códigos de saída e a verificação de pacote mantêm-se. Para guardar o ZIP usar a redireção binária adequada ao shell, conforme abaixo. Não há nova recolha de hardware, eliminação de ficheiros, anonimização garantida ou autorização de tarefas.

A prova integral `tests/e2e_metadata.py` confronta também o fluxo com resumos e o executável Rust real: dois manifestos próprios de 256 referências disjuntas, ordem atual inversa, 512 diferenças, resumo produzido pela CLI Python e três formatos por ficheiro sem conservar inventário bruto. Compara os bytes com o percurso anterior, verifica o ZIP pela CLI existente e regista `A2_SUMMARY_MAX` (contagens, bytes e SHA-256). Rejeita ainda ausência de resposta dos produtores, descrição incompatível, tipo de inventário incorreto e contagem de registos malformada, nos três formatos. Executar no job Rust existente, após `cargo build --locked --offline`, com `python -m unittest discover -s tests -p e2e_metadata.py -v`. Esta é prova de integração de software sintético, não uma medição de desempenho, validação física ou científica.

## Descritor de adaptador declarado (opcional)

`--adapter FICHEIRO` acrescenta ao relatório a resposta guardada de `biolab-core describe-adapter 1` (ver CORE.md). O ficheiro é lido apenas pelo caminho indicado explicitamente e conta para o limite combinado de 1 MiB com a entrada principal e o inventário. O consumidor revalida o contrato integral: campos exatos, versão `MAJOR.MINOR.PATCH`, backend `cpu`/`cuda`/`rocm`/`sycl`, limites dos requisitos, coerência VRAM/backend, rede `none` e os quatro indicadores `artifact_verified`, `resources_reserved`, `execution_authorized` e `review_verified` obrigatoriamente `false`. Qualquer violação devolve código 2 sem relatório, incluindo um ficheiro com JSON `null` ou outro valor que não seja o objeto do contrato: a opção presente nunca equivale a omiti-la. Ficheiro ausente devolve código 1.

Com descritor, o JSON ganha o campo `adapter` (cópia validada) e o HTML uma secção "Adaptador declarado" com unidades explícitas; o ZIP contém as duas representações. Sem a opção, os bytes JSON/HTML/ZIP são idênticos aos anteriores. O E2E de browser existente abre também o relatório com descritor (navegação para `#adaptador`, foco, tabela de requisitos e largura de 640/1280 px, sem transbordo) nos dois SO do CI. Os requisitos declarados **não são comparados** com o inventário: o relatório não emite veredicto de compatibilidade, não seleciona backend, não reserva recursos e não autoriza execução. Exemplo com fixtures sintéticas, em Linux:

```sh
target/debug/biolab-core describe-adapter 1 < tests/fixtures/adapter-descriptor-v1.tsv > adaptador.json
python scripts/metadata_report.py --format html --adapter adaptador.json < entrada-a2.json > relatorio-a2.html
```

Confirmar código 0 em ambos os passos antes de consumir os ficheiros; remover os descartáveis no fim.

## Fila persistente: diagnóstico de snapshots e integração A2

O operador pode guardar a resposta de `describe-queue 1` para analisar uma cópia local estável da fila (não uma sessão ativa). O consumidor não abre a fila de trabalho, não a bloqueia, não altera estados e não consulta processos. Exemplo em Linux ou cmd.exe, com dados próprios autorizados ou uma fixture sintética:

```sh
biolab-core describe-queue 1 < fila-copia.tsv > fila-descrita.json
python -m scripts.queue_summary --input fila-descrita.json --output resumo-fila.json
python -m scripts.metadata_report --input entrada-a2.json --queue fila-descrita.json --format html > relatorio-a2.html
```

Em PowerShell, usar a redireção do cmd.exe como nos exemplos anteriores. Confirmar o código 0 de cada produtor e consumidor. `queue_summary` aceita também stdin binário quando não há `--input`; `--queue` é sempre um caminho local explícito do operador. A descrição JSON da fila tem um limite independente de 3 MiB, que comporta a resposta canónica para 10 000 tarefas no limite do contrato. O envelope A2, o inventário e o descritor continuam sujeitos ao limite combinado de 1 MiB; o ZIP continua limitado a 1 MiB.

A descrição v1 é revalidada integralmente: campos e indicadores exatos, IDs positivos estritamente crescentes até 2^53-1, chaves únicas e identificadores canónicos, seis estados fechados, 0–1000 tentativas, tentativas positivas nos estados que exigem passagem por running, e contagens declaradas coincidentes com os registos. Fila vazia válida. JSON duplicado, nulo, truncado, incoerente, versão desconhecida ou excesso é recusado (código 2); falha de transporte devolve 1. Nenhum relatório parcial é publicado.

O resumo JSON v1 autónomo e o campo opcional `queue_summary` no relatório A2 são a mesma projeção: número de tarefas, contagens dos seis estados, soma de tentativas, número de tarefas queued/interrupted com tentativas esgotadas e `fifo_head_exhausted` (true/false para a primeira tarefa queued, null se não existir). Os indicadores `snapshot_verified`, `execution_authorized` e `review_verified` são sempre false. O HTML apresenta os mesmos agregados, com navegação e tabela; o ZIP inclui ambas as representações verificáveis com a CLI existente. Sem a opção, os formatos anteriores mantêm os mesmos bytes. Não são republicados IDs, chaves ou identificadores de adaptadores da fila; isto não garante anonimização de todo o relatório. Não há associação entre a fila, referências, inventário ou descritor. Um estado running não comprova processo vivo; succeeded não comprova resultado científico; a observação FIFO não é uma decisão de admissão nem uma instrução de recuperação. Não inferir causa de falha ou estado atual. Usar apenas cópias próprias autorizadas; não publicar snapshots brutos.

Provas previstas: validador Python, CLI com ficheiro e stdin, descritor Rust real até ao limite, exportações JSON/HTML/ZIP, verificador de pacote e browser nos jobs existentes. F02.2/F06.3 permanecem abertas; sem executor ou prova de recuperação de um processo real.

## Comparar duas descrições guardadas da fila

A comparação é um diagnóstico offline, não uma consulta de processos ou um histórico de execução. Guardar as duas descrições Rust v1 em ficheiros estáveis e escolher explicitamente os lados anterior e atual:

```sh
python -m scripts.queue_compare --previous fila-anterior.json --current fila-atual.json --output comparacao-fila.json
python -m scripts.metadata_report --input entrada-a2.json --queue fila-atual.json --previous-queue fila-anterior.json --format zip > relatorio-a2.zip
```

Cada descrição tem o seu limite de 3 MiB; o envelope A2 anterior mantém 1 MiB combinado e o ZIP mantém 1 MiB. `--previous-queue` sem `--queue` é erro 2. A CLI autónoma usa dois caminhos explícitos, não stdin. Ambos os contratos completos são validados antes de produzir resultados. Falhas de transporte devolvem 1 e entradas inválidas 2, sem publicar relatório parcial. As saídas mantêm exatamente o formato e os bytes anteriores se a opção não for usada.

Uma correspondência exige o mesmo ID, chave e identificador de adaptador declarados nos dois lados. ID igual com chave ou adaptador diferente é conflito contado separadamente nos dois lados. ID presente apenas num lado é exclusivo desse lado, mesmo que a chave apareça com outro ID; não inferir renomeações. A comparação linear preserva as contagens: em cada estado, total anterior = soma da linha da matriz + exclusivos anteriores + conflitos anteriores; total atual = soma da coluna + exclusivos atuais + conflitos atuais. A soma de todos os pares da matriz é o número de correspondentes; a soma dos aumentos, diminuições e igualdades de tentativas também. Diminuição de tentativas é observação, não diagnóstico causal. Não interpretar diferenças entre estados como transições diretas ou legais.

O resultado JSON v1 autónomo contém os dois resumos, matriz de seis por seis estados, exclusivos e conflitos por lado/estado, correspondências e alterações de estado/tentativas. Os indicadores same_queue_verified, chronology_verified, execution_authorized e review_verified são sempre false. Não republica identificadores, chaves ou adaptadores. O A2 acrescenta `queue_comparison` e usa o mesmo resumo atual em `queue_summary`; HTML apresenta as contagens e tabelas navegáveis, ZIP contém as representações geradas da mesma projeção. O verificador ZIP continua a verificar apenas integridade estrutural e hashes, não semântica de relatórios de terceiros. O teste integrado confronta os membros com as exportações individuais e os agregados do produtor; não substitui verificação de autenticidade.

F02.2/F06.3 permanecem abertas; a comparação não abre a fila de trabalho, não muda estados, não autoriza nem inicia tarefas.

### Desempenho da comparação de filas (opt-in)

A CLI autónoma valida cada descrição uma única vez: primeiro a anterior, antes de abrir a atual, e depois a atual. Reutiliza os dois resumos validados na comparação linear de IDs. Os bytes JSON brutos deixam de ficar retidos após a descodificação; não se altera a estrutura de saída, os limites nem as verificações de identidade e consistência. Não se muda a persistência Rust, nem se infere um histórico real.

```text
python -m scripts.benchmark_queue_compare --samples 31
```

O benchmark usa ficheiros temporários sintéticos com 1, 100 e 10 000 tarefas por lado, sobreposição parcial de IDs, conflitos de identidade e estados variados. Compara o caminho anterior (retenção dos bytes e segunda validação da descrição anterior) com o atual, alternando a ordem após aquecimento e verificando a igualdade canónica fora da medição. Mede leitura, descodificação, validação e comparação; exclui a criação de fixtures, arranque de processo e serialização final. Regista mediana e p95 em nanossegundos, e pico de alocações rastreadas em execução separada (não RSS). Cache de disco não purgada; não representa I/O a frio. Registar SHA, SO, Python e hardware antes de interpretar os resultados; testes normais não impõem tempos mínimos. Não mede trabalho científico ou execução de tarefas.

**Evidência local (2026-12-15):** Linux x86_64, CPython 3.13.5, Intel Xeon Platinum 8573C, ambiente partilhado. Reconstrução dirigida dos cinco ficheiros de execução, confirmados por hashes Git no HEAD `f88f5d217d70ff424e22a63021772420d162e6fb`: comparação, resumo, benchmark, leitor e fronteira CLI. Foram copiadas apenas as funções efetivamente utilizadas de `panel_contract.py` (require, fields, identity e expressão IDENTIFIER) e `hardware_summary.py` (unique_object, reject_constant), não os módulos completos. Não é uma execução de checkout integral. Duas execuções de 31 amostras por estratégia/caso, com equivalência canónica confirmada:

| Tarefas por snapshot | Medianas retido → validação única (ms, duas execuções) | Pico rastreado retido → validação única (bytes, duas execuções) |
| --- | --- | --- |
| 1 | 0,065→0,062; 0,069→0,062 | 24 573→24 525; 24 521→24 520 |
| 100 | 0,967→0,817; 0,938→0,773 | 155 863→136 777; 155 921→136 890 |
| 10 000 | 121,903→97,392; 103,223→80,542 | 15 438 473→13 480 201; 15 438 319→13 480 099 |

No caso máximo: 20,11–21,97% menos tempo mediano (1,25–1,28×) e 12,68% menos pico rastreado. P95 máximo: 176,739→159,826 ms e 114,309→92,616 ms; p95 dos casos menores misto. Verificações dirigidas de equivalência, duas validações, conflitos por conjunto independente (1071), CLI 0/1/2 e não leitura do segundo lado inválido: PASS após corrigir o valor esperado inicialmente incorreto no teste local, sem alteração ao código de produção. CI integral e medições Windows/máquinas de referência permanecem necessários. Sem extrapolar para 10×, RSS ou ciência.

## Diagnóstico agregado de mensagens (opcional)

Guardar a resposta do validador Rust, não os frames no relatório:

```text
python -m scripts.exchange_log_pack --demo --output lote.bin
biolab-core check-exchange-log 1 < lote.bin > mensagens.json
python -m scripts.metadata_report --input entrada-a2.json --exchange-summary mensagens.json --format zip > relatorio-a2.zip
```

Confirmar código 0 de cada comando; em PowerShell usar a redireção binária do cmd.exe. A opção aceita um caminho local explícito e um máximo independente de 4096 bytes, com JSON UTF-8 sem chaves duplicadas. Valida campos exatos, tipos, versão e indicadores falsos, 1–32 pares, soma ok/rejected e limites de 65536 bytes por payload. Para fixture-echo, bytes de resposta não excedem ok × 65536 e a diferença entre bytes de pedido e resposta está entre zero e rejected × 65536. Estes controlos só comprovam coerência matemática declarada.

JSON, HTML navegável e ZIP apresentam o mesmo agregado; sem a opção, os formatos anteriores permanecem byte a byte. A opção compõe com descritor e snapshots de fila, mas não estabelece qualquer relação entre eles. Não recebe, republica ou revalida frames, IDs ou payloads; não autentica a origem do agregado, não confirma transporte, artefactos, processos, execução ou revisão. O ZIP mantém o limite anterior e o verificador de pacote continua estritamente estrutural. Falhas de leitura dão código 1; dados inválidos dão código 2, sem saída parcial. F02.1/F06.3 abertas.

## Exportação HTML local

O mesmo envelope validado também pode ser convertido num relatório HTML autónomo, sem servidor, JavaScript, recursos externos ou execução de tarefas:

```sh
python scripts/metadata_report.py --format html < entrada-a2.json > relatorio-a2.html
```

Em PowerShell, usar `cmd /c "python scripts\metadata_report.py --format html < entrada-a2.json > relatorio-a2.html"`. Confirmar código de saída 0 antes de abrir o HTML no navegador. Guardar o relatório apenas num local escolhido pelo operador; remover o ficheiro descartável próprio quando deixar de ser necessário.

O HTML apresenta as referências pela ordem de origem, as diferenças ordenadas, ambos os digests e ausências explícitas, o resumo filtrado do inventário e as limitações. Inclui navegação interna, regiões nomeadas e tabela de diferenças deslocável por teclado em ecrãs estreitos. Não contém estados de experiências fictícios: representa apenas o envelope declarado. Não prova autenticidade, conteúdo, revisão ou capacidade de cálculo. A opção `--format json` é equivalente à invocação sem opção; a demonstração portátil A1 não é alterada.

## Pacote portátil de metadados

A opção `--format zip` produz JSON e HTML a partir do mesmo envelope validado, numa única invocação. Funciona com o envelope completo em stdin ou `--input`, ou com a descrição Rust e a opção `--inventory`.

Em Linux ou Windows cmd.exe:

```sh
python scripts/metadata_report.py --inventory "inventario-v6.json" --format zip < descricoes-a2.json > relatorio-a2.zip
```

Em PowerShell, usar a redireção binária de cmd.exe:

```powershell
cmd /c "python scripts\metadata_report.py --inventory inventario-v6.json --format zip < descricoes-a2.json > relatorio-a2.zip"
```

Confirmar o código de saída 0 antes de extrair. O ZIP contém exatamente quatro membros:

| Membro | Conteúdo |
|---|---|
| relatorio.json | Relatório JSON existente |
| relatorio.html | Relatório HTML autónomo existente |
| LEIA-ME.txt | Instruções e limitações |
| SHA256SUMS | Hashes SHA-256 dos três restantes membros |

Os bytes dos dois relatórios são iguais aos das exportações individuais para os mesmos dados. O limite de saída de 1 MiB do ZIP é distinto do limite combinado da entrada; inclui cabeçalhos, nomes, manifesto e registo final. O produtor partilha esse limite com o verificador e rejeita excesso antes de calcular hashes ou construir o ZIP. As regressões verificam a fronteira exata e o excesso de um byte no produtor de baixo nível, além do relatório máximo de referências. Não implica que o envelope A2 atual possa atingir o limite de saída. O ZIP usa nomes, atributos e datas fixos e não comprime os membros. A igualdade multiplataforma deve ser confirmada comparando as linhas A2_PACKAGE dos jobs Rust Windows/Linux do mesmo SHA; o teste regista bytes e SHA-256. Os hashes permitem verificar a integridade face à lista fornecida, não a autenticidade ou a revisão do conteúdo.

Após extração, em Linux, executar `sha256sum -c SHA256SUMS` no diretório extraído. Em Windows, comparar `Get-FileHash -Algorithm SHA256` dos três membros com a lista. A exportação não inclui os documentos de entrada brutos, nomes de dispositivo, executáveis ou recursos científicos. Os identificadores e metadados do relatório podem ser privados: guardar localmente e não publicar no Git. Não é uma release ou assinatura digital.

`python -m unittest discover -s tests -p test_metadata_package.py -v`

A prova integral Rust/Python usa também o modo ZIP e compara os membros com as exportações individuais. A prova de browser descrita em PANEL.md abre o pacote extraído no limite de 256 referências/512 diferenças e confronta todas as células com a fixture original, incluindo digests e ausências. F06.3/F12.2 continuam abertas; o pacote não constitui prova científica nem validação assistiva.

## Saída e limites

A saída inclui `schema_version`, as duas descrições validadas, `inventory_summary` com o texto do consumidor existente, e os indicadores `content_verified`, `review_verified` e `compute_capabilities_verified` sempre falsos. Preserva ordem das listas, digests, ausência explícita, unidades e estados desconhecidos. Campos não consumidos do inventário, como nomes de dispositivo, não são republicados. As referências canónicas são incluídas; não usar identificadores que revelem informação privada.

JSON e HTML determinísticos para a mesma entrada, UTF-8, chaves ordenadas; código 2 e stdout vazio para entrada inválida, código 1 para falha operacional de leitura/escrita (incluindo stdin ausente, fechado ou sem buffer binário; sem fallback textual), código 0 após flush. O leitor comum aplica o mesmo limite em stdin; EOF confirmado com conteúdo inválido continua a devolver 2. O modo `--input` não requer stdin, e as regressões comparam os bytes JSON/HTML/ZIP nos dois transportes. A escrita interrompida pode deixar bytes parciais. Não é verificação criptográfica de conteúdo, avaliação de hardware, autorização, contrato de adaptador executável ou prova científica.

## Validação

`python -m unittest discover -s tests -p test_metadata_html.py -v`

A prova HTML inclui o limite de 256 referências/512 diferenças, rejeições, navegação estrutural e processo real, incluindo a cadeia Rust/Python no CI existente. Não equivale a revisão visual ou assistiva do novo relatório.

`python -m unittest discover -s tests -p test_metadata_report.py -v`

`cargo test --locked --offline --test manifest_cli --test comparison_cli`

As fixtures comuns ligam as provas individuais do produtor e do consumidor. A prova integral adicional, executada no job Rust existente após build e testes da toolchain atual, usa as respostas reais dos dois comandos Rust como entrada do processo Python. Verifica sucesso, incompatibilidade entre duas respostas válidas e ausência de resposta após falha do produtor. Não executa adaptadores nem constitui um orquestrador.

Para repetir localmente: `cargo build --locked --offline` e `python -m unittest discover -s tests -p e2e_metadata.py -v`. Requer o binário em target/debug; ausência do binário falha explicitamente, sem saltar o teste. Python é dependência da prova de integração, não de cargo test. F02.1/F09.1 permanecem abertas; consultar o roadmap.

## Conferência local de integridade do ZIP

Depois de gerar o pacote, antes de o extrair, executar na raiz do checkout:

```sh
python scripts/package_verify.py metadata relatorio.zip
```

Substituir o nome pelo ficheiro regular local escolhido pelo operador. O verificador aceita o formato gerado pelo BioLab, sem compressão e com os quatro membros fixos, até 1 MiB. Antes de abrir o ZIP, confirma a dimensão e contagem exatas do índice, os quatro nomes e o registo final, impedindo que contagens falsas induzam a alocação de listas de membros excessivas. Confronta depois os cabeçalhos locais com o índice central, incluindo nomes, flags, método, CRC, tamanhos e posição física dos membros contíguos. Desde 2026-12-12 exige também que o índice central e o registo final cubram exatamente o resto do pacote: sem bytes antes, entre ou depois das estruturas, sem comentários nem campos extra, num único disco, com os valores fixos dos produtores (versão 2.0, data/hora DOS de 1980-01-01 00:00, byte reservado nulo, iguais no cabeçalho local e no índice) e com cada membro declarado como ficheiro regular Unix 0644 (uma ligação simbólica ou um executável é recusado). Confere ainda o CRC dos dados e a lista SHA256SUMS byte a byte. Após a validação integral das estruturas físicas, usa fatias emprestadas do buffer ZIP para calcular CRC32 de todos os membros (incluindo os vazios e o manifesto) e SHA-256 dos membros de dados, sem os abrir ou copiar. O tamanho do manifesto é confirmado antes desses cálculos e os seus bytes são confrontados com a lista esperada. O ZIP de entrada continua limitado e em memória; não é uma medição de desempenho. É coerência estrutural com o formato fixo: não é um hash do ZIP inteiro, não prova autenticidade e não garante que todos os extratores tratem o pacote com segurança. Não extrai nem interpreta ficheiros e não modifica o pacote. A leitura pressupõe um ficheiro estável, não isolamento contra substituição concorrente. Código 0 confirma a coerência interna, 2 indica pacote inválido/incoerente, 1 falha de transporte. Os hashes podem ser recalculados por quem modifica o pacote; não provam autenticidade, aprovação, conteúdo científico ou segurança de um HTML. Utilizar somente pacotes próprios ou de origem já autorizada. Os produtores e os bytes exportados permanecem inalterados.

## Conferência declarativa de exportações A2 (opt-in)

Além da conferência estrutural anterior, existe uma operação separada para relatórios próprios exportados pelo contrato atual:

```text
python -m scripts.a2_verify json relatorio.json
python -m scripts.a2_verify zip relatorio-a2.zip
```

O verificador aceita ficheiros regulares locais até 1 MiB. Exige JSON canónico do produtor atual (UTF-8, LF, campos e versão exatos, sem duplicados); revalida descrições e correspondência do manifesto atual, descritor opcional, agregados de mensagens e resumos de fila. Confere limites e conservação das contagens por estado, matriz de correspondências, conflitos, alterações de estado/tentativas, indicadores falsos e igualdade entre o resumo atual e a comparação. Os limites de tentativas e o indicador FIFO são confrontados com os agregados disponíveis; não se reconstituem IDs ou snapshots. O inventário textual só é conferido como texto não vazio: não se pode verificar a observação original nem toda a sua plausibilidade a partir da exportação.

Para ZIP, verifica primeiro a integridade estrutural existente, depois o JSON, o texto fixo LEIA-ME e os bytes do HTML gerado pelo renderizador atual a partir desse modelo. Assim, um pacote com hashes recalculados mas representações divergentes é recusado. Não extrai, abre navegador, modifica ficheiros ou publica dados recebidos. A comparação exata com o renderizador atual pode rejeitar exportações de versões antigas; não é um leitor universal de relatórios nem uma prova de segurança do HTML de terceiros. Códigos: 0 coerência declarativa das verificações disponíveis, 2 inválido/incoerente, 1 falha de transporte. Sem autenticação, confirmação de hardware, execução, revisão científica ou autorização; F06.3 permanece aberta.

## Diagnóstico NVIDIA guardado no A2 (opcional)

```text
python -m scripts.metadata_report --input envelope.json --nvidia nvidia.json --format zip > relatorio-a2.zip
python -m scripts.a2_verify zip relatorio-a2.zip
```

O ficheiro NVIDIA é a resposta guardada de `nvidia_inventory.py`, até 64 KiB, validada pelo contrato existente antes de eliminar endereços PCI, versões dos drivers e ordem dos registos. A opção acrescenta apenas uma projeção estruturada: estado da consulta, contagem de registos recebidos e com VRAM/driver conhecidos, distribuição ordenada de VRAM total reportada por registo (valor em bytes e multiplicidade), indicadores de identidade e capacidade falsos. Zero numa observação vazia não equivale a indisponível, inválido ou não suportado (contagens nulas). Sem a opção, os formatos JSON, HTML e ZIP anteriores permanecem inalterados.

O verificador A2 revalida o contrato projetado, limites, unidades, multiplicidades, ordenação e coerência de estados/contagens, bem como a correspondência do HTML no ZIP. O relatório nunca recolhe novas observações, identifica dispositivos, relaciona esta consulta com CIM/PCI, soma VRAM, infere memória disponível ou escolhe backend. As contagens são dos registos recebidos, não uma certificação do hardware físico. Ficheiro ausente: código 1; conteúdo inválido/excessivo: 2; nenhum relatório parcial após falha declarativa. Sem prova de GPU, execução, isolamento ou autorização; F09.1/F06.3 abertas. Testes usam exclusivamente respostas sintéticas do produtor e ficheiros próprios.

## Comparar exportações A2 guardadas

```text
python -m scripts.a2_compare --previous anterior.json --previous-kind json --current atual.zip --current-kind zip --format text
```

O formato de cada ficheiro é explícito (JSON canónico ou ZIP A2); omitir `--format text` para JSON. O anterior é conferido integralmente antes de abrir o atual, até 1 MiB por ficheiro, reutilizando o verificador A2 e, para ZIP, a integridade estrutural e correspondência das representações. Não extrai ficheiros nem abre navegador. Compara os dois manifestos atuais declarados por identificador/digest, publicando apenas contagens; distingue igualdade da projeção textual do inventário e da comparação de manifestos incorporada. Para adaptador e comparação de fila incorporada, publica apenas estado de presença/igualdade; para resumo da fila, mensagens e NVIDIA, compara agregados, com diferença numérica quando ambos são conhecidos. Na distribuição NVIDIA, zero significa que nenhum registo recebido apresenta aquele valor conhecido; uma consulta indisponível ou omitida dá valor desconhecido. Não soma VRAM nem associa dispositivos. O relatório não republica identificadores, digests, versões de driver ou inventário textual; ainda pode conter metadados privados.

A ordem é indicada pelo operador, não cronologia verificada. Igualdade ou diferença não comprova identidade, alteração física, transição real de tarefa, capacidade de cálculo ou execução. Não reconstrói os snapshots nem interpreta duas comparações incorporadas como história contínua. Sem nova autorização ou avaliação científica. Código 0 após saída completa; 2 inválido/incoerente; 1 falha de transporte. Sem relatório parcial após erro declarativo. F06.3 aberta. Testes sintéticos do produtor, quatro combinações de formatos, ZIP estruturalmente válido mas representações divergentes, desconhecidos/zeros, privacidade e códigos de saída.

### Variações de requisitos e de recursos observados

Para perceber se mudou o pedido de um adaptador, a observação guardada ou ambos, comparar dois relatórios já produzidos com `--resource-comparison`. É possível cruzar JSON e ZIP. O exemplo apresenta texto no terminal.

```sh
python -m scripts.a2_compare --previous anterior.json --previous-kind json --current atual.zip --current-kind zip --resource-changes --format text
```

Omitir `--format text` para obter JSON. A opção `--output` exige um ficheiro novo. Cada entrada passa pela verificação A2 completa, incluindo o recálculo das diferenças a partir do descritor e do inventário. Um ZIP tem ainda de reproduzir a projeção HTML. Sem `--resource-changes`, mantêm-se os bytes do modo anterior.

A opção acrescenta `sections.resource_comparison.changes` v1 com as versões presentes, o backend declarado, o tempo limite em segundos, a origem da contagem de CPU e os estados de memória e disco. Para CPU em threads e memória e disco em bytes, `required` é o pedido, `observed` é a observação e `difference` é a observação menos o pedido. O campo `delta` de cada grandeza é o valor atual menos o anterior.

| Exemplo fictício | Anterior | Atual | Variação |
|---|---:|---:|---:|
| Threads pedidas | 4 | 6 | +2 |
| Threads visíveis ao processo | 4 | 4 | 0 |
| Diferença em threads | 0 | -2 | -2 |

O valor `null` significa que não é possível calcular a variação. Uma projeção em falta conserva o estado de ausência. O pedido de VRAM tem indicação explícita de presença. A distribuição de VRAM do inventário gráfico, a da consulta NVIDIA e a de memória livre da telemetria permanecem separadas. A variação de contagem refere-se a registos conhecidos de um dado tamanho. Uma consulta disponível pode ter zero registos desse tamanho. Uma consulta indisponível deixa a contagem desconhecida. Só se calcula a diferença por tamanho quando existe um registo e um pedido de GPU.

O relatório não consulta hardware, não relaciona dispositivos, não soma a memória de placas diferentes e não verifica identidade, cronologia ou disponibilidade atual. Não seleciona um backend, não reserva recursos nem autoriza tarefas.

## Limites visíveis do processo

Uma afinidade de 22 processadores lógicos pode coexistir com meio núcleo de quota média. Para distinguir o que o sistema mostra do teto imposto ao grupo, executar na raiz do projeto.

```sh
python -B -m scripts.hardware_inventory --process-limits | python -B -m scripts.hardware_summary --process-limits
```

O produtor aceita a opção tanto por módulo como pelo caminho do script. O consumidor aceita também `--input FICHEIRO`, `--format json` e `--output NOVO_FICHEIRO` com as garantias de entrada e publicação já existentes. Usar os nomes completos das opções. Os contratos v6 e o resumo v1 continuam a ser produzidos por defeito, sem observação de limites. Uma saída com limites requer a opção em ambos os lados.

Com a opção, o documento `local_process_observation` v1 contém `inventory` v6 e `limits`. O resumo JSON `declared_process_summary` v1 contém `inventory_summary` validado e os limites declarados. Os quatro indicadores `parent_limits_verified`, `effective_capacity_verified`, `resources_reserved` e `execution_authorized` são obrigatoriamente falsos. Estes documentos descritivos têm [modos de entrada próprios em A2](#limites-do-processo-no-relatório-a2). Continuam a ser recusados como inventário v6 simples.

| Origem | Medida | Interpretação |
|---|---|---|
| Linux, `cgroup_v2_current` | `cpu_quota_us` e `cpu_period_us` | Orçamento de tempo de CPU em microssegundos por período. A razão é uma média, sem identificar núcleos. |
| Linux | `memory_max_bytes` e `pids_max` | Tetos do grupo em bytes e tarefas. O limite de tarefas inclui threads. `max` indica ausência desse teto no grupo visível. |
| Windows x64, `windows_job_current` | `cpu_rate_per_10000` | Em `hard_cap`, 455 representa 4,55% da base de CPU do Job Object. Não converter esta percentagem em núcleos. Outros modos ficam sem taxa fixa. |
| Windows x64 | `job_memory_bytes`, `process_memory_bytes` e `active_process_limit` | Tetos do grupo, de cada processo e do número de processos ativos. Publicar apenas os campos assinalados pela API. |

O diagnóstico lê os limites antes e depois do inventário. Em Linux exige uma única hierarquia v2 identificável, montagem visível em `/sys/fs/cgroup`, dispositivo coerente e um percurso sem ligações simbólicas. Recusa percursos ambíguos, componentes fora da lista permitida e profundidade superior a 32. Em Windows consulta o Job Object atual sem criar ou alterar grupos. Não se exportam nomes de grupos, caminhos de pertença ou identidades de diretório.

`observed` descreve uma leitura coerente. `partial` assinala campos em falta ou outro modo de controlo de CPU. `null` significa sem valor reportado e zero permanece zero. `no_job` significa que o processo Windows não está associado a um Job Object. Em `invalid`, `unavailable`, `unsupported` ou `unstable`, não se conservam limites. O consumidor recusa incoerências de tipo, unidade, estado, sistema e autorização. Nem a repetição da leitura nem o resumo de um ficheiro guardado autenticam o ambiente. Os grupos superiores, as outras utilizações, a pressão de memória e a capacidade efetiva continuam fora do âmbito.

Para repetir os testes do contrato em Python, usar `python -B -m unittest tests.test_process_limits tests.test_process_limits_summary`. Só no Windows x64 sem elevação, `python -B -m unittest tests.offline_windows_process_limits` cria um Job Object temporário apenas para o leitor de teste e confere as medições com os limites configurados. Não usa VHDX, rede, adaptadores ou dados científicos.

### Limites do processo no relatório A2

Para guardar uma observação reduzida, usar a saída conjunta de `hardware_inventory` e `hardware_summary`. O exemplo pressupõe `par.json` e `descritor.json` já produzidos por `describe-pair 1` e `describe-adapter 1`. Escolher destinos novos. A saída com limites contém dados do equipamento. Mantê-la local.

```sh
python -B -m scripts.hardware_inventory --process-limits | python -B -m scripts.hardware_summary --process-limits --format json --output grupo.json
python -B -m scripts.metadata_report --input par.json --inventory grupo.json --inventory-kind process-summary --structured-inventory --adapter descritor.json --resource-comparison --format zip --output grupo-a2.zip
python -B -m scripts.a2_verify zip grupo-a2.zip
```

Uma observação completa guardada com `hardware_inventory --process-limits` também é aceite com `--inventory-kind process`. As duas entradas representam a mesma observação e produzem os mesmos bytes em JSON, HTML e ZIP. O tipo é escolhido pelo operador, nunca inferido pelo conteúdo. Os dois modos exigem `--structured-inventory`. O descritor e a comparação de recursos são opcionais. Não se pode combinar um inventário com os limites guardados noutro ficheiro.

O mesmo ficheiro pode ser usado na [consulta direta de um descritor e na matriz do catálogo](CORE.md#matriz-com-limites-do-processo). Nesses comandos o tipo de entrada é suficiente. A opção `--structured-inventory` pertence ao produtor de relatórios A2.

O relatório A2 v1 acrescenta apenas nestes modos a secção `process_limits` v1, com âmbito `declared_process_limits`. A secção conserva a origem, o estado, os valores e os quatro indicadores falsos acima. A projeção `inventory_details` é validada pelo mesmo contrato dos outros relatórios estruturados. A leitura do documento completo confronta a origem dos limites com o sistema operativo declarado. O resumo guardado omite a identificação da máquina e do SO. O consumidor verifica a coerência da origem e dos campos sem assumir que a observação é autêntica.

| Campo | Como ler |
|---|---|
| `cpu_quota_per_period` | Em Linux, numerador e denominador inteiros reduzidos de quota em µs dividida por período em µs. A quota de 50 000 µs num período de 100 000 µs produz 1/2. Fica `null` sem quota numérica. |
| `limits.values.cpu_rate_per_10000` | No Windows, taxa de CPU do Job Object quando existe teto fixo. O relatório não converte esta taxa numa contagem de núcleos. |
| `memory_comparison` | Com `--resource-comparison`, mostra a memória pedida em bytes e a diferença entre cada teto e o pedido. O limite do Job Object e o limite por processo são tratados separadamente. Sem a opção, o campo é `null`. |

Uma diferença negativa significa que o pedido declarado excede esse teto. Uma diferença positiva não prova disponibilidade. Um teto de zero mantém o valor zero. A ausência de observação e `max` não dão origem a diferenças numéricas. No inventário, a memória total e disponível do sistema e a contagem de processadores visíveis permanecem separadas destes limites.

```sh
python -B -m scripts.a2_compare --previous anterior.json --previous-kind json --current grupo-a2.zip --current-kind zip --resource-changes --format text
```

Quando pelo menos um relatório contém a secção, a comparação mostra se foi acrescentada, omitida, alterada ou mantida. `--resource-changes` conserva os dois lados e calcula a variação do valor anterior para o atual. A fração de CPU é comparada sem arredondar, mesmo com períodos diferentes. Não há subtração entre Linux e Windows, entre tarefas e processos ou quando falta um dos valores. Esta comparação não comprova identidade do grupo nem ordem cronológica.

O verificador A2 recalcula as frações, os pedidos e as diferenças, confronta os tipos JSON e volta a gerar o HTML do ZIP. O dossier `workspace_dossier` utiliza a mesma apresentação após a conferência. Os modos anteriores mantêm os bytes existentes. Os leitores antigos que desconhecem o campo recusam os novos documentos. Para interoperar com esses leitores, usar as entradas normais `inventory` ou `summary` e manter a observação do processo em separado.

Para validar o contrato novo sem dados da máquina, executar `python -B -m unittest discover -s tests -p test_a2_process_limits.py`. A bateria `python -B -m scripts.run_ci_tests metadata` inclui a passagem pela CLI Rust compilada localmente.

## Vista de leitura A2

Para abrir uma exportação A2 num ecrã estreito, gerar uma vista a partir do JSON canónico ou do ZIP correspondente. Escolher o tipo de entrada explicitamente.

```sh
python -B -m scripts.a2_view zip relatorio.zip --output vista.html
python -B -m scripts.a2_view json relatorio.json --verify vista.html
```

Os exemplos pressupõem duas representações do mesmo modelo. O leitor usa a conferência integral da exportação v1. Para ZIP, confirma estrutura, manifesto, instruções e as representações originais. A seguir produz HTML de leitura a partir do modelo validado. Não copia o HTML recebido. A vista conserva as tabelas e os títulos, mostra os rótulos nas células em ecrãs estreitos e permite percorrer o índice por teclado. As apresentações v1 e os verificadores anteriores mantêm o contrato original.

Se o relatório contém uma comparação de fila guardada com `--previous-queue` e `--queue`, indicar ambas as descrições para acrescentar a [conferência de reabertura](CORE.md#conferência-de-reabertura).

```sh
python -B -m scripts.a2_view zip relatorio.zip --before antes.json --after depois.json --output vista-fila.html
python -B -m scripts.a2_view zip relatorio.zip --before antes.json --after depois.json --verify vista-fila.html
```

Sem o par, a vista não infere a reabertura dos agregados. Com o par, exige igualdade integral da matriz, estados, tentativas e contadores da comparação A2 reconstruída. Uma coincidência não autentica a origem nem identifica de forma única a fila. A diferença entre o par fornecido e o agregado guardado impede publicação e devolve 2. Quando o par reproduz o agregado, mas diverge da reabertura prevista, a vista inclui o diagnóstico e o comando devolve 3. Falhas de transporte devolvem 1. Uma execução bem-sucedida sem divergência devolve 0.

A marca `--synthetic` é declarada pelo operador. A vista pode conter referências e metadados privados da exportação, mas não republica chaves ou identificadores das tarefas da fila. Respeitar o limite de 1 MiB por exportação A2, 3 MiB por descrição de fila e 8 MiB por vista. Usar ficheiros locais de confiança quanto ao caminho. Guardar a exportação original para voltar a conferir a vista.

## Comparação portátil do catálogo

Na raiz do projeto, gerar uma comparação sintética e conferi-la sem extrair ou executar o conteúdo.

```sh
python -B -m scripts.catalog_changes --catalog tests/fixtures/adapter-catalog-v1.json --previous tests/fixtures/catalog-observation-1.json --previous-kind process --current tests/fixtures/catalog-observation-2.json --current-kind process --format zip --synthetic --output comparacao-local.zip
python -B -m scripts.catalog_verify comparacao-local.zip
```

O catálogo contém de 1 a 32 descritores únicos por identificador e versão. `entradas.json` guarda os descritores, as projeções validadas e a marca de exemplo. Mantém identificadores dos adaptadores, hashes declarados e observações de hardware. Rever a sensibilidade desses dados antes de os partilhar. As projeções opcionais de NVIDIA e de VRAM livre permanecem separadas. Não se incluem ficheiros brutos de inventário.

`comparacao.json` contém os mesmos bytes de `--format json`. Em `relatorio.html`, cada linha usa GiB ou MiB apenas quando todos os inteiros são divisíveis pela mesma unidade. Caso contrário mostra bytes. Uma margem de −1 GiB significa que o pedido excede em 1 GiB o valor dessa leitura. «Sem dados» mantém a ausência de comparação e «Sem teto» preserva o limite explícito `max`. Os limites de cgroup e de Job Object ocupam linhas distintas. O índice recolhe-se a partir de cinco descritores. O teclado permite consultar cada tabela, abrir os valores originais e voltar ao início.

O ZIP sem compressão tem limite de 1 MiB, ordem fixa, instruções e `SHA256SUMS`. `scripts.package_verify catalog` confere a estrutura e os hashes. `scripts.catalog_verify` também valida as entradas e exige que a regeneração de todos os membros coincida byte por byte com a versão local. Um conjunto integralmente refeito pode ser coerente. A origem, a cronologia, o equipamento, a disponibilidade efetiva e a autorização permanecem por comprovar.

A CLI devolve 0 em sucesso, 1 em erro de leitura ou publicação e 2 para entrada inválida ou pacote excessivo. Usar um novo destino. Se a matriz ultrapassar 1 MiB, dividir o catálogo em subconjuntos válidos e conferir cada um separadamente. As opções de [comparação direta](../README.md) continuam disponíveis.

## Inventário estruturado opcional em A2

```text
python -m scripts.metadata_report --input envelope.json --structured-inventory --format zip > relatorio-a2.zip
```

A opção inclui no JSON (direto ou membro do ZIP) o campo `inventory_details`, exatamente a projeção fechada v1 já usada por `hardware_summary --format json`. Aceita tanto inventários v6 como resumos v1 explicitamente escolhidos e não republica campos brutos, nomes ou identificadores de dispositivos. O resumo textual existente é gerado a partir da mesma projeção validada. O HTML permanece igual; o verificador A2 exige correspondência exata entre o texto e a projeção quando presente, além das verificações ZIP existentes. Sem a opção, os bytes anteriores e o contrato de comparação sem projeções mantêm-se.

Quando ambas as exportações contêm a projeção, `a2_compare` inclui a comparação dos 19 campos declarativos já suportados por `hardware_compare`, com CPU, topologia, RAM, armazenamento e contagens gráficas. Quando só uma contém a projeção, indica presença/ausência sem interpretar o texto antigo; quando nenhuma contém, não acrescenta campos. Não compara identidades de dispositivos, soma VRAM ou infere alterações físicas, capacidade, quotas ou autorização. Os valores observados continuam sujeitos às limitações do inventário e podem ser privados. Testes cobrem equivalência das entradas, 256 registos, projeções incoerentes, ZIP com hashes recalculados, formatos e CLI. F06.3/F09.1 abertas.

A validação dos agregados de fila é agora partilhada pelo comando `queue_verify`, por `a2_verify` e, através da conferência dos documentos de entrada, por `a2_compare`. Para além da estrutura e conservação por estado, confronta os limites de tentativas dos correspondentes/não correspondentes com os totais, exaustão e sentidos das diferenças. São condições necessárias, não suficientes para reconstruir snapshots plausíveis. Uma contradição é rejeitada mesmo com JSON canónico, HTML correspondente e checksums recalculados. Não altera os produtores, persistência, autorização ou formatos de saída; exportações anteriores matematicamente contraditórias podem agora ser rejeitadas. F02.2/F06.3 abertas.

## Medir a conferência integral A2 sem segunda abertura ZIP

```text
python -m scripts.benchmark_a2_verify --samples 31
```

A conferência física mantém todos os predicados existentes, incluindo ordem, nomes, limites, cabeçalhos, CRC e SHA256SUMS. Só depois disponibiliza vistas de leitura dos membros do mesmo buffer imutável; a API `verify_package` continua sem devolver dados. O consumidor A2 deixa de abrir o ZIP uma segunda vez e de copiar o HTML recebido. Continua a conferir o README, JSON canónico, contrato declarativo e HTML correspondente. Entradas mutáveis são congeladas dentro do limite antes da conferência. Não extrai, executa ou autentica conteúdo. O benchmark compara o percurso anterior congelado de `f79c59d6a593e4e2ef806b59e1504567edf0c943` com o novo consumidor, usando pacotes reais do produtor sintético: 1/32/256 referências por manifesto e união disjunta de até 512 entradas. Mediana/p95 e pico de alocações rastreadas separado, ordem alternada, 31 amostras no CI e por defeito manual. Exclui leitura do ficheiro, criação do pacote, RSS e ciência. Resultados ainda por confirmar antes de integrar.

Primeira medição, HEAD `654396cd9daef63c8099f323f966107635951ea5`, CI [49693077574](https://github.com/croquete1/BioLab-Workbench/actions/runs/49693077574) 8/8 PASS, seis ambientes, nove amostras: mediana 16,4–26,4% menor em 1 referência por manifesto, 1,7–4,8% menor em 32; em 256, variação de -2,4% a +6,4% (regressão em cinco ambientes). Pico rastreado reduzido nos três tamanhos; no pacote de 316 262 bytes, de aproximadamente 1,332 MB para 1,214 MB (~8,8%). A versão inicial não foi integrada. A segunda versão elimina a comparação de `memoryview` com os bytes do HTML, que percorre o conteúdo com custo adicional: mantém os limites validados ligados ao buffer imutável e compara via `bytes.startswith` com posição inicial/final e comprimento exato obrigatório, sem copiar o HTML recebido. Materializa apenas os bytes do JSON necessários ao descodificador. Testes de prefixos, comprimento excedente, diferenças no primeiro/meio/último byte, fronteira do membro e ausência de vistas desnecessárias. A integridade e comparação exata mantêm-se; resultados temporais da segunda versão ainda por confirmar.

Opcionalmente, `a2_compare --include-vram-distribution` acrescenta a comparação de multiplicidades de VRAM conhecida do inventário geral quando ambas as exportações contêm a projeção estruturada. Não interpreta o texto legado nem confunde essa distribuição com a consulta NVIDIA. Ausência de projeção continua a impedir a comparação; ausência de enumeração não equivale a zero. Os formatos anteriores não mudam quando a opção é omitida.

## Conferência autónoma de metadados nativos

```text
python -m scripts.metadata_verify references referencias.json
python -m scripts.metadata_verify comparison comparacao.json
python -m scripts.metadata_verify pair descricao-conjunta.json
python -m scripts.metadata_verify adapter descritor.json
python -m scripts.metadata_verify exchange-summary mensagens.json
python -m scripts.metadata_verify a1-fixture demonstracao.zip
```

Os cinco primeiros tipos correspondem às saídas guardadas da CLI Rust. A opção pair verifica o contrato fechado e a coincidência exata de identidades e digests do manifesto atual (independente da ordem original), reutilizando a mesma função que o produtor e verificador A2. Limites de 128/256/384 KiB para referências/comparação/par, 4 KiB para descritor e agregado de mensagens; não infere tipos. Aceita JSON estruturalmente válido sem exigir a ordem de chaves da CLI. O tipo a1-fixture verifica primeiro todos os cabeçalhos, CRC e SHA256SUMS do ZIP, até 1 MiB, e confronta os três membros com a demonstração, instruções e licença do checkout corrente. Um ZIP com membros alterados e checksums recalculados pode passar a conferência física mas falha a correspondência exata. Pacotes de outras revisões podem diferir legitimamente; não é uma verificação de assinatura nem substitui o verificador físico. Não abre HTML no browser, extrai membros, executa produtores ou segue caminhos contidos nos documentos. Código 0 para contrato coerente, 2 para dados inválidos, 1 para leitura/escrita falhada; mensagens não republicam conteúdos. Testes com união máxima de 512, mutações e saídas reais Rust no CI existente. F02.1/F06.3 abertas.

## Comparação quantitativa de recursos no relatório A2 (opt-in)

```sh
python -m scripts.metadata_report --input envelope.json --adapter descritor.json --structured-inventory --resource-comparison --format zip --output relatorio-a2.zip
```

A opção exige o descritor e a projeção estruturada. Acrescenta `resource_comparison` à projeção A2 v1: exatamente o resultado do consumidor `adapter_resources` sobre o descritor e o resumo incluídos. O HTML e o dossier apresentam a mesma comparação e as limitações; o verificador A2 recalcula o campo a partir dos dois documentos incorporados e confronta os tipos JSON exatos. Hashes recalculados ou HTML coerente com um cálculo alterado não substituem esta conferência. `a2_compare` inclui o estado de presença/alteração da nova projeção apenas quando presente num dos lados. Sem a opção, os formatos e bytes existentes são preservados. Não se compara VRAM livre nem se somam registos; não se prova identidade de dispositivo, compatibilidade, seleção, admissão, autorização ou execução. O resultado é declarativo e não autentica as observações. As exportações com o novo campo exigem um consumidor atualizado. A comparação é opt-in, sem nova versão do envelope de entrada.

## Publicação exclusiva A2

Os produtores `metadata_report` e `a2_compare` aceitam `--output NOVO_FICHEIRO`, tal como `hardware_summary` e `hardware_compare`. O resultado completo é produzido antes de publicar; não se substituem entradas ou destinos existentes, incluindo durante corridas entre produtores. Exige hard links no filesystem local e pasta estável de confiança. Uma falha de limpeza pode deixar o destino completo e/ou um temporário; confirmar o destino antes de repetir. Não garante persistência da entrada de diretório após corte de energia. Sem a opção, stdout mantém os bytes anteriores e continua sujeito ao comportamento de redireção do shell. Código 1 para falha de leitura/publicação; 2 para contrato inválido; 0 para resultado completo. A publicação não autentica conteúdo nem constitui isolamento.

## Comparação de recursos com consulta NVIDIA guardada

A combinação de `--resource-comparison --structured-inventory --adapter descritor.json --nvidia nvidia.json` gera uma comparação de recursos v2 dentro do relatório A2 v1. A consulta é independente: `resource_comparison.nvidia_vram` não substitui nem completa `resource_comparison.vram`. O verificador recalcula ambas as distribuições a partir das projeções declaradas e exige igualdade de tipos e valores; v2 exige a consulta NVIDIA. Os relatórios históricos com comparação v1, mesmo com `nvidia_summary`, continuam verificáveis com a regra original. A omissão de secções opcionais não comprova autenticidade, completude ou cronologia. HTML/ZIP/dossier reutilizam a apresentação comum; não expõem endereços PCI nem versões do driver. Sem seleção ou confirmação de compatibilidade/disponibilidade física.

## VRAM livre guardada na comparação A2

`--telemetry observacao.json` exige `--resource-comparison --structured-inventory --adapter descritor.json`. Introduz apenas a distribuição marginal `nvidia_free_vram`, não a observação integral nem temperatura/potência. O relatório A2 permanece v1; a comparação passa a v3 e inclui `telemetry_vram`, calculada em bytes a partir dessa distribuição. A verificação exige a projeção no v3, rejeita-a nos v1/v2 e recalcula a comparação integral, incluindo uma consulta total opcional. Relatórios anteriores permanecem compatíveis. Não autentica a observação, não estabelece cronologia, disponibilidade atual, causalidade, identidade ou equivalência entre fontes; não executa consultas ou escolhe hardware.

Para os agregados autónomos de fila e os envelopes de mensagens, `--output` publica apenas num ficheiro novo após a validação aplicável, com o mesmo contrato de publicação exclusiva de A2. A saída stdout permanece disponível; não redirecionar para uma entrada ou resultado existente.
