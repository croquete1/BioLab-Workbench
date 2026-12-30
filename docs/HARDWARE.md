# Diagnóstico local de hardware — versão 6

Ferramenta auxiliar de validação, sem dependências externas. Não substitui o núcleo Rust nem seleciona backends ou autoriza execução.

## Executar
- `python scripts/hardware_inventory.py`
- `python -m unittest discover -s tests -v`
- Opcional NVIDIA: `python scripts/nvidia_inventory.py` (não é invocado pelo inventário principal).

Os dois produtores escrevem JSON UTF-8 com terminadores LF, independentemente da codificação do stream de texto. O código de saída 0 confirma escrita e flush; uma falha de transporte devolve 1, sem repetir o flush no encerramento do CPython. Uma escrita interrompida pode deixar bytes parciais: consumir apenas após código 0. Os estados de observação (incluindo indisponível e inválido) continuam no JSON e não equivalem a falhas de transporte. Sem alteração dos esquemas ou consultas.

O JSON versionado inclui SO, arquitetura, CPUs lógicas reportadas, contagem observável ao processo e respetiva fonte, memória física em bytes e dispositivos PCI de visualização em Linux. A versão 2 distingue dispositivos PCI idênticos pelo endereço local e inclui o nome do driver quando observável. Não recolhe números de série, não escreve ficheiros, não executa cargas, não acede à rede nem instala drivers.

A partir de Python 3.13, -X cpu_count e PYTHON_CPU_COUNT podem substituir as duas contagens do interpretador. Quando essa configuração é detetável, a contagem lógica fica desconhecida e a contagem do processo só é publicada se a consulta independente de afinidade estiver disponível. A deteção usa a configuração visível no momento da chamada; não certifica o estado original do interpretador se um consumidor alterar o ambiente ou as opções em memória. Não divulga o valor configurado. O produtor aceita apenas contagens inteiras positivas até ao máximo uint64, tal como o consumidor; uma contagem inválida fica desconhecida e, no caso da contagem do processo, permite a consulta alternativa de afinidade. A regressão sintética confronta a fronteira e as respostas excessivas com o resumo real. Não implica que essas contagens excessivas ocorram em hardware físico. Referência: https://docs.python.org/3.13/using/cmdline.html#cmdoption-X. A contagem disponível ao processo não representa necessariamente a quota efetiva de CPU. A memória observada pelo SO não é uma reserva nem inclui necessariamente limites de cgroups/VM. `null` significa desconhecido. Campos de memória malformados, duplicados ou fora do intervalo uint64 são rejeitados; o estado fica `invalid`, com ambos os valores desconhecidos. Um delimitador inválido depois do nome conhecido (por exemplo, `MemAvailable=512 kB`) não equivale à ausência do campo. Nomes de campos distintos, como `MemAvailableExtra`, continuam a ser ignorados. `observed` descreve apenas a leitura; uma lista vazia não prova ausência de aceleradores. Um driver desconhecido não prova que o dispositivo está sem driver. Windows: leitura de memória via GlobalMemoryStatusEx; inventário PCI direto ainda não suportado. `compute_capabilities_verified` é sempre false.

A versão 3 acrescenta armazenamento do filesystem do diretório de trabalho (capacidade total, espaço utilizado e disponível, em bytes). Não divulga o caminho nem assume que espaço reservado está disponível. Distingue leitura de memória inválida, indisponível e plataforma não suportada. Valores desconhecidos permanecem nulos. Não mede quotas de armazenamento nem reserva recursos.

A versão 4 acrescenta `graphics`, conservando `pci_display`. Windows: consulta local fixa CIM Win32_VideoController com PowerShell do sistema, sem perfil, sem shell intermédio e com timeout de 15 s. Não publica PNPDeviceID integral; apenas IDs PCI de fabricante/produto quando presentes. Ordinal local não é identidade persistente. O campo AdapterRAM (uint32) não é usado como VRAM. Linux: leitura em bytes de mem_info_vram_total exclusivamente para dispositivos AMD com driver amdgpu observado. Nenhuma inferência de memória NVIDIA/Intel, GPU dedicada/integrada, capacidade de cálculo ou memória utilizável. Não constitui reserva. Consulta indisponível ou resposta inválida são explícitas. Não há classificação automática de GPU.

Referências: https://learn.microsoft.com/en-us/windows/win32/cimwin32prov/win32-videocontroller e https://docs.kernel.org/gpu/amdgpu/driver-misc.html.

A versão 5 acrescenta `cpu_topology`: em Linux lê a lista de CPUs online e os grupos por núcleo reportados pelo sysfs, com fallback para thread_siblings_list apenas se core_cpus_list estiver ausente. Rejeita intervalos duplicados ou incoerentes, limita a leitura a 65536 caracteres e a expansão a 4096 CPUs (IDs até 65535), verifica simetria entre grupos e repete a leitura da lista online no fim. Um intervalo único validado é expandido diretamente para o conjunto imutável, sem dois conjuntos mutáveis intermédios. O percurso de vários intervalos preserva as verificações de sobreposição, capacidade e precedência; CPUs isoladas são inseridas diretamente no conjunto, sem criar um conjunto por token, e a expressão regular é compilada uma vez. Libertam-se os tokens antes da conversão final. Nova medição isolada em CPython 3.13.5 Linux (9 amostras em ordem pseudoaleatória, 500 chamadas por amostra para intervalos, 40 para lista dispersa e 2000 para 16 CPUs; tracemalloc numa chamada, funções reproduzidas localmente): base main → primeira versão da PR → versão revista, medianas em µs: 4096 CPUs contíguas 157,44→127,63→110,32 (pico 779036→254796→254796 B); dois intervalos 252,87→230,12→245,05 (pico 648042 B nas três); 4096 CPUs dispersas 6078,17→6126,64→3095,50 (pico 521033→521033→504921 B); 16 CPUs contíguas 3,01→3,15→2,50 (pico 3360→1638→1638 B). A versão revista perde parte do ganho do percurso de dois intervalos face à primeira versão da PR, mas nesta medição não fica atrás da base main. Comparação diferencial das três versões, 10016 entradas sintéticas, preservou resultados e mensagens de erro. Não extrapolar estas medições isoladas para o inventário completo, máquinas físicas ou desempenho científico. Resultados incompletos, inválidos ou instáveis não têm contagem de grupos. Na versão 5, Windows e restantes plataformas eram unsupported. Não confundir grupos reportados pelo kernel (que pode usar valores por defeito ou virtualizados) com núcleos físicos verificados, disponibilidade do processo ou quota. Referência: https://kernel.org/doc/html/latest/admin-guide/cputopology.html.

A versão 6 acrescenta a topologia Windows em processos de 64 bits: consulta GetLogicalProcessorInformationEx (RelationProcessorCore) e GetActiveProcessorCount para todos os grupos. Valida tamanho de registos, máscaras não vazias e sem sobreposição no mesmo grupo; limita o buffer a 1 MiB e a três tentativas de leitura perante crescimento. Após sucesso, valida o comprimento devolvido e copia apenas esse intervalo, mesmo quando a topologia diminui entre consultas; conserva os bytes binários e rejeita tamanhos nulos ou superiores à capacidade antes da cópia. Não altera a consulta nativa nem a classificação da topologia. Só publica as contagens se a distribuição de CPUs ativas por grupo coincidir com as duas observações, antes e depois da leitura dos registos. O total igual não chega. Processos de 32 bits ficam unsupported devido à limitação de máscaras em WOW64. A observação não é atómica nem prova capacidade de cálculo ou quota.

Referências: https://learn.microsoft.com/en-us/windows/win32/api/sysinfoapi/nf-sysinfoapi-getlogicalprocessorinformationex e https://learn.microsoft.com/en-us/windows/win32/api/winnt/ns-winnt-processor_relationship.

## Evolução dos recursos observados

O produtor consulta novamente o SO em cada execução. Não guarda a capacidade anterior nem usa a configuração de referência como limite. A memória visível ao SO pode diferir da instalada; a memória disponível pode variar mesmo sem mudança de hardware. Uma falha de leitura não reutiliza o valor anterior. Zero conhecido e desconhecido são estados distintos. Depois de alterar a RAM, repetir o diagnóstico e, se necessário, comparar os dois inventários guardados com o consumidor abaixo.

As observações feitas nas máquinas de referência estão no [histórico](HISTORICO.md#hardware-observações-e-manutenção-do-diagnóstico) e as medições de desempenho em [BENCHMARKS.md](BENCHMARKS.md).

## Relatório de leitura do inventário

A frente preparatória #9 acrescenta um consumidor local, sem novas consultas ou dependências. O relatório recebe JSON v6 por stdin (UTF-8, máximo 1 MiB) e apresenta CPU, topologia, RAM, armazenamento e registos gráficos com valores exatos em bytes e estados explícitos. Exemplo em shell:

```sh
python scripts/hardware_inventory.py | python scripts/hardware_summary.py
```

O consumidor também aceita uma fixture v6 fornecida por stdin, sem invocar o produtor. Para abrir um snapshot guardado em Windows/Linux sem pipe, usar `python scripts/hardware_summary.py --input "atual.json"`. O modo de ficheiro não consulta stdin; exige ficheiro regular local estável escolhido pelo operador, mantém o limite de 1 MiB e a mesma saída. Ficheiro ausente, erro de leitura ou stdin fechado, ausente ou sem buffer binário devolvem 1; não há fallback para entrada textual; tipo não regular, excesso ou conteúdo inválido devolve 2. A verificação de tipo não protege contra substituição concorrente do caminho. Valida a versão, os campos consumidos, limites, duplicados JSON e relações de coerência; não é um validador integral de todos os campos do esquema. Não imprime nomes, endereços PCI, caminhos locais nem valores brutos de campos de texto. A origem declarada da contagem de CPU do processo é apresentada por um rótulo fixo (API Python, afinidade direta ou desconhecida); não constitui prova de quota ou autenticidade. Zero disponível não é desconhecido; listas vazias não provam ausência física. Registos gráficos parciais são contagens recebidas, não contagens totais de hardware. A VRAM é apresentada por registo, nunca somada. Saída textual UTF-8; código 0 após escrita/flush, 2 para entrada inválida e 1 para falha de I/O. Consumir a saída apenas com código 0. Em caso de erro de escrita podem existir bytes parciais no destino; os diagnósticos operacionais são escritos com flush explícito. Se stdout ou stderr falhar durante o processamento, estiver fechado ou indisponível, o código é 1; não existe fallback para stdout textual quando falta o stream binário. Na fronteira do processo, impedir novo flush dos dois streams preserva esse código no encerramento do CPython. Uma entrada inválida conserva código 2 quando o diagnóstico é escrito com sucesso. A ajuda e os erros de argumentos continuam a ser tratados por argparse. Não prova autenticidade da observação, capacidade física, reservas, quotas ou adequação de backend. F02.1/F09.1 permanecem abertas.

Consulta NVIDIA no resumo textual (2026-12-09): nas duas máquinas de referência Windows o inventário v6 marca a VRAM dos registos CIM como `unsupported` (AdapterRAM não é usado), e só `nvidia_inventory.py` a observa. `hardware_summary.py --nvidia FICHEIRO` lê o resultado guardado dessa consulta (ficheiro regular, até 64 KiB, mesma leitura limitada) e acrescenta uma secção separada ao resumo de texto: estado, número de dispositivos (zero apenas numa observação vazia; desconhecido se a consulta estiver indisponível, não suportada ou inválida), VRAM total por dispositivo em bytes e driver conhecido/desconhecido. Valida o esquema 1 integralmente (campos exatos, endereço PCI canónico sem duplicados, VRAM positiva em múltiplos inteiros de 1 MiB (1 048 576 bytes, conforme a consulta fixa; limite uint64), versão do driver, coerência observado/parcial) mas não publica o endereço PCI nem a versão do driver. Não correlaciona dispositivos NVIDIA com os registos CIM, não soma VRAM e não altera o resumo JSON v1 (contrato fechado usado pela comparação e pelo A2): a combinação com `--format json` é rejeitada com código 2. Ficheiro NVIDIA ausente devolve 1; conteúdo inválido devolve 2, sem saída parcial nem eco dos dados. Se a entrada principal exceder 1 MiB, o código é 2 antes de consultar o ficheiro NVIDIA opcional, incluindo quando este está ausente. Não executa nvidia-smi nem comprova capacidade de cálculo. Regressões em `tests/test_hardware_summary.py`, com o produtor real `parse_inventory`, mutações e processo real; incluem os limites de unidades e os 256 dispositivos, sem divulgar identidades. F09.1 aberta.

### Resumo estruturado JSON

A opção `--format json` do consumidor de inventário publica um contrato de resumo v1 (`inventory_schema_version: 6`), distinto do inventário bruto. Funciona por stdin ou `--input FICHEIRO`. O texto continua a ser o formato por defeito, sem alteração dos bytes anteriores; a comparação e o A2 preservam os seus contratos.

```sh
python scripts/hardware_summary.py --input "atual.json" --format json
```

A projeção contém apenas CPU e origem da contagem, topologia, RAM, armazenamento de trabalho (bytes e estados), estado gráfico, contagem de registos e lista de estados/VRAM total por registo. O valor zero é distinto de null. Uma lista vazia com estado indisponível tem contagem null, não zero. Não são copiados nomes, endereços PCI, caminhos, campos desconhecidos ou outros identificadores arbitrários; não se associa GPU por posição nem se soma VRAM. A projeção não é garantia de anonimização: a própria configuração de hardware pode ser identificadora. Os indicadores de identidade de dispositivo e capacidade de cálculo são false. A validação comum rejeita dados incoerentes antes de qualquer saída; os limites e códigos 1/2 mantêm-se. Não recolhe dados novos nem constitui quota, reserva ou prova de capacidade.

### Comparar diretamente resumos guardados

O consumidor de comparação aceita explicitamente dois resumos JSON v1 produzidos por `hardware_summary --format json`. Para comparar os resumos já guardados, sem os inventários brutos:

```sh
python scripts/hardware_compare.py --input-kind summary --previous resumo-anterior.json --current resumo-atual.json --format text
```

Os formatos JSON, texto e HTML produzem os mesmos bytes que a comparação dos inventários v6 correspondentes. O envelope v1 em stdin também aceita `--input-kind summary` (campos previous/current contêm os dois resumos). O modo por defeito continua a ser `--input-kind inventory`; não existe autodeteção ou mistura de tipos. O resumo exige versões/indicadores exatos, tipos, unidades, relações, contagem coerente e ausência de campos adicionais, reutilizando o validador de inventário. Os limites de leitura e os códigos de saída mantêm-se. Esta opção reduz a necessidade de conservar metadados brutos, não apaga ficheiros, não garante anonimização, não certifica autenticidade nem capacidade de cálculo. Os resumos também podem ser privados.

## Identificadores PCI no Windows

O inventário aceita o par de fabricante e dispositivo (VEN e DEV) isolado ou seguido de atributos e de uma instância opcional. Um atributo vazio, a repetição de VEN ou DEV, uma instância vazia ou um separador de caminho adicional tornam a observação parcial. O registo conserva o ordinal e omite os dois códigos (valores nulos). Os restantes registos válidos conservam os seus códigos. O texto da instância pode conter «&» e nunca é publicado.

## Consulta NVIDIA opcional
O comando separado de esquema 1 lê endereço PCI, memória total reportada em MiB (convertida para bytes) e versão do driver através de uma consulta fixa a nvidia-smi. Apenas procura o executável em /usr/bin no Linux e no diretório de sistema obtido pela API Windows. Instalações noutros caminhos ficam indisponíveis; não há pesquisa no PATH, instalação automática ou comandos fornecidos pelo operador. Timeout de 10 s; valida a resposta capturada (64 KiB, até 256 dispositivos), endereços e duplicados, valores numéricos e campos N/A. O limite de stdout de 64 KiB é aplicado durante a captura; stderr é descartado e stdin fechado. Não constitui uma quota de memória do processo externo. O endereço PCI é local à observação e não é identidade persistente. O módulo não confirma memória utilizável, CUDA, disponibilidade de recursos ou capacidade de cálculo. Referência: https://docs.nvidia.com/deploy/nvidia-smi/

## Comparar dois inventários declarados

O consumidor `scripts/hardware_compare.py` recebe por stdin um envelope JSON UTF-8 v1 com exatamente três campos: `schema_version: 1`, `previous` e `current` (dois objetos de inventário v6). Limite do envelope: 2 MiB. Não invoca o produtor nem lê ficheiros indicados pelos dados.

Para comparar dois inventários v6 já guardados, sem construir um envelope manualmente:

```sh
python scripts/hardware_compare.py --previous anterior.json --current atual.json
```

Os dois argumentos são obrigatórios em conjunto. O modo de ficheiros não lê stdin; ambos devem ser ficheiros regulares locais estáveis, escolhidos pelo operador. O limite combinado mantém-se em 2 MiB, incluindo espaços. A verificação de tipo antes e após abertura não é isolamento nem proteção contra substituição concorrente maliciosa. Ficheiro ausente, falha de leitura ou stdin fechado, ausente ou sem buffer binário devolvem 1, dados inválidos, tipo não regular ou excesso devolvem 2, sem stdout de sucesso. A saída é idêntica à do envelope para os mesmos inventários. Para guardar snapshots, em Linux ou cmd.exe: `python scripts/hardware_inventory.py > anterior.json` e repetir posteriormente para `atual.json`. Em PowerShell, usar `cmd /c "python scripts\hardware_inventory.py > anterior.json"` e repetir para o segundo nome. Confirmar cada código de saída; não publicar inventários brutos no Git. Não inferir identidade física nem capacidades de cálculo.

Exemplo sintético, na raiz do checkout, em Python interativo:

```python
import copy
import json
from pathlib import Path
from scripts.demo_panel import fixture_inventory

previous = fixture_inventory()
current = copy.deepcopy(previous)
current["storage"]["available_bytes"] = 0
data = {"schema_version": 1, "previous": previous, "current": current}
Path("comparacao-entrada.json").write_text(json.dumps(data), encoding="utf-8")
```

Em Linux ou Windows cmd.exe:

```sh
python scripts/hardware_compare.py < comparacao-entrada.json > comparacao-saida.json
```

Em PowerShell, usar `cmd /c "python scripts\hardware_compare.py < comparacao-entrada.json > comparacao-saida.json"`. Confirmar código de saída 0; eliminar apenas os ficheiros descartáveis criados para este exemplo quando deixarem de ser necessários.

Para ler a comparação diretamente no terminal, acrescentar `--format text` (também disponível no modo envelope):

```sh
python scripts/hardware_compare.py --previous anterior.json --current atual.json --format text
```

O texto UTF-8 mostra todos os campos comparados, com rótulos PT-PT, valores anterior/atual, unidades em bytes e estados explícitos. Zero permanece zero; observações desconhecidas não são tratadas como igualdade. Não apresenta identificadores da máquina nem associa dispositivos. O JSON permanece o formato por defeito, idêntico a `--format json`. Ambos usam a mesma validação e classificação; o texto não constitui um novo contrato de dados.

### Comparação visual offline

Para gerar uma página HTML autónoma a partir dos mesmos inventários, em Linux ou cmd.exe:

```sh
python scripts/hardware_compare.py --previous anterior.json --current atual.json --format html > comparacao.html
```

Em PowerShell, usar `cmd /c "python scripts\hardware_compare.py --previous anterior.json --current atual.json --format html > comparacao.html"`. Confirmar código de saída 0 antes de abrir o HTML local. O modo envelope em stdin também aceita `--format html`.

A página apresenta os 19 campos da comparação v1, com área, campo, valor anterior/atual e estado textual, sem novo contrato de dados. As contagens de campos alterados, inalterados e desconhecidos não são contagens de dispositivos. A tabela inclui cabeçalhos semânticos, navegação local, região nomeada com foco e deslocação horizontal em ecrãs estreitos. Cada cabeçalho de linha inclui campo e área no nome acessível, sem alterar o texto visível; os destinos internos recebem foco sem acrescentar paragens Tab. Não inclui scripts ou recursos externos. Não associa dispositivos, não soma VRAM, não prova identidade física ou capacidade e não recolhe dados novos. Os formatos JSON e texto permanecem disponíveis. O CI existente inclui a prova de abertura e reflow em browser; não constitui validação por leitor de ecrã.

A saída JSON v1 contém os campos consumidos de CPU, topologia, RAM e armazenamento e contagens de registos gráficos por estado VRAM. Cada valor tem `previous`, `current` e `state`: `unchanged` para valores conhecidos iguais, `changed` para conhecidos diferentes e `unknown` se pelo menos um é nulo (incluindo dois nulos). Os estados de leitura também são comparados; zero conhecido não é desconhecido. Não são calculados deltas nem somas de VRAM, nem associadas GPUs pela posição. Mudanças na capacidade individual de VRAM não são reportadas; as contagens descrevem somente registos recebidos.

A comparação não confirma a identidade da máquina, filesystem ou dispositivo, nem a capacidade de cálculo: os quatro indicadores de verificação permanecem falsos. Não interpretar igualdade de campos como igualdade de hardware nem diferença como alteração física. Sem quotas, reservas, seleção de backend ou execução. O consumidor reutiliza a validação do resumo nos dois lados, omite campos não consumidos e não certifica o documento completo. Saída determinística, código 2 para entrada inválida sem stdout, 1 para falha de transporte, 0 após flush; consumir apenas com 0.

`python -m unittest discover -s tests -p test_hardware_compare.py -v`

Os testes usam exclusivamente fixtures próprias e processos locais de leitura; não provam medições físicas. F02.1/F09.1 continuam abertas.

## Distribuição opcional de VRAM do inventário geral

```text
python -m scripts.hardware_compare --previous antes.json --current depois.json --include-vram-distribution --format html
python -m scripts.benchmark_evidence describe sessao-a.json --include-vram-distribution
python -m scripts.benchmark_evidence compare sessao-a.json sessao-b.json --include-vram-distribution
```

A opção acrescenta `vram_distribution` à comparação do inventário geral, separadamente dos 19 campos anteriores e da consulta NVIDIA. Agrupa apenas os valores de VRAM total conhecidos nos registos recebidos, em bytes, por multiplicidade; a união contém até 512 valores distintos. Zero significa que nenhum registo recebido apresenta aquele valor conhecido, não ausência física. Se não houve enumeração válida, a multiplicidade é desconhecida. Uma consulta parcial pode omitir valores ou registos; não se associa, identifica ou agrega a capacidade de dispositivos. Os estados e as contagens existentes continuam a contextualizar a distribuição (incluindo listas vazias). O HTML disponibiliza uma tabela separada com cabeçalhos e navegação por teclado; os relatórios de sessão aplicam a mesma comparação aos pares antes/depois e entre sessões, sem correlacionar a consulta NVIDIA. Sem a opção, os formatos anteriores mantêm-se. Os testes incluem os limites de 256 registos por observação, união de 512, quatro comparações com NVIDIA e suite v2, dentro do limite de saída existente. Não recolhe hardware, determina quotas ou seleciona backends. F09.1/F06.3 abertas.

## Publicação exclusiva do inventário e comparação

`hardware_summary` e `hardware_compare` aceitam `--output NOVO_FICHEIRO`, após validação e geração completas, sem alterar a saída binária stdout anterior. Esta opção evita a truncagem antecipada de uma entrada por redireção do shell. Usa o publicador comum de ficheiros novos: escrita e fsync de temporário exclusivo, publicação por hard link no mesmo diretório, sem substituição. Exige sistema de ficheiros com hard links e diretório estável; não constitui isolamento, nem garante persistência da entrada de diretório após corte de energia. Código 1 em falha de transporte/publicação, 2 para documentos inválidos, 0 em sucesso. Não usar redireção para o próprio ficheiro de entrada.
