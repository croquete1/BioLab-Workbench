# Ferramentas e dependências nativas

Seleção das ferramentas de compilação, LLVM e dependências nativas dos candidatos.

## F01.1 — seleção das ferramentas nativas

### Revisão das receitas após a #504

[Reserva](https://github.com/croquete1/BioLab-Workbench/issues/7#issuecomment-7919902031) na base 6bfa387712c919d9825842f636ebbaec52296aa3. Revisão técnica por agente — não independente. Os comandos anteriores usavam nomes genéricos e não vinculavam o índice de membros aos planos. O [CMake de OpenMM](https://github.com/openmm/openmm/blob/b399af4725573963b46d6c1083fdcf7a37615857/CMakeLists.txt#L323-L364) procura CUDAToolkit, OpenCL e HIP antes de avaliar as plataformas. O [CMake de RDKit](https://github.com/rdkit/rdkit/blob/2b54009e0b381fa12447402412dd0701d16f8138/CMakeLists.txt) procura Eigen3 e TBB mesmo no perfil proposto.

As receitas usam [CMAKE_DISABLE_FIND_PACKAGE](https://cmake.org/cmake/help/latest/variable/CMAKE_DISABLE_FIND_PACKAGE_PackageName.html) para essas cinco pesquisas opcionais desde a primeira configuração. Exigir uma árvore de build nova. Desligar também as categorias de pesquisa por ambiente CMake, [ambiente do sistema](https://cmake.org/cmake/help/latest/variable/CMAKE_FIND_USE_SYSTEM_ENVIRONMENT_PATH.html) e caminhos de sistema CMake. Estes parâmetros não isolam o processo. Por exemplo, o projeto OpenMM acrescenta ROCM_PATH e /opt/rocm à lista de prefixos. Manter ambiente limpo e acesso restrito e comprovar cada resolução.

Raízes propostas de montagem exclusivamente no ambiente descartável — /f01/tools/ e C:/f01/tools/. Nenhum diretório é criado pelo verificador. As receitas usam os caminhos do índice sob essa raiz e nomes de montagem propostos em llvm/bin para clang, clang++ e clang-cl.exe. A [seleção LLVM](#f011--seleção-estática-de-llvm-2317) confere os membros e as ligações após a #505. Falta fixar o SDK, sysroot e caminhos adicionais necessários a Boost, Catch2 e compressão. Uma falha de descoberta obriga a rever os materiais, sem permitir pesquisa implícita. O caminho de CTest é uma expectativa a conferir.

#### Comparação da cache declarada

Usar `python -m scripts.f01_toolchain rdkit linux-x64 cache` com CMakeCache.txt original em stdin binário até 2 MiB. Substituir candidato e sistema pelos do plano revisto. Conferir os valores de todas as opções -D, gerador, CMake e CTest. Rejeitar campos duplicados, divergências nos aliases Python internos cobertos, ficheiros de toolchain e lançadores de compilador não previstos. Não apresentar conteúdo da cache nos erros. O leitor aceita apenas o subconjunto textual testado. Uma representação diferente requer revisão.

Foram repetidas as quatro comparações dos membros dos oito arquivos. Apenas caches sintéticas foram testadas. A presença de uma variável na cache não prova que foi consumida. A comparação não cobre todas as variáveis internas, overrides fora da cache, resolução de links ou processos efetivos. Manter host_resolution_verified e execution_authorized falsos.

[Reserva](https://github.com/croquete1/BioLab-Workbench/issues/7#issuecomment-7919384588) e [âmbito](https://github.com/croquete1/BioLab-Workbench/issues/7#issuecomment-7919414589) na base 46e4a9494f5dc72a946d16abe79965ebea57ab03. Revisão técnica por agente — não independente. Windows, 2026-12-21. Comparação estática em memória dos arquivos destinados aos dois sistemas. Sem instalação ou execução dos binários.

### Lacuna e referências

Um SHA-256 correto do arquivo não determina o intérprete escolhido pelo CMake. O [CMakeLists de RDKit](https://github.com/rdkit/rdkit/blob/2b54009e0b381fa12447402412dd0701d16f8138/CMakeLists.txt) consulta Python com Interpreter, Development.Module e NumPy na configuração Boost. O [CMakeLists de OpenMM](https://github.com/openmm/openmm/blob/b399af4725573963b46d6c1083fdcf7a37615857/CMakeLists.txt) usa PythonInterp. As variáveis para o intérprete distinguem maiúsculas de minúsculas. O plano OpenMM mantém os wrappers Python desativados.

O [índice](data/f01-toolchain.json) fixa as referências de caminhos relativos na origem, o tamanho e SHA-256 dos membros selecionados. Comparar após mapear cada raiz de ferramenta revista para o respetivo espaço lógico do arquivo. Não usar os nomes lógicos como comandos, nem aceitar uma simples correspondência de sufixos.

- Linux usa python/bin/python3.15 e python/lib/libpython3.15.so.1.0. Os nomes python, python3 na pasta bin e libpython3.15.so na pasta lib são ligações simbólicas. Não as seguir para recolher a evidência.
- Windows usa python/python.exe, python/python315.dll e python/libs/python315.lib. Não substituir pela biblioteca de ABI genérica ou pelas variantes com sufixo t.
- Em ambos, incluir os ficheiros regulares em python/include/, os executáveis cmake e ctest da wheel CMake e ninja da wheel Ninja. Para RDKit, acrescentar os 29 ficheiros regulares em numpy/_core/include/. Para OpenMM, a presença de cabeçalhos no inventário de CPython não significa que tenham sido usados pelo compilador.

### Comparação repetida antes da inclusão de LLVM

As assinaturas documentadas nos [planos](BUILDS.md) constituem evidência anterior. Voltei a obter os dois arquivos CPython e as seis wheels CMake, Ninja e NumPy, confirmei os SHA-256 completos e comparei os membros regulares com o [verificador](../../scripts/f01_toolchain.py). A seleção de referência foi fornecida no cabeçalho. Não foi observada uma configuração real de CMake.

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

### Origens externas de plataforma

Após a #506, a cache rejeita também valores não vazios para caminhos de pesquisa explícitos de programas, bibliotecas, cabeçalhos e prefixos, raízes de pesquisa, sysroot geral, de compilação ou ligação, versões e diretórios Windows identificados no verificador, toolchains externos e lançadores de ligação C/C++. Esta comparação parcial não observa variáveis de ambiente nem argumentos efetivos. A [amostra Windows](#f011--seleção-estática-de-llvm-2317) não habilita esses caminhos.

### Cache dos quatro planos após a #511

[Reserva](https://github.com/croquete1/BioLab-Workbench/issues/7#issuecomment-7925238550), base 83132e695e7b8fd100b7065c7e198e2dc1ee86fc. A comparação offline rejeita entradas não vazias para [módulos adicionais](https://cmake.org/cmake/help/latest/variable/CMAKE_MODULE_PATH.html), frameworks, aplicações, [ficheiros de regras](https://cmake.org/cmake/help/latest/variable/CMAKE_USER_MAKE_RULES_OVERRIDE.html), alvos externos do compilador e ferramentas auxiliares C/C++ (clang-tidy, cppcheck, cpplint e include-what-you-use). Nenhum dos quatro planos declara estas opções.

Se a cache indicar o [diretório de redirecionamento de pacotes](https://cmake.org/cmake/help/latest/variable/CMAKE_FIND_PACKAGE_REDIRECTS_DIR.html), exigir coerência com CMAKE_CACHEFILE_DIR e o diretório out dos planos. A comparação espera caminhos absolutos com barras normais e o sufixo out/CMakeFiles/pkgRedirects. Uma cache parcial sem a raiz declarada falha quando indica redirecionamentos. Recolher a cache completa para repetir a verificação. A raiz declarada pode ser falsa. Os testes sintéticos não provam a origem dos ficheiros, a resolução efetiva ou o isolamento.

## F01.1 — seleção estática de LLVM 23.1.7

[Reserva #7](https://github.com/croquete1/BioLab-Workbench/issues/7#issuecomment-7920165625) sobre 8b04d83326c20e24353a7c150a86303a3c7c6f2c. Revisão técnica por agente — não independente.

Comparei no Windows os dois arquivos da [versão oficial](https://github.com/llvm/llvm-project/releases/tag/llvmorg-23.1.7) com os hashes dos [planos](BUILDS.md) antes de interpretar o tar. O [índice](data/f01-llvm.json) fixa os membros escolhidos, cabeçalhos, builtins, ferramentas e ligações declaradas. Repetir com Python 3.14 ou superior e suporte Zstandard, fornecendo o arquivo comprimido em stdin binário a `python -m scripts.f01_llvm linux-x64` ou `python -m scripts.f01_llvm windows-x64`. O verificador utiliza um temporário exclusivo até 1 201 033 408 bytes e janela Zstandard até 1 GiB. Não instala nem executa membros.

| Sistema | Soma dos tamanhos no tar | Fontes regulares verificadas | Destinos propostos | Bytes nos destinos |
|---|---:|---:|---:|---:|
| Linux | 12 407 745 589 | 331 | 333 | 910 711 763 |
| Windows | 4 278 625 279 | 328 | 328 | 228 539 328 |

A expansão integral Linux excederia os 10 GiB temporários. Manter a quota. Para uma futura montagem revista, copiar apenas os conteúdos regulares fixados em destinos exclusivos. Em Linux conferir clang++ → clang → clang-23, ld.lld → lld e llvm-ranlib → llvm-ar como metadados. Nunca seguir ligações do tar. A proposta duplica bytes de clang-23 e llvm-ar para preservar os nomes de invocação. Medir o pico agregado antes de admitir qualquer compilação.

Os [quatro planos nativos](#f011--seleção-das-ferramentas-nativas) passam a exigir respetivamente 664 e 660 membros para RDKit, 635 e 631 para OpenMM, por ordem Linux e Windows. A cache declarada não prova que o driver escolheu o linker indicado. Exigir observação isolada das ferramentas, bibliotecas e caminhos reais e prova da suficiência da seleção.

A amostra local sdk_observation cobre 14 ficheiros do Windows SDK 10.0.26100.0 e MSVC 14.44.35207. Authenticode indicou Valid e Microsoft para rc.exe, mt.exe, link.exe e lib.exe. Não incluir a amostra na montagem. Faltam proveniência dos pacotes, direitos, fecho das dependências e compatibilidade. Falta também um sysroot Linux verificado. Manter os requisitos de licenças, avisos, isolamento, repetição, atestação e revisão qualificada. Sem autorização de execução.

### Conferência do catálogo Windows após a #506

[Reserva](https://github.com/croquete1/BioLab-Workbench/issues/7#issuecomment-7920750920) em f0e0d15014f159570f7c7ce8ee21ebe8a3ff80c7. Revisão técnica por agente — não independente. No Windows, o catálogo local do Visual Studio 17.14.37710.0 tem 17 954 732 bytes e SHA-256 f0a50ea157222c29abd5ea6ff01bfc3c33b04e011c5e45ee2ca38ef0778e5643. O nome da pasta MSVC 14.44.35207 não identifica as versões dos pacotes.

| Grupo observado | Versão de catálogo | Ficheiros | Bytes no catálogo |
|---|---|---:|---:|
| CRT.Headers.base | 14.44.35220 | 1 | 2 128 977 |
| CRT.x64.Desktop.base | 14.44.35226 | 1 | 51 521 199 |
| Tools.HostX64.TargetX64.base | 14.44.35229 | 1 | 26 662 704 |
| Win11SDK_10.0.26100 | 10.0.26100.15 | 229 | 529 683 969 |

Usar `python -m scripts.f01_platform` com um dos modos seguintes e stdin binário. O [verificador](../../scripts/f01_platform.py) trata nomes apenas como identificadores. Não abre os caminhos indicados.

- `catalog` recebe o catálogo original sem prefixo. Verifiquei os quatro registos e obtive 232 entradas com 609 996 849 bytes declarados. Os tamanhos devolvidos pelo verificador são os dos conteúdos confirmados por hash. O índice resultante associa cada identificador ao tamanho e SHA-256.
- `sample` recebe os 14 membros de sdk_observation. Comparei 18 539 651 bytes com o índice da #506. Este modo não revalida certificados.
- `packages` recebe o catálogo como primeiro bloco, seguido dos 232 membros. A cache local estava incompleta. Comparei os 232 conteúdos do domínio download.visualstudio.microsoft.com em fluxo HTTPS sem redirecionamentos nem instalação. Todos os SHA-256 coincidiram. Os três VSIX mediram 2 116 223, 50 776 097 e 26 607 271 bytes, pela ordem da tabela. Fixei estes tamanhos pelos respetivos SHA-256. Os 229 tamanhos do SDK coincidiram com o catálogo. Total observado de 609 183 560 bytes. A rejeição por tamanho e digest permanece obrigatória. Não instalar com base neste índice.

Nos dois últimos modos usar blocos com tamanho em oito bytes sem sinal big-endian antes de cada conteúdo. Enviar por ordem lexicográfica de identificador um bloco com o nome UTF-8 e outro com os bytes. Não anexar sufixos. A referência local permite detetar divergências. Falta autenticar o catálogo e os pacotes junto do fornecedor, comprovar a correspondência aos ficheiros instalados, direitos e dependências transitivas. A amostra permanece excluída dos planos.

### Materiais candidatos do sysroot Linux amd64

[Extensão da reserva](https://github.com/croquete1/BioLab-Workbench/issues/7#issuecomment-7921104187). Em Windows, validei com GnuPG 2.4.9 num chaveiro temporário as assinaturas InRelease de [noble](https://archive.ubuntu.com/ubuntu/dists/noble/InRelease), [noble-updates](https://archive.ubuntu.com/ubuntu/dists/noble-updates/InRelease) e [noble-security](https://archive.ubuntu.com/ubuntu/dists/noble-security/InRelease). Exigi sucesso do processo e VALIDSIG com a impressão digital F6ECB3762474EDA9D21B7022871920D1991BC93C da [chave Ubuntu](https://keyserver.ubuntu.com/pks/lookup?op=get&search=0xF6ECB3762474EDA9D21B7022871920D1991BC93C). Confirmar a confiança na chave por canal independente antes de admitir a distribuição.

O [inventário](data/f01-sysroot.json) fixa por série o SHA-256 e tamanho de InRelease e de main/binary-amd64/Packages.xz, nesta ordem. Publicações de 25 de abril de 2024 e 21 de dezembro de 2026 às 15h37 e 15h19 UTC, respetivamente. Conferi o tamanho e SHA-256 do índice antes da descompressão e de cada pacote antes de ler o conteúdo. Para as três raízes libc6-dev, libstdc++-13-dev e zlib1g-dev, parti de noble, apliquei updates e conferi security. Sem divergência entre updates e security nos pacotes escolhidos. Segui a primeira alternativa de Depends e Pre-Depends. Obtive 24 pacotes com 24 622 378 bytes. Onze avisos copyright regulares têm hash registado. Outros 13 diretórios de documentação remetem para gcc-13-base ou gcc-14-base. Li os nomes das ligações sem as seguir. O validador exige um único aviso com SHA-256 ou uma referência à base GCC da mesma versão, declarada como dependência exata. A verificação cobre o índice fixado e não determina direitos de utilização.

Repeti a comparação de 30 entradas com 29 403 508 bytes. Usar `python -m scripts.f01_sysroot reference` para obter os nomes, tamanhos e SHA-256 e `python -m scripts.f01_sysroot compare` com os pares de blocos nome e conteúdo do protocolo Windows, sem catálogo inicial. O [comparador](../../scripts/f01_sysroot.py) recusa alterações ao índice, referências em falta, arquiteturas estranhas, versões de igualdade divergentes e pacotes extra. A verificação GnuPG é externa. Os índices remotos são mutáveis. Uma alteração exige nova revisão, sem atualizar automaticamente os hashes.

A seleção ainda não é um sysroot montado. A verificação de intervalos é descrita abaixo. Faltam pacotes essenciais, licenças e avisos aplicáveis, compatibilidade ABI e resolução real de bibliotecas por configuração. Não executar scripts de instalação nem incorporar estes pacotes nos planos sem revisão. Nenhuma instalação, montagem ou execução de upstream.

### Alternativas após a #507

[Reserva Windows](https://github.com/croquete1/BioLab-Workbench/issues/7#issuecomment-7921745493) e [Linux](https://github.com/croquete1/BioLab-Workbench/issues/7#issuecomment-7921756004) na base 235dd5c202e977471f9947fad33f6d8cacfca20d. Revisão técnica por agente — não independente.

#### Windows

Comparei o catálogo local com uma [versão distinta do catálogo](https://download.visualstudio.microsoft.com/download/pr/818333a1-5ddd-4c7f-90ab-8c5c9d9fe944/f026598c793676fad0c8dfd413108f108123689687c6f04063d6d8119c11bcb4/VisualStudio.vsman). A [documentação Microsoft](https://learn.microsoft.com/en-us/visualstudio/install/create-a-network-installation-of-visual-studio) descreve a opção de fixar a versão de instalação. Não executei o instalador. A [verificação anterior](https://github.com/croquete1/BioLab-Workbench/issues/7#issuecomment-7921676689) continua aplicável à divergência entre canal e manifesto. Não aceitar um canal com digest divergente.

| Catálogo | Componentes | Conteúdos com hash e assinatura conferidos | Nome do signatário coincidente |
|---|---|---:|---:|
| 17.14.37710.0 | Seleção da #507 | 232 | 158 |
| 17.14.38010.16 | Mesmos CRT, Tools 14.44.35230, SDK 10.0.26100.18 | 227 | 227 |

Procedimento em Windows PowerShell 5.1 com as DLL Microsoft verificadas na #507. Para cada entrada, obtive o ficheiro por HTTPS de download.visualstudio.microsoft.com sem redirects e conferi o SHA-256 antes de verificar a assinatura. Usei um temporário exclusivo com nome derivado do digest e extensão do tipo de pacote. Em SignatureManager com AddDefaultVerifiers, passei o stream, caminho e VerificationContext com Signer obtido por referência no catálogo. Exigi Success e comparei a lista Signers com subjectName separadamente, sem remover campos. Na primeira série, 74 MSI devolveram um nome sem OU=MOPR esperado no catálogo. A segunda série não apresentou esta diferença. Os resultados são observações externas e não são produzidos pelo comparador Python.

Para repetir a comparação de bytes, acrescentar `--alternative` a `python -m scripts.f01_platform catalog` e a `python -m scripts.f01_platform packages`. Mesmos blocos de entrada. O catálogo alternativo tem 17 957 851 bytes e SHA-256 bd78f6c7cb9edc1e9247ef071a42c47fb0a5fe5c5636a118744c8388d801dae1. Comparei os 615 578 230 bytes dos três VSIX e 224 conteúdos SDK. O novo VSIX Tools tem 26 606 933 bytes confirmados pelo hash. Sem mistura com a amostra instalada ou substituição automática do plano. Faltam a correspondência canal–catálogo, direitos de utilização, fecho de dependências e prova em ambiente isolado.

#### Linux

Usar `python -m scripts.f01_sysroot reference --check-versions` ou o mesmo argumento no modo compare. Para o inventário fixado, consultar apenas /usr/bin/dpkg --compare-versions no Linux, sem instalar ou consultar a base local de pacotes. Validar a sintaxe de todas as alternativas de Depends e Pre-Depends. A fotografia amd64 não usa qualificadores de arquitetura. Recusar grupos vazios, qualificadores como libc6:arm64 e formas não previstas. Só uma dependência direta selecionada pode justificar o aviso GCC partilhado. Comparar cada restrição da primeira alternativa selecionada, incluindo epoch e revisão Ubuntu. Falta de ferramenta, operador inesperado, timeout ou versão incompatível impedem sucesso. Nos outros sistemas a opção recusa a validação. O modo sem a opção mantém version_constraints_checked falso. A [impressão digital no arquivo Ubuntu](https://lists.ubuntu.com/archives/foundations-bugs/2020-May/422931.html) corrobora a chave usada na #507. Esta verificação não avalia dependências implícitas da imagem, ABI ou licenças.

#### SDK independente do canal Visual Studio

A alternativa NuGet separa o SDK dos pacotes MSVC. Fixei [Microsoft.Windows.SDK.CPP](https://www.nuget.org/packages/Microsoft.Windows.SDK.CPP/10.0.26100.9457) e [Microsoft.Windows.SDK.CPP.x64](https://www.nuget.org/packages/Microsoft.Windows.SDK.CPP.x64/10.0.26100.9457) em 10.0.26100.9457. O segundo exige exatamente a versão do primeiro. Verifiquei tamanhos e SHA-512 no índice NuGet e calculei os SHA-256 em NUGET_SDK. Em Windows PowerShell 5.1, NuGet.Packaging 6.14.3.1 com Authenticode válido, usei PackageSignatureVerifier com IntegrityVerificationProvider e SignatureTrustAndValidityVerificationProvider, alvo All, revogação Online, recusando pacotes sem assinatura, sem timestamp ou com revogação desconhecida. Ambos devolveram IsValid e assinatura Author de Microsoft Corporation. Os resultados externos não são inferidos pelo comparador.

Repetir a comparação de bytes com `python -m scripts.f01_platform nuget-sdk`, dois pares de blocos nome e conteúdo na ordem dos identificadores NUGET_SDK, sem catálogo. Não combinar com --alternative. Nos sete membros SDK da amostra da #506, coincidiram Windows.h, windef.h, stdio.h e ucrt.lib. Divergiram kernel32.Lib, mt.exe e rc.exe. Não misturar versões. Para admitir esta via é preciso rever os [termos indicados nos pacotes](https://aka.ms/WinSDKLicenseURL), rever a seleção própria abaixo, provar compatibilidade e resolver separadamente o runtime MSVC. Nenhum pacote foi instalado.

### Avisos da plataforma Ubuntu após a #508

[Reserva](https://github.com/croquete1/BioLab-Workbench/issues/7#issuecomment-7923339367). Base 078e6b9e9b8afb3ff211c8cb74620a711b7e2bad. Revisão técnica por agente — não independente. Leitura estática em Windows com Python 3.14, sem instalação. Para reproduzir, validar primeiro o [índice](data/f01-sysroot.json) com python -m scripts.f01_sysroot reference. Para cada entrada com aviso direto, juntar o campo file à raiz [Ubuntu](https://archive.ubuntu.com/ubuntu/), exigir tamanho e SHA-256 do pacote, ler o membro data.tar do ar em memória e comparar o SHA-256 do ficheiro regular indicado por copyright. Não seguir ligações. Onze avisos diretos conferidos, sete conteúdos distintos. As 13 referências partilhadas são as do índice validado na #508. Os prefixos abaixo remetem para os hashes completos desse índice.

| Família e pacotes abrangidos | Prefixo SHA-256 do aviso | Leitura e limite |
|---|---|---|
| GCC 13, base e dois dependentes | 08c6f3dee4 | GPLv3 e exceção de runtime para ficheiros abrangidos. Verificar os ficheiros usados e as condições da compilação. |
| GCC 14, base e onze dependentes | 20390f8a6f | Mesma ressalva. Conservar o aviso próprio da versão 14. |
| glibc, três pacotes | d3c95b56fa | LGPL 2.1 ou posterior para a maioria, com outras condições por ficheiro. O preâmbulo refere 2.23, mas o índice fixa 2.39-0ubuntu8.13. A mesma referência consta do empacotamento fonte abaixo. |
| libxcrypt, dois pacotes | 5a5e7ca0e9 | LGPL 2.1 ou posterior no conjunto, com secções distintas para domínio público e ferramentas de construção. |
| linux-libc-dev | 4ab34baa23 | O aviso geral remete para GPLv2. Conferir cada cabeçalho utilizado segundo as [regras do kernel](https://docs.kernel.org/process/license-rules.html). |
| rpcsvc-proto | e4ad185475 | BSD-3-Clause, MIT e termos de ferramentas, incluindo exceções Autoconf. Mapear pelo campo Files. |
| zlib, dois pacotes | 9e5b96d637 | Zlib nas secções Files observadas. Conservar o aviso e identificar modificações aplicáveis. |

No pacote linux-libc-dev 6.8.0-155.155, percorri os 988 membros regulares com sufixo .h e procurei em todos os bytes os literais SPDX-License-Identifier: e Linux-syscall-note. Ambos ocorrem em 889, só o primeiro em dez e nenhum em 89. A ausência do marcador não determina a licença. A contagem não interpreta expressões SPDX nem identifica quais os ficheiros que entram no produto.

O [descritor Ubuntu glibc](https://archive.ubuntu.com/ubuntu/pool/main/g/glibc/glibc_2.39-0ubuntu8.13.dsc) observado por HTTPS tem SHA-256 94247f84ef4e06270320dfffbc608d7fefa5f3afa5426a1699e87ca9aedbe28b. O [arquivo Debian](https://archive.ubuntu.com/ubuntu/pool/main/g/glibc/glibc_2.39-0ubuntu8.13.debian.tar.xz) coincidiu com os 518 964 bytes e SHA-256 55f770650ed35a69b68cb8cf4d3bbc7e6e14d98855c6ff25540a37682c334be8 declarados. O membro regular debian/copyright tem SHA-256 d3c95b56fa33e28b57860580f0baf4e4f4de2a268a2b80f1d031a5191bade265, igual aos três avisos binários. A menção antiga já existe no empacotamento. A verificação posterior da assinatura consta abaixo. A cobertura dos ficheiros upstream continua por demonstrar.

### Ligação dos 24 binários Ubuntu a sete descritores fonte

[Reserva](https://github.com/croquete1/BioLab-Workbench/issues/7#issuecomment-7923711129), base fd28be211aa7e5a0739dedfe7e03f6966914c9e7. Em Windows, GnuPG com chaveiro temporário e recuperação automática desativada. Exigi o SHA-256 de InRelease do [índice local](data/f01-sysroot.json), código zero e VALIDSIG da chave de arquivo F6ECB3762474EDA9D21B7022871920D1991BC93C. A primeira tentativa com caminho Windows absoluto do chaveiro falhou. Repeti no diretório temporário com homedir relativo.

Para cada série, comparei comprimento e SHA-256 de main/binary-amd64/Packages.xz e main/source/Sources.xz com InRelease antes de descomprimir. Em Packages conferi nome, versão e SHA-256 dos 24 binários e a correspondência de Source (ou nome do pacote) com o inventário. Em Sources usei nome e versão incluindo epoch, mas o nome do ficheiro segue o índice. Conferi tamanho, SHA-256 e assinatura de cada .dsc. Os índices fonte observados foram os seguintes.

- [noble](https://archive.ubuntu.com/ubuntu/dists/noble/main/source/Sources.xz), 1 383 940 bytes, 4f8e45d8f84dd2a6b7ce87695c70336114b9e96e6fd6db066c115f758e39308e.
- [noble-updates](https://archive.ubuntu.com/ubuntu/dists/noble-updates/main/source/Sources.xz), 630 840 bytes, b1cbb9c85a47eab2a9f0bfdce402af0e643f22ebb182a2cdf375987757b061ff.

| Descritor | Bytes | SHA-256 | Chave |
|---|---:|---|---|
| libxcrypt_4.4.36-4build1.dsc | 2300 | 68df46e1ca34983971acc5490a3eec493c6e88cdf4868acdcafba2831e910d78 | A |
| rpcsvc-proto_1.4.2-0ubuntu7.dsc | 2113 | 6b709480ee2da21cd97a17c9e030fcbb257fec9d3081741986705ebf21fbe6f2 | A |
| gcc-13_13.3.0-6ubuntu2~24.04.2.dsc | 39535 | ecb2742f6afe4629ea8302c7d7def886c43104bd452005b612cd141cba9096c4 | B |
| gcc-14_14.2.0-4ubuntu2~24.04.2.dsc | 46925 | a9e320890099ff59d9f20deaf2077ef70f33e444dbfb58336212f07577b4b0ad | B |
| glibc_2.39-0ubuntu8.13.dsc | 9391 | 94247f84ef4e06270320dfffbc608d7fefa5f3afa5426a1699e87ca9aedbe28b | B |
| linux_6.8.0-155.155.dsc | 9351 | 3f7f320bd76ecc4f0d24f6ad006dace1bb6fa346c9752e1384464aa73458763f | C |
| zlib_1.3.dfsg-3.1ubuntu2.3.dsc | 3162 | 01d8c26d0549eacbbd65bc4b51c076c407e9e429d081e4d472a13ec499ec2a3a | D |

Impressões digitais VALIDSIG observadas com código zero após importar as chaves públicas do [servidor Ubuntu](https://keyserver.ubuntu.com/).

- A — 4FB588A84C2DDE79A74C77876FA458DD1DB03F71, primária AEE1C8AAAAF0B7684019C546021B361B6B031B00.
- B — 50C4A0DDCF31E452CEB19B516569D855A744BE93.
- C — DB5D7CCAF3994E3395DA4D3EE8675DEECBEECEA3.
- D — 5FA4328810B0321AE1AD7DC3BFA4F6851081F31D.

A verificação liga metadados publicados. O chaveiro temporário não estabelece confiança nas identidades. Faltam revisão de confiança, termos por ficheiro e prova da construção dos binários. Nenhuma instalação ou execução de pacotes.

### Diagnóstico offline do canal Visual Studio 17.14.38010.16

F01.1, #7, base bb6fff45dddcb42ce3dbeb0422aa98cb58aa137d. Revisão técnica por agente — não independente. No Linux, comparei o [canal 17](https://aka.ms/vs/17/release/channel) com o catálogo alternativo acima. Para reproduzir com cópias locais, fornecer os 91 703 bytes do canal seguidos dos bytes do catálogo, sem separador ou conversão de texto.

~~~sh
cat canal.json VisualStudio.vsman | python3 -m scripts.f01_platform channel
~~~

O modo channel fixa ambos os ficheiros por tamanho e SHA-256 antes de comparar os metadados. Não abre URLs. O canal de SHA-256 14ccdd4929aa08b2a381f35cb19b2fd65242db2fa2a7dd387c595b817a7ed99b declara 30 443 625 bytes e f026598c793676fad0c8dfd413108f108123689687c6f04063d6d8119c11bcb4. Confirmados 17 957 851 bytes e bd78f6c7cb9edc1e9247ef071a42c47fb0a5fe5c5636a118744c8388d801dae1. O resultado esperado é JSON com size_matches e sha256_matches falsos e saída 1. Entradas desconhecidas são recusadas sem relatório de comparação. Os modos catalog e packages continuam a comparar observações locais.

O [canal estável](https://aka.ms/vs/stable/channel) 18.13.12514.329 de SHA-256 b4bfc6b76c0408a363a00b4e7369c892cc24f46b13859dc58a9645a97941dd27 declara 32 010 258 bytes e f20d9f1ee37641a79e4ae049ae4fbb8727d65aee2837e5609caf84623d8bb70f. Observei 18 824 106 bytes e 3f82f14d31c63915cdf1e3caee5c562bb937727423e0d557abe52594addfc29f. Nos quatro pacotes alternativos, as 227 referências coincidem por nome, tamanho declarado, URL e SHA-256 entre catálogos. A comparação manual dos metadados não confirma os binários nem as assinaturas. Manter ambas as versões fora da execução até obter uma distribuição coerente e verificar os restantes requisitos.

No linux-libc-dev fixado, conferi o tamanho e SHA-256 do pacote antes de ler os 988 cabeçalhos sem instalação. Dos dez com SPDX mas sem Linux-syscall-note, cinco indicam MIT e cinco BSD-3-Clause. Em sound/compress_params.h a expressão combina GPL-2.0 WITH Linux-syscall-note e MIT por AND, não por OR. Dos 89 sem SPDX, 58 contêm comentários com termos como copyright, licença ou garantia e 31 ficaram sem correspondência nessa pesquisa. Rever os textos e a utilização efetiva antes de decidir direitos.

### Conferência dos registos de compilação Ubuntu no Launchpad

[Reserva](https://github.com/croquete1/BioLab-Workbench/issues/7#issuecomment-7925882761), base 83132e695e7b8fd100b7065c7e198e2dc1ee86fc. Revisão técnica por agente — não independente. Para as versões acima, consultei getPublishedSources em ubuntu/+archive/primary da API 1.0, série noble, estado Published e série de publicação Release ou Updates conforme o índice. As impressões digitais primárias das contas indicadas por package_signer_link coincidem com A a D da tabela anterior. Para A comparei a primária associada à subchave de assinatura. Contas observadas em [A](https://api.launchpad.net/1.0/~juliank/gpg_keys), [B](https://api.launchpad.net/1.0/~mdeslaur/gpg_keys), [C](https://api.launchpad.net/1.0/~smb/gpg_keys) e [D](https://api.launchpad.net/1.0/~mrmajumder/gpg_keys).

| Fonte | Publicação | Build amd64 | Chave | Binários fixados |
|---|---|---|---|---:|
| gcc-13 | [19232879](https://api.launchpad.net/1.0/ubuntu/+archive/primary/+sourcepub/19232879) | [34099684](https://api.launchpad.net/1.0/~ubuntu-security/+archive/ubuntu/ubuntu-security-staging/+build/34099684) | B | 3 |
| gcc-14 | [19232882](https://api.launchpad.net/1.0/ubuntu/+archive/primary/+sourcepub/19232882) | [34099714](https://api.launchpad.net/1.0/~ubuntu-security/+archive/ubuntu/ubuntu-security-staging/+build/34099714) | B | 12 |
| glibc | [19025421](https://api.launchpad.net/1.0/ubuntu/+archive/primary/+sourcepub/19025421) | [34068405](https://api.launchpad.net/1.0/~ubuntu-security/+archive/ubuntu/ppa/+build/34068405) | B | 3 |
| libxcrypt | [15978175](https://api.launchpad.net/1.0/ubuntu/+archive/primary/+sourcepub/15978175) | [28038216](https://api.launchpad.net/1.0/ubuntu/+source/libxcrypt/1:4.4.36-4build1/+build/28038216) | A | 2 |
| linux | [19012012](https://api.launchpad.net/1.0/ubuntu/+archive/primary/+sourcepub/19012012) | [34057663](https://api.launchpad.net/1.0/~canonical-kernel-security-team/+archive/ubuntu/ppa/+build/34057663) | C | 1 |
| rpcsvc-proto | [15978315](https://api.launchpad.net/1.0/ubuntu/+archive/primary/+sourcepub/15978315) | [28038980](https://api.launchpad.net/1.0/ubuntu/+source/rpcsvc-proto/1.4.2-0ubuntu7/+build/28038980) | A | 1 |
| zlib | [18894654](https://api.launchpad.net/1.0/ubuntu/+archive/primary/+sourcepub/18894654) | [33864355](https://api.launchpad.net/1.0/~ubuntu-security-proposed/+archive/ubuntu/ppa/+build/33864355) | D | 2 |

Percorri as páginas de getPublishedBinaries de cada publicação. Para cada nome e versão fixados encontrei uma entrada publicada na mesma série e arquitetura noble/amd64. Os sete build_link indicam Successfully built para a fonte e versão esperadas. Os arquivos de construção indicados pelo Launchpad incluem áreas de preparação. A seleção de binários continua limitada ao índice Ubuntu assinado.

Para repetir offline, obter previamente os campos buildinfo_url e changesfile_url de cada build. Ordenar os 14 nomes de ficheiro como em BUILD_RECORDS de scripts/f01_sysroot.py, por ordem lexicográfica crescente. Fornecer a python -m scripts.f01_sysroot build-records pela entrada padrão os pares nome UTF-8 e conteúdo original, cada bloco precedido do respetivo comprimento em oito bytes sem sinal, big-endian. O verificador não acede à rede.

Em Windows, 345 179 bytes comparados com os hashes fixados. Para cada pacote, nome, tamanho e SHA-256 coincidem com Checksums-Sha256 dos dois registos. Cada .changes também identifica o .buildinfo correspondente. Alteração do último byte, truncagem e byte extra deram saída 1. Os registos recebidos por HTTPS não constituem atestação assinada de build ou reprodução independente. A associação às contas é corroborativa e continua sujeita a revisão de confiança.


### Seleção separada do SDK NuGet x64

[Reserva](https://github.com/croquete1/BioLab-Workbench/issues/7#issuecomment-7926201575), base 83132e695e7b8fd100b7065c7e198e2dc1ee86fc. Revisão técnica por agente — não independente. Os canais Visual Studio 17.12, 17.10 e 17.8 LTSC também devolveram Content-Length diferente do tamanho declarado para o catálogo. A consulta HEAD não verifica o conteúdo. Mantém-se a divergência do canal 17.14. A via NuGet permite conferir o SDK separadamente, sem resolver a origem do runtime MSVC.

Usar python -m scripts.f01_platform nuget-inventory com a mesma entrada binária de nuget-sdk. Cada pacote tem dois blocos, nome UTF-8 e conteúdo original, com comprimento de oito bytes sem sinal em big-endian antes de cada bloco. Ordem crescente dos dois nomes em NUGET_SDK. O verificador compara o tamanho e SHA-256 de cada pacote antes de abrir o ZIP em memória. Lê apenas os seguintes membros, sem escrever ficheiros ou executar ferramentas.

| Seleção dentro dos pacotes 10.0.26100.9457 | Membros |
|---|---:|
| c/Include/10.0.26100.0/um/ | 2191 |
| c/Include/10.0.26100.0/shared/ | 304 |
| c/Include/10.0.26100.0/ucrt/ | 66 |
| c/um/x64/ | 482 |
| c/ucrt/x64/ | 8 |
| c/bin/10.0.26100.0/x64/ apenas mt.exe, mt.exe.config, rc.exe e rcdll.dll | 4 |

Windows, Python 3.14. Nos dois pacotes fixados, 3055 membros, 345 134 816 bytes descomprimidos, máximo de 44 217 734 bytes por membro. SHA-256 do mapa de caminhos originais para pares de tamanho e SHA-256, serializado com fingerprint do plano, b8c2859d1181563e21df1343b7a45f6f950d1b415f1fd91cc4ba916d42e3496f. Duplicados sem distinção de maiúsculas, divergências e bytes extra invalidam a comparação. Os diretórios incluem ficheiros auxiliares e variantes de bibliotecas. Este inventário não identifica o subconjunto mínimo usado nem concede direitos de distribuição. A comparação não verifica assinaturas, não altera os planos e não demonstra compatibilidade.

### Proveniência MSVC x64 após a #512

[Reserva](https://github.com/croquete1/BioLab-Workbench/issues/7#issuecomment-7926418748), base e6419eb2877c0b414d82736266c5092a70a97944. Revisão técnica por agente — não independente. No [catálogo 17.14.37710.0](https://download.visualstudio.microsoft.com/download/pr/bc92e2cb-33de-4a0c-995d-efa817f16b16/6e470016e4324c84c255ffd0beb3767d17ec89cc8561e9409ee3e1f6d29400f5/VisualStudio.vsman), conferido contra CATALOG_SHA256, selecionei os quatro VSIX abaixo. Transferências HTTPS sem redirecionamentos. Comparei SHA-256 antes de abrir os arquivos. MSVC_PACKAGES em scripts/f01_platform.py fixa nomes, tamanhos observados e hashes. Os tamanhos declarados dos VSIX divergem, incluindo Store (28 032 384 declarados e 27 596 908 observados) e Redist (3 236 248 declarados e 3 224 191 observados). A ligação ao canal continua sem prova.

| Pacote após Microsoft.VC.14.44.17.14. | Versão | Conteúdo conferido | Carimbo UTC |
|---|---|---|---|
| CRT.Headers.base | 14.44.35220 | include/vcruntime.h e include/vector | 2025-10-17 06:45:50.480 |
| CRT.Redist.X64.base | 14.44.35211 | Dez DLL de Microsoft.VC143.CRT | 2025-06-11 04:58:39.330 |
| CRT.x64.Store.base | 14.44.35226 | lib/x64/msvcprt.lib, msvcrt.lib e vcruntime.lib | 2026-04-10 19:52:15.780 |
| Tools.HostX64.TargetX64.base | 14.44.35229 | bin/Hostx64/x64/lib.exe e link.exe | 2026-08-27 17:25:09.179 |

A amostra local coincide em sete de sete ficheiros por tamanho e SHA-256 sob Contents/VC/Tools/MSVC/14.44.35207/. O pacote Desktop anteriormente observado não contém as três bibliotecas de importação. O pacote Store inclui os caminhos normais, sem usar os subdiretórios store ou uwp. Não substituir as ferramentas pelas de 14.44.35230 do catálogo alternativo, cujos dois hashes diferem. Os três VSIX CRT têm hashes iguais entre os dois catálogos. A observação dos 232 conteúdos anteriores mantém o seu âmbito original.

Em Windows PowerShell 5.1, após verificar Authenticode de Setup e Setup.Common instaladas, SignatureManager.AddDefaultVerifiers e Verify sobre os quatro VSIX devolveram Success para Microsoft Corporation, OU=OPC. PackageDigitalSignatureManager.VerifySignatures(false) devolveu Success e zero partes de Contents fora da assinatura em cada pacote. A cadeia X509 direta à data da consulta devolveu NotTimeValid nos três CRT (certificados expirados em 6 de maio de 2026) e passou em Tools. Não ignorar expiração.

Em PowerShell moderno com .NET, li EncodedTime, SignatureValue e X509Certificate da assinatura OPC. Para os quatro carimbos, Rfc3161TimestampToken.TryDecode consumiu o conteúdo completo. VerifySignatureForData aceitou os bytes descodificados de SignatureValue e recusou a alteração de um bit. X509Chain.Build para signatário e autoridade temporal, com VerificationTime do carimbo e revogação Online, passou nas oito cadeias até Microsoft Root Certificate Authority 2010. Impressões digitais dos certificados de assinatura, por ordem da tabela, 5A8A06A92FB7DED12E278B3505570A469E888328, 8D68C42C0E1487E33AFCD85B764E514AFC2F8772 para ambos os pacotes seguintes e DD6E7B7522E2CC300982AC84BF0CD0CC59CB7310 para Tools.

Get-AuthenticodeSignature indicou Valid nas dez DLL de versão 14.44.35211.0 em Contents/VC/Redist/MSVC/14.44.35112/x64/Microsoft.VC143.CRT/. Excluídos debug_nonredist, OneCore, Spectre e OpenMP. A verificação usou temporários exclusivos, removidos no fim, sem carregar as DLL como código ou instalar pacotes.

Repetir a comparação offline com python -m scripts.f01_platform msvc-inventory. Fornecer por stdin os quatro pares nome VSIX e conteúdo na ordem lexicográfica de MSVC_PACKAGES. Cada bloco começa pelo comprimento em oito bytes sem sinal big-endian. O mapa dos caminhos originais das dez DLL para tamanho e SHA-256 soma 1 845 512 bytes e tem fingerprint 4f75f43a273a1b8e1f899d15a5b9996c830a39d8990c6677408d31dc148433c8. O modo recusa mistura de versões, truncagem e cauda extra. Não verifica assinaturas, não identifica as DLL efetivamente carregadas nem demonstra direitos ou compatibilidade.

### Comparação direta da distribuição 17.14.38010.16

[Reserva](https://github.com/croquete1/BioLab-Workbench/issues/7#issuecomment-7926817205), base c57961eebc7fa8ebb7c3fc68a920d8c92a29aeb6. Windows, Python 3.14.4. O modo channel anterior só reconhece os bytes observados. Não conseguia confirmar uma nova transferência que correspondesse exatamente à declaração do canal. Os modos adicionais separam a comparação direta da reprodução do incidente. Nenhum altera os planos.

- python -m scripts.f01_platform channel-declared recebe o canal fixado seguido do catálogo sem prefixos. Compara os bytes em fluxo com o tamanho e SHA-256 declarados pelo próprio canal, sem interpretar o catálogo. Só produz JSON em caso de igualdade. Excesso, truncagem, canal desconhecido ou hash divergente dão saída 1. Uma transferência corrigida teria ainda de passar por revisão de assinaturas e de conteúdo.
- python -m scripts.f01_platform channel-msvc recebe o mesmo canal e o catálogo observado da #511, seguidos de quatro pares nome VSIX e conteúdo. Cada bloco do par começa pelo comprimento em oito bytes sem sinal big-endian. Ordem da tabela, com nomes completos Microsoft.VC.14.44.17.14. seguidos da coluna Pacote e de .vsix. Comparar apenas as ferramentas 14.44.35230 neste diagnóstico. O modo msvc-inventory da #513 mantém 14.44.35229.
- O relatório exige igualdade de buildVersion e productDisplayVersion, tamanho e SHA-256 do catálogo e dos quatro VSIX. A comparação dos tamanhos declarados lê o catálogo original antes de qualquer ajuste usado pelo inventário local. Os 227 membros referem-se à seleção histórica da #511. A secção vsix confere separadamente quatro ficheiros, incluindo Store e Redist. Uma divergência conhecida produz JSON e saída 1. Bytes não fixados nesta reprodução são recusados sem relatório.

#### Relatório para o fornecedor, não enviado

Visual Studio 2022 Release 17.14.47, build 17.14.38010.16. Obter o [canal](https://aka.ms/vs/17/release/channel) de 91 703 bytes e SHA-256 14ccdd4929aa08b2a381f35cb19b2fd65242db2fa2a7dd387c595b817a7ed99b. Localizar Microsoft.VisualStudio.Manifests.VisualStudio e comparar o [ficheiro apontado](https://download.visualstudio.microsoft.com/download/pr/818333a1-5ddd-4c7f-90ab-8c5c9d9fe944/f026598c793676fad0c8dfd413108f108123689687c6f04063d6d8119c11bcb4/VisualStudio.vsman) sem reformatação. Versão e build coincidem. O canal declara 30 443 625 bytes e SHA-256 f026598c793676fad0c8dfd413108f108123689687c6f04063d6d8119c11bcb4. Recebidos 17 957 851 bytes e SHA-256 bd78f6c7cb9edc1e9247ef071a42c47fb0a5fe5c5636a118744c8388d801dae1. Comparar também os payloads abaixo pelos URLs do catálogo.

| Pacote | Bytes declarados | Bytes recebidos | SHA-256 |
|---|---:|---:|---|
| CRT.Headers.base | 2 128 977 | 2 116 223 | igual |
| CRT.Redist.X64.base | 3 236 248 | 3 224 191 | igual |
| CRT.x64.Store.base | 28 032 384 | 27 596 908 | igual |
| Tools.HostX64.TargetX64.base | 26 662 736 | 26 606 933 | igual |

Solicita-se a identificação da representação a que se aplicam os campos size e sha256, o procedimento oficial de validação e, se necessário, a publicação de referências corrigidas. Existe um [relato da versão 17.14.41 no Microsoft Q&A](https://learn.microsoft.com/en-us/answers/questions/6007242/visual-studio-build-tools-2022-official-catalog-si) sem explicação confirmada. Não extrapolar a causa entre versões.

### Alternativa Windows sem o canal Visual Studio

[Reserva](https://github.com/croquete1/BioLab-Workbench/issues/7#issuecomment-7927249812) e [inventário](https://github.com/croquete1/BioLab-Workbench/issues/7#issuecomment-7927318130), base 66d62f090122008c7001886838e2d74e41bb61eb. Revisão técnica por agente — não independente. Avaliação estática de materiais, sem instalação, importação ou execução de upstreams.

#### MSYS2 CLANG64

O [ambiente CLANG64](https://www.msys2.org/docs/environments/) oferece LLVM, libc++ e MinGW-w64 para Windows x64, com UCRT do sistema. A cadeia proposta dispensa o manifesto Visual Studio e os seus VSIX. Continua a exigir uma imagem Windows revista, incluindo UCRT e bibliotecas do sistema. Não combinar objetos C++ com o perfil MSVC.

Em Windows, Python 3.14.4 e GnuPG do Git para Windows, usei o [índice CLANG64](https://repo.msys2.org/mingw/clang64/clang64.db), a [assinatura destacada](https://repo.msys2.org/mingw/clang64/clang64.db.sig) e o [chaveiro MSYS2](https://github.com/msys2/MSYS2-keyring/tree/d3ca882336e9c7ee6d2d81d03d732d5aa87406aa). O chaveiro é ASCII, a leitura inicial como chaveiro binário falhou. Importei-o numa pasta temporária exclusiva sem recuperação automática de chaves. Antes de interpretar o índice exigi sucesso de gpg --verify e VALIDSIG. Para cada pacote comparei CSIZE e SHA256SUM antes da verificação da assinatura destacada. Índice e 20 pacotes devolveram código zero e VALIDSIG 5F944B027F7FE2091985AA2EFA11531AA0AA7F57. Uma cópia do índice com um bit alterado devolveu BADSIG e código 1. Com --check-sigs, as três chaves de msys2-trusted certificam esta chave. Excluí da contagem uma certificação adicional de uma chave em msys2-revoked. A chave de assinatura não consta das revogadas. O commit do chaveiro aparece sem assinatura no GitHub e GnuPG indicou TRUST_UNDEFINED. Confirmar as raízes por canal independente. Nenhuma confiança foi instalada no sistema.

O [inventário fixado](data/f01-clang64.json) identifica a fotografia de 21 de dezembro de 2026. A partir de clang, llvm e llvm-openmp, percorrer DEPENDS, resolver cc-libs pelo fornecedor libc++-runtime e conferir igualdades com e sem revisão. O índice usa o prefixo mingw-w64-clang-x86_64-, omitido nas chaves curtas. São 20 pacotes, 297 315 213 bytes. As dependências opcionais e de construção dos próprios pacotes ficam fora desta contagem. Não é uma resolução geral de pacotes.

Li as listas dos arquivos em memória. Todos incluem ficheiros regulares em share/licenses. Encontrei clang.exe, clang++.exe, ld.lld.exe, llvm-ar.exe, llvm-ranlib.exe, windres.exe, windows.h, c++/v1/vector, libucrt.a, libc++.dll e libomp.dll sob clang64. Os metadados incluem Apache-2.0 com exceção LLVM, ZPL, LGPL, MIT, BSD e termos de documentação por componente. Falta conferir os textos e direitos de cada membro efetivamente usado. Uma assinatura de pacote não demonstra reprodução do build.

Para repetir a comparação de bytes, fornecer a python -m scripts.f01_platform clang64 os 45 pares nome e conteúdo em ordem lexicográfica crescente. Usar clang64.db, clang64.db.sig, msys2.gpg, msys2-trusted, msys2-revoked, os 20 nomes file e os mesmos nomes com sufixo .sig. Cada bloco começa pelo comprimento em oito bytes sem sinal big-endian. Resultado observado de 297 964 419 bytes. A CLI não consulta a rede, não valida assinaturas e não altera permissões ou receitas. Os índices remotos são mutáveis. Uma atualização exige nova revisão, sem substituir os hashes automaticamente.

#### Comparação com LLVM-MinGW

O [arquivo UCRT x86_64 20261215](https://github.com/mstorsjo/llvm-mingw/releases/tag/20261215) tem 190 743 735 bytes e SHA-256 3a8a99a53ba23f48e8f9c41214e3170a97aeb1b0b7d9dd2eb4e2c514669a2797, recalculado em memória. A tag c2c348640473387f9955d596791ebe39c6b52d0b e o [commit](https://github.com/mstorsjo/llvm-mingw/tree/75e3a85a31b8375785d5a8b1656b3c5bf1c5144a) surgiram sem assinatura. A consulta de atestação por digest devolveu HTTP 404, resultado inconclusivo. A [licença ISC](https://github.com/mstorsjo/llvm-mingw/blob/75e3a85a31b8375785d5a8b1656b3c5bf1c5144a/LICENSE.txt) abrange os componentes próprios. O ZIP inclui outras arquiteturas, Python e BusyBox com termos separados. Adiar esta via devido à proveniência mais fraca e à seleção adicional necessária.

### CLANG64 para a avaliação documental de OpenMM Windows

[Reserva](https://github.com/croquete1/BioLab-Workbench/issues/7#issuecomment-7927793478), base 190e4afa4196efa667f241270d408d59ca95465e. A [aprovação do proprietário em regime F01 assistido](https://github.com/croquete1/BioLab-Workbench/pull/515#issuecomment-7927785493) prioriza apenas esta avaliação documental. Mantêm-se adiadas a via LLVM-MinGW e a troca direta no RDKit.

#### Observação estática no Windows

Conferi os 20 pacotes contra [a referência da #515](data/f01-clang64.json) em tamanho e SHA-256 antes de percorrer os arquivos com Python 3.14.4. Sem instalação ou importação de código. Para a inspeção estática usei dumpbin.exe /dependents de MSVC 14.44.35207 já instalado (SHA-256 CFEE7ED764B7B0866AAE0BE12F9C0AD2A7F5AECC4046BA2B7DE26335827CA815), após verificar Authenticode de dumpbin e link. Ficheiros temporários numerados .bin em pasta exclusiva removida no fim. O comparador offline não requer MSVC, dumpbin ou o canal Visual Studio.

O [inventário de membros](data/f01-clang64-members.json) fixa caminhos, pacotes, tamanhos, hashes e nomes importados. A segunda leitura dos pacotes conferiu a origem de cada membro e a máquina PE AMD64 dos 20 binários. A seleção de 55 ficheiros compreende os seguintes grupos.

| Grupo | Total | Alcance |
|---|---:|---|
| Ferramentas e bibliotecas de partida | 12 | Oito executáveis e quatro DLL candidatas, incluindo libc++, libomp, libunwind e libwinpthread. A seleção inicial não demonstra utilização. |
| DLL adicionais | 8 | libclang-cpp, libLLVM-23, libffi-8, libiconv-2, libxml2-16, libz-1, zlib1 e libzstd. |
| Amostras de cabeçalhos, objetos e bibliotecas | 7 | windows.h, vector, crt2.o, libkernel32.a, libucrt.a, libc++.a e builtins x86_64. |
| Avisos e documentação de licença | 28 | 19 conteúdos distintos, com pelo menos um ficheiro por pacote. Preservar a associação mesmo quando os hashes coincidem. |

ld.lld.exe e libLLVM-23.dll referenciam libz-1.dll. libxml2-16.dll referencia zlib1.dll. Ambas pertencem ao pacote zlib. Conferir os dois nomes sem tratar um como substituto do outro. Restam 22 nomes externos declarados, incluindo contratos API Set e UCRT. A lista externa não concede autorização de carregamento. Não foi demonstrada a resolução numa imagem Windows isolada, a ausência de cargas dinâmicas, a cobertura de processos auxiliares ou a suficiência dos sete ficheiros de amostra.

#### Repetição independente da análise de arquivos

Usar python -m scripts.f01_platform clang64-members com os 55 pares caminho e conteúdo, por ordem lexicográfica dos caminhos completos em members. Cada bloco começa pelo comprimento em oito bytes sem sinal big-endian. Comparação real de 246 830 955 bytes. O modo clang64 anterior continua a conferir os 45 materiais de distribuição. A nova comparação exige os dois índices locais fixados, confere o grafo declarado e os bytes recebidos. Não descomprime pacotes nem volta a calcular importações. A origem dos membros e as assinaturas exigem validação externa.

Antes da próxima decisão, delimitar os materiais em falta e conferir a imagem Windows, as dependências externas e os direitos dos membros efetivamente usados. Manter as receitas existentes inalteradas até revisão dos requisitos de compatibilidade e isolamento.

#### Triagem dos 19 textos distintos

Conferi os hashes dos 28 ficheiros e comparei cabeçalhos, identificadores e ressalvas dos textos distintos com as declarações do índice. Prefixos SHA-256 remetem para os valores integrais no inventário. A triagem não substitui a leitura integral dos termos e das exceções aplicáveis por ficheiro.

| Componentes | Prefixos | Observação |
|---|---|---|
| clang, compiler-rt, libc++, libunwind, lld, LLVM e OpenMP | ebcd9bbf, 1a8f1058, 539dd7ae, b5efebca, f7891568, 8d85c105, fdad1758 | Apache 2.0 com exceções LLVM nos cabeçalhos. Conservar as sete variantes. |
| CRT e headers MinGW-w64 | 99a69660, 1db8da07, f38e6194, 8d8f9924 | ZPL 2.1 com ressalvas, avisos próprios de runtime e referências a componentes GPL. O DDK opcional refere ReactOS e termos mistos. Não presumir que integra a seleção necessária. |
| libiconv | 8ceb4b9e, 20e50fe7, ff0400ff | README distingue bibliotecas e cabeçalhos LGPL do programa e documentação GPL. O grafo inclui libiconv-2.dll via libxml2-16.dll. |
| libffi, winpthreads e libxml2 | 17b64dc6, 63263614, 5d487388 | Termos permissivos com avisos distintos. Rever ressalvas de libxml2 e secções BSD de winpthreads. |
| zlib e zstd | e32ff4e0, 70552664 | Aviso zlib e texto BSD de Zstandard. O índice de zstd menciona também alternativa GPL. Não concluir que o conjunto de avisos é suficiente para redistribuição. |

### Fornecedores Windows das 22 referências CLANG64

[Reserva](https://github.com/croquete1/BioLab-Workbench/issues/7#issuecomment-7928986118) e [extensão](https://github.com/croquete1/BioLab-Workbench/issues/7#issuecomment-7929042993), base a284b78d43cd527068e32793582b1b2beeb3a43b. Revisão técnica por agente — não independente. Apenas observação do sistema operativo. Nenhum binário CLANG64 ou científico foi carregado como código.

Com o dumpbin identificado acima e /imports, reli os 20 PE após conferir tamanho e SHA-256 dos pacotes e SHA-256 dos membros. Exigi correspondência dos nomes importados de cada PE com o [grafo da #516](data/f01-clang64-members.json). Os 1485 registos externos por nome deram [447 pares distintos de módulo e símbolo](data/f01-windows-symbols.json). A mesma função em dois contratos conta duas vezes. A segunda leitura produziu o mesmo mapa ordenado. Os ficheiros temporários da inspeção foram eliminados.

| Referências | Fornecedor observado em Windows x64 | Pares |
|---|---|---:|
| Treze contratos api-ms-win-crt | ucrtbase.dll | 220 |
| api-ms-win-core-synch-l1-2-0.dll | kernelbase.dll | 4 |
| advapi32, bcrypt, kernel32, ntdll, ole32, shell32, version e ws2_32 | Oito DLL homónimas | 223 |

Executar python -m scripts.f01_windows_providers sem argumentos num processo CPython Windows AMD64. Os dois inventários são fixados por hash. O diagnóstico usa o [carregador de API Set](https://learn.microsoft.com/en-us/windows/win32/apiindex/windows-apisets) com pesquisa limitada a System32 para os 22 nomes autorizados. Confere o fornecedor efetivo de cada nome mesmo quando partilham a mesma DLL. Exige GetProcAddress para cada símbolo, sem invocar as funções ou emitir endereços. Liberta cada referência e calcula o tamanho e SHA-256 dos dez ficheiros no disco. Uma ausência ou divergência impede o relatório de sucesso. As restantes plataformas recusam a operação.

Windows local 10.0.26200.10251, CPython 3.14.4, 22 nomes resolvidos e 447 pares disponíveis. Impressão do mapa dos ficheiros b992a69dcbc31e6af97f9ca0b1d3f958cfa4ec84c652b290d461cd4f0ceea5d6. Conferência separada com Get-FileHash e Get-AuthenticodeSignature em System32, dez hashes coincidentes e dez estados Valid. O diagnóstico portátil não afirma ter validado assinaturas. Uma atualização do Windows pode mudar os hashes.

O teste Windows regista F01_WINDOWS_PROVIDERS, build do SO e impressão do mapa no log da CI. Verificar a identificação da imagem nesse mesmo job. A prova refere-se ao processo de diagnóstico na imagem observada. Não comprova resolução no AppContainer, compatibilidade ABI, carga dinâmica completa, ausência de redirecionamentos posteriores ou aprovação da imagem de execução.

### Resolução no AppContainer Windows

[Reserva #7](https://github.com/croquete1/BioLab-Workbench/issues/7#issuecomment-7929387128) sobre 039c32c9abc8ed5689089ea60bb744c4fbefb3aa. Revisão técnica por agente — não independente.

No job docs Windows, o modo sintético de `python -m scripts.f01_sandbox windows` reutiliza os dois inventários verificados por SHA-256 no processo pai. Para respeitar o limite da linha de comandos e evitar acesso ao checkout pelo filho, só a tabela de nomes, fornecedores e símbolos segue como dados JSON comprimidos em Base64. O filho confirma o token AppContainer, restringe LoadLibraryExW a System32, confere o caminho devolvido por GetModuleFileNameW e exige GetProcAddress para cada par antes de libertar o módulo. Não invoca os símbolos pesquisados.

Aceitação no mesmo resultado das restantes fronteiras da sandbox, com `system_references` igual a 22, `system_providers` igual a 10 e `system_symbol_pairs` igual a 447. Um caminho diferente, exportação ausente ou métrica incompleta impede o sucesso. A resolução no processo Python da imagem observada não prova a carga do OpenMM, a ABI, a identidade binária dos destinos de reencaminhamento ou os direitos de distribuição. Nenhuma alteração às permissões, aos limites ou ao modo de candidatos.

### Suficiência dos materiais CLANG64 e perímetro de distribuição

[Reserva #7](https://github.com/croquete1/BioLab-Workbench/issues/7#issuecomment-7929848664) sobre e6f832e34060433b9b13c0e4b6ee570711e3a2e9. Revisão técnica por agente — não independente. [Cobertura por pacote e hashes adicionais](data/f01-clang64-coverage.json). Complementa os 55 membros sem modificar a seleção aprovada.

Windows, Python 3.14.4. Repetir com `python -m scripts.f01_clang64_coverage` e stdin binário contendo os 20 arquivos originais concatenados por ordem lexicográfica das chaves de packages em [f01-clang64.json](data/f01-clang64.json), sem separadores. Comparei os 297 315 213 bytes comprimidos por tamanho e SHA-256 antes de interpretar cada arquivo. Não repeti a autenticação das assinaturas. A segunda passagem pelo CLI reproduziu o JSON. Não extrair nem executar scripts.

- 9 289 ficheiros regulares em clang64/, 1 432 304 699 bytes, sem colisões por casefold. Cada manifest_sha256 cobre o mapa de caminhos para bytes e sha256 em JSON ASCII compacto com chaves ordenadas. Não inclui metadados do pacote. O único .INSTALL, de libxml2, fica excluído. Não assumir a existência de um catálogo XML criado durante a instalação.
- Os 55 membros anteriores conferem por pacote, caminho, tamanho e SHA-256. Aos sete materiais de amostra juntam-se 15 entradas candidatas de ligação, incluindo início e fim do CRT, arranque de DLL, bibliotecas MinGW, ABI C++, importação de runtimes e bibliotecas do sistema. Presença verificada, utilização por demonstrar. Não misturar bibliotecas estáticas e de importação por omissão.
- 31 caminhos de avisos, 20 conteúdos distintos. As duas cópias adicionais de zlib repetem e32ff4e0. O ficheiro LLVM Support/LICENSE.TXT (54cbc326) identifica Apache-2.0 WITH LLVM-exception e remete para a [licença LLVM](https://llvm.org/LICENSE.txt). Preservar todos os caminhos. A pesquisa por diretório e nomes não deteta todas as ressalvas incorporadas nos fontes.

#### Separação por finalidade

| Perímetro observado | Tratamento proposto e prova em falta |
|---|---|
| Oito ferramentas e nove DLL alcançáveis pelas importações declaradas | Manter no ambiente de construção. Não distribuir a cadeia com o produto. A via libLLVM-23 → libxml2-16 → libiconv-2 pertence a este grupo. |
| libiconv e libcharset | O README distingue as bibliotecas LGPL do programa e documentação GPL. Conferi COPYING.LIB 2.1, secções 4 e 6. Para propor distribuição da DLL, reunir fonte correspondente da versão empacotada, alterações e instruções de construção. Avaliar ainda avisos, cópia da licença, substituição da biblioteca e termos da obra ligada. O inventário binário não contém esta prova. |
| libc++, libunwind, libomp e libwinpthread | As quatro raízes candidatas não atingem libiconv no grafo observado. Apenas libc++.dll é comum aos dois grupos. Conservar licenças LLVM específicas e avisos de winpthreads incluindo secções BSD. Determinar quais entram realmente no produto pelo mapa de ligação, importações finais e cargas dinâmicas. |
| CRT, builtins, headers e objetos estáticos | Rastrear membros incorporados por ficheiro, incluindo exceções LLVM, ressalvas MinGW e material de terceiros. Deixar DDK fora da proposta. Uma DLL ausente do grafo não exclui incorporação estática. |
| Windows e UCRT | Usar apenas os fornecedores da imagem revista. Não copiar ficheiros de System32. A prova de resolução da #518 não concede direitos sobre a imagem. |

Recomendação documental — adiar a redistribuição. Não há pacote final aprovado. Antes de alegar suficiência, cruzar a receita OpenMM com as ferramentas auxiliares, cabeçalhos e bibliotecas requeridos, verificar as fontes e avisos correspondentes e obter revisão aplicável. Nenhuma instalação, compilação ou execução de upstream, alteração de receita ou concessão de direitos.

### OpenMM Windows — correspondência de fontes e requisitos da receita

[Reserva #7](https://github.com/croquete1/BioLab-Workbench/issues/7#issuecomment-7930432453) sobre bd7a1ecb2a0fe976fe25597dcd511f30674bf865. Revisão técnica por agente — não independente. [Índice de bytes e SHA-256](data/f01-openmm-inputs.json). Windows e Python 3.14.4. Não executar o plano Windows 9d01bdf2 como se já selecionasse CLANG64.

#### Bloqueio de configuração reproduzido por leitura estática

O [CMake principal](https://github.com/openmm/openmm/blob/b399af4725573963b46d6c1083fdcf7a37615857/CMakeLists.txt#L469-L474) inclui CTest e emite SEND_ERROR quando os testes CPU estão ativos sem PME. O [subdiretório CPU](https://github.com/openmm/openmm/blob/b399af4725573963b46d6c1083fdcf7a37615857/platforms/cpu/CMakeLists.txt#L15-L19) ativa esses testes por defeito. A [ligação do teste ConstantPotentialForce](https://github.com/openmm/openmm/blob/b399af4725573963b46d6c1083fdcf7a37615857/platforms/cpu/tests/CMakeLists.txt#L20-L28) requer OpenMMPME na configuração partilhada. O plano atual desativa PME. Desligar BUILD_TESTING também impediria os testes de referência.

Proposta para revisão — fixar BUILD_TESTING, OPENMM_BUILD_CPU_TESTS e OPENMM_BUILD_PME_PLUGIN em ON, preservando referência, CPU e biblioteca partilhada. O comparador calcula só o diferencial documental contra o hash completo do plano existente. A alteração acrescentaria o plugin CPU PME e os seus testes ao âmbito. Rever antes de mudar planos, hashes ou autorizações. Não foram gerados comandos de execução.

Conferi dez ficheiros CMake e o cabeçalho PocketFFT contra os blobs da árvore do commit indicado. O [plugin](https://github.com/openmm/openmm/blob/b399af4725573963b46d6c1083fdcf7a37615857/plugins/cpupme/CMakeLists.txt#L67-L74) cita libraries/include/pocketfft. O [ficheiro efetivo](https://github.com/openmm/openmm/blob/b399af4725573963b46d6c1083fdcf7a37615857/libraries/pocketfft/include/pocketfft_hdronly.h) fica em libraries/pocketfft/include, com libraries/pocketfft nos subdiretórios globais. Confirmar a ordem efetiva de inclusão. Preservar os avisos do cabeçalho, condições, ressalvas e restrição de endosso, inclusive nos materiais que acompanhem binários. A presença do ficheiro não prova a sua utilização.

#### Ferramentas e fontes

O plano vigente seleciona clang-cl e lld-link. A alternativa candidata liga as funções C, C++, arquivo, ligação e recursos a clang, clang++, llvm-ar, ld.lld e windres. A sexta função, CMAKE_MT, tem llvm-mt.exe em llvm-tools, 34 304 bytes conferidos, fora do grafo de importações anterior. Verificar se é exigida no perfil MinGW e, se utilizada, conferir as importações antes de ampliar a prova isolada. Não transferir a prova das 22 referências para binários adicionais. CMake, CTest, Ninja e Python continuam externos aos 20 pacotes. A receita aponta para Python MSVC mesmo sem wrappers. Rever a procura PythonInterp, o suporte a -pthread e a seleção efetiva do linker. Não há demonstração de suficiência ou de ABI.

Voltei a conferir tamanho e SHA-256 dos 20 [binários empacotados](data/f01-clang64.json) antes de ler .BUILDINFO. Para cada nome e versão associei pkgbase ao [arquivo de fontes MSYS2](https://repo.msys2.org/mingw/sources/) e comparei pkgbuild_sha256sum com os bytes de PKGBUILD. Os 20 conferem, repartidos por 11 arquivos de 745 697 851 bytes no total. GnuPG do Git para Windows, chaveiro fixado na #515 em diretório temporário, recuperação de chaves desativada. As 11 assinaturas destacadas devolveram código zero e VALIDSIG 5F944B027F7FE2091985AA2EFA11531AA0AA7F57. Mantém-se a ressalva de confiança independente nas raízes.

Inclui libiconv 1.19.1-1 com receita e patches, e as bases LLVM, libc++, llvm-openmp, CRT, headers, winpthreads, libffi, libxml2, zlib e zstd. As três bases MinGW de versão 14.0.0.r777.g38da246f8-2 incluem repositórios Git. Conferir os objetos e revisões necessários, materiais internos, alterações, instruções e completude em ambiente desconectado antes de propor uma oferta de fontes. A correspondência da receita não prova reprodução do binário. Não redistribuir.

#### Repetição sem rede

Fornecer a `python -m scripts.f01_openmm_inputs` os conteúdos binários concatenados, sem separadores, pelos tamanhos do índice. Primeiro manifest_tool, depois os ficheiros openmm por chave ordenada, depois .BUILDINFO por chave de binaries, finalmente cada arquivo de sources por chave seguido imediatamente da sua assinatura .sig. Comparação real de 746 022 843 bytes. O modo exige suporte tar Zstandard. Confere hashes e associações sem repetir GnuPG nem validar a extração inicial. Não instala, não invoca CMake e não concede autorização.

### Cobertura interna das fontes após a #520

[Reserva #7](https://github.com/croquete1/BioLab-Workbench/issues/7#issuecomment-7930880904), [correção da receita](BUILDS.md) e [inventário de cobertura](data/f01-source-coverage.json). Revisão técnica por agente — não independente. No Windows, Python 3.14.4 e Git 2.56.1.windows.1, conferi os 11 arquivos contra os pins da #520 antes de ler os membros. A análise anterior da divergência de PME descreve o plano antigo.

As 39 entradas source dos ficheiros .SRCINFO estão presentes. Os 33 SHA-256 declarados conferem. As seis entradas SKIP são assinaturas destacadas internas. Foram fixadas por hash nesta leitura, sem autenticação criptográfica individual. Não confundir com as 11 assinaturas externas verificadas na #520. O comparador rejeita SKIP em materiais que não sejam assinaturas e não interpreta shell.

#### MinGW-w64

Para CRT, headers e winpthreads usei separadamente apenas o pack de objetos de cada arquivo num repositório bare temporário vazio sem modelos, rede, configuração global ou hooks do pacote. Git index-pack --strict reconstruiu os índices. O commit 38da246f8b5ba7bf4a8c7f01fca63febd2de53a1 resolveu nos três casos para a árvore 62edd24eac304543f4aca2379d82542b74aa72fd, com 6 981 entradas recursivas. Git archive em tar sem prefixo produziu, em cada caso, 141 035 520 bytes e SHA-256 d0ea6ec2d56a34e37f16274873926cea86c1159b1b910d33140f7b7bba2af661, igual ao declarado. Nenhum checkout ou execução dos conteúdos.

#### Material suplementar libxml2

A receita seleciona o script pelo ambiente. O arquivo 2.15.4-3 só inclui libxml2-UCRT64.install. No [commit MSYS2 correspondente](https://github.com/msys2/MINGW-packages/tree/b70f4095dc6950d66c86dff9e949691894d6987e/mingw-w64-libxml2) o PKGBUILD tem o mesmo SHA-256 do pacote. A cópia UCRT64 coincide com o membro do arquivo. O [original CLANG64](https://github.com/msys2/MINGW-packages/blob/b70f4095dc6950d66c86dff9e949691894d6987e/mingw-w64-libxml2/libxml2-CLANG64.install) tem 272 bytes e coincide integralmente com .INSTALL de libxml2 na #519. Os dois scripts diferem apenas no valor inicial de MINGW_INSTALL. Exigir o original CLANG64 como evidência adicional. Mantê-lo fora da montagem e não o executar.

#### Repetição

Usar `python -m scripts.f01_source_coverage` com Python 3.14 e suporte tar Zstandard. Em stdin binário concatenar os arquivos de sources do [índice](data/f01-openmm-inputs.json) por chave ordenada, sem assinaturas externas. Imediatamente após cada arquivo CRT, headers e winpthreads inserir o tar Git correspondente. Terminar com o original CLANG64 de libxml2. O comparador confere os bytes dos tar fornecidos. A regeneração dos tar a partir dos packs é uma verificação externa separada.

Entrada real de 1 168 804 683 bytes aceite. Um bit alterado no último byte e um sufixo adicional, em ensaios separados, deram código 1 sem resultado parcial. Esta prova cobre materiais declarados e o suplemento identificado. Não demonstra a completude de dependências de construção, a correspondência de todos os scripts condicionais, a reprodução dos binários ou o direito de redistribuição.

### Assinaturas internas e ambientes de construção CLANG64

[Reserva #7](https://github.com/croquete1/BioLab-Workbench/issues/7#issuecomment-7932656518) e [extensão](https://github.com/croquete1/BioLab-Workbench/issues/7#issuecomment-7932826704) sobre 5a461bcb1681a548880e15d130c045bf36f2df4b. Revisão técnica por agente — não independente. [Assinaturas, pacotes, versões e proveniência por ambiente](data/f01-source-trust.json).

#### Seis assinaturas internas

Windows, Python 3.14.4 e GnuPG 2.4.9. Conferi os 11 arquivos contra os pins da #520 e os pares internos contra a #521. Obtive as quatro chaves públicas no [servidor Ubuntu](https://keyserver.ubuntu.com/) por impressão completa, em chaveiro temporário sem recuperação automática. Para cada entrada exigi código zero de gpg --verify, VALIDSIG e impressão contida em validpgpkeys do .SRCINFO correspondente. Repetir com a assinatura destacada primeiro e o ficheiro assinado depois. Os hashes das respostas do servidor são observações locais. Não instalei confiança permanente.

| Material | Ocorrências | Impressão VALIDSIG | Algoritmo de resumo |
|---|---:|---|---|
| llvm-project 23.1.8 | 3 | D574BD5D1D0E98895E3BF90044F2485E45D59042 | SHA-256 |
| libiconv 1.19.1 | 1 | E0FFBD975397F77A32AB76ECB6301D9E1BBEAC08 | SHA-512 |
| zlib 1.4 | 1 | 5ED46A6721D365587791E2AA783FCD8E58BCAFBA | SHA-1 |
| zstd 1.6.0 | 1 | 4EF4AC63455FC9F4545D9B7DEF8FE99528B52FFD | SHA-512 |

Três receitas partilham o mesmo par LLVM. Quatro pares distintos. A alteração de um bit numa cópia de zlib produziu BADSIG e código 1. Manter a ressalva do algoritmo legado em zlib, os SHA-256 fixados e a exigência de confirmação independente das raízes. O resultado de GnuPG não prova a identidade civil do assinante.

#### Dependências de construção

Li .PKGINFO dos 20 pacotes CLANG64 fixados e os respetivos .BUILDINFO, em vez de converter os nomes UCRT64 de .SRCINFO. As 128 declarações diretas abrangem 26 nomes e 32 pacotes com versão e arquitetura. Os 32 estão assinados e disponíveis. O fornecedor de cc depende do ambiente e inclui cinco versões de clang. Não juntar as versões num ambiente único.

Nos 20 registos de construção há 393 identificadores instalados distintos. Obtive 390 arquivos, 1 630 966 716 bytes, com assinaturas destacadas verificadas antes de interpretar os metadados. Mesma chave MSYS2 fixada na #515, VALIDSIG 5F944B027F7FE2091985AA2EFA11531AA0AA7F57. Uma primeira leitura parcial de MLIR falhou. Repeti com o tamanho completo de 169 086 032 bytes e a assinatura conferiu. Os identificadores originais não fixam hashes dos pacotes instalados. Os hashes observados são de arquivos assinados com o mesmo identificador.

A pesquisa de dependências segue depend e provides no ambiente de cada produtor, com controlo de ciclos. Conferi 48 restrições distintas de igualdade ou mínimo numérico no subconjunto observado. Os 393 identificadores incluem ferramentas instaladas que podem não participar na compilação. Há três lacunas no [repositório MSYS2](https://repo.msys2.org/msys/x86_64/) e nos [espelhos consultados](https://www.msys2.org/docs/mirrors/).

- libpsl-0.23.3-1-x86_64 impede resolver a árvore de CRT, headers, libwinpthread e winpthreads.
- curl-8.24.0-1-x86_64 e libcurl-8.24.0-1-x86_64 pertencem ao ambiente zlib, fora do percurso observado a partir das dependências diretas.
- Os índices consultados oferecem revisão 2. Não substituir silenciosamente a revisão 1. Procurar os arquivos originais assinados ou propor nova base com novos pins e repetição independente.

O metapacote autotools 2026.08.04-1 declara tamanho instalado zero e não contém campo license em .PKGINFO. Não inferir direitos dos componentes agregados. Git MSYS declara GPL-2.0-only. Manter as ferramentas de construção fora da distribuição. Rever separadamente os componentes incorporados e os avisos finais.

#### llvm-mt e adoção

Conferi o membro da #520 e as duas DLL da #516 por SHA-256. Inspeção estática com dumpbin /imports e /exports, mesmo hash da #516 e Authenticode Valid para dumpbin e link. As 39 importações de sistema são subconjunto dos 447 pares da #518. Encontrei as 33 exportações requeridas de libLLVM-23.dll e as sete de libc++.dll. O campo imports_unverified do comparador histórico da #520 descreve os limites daquele comparador. A nova leitura não demonstra carga, ABI, encaminhamento de exportações ou necessidade efetiva de CMAKE_MT no perfil MinGW.

Recomendação — adiar a adoção em planos executáveis e a redistribuição. Conservar a alternativa documental CLANG64. Não houve instalação ou execução de qualquer pacote.

#### Repetição offline

Usar `python -m scripts.f01_source_trust` com Python 3.14 e suporte tar Zstandard. Em stdin binário concatenar, por ordem lexicográfica de chave em cada grupo do índice, os seis .SRCINFO de signatures, cada pacote de archives com a sua assinatura e, para cada chave de owners, .BUILDINFO seguido de .PKGINFO. Os nomes de archives recebem .pkg.tar.zst e a assinatura acrescenta .sig. Usar [CLANG64](https://repo.msys2.org/mingw/clang64/) para o prefixo mingw-w64-clang-x86_64- e MSYS x86_64 para os restantes.

Entrada real de 1 631 353 742 bytes conferida. O comparador valida os pins, a elegibilidade das chaves declaradas, os metadados e a resolução por ambiente. Não repete GnuPG, dumpbin ou a extração inicial dos registos dos produtores. Uma comparação bem-sucedida preserva a lista de arquivos indisponíveis e não autoriza execução.

### Recuperação das fontes e avaliação de uma base alternativa

[Extensão da reserva](https://github.com/croquete1/BioLab-Workbench/issues/7#issuecomment-7933157219). Revisão técnica por agente — não independente. [Pins suplementares](data/f01-source-recovery.json). Comparação estática no Windows com Python 3.14.4 e GnuPG 2.4.9.

#### Proveniência de zlib 1.4

Conferi duas transferências do tar.xz de 1 320 316 bytes, pelo [site zlib](https://zlib.net/) e pela [publicação v1.4](https://github.com/madler/zlib/releases/tag/v1.4). Os conteúdos coincidem integralmente. O SHA-256 4f11c512053d7bab8d9e9b89bde3575add3e4c50a383b42ef6cb837035fc5a7c coincide com o site, o digest do ativo GitHub e o valor da receita no arquivo MSYS2 assinado. A assinatura interna SHA-1 continua registada como legado. A comparação exige SHA-256 mesmo que aquela assinatura seja aceite por GnuPG. Os dois canais do projeto não constituem validação independente da identidade do autor.

#### O que foi recuperado da revisão 1

Consultei os [arquivos de fontes MSYS](https://repo.msys2.org/msys/sources/) e espelhos adicionais da [lista MSYS2](https://github.com/msys2/MSYS2-packages/blob/master/pacman-mirrors/mirrorlist.msys). Não encontrei os três binários históricos. Recuperei as receitas e os patches nos commits [curl e libcurl](https://github.com/msys2/MSYS2-packages/tree/e683efe5214a91899548f3f25d2e4c20e145cb5c/curl) e [libpsl](https://github.com/msys2/MSYS2-packages/tree/e7e5f23bfb47faff83b7d7551ef714f232010f47/libpsl).

Os arquivos upstream disponíveis na revisão 2 conferem com os resumos originais da revisão 1. Verifiquei SHA-256 do tar curl e do patch wcurl, SHA-512 do tar libpsl e dos dois patches dafsa. A assinatura destacada de curl devolveu VALIDSIG 27EDEAF22F3ABCEB50DB9A125CC908FDB71E12C2, SHA-512, chave indicada na receita e obtida pelo servidor Ubuntu em chaveiro temporário. A revisão 2 migra curl para CMake e libpsl para Meson. Não se pode inferir igualdade dos binários.

#### Cenário separado com revisão 2

Os três pacotes alternativos já constavam nos 390 arquivos fixados. Revalidei as assinaturas desses três binários e dos dois arquivos-fonte da revisão 2, com VALIDSIG 5F944B027F7FE2091985AA2EFA11531AA0AA7F57. Conferi os PKGBUILD contra os três .BUILDINFO, incluindo a associação de libcurl à receita curl. Verifiquei 187 arquivos distintos contra os hashes do inventário e reli .PKGINFO. Só neste cenário, aplicar libpsl 0.23.3-2 aos quatro ambientes MinGW afetados e curl e libcurl 8.24.0-2 ao ambiente zlib.

| Produtor | Pacotes alcançáveis, incluindo os substitutos | Dependências declaradas sem fornecedor |
|---|---:|---:|
| CRT | 95 | 0 |
| headers | 77 | 0 |
| libwinpthread | 95 | 0 |
| winpthreads | 95 | 0 |
| zlib | 83 | 0 |

As dependências diretas permanecem idênticas. O percurso de zlib inclui explicitamente curl e libcurl para avaliar também as ferramentas presentes fora das raízes originais. As contagens são por ambiente. Os 393 identificadores históricos, as três ausências e os planos vigentes ficam inalterados.

Os três pacotes declaram MIT. O aviso real de curl exige preservar os avisos de autoria e permissão e restringe o uso dos nomes para promoção. O pacote libcurl não contém uma cópia em share/licenses. Conservar a associação a usr/share/licenses/curl/COPYING (SHA-256 82f2f4427d6545ee5aaac4f0b80428da6cc8ba41c2cf5da3a03680ec327b9681). Preservar também autoria e permissão em usr/share/licenses/libpsl/COPYING (e7c9f0d8498d28a360a7e8293ea70fd7bd952955b636938322c13d60a03b5a45). Não incluir estas ferramentas no produto. A revisão documental não concede direitos.

#### Repetição e decisão

Usar `python -m scripts.f01_source_recovery` com Python 3.14 e suporte tar Zstandard. Em stdin binário concatenar os dois tar.xz de zlib, depois source_files por chave, os .PKGINFO por chave de metadata_bytes e os .BUILDINFO dos cinco produtores afetados por ordem lexicográfica. O sufixo .old identifica o PKGBUILD da revisão 1 e .newbuild identifica .BUILDINFO do binário da revisão 2. Os restantes nomes correspondem aos arquivos de fontes, assinaturas e patches. Comparação real de 12 880 724 bytes. Um bit alterado na segunda cópia e um sufixo adicional foram recusados separadamente. A CLI confere os pins sem repetir GnuPG ou recolher dados.

Recomendação — aceitar a revisão 2 apenas para avaliação documental de uma base nova. Adiar a adoção em planos executáveis e a redistribuição. A resolução dos nomes e versões não demonstra que o ambiente produz os mesmos resultados. Exigir revisão da base, novas medições isoladas e revisão dos avisos do produto antes de decidir.

#### Verificação de todos os pacotes da alternativa

[Extensão da reserva #7](https://github.com/croquete1/BioLab-Workbench/issues/7#issuecomment-7936100390) na base 5a461bcb1681a548880e15d130c045bf36f2df4b. A [pesquisa adicional no arquivo MSYS2](https://github.com/msys2/msys2-archive) encontrou índices históricos, sem os três binários da revisão 1. Mantém-se a distinção entre reprodução histórica e cenário proposto.

O percurso a partir das dependências diretas deixava de fora pacotes presentes nos ambientes. Repeti a resolução usando todos os pacotes como raízes. A primeira tentativa falhou nos cinco ambientes por rejeitar mintty 1~3.8.3-1 perante o requisito 1~2.2.1. O comparador aceita agora a parte numérica para o mesmo prefixo de época, rejeita épocas diferentes e verifica as declarações conflict contra os outros pacotes e fornecedores. Não implementa todas as regras de ordenação do pacman.

| Ambiente | Pacotes | Declarações de conflito verificadas | Caminhos de ficheiros |
|---|---:|---:|---:|
| CRT | 146 | 49 | 24 522 |
| headers | 128 | 41 | 17 889 |
| libwinpthread | 146 | 49 | 24 522 |
| winpthreads | 146 | 49 | 24 522 |
| zlib | 140 | 19 | 36 243 |

Nos cinco ambientes alternativos, zero dependências declaradas por resolver, conflitos ativos ou colisões observadas por casefold. Não somar como ficheiros únicos entre ambientes. Nos 187 arquivos distintos, 42 149 ficheiros regulares e 941 ligações físicas de conteúdo, com destino regular no próprio pacote. Excluí os controlos de empacotamento da contagem. Não houve montagem. A comparação não simula todas as regras de nomes Windows nem os efeitos de instalação.

O [inventário de avisos](data/f01-source-recovery.json) associa 119 caminhos regulares a 72 conteúdos distintos em 81 pacotes. A pesquisa considera share/licenses e nomes LICENSE, COPYING, COPYRIGHT ou NOTICE. Os outros 106 pacotes exigem triagem separada para localizar avisos partilhados ou incorporados antes de qualquer proposta de distribuição. Sete .INSTALL identificados em ca-certificates MSYS e CLANG64, dash, gnupg, libxml2 CLANG64, msys2-keyring e perl-convert-binhex. Não executar estes scripts nem presumir os seus efeitos.

Repetir com `python -m scripts.f01_source_recovery --archives`. Manter a entrada anterior e inserir os 187 arquivos .pkg.tar.zst, por chave ordenada de metadata_bytes, entre os .PKGINFO e os cinco .BUILDINFO. O modo exige os hashes dos arquivos e dos metadados internos. Recusa ligações simbólicas, destinos físicos ausentes, caminhos ambíguos, ficheiros sobrepostos e colisões com diretórios. Sem a opção, os campos de caminhos, avisos e scripts ficam nulos.

Windows, Python 3.14.4. Aceites 12 880 724 bytes no modo anterior e 360 421 394 bytes no modo completo. A ausência do primeiro pacote e a alteração de um bit no mesmo deram código 1 sem saída parcial. Estes resultados não aprovam a mudança de base, a execução ou a redistribuição.

### Direitos dos 106 pacotes sem avisos na pesquisa binária

[Reserva #7](https://github.com/croquete1/BioLab-Workbench/issues/7#issuecomment-7944205421) sobre f369b8d7856644a6c2d34f59f104ac7cfd9ab32f. [Aprovação do proprietário em regime F01 assistido](https://github.com/croquete1/BioLab-Workbench/pull/522#issuecomment-7944197908) limitada à avaliação documental de libpsl 0.23.3-2, curl e libcurl 8.24.0-2. Revisão técnica por agente — não independente. [Índice individual de licenças declaradas, ressalvas e textos nas fontes](data/f01-builder-rights.json).

A seleção é a diferença exata entre os 187 pacotes da alternativa e os 81 com avisos localizados pela #522. Comparei os arquivos binários e .PKGINFO com os hashes fixados. Conferi nome, versão, arquitetura e base com .BUILDINFO. Os 106 hashes pkgbuild_sha256sum coincidem com o PKGBUILD dos 99 arquivos-fonte correspondentes. A divisão de uma receita em vários binários não estabelece que todos incorporem os mesmos componentes.

| Resultado por binário | Total | Alcance |
|---|---:|---|
| Candidato a aviso na fonte | 94 | Localizado por nome ou suplemento. Rever a aplicação ao ficheiro efetivamente distribuído. |
| Referência incorporada | 8 | filesystem e sete módulos Perl. Examinar os textos por componente. |
| Tamanho instalado declarado zero | 2 | base e base-devel. As dependências mantêm as próprias condições. |
| Apenas declaração | 2 | msys2-keyring e pacman-mirrors. Adiar distribuição. |

#### Ressalvas por componente

- Os campos license são preservados sem converter rótulos antigos em versões específicas. Quinze pacotes têm rótulos sem prefixo SPDX e 14 múltiplas linhas. Os grupos sobrepõem-se. Não interpretar múltiplas linhas como escolha livre. Preservar LicenseRef-Heimdal e a exceção PCRE2. O LICENSE de db 6.2.32 menciona AGPL e libdb declara AGPL-3.0-or-later. Manter a ferramenta fora da proposta de distribuição.
- Em filesystem, avisos de dedicação ao domínio público em scripts coexistem com a declaração BSD-3-Clause. Em Clone, Encode-Locale, HTML-Tagset, HTTP-Negotiate, IO-Socket-SSL, MailTools e Net-SMTP-SSL há referências aos termos de Perl. Conferir Artistic e Copying na fonte de Perl. PublicSuffix.pm de IO-Socket-SSL contém ainda uma referência MPL 2.0 para a lista incorporada. Separar essa lista dos termos do módulo.
- Para pacman-mirrors 20261201-1, os ficheiros mirrorlist.mingw, mirrorlist.msys e PKGBUILD conferem com o [commit MSYS2](https://github.com/msys2/MSYS2-packages/tree/8de77de4a2cec4e84384f43355ebbabd2cc2ef3a/pacman-mirrors). O pacote declara GPL-3.0-or-later. O [texto na raiz](https://github.com/msys2/MSYS2-packages/blob/8de77de4a2cec4e84384f43355ebbabd2cc2ef3a/LICENSE) tem SHA-256 e08ac31ef517ea449b7f402ab7940c750127c1de0566458d8e80635be9fa4055 e condições BSD. Falta confirmar o âmbito aplicável às listas. Não selecionar automaticamente o texto mais permissivo.
- Para msys2-keyring 1~20261203-1, comparei msys2.gpg, msys2-trusted e msys2-revoked com o [commit publicado](https://github.com/msys2/MSYS2-keyring/tree/09dd3f6477316d883839ce86288ee7fcd8a0d24b). Os três conferem. O pacote declara GPL-3.0-or-later. Não localizei um texto próprio na fonte. A correspondência não estabelece confiança independente nas chaves.

Recomendação — manter os 106 pacotes como materiais de construção excluídos da distribuição proposta. Conferir a lista final, ficheiros copiados, objetos incorporados e bibliotecas ligadas antes de rever esta delimitação. Para distribuir qualquer deles, resolver os termos aplicáveis e reunir avisos, fontes correspondentes e instruções exigíveis. Não há parecer jurídico, decisão de redistribuição, instalação ou execução de upstreams.

#### Prova reproduzível

Windows, Python 3.14.4. Obtive os arquivos de [MSYS](https://repo.msys2.org/msys/sources/) e [MinGW](https://repo.msys2.org/mingw/sources/). GnuPG em chaveiro temporário fixado na #515, sem recuperação automática, devolveu sucesso e VALIDSIG 5F944B027F7FE2091985AA2EFA11531AA0AA7F57 para as 99 assinaturas externas antes da leitura dos membros. Mantém-se a ressalva sobre as raízes.

O [comparador](../../scripts/f01_builder_rights.py) lê os conteúdos sem os instalar. Nos arquivos internos gzip, XZ e bzip2 pesquisa nomes até três componentes, e módulos Perl até sete. Regista candidatos por nome, indícios textuais e atribuições separadamente. AUTHORS isolado não conta como licença. O inventário inclui 149 candidatos por nome, 324 referências textuais e 52 atribuições. A pesquisa é limitada e não demonstra exaustividade. Três suplementos foram conferidos separadamente. Nos dois pacotes pacman, reconstruí o índice do pack com git index-pack --strict em repositórios bare temporários sem configuração do pacote e li COPYING no commit e3dc296ba35d5039775c6e53decc7296b3bce396. Para wget, li wget-1.25.0/COPYING do tar.lz com bsdtar 3.8.9 para stdout.

Para repetir, fornecer a `python -m scripts.f01_builder_rights` por stdin os 106 pacotes binários ordenados por chave de packages, depois os 99 arquivos por chave de sources, cada um seguido da sua assinatura .sig e, se existir supplement, dos bytes de COPYING. Sem separadores. O modo exige suporte tar Zstandard. Confere hashes e associações sem repetir GnuPG nem a recolha dos suplementos. Aceitou 466 430 409 bytes e rejeitou truncamento e alteração de um bit no primeiro pacote, ambos com código 1 sem saída parcial.

## Dependências nativas dos candidatos CPython 3.15 x64

F01.1, [reserva](https://github.com/croquete1/BioLab-Workbench/issues/7#issuecomment-7911819174). Revisão documental por agente, não independente.

### Método e interpretação

Conferir os SHA-256 no [dossier](DISTRIBUTIONS.md) para os quatro pacotes OpenMM do canal conda-forge e as duas wheels RDKit do PyPI. Ler em memória os membros regulares do tar pkg-*.tar.zst ou do ZIP. Identificar ELF64 little-endian e PE32+ pela assinatura. Percorrer DT_NEEDED em SHT_DYNAMIC e os diretórios PE Import e Delay Import. Comparar por nome de ficheiro, em minúsculas no Windows. Não houve colisões de nomes nativos.

Cada linha externa conta objetos distintos que referenciam o nome. As referências totais incluem as internas. O SHA-256 do grafo usa linhas UTF-8 ordenadas lexicograficamente, uma por referência, com origem, tipo (I imediato ou D diferido) e destino separados por tabulação, terminadas por LF. Uma biblioteca externa pode ser fornecida pelo SO. A presença do nome no pacote não prova resolução pelo loader, compatibilidade ABI ou direitos. A análise não observa cargas dinâmicas, bibliotecas estáticas nem dependências dos fornecedores externos.

### Diferenças relevantes

No Windows, a variante CUDA 12.9 referencia nvcuda.dll diretamente e a variante 13.4 não apresenta essa entrada. Isso não dispensa o driver. Em Linux as duas variantes incluem referências HIP, OpenCL e CUDA. A tabela abrange todos os plugins do arquivo e não determina quais seriam carregados por um processo específico. Não instalar runtimes com base nesta lista.

### openmm-8.6.1-py315ha2fd1d8_1.conda

24 objetos, 185 referências, 14 nomes externos.

SHA-256 do grafo feff7ad7663d1cb69181eea9f48b403a38575576b550d9c6c301793d71906905.

| Nome externo | Objetos |
|---|---:|
| ld-linux-x86-64.so.2 | 8 |
| libOpenCL.so.1 | 4 |
| libamdhip64.so.6 | 1 |
| libc.so.6 | 24 |
| libcuda.so.1 | 1 |
| libcufft.so.12 | 1 |
| libdl.so.2 | 24 |
| libgcc_s.so.1 | 23 |
| libhiprtc.so.6 | 1 |
| libm.so.6 | 22 |
| libnvrtc.so.13 | 1 |
| libpthread.so.0 | 10 |
| librt.so.1 | 1 |
| libstdc++.so.6 | 23 |

### openmm-8.6.1-py315h904a111_1.conda

24 objetos, 185 referências, 14 nomes externos.

SHA-256 do grafo f03ae5cad520d80bbbd1e841abfa768850dbbbcbeaf40fd9e0779cc4929bb1c8.

| Nome externo | Objetos |
|---|---:|
| ld-linux-x86-64.so.2 | 8 |
| libOpenCL.so.1 | 4 |
| libamdhip64.so.6 | 1 |
| libc.so.6 | 24 |
| libcuda.so.1 | 1 |
| libcufft.so.11 | 1 |
| libdl.so.2 | 24 |
| libgcc_s.so.1 | 23 |
| libhiprtc.so.6 | 1 |
| libm.so.6 | 22 |
| libnvrtc.so.12 | 1 |
| libpthread.so.0 | 10 |
| librt.so.1 | 1 |
| libstdc++.so.6 | 23 |

### openmm-8.6.1-py315hcb6335c_1.conda

20 objetos, 211 referências, 19 nomes externos. Sem imports diferidos.

SHA-256 do grafo 19cbe2a80e899dd0649df0174ec40040d4e7a1add305634b88be987f08d6953a.

| Nome externo | Objetos |
|---|---:|
| advapi32.dll | 1 |
| api-ms-win-crt-convert-l1-1-0.dll | 1 |
| api-ms-win-crt-environment-l1-1-0.dll | 5 |
| api-ms-win-crt-filesystem-l1-1-0.dll | 1 |
| api-ms-win-crt-heap-l1-1-0.dll | 19 |
| api-ms-win-crt-locale-l1-1-0.dll | 1 |
| api-ms-win-crt-math-l1-1-0.dll | 19 |
| api-ms-win-crt-runtime-l1-1-0.dll | 20 |
| api-ms-win-crt-stdio-l1-1-0.dll | 6 |
| api-ms-win-crt-string-l1-1-0.dll | 18 |
| api-ms-win-crt-utility-l1-1-0.dll | 1 |
| cufft64_12.dll | 1 |
| kernel32.dll | 20 |
| msvcp140.dll | 19 |
| nvrtc64_130_0.dll | 1 |
| opencl.dll | 1 |
| python315.dll | 3 |
| vcruntime140.dll | 20 |
| vcruntime140_1.dll | 19 |

### openmm-8.6.1-py315hcadeba4_1.conda

20 objetos, 212 referências, 20 nomes externos. Sem imports diferidos.

SHA-256 do grafo a823696014c5e15d3504298fb32aace2b2d1aae6a3e114888871d5040cb645f9.

| Nome externo | Objetos |
|---|---:|
| advapi32.dll | 1 |
| api-ms-win-crt-convert-l1-1-0.dll | 1 |
| api-ms-win-crt-environment-l1-1-0.dll | 5 |
| api-ms-win-crt-filesystem-l1-1-0.dll | 1 |
| api-ms-win-crt-heap-l1-1-0.dll | 19 |
| api-ms-win-crt-locale-l1-1-0.dll | 1 |
| api-ms-win-crt-math-l1-1-0.dll | 19 |
| api-ms-win-crt-runtime-l1-1-0.dll | 20 |
| api-ms-win-crt-stdio-l1-1-0.dll | 6 |
| api-ms-win-crt-string-l1-1-0.dll | 18 |
| api-ms-win-crt-utility-l1-1-0.dll | 1 |
| cufft64_11.dll | 1 |
| kernel32.dll | 20 |
| msvcp140.dll | 19 |
| nvcuda.dll | 1 |
| nvrtc64_120_0.dll | 1 |
| opencl.dll | 1 |
| python315.dll | 3 |
| vcruntime140.dll | 20 |
| vcruntime140_1.dll | 19 |

### rdkit-2026.9.3-cp315-cp315-manylinux_2_28_x86_64.whl

149 objetos, 3969 referências, 9 nomes externos.

SHA-256 do grafo e105852ebc1427ec35418573602effb34609a70c93424a40833af66e106d1c29.

| Nome externo | Objetos |
|---|---:|
| ld-linux-x86-64.so.2 | 19 |
| libc.so.6 | 149 |
| libdl.so.2 | 133 |
| libgcc_s.so.1 | 145 |
| libm.so.6 | 145 |
| libpthread.so.0 | 149 |
| librt.so.1 | 149 |
| libstdc++.so.6 | 145 |
| libutil.so.1 | 2 |

### rdkit-2026.9.3-cp315-cp315-win_amd64.whl

156 objetos, 2017 referências, 20 nomes externos. Sem imports diferidos.

SHA-256 do grafo 40d906d60025b0222d389713c998b82f502e820527aed4326758739520cbefe0.

| Nome externo | Objetos |
|---|---:|
| api-ms-win-crt-convert-l1-1-0.dll | 22 |
| api-ms-win-crt-environment-l1-1-0.dll | 15 |
| api-ms-win-crt-filesystem-l1-1-0.dll | 31 |
| api-ms-win-crt-heap-l1-1-0.dll | 155 |
| api-ms-win-crt-locale-l1-1-0.dll | 33 |
| api-ms-win-crt-math-l1-1-0.dll | 63 |
| api-ms-win-crt-multibyte-l1-1-0.dll | 1 |
| api-ms-win-crt-runtime-l1-1-0.dll | 156 |
| api-ms-win-crt-stdio-l1-1-0.dll | 49 |
| api-ms-win-crt-string-l1-1-0.dll | 124 |
| api-ms-win-crt-time-l1-1-0.dll | 11 |
| api-ms-win-crt-utility-l1-1-0.dll | 12 |
| gdi32.dll | 1 |
| kernel32.dll | 156 |
| msimg32.dll | 1 |
| ole32.dll | 2 |
| python315.dll | 66 |
| user32.dll | 2 |
| vcruntime140.dll | 156 |
| vcruntime140_1.dll | 142 |
