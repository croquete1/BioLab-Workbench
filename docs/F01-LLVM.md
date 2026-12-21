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

## Conferência do catálogo Windows após a #506

[Reserva](https://github.com/croquete1/BioLab-Workbench/issues/7#issuecomment-7920750920) em f0e0d15014f159570f7c7ce8ee21ebe8a3ff80c7. Revisão técnica por agente — não independente. No Windows, o catálogo local do Visual Studio 17.14.37710.0 tem 17 954 732 bytes e SHA-256 f0a50ea157222c29abd5ea6ff01bfc3c33b04e011c5e45ee2ca38ef0778e5643. O nome da pasta MSVC 14.44.35207 não identifica as versões dos pacotes.

| Grupo observado | Versão de catálogo | Ficheiros | Bytes no catálogo |
|---|---|---:|---:|
| CRT.Headers.base | 14.44.35220 | 1 | 2 128 977 |
| CRT.x64.Desktop.base | 14.44.35226 | 1 | 51 521 199 |
| Tools.HostX64.TargetX64.base | 14.44.35229 | 1 | 26 662 704 |
| Win11SDK_10.0.26100 | 10.0.26100.15 | 229 | 529 683 969 |

Usar `python -m scripts.f01_platform` com um dos modos seguintes e stdin binário. O [verificador](../scripts/f01_platform.py) trata nomes apenas como identificadores. Não abre os caminhos indicados.

- `catalog` recebe o catálogo original sem prefixo. Verifiquei os quatro registos e obtive 232 entradas com 609 996 849 bytes declarados. Os tamanhos devolvidos pelo verificador são os dos conteúdos confirmados por hash. O índice resultante associa cada identificador ao tamanho e SHA-256.
- `sample` recebe os 14 membros de sdk_observation. Comparei 18 539 651 bytes com o índice da #506. Este modo não revalida certificados.
- `packages` recebe o catálogo como primeiro bloco, seguido dos 232 membros. A cache local estava incompleta. Comparei os 232 conteúdos do domínio download.visualstudio.microsoft.com em fluxo HTTPS sem redirecionamentos nem instalação. Todos os SHA-256 coincidiram. Os três VSIX mediram 2 116 223, 50 776 097 e 26 607 271 bytes, pela ordem da tabela. Fixei estes tamanhos pelos respetivos SHA-256. Os 229 tamanhos do SDK coincidiram com o catálogo. Total observado de 609 183 560 bytes. A rejeição por tamanho e digest permanece obrigatória. Não instalar com base neste índice.

Nos dois últimos modos usar blocos com tamanho em oito bytes sem sinal big-endian antes de cada conteúdo. Enviar por ordem lexicográfica de identificador um bloco com o nome UTF-8 e outro com os bytes. Não anexar sufixos. A referência local permite detetar divergências. Falta autenticar o catálogo e os pacotes junto do fornecedor, comprovar a correspondência aos ficheiros instalados, direitos e dependências transitivas. A amostra permanece excluída dos planos.

## Materiais candidatos do sysroot Linux amd64

[Extensão da reserva](https://github.com/croquete1/BioLab-Workbench/issues/7#issuecomment-7921104187). Em Windows, validei com GnuPG 2.4.9 num chaveiro temporário as assinaturas InRelease de [noble](https://archive.ubuntu.com/ubuntu/dists/noble/InRelease), [noble-updates](https://archive.ubuntu.com/ubuntu/dists/noble-updates/InRelease) e [noble-security](https://archive.ubuntu.com/ubuntu/dists/noble-security/InRelease). Exigi sucesso do processo e VALIDSIG com a impressão digital F6ECB3762474EDA9D21B7022871920D1991BC93C da [chave Ubuntu](https://keyserver.ubuntu.com/pks/lookup?op=get&search=0xF6ECB3762474EDA9D21B7022871920D1991BC93C). Confirmar a confiança na chave por canal independente antes de admitir a distribuição.

O [inventário](f01-sysroot.json) fixa por série o SHA-256 e tamanho de InRelease e de main/binary-amd64/Packages.xz, nesta ordem. Publicações de 25 de abril de 2024 e 21 de dezembro de 2026 às 15h37 e 15h19 UTC, respetivamente. Conferi o tamanho e SHA-256 do índice antes da descompressão e de cada pacote antes de ler o conteúdo. Para as três raízes libc6-dev, libstdc++-13-dev e zlib1g-dev, parti de noble, apliquei updates e conferi security. Sem divergência entre updates e security nos pacotes escolhidos. Segui a primeira alternativa de Depends e Pre-Depends. Obtive 24 pacotes com 24 622 378 bytes. Onze avisos copyright regulares têm hash registado. Outros 13 diretórios de documentação remetem para gcc-13-base ou gcc-14-base. Li os nomes das ligações sem as seguir.

Repeti a comparação de 30 entradas com 29 403 508 bytes. Usar `python -m scripts.f01_sysroot reference` para obter os nomes, tamanhos e SHA-256 e `python -m scripts.f01_sysroot compare` com os pares de blocos nome e conteúdo do protocolo Windows, sem catálogo inicial. O [comparador](../scripts/f01_sysroot.py) recusa alterações ao índice, referências em falta, arquiteturas estranhas, versões de igualdade divergentes e pacotes extra. A verificação GnuPG é externa. Os índices remotos são mutáveis. Uma alteração exige nova revisão, sem atualizar automaticamente os hashes.

A seleção ainda não é um sysroot montado. Falta resolver intervalos de versões, pacotes essenciais, licenças e avisos aplicáveis, compatibilidade ABI e resolução real de bibliotecas por configuração. Não executar scripts de instalação nem incorporar estes pacotes nos planos sem revisão. Nenhuma instalação, montagem ou execução de upstream.
