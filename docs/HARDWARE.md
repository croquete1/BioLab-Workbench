# Diagnóstico local de hardware — versão 3

Ferramenta auxiliar de validação, sem dependências externas. Não substitui o núcleo Rust nem seleciona backends ou autoriza execução.

## Executar
- `python scripts/hardware_inventory.py`
- `python -m unittest discover -s tests -v`

O JSON versionado inclui SO, arquitetura, CPUs lógicas reportadas, contagem observável ao processo e respetiva fonte, memória física em bytes e dispositivos PCI de visualização em Linux. A versão 2 distingue dispositivos PCI idênticos pelo endereço local e inclui o nome do driver quando observável. Não recolhe números de série, não escreve ficheiros, não executa cargas, não acede à rede nem instala drivers.

A contagem disponível ao processo não representa necessariamente a quota efetiva de CPU. A memória observada pelo SO não é uma reserva nem inclui necessariamente limites de cgroups/VM. `null` significa desconhecido. Campos de memória malformados, duplicados ou fora do intervalo uint64 são rejeitados; uma leitura inválida fica indisponível. `observed` descreve apenas a leitura; uma lista vazia não prova ausência de aceleradores. Um driver desconhecido não prova que o dispositivo está sem driver. Windows: leitura de memória via GlobalMemoryStatusEx; inventário PCI ainda não suportado. VRAM, temperatura, núcleos físicos, quotas e capacidade real dos backends ficam por implementar. `compute_capabilities_verified` é sempre false.

A versão 3 acrescenta armazenamento do filesystem do diretório de trabalho (capacidade total, espaço utilizado e disponível, em bytes). Não divulga o caminho nem assume que espaço reservado está disponível. Distingue leitura de memória inválida, indisponível e plataforma não suportada. Valores desconhecidos permanecem nulos. Não mede quotas de armazenamento nem reserva recursos.

## Validação
CI da versão 2, HEAD b16d213cc2527ee710cda73608d71c22e03feb1d: Windows e Ubuntu PASS (run 47911864048). Versão 3: Linux Python 3.13.5, 24/24 testes focados PASS em cópia temporária com blobs anteriores confirmados; CLI executada. Nove novos testes cobrem armazenamento observado, espaço reservado, valores incoerentes, falhas de acesso e estados de memória. A fixture de symlinks POSIX continua condicionada à plataforma. CI do novo SHA pendente. Nenhum teste GPU ou científico. Refs #9, F02.1/F09.1 parciais. Integração condicionada à fundação e revisão independente; nenhum critério encerrado.
