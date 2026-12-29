# Compilar e testar em Linux com dois processadores virtuais

Este [perfil opcional de Cargo](../scripts/ci/cargo-local-linux.toml) destina-se ao executor local descartável, com dois processadores virtuais, 2 GiB de RAM e diretório de compilação privado. A configuração permite dois trabalhos em paralelo. Os perfis `dev` e `test` conservam o ficheiro e a linha nos diagnósticos. Para inspecionar variáveis no depurador, repita a execução sem este perfil.

## Ativação numa execução

Prepare o mesmo contentor Linux sem rede, utilizador sem privilégios, cache validada, revisão conferida e limites de recursos habituais. Use uma pasta `/work/cargo` nova e exclusiva do contentor. O diretório de compilação também tem de ser novo. Se a máquina não tiver memória disponível, mantenha a configuração habitual.

Confirme que a imagem disponibiliza o Python da validação como `python3` e `python`. O executor da bateria usa o primeiro nome e os testes de integração de processos chamam o segundo. Se faltar algum, corrija a imagem descartável antes de medir. Não altere o Python do sistema anfitrião.

Na raiz do checkout verificado, execute este bloco antes da bateria. Nunca instale a configuração na pasta pessoal do programador nem a reutilize para uma release.

```sh
set -eu
test "$CARGO_HOME" = /work/cargo
test "$CARGO_TARGET_DIR" = /work/build
test -d "$CARGO_HOME"
test ! -L "$CARGO_HOME"
test ! -e "$CARGO_HOME/config"
test ! -L "$CARGO_HOME/config"
test ! -e "$CARGO_HOME/config.toml"
test ! -L "$CARGO_HOME/config.toml"
test ! -e "$CARGO_TARGET_DIR"
test ! -L "$CARGO_TARGET_DIR"
(umask 077; set -C; cat scripts/ci/cargo-local-linux.toml > "$CARGO_HOME/config.toml")
export CARGO_HOME CARGO_TARGET_DIR
export CARGO_NET_OFFLINE=true RUSTUP_AUTO_INSTALL=0 CARGO_INCREMENTAL=0
export CARGO_BUILD_JOBS=2
```

O executor anterior definia `CARGO_BUILD_JOBS=1`. O valor no ambiente tem precedência sobre o ficheiro. Os processos que relançam Cargo devem conservar `CARGO_HOME` e `CARGO_TARGET_DIR` para lerem os mesmos perfis e reutilizarem os artefactos da execução. Mantenha os restantes parâmetros, filtros, provas de isolamento e limites de tempo da bateria original.

## Verificação

Compare execuções alternadas da mesma revisão em contentores novos, nas mesmas condições. Cronometre separadamente Clippy, a compilação, a execução dos testes e o tempo total. Registe a ocupação do diretório de compilação, o máximo de memória e os eventos de falta de memória do contentor. Confirme a identidade dos alvos, os testes executados e as omissões permitidas.

```sh
cargo +1.100.1 clippy --locked --offline --all-targets -- -D warnings -D clippy::incompatible_msrv
cargo +1.100.1 build --locked --offline
python3 -B -m scripts.run_ci_rust --toolchain 1.100.1
```

Estes comandos exercitam o percurso Rust comum. Na F02, preserve o supervisor, as provas de quota e a bateria de integração previstos na revisão em teste. As medições de compilação isoladas não substituem a execução dessas provas.

## Reversão

Descarte o contentor e execute a bateria normal com outro diretório privado, sem o bloco de ativação. O manifesto, o lockfile, os perfis de release e a configuração pessoal permanecem inalterados.

Consulte as referências do Cargo sobre [configuração e precedência](https://doc.rust-lang.org/cargo/reference/config.html) e [símbolos de depuração](https://doc.rust-lang.org/cargo/reference/profiles.html#debug).
