# Contribuir para o BioLab Workbench

## Antes de começar
Ler [AGENTS.md](AGENTS.md), [roadmap](docs/ROADMAP.md), [estado](docs/STATUS.md) e [engenharia](docs/ENGINEERING.md). Confirmar a main remota, a PR correspondente e as reservas existentes. Não duplicar trabalho nem alterar branches de terceiros. Para regressões, custos e critérios de suspensão do software, consultar o [plano de manutenção](docs/MANUTENCAO.md).

Este projeto ainda não tem uma release funcional de investigação. Contribuições desta etapa devem respeitar o âmbito documental e de software autorizado. Não incluir motores, modelos, datasets, dados pessoais ou alterações de permissões sem os gates aplicáveis. A licença original Apache-2.0 está autorizada; não presumir direitos de terceiros.

## Preparar uma alteração
1. Identificar a issue, o critério e o problema reproduzível. Registar SHA base, caminhos reservados, responsável e critérios de aceitação.
2. Criar uma branch para a issue. Agrupar correções da mesma causa-raiz; evitar PRs duplicadas ou alterações cosméticas sem benefício demonstrável.
3. Explicar invariantes, decisões e limitações nos comentários de código, em PT-PT quando adequado. Não repetir a instrução seguinte.
4. Adicionar regressões positivas e negativas para o comportamento alterado. Usar fixtures sintéticas de software, sem conteúdo biológico.
5. Executar os gates aplicáveis, indicados em [Validar localmente](#validar-localmente) e em [CORE.md](docs/CORE.md). Registar comando, ambiente, SHA e resultado; distinguir PASS, FAIL, NOT_RUN e BLOCKED_ENVIRONMENT.

## Validar localmente
Num checkout com histórico Git completo (`git fetch --unshallow` se o clone for superficial):

```sh
git fetch origin main
python scripts/check_roadmap.py
python scripts/check_upstreams.py
python -m unittest discover -s tests -v
cargo fetch --locked
cargo fmt --all -- --check
cargo clippy --locked --offline --all-targets -- -D warnings
cargo test --locked --offline
```

O CI repete a validação em Windows e Ubuntu. A aprovação do CI não substitui a revisão científica.

## Apresentar uma PR
Usar o [modelo de PR](.github/pull_request_template.md) com título específico, issue, critério, reserva, SHA base e HEAD, causa-raiz, alterações, evidências e limitações. Explicar o comportamento antes/depois; ligar cada teste ao caminho alterado e aos controlos positivos/negativos. Referenciar a issue; usar Closes apenas se a entrega a satisfizer realmente. Registar o resultado e ligação individual de cada um dos quatro jobs obrigatórios; distinguir Python por SO (aprovados, falhas e skips) e Rust por versão/SO, sem somar execuções repetidas como testes únicos. Indicar provas em falta e nunca apresentar resultados sintéticos como validação científica ou física.

Antes do merge: confirmar autorização, revisão independente quando exigida ou revisão técnica documentada no regime individual limitado de AGENTS.md, resolução de findings, base reconciliada e CI aprovado no HEAD exato. Depois do merge: confirmar CI do SHA integrado e reconciliar os critérios com a evidência na main. Uma PR verde não encerra automaticamente um critério.

## Atualizar o estado
Manter [STATUS.md](docs/STATUS.md) curto e atual: corrigir a linha que mudou em vez de acrescentar uma nova secção. Registar no topo de [HISTORICO.md](docs/HISTORICO.md) as provas e decisões que seja preciso conservar, uma única vez.

## Segurança
Para vulnerabilidades, consultar [SECURITY.md](SECURITY.md), sem divulgar detalhes sensíveis numa PR pública. Não incluir segredos, dados clínicos ou recursos sem direitos verificados. Limpar apenas os artefactos temporários da própria operação.
