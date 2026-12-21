# F01.1 — seleção das ferramentas nativas

[Reserva](https://github.com/croquete1/BioLab-Workbench/issues/7#issuecomment-7919384588) e [âmbito](https://github.com/croquete1/BioLab-Workbench/issues/7#issuecomment-7919414589) na base 46e4a9494f5dc72a946d16abe79965ebea57ab03. Revisão técnica por agente — não independente. Windows, 2026-12-21. Comparação estática em memória dos arquivos destinados aos dois sistemas. Sem instalação ou execução dos binários.

## Lacuna e referências

Um SHA-256 correto do arquivo não determina o intérprete escolhido pelo CMake. O [CMakeLists de RDKit](https://github.com/rdkit/rdkit/blob/2b54009e0b381fa12447402412dd0701d16f8138/CMakeLists.txt) consulta Python com Interpreter, Development.Module e NumPy na configuração Boost. O [CMakeLists de OpenMM](https://github.com/openmm/openmm/blob/b399af4725573963b46d6c1083fdcf7a37615857/CMakeLists.txt) usa PythonInterp. As variáveis para o intérprete distinguem maiúsculas de minúsculas. O plano OpenMM mantém os wrappers Python desativados.

O [índice](f01-toolchain.json) fixa as referências de caminhos relativos na origem, o tamanho e SHA-256 dos membros selecionados. Comparar após mapear cada raiz de ferramenta revista para o respetivo espaço lógico do arquivo. Não usar os nomes lógicos como comandos, nem aceitar uma simples correspondência de sufixos.

- Linux usa python/bin/python3.15 e python/lib/libpython3.15.so.1.0. Os nomes python, python3 na pasta bin e libpython3.15.so na pasta lib são ligações simbólicas. Não as seguir para recolher a evidência.
- Windows usa python/python.exe, python/python315.dll e python/libs/python315.lib. Não substituir pela biblioteca de ABI genérica ou pelas variantes com sufixo t.
- Em ambos, incluir os ficheiros regulares em python/include/, os executáveis cmake e ctest da wheel CMake e ninja da wheel Ninja. Para RDKit, acrescentar os 29 ficheiros regulares em numpy/_core/include/. Para OpenMM, a presença de cabeçalhos no inventário de CPython não significa que tenham sido usados pelo compilador.

## Comparação repetida

As assinaturas documentadas nos [planos](F01-BUILDS.md) constituem evidência anterior. Voltei a obter os dois arquivos CPython e as seis wheels CMake, Ninja e NumPy, confirmei os SHA-256 completos e comparei os membros regulares com o [verificador](../scripts/f01_toolchain.py). A seleção de referência foi fornecida no cabeçalho. Não foi observada uma configuração real de CMake.

| Plano | Sistema | Membros | Bytes |
|---|---|---:|---:|
| RDKit | linux-x64 | 331 | 219577951 |
| RDKit | windows-x64 | 332 | 40799744 |
| OpenMM | linux-x64 | 302 | 219161998 |
| OpenMM | windows-x64 | 303 | 40372225 |

Para repetir, substituir o candidato e o sistema conforme a tabela.

~~~text
python -m scripts.f01_toolchain rdkit linux-x64 reference
python -m scripts.f01_toolchain rdkit linux-x64 compare
python -m unittest tests.test_f01_toolchain
~~~

O modo reference devolve plan_sha256, selection e members em reference. Cada membro contém a ferramenta, o tamanho e o SHA-256. O modo compare recebe stdin binário. Prefixar cada bloco pelo tamanho real em oito bytes sem sinal big-endian. Primeiro enviar um bloco JSON UTF-8 contendo apenas plan_sha256 e selection. Em seguida, por ordem ASCII dos caminhos em members, enviar um bloco de caminho e outro de conteúdo original. Não acrescentar separadores nem sufixos.

Um produtor independente terá de observar os caminhos efetivos e comprovar a proveniência dos bytes e a ausência de redirecionamentos antes de os apresentar. Copiar o cabeçalho de referência apenas testa o protocolo. A comparação não verifica o filesystem, bibliotecas carregadas, SDK, sysroot, LLVM, configuração de Boost ou isolamento. Não autoriza execução. Manter os planos bloqueados até existir prova ambiental e revisão qualificada.
