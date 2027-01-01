# Instalação e desinstalação locais — Windows e Linux

Guia para preparar um checkout de desenvolvimento e removê-lo depois. Não existe ainda uma aplicação científica instalável nem um instalador; este guia não constitui release (F09.3/F12.1/F12.2 continuam abertos). Nada aqui descarrega motores, modelos ou datasets.

## O que é necessário

| Componente | Obrigatório para | Notas |
|---|---|---|
| Git | Obter o código | Qualquer versão atual. |
| Python 3.13 | Scripts, testes e pacotes | Série do CI. 3.14 e 3.15 também são testados por um job informativo do CI (não obrigatório para merge) e foram verificados localmente em Windows ([HISTORICO.md](HISTORICO.md)). Sem pacotes adicionais. |
| Rust 1.100.1 | Núcleo Rust (`cargo`) e `e2e_metadata.py` | Fixado em `rust-toolchain.toml`; o `rustup` instala-o ao entrar no checkout. Requer preparação prévia da cache Cargo num ambiente novo. Opcional para os scripts Python. |
| Chrome/Chromium ou Microsoft Edge | `e2e_demo_browser.py` | Usa o browser já existente; Chrome tem prioridade, Edge é alternativa. Opcional. |
| nvidia-smi | `nvidia_inventory.py` | Vem com o driver NVIDIA; não instalar drivers só para o projeto. |

## Linux

```sh
git clone https://github.com/croquete1/BioLab-Workbench.git
cd BioLab-Workbench
python3 --version
# Rust opcional: instalador oficial em https://rustup.rs (não executado por estes scripts)
# Com Rust instalado, preparar a cache antes dos testes offline:
cargo fetch --locked
cargo test --locked --offline
```

## Windows

1. Instalar Git e Python a partir das fontes oficiais. Abrir `cmd.exe` (ou usar a redireção indicada no README para PowerShell).
2. `git clone https://github.com/croquete1/BioLab-Workbench.git` e `cd BioLab-Workbench`.
3. Rust opcional: obter `rustup-init.exe` em https://rustup.rs e confirmar o SHA-256 publicado ao lado do ficheiro antes de o executar.
   - Com Visual Studio Build Tools (componente C++): host MSVC por defeito, igual ao CI.
   - Sem Build Tools: `rustup-init.exe -y --profile minimal --default-host x86_64-pc-windows-gnu --default-toolchain 1.100.1` (toolchain GNU autossuficiente).
4. Usar `set RUSTUP_AUTO_INSTALL=0` quando não se pretende que o rustup descarregue componentes automaticamente.
5. Com a toolchain instalada, executar `cargo fetch --locked` para preparar as dependências antes de compilar ou testar offline.

### Problema conhecido: toolchain GNU e caminho de perfil não ASCII

Se o caminho do perfil do utilizador tiver caracteres não ASCII (por exemplo, acentos) e for usado o host GNU, a ligação em perfil debug pode falhar com `linking with x86_64-w64-mingw32-gcc failed` e `ld: cannot find …crt2.o`. O perfil release não foi afetado. Contorno local, sem alterar o repositório, no mesmo `cmd.exe`:

```bat
set CARGO_INCREMENTAL=0
set CARGO_PROFILE_DEV_CODEGEN_UNITS=1
set CARGO_PROFILE_TEST_CODEGEN_UNITS=1
cargo test --locked --offline
```

Alternativas não testadas: host MSVC com Build Tools, ou `RUSTUP_HOME`/`CARGO_HOME` num caminho só ASCII. Detalhes da observação em [HISTORICO.md](HISTORICO.md#toolchain-gnu-no-windows-com-caminho-de-perfil-não-ascii).

## Preparação da cache e trabalho offline

A partir da #122, o núcleo usa `winapi-util` apenas no Windows e as suas duas dependências transitivas, com versões e checksums fixados em `Cargo.lock` (ver [QUEUE.md](QUEUE.md#diretório-de-trabalho-exclusivo-por-tarefa-f023-proposta)). `cargo fetch --locked` pode aceder ao registo de crates para preencher a cache, inclusive para alvos diferentes do host. É um passo explícito de preparação, não uma execução de tarefas científicas nem uma alteração do lockfile. Executá-lo apenas quando o acesso à rede for autorizado. Os comandos `cargo build`, `cargo test` e `cargo clippy` continuam com `--locked --offline`, como no CI. Num ambiente sem rede, a toolchain e a cache necessárias têm de estar disponíveis previamente; se faltarem, a preparação ou a compilação offline deve falhar, não remover `--locked` ou atualizar dependências para contornar o erro.

## Verificar a instalação

```sh
python scripts/check_roadmap.py
python -m unittest discover -s tests
python scripts/hardware_inventory.py | python scripts/hardware_summary.py
```

`check_roadmap.py` precisa de histórico Git completo; num clone superficial, executar `git fetch --unshallow` primeiro. Com Rust e a cache preparada conforme acima: `cargo build --locked --offline`, `cargo test --locked --offline` e `python -m unittest discover -s tests -p e2e_metadata.py`. Com browser: `python -m unittest discover -s tests -p e2e_demo_browser.py`.

## Pacote de fonte reproduzível (F12.2, preparação)

```sh
python scripts/release_source.py --commit HEAD --output pacote-fonte
```

Gera três ficheiros num diretório novo, que nunca substitui nem reutiliza um existente, mesmo vazio:

- `biolab-workbench-<versão>-<commit12>-fonte.zip`: os ficheiros do commit indicado, lidos dos objetos Git e não da árvore de trabalho, por isso alterações locais, ficheiros não versionados e conversões de fim de linha não entram. Inclui `BIOLAB-COMMIT.txt` com o SHA completo. Sem compressão, ordem fixa, data fixa (1980-01-01) e modos 0644/0755.
- `biolab-workbench-<versão>-<commit12>.cdx.json`: SBOM CycloneDX 1.6 sem carimbo temporal. Lista o pacote próprio (Apache-2.0) e as dependências fixadas no `Cargo.lock`, com versão, purl, SHA-256 do `.crate` e licença declarada, e o grafo de dependências. As licenças vêm de uma tabela revista no script (ver [QUEUE.md](QUEUE.md#diretório-de-trabalho-exclusivo-por-tarefa-f023-proposta), "Dependência Windows"). O `Cargo.lock` tem de coincidir bloco a bloco com a resolução revista (pacotes, fonte, checksums e arestas, incluindo a do pacote próprio), a mesma de `tests/test_dependency_lock.py`; qualquer alteração, mesmo só no grafo, faz o comando falhar até a tabela ser revista. A plataforma indicada (`windows`) só vale porque o `Cargo.toml` também é validado: sem dependências comuns, `winapi-util = "=0.1.11"` apenas em `[target.'cfg(windows)'.dependencies]` e sem `dev-dependencies`, `build-dependencies`, `patch`, `replace` nem `workspace`; qualquer outra declaração é recusada. A lista de componentes deriva do lockfile; o SBOM não valida a instalação nem cobre outras variantes de dependências. Os scripts Python só usam a biblioteca padrão.
- `SHA256SUMS`: hashes dos dois ficheiros anteriores. Sem `--output`, o comando só imprime estas linhas.

A publicação em disco exige uma pasta nova sob um diretório privado estável com suporte para ligações físicas. O publicador reserva o conjunto antes de criar a pasta. Cada ficheiro é escrito como `<nome>.parcial`, sincronizado e publicado por ligação exclusiva. Uma escrita curta continua e uma que não avança é erro. O último membro é `SHA256SUMS`. Verificar sempre o pacote completo antes de o usar.

Na atualização, conferir o limite de **32 MiB por membro** para `--output` e a [instalação protegida](WORKSPACE.md). Um pacote maior continua verificável segundo os limites do formato. A sua publicação fica bloqueada. Em erro de escrita ou quota o comando devolve 1 sem imprimir hashes. Tenta retirar apenas objetos próprios confirmados. Se restarem entradas, preservar a pasta para reconciliação e verificar o saldo antes de uma nova tentativa. A visibilidade do conjunto não é atómica.

Duas execuções no mesmo commit dão os mesmos bytes. O teste `tests/test_release_source.py` cria um repositório Git sintético com autor, datas e conteúdo fixos (incluindo CRLF e um ficheiro executável) e exige o mesmo commit e os mesmos hashes fixados no teste; como corre no CI em Windows e Linux, a igualdade entre os dois SO é verificada automaticamente. Também confirma que alterações na árvore de trabalho ou no índice, não commitadas, não mudam o pacote. Os hashes do commit real do checkout são impressos (`RELEASE_SOURCE`) só como informação.

O comando recusa ligações simbólicas, submódulos e caminhos que não se extraem iguais em Windows e Linux: fora de `[A-Za-z0-9_.-]`, componentes `.`/`..` ou terminados em ponto, nomes de dispositivo do Windows em qualquer diretório e com qualquer extensão (`CON`, `PRN`, `AUX`, `NUL`, `COM0`–`COM9`, `LPT0`–`LPT9`) e ficheiros ou diretórios que só diferem na capitalização, incluindo o `BIOLAB-COMMIT.txt` gerado. O git corre só sobre objetos locais: clones parciais (promisor) são recusados antes de ler qualquer árvore, e o subprocesso não pode usar transportes (`GIT_ALLOW_PROTOCOL` vazio, `protocol.allow=never`, `GIT_NO_LAZY_FETCH=1`) nem pedir credenciais, pelo que um objeto em falta faz o comando falhar em vez de o descarregar. Corre também com `--no-replace-objects` e sem variáveis `GIT_*` herdadas, para que `git replace` ou um `GIT_DIR` externo não façam o ZIP representar outro commit com o mesmo SHA no `BIOLAB-COMMIT.txt`; repositórios com `info/grafts` são recusados, tal como uma pasta cuja raiz Git não é ela própria (por exemplo, uma cópia do checkout dentro de outro repositório) e repositórios sem árvore de trabalho. O limite de 64 MiB é verificado pelos tamanhos declarados no Git antes de ler qualquer conteúdo e novamente no conteúdo devolvido. Cada blob é conferido pelo identificador Git SHA-1 (cabeçalho e bytes); uma resposta corrompida, truncada ou incoerente é uma falha operacional. Esta conferência não valida criptograficamente toda a árvore e o commit nem constitui autenticação ou limite de memória do subprocesso Git. Código 0 em sucesso, 2 para revisão inexistente ou commit/metadados não suportados, 1 para falhas de leitura, de escrita ou do git (git ausente, pasta que não é repositório, objeto em falta).

Limitações: não é uma release. Não compila nem inclui binários, não descarrega dependências, não assina e não prova autenticidade nem origem (os hashes podem ser recalculados por quem altere os ficheiros). Também não valida a instalação a partir do pacote. A F12.2 continua aberta.

### Conferir o pacote de fonte sem Git

```sh
python -m scripts.release_verify pacote-fonte
python -m scripts.release_verify pacote-fonte --commit <sha-completo>
```

O verificador lê apenas os três artefactos do diretório escolhido, sem extrair ou executar o ZIP e sem consultar Git ou rede. Exige nomes e SHA256SUMS canónicos, confere ambos os hashes, os caminhos e modos portáveis, o marcador de commit, o ZIP reproduzido byte a byte e o SBOM recalculado a partir dos manifestos contidos. Limites: SHA256SUMS 1 KiB, SBOM 64 KiB, ZIP 128 MiB, conteúdo de fonte 64 MiB e até 4096 ficheiros mais o marcador; cada caminho relativo tem até 1024 caracteres e 32 componentes, com até 255 caracteres por componente. O produtor aplica os mesmos limites, valida o nome próprio `biolab-core`, a licença `Apache-2.0` e a versão decimal canónica (três componentes de até dez algarismos, sem zeros iniciais) e recusa artefactos demasiado grandes antes de os publicar. Os limites de caminhos não garantem que qualquer diretório de destino seja suficientemente curto no Windows. Usar diretório e ficheiros locais estáveis, sem substituições concorrentes. Códigos: 0 coerente, 1 falha de leitura ou saída, 2 incoerência. A opção de commit confere apenas a declaração completa; os hashes não demonstram origem, assinatura ou equivalência aos objetos Git, nem a instalação. F12.2 permanece aberta.

## Desinstalar

Os scripts locais usam ficheiros temporários próprios e os destinos escolhidos pelo operador; a compilação cria `target/` no checkout. A preparação das ferramentas Rust pode ainda descarregar toolchains e dependências para `RUSTUP_HOME` e `CARGO_HOME`, habitualmente fora do checkout. Estas caches podem ser partilhadas com outros projetos.

1. Guardar primeiro os ficheiros que se queiram manter (por exemplo inventários ou pacotes gerados); são do utilizador e não estão no Git.
2. Apagar a pasta do checkout.
3. Rust, só se foi instalado para este projeto e não é usado noutro: `rustup self uninstall` remove o rustup, as toolchains e `.cargo\bin` do PATH. Não remover se outros projetos o usam. Não apagar indiscriminadamente `CARGO_HOME` ou `RUSTUP_HOME`: podem conter ferramentas, caches e configuração de outros projetos.
4. Python, Git e browsers são ferramentas gerais do sistema; o projeto não os altera.
