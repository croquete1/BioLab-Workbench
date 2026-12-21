# F01.1 — seleção estática de LLVM 23.1.7

[Reserva #7](https://github.com/croquete1/BioLab-Workbench/issues/7#issuecomment-7920165625) sobre 8b04d83326c20e24353a7c150a86303a3c7c6f2c. Revisão técnica por agente — não independente.

Comparei no Windows os dois arquivos da [versão oficial](https://github.com/llvm/llvm-project/releases/tag/llvmorg-23.1.7) com os hashes dos [planos](F01-BUILDS.md) antes de interpretar o tar. O [índice](f01-llvm.json) fixa os membros escolhidos, cabeçalhos, builtins, ferramentas e ligações declaradas. Repetir com Python 3.14 ou superior e suporte Zstandard, fornecendo o arquivo comprimido em stdin binário a `python -m scripts.f01_llvm linux-x64` ou `python -m scripts.f01_llvm windows-x64`. O verificador utiliza um temporário exclusivo até 1 201 033 408 bytes e janela Zstandard até 1 GiB. Não instala nem executa membros.

| Sistema | Soma dos tamanhos no tar | Fontes regulares verificadas | Destinos propostos | Bytes nos destinos |
|---|---:|---:|---:|---:|
| Linux | 12 407 745 589 | 331 | 333 | 910 711 763 |
| Windows | 4 278 625 279 | 328 | 328 | 228 539 328 |

A expansão integral Linux excederia os 10 GiB temporários. Manter a quota. Para uma futura montagem revista, copiar apenas os conteúdos regulares fixados em destinos exclusivos. Em Linux conferir clang++ → clang → clang-23, ld.lld → lld e llvm-ranlib → llvm-ar como metadados. Nunca seguir ligações do tar. A proposta duplica bytes de clang-23 e llvm-ar para preservar os nomes de invocação. Medir o pico agregado antes de admitir qualquer compilação.

Os [quatro planos nativos](F01-TOOLCHAIN.md) passam a exigir respetivamente 664 e 660 membros para RDKit, 635 e 631 para OpenMM, por ordem Linux e Windows. A cache declarada não prova que o driver escolheu o linker indicado. Exigir observação isolada das ferramentas, bibliotecas e caminhos reais e prova da suficiência da seleção.

A amostra local sdk_observation cobre 14 ficheiros do Windows SDK 10.0.26100.0 e MSVC 14.44.35207. Authenticode indicou Valid e Microsoft para rc.exe, mt.exe, link.exe e lib.exe. Não incluir a amostra na montagem. Faltam proveniência dos pacotes, direitos, fecho das dependências e compatibilidade. Falta também um sysroot Linux verificado. Manter os requisitos de licenças, avisos, isolamento, repetição, atestação e revisão qualificada. Sem autorização de execução.
