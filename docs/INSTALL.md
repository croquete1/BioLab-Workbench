# Instalação e desinstalação locais — Windows e Linux

Guia para preparar um checkout de desenvolvimento e removê-lo depois. Não existe ainda uma aplicação científica instalável nem um instalador; este guia não constitui release (F09.3/F12.1/F12.2 continuam abertos). Nada aqui descarrega motores, modelos ou datasets.

## O que é necessário

| Componente | Obrigatório para | Notas |
|---|---|---|
| Git | Obter o código | Qualquer versão atual. |
| Python 3.13 | Scripts, testes e pacotes | Série do CI. 3.14 e 3.15 também são testados por um job informativo do CI (não obrigatório para merge) e foram verificados localmente em Windows (STATUS.md). Sem pacotes adicionais. |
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

Alternativas não testadas: host MSVC com Build Tools, ou `RUSTUP_HOME`/`CARGO_HOME` num caminho só ASCII. Detalhes da observação em [CORE.md](CORE.md#toolchain-gnu-no-windows-com-caminho-de-perfil-não-ascii).

## Preparação da cache e trabalho offline

A partir da #122, o núcleo usa `winapi-util` apenas no Windows e as suas duas dependências transitivas, com versões e checksums fixados em `Cargo.lock` (ver [CORE.md](CORE.md)). `cargo fetch --locked` pode aceder ao registo de crates para preencher a cache, inclusive para alvos diferentes do host. É um passo explícito de preparação, não uma execução de tarefas científicas nem uma alteração do lockfile. Executá-lo apenas quando o acesso à rede for autorizado. Os comandos `cargo build`, `cargo test` e `cargo clippy` continuam com `--locked --offline`, como no CI. Num ambiente sem rede, a toolchain e a cache necessárias têm de estar disponíveis previamente; se faltarem, a preparação ou a compilação offline deve falhar, não remover `--locked` ou atualizar dependências para contornar o erro.

## Verificar a instalação

```sh
python scripts/check_roadmap.py
python -m unittest discover -s tests
python scripts/hardware_inventory.py | python scripts/hardware_summary.py
```

`check_roadmap.py` precisa de histórico Git completo; num clone superficial, executar `git fetch --unshallow` primeiro. Com Rust e a cache preparada conforme acima: `cargo build --locked --offline`, `cargo test --locked --offline` e `python -m unittest discover -s tests -p e2e_metadata.py`. Com browser: `python -m unittest discover -s tests -p e2e_demo_browser.py`.

## Desinstalar

Os scripts locais usam ficheiros temporários próprios e os destinos escolhidos pelo operador; a compilação cria `target/` no checkout. A preparação das ferramentas Rust pode ainda descarregar toolchains e dependências para `RUSTUP_HOME` e `CARGO_HOME`, habitualmente fora do checkout. Estas caches podem ser partilhadas com outros projetos.

1. Guardar primeiro os ficheiros que se queiram manter (por exemplo inventários ou pacotes gerados); são do utilizador e não estão no Git.
2. Apagar a pasta do checkout.
3. Rust, só se foi instalado para este projeto e não é usado noutro: `rustup self uninstall` remove o rustup, as toolchains e `.cargo\bin` do PATH. Não remover se outros projetos o usam. Não apagar indiscriminadamente `CARGO_HOME` ou `RUSTUP_HOME`: podem conter ferramentas, caches e configuração de outros projetos.
4. Python, Git e browsers são ferramentas gerais do sistema; o projeto não os altera.
