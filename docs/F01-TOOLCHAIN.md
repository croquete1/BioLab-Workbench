# F01.1 — seleção das ferramentas nativas

## Revisão das receitas após a #504

[Reserva](https://github.com/croquete1/BioLab-Workbench/issues/7#issuecomment-7919902031) na base 6bfa387712c919d9825842f636ebbaec52296aa3. Revisão técnica por agente — não independente. Os comandos anteriores usavam nomes genéricos e não vinculavam o índice de membros aos planos. O [CMake de OpenMM](https://github.com/openmm/openmm/blob/b399af4725573963b46d6c1083fdcf7a37615857/CMakeLists.txt#L323-L364) procura CUDAToolkit, OpenCL e HIP antes de avaliar as plataformas. O [CMake de RDKit](https://github.com/rdkit/rdkit/blob/2b54009e0b381fa12447402412dd0701d16f8138/CMakeLists.txt) procura Eigen3 e TBB mesmo no perfil proposto.

As receitas usam [CMAKE_DISABLE_FIND_PACKAGE](https://cmake.org/cmake/help/latest/variable/CMAKE_DISABLE_FIND_PACKAGE_PackageName.html) para essas cinco pesquisas opcionais desde a primeira configuração. Exigir uma árvore de build nova. Desligar também as categorias de pesquisa por ambiente CMake, [ambiente do sistema](https://cmake.org/cmake/help/latest/variable/CMAKE_FIND_USE_SYSTEM_ENVIRONMENT_PATH.html) e caminhos de sistema CMake. Estes parâmetros não isolam o processo. Por exemplo, o projeto OpenMM acrescenta ROCM_PATH e /opt/rocm à lista de prefixos. Manter ambiente limpo e acesso restrito e comprovar cada resolução.

Raízes propostas de montagem exclusivamente no ambiente descartável — /f01/tools/ e C:/f01/tools/. Nenhum diretório é criado pelo verificador. As receitas usam os caminhos do índice sob essa raiz e nomes de montagem propostos em llvm/bin para clang, clang++ e clang-cl.exe. A [seleção LLVM](F01-LLVM.md) confere os membros e as ligações após a #505. Falta fixar o SDK, sysroot e caminhos adicionais necessários a Boost, Catch2 e compressão. Uma falha de descoberta obriga a rever os materiais, sem permitir pesquisa implícita. O caminho de CTest é uma expectativa a conferir.

### Comparação da cache declarada

Usar `python -m scripts.f01_toolchain rdkit linux-x64 cache` com CMakeCache.txt original em stdin binário até 2 MiB. Substituir candidato e sistema pelos do plano revisto. Conferir os valores de todas as opções -D, gerador, CMake e CTest. Rejeitar campos duplicados, divergências nos aliases Python internos cobertos, ficheiros de toolchain e lançadores de compilador não previstos. Não apresentar conteúdo da cache nos erros. O leitor aceita apenas o subconjunto textual testado. Uma representação diferente requer revisão.

Foram repetidas as quatro comparações dos membros dos oito arquivos. Apenas caches sintéticas foram testadas. A presença de uma variável na cache não prova que foi consumida. A comparação não cobre todas as variáveis internas, overrides fora da cache, resolução de links ou processos efetivos. Manter host_resolution_verified e execution_authorized falsos.

[Reserva](https://github.com/croquete1/BioLab-Workbench/issues/7#issuecomment-7919384588) e [âmbito](https://github.com/croquete1/BioLab-Workbench/issues/7#issuecomment-7919414589) na base 46e4a9494f5dc72a946d16abe79965ebea57ab03. Revisão técnica por agente — não independente. Windows, 2026-12-21. Comparação estática em memória dos arquivos destinados aos dois sistemas. Sem instalação ou execução dos binários.

## Lacuna e referências

Um SHA-256 correto do arquivo não determina o intérprete escolhido pelo CMake. O [CMakeLists de RDKit](https://github.com/rdkit/rdkit/blob/2b54009e0b381fa12447402412dd0701d16f8138/CMakeLists.txt) consulta Python com Interpreter, Development.Module e NumPy na configuração Boost. O [CMakeLists de OpenMM](https://github.com/openmm/openmm/blob/b399af4725573963b46d6c1083fdcf7a37615857/CMakeLists.txt) usa PythonInterp. As variáveis para o intérprete distinguem maiúsculas de minúsculas. O plano OpenMM mantém os wrappers Python desativados.

O [índice](f01-toolchain.json) fixa as referências de caminhos relativos na origem, o tamanho e SHA-256 dos membros selecionados. Comparar após mapear cada raiz de ferramenta revista para o respetivo espaço lógico do arquivo. Não usar os nomes lógicos como comandos, nem aceitar uma simples correspondência de sufixos.

- Linux usa python/bin/python3.15 e python/lib/libpython3.15.so.1.0. Os nomes python, python3 na pasta bin e libpython3.15.so na pasta lib são ligações simbólicas. Não as seguir para recolher a evidência.
- Windows usa python/python.exe, python/python315.dll e python/libs/python315.lib. Não substituir pela biblioteca de ABI genérica ou pelas variantes com sufixo t.
- Em ambos, incluir os ficheiros regulares em python/include/, os executáveis cmake e ctest da wheel CMake e ninja da wheel Ninja. Para RDKit, acrescentar os 29 ficheiros regulares em numpy/_core/include/. Para OpenMM, a presença de cabeçalhos no inventário de CPython não significa que tenham sido usados pelo compilador.

## Comparação repetida antes da inclusão de LLVM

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

Um produtor independente terá de observar os caminhos efetivos e comprovar a proveniência dos bytes e a ausência de redirecionamentos antes de os apresentar. Copiar o cabeçalho de referência apenas testa o protocolo. A comparação não verifica o filesystem, bibliotecas carregadas, SDK, sysroot, carregamento efetivo de LLVM, configuração de Boost ou isolamento. Não autoriza execução. Manter os planos bloqueados até existir prova ambiental e revisão qualificada.

## Origens externas de plataforma

Após a #506, a cache rejeita também valores não vazios para caminhos de pesquisa explícitos de programas, bibliotecas, cabeçalhos e prefixos, raízes de pesquisa, sysroot geral, de compilação ou ligação, versões e diretórios Windows identificados no verificador, toolchains externos e lançadores de ligação C/C++. Esta comparação parcial não observa variáveis de ambiente nem argumentos efetivos. A [amostra Windows](F01-LLVM.md) não habilita esses caminhos.

## Cache dos quatro planos após a #511

[Reserva](https://github.com/croquete1/BioLab-Workbench/issues/7#issuecomment-7925238550), base 83132e695e7b8fd100b7065c7e198e2dc1ee86fc. A comparação offline rejeita entradas não vazias para [módulos adicionais](https://cmake.org/cmake/help/latest/variable/CMAKE_MODULE_PATH.html), frameworks, aplicações, [ficheiros de regras](https://cmake.org/cmake/help/latest/variable/CMAKE_USER_MAKE_RULES_OVERRIDE.html), alvos externos do compilador e ferramentas auxiliares C/C++ (clang-tidy, cppcheck, cpplint e include-what-you-use). Nenhum dos quatro planos declara estas opções.

Se a cache indicar o [diretório de redirecionamento de pacotes](https://cmake.org/cmake/help/latest/variable/CMAKE_FIND_PACKAGE_REDIRECTS_DIR.html), exigir coerência com CMAKE_CACHEFILE_DIR e o diretório out dos planos. A comparação espera caminhos absolutos com barras normais e o sufixo out/CMakeFiles/pkgRedirects. Uma cache parcial sem a raiz declarada falha quando indica redirecionamentos. Recolher a cache completa para repetir a verificação. A raiz declarada pode ser falsa. Os testes sintéticos não provam a origem dos ficheiros, a resolução efetiva ou o isolamento.
