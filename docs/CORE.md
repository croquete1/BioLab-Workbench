# Núcleo Rust — contrato preliminar de referência

Referências e manifestos do núcleo. Os adaptadores estão em [ADAPTERS.md](ADAPTERS.md), a fila e o diretório de trabalho em [QUEUE.md](QUEUE.md) e a decisão de arquitetura em [ADR-001.md](ADR-001.md).

## Âmbito
Protótipo isolado da F02.1 que implementa a opção B aprovada no ADR-001: núcleo Rust mínimo. A decisão de arquitetura não conclui, por si só, a aceitação da F01.3 nem seleciona adaptadores. Não importa nem executa motores, modelos ou datasets. Regista tarefas numa fila persistente ([QUEUE.md](QUEUE.md)), mas não as executa nem gere recursos, permissões ou decisões científicas.

## Contrato v1
- Versão de referência: exatamente `1`.
- Identificador: 1–64 bytes ASCII, minúsculas, dígitos e hífen, início/fim alfanumérico; não é caminho de ficheiro.
- SHA-256: exatamente 64 caracteres hexadecimais minúsculos; o marcador composto apenas por zeros é rejeitado. A validação não calcula o digest nem comprova a existência do conteúdo.
- Erros explícitos: versão, identificador ou digest inválido. Os erros de manifesto e comparação preservam a causa tipificada através de std::error::Error::source, distinguindo o lado afetado, a linha e a causa de referência sem incluir a entrada nos diagnósticos. Nenhuma aprovação ou execução decorre da validação.

## Utilização (fixture sem significado biológico)

Num checkout novo, preparar primeiro a toolchain e a cache com `cargo fetch --locked`, quando a rede estiver autorizada. Ver [INSTALL.md](INSTALL.md). Com os componentes disponíveis, executar offline:

```sh
cargo run --locked --offline -- check-reference 1 fixture-1 abcdef0123456789abcdef0123456789abcdef0123456789abcdef0123456789
```

Uma referência com formato válido devolve código 0 e um objeto JSON com `format_valid: true`, `content_verified: false` e `review_verified: false`. Entrada inválida devolve código 2 quando o diagnóstico no stderr é escrito e sincronizado por flush com sucesso. Uma falha de transporte na leitura, escrita ou flush (stdout ou stderr) devolve código 1, sem repetir o diagnóstico. Os testes unitários exercitam falhas de escrita e flush do diagnóstico e falhas de transporte na descrição da fila. Em caso de falha de escrita, podem existir bytes parciais no destino; consumir a resposta apenas se o código de saída for 0. Não lê ficheiros, não acede à rede nem interpreta comandos externos.

## Manifestos de referências (v1)

O comando `check-manifest 1` recebe TSV por stdin: identificador, tabulação e SHA-256, uma referência por linha. Aceita LF e CRLF, com ou sem terminador final. Não admite cabeçalho, linhas vazias, campos adicionais ou identificadores repetidos, mesmo com digest igual. Limites: 65 536 bytes e 256 referências. A biblioteca valida o conjunto integral antes de devolver resultados; a CLI devolve contagem e mantém `content_verified` e `review_verified` falsos. Em caso de erro, não imprime sucesso parcial; os diagnósticos de linha não incluem dados fornecidos. Não lê ficheiros por caminho nem acede à rede. Uma falha de leitura após um prefixo válido continua a devolver código 1 sem resposta de sucesso. A entrada requer EOF (ou atingir o limite); não é um protocolo de execução de tarefas.

## Descrição de manifestos (v1)

O comando `describe-manifest 1` aceita exatamente o mesmo TSV e limites de `check-manifest 1`. A resposta JSON inclui as referências declaradas (identificador e SHA-256), na ordem de entrada, além da contagem. Não modifica a saída de `check-manifest`. A descrição só é produzida depois da validação integral; uma linha inválida, uma versão desconhecida ou um limite excedido não publicam referências parciais. O código de saída e o contrato de I/O são os mesmos: consumir apenas após saída 0. Os campos são serializados a partir dos tipos canónicos validados, não do texto bruto.

Exemplo com fixture sem significado biológico (o TSV entra por stdin):

```text
fixture-1	abcdef0123456789abcdef0123456789abcdef0123456789abcdef0123456789
```

```sh
biolab-core describe-manifest 1
```

```json
{"schema_version":1,"format_valid":true,"reference_count":1,"references":[{"identifier":"fixture-1","sha256":"abcdef0123456789abcdef0123456789abcdef0123456789abcdef0123456789"}],"content_verified":false,"review_verified":false}
```

A apresentação de digests declarados não calcula hashes, não lê ficheiros associados, não confere autorização, não inicia tarefas nem valida resultados. Frente preparatória #11, no âmbito do ROADMAP 0.3. F02.1 continua aberta.

## Comparação de manifestos (v1)

`compare-manifests 1` recebe dois manifestos TSV em stdin, separados por uma linha composta exclusivamente por `---` (LF ou CRLF). Ambos têm de cumprir integralmente o contrato de manifesto; não admite secções vazias. O limite total é 131 077 bytes, mantendo os limites individuais. O resultado distingue referências adicionadas, removidas, alteradas (mesmo identificador, digest diferente) e inalteradas. A ordem das linhas não afeta as contagens. Após validar ambos os manifestos, o núcleo ordena as referências emprestadas in-place e percorre a união em ordem canónica, sem árvore temporária de comparação nem segunda ordenação dos detalhes próprios. A descrição conjunta mantém a ordem de origem do manifesto atual. A fusão compara a ordem uma vez por par enquanto ambos os lados têm entradas; conta e percorre as caudas separadamente. A descrição reserva espaço inicial para o maior dos dois manifestos (limite inferior da união), evitando crescimento desde zero, sem garantir menor pico de memória em todos os casos. Os testes cobrem as 36 combinações de permutações de três referências por lado, a união máxima e os 4096 pares de subconjuntos de seis identificadores, incluindo caudas e fatias internas vazias; o contrato público continua a recusar manifestos vazios. Ganhos reais de tempo e memória por medir. Não infere identidade de conteúdo a partir de identificadores diferentes. Nenhum resultado é emitido quando qualquer secção é inválida. A comparação é de metadados declarados, não de ficheiros, conteúdo, integridade ou revisão; mantém ambos os indicadores de verificação falsos.

## Detalhes da comparação (v1)

`describe-comparison 1` usa o transporte e limites de `compare-manifests 1`. Além das quatro contagens, devolve `entries`: uma entrada por identidade da união dos manifestos (máximo 512), ordenada lexicograficamente pelo identificador canónico, independentemente da ordem de entrada. Cada entrada inclui `identifier`, `state` (`added`, `removed`, `changed`, `unchanged`), `previous_sha256` e `current_sha256`. Um digest ausente é `null`, não um hash nulo ou igual. A classificação é partilhada com o comando de contagens, cuja resposta permanece inalterada. A entrada é validada integralmente antes de construir o relatório; a saída mantém `content_verified` e `review_verified` falsos. Consumir apenas após código 0. Não lê nem compara conteúdo, não calcula hashes, não autoriza operações; preparação técnica F02.1 ainda aberta.

## Descrição conjunta dos manifestos (v1)

`describe-pair 1` recebe o mesmo documento TSV separado por `---` e os mesmos limites de `describe-comparison 1`. Produz um objeto JSON com `schema_version: 1`, `references` (resposta de `describe-manifest 1` para o lado atual, conservando a ordem original) e `comparison` (resposta de `describe-comparison 1`, ordenada canonicamente). Ambos os objetos derivam da mesma leitura e validação integral; não se relê nem se reconstrói o manifesto atual a partir da ordenação das diferenças. Os comandos anteriores conservam os seus contratos. Erro em qualquer lado devolve código 2 e stdout vazio; falhas de transporte devolvem 1. Consumir apenas após código 0. Não calcula hashes, não lê ficheiros associados, não confere autorização nem constitui verificação científica. Ver METADATA.md para compor o envelope A2.

## Propriedades de forma canónica (regressão por mutação)

`tests/canonical_properties.rs` gera, em cada parser de texto do núcleo, 20 000 variantes de uma entrada válida, com substituições, inserções, remoções e truncagens. Usa um gerador determinístico com semente fixa, por isso não há dependências nem resultados variáveis no CI. Verifica estas propriedades:

- **Mensagens de adaptador:** um pedido ou uma resposta aceites são byte a byte iguais à serialização canónica do resultado (`encode_request`, `encode_response`).
- **Descritor de adaptador e manifesto:** uma entrada aceite é igual à forma canónica do resultado, depois de normalizar só o que o contrato admite (CRLF e LF final opcional).
- **Manifesto:** `count_manifest` e `parse_manifest` aceitam e recusam exatamente as mesmas entradas, com a mesma contagem.
- **Comparação:** `compare_document`, `describe_document` e `describe_pair` aceitam e recusam as mesmas entradas, com as mesmas contagens, e o número de entradas descritas é igual à soma das contagens.
- **Fila:** um documento aceite por `parse_document` é byte a byte a serialização canónica das tarefas. Numa em cada 20 variantes aceites (contadas entre as aceites), o documento é gravado e aberto. `Queue::open` tem de devolver as tarefas com `running` passado a `interrupted`, e os bytes persistidos têm de ser a serialização desse resultado. Depois de uma segunda abertura, os bytes persistidos ficam inalterados (o teste compara conteúdo, não observa se houve escritas ou renomeações idênticas). Na fixture sem `running`, os bytes persistidos são os gravados. Como as mutações não conseguem formar `running`, há uma segunda fixture com uma tarefa `running` para exercitar a recuperação. Cada fixture recebe 20 000 variantes (40 000 no total para a fila). Os dois testes exigem pelo menos uma abertura, e o segundo exige pelo menos uma recuperação.
- **Diretório temporário dos testes:** o guarda cria um nome exclusivo com `create_dir`, tenta o candidato seguinte em `AlreadyExists` e só remove o que criou. Nunca apaga um caminho preexistente. A regressão trabalha dentro de um diretório pai adquirido pelo mesmo guarda, com um candidato preexistente e uma sentinela preservada, e com limpeza em pânico; se uma asserção falhar, o pai remove tudo. O guarda não protege contra outro processo que apague ou substitua o diretório depois de criado: é um diretório de teste, não uma fronteira de segurança.

Nenhuma entrada pode provocar pânico. Os testes também confirmam que as mutações produzem variantes aceites, e não só recusas. Uma execução local com 1 000 000 de variantes por propriedade passou sem falhas. As mutações são locais e não provam a ausência de erros; verificam as propriedades nas variantes exercitadas.

## Serialização das descrições — redução de alocações temporárias

Os três comandos de descrição constroem a resposta JSON diretamente num buffer `String` após validação integral. A descrição conjunta acrescenta ambos os objetos ao mesmo buffer, sem materializar uma resposta JSON separada para cada lado, vetor de strings por entrada, concatenação intermédia ou strings de digests. O transporte continua a receber a resposta integral antes da escrita; limites, ordem, códigos de saída, campos e bytes do contrato v1 mantêm-se. Esta alteração elimina estruturas temporárias identificadas por inspeção do código; não constitui medição de tempo ou memória, nem otimização de um motor científico.

Dois novos testes confrontam os bytes completos dos três comandos com expectativas independentes: quatro estados numa fixture pequena e união máxima de 512 diferenças/256 referências com identificadores de 64 caracteres e ordens distintas. As provas de I/O e integração Rust/Python anteriores continuam obrigatórias. CI do SHA correspondente exigido; sem dependências adicionais ou execução científica.

## Validação e comparação — referências emprestadas

O parser aplica uma única validação canónica a todas as representações. `check-reference` e `check-adapter` usam as funções públicas `validate_reference` e `validate_descriptor`, sem materializar identificadores ou digests próprios; as APIs de descrição continuam a produzir tipos próprios com o mesmo validador. A CLI de referência não cria um vetor auxiliar de argumentos. `describe-queue` distingue argumentos com codificação inválida de versões não suportadas, tal como os restantes comandos, antes de ler stdin. Não há alteração de limites, formato, autorização ou prova científica; ganho temporal por medir. `check-manifest` conta referências sem criar strings próprias por linha. Enquanto os identificadores forem estritamente crescentes, a deteção de duplicados usa apenas o anterior, sem alocar uma árvore auxiliar. Na primeira inversão, indexa uma única vez o prefixo já validado e mantém a deteção de duplicados em qualquer ordem, incluindo a primeira linha duplicada e a precedência dos erros. O caminho desordenado tem o custo adicional de reler esse prefixo limitado a 256 referências; não altera a ordem de saída nem os limites. Ganhos temporais e custo efetivo do fallback por medir com o mesmo protocolo. As comparações usam fatias da entrada UTF-8 validada para ambos os manifestos. Apenas os resultados públicos que necessitam de posse (descrição de referências e detalhes das diferenças) materializam strings; `describe-pair` conserva a ordem do manifesto atual. A API pública anterior, os limites, a precedência e cadeia de erros e a serialização permanecem iguais. A redução de cópias é estrutural; não foi medido tempo, número efetivo de alocações ou pico de memória. Não é uma otimização de cálculo científico.

## Validação
Toolchain de desenvolvimento fixada em 1.100.1 (release estável de 2026-11-27). Por aprovação explícita do proprietário na #156, Cargo.toml passa a declarar `rust-version = "1.89"`, primeira versão estável com File::try_lock. A matriz candidata usa 1.89.0, 1.90.0 (versão intermédia; não existe release 1.89.1) e 1.100.1. Mantém os três conjuntos de build/testes Windows/Ubuntu, Clippy, formatação, provas Python e os nomes dos checks existentes. A alteração substitui o contrato de compatibilidade 1.85, não reutiliza resultados antigos. Cargo.lock e dependências mantêm-se. A instalação de toolchains e cargo fetch --locked podem necessitar de rede; as validações usam --locked --offline. A prova de compatibilidade do novo mínimo requer o CI do SHA candidato.

A [#32](https://github.com/croquete1/BioLab-Workbench/pull/32) validou 1.100.1 e 1.85.1 ([pré-merge 48093297530](https://github.com/croquete1/BioLab-Workbench/actions/runs/48093297530), [pós-merge 48094361840](https://github.com/croquete1/BioLab-Workbench/actions/runs/48094361840), 4/4 PASS). A [#38](https://github.com/croquete1/BioLab-Workbench/pull/38) acrescentou e comprovou a versão mínima 1.85.0: HEAD `27e9914a473cd25f7f8889a95f32e102cbe2a794`, [CI pré-merge 48100368101](https://github.com/croquete1/BioLab-Workbench/actions/runs/48100368101); merge `c5a2d33812e2d30f413629640571f8fb3c1e71c1`, [CI pós-merge 48100850319](https://github.com/croquete1/BioLab-Workbench/actions/runs/48100850319). Ambos 4/4 PASS. Nos logs de cada execução, 44 testes em cada combinação de SO e versão (264 execuções, não testes únicos), build nas três versões e fmt/Clippy na toolchain atual. A prova refere-se aos SHAs identificados; não equivale a uma auditoria de vulnerabilidades nem fecha F02.1.

```sh
# Preparação inicial, apenas se o acesso à rede estiver autorizado:
cargo fetch --locked
cargo fmt --all -- --check
cargo clippy --locked --offline --all-targets -- -D warnings
cargo build --locked --offline
cargo test --locked --offline
rustc +1.90.0 --version
cargo +1.90.0 build --locked --offline
cargo +1.90.0 test --locked --offline
rustc +1.89.0 --version
cargo +1.89.0 build --locked --offline
cargo +1.89.0 test --locked --offline
```

As versões de compatibilidade atuais requerem instalação prévia via `rustup toolchain install 1.90.0 --profile minimal` e `rustup toolchain install 1.89.0 --profile minimal`. O mínimo exato 1.89.0 foi publicado em 2025-08-07 e estabiliza [File::try_lock](https://doc.rust-lang.org/std/fs/struct.File.html#method.try_lock). As provas históricas de 1.85 acima permanecem evidência dos SHAs anteriores, não de compatibilidade da nova implementação. Não prometer melhoria de tempo com a alteração de toolchain.

CI do contrato inicial, commit a2a2b4de9585769a371d6cd59fd639ffe18091aa: [47918923270](https://github.com/croquete1/BioLab-Workbench/actions/runs/47918923270), quatro jobs aprovados, incluindo fmt, Clippy, build e testes Rust em Windows e Ubuntu. O ambiente desta sessão não disponibiliza cargo/rustc; a validação de manifestos passou nos quatro jobs do [run 47919950241](https://github.com/croquete1/BioLab-Workbench/actions/runs/47919950241), commit e72ff4d. A comparação de manifestos passou nos quatro jobs do [run 47920888496](https://github.com/croquete1/BioLab-Workbench/actions/runs/47920888496), commit 483eaf5. A consolidação do tratamento de I/O passou no [run 47921806448](https://github.com/croquete1/BioLab-Workbench/actions/runs/47921806448), commit 1e249c9, com 40 testes Rust aprovados em cada SO, incluindo leitura/escrita/flush e argumentos inválidos. Validação local Rust NOT_RUN. A validação conjunta com o diagnóstico Python e o validador de proveniência passou no [CI 47933602714](https://github.com/croquete1/BioLab-Workbench/actions/runs/47933602714), SHA 6f955e3721d1b076de6e4178a79b6d924714bb15: 40 testes Rust por SO, fmt, Clippy e build aprovados. A prova refere-se a esse SHA; o CI do lote documental é independente. F02.1 permanece aberta: faltam contrato de adaptador, integração do inventário, decisão arquitetural, gates anteriores, revisão independente e validação pós-merge.

Lote F02.1 — cadeia de erros da biblioteca e falhas de transporte: quatro regressões acrescentadas, incluindo ambas as origens da comparação, codificação inválida e falha após prefixo válido. A interface de comandos, versão 1, limites e indicadores de verificação não mudam. CI do primeiro SHA falhou em formatação; a correção `58f4276` passou nos quatro jobs do [run 48054891373](https://github.com/croquete1/BioLab-Workbench/actions/runs/48054891373). Compilador Rust indisponível localmente.

CI do primeiro SHA do lote `ba7a3ac` ([48054694787](https://github.com/croquete1/BioLab-Workbench/actions/runs/48054694787)): fmt falhou nos dois SO antes dos restantes gates Rust. Corrigidas as duas diferenças de formatação indicadas nos logs; o novo SHA requer validação própria.
