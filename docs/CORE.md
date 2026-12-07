# Núcleo Rust — contrato preliminar de referência

## Âmbito
Protótipo isolado da F02.1 para comparar a viabilidade de um núcleo Rust mínimo. Não é uma decisão final da F01.3. Não importa nem executa adaptadores, motores, modelos ou datasets. Não gere filas, recursos, permissões nem decisões científicas.

## Contrato v1
- Versão de referência: exatamente `1`.
- Identificador: 1–64 bytes ASCII, minúsculas, dígitos e hífen, início/fim alfanumérico; não é caminho de ficheiro.
- SHA-256: exatamente 64 caracteres hexadecimais minúsculos; o marcador composto apenas por zeros é rejeitado. A validação não calcula o digest nem comprova a existência do conteúdo.
- Erros explícitos: versão, identificador ou digest inválido. Nenhuma aprovação ou execução decorre da validação.

## Utilização (fixture sem significado biológico)

```sh
cargo run --locked --offline -- check-reference 1 fixture-1 abcdef0123456789abcdef0123456789abcdef0123456789abcdef0123456789
```

Uma referência com formato válido devolve código 0 e um objeto JSON com `format_valid: true`, `content_verified: false` e `review_verified: false`. Entrada inválida devolve código 2 e diagnóstico no stderr. Não lê ficheiros, não acede à rede nem interpreta comandos externos.

## Validação
Toolchain 1.85.1, escolhida como referência reproduzível do protótipo; nenhuma crate de terceiros. O workflow existente é ampliado com job Rust independente em Windows e Ubuntu. A instalação da toolchain pode necessitar de rede; build, lint e testes Cargo são offline.

```sh
cargo fmt --all -- --check
cargo clippy --locked --offline --all-targets -- -D warnings
cargo build --locked --offline
cargo test --locked --offline
```

O ambiente desta sessão não disponibiliza cargo/rustc; build e testes locais NOT_RUN. O CI do commit publicado constitui a primeira validação executável. F02.1 permanece aberta: faltam contrato de adaptador, integração do inventário, decisão arquitetural, gates anteriores, revisão independente e validação pós-merge.
