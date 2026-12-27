# F01.1 — alternativas de distribuição e prova de origem

## R2 — PDBe Molstar com proveniência npm

Revisão técnica por agente — não independente. [Reserva](https://github.com/croquete1/BioLab-Workbench/issues/7#issuecomment-7974819619), base 5aa674e75da94ae55a0ff768dd03d690801aee8d. Sem instalação ou execução de candidatos, dados ou pesos.

1. Aceitar para avaliação documental a proveniência de [pdbe-molstar 3.14.0](https://registry.npmjs.org/pdbe-molstar/3.14.0), SHA-256 e8119b01b308f64d34c19ee3cfafb45e92c9e04f0214556fe533ca5d55a2ae0a. A [receita](https://github.com/molstar/pdbe-molstar/blob/d5751f0873b9eba3992836e666c04821f36afb7f/.github/workflows/node.yml) usa npm ci e transfere build e lib entre jobs. O [lock](https://github.com/molstar/pdbe-molstar/blob/d5751f0873b9eba3992836e666c04821f36afb7f/package-lock.json) fixa Mol* 5.13.1 (MIT) com integridade coincidente com o registo. É uma variante diferente de Mol* 5.14.0. O workflow usa referências móveis de ações e Node 24 sem patch fixado. A assinatura de publicação não atesta individualmente os inputs.
2. Excluir do lote atual os dois bundles publicados de cada versão PDBe indicada abaixo. O perfil viewer da [receita](../../scripts/f01_build_plan.py) exclui h264-mp4-encoder. Reavaliar apenas uma entrega separada sem esse módulo, com manifesto do bundler, avisos e prova de funcionamento offline. Remover bytes do pacote invalidaria a identidade conferida.

### Provas e limites

No [run 48318931681, tentativa 1](https://github.com/molstar/pdbe-molstar/actions/runs/48318931681/attempts/1), commit d5751f0873b9eba3992836e666c04821f36afb7f, comparar [build](https://github.com/molstar/pdbe-molstar/actions/runs/48318931681/artifacts/16292747230) e [lib](https://github.com/molstar/pdbe-molstar/actions/runs/48318931681/artifacts/16294096274) com o [tarball](https://registry.npmjs.org/pdbe-molstar/-/pdbe-molstar-3.14.0.tgz). Coincidem os cinco ficheiros de build e os 125 de lib por caminho e conteúdo. package.json e [LICENSE](https://github.com/molstar/pdbe-molstar/blob/d5751f0873b9eba3992836e666c04821f36afb7f/LICENSE) coincidem com o commit. README.md fica fora destas comparações.

Os dois [envelopes](https://registry.npmjs.org/-/npm/v1/attestations/pdbe-molstar@3.14.0) têm o sujeito único pkg:npm/pdbe-molstar@3.14.0 e SHA-512 recalculado. Node 24.22.3 e sigstore 4.1.1, createVerifier e verify. Publicação npm validada com keySelector limitado à [chave npm](https://registry.npmjs.org/-/npm/v1/keys) SHA256:DhQ8wR5APBvFHLF/+Tc+AYvPOdTpcIDqOhxsBHRwC7U em PEM, índice 4310375017. SLSA v1 validada com emissor https://token.actions.githubusercontent.com e identidade https://github.com/molstar/pdbe-molstar/.github/workflows/node.yml@refs/tags/v3.14.0, índice 4310364186. Alterar o payload para e30= invalidou ambos. Para repetir a comparação local usar `python -m scripts.f01_pdbe pacote.tgz envelopes.json package-lock.json node.yml build.zip lib.zip`. O verificador confere as identidades dos envelopes já revistos. Uma nova verificação de assinatura é separada. Os ZIP do CI podem expirar.

O pacote PDBe declara Apache-2.0. Preservar os avisos do plugin e do componente, incluindo buffer, safe-buffer, Immutable e React (MIT), ieee754 e Lit (BSD-3-Clause). O lock e dois ficheiros de avisos não provam cobertura integral. Em lib/spec.js, customData exige URL e formato e pdbeUrl aponta para o EBI. lib/viewer.js usa download. Exigir entrada local controlada e prova de ausência de pedidos externos, sem presumir que os URLs sejam contactados. Não foram carregadas estruturas.

Nos oito ficheiros build/pdbe-molstar-{component,plugin}.js, a descodificação da sequência data:application/octet-stream;base64 produziu os mesmos 707 751 bytes do módulo em embuild/dist/h264-mp4-encoder.web.js do [pacote 1.0.12](https://registry.npmjs.org/h264-mp4-encoder/-/h264-mp4-encoder-1.0.12.tgz) referido no lock (SRI conferido, licença declarada MIT). SHA-256 do módulo 32b6c253da5768b97ef3e4a6b22310c73698179e9033b97fe245a0d6e4210e37. Apenas 3.14.0 teve validação criptográfica dos envelopes.

| Versão | SHA-256 do tarball npm |
|---|---|
| 3.11.0 | abb1e537e344660214ef39697397fc28903774a8ef8685733c7ede39e8022abb |
| 3.12.0 | 603402910c61be8ca065fa731fa29b0a43e0a1617e4224338565f77b57216b31 |
| 3.13.0 | 319a0b6757f96fef518fffcd5da0fdf4c214b7e77d7680c9568104ee8f83c0d5 |
| 3.14.0 | e8119b01b308f64d34c19ee3cfafb45e92c9e04f0214556fe533ca5d55a2ae0a |

Pesquisa complementar R1 em 2026-12-23. Entre os 62 projetos cujo nome contém rdkit no [índice PyPI](https://pypi.org/simple/), 2 233 ficheiros consultados, nenhum não retirado com cp315 e win_amd64 ou manylinux x86_64 no nome e campo provenance preenchido. O filtro não cobre outros nomes, ABI estável ou provas externas. Manter a decisão da #563.

## MinimalLib — identidade dos registos e revisão da inicialização

Revisão técnica por agente — não independente. [Reserva](https://github.com/croquete1/BioLab-Workbench/issues/7#issuecomment-7972839020), base 10a28052bf15dedc3f42ba9fd08e30f50dd13f44. Manter as versões, hashes, avisos e restrições da revisão abaixo. Nenhum dado ou peso adicionado.

1. Aceitar para inventário a identidade funcional registada no pacote @rdkit/rdkit 2026.9.3. Com os materiais da secção de composição, correr `python -m scripts.f01_wasm_bindings pacote.tgz job.log`. O analisador lê o corpo 3807, verifica a sequência das instruções, segue os ponteiros de nome na memória inicial e cruza as posições com a tabela inicial. Distingue a função invocadora do destino, incluindo os pares com ajuste zero. Cruza também dez exportações com o carregador fixado. O resultado contém 392 registos para 267 índices distintos (145 métodos, 33 funções livres, cinco construtores, 183 invocadores, oito consultas de tipo, oito destrutores e dez exportações). Destes índices, 266 pertencem aos 6 662 sem constantes de caminho, incluindo 74 dos 3 305 sem ligação direta a pistas. Restam 6 396 sem estas duas formas de identificação. Um nome público identifica o papel declarado no registo. A origem integral dos objetos e a autoria continuam pendentes.
2. Avaliar o carregamento sintético de bytes fixos. A sonda verifica uma cópia privada de 694 bytes por SHA-256 antes de compilar e recusa ausência, truncagem e alteração de um byte. Windows local com Node 24.22.3 e Docker local com Node 24.22.1 na [base Ubuntu e procedimento anteriores](https://github.com/croquete1/BioLab-Workbench/issues/7#issuecomment-7972307327), executável conferido, 49 imports, 0,438 s até saída zero, sem OOM. Confirmada remoção do contentor e da imagem temporária. Verificar separadamente no CI a versão 22.24.0 dentro do AppContainer. Não usar estes tempos como referência científica.

| Entrada fixada | Índice | Invocador | Imports por chamadas diretas a partir do destino | Corpos com chamadas indiretas nesse percurso |
|---|---:|---:|---|---:|
| Inicialização | 7343 | — | C D E G H K L N O T U V W a f g k l o s x y | 37 |
| get_mol(input) | 7094 | 1724 | C G H K L | 351 |
| Mol.get_num_atoms() | 3978 | 786 | nenhum | 1 |
| Mol.get_inchi() | 6114 | 1678 | C G H K L S | 202 |

O relatório guarda um caminho mínimo por import para as sete raízes, incluindo os invocadores. A inicialização alcança N e O (ambiente). Rever o ambiente mínimo e o tempo/fuso horário antes do ensaio real. A pesquisa exclui chamadas indiretas e não demonstra acesso efetivo ou ausência de operações de ficheiros. Adiar o carregador publicado e a redistribuição. Manter a alternativa de nova construção atestada para atribuição por objeto, a revisão independente e a autorização por sistema.

## MinimalLib — triagem das 6 662 funções e Node em isolamento

Revisão técnica por agente — não independente. [Reserva](https://github.com/croquete1/BioLab-Workbench/issues/7#issuecomment-7971514087), base 211074e80b06395f3e779dda9b1186d251971c27. Mantêm-se o pacote, o log, as licenças e os avisos da análise abaixo. Sem redistribuição, instalação de candidatos ou dados adicionais.

1. Avaliar para triagem o relatório de `python -m scripts.f01_wasm_neighbours pacote.tgz job.log`. Entre os 6 662 corpos sem constantes de caminho, nenhum tem cópia byte a byte com o mesmo índice de tipo. Usando apenas as 633 funções com pistas originais, 769 têm pistas só em chamadores, 520 só em destinos, uma num único vizinho recíproco e 194 têm pistas mistas ou incompletas nos dois sentidos. Quatro (1256, 2067, 2068, 2085) convergem num caminho e 14 num alvo de compilação comum a caminhos diferentes. Priorizar a comparação dessas 18 com objetos de uma construção autorizada. Uma biblioteca utilitária pode servir vários alvos. Não imputar direitos, autoria ou exclusões pela proximidade.
2. Avaliar a compatibilidade sintética do Node x64 nos dois ambientes. O ensaio Docker local usou a imagem já instalada node:24.22.1-bookworm-slim, digest sha256:be8204d4bd327363357f532187b752ff62759c31bedf98e9e18fc08c9cbd605c. Para repetir, conservar as opções de linux_create_command anteriores à imagem, acrescentar --pull=never e --entrypoint /usr/local/bin/node, usar a imagem por digest com --permission --disable-wasm-trap-handler -e e apenas a constante PROBE de [f01_wasm_host](../../scripts/f01_wasm_host.py). Conferir identidade, ausência de volumes e validate_linux_inspect antes do arranque. Limitar a 20 s e remover pelo ID integral confirmado. Resultado local em 0,398 s de arranque até saída, 49 assinaturas na ordem esperada, código zero, sem OOM, remoção confirmada. Um CPU, 512 MiB, 32 tarefas, raiz só de leitura e rede none. A imagem Debian difere do Ubuntu fixado para a prova geral. Não promover esta imagem a ambiente do candidato.

Dos 5 160 corpos sem pista imediata, 507 têm caminhos orientados de e para funções com pistas, 589 apenas a partir delas, 759 apenas em direção a elas e 3 305 nenhum dos dois. A pesquisa em largura termina em ciclos. Em separado, a tabela inicial contém 4 272 posições preenchidas e 3 362 índices distintos. Dos 3 305 corpos, 843 estão fora da tabela, seis têm tipos sem chamada indireta observada e 2 450 são ambíguos. Os índices 4371, 5064, 5065, 6506, 6522 e 7112 são os únicos destinos iniciais dos seus respetivos tipos usados. A tabela pode mudar. Não inferir uma chamada efetiva ou a origem do código.

No Windows, o AppContainer negou [CreatePipe](https://github.com/croquete1/BioLab-Workbench/actions/runs/51196954683) e [execução direta do anfitrião](https://github.com/croquete1/BioLab-Workbench/actions/runs/51198324947). A sonda usa um ficheiro exclusivo no VHDX e lê no máximo 2 049 bytes para rejeitar saídas acima de 2 048. Exige o executável já instalado [Node v22.24.0 win-x64](https://nodejs.org/dist/v22.24.0/SHASUMS256.txt) com SHA-256 f691be7921d1e32d13307f3ed4ef16958d2ea36b69586c5a51043cbd220ca825. Apenas a cópia verificada no disco descartável recebe o perfil existente de leitura e execução. O filho herda o AppContainer e Job Object com limite de oito segundos para a sonda. Uma atualização do runner exige nova conferência. O hash publicado não prova a cadeia de construção. Manter revisão e autorização antes de ensaios reais. As sondas não demonstram o comportamento do carregador do candidato.

## MinimalLib — referências por função e fronteira JavaScript

Revisão técnica por agente — não independente. [Reserva](https://github.com/croquete1/BioLab-Workbench/issues/7#issuecomment-7970652689), base 9d05a3daae95138a0d6ab065a0ea5dab13b860a8. Mesmo pacote, log, fontes, avisos e restrições da revisão abaixo. Nenhum dado ou peso adicional.

1. Aceitar para triagem documental a leitura de instruções com `python -m scripts.f01_wasm_attribution pacote.tgz job.log`. No módulo fixado, os 7 295 corpos contêm 34 370 pares distintos de chamador e destino direto. Há chamadas indiretas em 1 722 corpos. Uma constante i32 coincide com o início de um dos caminhos em 633 corpos (626 com um caminho, sete com dois). Os outros 6 662 não têm esta pista. Cobertura de 146 dos 153 literais, ficando sete do Boost.JSON sem referência imediata. Coincidência numérica, código incorporado e funções partilhadas impedem inferir autoria ou direitos por este método. Manter a atribuição integral pendente e a alternativa de nova construção atestada.
2. Avaliar o contrato sintético dos 49 imports em Windows e Linux x64. Há 213 pares diretos entre corpos e imports, cobrindo todas as chaves do carregador. A sonda Node reexporta funções simuladas num módulo sem código do candidato, com memória definida internamente e 23 assinaturas distintas. Confere a conversão de resultados e rejeita imports ausentes e Number no lugar de BigInt. A primeira letra de cada assinatura é o retorno (v vazio, i i32, j i64, d f64). E, I, J, K, M e S recebem i64. Comparar a sequência de shape do relatório com shapes da sonda, pela ordem de importação.

| Operação a rever | Índices WebAssembly dos chamadores diretos |
|---|---|
| Ficheiros, descritores e mapeamentos | 1314, 2620, 4375–4378, 4703, 6831 |
| globalThis ou Module | 488, 1301, 2320, 3702, 3842, 6969 |
| Crescimento de memória | 995 |
| Ambiente | 7343 |
| Aleatoriedade | 5205 |

O grafo inclui ramos que podem nunca correr. A sonda do anfitrião corre fora do AppContainer e do contentor Linux. A política Node de leitura não prova negação de rede. Rever separadamente o executável e dependências em cada imagem e demonstrar a sonda no recinto com 512 MiB, 32 processos e 45 s, incluindo erro de leitura, cancelamento e limpeza. Não transferir a autorização do perfil Python. O carregador publicado, ensaio real e redistribuição continuam adiados.

## MinimalLib — composição observável sem mapa

Revisão técnica por agente — não independente. [Reserva](https://github.com/croquete1/BioLab-Workbench/issues/7#issuecomment-7969995693), base 1f37e277d60d3ef4d448d2f3aec9c2eaef615ae6. Mantêm-se a proveniência, licenças, avisos e lacunas do SDK descritos abaixo. Sem dados, pesos ou instalação.

1. Proponho aceitar para comparação documental o inventário físico de @rdkit/rdkit 2026.9.3. Usar `python -m scripts.f01_wasm_coverage pacote.tgz job.log` com os bytes originais do [pacote](https://registry.npmjs.org/@rdkit/rdkit/-/rdkit-2026.9.3.tgz) e do [job](https://github.com/rdkit/rdkit/actions/runs/45882973763/job/140126606056). O cabeçalho e 12 secções cobrem 7 493 201 bytes. Os 7 295 corpos locais ocupam 6 197 426 bytes sem prefixos de tamanho. O relatório identifica posição, tipo e SHA-256 de cada corpo. Índices podem mudar entre builds.
2. Proponho avaliar o perfil de memória em Windows e Linux x64 com `python -m scripts.f01_wasm_host`. Só usa um módulo sintético sem funções, com memória importada de 256 a 65 536 páginas. Testa também limites numa memória separada e a negação de leitura do executável. Node já presente, sem opções herdadas. Os 4 GiB declarados exigem um limite externo de RAM. Faltam validar o carregador e os 49 imports, rede, disco, tempo, CPU, cancelamento e descendentes com o perfil real sob isolamento revisto. Manter execução adiada.

O [índice](data/f01-wasm-paths.json) associa cada literal a repositório, caminho, blob Git e alvo observado ou nulo. São 138 referências [RDKit](https://github.com/rdkit/rdkit/tree/2b54009e0b381fa12447402412dd0701d16f8138) (137 caminhos após normalizar FMCS/../Atom.h), 13 [Boost](https://github.com/boostorg/boost/tree/c89e6267665516192015a9e40955e154466f4f68) e duas [libc++abi](https://github.com/emscripten-core/emscripten/tree/ac0578743420bcbe9a4f77d0b6599c25f8d43702). O cruzamento literal com linhas de compilação encontra 111 correspondências em 26 das 38 bibliotecas e no alvo final. Os caminhos são tratados como dados. Uma cadeia pode sobreviver à otimização sem identificar a função de origem. Ausência de referências nas outras 12 bibliotecas não prova exclusão.

Para atribuição integral, alternativa sujeita a autorização e revisão independente: nova compilação com mapa próprio, lista de membros extraídos e hashes dos objetos, atestados com o módulo resultante. Tratar esse digest como novo candidato. Preservar todos os avisos e adiar redistribuição até reconciliar também o código sem literais.

## MinimalLib — fórmula, ambiente e materiais do SDK

Revisão técnica por agente — não independente. [Reserva](https://github.com/croquete1/BioLab-Workbench/issues/7#issuecomment-7969293000), base 1c67cbbabc4c2dcc7909e150cd7768e9e99021b1. Sem executar RDKit ou instalar candidatos. Nenhum dado ou peso adicionado.

### Recuperação do mapa

O [workflow de publicação](https://github.com/rdkit/rdkit/blob/2b54009e0b381fa12447402412dd0701d16f8138/.github/workflows/minimallib-publish.yml) usa GET_SRC=copy. Na tentativa 1 do [run](https://github.com/rdkit/rdkit/actions/runs/45882973763), o [script](https://github.com/rdkit/rdkit/blob/2b54009e0b381fa12447402412dd0701d16f8138/Code/MinimalLib/scripts/build_rdkitjs.sh) exporta a imagem local. A [receita](https://github.com/rdkit/rdkit/blob/2b54009e0b381fa12447402412dd0701d16f8138/Code/MinimalLib/docker/03_build.Dockerfile) copia RDKit_minimal.* para dist e emite declarações TypeScript. Não pede mapa de ligação nas opções explícitas. A consulta de caches Actions na referência refs/tags/Release_2026_09_3 devolveu zero entradas. Não há etapa de publicação da imagem de construção ou do diretório de objetos nesse workflow.

Para recuperar o original, seria necessário um arquivo da ligação conservado pelo produtor, ligado ao SHA-256 do módulo e à execução. Não houve contacto externo. Se esse arquivo não existir, uma nova compilação com mapa exigirá identidade e revisão próprias. Não atribuir ao release existente um mapa gerado depois.

### Alteração na receita InChI

O inventário de 57 ficheiros da #557 representa a entrada do ZIP. No passo 10/27 a receita remove uma ocorrência de `&& defined(__APPLE__)` de INCHI_BASE/src/util.c antes da compilação. O log também regista util.c.o. O modo link-log com --inchi verifica o SHA-256 original 0a785f94a5df5775fcecabf0844068ae744d1630b0276c14e86a39b17ef37027 e calcula a projeção 5d9105f14ab1d088340175a0527186c721a8ff960b1edd5678b02d063f12347f sem executar o script. A alteração preserva o aviso MIT. Não há hash emitido pelo produtor para o ficheiro modificado. A restrição de sha2.c continua separada.

### Direitos transitivos do SDK

O [DEPS da revisão do SDK](https://chromium.googlesource.com/emscripten-releases/+/9146b21a8350e85c9934cf570f7a6ceb7470623b/DEPS) tem SHA-256 b52c12097cfde104863162fc3d9ee08fe91b50d06950d9ac229b4961f15fc3f7. A revisão Emscripten coincide com a tag 7.0.1. Preservar os textos e os avisos específicos das bibliotecas, incluindo as exceções e atribuições. Distinguir ferramentas de compilação de código incluído no resultado.

| Componente e texto fixado | SHA-256 |
|---|---|
| [Emscripten, MIT ou NCSA](https://github.com/emscripten-core/emscripten/blob/ac0578743420bcbe9a4f77d0b6599c25f8d43702/LICENSE) | 620a78084fc7ca97c0b5dea9abf891f3ffcadfdbf305276f099c9c4e12fc1d86 |
| [musl e atribuições](https://github.com/emscripten-core/emscripten/blob/ac0578743420bcbe9a4f77d0b6599c25f8d43702/system/lib/libc/musl/COPYRIGHT) | b870108ec5e7790e9f9919064f1b9421d62d5f9b0e6c230c6adf7ea2da62e97b |
| [libc++](https://github.com/emscripten-core/emscripten/blob/ac0578743420bcbe9a4f77d0b6599c25f8d43702/system/lib/libcxx/LICENSE.TXT) | 539dd7aed86e8a4f12cbdd0e6c50c189c7d74847e4fecc64ce2c6ee3a01da38b |
| [libc++abi](https://github.com/emscripten-core/emscripten/blob/ac0578743420bcbe9a4f77d0b6599c25f8d43702/system/lib/libcxxabi/LICENSE.TXT) | e2b35be49f7284a45b7baca8fc7b3ab7440e7902392b2528a457816b5bb2a15c |
| [compiler-rt](https://github.com/emscripten-core/emscripten/blob/ac0578743420bcbe9a4f77d0b6599c25f8d43702/system/lib/compiler-rt/LICENSE.TXT) | 1a8f1058753f1ba890de984e48f0242a3a5c29a6a8f2ed9fd813f36985387e8d |
| [Binaryen](https://github.com/WebAssembly/binaryen/blob/e7a4b90f3c638d57dc5a9bf5b49a9a0342278af4/LICENSE) | 64c0d02491e16eced74826440ecd2bcf7722d37fa586faf457b2494293afbffe |
| [LLVM](https://github.com/llvm/llvm-project/blob/d361f7b3f5946f69f9e9e54fb28feac5da45d7d0/llvm/LICENSE.TXT) | 8d85c1057d742e597985c7d4e6320b015a9139385cff4cbae06ffc0ebe89afee |

**Aceitar** a identificação dos avisos e a projeção de util.c para revisão. Manter a distribuição adiada. A declaração DEPS não identifica os membros efetivamente ligados nem substitui a correspondência com os arquivos de ferramentas descarregados pelo produtor.

### Comparação limitada ao caso CCO

O [wrapper](https://github.com/rdkit/rdkit/blob/2b54009e0b381fa12447402412dd0701d16f8138/Code/MinimalLib/jswrapper.cpp) expõe get_inchi e get_num_atoms. As [sobrecargas sem argumentos](https://github.com/rdkit/rdkit/blob/2b54009e0b381fa12447402412dd0701d16f8138/Code/MinimalLib/minilib.h) usam opções vazias e heavyOnly=false. A [implementação](https://github.com/rdkit/rdkit/blob/2b54009e0b381fa12447402412dd0701d16f8138/Code/MinimalLib/minilib.cpp) chama MolToInchi e getNumAtoms. O [teste do produtor](https://github.com/rdkit/rdkit/blob/2b54009e0b381fa12447402412dd0701d16f8138/Code/MinimalLib/tests/tests.js#L45) usa outro composto.

**Avaliar** a via InChI padrão exclusivamente para este caso. O comando `python -m scripts.f01_wasm_rights fixture ficha.json` compara a ficha sintética abaixo com o [identificador integral do NIST](https://webbook.nist.gov/cgi/cbook.cgi?ID=C64175), exige três átomos em ambos os lados e compara a camada de fórmula com o campo Python. Rejeita outra conectividade mesmo com fórmula idêntica. Não extrapolar para outros compostos ou formas de normalização. Não substitui CalcMolFormula, a autenticação dos resultados ou o ensaio real.

```json
{"input":"CCO","inchi":"InChI=1S/C2H6O/c1-2-3/h3H,2H2,1H3","python_formula":"C2H6O","python_atoms":3,"wasm_atoms":3}
```

### Revisão do ambiente

No Windows local com Node 24.22.3 x64, --permission e --disable-wasm-trap-handler, uma sonda própria instanciou apenas um módulo vazio de oito bytes. Separadamente criou memória linear com os limites declarados de 256 e 65 536 páginas. Foram observados 16 777 216 bytes iniciais e 57 012 224 bytes de RSS do processo numa leitura. A tentativa de abrir o próprio executável para leitura devolveu ERR_ACCESS_DENIED. Não houve teste de rede, crescimento até ao limite ou execução em AppContainer nessa sonda.

O ambiente Windows atual fixa diretórios Python e ACL do candidato. A imagem Linux e o contrato de saída também são específicos de Python. O CI do produtor testa com Node 26. O Node 24 local não foi qualificado para MinimalLib. Antes de ativar, exigir ambiente revisto por SO, entradas imutáveis, falha fechada sem fallback de rede ou disco, controlo de descendentes, prova de recursos e autorização por sistema. A comparação offline não altera o gate do runner.

## MinimalLib — alvos de ligação e candidato Windows

Revisão técnica por agente — não independente. [Reserva](https://github.com/croquete1/BioLab-Workbench/issues/7#issuecomment-7967681909), base 641ab535474a6f7b8fa0c70651a47e61784fabff. Em Windows, sem instalação ou execução de candidatos, dados ou pesos adicionais.

### Limite da evidência de ligação

O [run 45882973763](https://github.com/rdkit/rdkit/actions/runs/45882973763) devolveu zero artefactos pela API. A [release](https://github.com/rdkit/rdkit/releases/tag/Release_2026_09_3) não apresenta anexos. Os cinco membros do tarball npm não incluem mapa de ligação. Não foi encontrado um mapa original nestes canais. O [grafo de alvos](data/f01-wasm-link-inputs.json) descreve dependências de compilação. Continua a faltar a atribuição de objetos e intervalos do módulo final pelo linker.

O grafo fixa os SHA-256 de 39 ficheiros CMake da [revisão RDKit](https://github.com/rdkit/rdkit/tree/2b54009e0b381fa12447402412dd0701d16f8138). A partir de [MinimalLib](https://github.com/rdkit/rdkit/blob/2b54009e0b381fa12447402412dd0701d16f8138/Code/MinimalLib/CMakeLists.txt), considerar as opções registadas no [job 140126606056](https://github.com/rdkit/rdkit/actions/runs/45882973763/job/140126606056) e os valores por omissão de RXN e SUBSTRUCTLIBRARY. Deduplicar RGroupDecomposition. Seguir LINK_LIBRARIES entre alvos RDKit, incluindo as ligações condicionais Depictor a coordgen, GraphMol a RingDecomposerLib e RDInchiLib a Inchi. A [resolução de Inchi](https://github.com/rdkit/rdkit/blob/2b54009e0b381fa12447402412dd0701d16f8138/Code/cmake/Modules/FindInchi.cmake) prevê também uma biblioteca externa. A projeção local é coerente com a criação de libRDKitInchi.a.

O [verificador](../../scripts/f01_wasm_rights.py) confronta o conjunto alcançável de 20 alvos diretos e 18 transitivos com as 38 linhas de criação de bibliotecas estáticas RDKit. Não inclui libfreetype.a ou libz.a na contagem. Preservar os bytes do log original, sem conversão de terminal. O comando `python -m scripts.f01_wasm_rights link-log build.log --inchi INCHI-1-SRC.zip` requer a fotografia SHA-256 5a2e6a7671a0a10d71adbb0f2faa9c7601b4e2d60f613ef274094b1373d6c022. O hash permite repetir a análise. A assinatura SLSA do tarball não autentica o log.

### Direitos transitivos

Os 57 caminhos C de Inchi.dir no log correspondem a ficheiros do [ZIP 1.07.3](https://github.com/IUPAC-InChI/InChI/releases/download/v1.07.3/INCHI-1-SRC.zip), SHA-256 b42d828b5d645bd60bc43df7e0516215808d92e5a46c28e12b1f4f75dfaae333. Os 57 identificadores Git calculados coincidem com a [árvore da tag](https://github.com/IUPAC-InChI/InChI/tree/0b3e941d29289f3e5024c9ecfd45186285319420/INCHI-1-SRC). O verificador repete a comparação com o índice SHA-256 dos caminhos e conteúdos. O log não fixa o hash do ZIP usado na máquina de compilação.

Em 56 fontes consta o aviso MIT de IUPAC e InChI Trust. A [fonte restante](https://github.com/IUPAC-InChI/InChI/blob/0b3e941d29289f3e5024c9ecfd45186285319420/INCHI-1-SRC/INCHI_BASE/src/sha2.c) atribui autoria a Paul Bakker e Christophe Devine e limita a indicação MIT à combinação com InChI. **Excluir** a distribuição avulsa dessa fonte. Preservar ambos os avisos e rever a combinação efetiva antes de promover o módulo. O ZIP contém também uma licença Apache-2.0 em INCHI_API/tbb. Nenhum dos 57 caminhos está nessa pasta. A análise não cobre todos os cabeçalhos, objetos incorporados ou modificações locais.

| Componente da receita | Fonte do aviso | SHA-256 do texto |
|---|---|---|
| Boost 1.87.0 | [BSL-1.0](https://github.com/boostorg/boost/blob/c89e6267665516192015a9e40955e154466f4f68/LICENSE_1_0.txt) | c9bff75738922193e67fa726fa225535870d2aa1059f91452c411736284ad566 |
| FreeType 2.13.3 | [FTL](https://github.com/freetype/freetype/blob/42608f77f20749dd6ddc9e0536788eaad70ea4b5/docs/FTL.TXT) | 08c135755dd589039470f1fdbb400daaabaaa50d0b366d19cebff4d22986baa1 |
| FreeType 2.13.3 | [GPLv2](https://github.com/freetype/freetype/blob/42608f77f20749dd6ddc9e0536788eaad70ea4b5/docs/GPLv2.TXT) | c4120c6752c910c299e3bd9cb3a46ff262c268303ca2069b61f92f10a5656c18 |
| zlib 1.3.2 | [Zlib](https://github.com/madler/zlib/blob/da607da739fa6047df13e66a2af6b8bec7c2a498/LICENSE) | e32ff4e00d9d94930537635291da39e7e612703334bf6fde8c7f1686fe8a45a2 |

O comando de configuração de FreeType desativa zlib, bzip2, PNG, HarfBuzz e Brotli nessa biblioteca. O build RDKit configura zlib separadamente. A escolha de termos para FreeType e a verificação de componentes de Emscripten ficam pendentes.

### Windows x64 e equivalência do ensaio

**Avaliar** Node.js 24.22.3 x64 com o mesmo módulo npm nos dois sistemas. O node.exe instalado tem 93 944 648 bytes, SHA-256 86fc4785327db5f5c7558dc6156c543b433c313e813a222e088086222ab4afa6 igual à entrada win-x64/node.exe no [manifesto](https://nodejs.org/dist/v24.22.3/SHASUMS256.txt) com [verificação anterior](BUILDS.md). Get-AuthenticodeSignature indicou Valid e OpenJS Foundation. Os [avisos de Node](https://github.com/nodejs/node/blob/v24.22.3/LICENSE) têm SHA-256 5888dbb9a1d2b18f2c3e6c5f6af1b39de658372b402a0577b002777f14c62ace. As 11 referências PE diretas incluem WS2_32.dll e USERENV.dll. Isso não prova resolução no AppContainer nem acesso efetivo. As bases MSYS2 clang64, ucrt64 e mingw64 consultadas não continham entrada rdkit.

O [âmbito atual](../../scripts/f01_artifact_smoke.py) fixa CPython 3.15.3, uma wheel por sistema, 512 MiB, 32 processos e 45 segundos. Exige contagem de átomos e fórmula. O ficheiro de declarações de MinimalLib contém get_num_atoms. Não foi identificado um método direto para a fórmula. O [código de get_descriptors](https://github.com/rdkit/rdkit/blob/2b54009e0b381fa12447402412dd0701d16f8138/Code/MinimalLib/common.h) serializa valores numéricos. Não aceitar um resultado parcial como equivalente. O perfil Node fica fora do runner até demonstrar o contrato completo, validar as bibliotecas em isolamento, rever o carregador e obter autorização por sistema. Não herdar a aprovação do runner Python.

## Carregador MinimalLib e publicação Debian

Revisão técnica por agente — não independente. [Reserva](https://github.com/croquete1/BioLab-Workbench/issues/7#issuecomment-7965854998) na base e0333632303fe71b252e2fa55776e1542d2a1dc1. Verificação em Windows sem executar candidatos, instalar pacotes ou descarregar rdkit-data.

### Fronteira do carregador 2026.9.3

O comando npm do [verificador](../../scripts/f01_wasm_rights.py) confere separadamente os hashes do arquivo, módulo e carregador. Regista os índices de tipo da secção de imports e compara os nomes com as chaves da tabela JS em a. A correspondência de nomes é exata para as 49 funções. A classificação é manual, limitada ao JS fixado. O programa não interpreta JS nem prova compatibilidade das assinaturas em execução.

| Grupo observado | Chaves |
|---|---|
| Operações sobre ficheiros e descritores | q Q R P B r z M A |
| Mapeamento de ficheiros | I J |
| Registo de tipos e funções | E V l o a T D f k x g y U s W |
| Operações sobre valores JavaScript | e b u t j i n d v h p c m w |
| Tempo e fuso horário | K L S C |
| Crescimento de memória, ambiente, aleatoriedade e interrupção | G, N O, F, H |

A versão publicada procura RDKit_minimal.wasm através de locateFile. O caminho normal chama instantiateAsync com o primeiro argumento indefinido. Não lê Module.wasmBinary. Na via Node, readAsync usa readFileSync. O código inclui ainda caminhos de browser com fetch e XMLHttpRequest. A opção instantiateWasm aceita uma função do anfitrião. As entradas u e t referem globalThis e Module. A presença dessas funções não demonstra que o módulo as invoque em determinado ensaio.

**Adiar** a utilização do carregador tal como publicado. Para uma proposta isolada, fixar o anfitrião e o carregador, controlar os bytes na instanciação, proibir opções e callbacks fornecidos por tarefas e provar ausência de leituras alternativas em erro. Testar ficheiro ausente ou alterado, rede negada, ambiente mínimo, limites, cancelamento e limpeza. Não presumir que fornecer wasmBinary isola a leitura. A execução requer revisão independente e autorização por sistema antes dos testes reais.

### Composição observada na compilação

O [log do produtor](https://github.com/rdkit/rdkit/actions/runs/45882973763/job/140126606056) resolve latest para Emscripten SDK 7.0.1, revisão 9146b21a8350e85c9934cf570f7a6ceb7470623b, com Node 24.19.0. Regista Debian bookworm e o digest de imagem sha256:1d04200c2ece1d4d75a2a6f8e11ebce7d86a2ae28b34bb2c9cbb3ee9f4953e75. Foram observadas 37 bibliotecas estáticas C++ libRDKit, libRDKitInchi.a em C, libfreetype.a e libz.a. A criação de arquivos estáticos não prova que todos os seus membros entraram no resultado final.

| Fonte fixada no seguimento dos downloads registados | Evidência e aviso a preservar |
|---|---|
| [InChI 1.07.3](https://github.com/IUPAC-InChI/InChI/blob/0b3e941d29289f3e5024c9ecfd45186285319420/LICENSE) | Compilação observada. MIT na raiz. Conferir separadamente o ZIP de release. |
| [coordgenlibs 3.0.2](https://github.com/schrodinger/coordgenlibs/blob/c4dd5b0e1f1971c06c7ab85725c185e47211814e/LICENSE) | Compilação observada. BSD-3-Clause. |
| [RingDecomposerLib 1.1.3_rdkit](https://github.com/rareylab/RingDecomposerLib/blob/7b1629781cfb7fda29716d1af14a6110bb553892/LICENSE) | Compilação observada. Preservar o texto integral e a cláusula de não endosso. |
| [maeparser 1.3.3](https://github.com/schrodinger/maeparser/blob/da0679ef5a41a33a238f823c43603a319337a866/LICENSE.txt) | Download registado, MIT. Sem prova de incorporação. |
| [pubchem-align3d](https://github.com/ncbi/pubchem-align3d/blob/daefab3dd0c90ca56da9d3d5e375fe4d651e6be3/LICENSE) | Download registado. Preservar o aviso NCBI. Sem prova de incorporação. |

O registo inclui também o download de Comic Neue e OFL.txt. A [comparação das fontes](DISTRIBUTIONS.md) cobre as wheels. Não transferir a conclusão para o módulo. Faltam mapa de ligação, integridade de todos os materiais e revisão dos avisos aplicáveis antes da redistribuição.

### Alternativa Python com índice assinado

**Aceitar** a identidade de publicação de python3-rdkit 202609.1-4 apenas para comparação Linux amd64. **Adiar** a seleção. A versão difere de 2026.9.3, o formato não é wheel, não há par Windows nesta via e a assinatura do arquivo Debian não atesta a compilação. O âmbito de execução atual permanece inalterado.

Na fotografia [InRelease de unstable](https://deb.debian.org/debian/dists/unstable/InRelease) de 22 de dezembro de 2026 às 14h10 UTC, válida até 29 de dezembro às 14h10 UTC, gpgv terminou com código zero. Conferi VALIDSIG das [chaves primárias Debian](https://ftp-master.debian.org/keys.html) B8B80B5B623EAB6AD8775C45B7C5D7D6350947F8 e 04B54C3CDCA79751B16BC6B5225629DF75B188BD em chaveiro temporário. Conferi tamanho e SHA-256 do índice antes da descompressão e dos dois pacotes antes da leitura em memória.

| Material | SHA-256 |
|---|---|
| InRelease | 9bd31c7132dfb11aabae8b40402faa1356b95ecd1d589718b6d74c8e975e2dc6 |
| [Packages.xz](https://deb.debian.org/debian/dists/unstable/main/binary-amd64/by-hash/SHA256/530411f6c8cda237250218f2b1e2c62ce6d44375284859cf8885ee7bb4470935) | 530411f6c8cda237250218f2b1e2c62ce6d44375284859cf8885ee7bb4470935 |
| [python3-rdkit](https://deb.debian.org/debian/pool/main/r/rdkit/python3-rdkit_202609.1-4_amd64.deb) | cebaae6e48d5102f2eea3d4dbba09c690f6fcb7513ce162f462c6cc846da9a47 |
| [python3-pil](https://deb.debian.org/debian/pool/main/p/pillow/python3-pil_13.0.0-1+b1_amd64.deb) | fd2d3f48430586d56f9bc09d051e2943a246fdce10595ed51dedaa2f03b94ac8 |

Há 58 extensões .so identificadas para CPython 3.14 e 58 para 3.15. FreeSans.ttf é uma ligação para o pacote de fontes do sistema. O manifesto exige também rdkit-data, NumPy e python3-pil. A revisão 13.0.0-1+b1 de python3-pil não foi qualificada quanto à correção de ImageMath. Não presumir elegibilidade de dados, compatibilidade do interpretador, direitos das dependências ou correção pelo número da versão. Revalidar índices correntes antes de qualquer nova seleção.

## RDKit 2026.9.3 — prova conjunta e composição de MinimalLib

Revisão técnica por agente — não independente. [Reserva](https://github.com/croquete1/BioLab-Workbench/issues/7#issuecomment-7965055309), base 7aef1afc9771a6fcef5d67cd57c0345c3b0dc3c4. Análise em Windows, sem instalação, importação ou execução de candidatos. As observações seguintes atualizam a verificação parcial dos envelopes descrita no histórico.

### Duas assinaturas sobre o mesmo arquivo

O [tarball npm](https://registry.npmjs.org/@rdkit/rdkit/-/rdkit-2026.9.3.tgz) tem SHA-256 9ab999d80d39a0087a76cea0c4db2685a2eda47ba39333369d309a9f699e1ac6. Nos dois [bundles](https://registry.npmjs.org/-/npm/v1/attestations/@rdkit%2frdkit@2026.9.3), conferi o predicado interno e o sujeito único pkg:npm/%40rdkit/rdkit@2026.9.3 com SHA-512 recalculado. Node 24.22.3 e sigstore 4.1.1 validaram ambos os envelopes DSSE com createVerifier e verify. Substituir o payload pela codificação base64 de um objeto JSON vazio invalidou ambos.

| Declaração | Identidade exigida | Índice de transparência |
|---|---|---:|
| Publicação npm v0.1 | keySelector limitado à [chave npm](https://registry.npmjs.org/-/npm/v1/keys) SHA256:DhQ8wR5APBvFHLF/+Tc+AYvPOdTpcIDqOhxsBHRwC7U, SPKI convertido para PEM | 4133360981 |
| SLSA v1 | Issuer https://token.actions.githubusercontent.com e URI https://github.com/rdkit/rdkit/.github/workflows/minimallib-publish.yml@refs/tags/Release_2026_09_3 | 4133319762 |

**Aceitar** a proveniência autenticada do arquivo npm como alternativa documental para o mesmo release. As duas declarações referem-se à mesma publicação. Não constituem builds independentes, não autenticam as wheels Python e não resolvem os inputs transitivos da receita descrita abaixo.

### Composição estática e avisos

Executar `python -m scripts.f01_wasm_rights npm rdkit-2026.9.3.tgz` com o arquivo original. O [verificador](../../scripts/f01_wasm_rights.py) exige o hash do arquivo e do módulo antes de ler a secção final de dados. Reconstrói 1 403 segmentos ativos nas posições declaradas, com zeros nas lacunas. O prefixo resultante tem 1 282 261 bytes. Não carrega o JavaScript nem instancia o módulo. A verificação de assinaturas é separada.

| Fonte | Posição desde zero | Bytes | Evidência |
|---|---:|---:|---|
| Telex | 850 288 | 38 940 | SHA-256 igual ao [TTF](https://github.com/rdkit/rdkit/blob/2b54009e0b381fa12447402412dd0701d16f8138/Data/Fonts/Telex-Regular.ttf), [OFL 1.1](https://github.com/rdkit/rdkit/blob/2b54009e0b381fa12447402412dd0701d16f8138/Data/Fonts/telex_font_license.txt) |
| Roboto | 889 232 | 168 260 | SHA-256 igual aos bytes do [cabeçalho](https://github.com/rdkit/rdkit/blob/2b54009e0b381fa12447402412dd0701d16f8138/Code/GraphMol/MolDraw2D/Fonts/roboto_regular.h), [aviso Apache-2.0](https://github.com/rdkit/rdkit/blob/2b54009e0b381fa12447402412dd0701d16f8138/Data/Fonts/roboto_regular_license.txt) |

Uma pesquisa literal no .wasm falhou para ambas. No prefixo reconstruído também procurei os bytes completos de Amadeus e FreeSans da [revisão RDKit](DISTRIBUTIONS.md), sem correspondência. Não exclui transformações ou outros recursos. **Preservar** as duas atribuições incorporadas além do BSD-3-Clause da raiz. A distribuição permanece adiada até rever avisos completos, componentes estáticos restantes e recursos do carregador.

### FreeSans das wheels Python

O [arquivo Ubuntu](https://old-releases.ubuntu.com/ubuntu/pool/main/t/ttf-freefont/) contém uma correspondência exata para os 459 764 bytes de rdkit/Chem/Draw/FreeSans.ttf. O pacote Debian de igual versão, SHA-256 0e0da19a88a4beb4c5d3ed6cc91f81214abd23435562f16694ae01c2ca403e49, difere em 25 bytes. Para repetir a comparação por digest com o TTF fixado na #554, usar `python -m scripts.f01_wasm_rights ubuntu ttf-freefont_20060501cvs-12_all.deb`. O verificador confere também o aviso usr/share/doc/ttf-freefont/copyright, que declara GPL versão 2 ou posterior para o pacote.

| Ficheiro no arquivo Ubuntu | SHA-256 |
|---|---|
| ttf-freefont_20060501cvs-12_all.deb | 3a789a314e81aa132314b9c04271146ce5de6040ff44962713024ac09aae8ee2 |
| ttf-freefont_20060501cvs-12.dsc | 081b904628d6f14c113e0b95880a1c51f19a9d447b70251046ef17fc5d46377c |
| ttf-freefont_20060501cvs.orig.tar.gz | bc842c3041aacabdec7a4a62348d1a9c17bae68d2e0b25ae6c7be72b836be73f |
| ttf-freefont_20060501cvs-12.diff.gz | c254c44e75e810e4ebe36b20fa44c06fd3cceec1eb2d2daafd2aef3774f2b617 |

Os três materiais de origem coincidem com o [snapshot Debian](https://snapshot.debian.org/package/ttf-freefont/20060501cvs-12/). O original inclui sfd/FreeSans.sfd e o diff contém alterações a esse ficheiro. **Aceitar** a correspondência binária e os materiais como evidência documental. Não foi verificada a assinatura histórica do arquivo nem reproduzida a geração do TTF. Manter a redistribuição adiada, sem presumir exceção ou direitos sobre Amadeus.

### Limites da prova de isolamento

O módulo importa 49 funções e declara uma memória linear de 256 a 65 536 páginas de 64 KiB (16 MiB a 4 GiB). O máximo excede o limite da sonda e não representa consumo medido. O carregador JS fixado abaixo contém referências a node:fs, node:crypto, readFileSync, fetch e XMLHttpRequest. A presença de caminhos para ambientes diferentes não demonstra acesso efetivo. Rever as funções expostas pelo anfitrião, restringir a leitura aos bytes aprovados e verificar a negação de rede e o comportamento sob o limite existente antes de qualquer promoção. Não ampliar a quota com base no máximo declarado.

Na [main de base](https://github.com/croquete1/BioLab-Workbench/actions/runs/51148723971), o [ensaio Linux](https://github.com/croquete1/BioLab-Workbench/actions/runs/51148723971/job/157963224841) registou zero rotas de rede, 32 processos como limite e remoção do contentor. O [ensaio Windows](https://github.com/croquete1/BioLab-Workbench/actions/runs/51148723971/job/157963224659) confirmou AppContainer, bloqueio de leitura e escrita fora da área permitida e zero processos ativos após a sonda. Ambos aplicaram limite de memória de 512 MiB. Os números pertencem à sonda sintética. O âmbito de RDKit Python não inclui WebAssembly. Antes de qualquer ensaio real é preciso rever o runtime e carregador concretos, os recursos, o isolamento e a autorização por sistema. F01.2 permanece NOT_RUN.

## Histórico da revisão

Revisão técnica por agente, não independente, 2026-12-21. [Reserva #7](https://github.com/croquete1/BioLab-Workbench/issues/7#issuecomment-7912181020), base `d96863a7c2b5ecb51389dd6d5b0e9e39b1f164ef`. Apenas análise documental e verificação de assinaturas sobre bytes em memória. Sem instalação, importação, compilação ou execução de candidatos.

## Decisões propostas ao proprietário

O proprietário aprovou em sessão a [preparação de compilações próprias](BUILDS.md). A #491 inclui seis planos offline e verificações de materiais, medições e campos das declarações de proveniência. Continuam pendentes o fecho transitivo, direitos, isolamento comprovado, produtor de atestações, revisão e autorização por sistema. Compilações e smoke tests externos não executados.

| Candidato | Resultado | Condição para avançar |
|---|---|---|
| RDKit CPython | Manter R1 suspensa. A prova de origem do pacote npm não cobre wheels. | Obter um par de wheels com proveniência verificável, dependências nativas fixadas e avisos completos, ou concluir a preparação aprovada e submeter a compilação controlada a revisão com esses requisitos. |
| RDKit MinimalLib | Aceitar a identidade da publicação npm apenas como evidência para avaliar uma variante WebAssembly. Não substituir o teste Python. | Fechar a composição compilada e os direitos. Definir e rever um âmbito isolado próprio em ambos os sistemas, preservando todos os controlos e resultados requeridos. |
| Mol* | Conservar R2 suspensa. A assinatura do registo liga os bytes à versão. Falta a ligação assinada ao build do viewer. | Obter proveniência do produtor ou reconstruir em ambiente aprovado com lock, ferramentas e entradas fixadas, inventário do bundler, avisos e recursos autorizados. Reavaliar os findings de build. |
| OpenMM | Conservar R3 suspensa. Há um commit verificado para avaliar a fonte. | Demonstrar a ligação ao binário e os direitos, ou preparar uma variante mínima sem recursos pendentes, com testes de ausência e compatibilidade. Não promover os pacotes conda-forge por associação ao commit. |

Uma compilação própria exige revisão prévia da receita e do isolamento, autorização separada, aquisição por hashes, build sem rede, inventário transitivo e atestação do produtor ligada aos artefactos finais. Assinar novamente um binário adquirido não demonstra como foi construído. Os critérios do [dossier](DISTRIBUTIONS.md) e a decisão de arquitetura mantêm-se.

## Pesquisa de canais

No [índice PyPI](https://pypi.org/simple/) em JSON, contar os ficheiros por nome de projeto e filtrar os que não foram retirados e têm o campo provenance preenchido. Encontrados zero após o filtro em cada linha. Contagens antes do filtro em 2026-12-21.

| Projeto consultado | Ficheiros |
|---|---:|
| rdkit | 1105 |
| rdkit-pypi | 490 |
| openmm | 605 |
| tooluniverse | 194 |
| biomni | 14 |
| deepmol | 72 |
| vina | 76 |
| gmxapi | 34 |
| pytdc | 66 |

drugclaw devolveu HTTP 404. Os nomes são termos de pesquisa, sem atribuição automática de identidade aos upstreams. A pesquisa não exclui outros canais. A [API de integridade](https://docs.pypi.org/api/integrity/) trata a proveniência por ficheiro. Um manifesto de outro formato ou outra plataforma não cobre esse ficheiro.

Nos metadados npm, dist.attestations aparece em quatro das 69 versões de [@rdkit/rdkit](https://registry.npmjs.org/@rdkit/rdkit), zero de 331 de [molstar](https://registry.npmjs.org/molstar) e zero de 207 de [@rcsb/rcsb-molstar](https://registry.npmjs.org/@rcsb/rcsb-molstar). O wrapper também não resolve a proveniência do viewer. As contagens são observações do índice, sem inferência sobre versões futuras.

## RDKit 2026.9.3 em WebAssembly

O [tarball](https://registry.npmjs.org/@rdkit/rdkit/-/rdkit-2026.9.3.tgz) tem 2 468 328 bytes. O SHA-512 recalculado coincide com o SRI do [manifesto](https://registry.npmjs.org/@rdkit/rdkit/2026.9.3) e o sujeito `pkg:npm/%40rdkit/rdkit@2026.9.3` de ambos os envelopes de [atestação](https://registry.npmjs.org/-/npm/v1/attestations/@rdkit%2frdkit@2026.9.3).

`f79b5140ebffa2e55d8b5df6bee2c91a24c58415a47c23376d300d1d677a97b701ae88a56e435fadfa5a2a248cba210bcb68bdf131758119e505369e75b5d7ab`

Para reproduzir a verificação, usar Node 24.22.3 e sigstore 4.1.1. Selecionar o bundle de predicado `https://slsa.dev/provenance/v1`. Aplicar sigstore.verify ao bundle com certificateIssuer igual a `https://token.actions.githubusercontent.com` e certificateIdentityURI igual a `https://github.com/rdkit/rdkit/.github/workflows/minimallib-publish.yml@refs/tags/Release_2026_09_3`. Verificação bem-sucedida, índice de transparência 4133319762. O controlo negativo com identidade `https://example.invalid/wrong` foi rejeitado. O envelope npm publish foi comparado pelo sujeito, sem validação independente da sua assinatura DSSE.

O [workflow](https://github.com/rdkit/rdkit/blob/2b54009e0b381fa12447402412dd0701d16f8138/.github/workflows/minimallib-publish.yml) e a [execução 45882973763](https://github.com/rdkit/rdkit/actions/runs/45882973763) correspondem ao evento release e ao commit `2b54009e0b381fa12447402412dd0701d16f8138` declarado em resolvedDependencies e gitHead.

| Ficheiro regular sob package/ | Bytes | SHA-256 |
|---|---:|---|
| dist/RDKit_minimal.js | 106303 | e6ba26be4e7c14935fade921d7576cb9a4f81741ad7575cc3e69435bf9330ed8 |
| package.json | 721 | 9fa7fb8667725c706124c8bd56b228f2b8353dd7d27b28d074c6b7800a1d0bf1 |
| README.md | 3472 | 17f50e9cca93f8d5ecf29b3a0cef1f6526dcc1979652d372794295f3c3ec168b |
| dist/RDKit_minimal.d.ts | 9528 | 47ae3b158c36cbee6c69ac240a086d4a9b3bc96fd32a631454ae18108b224c1b |
| dist/RDKit_minimal.wasm | 7493201 | 64836395649f16aa1247341f0ec6b2fabb023fd86f2e6a70744559c472e38dfb |

O manifesto declara BSD-3-Clause, sem scripts ou dependências npm diretas, opcionais ou peer. Não há ficheiro de licença autónomo no tarball. O [texto de raiz](https://github.com/rdkit/rdkit/blob/2b54009e0b381fa12447402412dd0701d16f8138/license.txt) tem SHA-256 `daeb8d194502cbcf34c05c39541a0d02be65bc9bada5b891c1974cd24e9fca30`. A [receita](https://github.com/rdkit/rdkit/blob/2b54009e0b381fa12447402412dd0701d16f8138/Code/MinimalLib/docker/01_deps.Dockerfile) usa debian:bookworm, EMSDK latest e downloads de Boost 1.87.0, FreeType 2.13.3 e zlib 1.3.2 sem conferência SHA-256 explícita nesse ficheiro. As actions usam tags. A proveniência confirmada não fixa essas entradas transitivas.

As declarações TypeScript contêm version, get_mol e get_num_atoms. Não foi identificada uma declaração de fórmula equivalente à do [teste CPython](../../scripts/f01_artifact_smoke.py). Mesmo com equivalência funcional futura, o módulo não prova o carregamento das extensões Python. Manter o runner e os dois âmbitos bloqueados.

## Mol* e assinaturas npm

Com Node crypto.verify, SHA-256 e as [chaves públicas do registo](https://registry.npmjs.org/-/npm/v1/keys), verificar a mensagem UTF-8 `nome@versão:dist.integrity` e comparar a integridade com os bytes. Para molstar 5.14.0 e @rdkit/rdkit 2026.9.3, os dois registos de assinatura de cada pacote validaram com a mesma chave `SHA256:DhQ8wR5APBvFHLF/+Tc+AYvPOdTpcIDqOhxsBHRwC7U`, sem expiração indicada. O controlo com um carácter adicional falhou nos quatro casos. Há uma única chave por pacote.

Para os [80 caminhos candidatos](MOLSTAR.md), nome, versão e integridade coincidem com o registo. 35 validaram com a chave anterior. Os restantes 45 só deram correspondência com `SHA256:jl3bwswu80PjjokCgh0o2w5c2U4LhQAE57gj9cz1kzA`, expirada em 2025-01-29. Não aceitar essa correspondência isoladamente como prova de confiança atual. São caminhos candidatos, incluindo versões alternativas.

Quatro entradas anunciam SLSA v1. Para cada uma, sigstore.verify aceitou o emissor GitHub Actions acima e o URI do workflow indicado com o respetivo ref. O SHA-512 do sujeito coincide com o SRI e o workflow existe no commit indicado. Estas provas são dos pacotes individuais. Não demonstram a inclusão no build publicado de Mol*.

| Entrada | Workflow no commit | Ref | Índice |
|---|---|---|---:|
| style-to-object 2.0.2 | [release-please](https://github.com/remarkablemark/style-to-object/blob/47983c26b25d8462d54d32d51578ceaddf9e7be6/.github/workflows/release-please.yml) | refs/heads/master | 2084180720 |
| inline-style-parser 0.2.9 | [release-please](https://github.com/remarkablemark/inline-style-parser/blob/9ef0acd9cdb926363ec1cf9dcebde8ee216d1d07/.github/workflows/release-please.yml) | refs/heads/master | 2084087313 |
| mutative 1.3.0 | [npm-publish](https://github.com/unadlib/mutative/blob/01945e3274e9730706799e4d432c22248a6bdeb1/.github/workflows/npm-publish.yml) | refs/tags/v1.3.0 | 543738186 |
| immutable 5.2.1 | [release](https://github.com/immutable-js/immutable-js/blob/4c18997be6706ea9b817e23c19efa218c4068c89/.github/workflows/release.yml) | refs/tags/v5.2.1 | 3841823090 |

A [tag Mol*](https://api.github.com/repos/molstar/molstar/git/tags/58043e50b1b8c75d68ea09de61ea40b7ee4bdd8e) e o commit de destino foram classificados como unsigned pelo GitHub. A assinatura do registo não supre essa lacuna.

## OpenMM 8.6.1

O GitHub indica assinatura válida de web-flow no [commit b399af4](https://github.com/openmm/openmm/commit/b399af4725573963b46d6c1083fdcf7a37615857). A tag aponta diretamente ao commit. A [release](https://github.com/openmm/openmm/releases/tag/8.6.1) não lista assets binários anexos. No [workflow conda-forge](https://github.com/conda-forge/openmm-feedstock/blob/1ad7774bf5f7c11690c1d0c242dde07f2d90db9f/.github/workflows/conda-build.yml) não foi identificado um passo explícito de atestação. A consulta GitHub por digest do pacote Linux CUDA 13.4 devolveu 404, resultado inconclusivo. Manter as exclusões dos 97 recursos até demonstrar o âmbito dos direitos ou a sua ausência na variante proposta.

## Alternativas de proveniência para Mol* e RDKit

Revisão técnica por agente — não independente. Base 8c6830d, reserva [#7](https://github.com/croquete1/BioLab-Workbench/issues/7). Consulta em 2026-12-23.

| Via | Evidência encontrada | O que demonstra |
|---|---|---|
| PyPI Integrity API | As wheels Linux e Windows rdkit-2026.9.3-cp315 aparecem na [release](https://pypi.org/project/rdkit/2026.9.3/) sem proveniência. As duas páginas de ficheiro assinalam Trusted Publishing como No e identificam Twine 6.2.0 e CPython 3.13.18 como ferramenta de upload. As consultas ao endpoint por ficheiro devolvem 404. | O PyPI não apresenta atestação PEP 740 para estes ficheiros nem ligação Trusted Publishing. A ausência não prova adulteração. |
| Assinaturas do registo npm | Os dois pacotes molstar@5.14.0 e @rdkit/rdkit@2026.9.3 têm assinaturas npm verificadas na [análise anterior](ALTERNATIVES.md). | Verifica assinatura de distribuição e nome/versão/integridade. Não substitui proveniência SLSA da construção. |
| API de atestações GitHub por digest | Usei o POST /orgs/{org}/attestations/bulk-list documentado, com os quatro SHA-256 conda-forge e as duas wheels. As consultas às organizações conda-forge e rdkit devolveram 404. | Nenhum bundle foi obtido por esta via. Como a resposta não identifica a causa, manter o resultado inconclusivo. |
| conda-sigstore | A ferramenta pode verificar um bundle CEP 27 com identidade do publicador e canal. A documentação separa expressamente publicação de SLSA. | Um bundle criado por quem republica o ficheiro só atestaria essa publicação. Não provaria o produtor da compilação original. Não há bundle confirmado para os quatro ficheiros atuais. |
| Duas compilações próprias por sistema | Construção reproduzível da fonte fixada num workflow de CI que publique SLSA ligada aos bytes e ao plano. GitHub fornece a ação [actions/attest](https://github.com/actions/attest) para atestações assinadas de artefactos do workflow. | Pode autenticar o produtor BioLab para um artefacto novo. Não autentica retroativamente a wheel publicada sem proveniência. Exige revisão independente e autorização específica da execução. |

Atualização documental em `9562f4293b709e9bf1c82f90454ef0d8209a7597`. Revisão técnica por agente — não independente. Sem workflow novo ou execução.

### Forma verificável para quatro builds com mapas originais

Uma alternativa concreta ao produtor PyPI é um workflow BioLab dedicado neste repositório público: dois builds x64 em runners limpos Windows e dois em Linux. Cada build deve guardar um pacote imutável com binário, mapa emitido pelo linker original, inventário das fontes e dependências fixadas e log completo. O mapa tem de ser capturado no próprio passo de ligação; reconstruções por símbolos, imports ou disassembly não o substituem.

Depois do build, `actions/attest` pode assinar a proveniência SLSA do pacote que contém binário e mapa, e publicar o bundle na API GitHub. Como este repositório é público, o GitHub disponibiliza a função nos planos atuais e usa o Sigstore Public Good Instance com entrada num transparency log. O consumidor deve verificar o digest e restringir a identidade ao repositório e ao workflow exatos com `gh attestation verify` e `--signer-workflow`; a ação deve ficar fixada por SHA completo e usar apenas as permissões indispensáveis. A documentação GitHub classifica a atestação padrão como SLSA Build Level 2; chegar a Level 3 requer um reusable workflow conhecido e protegido. A assinatura liga os bytes à identidade declarada pelo workflow, mas não garante que as fontes, dependências ou afirmações do predicado sejam completas nem que o código seja seguro.

Critério para elegibilidade: as duas execuções independentes de cada SO devem atestar os digests dos respetivos pacotes, identificar o mesmo commit e plano fixado e produzir mapas e binários correspondentes byte a byte. Uma divergência mantém o par bloqueado e exige explicação/rebuild. Os mapas originais ficam dentro do pacote atestado para não poderem ser trocados após a ligação. Isto é um plano documental: não existe workflow de produção, ativação, build, mapa real ou autorização de execução nesta revisão.

O fornecedor de wheels [kuelumbus/rdkit-pypi](https://github.com/kuelumbus/rdkit-pypi/tree/376fe05de694b074d96c96fdebc3651e447841ae) conserva workflows de construção, mas a release PyPI não liga as wheels a bundles PEP 740. No [run 45970542734](https://github.com/kuelumbus/rdkit-pypi/actions/runs/45970542734), iniciado por `pull_request` no HEAD `7740f183898c8bf3b2f6fa758fba326a1c2c61b2`, os 15 jobs terminaram com sucesso e o GitHub disponibilizou 15 arquivos de workflow. O conteúdo de `.github/workflows/wheels.yml` nesse HEAD e no commit pinado `376fe05de694b074d96c96fdebc3651e447841ae` tem SHA-256 `91b83ff38bb8bcb632d896decfc36527ac245049730241ba348cee3807a8f474`. O [workflow pinado](https://github.com/kuelumbus/rdkit-pypi/blob/376fe05de694b074d96c96fdebc3651e447841ae/.github/workflows/wheels.yml) envia os ficheiros `.whl` com `actions/upload-artifact@v4`; não contém uma etapa `actions/attest` e não envia mapas do linker.

Em 2026-12-23, descarreguei pela API do GitHub, apenas para leitura e sem gravar ficheiros, os dois ZIPs cp315 x64 ainda retidos. O arquivo Windows (ID `15187735848`, 25 873 945 bytes) tem SHA-256 `43234286290b681449e075b068c6452afdf17913f4cceaa47e44aad6552f5c89`; o Linux (ID `15187410091`, 29 395 950 bytes) tem `095b9ef1b4d8ed3d1adbc21eab8022023a757bd55c1e10bcda278a77cdef87e6`. Ambos coincidem com o digest declarado pela API. Cada ZIP contém apenas uma wheel: `rdkit-2026.9.3-cp315-cp315-win_amd64.whl` (26 037 419 bytes, SHA-256 `7cfd04e1a7460bd74e83f9cce2f2e3f50512f2975a4c76c9c706abc2c6830871`) e `rdkit-2026.9.3-cp315-cp315-manylinux_2_28_x86_64.whl` (29 677 225 bytes, `fe1be414fb8fe5854e073f9a79898fcae69cca53f5e832f645e193cdee3b75e5`). Os hashes das wheels coincidem com os hashes anteriormente verificados nos logs e na publicação PyPI. A inspeção foi feita em memória com `hashlib` e `zipfile`; não houve extração para disco, instalação, importação ou execução.

Isto confirma a correspondência dos bytes entre os arquivos apresentados pela API do run e as duas wheels publicadas. Não é uma atestação assinada: a API e o digest do ZIP não autenticam criptograficamente a identidade do produtor nem os inputs do build. Os ZIPs também não incluem mapas do linker. Portanto, o resultado fecha apenas a comparação run → wheel para estes dois arquivos; mantém o bloqueio de proveniência autenticada e não os torna elegíveis para F01.2. A rota alternativa que continua tecnicamente viável é uma build BioLab nova, com atestação SLSA ligada ao pacote que contém wheel, mapa original e inventário de composição, após revisão independente e autorização específica de execução. Essa via não autentica retroativamente as wheels PyPI atuais.

A evidência de build e os campos de licença também não fecham os direitos transitivos das wheels RDKit. A revisão estática anterior distingue a licença MIT do empacotador da licença BSD-3-Clause do núcleo. A tabela dinâmica identifica Expat e libpng, mas deixa por confirmar a composição estática e o inventário completo de avisos. Manter as wheels excluídas de distribuição até fechar essa atribuição por bytes.

## Inventário documental de avisos do viewer

O índice fixado [f01-viewer-notices.json](data/f01-viewer-notices.json) cobre os 78 pacotes atribuídos ao perfil JS/CSS e inclui caminho e SHA-256 de pelo menos um aviso por pacote. A classificação é 75 MIT, um ISC (@ungap/structured-clone 1.4.0), um Apache-2.0 (rxjs 7.8.2) e um 0BSD (tslib 2.9.1). As receitas entregam JS, CSS e metafile. Não entregam o executável esbuild nem os binários nativos opcionais.

| Pacote | Licença | Aviso do arquivo indexado |
|---|---|---|
| @ungap/structured-clone 1.4.0 | ISC | package/LICENSE, SHA-256 dc6d4961d8b6ee747231582ae9c53ce1d66bf76bc9f5a28f554c0e97210953bf |
| rxjs 7.8.2 | Apache-2.0 | package/LICENSE.txt, SHA-256 81c407ac717813b0e3795402960e04003c7bba8ba59b621624707028531c9ade |
| tslib 2.9.1 | 0BSD | package/LICENSE.txt, SHA-256 210b19e543130388c68654b7497e967119ce17145f66ab7d85688fbd70f08751 |

Para a ferramenta esbuild, a revisão da [#567](https://github.com/croquete1/BioLab-Workbench/pull/567) encontrou referências Go em ambos os binários. Os avisos Go e x/sys Linux constam de [VIEWER.md](VIEWER.md#f011--componentes-nativos-do-perfil-sass-direto). São dependências da ferramenta de construção. Se o produto continuar a distribuir só JS/CSS, estas ferramentas não fazem parte do artefacto final. Se distribuir ferramentas ou caches, deve incluir os avisos aplicáveis. Manter a distribuição BioLab suspensa até fixar composição completa, confirmar os avisos transitivos e obter aprovação documental no SHA desta revisão. Este inventário não é parecer jurídico.

## Textos de aviso do perfil Mol*

Revisão técnica por agente — não independente. Base `103a8986eca38a058c4edf79b4579a2b28ca6dd7`, reserva [#7](https://github.com/croquete1/BioLab-Workbench/issues/7). Consulta documental em 2026-12-23.

Os 78 pacotes atribuídos no índice têm 78 referências a avisos e 26 conteúdos SHA-256 distintos. [NOTICES.md](NOTICES.md#mol-5140--avisos-dos-componentes-atribuídos-ao-perfil-jscss) indexa os 26 ficheiros que preservam os bytes completos, agrupa os 78 pacotes por digest e regista os caminhos dos avisos nos tarballs. A regra `.gitattributes` do diretório impede a normalização de linhas e preserva os hashes. Para cada conteúdo, um tarball npm representativo foi conferido pelo tamanho e SRI do índice, identidade e versão em `package.json`, caminho regular e SHA-256 exato dos bytes do aviso. Nenhum pacote foi instalado, importado ou executado.

Os 120 caminhos restantes do lock não estão atribuídos ao perfil. Trinta não têm um ficheiro separado de aviso no inventário: 26 variantes `@esbuild`, duas variantes `sass-embedded` para plataforma desconhecida, `@bufbuild/protobuf` e `varint`. O analisador [f01_viewer.py](../../scripts/f01_viewer.py) recusa um metafile que atribua a saída a um pacote sem mapeamento. Isso é um controlo fail-closed sobre o metafile fornecido; não prova a composição de uma compilação que não foi executada. As proveniências e os avisos das ferramentas de build também não demonstram inclusão ou ausência de código gerado.

O lote fecha a recuperação documental dos textos associados aos 78 pacotes atribuídos. Não fecha a revisão da composição efetiva, a cobertura de componentes gerados ou a elegibilidade de distribuição. A futura compilação tem de fornecer metafile e saídas autenticadas para essa decisão. Nenhuma distribuição ou execução foi autorizada.
