# Diagnóstico local de hardware — versão 4

Ferramenta auxiliar de validação, sem dependências externas. Não substitui o núcleo Rust nem seleciona backends ou autoriza execução.

## Executar
- `python scripts/hardware_inventory.py`
- `python -m unittest discover -s tests -v`

O JSON versionado inclui SO, arquitetura, CPUs lógicas reportadas, contagem observável ao processo e respetiva fonte, memória física em bytes e dispositivos PCI de visualização em Linux. A versão 2 distingue dispositivos PCI idênticos pelo endereço local e inclui o nome do driver quando observável. Não recolhe números de série, não escreve ficheiros, não executa cargas, não acede à rede nem instala drivers.

A contagem disponível ao processo não representa necessariamente a quota efetiva de CPU. A memória observada pelo SO não é uma reserva nem inclui necessariamente limites de cgroups/VM. `null` significa desconhecido. Campos de memória malformados, duplicados ou fora do intervalo uint64 são rejeitados; uma leitura inválida fica indisponível. `observed` descreve apenas a leitura; uma lista vazia não prova ausência de aceleradores. Um driver desconhecido não prova que o dispositivo está sem driver. Windows: leitura de memória via GlobalMemoryStatusEx; inventário PCI direto ainda não suportado. `compute_capabilities_verified` é sempre false.

A versão 3 acrescenta armazenamento do filesystem do diretório de trabalho (capacidade total, espaço utilizado e disponível, em bytes). Não divulga o caminho nem assume que espaço reservado está disponível. Distingue leitura de memória inválida, indisponível e plataforma não suportada. Valores desconhecidos permanecem nulos. Não mede quotas de armazenamento nem reserva recursos.

A versão 4 acrescenta `graphics`, conservando `pci_display`. Windows: consulta local fixa CIM Win32_VideoController com PowerShell do sistema, sem perfil, sem shell intermédio e com timeout de 15 s. Não publica PNPDeviceID integral; apenas IDs PCI de fabricante/produto quando presentes. Ordinal local não é identidade persistente. O campo AdapterRAM (uint32) não é usado como VRAM. Linux: leitura em bytes de mem_info_vram_total exclusivamente para dispositivos AMD com driver amdgpu observado. Nenhuma inferência de memória NVIDIA/Intel, GPU dedicada/integrada, capacidade de cálculo ou memória utilizável. Não constitui reserva. Consulta indisponível ou resposta inválida são explícitas. Não há classificação automática de GPU.

Referências: https://learn.microsoft.com/en-us/windows/win32/cimwin32prov/win32-videocontroller e https://docs.kernel.org/gpu/amdgpu/driver-misc.html.

## Validação
CI da versão 3, HEAD 8bead7da601f45b2baaa079aedbf2ad63f2acef6: Ubuntu e Windows PASS (run 47912772952). Versão 4: 12/12 novos testes focados Linux com fixtures, incluindo leitura AMD sintética de 8 GiB, consulta Windows simulada e estados negativos. Integração e consulta Windows real dependem de CI do novo SHA; o teste de integração Windows exige uma resposta válida do CIM (pode ser uma lista vazia), e os testes da CLI concedem 30 s para permitir o timeout interno de 15 s; GPU física e VRAM física não verificadas. Refs #9, F02.1/F09.1 parciais. Nenhum critério encerrado.
