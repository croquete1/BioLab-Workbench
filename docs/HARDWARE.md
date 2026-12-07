# Diagnóstico local de hardware — versão 6

Ferramenta auxiliar de validação, sem dependências externas. Não substitui o núcleo Rust nem seleciona backends ou autoriza execução.

## Executar
- `python scripts/hardware_inventory.py`
- `python -m unittest discover -s tests -v`
- Opcional NVIDIA: `python scripts/nvidia_inventory.py` (não é invocado pelo inventário principal).

O JSON versionado inclui SO, arquitetura, CPUs lógicas reportadas, contagem observável ao processo e respetiva fonte, memória física em bytes e dispositivos PCI de visualização em Linux. A versão 2 distingue dispositivos PCI idênticos pelo endereço local e inclui o nome do driver quando observável. Não recolhe números de série, não escreve ficheiros, não executa cargas, não acede à rede nem instala drivers.

A contagem disponível ao processo não representa necessariamente a quota efetiva de CPU. A memória observada pelo SO não é uma reserva nem inclui necessariamente limites de cgroups/VM. `null` significa desconhecido. Campos de memória malformados, duplicados ou fora do intervalo uint64 são rejeitados; uma leitura inválida fica indisponível. `observed` descreve apenas a leitura; uma lista vazia não prova ausência de aceleradores. Um driver desconhecido não prova que o dispositivo está sem driver. Windows: leitura de memória via GlobalMemoryStatusEx; inventário PCI direto ainda não suportado. `compute_capabilities_verified` é sempre false.

A versão 3 acrescenta armazenamento do filesystem do diretório de trabalho (capacidade total, espaço utilizado e disponível, em bytes). Não divulga o caminho nem assume que espaço reservado está disponível. Distingue leitura de memória inválida, indisponível e plataforma não suportada. Valores desconhecidos permanecem nulos. Não mede quotas de armazenamento nem reserva recursos.

A versão 4 acrescenta `graphics`, conservando `pci_display`. Windows: consulta local fixa CIM Win32_VideoController com PowerShell do sistema, sem perfil, sem shell intermédio e com timeout de 15 s. Não publica PNPDeviceID integral; apenas IDs PCI de fabricante/produto quando presentes. Ordinal local não é identidade persistente. O campo AdapterRAM (uint32) não é usado como VRAM. Linux: leitura em bytes de mem_info_vram_total exclusivamente para dispositivos AMD com driver amdgpu observado. Nenhuma inferência de memória NVIDIA/Intel, GPU dedicada/integrada, capacidade de cálculo ou memória utilizável. Não constitui reserva. Consulta indisponível ou resposta inválida são explícitas. Não há classificação automática de GPU.

Referências: https://learn.microsoft.com/en-us/windows/win32/cimwin32prov/win32-videocontroller e https://docs.kernel.org/gpu/amdgpu/driver-misc.html.

A versão 5 acrescenta `cpu_topology`: em Linux lê a lista de CPUs online e os grupos por núcleo reportados pelo sysfs, com fallback para thread_siblings_list apenas se core_cpus_list estiver ausente. Rejeita intervalos duplicados ou incoerentes, limita a leitura a 65536 caracteres e a expansão a 4096 CPUs (IDs até 65535), verifica simetria entre grupos e repete a leitura da lista online no fim. Resultados incompletos, inválidos ou instáveis não têm contagem de grupos. Na versão 5, Windows e restantes plataformas eram unsupported. Não confundir grupos reportados pelo kernel (que pode usar valores por defeito ou virtualizados) com núcleos físicos verificados, disponibilidade do processo ou quota. Referência: https://kernel.org/doc/html/latest/admin-guide/cputopology.html.

A versão 6 acrescenta a topologia Windows em processos de 64 bits: consulta GetLogicalProcessorInformationEx (RelationProcessorCore) e GetActiveProcessorCount para todos os grupos. Valida tamanho de registos, máscaras não vazias e sem sobreposição no mesmo grupo; limita o buffer a 1 MiB e a três tentativas de leitura perante crescimento. Só publica as contagens quando o total de CPUs lógicas coincide com as observações anterior e posterior. Processos de 32 bits ficam unsupported devido à limitação de máscaras em WOW64. A observação não é atómica nem prova capacidade de cálculo ou quota.

Referências: https://learn.microsoft.com/en-us/windows/win32/api/sysinfoapi/nf-sysinfoapi-getlogicalprocessorinformationex e https://learn.microsoft.com/en-us/windows/win32/api/winnt/ns-winnt-processor_relationship.

## Consulta NVIDIA opcional
O comando separado de esquema 1 lê endereço PCI, memória total reportada em MiB (convertida para bytes) e versão do driver através de uma consulta fixa a nvidia-smi. Apenas procura o executável em /usr/bin no Linux e no diretório de sistema obtido pela API Windows. Instalações noutros caminhos ficam indisponíveis; não há pesquisa no PATH, instalação automática ou comandos fornecidos pelo operador. Timeout de 10 s; valida a resposta capturada (64 KiB, até 256 dispositivos), endereços e duplicados, valores numéricos e campos N/A. O limite de stdout de 64 KiB é aplicado durante a captura; stderr é descartado e stdin fechado. Não constitui uma quota de memória do processo externo. O endereço PCI é local à observação e não é identidade persistente. O módulo não confirma memória utilizável, CUDA, disponibilidade de recursos ou capacidade de cálculo. Referência: https://docs.nvidia.com/deploy/nvidia-smi/

## Validação
- v3 (`8bead7d`): CI Windows e Ubuntu aprovado, [run 47912772952](https://github.com/croquete1/BioLab-Workbench/actions/runs/47912772952).
- v4 (`9677096`): [run 47913844081](https://github.com/croquete1/BioLab-Workbench/actions/runs/47913844081), Ubuntu aprovado; Windows falhou exclusivamente porque a fixture Linux criava um nome PCI com dois pontos (WinError 123). O teste da consulta CIM real e o teste de memória Windows passaram.
- Correção: fixture de filesystem PCI condicionada a POSIX, com testes portáveis adicionais do leitor real mediante respostas simuladas (8 GiB, limites uint64 e falhas de acesso/codificação). Parser JSON rejeita campos repetidos e constantes não normalizadas. Linux Python 3.13.5: 12 testes gráficos originais aprovados; 4 falhas de subcasos reproduzidas antes da correção; 16 testes gráficos aprovados depois. CI da correção 48aa9ec: [47914862361](https://github.com/croquete1/BioLab-Workbench/actions/runs/47914862361), Ubuntu 54 PASS/1 skip, Windows 53 PASS/2 skips.

- v5: Linux Python 3.13.5, 12/12 testes focados do novo módulo PASS, incluindo leitura real do sysfs. CI [47916107580](https://github.com/croquete1/BioLab-Workbench/actions/runs/47916107580) aprovado em Windows/Ubuntu; não há prova da topologia do portátil do utilizador.

- v6: Linux Python 3.13.5, 11 testes focados aprovados, 1 omitido (API real Windows); os blobs do novo módulo e respetivos testes foram confirmados. CI integrado [47917001000](https://github.com/croquete1/BioLab-Workbench/actions/runs/47917001000) aprovado em Windows/Ubuntu. Não fechar F02.1/F09.1.

- NVIDIA: Linux Python 3.13.5, 11/11 testes focados PASS. Execução real sem nvidia-smi devolveu unavailable. Sem GPU física verificada. CI do commit 4296d3b: [47917776701](https://github.com/croquete1/BioLab-Workbench/actions/runs/47917776701), Ubuntu 89 PASS/2 skips, Windows 88 PASS/3 skips. A validação conjunta com o núcleo Rust e o validador de proveniência ainda depende do CI da candidata de integração.

Correção de robustez sem alteração do esquema 6: grupos CPU Linux são guardados apenas uma vez, disjuntos, e partilhados pelos membros; cada CPU continua a exigir uma leitura individual, incluindo quando já pertence a um grupo observado. Sobreposições ou divergências invalidam o resultado. O contador VRAM AMD é lido até 65 caracteres ASCII (limite 64 mais um para detetar excesso) antes de normalizar ou interpretar. Quatro regressões aprovadas no CI [47931483173](https://github.com/croquete1/BioLab-Workbench/actions/runs/47931483173), commit 5345eba. O novo auxiliar de captura aplica os limites CIM (1 MiB) e NVIDIA (64 KiB) durante a leitura, com apenas um byte extra para detetar excesso. Não recolhe stderr, fecha stdin, mantém timeouts e recolhe o processo direto após falha. Não controla descendentes que conservem a pipe nem constitui sandbox ou quota de recursos do processo externo. Sete novos testes definidos, incluindo processos sintéticos reais; CI pendente.

GPU física, VRAM física e capacidade de cálculo não verificadas. Refs #9, F02.1/F09.1 parciais. Nenhum critério encerrado.
