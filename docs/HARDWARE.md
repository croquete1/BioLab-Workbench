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

A versão 5 acrescenta `cpu_topology`: em Linux lê a lista de CPUs online e os grupos por núcleo reportados pelo sysfs, com fallback para thread_siblings_list apenas se core_cpus_list estiver ausente. Rejeita intervalos duplicados ou incoerentes, limita a leitura a 65536 caracteres e a expansão a 4096 CPUs (IDs até 65535), verifica simetria entre grupos e repete a leitura da lista online no fim. Resultados incompletos, inválidos ou instáveis não têm contagem de grupos. Na versão 5, Windows e restantes plataformas eram unsupported. Não confundir grupos reportados pelo kernel (que pode usar valores por defeito ou virtualizados) com núcleos físicos verificados, disponibilidade do processo ou quota. Referência: https://kernel.org/doc/html/latest/admin-guide/cputopology.html.

A versão 6 acrescenta a topologia Windows em processos de 64 bits: consulta GetLogicalProcessorInformationEx (RelationProcessorCore) e GetActiveProcessorCount para todos os grupos. Valida tamanho de registos, máscaras não vazias e sem sobreposição no mesmo grupo; limita o buffer a 1 MiB e a três tentativas de leitura perante crescimento. Após sucesso, valida o comprimento devolvido e copia apenas esse intervalo, mesmo quando a topologia diminui entre consultas; conserva os bytes binários e rejeita tamanhos nulos ou superiores à capacidade antes da cópia. Não altera a consulta nativa nem a classificação da topologia. Só publica as contagens se a distribuição de CPUs ativas por grupo coincidir com as duas observações, antes e depois da leitura dos registos. O total igual não chega. Processos de 32 bits ficam unsupported devido à limitação de máscaras em WOW64. A observação não é atómica nem prova capacidade de cálculo ou quota.

Referências: https://learn.microsoft.com/en-us/windows/win32/api/sysinfoapi/nf-sysinfoapi-getlogicalprocessorinformationex e https://learn.microsoft.com/en-us/windows/win32/api/winnt/ns-winnt-processor_relationship.

## Evolução dos recursos observados

A configuração inicial de desenvolvimento confirmada pelo proprietário (2026-12-08) é Ryzen 7 5800X, RTX 3070 com 8 GiB VRAM reportada por nvidia-smi e 16 GiB RAM instalada; o aumento futuro de RAM não tem capacidade definida. O portátil previsto no roadmap mantém-se como referência adicional. A [issue #9](https://github.com/croquete1/BioLab-Workbench/issues/9) conserva a evidência Windows, SHA, limitações e proveniência da sessão. Não confundir o adaptador virtual de visualização com uma GPU de cálculo.

Observação de referência — 2026-12-09, SHA `4d5fde1997b90829bf4fe7598d478a0eee65c457`, Windows 11 Pro 10.0.26200 x86_64, Python 3.14.4 (a série 3.13 do CI não estava instalada; desvio registado). Checkout novo; `hardware_inventory.py`, `hardware_summary.py` (JSON e texto) e `nvidia_inventory.py` terminaram com código 0, sem instalação de drivers ou dependências. Resumo v1: 22 CPUs lógicas observáveis ao processo (`os.process_cpu_count`), topologia observada com 22 lógicas online e 16 grupos de núcleos reportados; RAM total observada 33 811 988 480 bytes; armazenamento do diretório de trabalho observado; três registos gráficos CIM (fabricantes NVIDIA, Intel e um sem identificador de fabricante), todos com VRAM `unsupported`, como previsto por não se usar AdapterRAM; `pci_display` não suportado no Windows. O `nvidia-smi` observou um dispositivo com 8 585 740 288 bytes de VRAM. Configuração compatível com a referência adicional (portátil Core Ultra/RTX 4070 Laptop/Intel Arc/32 GB), sem verificação de identidade do equipamento. Os ficheiros brutos ficaram apenas na máquina; não foram publicados. Limitações: o resumo não expõe núcleos físicos; 16 grupos reportados não foram confirmados como núcleos físicos; o registo sem fabricante não foi identificado; a VRAM só é conhecida pela consulta NVIDIA opcional. Não comprova capacidade de cálculo, backend utilizável, quotas ou reservas; a observação na configuração inicial foi feita a seguir (parágrafo seguinte). F09.1 aberta.

Observação da configuração inicial — 2026-12-09, SHA `5897121a5df5289ee779dc87efc9e42dbcc0aea4`, desktop Ryzen 7 5800X/RTX 3070, Windows 11 Pro 10.0.26300 x86_64, Python 3.15.3 (única versão instalada; fora da série 3.13 do CI). Os quatro comandos terminaram com código 0. Resumo v1: 16 CPUs lógicas observáveis, topologia observada com 16 online e 8 grupos de núcleos reportados (coincide com os 8 núcleos do 5800X, mas o produtor não o certifica); RAM total observada 17 089 789 952 bytes, com apenas cerca de 0,6 GB disponível no momento (outras cargas ativas); armazenamento observado; dois registos gráficos CIM (NVIDIA e um sem identificador de fabricante, provavelmente um ecrã virtual USB), VRAM `unsupported`. O `nvidia-smi` observou um dispositivo com 8 589 934 592 bytes de VRAM. Inventários brutos não publicados. Não comprova capacidade de cálculo, backend utilizável, quotas ou reservas. F09.1 aberta.

O produtor consulta novamente o SO em cada execução. Não guarda a capacidade anterior nem usa a configuração de referência como limite. A memória visível ao SO pode diferir da instalada; a memória disponível pode variar mesmo sem mudança de hardware. Uma falha de leitura não reutiliza o valor anterior. Zero conhecido e desconhecido são estados distintos. Depois de alterar a RAM, repetir o diagnóstico e, se necessário, comparar os dois inventários guardados com o consumidor abaixo.

A nova regressão em `tests/test_hardware_summary.py` exercita a composição real do produtor v6, o resumo e a comparação, com observações sucessivas isoladas de Windows/Linux: 16 GiB, 32 GiB, disponibilidade zero e falha de leitura. Os 32 GiB são uma fixture, não a capacidade futura confirmada. Não comprova instalação física, cálculo, seleção de backend ou gestão de cargas. A política adaptativa F09.2 e a prova F09.1 continuam abertas. A futura seleção de configuração, descrita em ROADMAP.md, deverá funcionar em qualquer máquina suportada e usar apenas opções validadas para a tarefa, recursos atuais e perfil autorizado. A observação é uma entrada desse processo, não uma decisão: não implica preferência por GPU, fabricante, máximo consumo ou capacidade disponível para reservas.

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

## Consulta NVIDIA opcional
O comando separado de esquema 1 lê endereço PCI, memória total reportada em MiB (convertida para bytes) e versão do driver através de uma consulta fixa a nvidia-smi. Apenas procura o executável em /usr/bin no Linux e no diretório de sistema obtido pela API Windows. Instalações noutros caminhos ficam indisponíveis; não há pesquisa no PATH, instalação automática ou comandos fornecidos pelo operador. Timeout de 10 s; valida a resposta capturada (64 KiB, até 256 dispositivos), endereços e duplicados, valores numéricos e campos N/A. O limite de stdout de 64 KiB é aplicado durante a captura; stderr é descartado e stdin fechado. Não constitui uma quota de memória do processo externo. O endereço PCI é local à observação e não é identidade persistente. O módulo não confirma memória utilizável, CUDA, disponibilidade de recursos ou capacidade de cálculo. Referência: https://docs.nvidia.com/deploy/nvidia-smi/

## Validação
- v3 (`8bead7d`): CI Windows e Ubuntu aprovado, [run 47912772952](https://github.com/croquete1/BioLab-Workbench/actions/runs/47912772952).
- v4 (`9677096`): [run 47913844081](https://github.com/croquete1/BioLab-Workbench/actions/runs/47913844081), Ubuntu aprovado; Windows falhou exclusivamente porque a fixture Linux criava um nome PCI com dois pontos (WinError 123). O teste da consulta CIM real e o teste de memória Windows passaram.
- Correção: fixture de filesystem PCI condicionada a POSIX, com testes portáveis adicionais do leitor real mediante respostas simuladas (8 GiB, limites uint64 e falhas de acesso/codificação). Parser JSON rejeita campos repetidos e constantes não normalizadas. Linux Python 3.13.5: 12 testes gráficos originais aprovados; 4 falhas de subcasos reproduzidas antes da correção; 16 testes gráficos aprovados depois. CI da correção 48aa9ec: [47914862361](https://github.com/croquete1/BioLab-Workbench/actions/runs/47914862361), Ubuntu 54 PASS/1 skip, Windows 53 PASS/2 skips.

- v5: Linux Python 3.13.5, 12/12 testes focados do novo módulo PASS, incluindo leitura real do sysfs. CI [47916107580](https://github.com/croquete1/BioLab-Workbench/actions/runs/47916107580) aprovado em Windows/Ubuntu; não há prova da topologia do portátil do utilizador.

- v6: Linux Python 3.13.5, 11 testes focados aprovados, 1 omitido (API real Windows); os blobs do novo módulo e respetivos testes foram confirmados. CI integrado [47917001000](https://github.com/croquete1/BioLab-Workbench/actions/runs/47917001000) aprovado em Windows/Ubuntu. Não fechar F02.1/F09.1.

- NVIDIA: Linux Python 3.13.5, 11/11 testes focados PASS. Execução real sem nvidia-smi devolveu unavailable. Sem GPU física verificada. CI do commit 4296d3b: [47917776701](https://github.com/croquete1/BioLab-Workbench/actions/runs/47917776701), Ubuntu 89 PASS/2 skips, Windows 88 PASS/3 skips. A validação conjunta passou posteriormente na candidata #12 (ver evidência abaixo).

Correção de robustez sem alteração do esquema 6: grupos CPU Linux são guardados apenas uma vez, disjuntos, e partilhados pelos membros; cada CPU continua a exigir uma leitura individual, incluindo quando já pertence a um grupo observado. Sobreposições ou divergências invalidam o resultado. O contador VRAM AMD é lido até 65 caracteres ASCII (limite 64 mais um para detetar excesso) antes de normalizar ou interpretar. Quatro regressões aprovadas no CI [47931483173](https://github.com/croquete1/BioLab-Workbench/actions/runs/47931483173), commit 5345eba. O novo auxiliar de captura aplica os limites CIM (1 MiB) e NVIDIA (64 KiB) durante a leitura, com apenas um byte extra para detetar excesso. Não recolhe stderr, fecha stdin, mantém timeouts e recolhe o processo direto após falha. Não controla descendentes que conservem a pipe nem constitui sandbox ou quota de recursos do processo externo. Sete regressões aprovadas no CI [47932509285](https://github.com/croquete1/BioLab-Workbench/actions/runs/47932509285), commit cb252e1. A leitura de /proc/meminfo fica limitada a 65 536 caracteres ASCII; cada atributo PCI (classe, fabricante, produto) fica limitado a 64 caracteres ASCII, antes de remover espaços. Uma resposta de memória excessiva fica inválida; um atributo PCI inválido torna o inventário parcial sem ocultar os dispositivos restantes. As quatro regressões passaram em ambos os sistemas no [CI 47933602714](https://github.com/croquete1/BioLab-Workbench/actions/runs/47933602714), SHA 6f955e3721d1b076de6e4178a79b6d924714bb15. Suite Python: 132 aprovados e 2 exclusões em Ubuntu; 131 aprovados e 3 exclusões em Windows. A prova refere-se ao SHA indicado, não ao lote documental posterior.

GPU física, VRAM física e capacidade de cálculo não verificadas. Refs #9, F02.1/F09.1 parciais. Nenhum critério encerrado.

Correção de coerência PCI: os leitores Linux de inventário e VRAM aceitam apenas números de dispositivo 00–1f (cinco bits), tal como o leitor NVIDIA. Um endereço impossível torna o inventário parcial e impede a leitura do contador VRAM desse endereço. Testes de fronteira 1f/20/ff aprovados no [CI 47943328117](https://github.com/croquete1/BioLab-Workbench/actions/runs/47943328117), SHA 5ecb81c. Sem alteração do esquema 6 nem prova de GPU física.

O auxiliar de captura rejeita antes de iniciar o processo limites não inteiros de bytes, booleanos, timeouts não numéricos, não finitos ou superiores ao limite de espera da plataforma. A leitura reutiliza o buffer do leitor limitado comum (`readinto`), conserva o limite mais um byte e distingue `None` (falha de transporte, sem publicação de prefixo) de zero (EOF). Os testes cobrem leitura fragmentada e limites de vários blocos, além de prazos e recolha do processo direto. Não altera consultas, schema, timeouts ou isolamento; a redução de alocações temporárias é estrutural, não uma medição de desempenho.

Correção de semântica de diagnóstico: uma resposta Windows de memória incoerente é `invalid`, distinguindo-a de uma falha da API (`unavailable`); a consulta gráfica marca `partial` perante metadados consultados ausentes ou identificadores PCI malformados, sem penalizar adaptadores não PCI válidos. O prazo de captura é comum à criação, leitura e espera; resultados tardios nunca são publicados como sucesso. A criação do processo não pode ser interrompida de forma portátil e a limpeza pode ultrapassar o prazo; continua a não ser sandbox nem contenção de descendentes. Quatro testes parametrizados/positivos aprovados no [CI 47946620801](https://github.com/croquete1/BioLab-Workbench/actions/runs/47946620801), SHA e711aaf.

Limites de enumeração PCI Linux: no máximo 65 536 entradas, com uma leitura adicional para detetar excesso, antes de ordenar; até 256 dispositivos gráficos publicados. Excesso invalida a observação integral sem publicar uma seleção arbitrária. A fila e o objeto do leitor são preparados antes de iniciar o processo externo; falhas ao iniciar a thread desencadeiam recolha do processo direto e fecho da pipe. Quatro regressões aprovadas no [CI 47948458553](https://github.com/croquete1/BioLab-Workbench/actions/runs/47948458553), SHA 29b14bd. Sem alteração do esquema 6 nem contenção de descendentes.

A topologia Windows confirma agora a distribuição de CPUs ativas por grupo antes e depois dos registos de núcleos, usando GetActiveProcessorGroupCount e GetActiveProcessorCount. Um total igual não basta: grupos ausentes, contagens trocadas ou alterações de distribuição não produzem uma observação válida. Limites de 1024 grupos e 64 CPUs por grupo; ausência de resposta fica indisponível, excesso fica inválido e fotografias discordantes ficam instáveis. A observação continua não atómica, não confirma afinidade do processo nem capacidade física. Cinco regressões aprovadas no [CI 47951408489](https://github.com/croquete1/BioLab-Workbench/actions/runs/47951408489), SHA 5ef5879. Referências: https://learn.microsoft.com/en-us/windows/win32/api/winbase/nf-winbase-getactiveprocessorgroupcount e https://learn.microsoft.com/en-us/windows/win32/api/winbase/nf-winbase-getactiveprocessorcount.

Coerência da identidade gráfica: o Windows rejeita instâncias PNP repetidas após normalização, sem publicar o identificador integral; metadados PNP inválidos não fornecem IDs PCI. Instâncias distintas do mesmo modelo permanecem separadas. Linux rejeita endereços PCI normalizados repetidos; falha de leitura VRAM AMD torna a fotografia gráfica parcial, preservando a enumeração PCI. Cinco regressões aprovadas no [CI 47951762484](https://github.com/croquete1/BioLab-Workbench/actions/runs/47951762484), SHA eee56c6. Sem alteração do esquema 6 nem confirmação física.

Lote F02.1/F09.1 — contagens de CPU: três testes novos, incluindo processo Python real (3.13 ou superior), precedência das opções e fallback de afinidade. Sem alteração do esquema 6 nem inferência de quotas. CI próprio pendente.

## Paridade do interpretador em CI
No [CI 48061071821](https://github.com/croquete1/BioLab-Workbench/actions/runs/48061071821), SHA `ad46b35faf2a1a02f2e1f89877297809899d8e1d`, os dois jobs documentais descobriram 182 testes. Ubuntu: 180 PASS/2 skips; Windows: 176 PASS/6 skips. O teste de processo real test_real_interpreter_cpu_override passou em Ubuntu, mas foi omitido em Windows por versão Python anterior a 3.13. As restantes omissões correspondem a APIs e fixtures específicas do outro SO. Os jobs Rust passaram 44 testes por SO. Evidência anterior, não prova do novo SHA.

O workflow existente da #12 passa a selecionar explicitamente a série Python 3.13 nos dois SO com actions/setup-python v7.1.0 fixado por SHA `6d4fd22b20465ccc0f7354476588e8df7c9ca0e0`. Regista python --version. A versão de correção pode variar conforme a distribuição disponível; não se afirma pin exato do interpretador. Não instala pacotes Python nem cria workflows. A configuração da toolchain pode usar a rede, sem serviços pagos obrigatórios. Aceitação: o teste real de substituição de contagens deve passar nos dois SO; omissões por plataforma mantêm-se explícitas. Nenhuma capacidade física de cálculo confirmada.

Validação do ajuste Python: [CI 48062021282](https://github.com/croquete1/BioLab-Workbench/actions/runs/48062021282), SHA `956aaa4`, 4/4 jobs PASS. Python Ubuntu 3.13.18: 180 PASS/2 skips; Windows 3.13.17: 177 PASS/5 skips. O teste de processo real test_real_interpreter_cpu_override passou nos dois SO. As omissões restantes são específicas do SO, não falhas de cobertura por versão. Esta prova é de software; não valida desempenho ou capacidade física.

Manutenção de coerência do diagnóstico (#9): o leitor ASCII conserva os separadores originais; o parser de memória admite LF/CRLF e rejeita controlos, CR isolado e campos conhecidos malformados em vez de os confundir com ausência. Quando as duas contagens CPU observadas são contraditórias (processo superior ao total), ambas ficam desconhecidas e a fonte é null; a observação não é atómica e não se presume qual das contagens está desatualizada. Mantêm-se contagens independentes quando a outra está indisponível. Quatro regressões com controlos positivos; CI do novo SHA pendente, suite integral local NOT_RUN. Esquema 6 inalterado; não comprova capacidade física nem fecha F02.1/F09.1.

Manutenção de normalização sysfs (#9): os leitores CPU, PCI e VRAM AMD partilham a validação de um único token ASCII com espaços horizontais e, no máximo, LF/CRLF final. Os leitores preservam as terminações originais. Controlos, CR isolado e linhas adicionais não são aceites como valores observados. Limites de leitura, validações específicas e estados de falha mantidos; esquema 6 inalterado. Quatro regressões definidas; CI próprio exigido. Sem prova de capacidade física ou fecho de critério.

Manutenção do enquadramento CSV NVIDIA (#9): um dispositivo por linha física LF/CRLF, sem campos multilinha ou caracteres de controlo, exceto tabulação horizontal. Apenas espaços e tabs periféricos dos campos são removidos. Resposta vazia legítima, campos N/A e limites existentes preservados. Uma linha inválida invalida toda a observação, sem resultados parciais. Quatro regressões definidas; CI do novo SHA exigido. Sem alteração de consultas ou prova de capacidade física.

Manutenção da captura de diagnóstico (#9): falha RuntimeError na preparação do objeto de leitura passa a ser OSError, com a causa preservada, tal como a falha ao iniciar a thread. As consultas Windows/NVIDIA devolvem unavailable e nenhuma lista de dispositivos; Popen não é chamado se a preparação falhar. Regressão unitária ajustada e duas regressões dos consumidores acrescentadas. Sem alteração de consultas, limites, limpeza do processo direto, esquema ou isolamento; não prova capacidade física.

Manutenção da distinção entre indisponibilidade e incompatibilidade (#9): para dispositivos AMD, driver não identificado implica VRAM unavailable, sem tentativa de leitura do contador, e a fotografia gráfica passa de observed a partial. Um driver identificado diferente de amdgpu e fornecedores não AMD continuam unsupported por este leitor. Não altera a enumeração PCI nem o esquema 6; não constitui prova de capacidade física. Três regressões definidas, incluindo fixture PCI → gráficos e controlos sem leitura.

Manutenção de coerência dos limites Windows (#9): índices de grupo nos registos binários limitados a 0–1023, total ativo limitado a 65 536 CPUs e crescimento do buffer superior a 1 MiB classificado como invalid mesmo na última tentativa. Dentro dos limites, observações discordantes mantêm unstable e falhas da API mantêm unavailable. Três regressões parametrizadas, sem alteração do esquema 6 nem prova de capacidade física; CI próprio exigido.

Manutenção de identidade PnP (#9): validar separadamente os identificadores de instância e os nomes de apresentação. Segundo a documentação Microsoft, MAX_DEVICE_ID_LEN é 200 incluindo terminador; os IDs de barramento não admitem espaços internos, vírgulas ou caracteres não ASCII. O diagnóstico conserva a normalização de espaços ASCII exteriores já adotada para o transporte e aceita 1–199 caracteres ASCII imprimíveis sem espaço nem vírgula após essa normalização. Metadados de identidade inválidos tornam a fotografia partial sem publicar IDs PCI derivados, preservando outros dispositivos válidos; a identidade integral continua privada e a deteção de duplicados mantém-se insensível ao caso ASCII. Nomes de apresentação Unicode não são restringidos. Referências: https://learn.microsoft.com/windows-hardware/drivers/install/device-instance-ids e https://learn.microsoft.com/en-us/windows-hardware/drivers/kernel/irp-mn-query-id. Duas regressões parametrizadas e de fronteira; sem alteração do esquema 6 nem prova de capacidade física.


Manutenção do consumidor v6 (#9): `partial` na topologia exige uma contagem online confirmada e ausência de grupos; `invalid` pode conservar a contagem online ou não, mas nunca os grupos. O consumidor rejeita contagens online acima do limite comum de 65 536 CPUs (limite Windows de 1024 grupos × 64; Linux tem limite inferior de 4096). Não infere o sistema operativo pela contagem nem certifica a capacidade física. Testes sintéticos cobrem estados, fronteiras e rejeição no processo real sem stdout parcial. Sem novas consultas, alteração do produtor ou do esquema.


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

Manutenção da enumeração PCI (#9): concluir a enumeração limitada antes de consultar atributos, ordenar caminhos POSIX antes de materializar um `Path` de cada vez e preservar a ordem anterior nas fixtures Windows. O excesso ou uma falha durante a enumeração não publica prefixos nem inicia leituras de atributos. A enumeração continua a não ser uma fotografia atómica do sysfs. A redução de alocações temporárias não constitui uma medição do inventário integral.
