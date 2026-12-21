# F01.1 — referências históricas dos arquivos npm

A [comparação ESM](F01-ESM.md) identifica os módulos adicionais a considerar nas duas variantes de RxJS e os limites das referências publicadas.

[Reserva](https://github.com/croquete1/BioLab-Workbench/issues/7#issuecomment-7918592083) na base 6d8d0518b36f80f969bd890e139bc21a2d367827. Revisão técnica por agente — não independente. Windows, 2026-12-21. Sem instalação ou execução dos pacotes.

## Evidência e alcance

Comparámos nome, versão e SHA-512 dos [arquivos antigos](F01-NPM-TOOLS.md) com 22 locks de terceiros. O GitHub indicou assinatura de commit válida e verified_at anterior a 2025-01-29 em todos os casos. O [índice](f01-npm-history.json) fixa por repositório o commit, a árvore, o blob, o caminho, o SHA-256 do lock e os pares coincidentes. Exemplos incluem [Lighthouse](https://github.com/GoogleChrome/lighthouse/commit/240102e547f7d17bb607a3cb314b57ac0ca0225d) e videojs/video.js.

| Pares nome/versão | Pelo menos dois proprietários | Um proprietário | Sem correspondência |
|---|---:|---:|---:|
| RxJS, 64 | 46 | 8 | 10 |
| fp-ts, 18 | 13 | 1 | 4 |
| União das receitas, 75 | 53 | 8 | 14 |
| Inventário completo, 342 | 225 | 39 | 78 |

Cada conta proprietária do GitHub conta uma vez por par. A amostra privilegia cobertura, não representa todo o ecossistema. Ausência é limitada aos ficheiros e formatos examinados. Proprietários distintos podem copiar o mesmo registo npm. A data de verificação do commit não autentica a data da assinatura npm, a identidade do produtor do pacote ou o processo de compilação. Não admitir automaticamente nenhum destes materiais. A chave histórica permanece expirada.

## Prioridade dos 14 pares ainda sem correspondência

Para atribuir caminhos, repetir a travessia das [raízes](../scripts/f01_npm_tools.py) uma a uma, mantendo os tipos implícitos de RxJS, e intersectar com a lista sem correspondência. As seguintes ferramentas chegam aos pares assinalados.

| Projeto e raiz | Pares sem correspondência |
|---|---|
| RxJS, npm-run-all | has-symbols@1.0.0, is-date-object@1.0.1, is-regex@1.0.4, string.prototype.padend@3.0.0, string.prototype.trimleft@2.0.0, string.prototype.trimright@2.0.0 |
| RxJS, rollup-plugin-inject | magic-string@0.16.0, rollup-plugin-inject@2.0.0 |
| RxJS, rollup-plugin-node-resolve | rollup-plugin-node-resolve@2.0.0 |
| RxJS, google-closure-compiler-js | google-closure-compiler-js@20170218.0.0 |
| fp-ts, rimraf e glob | brace-expansion@1.1.8 |
| fp-ts, ts-node | source-map-support@0.5.10, ts-node@8.0.2, yn@3.0.0 |

Avaliar separadamente uma comparação das saídas ESM com diretórios vazios exclusivos e sem publicação, limpeza de diretórios existentes ou geração UMD. O [script fp-ts](https://github.com/gcanti/fp-ts/blob/09045f5819af260b5a6c4aeabdf2fbc8d9b9e335/scripts/build.ts) gera manifestos e move HKT. Não assumir que omitir esse passo preserva a resolução de módulos. A [receita RxJS](https://github.com/ReactiveX/rxjs/blob/e5351d02e225e275ac0e497c7b66eaa5f0c88791/tools/prepare-package.js) inclui transformações posteriores. Exigir equivalência, direitos, origem e isolamento antes de promover uma alternativa.

Uma simulação estática da travessia limitada às raízes typescript e tslib com os tipos implícitos de RxJS seleciona 20 caminhos. Apenas source-map@0.5.7 tem SHA-1 no lock. Para fp-ts, typescript, vitest e @effect/language-service selecionam 117 caminhos sem SHA-1 no lock. Permanecem scripts de instalação em fsevents e esbuild, a manter desativados. Nenhum dos 14 pares aparece nestas duas projeções. Não foi demonstrada a suficiência das raízes, nem alterados os planos vigentes.

## Repetição

1. Obter o commit fixado pela API GitHub, verificar sha, verification.verified, reason valid e verified_at. Confirmar o identificador da árvore no payload assinado e o blob regular na árvore raiz não truncada. Conferir tamanho, identidade Git do blob e SHA-256 dos bytes originais sem conversão de linhas. A verificação da assinatura do commit foi consultada no GitHub, sem verificação criptográfica local adicional.
2. Enviar o lock original por stdin binário a `python -m scripts.f01_npm_history --repo GoogleChrome/lighthouse`, substituindo pelo repositório pretendido. A leitura offline exige o SHA-256 fixado antes de reconhecer entradas. Os leitores cobrem apenas as formas observadas de npm, Yarn e pnpm. Não são analisadores gerais. Repetidos os 22 casos e rejeitadas as 22 cópias com um byte adicional.
3. Enviar o package-lock.json original de cada receita a `python -m scripts.f01_npm_history --project rxjs` ou `--project fp-ts`. Uma lista vazia representa ausência de confirmação na amostra. Repetir testes com `python -m unittest tests.test_f01_npm_history`.
