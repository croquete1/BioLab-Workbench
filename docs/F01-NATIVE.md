# Dependências nativas dos candidatos CPython 3.15 x64

F01.1, [reserva](https://github.com/croquete1/BioLab-Workbench/issues/7#issuecomment-7911819174). Revisão documental por agente, não independente.

## Método e interpretação

Conferir os SHA-256 no [dossier](F01-DISTRIBUTIONS.md) para os quatro pacotes OpenMM do canal conda-forge e as duas wheels RDKit do PyPI. Ler em memória os membros regulares do tar pkg-*.tar.zst ou do ZIP. Identificar ELF64 little-endian e PE32+ pela assinatura. Percorrer DT_NEEDED em SHT_DYNAMIC e os diretórios PE Import e Delay Import. Comparar por nome de ficheiro, em minúsculas no Windows. Não houve colisões de nomes nativos.

Cada linha externa conta objetos distintos que referenciam o nome. As referências totais incluem as internas. O SHA-256 do grafo usa linhas UTF-8 ordenadas lexicograficamente, uma por referência, com origem, tipo (I imediato ou D diferido) e destino separados por tabulação, terminadas por LF. Uma biblioteca externa pode ser fornecida pelo SO. A presença do nome no pacote não prova resolução pelo loader, compatibilidade ABI ou direitos. A análise não observa cargas dinâmicas, bibliotecas estáticas nem dependências dos fornecedores externos.

## Diferenças relevantes

No Windows, a variante CUDA 12.9 referencia nvcuda.dll diretamente e a variante 13.4 não apresenta essa entrada. Isso não dispensa o driver. Em Linux as duas variantes incluem referências HIP, OpenCL e CUDA. A tabela abrange todos os plugins do arquivo e não determina quais seriam carregados por um processo específico. Não instalar runtimes com base nesta lista.

## openmm-8.6.1-py315ha2fd1d8_1.conda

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

## openmm-8.6.1-py315h904a111_1.conda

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

## openmm-8.6.1-py315hcb6335c_1.conda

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

## openmm-8.6.1-py315hcadeba4_1.conda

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

## rdkit-2026.9.3-cp315-cp315-manylinux_2_28_x86_64.whl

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

## rdkit-2026.9.3-cp315-cp315-win_amd64.whl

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
