# Instalação e desinstalação locais — Windows e Linux

Guia para preparar um checkout de desenvolvimento e removê-lo depois. Não existe ainda uma aplicação científica instalável nem um instalador; este guia não constitui release (F09.3/F12.1/F12.2 continuam abertos). Nada aqui descarrega motores, modelos ou datasets.

## O que é necessário

| Componente | Obrigatório para | Notas |
|---|---|---|
| Git | Obter o código | Qualquer versão atual. |
| Python 3.13 | Scripts, testes e pacotes | Série do CI. 3.14 e 3.15 também são testados por um job informativo do CI (não obrigatório para merge) e foram verificados localmente em Windows (STATUS.md). Sem pacotes adicionais. |
| Rust 1.100.1 | Núcleo Rust (`cargo`) e `e2e_metadata.py` | Fixado em `rust-toolchain.toml`; o `rustup` instala-o ao entrar no checkout. Opcional para os scripts Python. |
| Chrome/Chromium ou Microsoft Edge | `e2e_demo_browser.py` | Usa o browser já existente; Chrome tem prioridade, Edge é alternativa. Opcional. |
| nvidia-smi | `nvidia_inventory.py` | Vem com o driver NVIDIA; não instalar drivers só para o projeto. |

## Linux

```sh
git clone https://github.com/croquete1/BioLab-Workbench.git
cd BioLab-Workbench
python3 --version
# Rust opcional: instalador oficial em https://rustup.rs (não executado por estes scripts)
cargo test --locked --offline
```

## Windows

1. Instalar Git e Python a partir das fontes oficiais. Abrir `cmd.exe` (ou usar a redireção indicada no README para PowerShell).
2. `git clone https://github.com/croquete1/BioLab-Workbench.git` e `cd BioLab-Workbench`.
3. Rust opcional: obter `rustup-init.exe` em https://rustup.rs e confirmar o SHA-256 publicado ao lado do ficheiro antes de o executar.
   - Com Visual Studio Build Tools (componente C++): host MSVC por defeito, igual ao CI.
   - Sem Build Tools: `rustup-init.exe -y --profile minimal --default-host x86_64-pc-windows-gnu --default-toolchain 1.100.1` (toolchain GNU autossuficiente).
4. Usar `set RUSTUP_AUTO_INSTALL=0` quando não se pretende que o rustup descarregue componentes automaticamente.

### Problema conhecido: toolchain GNU e caminho de perfil não ASCII

Se o caminho do perfil do utilizador tiver caracteres não ASCII (por exemplo, acentos) e for usado o host GNU, a ligação em perfil debug pode falhar com `linking with x86_64-w64-mingw32-gcc failed` e `ld: cannot find …crt2.o`. O perfil release não foi afetado. Contorno local, sem alterar o repositório, no mesmo `cmd.exe`:

```bat
set CARGO_INCREMENTAL=0
set CARGO_PROFILE_DEV_CODEGEN_UNITS=1
set CARGO_PROFILE_TEST_CODEGEN_UNITS=1
cargo test --locked --offline
```

Alternativas não testadas: host MSVC com Build Tools, ou `RUSTUP_HOME`/`CARGO_HOME` num caminho só ASCII. Detalhes da observação em [CORE.md](CORE.md#toolchain-gnu-no-windows-com-caminho-de-perfil-não-ascii).

## Verificar a instalação

```sh
python scripts/check_roadmap.py
python -m unittest discover -s tests
python scripts/hardware_inventory.py | python scripts/hardware_summary.py
```

`check_roadmap.py` precisa de histórico Git completo; num clone superficial, executar `git fetch --unshallow` primeiro. Com Rust: `cargo build --locked --offline`, `cargo test --locked --offline` e `python -m unittest discover -s tests -p e2e_metadata.py`. Com browser: `python -m unittest discover -s tests -p e2e_demo_browser.py`.

## Desinstalar

O projeto não escreve fora do checkout, exceto ficheiros temporários próprios que remove no fim, e o diretório `target/` dentro do checkout quando se compila Rust.

1. Guardar primeiro os ficheiros que se queiram manter (por exemplo inventários ou pacotes gerados); são do utilizador e não estão no Git.
2. Apagar a pasta do checkout.
3. Rust, só se foi instalado para este projeto e não é usado noutro: `rustup self uninstall` remove o rustup, as toolchains e `.cargo\bin` do PATH. Não remover se outros projetos o usam.
4. Python, Git e browsers são ferramentas gerais do sistema; o projeto não os altera.
