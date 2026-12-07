# Diagnóstico local de hardware — versão 2

Ferramenta auxiliar de validação, sem dependências externas. Não substitui o núcleo Rust nem seleciona backends ou autoriza execução.

## Executar
- `python scripts/hardware_inventory.py`
- `python -m unittest discover -s tests -v`

O JSON versionado inclui SO, arquitetura, CPUs lógicas reportadas, contagem observável ao processo e respetiva fonte, memória física em bytes e dispositivos PCI de visualização em Linux. A versão 2 distingue dispositivos PCI idênticos pelo endereço local e inclui o nome do driver quando observável. Não recolhe números de série, não escreve ficheiros, não executa cargas, não acede à rede nem instala drivers.

A contagem disponível ao processo não representa necessariamente a quota efetiva de CPU. A memória observada pelo SO não é uma reserva nem inclui necessariamente limites de cgroups/VM. `null` significa desconhecido. Campos de memória malformados, duplicados ou fora do intervalo uint64 são rejeitados; uma leitura inválida fica indisponível. `observed` descreve apenas a leitura; uma lista vazia não prova ausência de aceleradores. Um driver desconhecido não prova que o dispositivo está sem driver. Windows: leitura de memória via GlobalMemoryStatusEx; inventário PCI ainda não suportado. VRAM, temperatura, núcleos físicos, quotas e capacidade real dos backends ficam por implementar. `compute_capabilities_verified` é sempre false.

## Validação
CI da versão anterior, SHA 20e2d580c6c9848c0cae175069fbe943a5b61207: Ubuntu e Windows PASS (run 47910927622). Linux Python 3.13.5, versão 2: 15/15 testes unitários PASS, CLI real executada. Reproduzidos problemas de leitura de memória e contagem CPU antes da correção. A nova suite exige sucesso da leitura real de memória nas plataformas suportadas; a fixture de endereços PCI e symlinks é POSIX e não corre em Windows. CI do novo SHA pendente. Não houve testes GPU nem científicos. Refs #9, F02.1/F09.1 parciais. Integração condicionada à fundação e revisão independente; nenhum critério encerrado.
