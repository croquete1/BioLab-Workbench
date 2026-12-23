# F01.1 — ferramentas de RxJS e fp-ts

A [comparação histórica](F01-NPM-HISTORY.md) identifica registos de terceiros anteriores à expiração da chave e as ferramentas que introduzem os pares sem confirmação.

[Reserva](https://github.com/croquete1/BioLab-Workbench/issues/7#issuecomment-7918212789), base afc06a4cfe38e8d5586365737e806226c48e5d7e. Revisão técnica por agente — não independente. Windows, 2026-12-21. Sem instalação ou execução dos pacotes.

## Âmbito observado

O [mapa publicado](F01-MOLSTAR.md) contém 69 fontes em rxjs/src/internal. Todos os textos sourcesContent em UTF-8 coincidem com os bytes do [commit de RxJS](https://github.com/ReactiveX/rxjs/tree/e5351d02e225e275ac0e497c7b66eaa5f0c88791/src/internal). O mapa não determina se o empacotador consumiu ESM, ESM5 ou outra saída. Para fp-ts aparecem cinco ficheiros es6 — function, internal, Functor, Chain e Either. Os [ficheiros TypeScript](https://github.com/gcanti/fp-ts/tree/09045f5819af260b5a6c4aeabdf2fbc8d9b9e335/src) homónimos são candidatos para comparação futura. Os hashes dos dois lados estão no [índice](f01-npm-tools.json). Não foi demonstrada a transformação TypeScript para JavaScript.

## Projeção estática

| Projeto | Caminhos no lock | Com SHA-1 | Caminhos selecionados | Destes com SHA-1 | SHA-1 fora da seleção |
|---|---:|---:|---:|---:|---:|
| [RxJS 7.8.2](https://github.com/ReactiveX/rxjs/blob/e5351d02e225e275ac0e497c7b66eaa5f0c88791/package-lock.json) | 1160 | 310 | 145 | 64 | 246 |
| [fp-ts 2.16.11](https://github.com/gcanti/fp-ts/blob/09045f5819af260b5a6c4aeabdf2fbc8d9b9e335/package-lock.json) | 530 | 90 | 140 | 18 | 72 |

As raízes em [ROOTS](../scripts/f01_npm_tools.py) seguem as [receitas](F01-NPM-SOURCES.md). Para RxJS incluem ferramentas auxiliares de preparação, Rollup, Closure, tslib e tipos visíveis na raiz. Para fp-ts incluem glob, ts-node, formatação e referências de configuração a vitest/globals e @effect/language-service. Percorrer dependências, opcionais e peers instalados a partir da ocorrência mais próxima. A projeção não resolve intervalos semânticos, imports dinâmicos ou todos os testes do produtor. Não é um lock instalável nem prova de minimalidade. Não eliminar entradas do lock original com base nesta seleção.

O lock fp-ts contém dois endereços HTTP para chalk 1.1.3 e minimist 0.0.8, ambos fora da seleção. Só se usou HTTPS. Dentro da seleção, esbuild 0.21.5 e fsevents 2.3.3 declaram scripts de instalação. Mantê-los desligados. O esbuild 0.28.2 revisto para o viewer não cobre esta versão.

## Integridade e bloqueios

As 400 entradas antigas representam 342 pares nome/versão. A seleção contém 82 entradas antigas e 75 pares distintos. Para cada par, conferir dist.tarball com o URL do lock após impor HTTPS no registo npm. Comparar SHA-1 unicamente como identificador histórico. Recalcular SHA-512 e comparar com dist.integrity. Os 342 arquivos coincidiram e uma segunda leitura pelo verificador rejeitou as 342 cópias com um byte adicional.

Com Node 24.22.3 e as chaves npm obtidas por TUF, as 342 assinaturas corresponderam às mensagens nome@versão:integridade e falharam com mensagens alteradas. Todas usam a chave histórica `SHA256:jl3bwswu80PjjokCgh0o2w5c2U4LhQAE57gj9cz1kzA`, expirada em 2025-01-29. Não há aqui prova temporal independente da assinatura. Manter a origem bloqueada. Os hashes suplementares detetam alterações posteriores mas não autenticam sozinhos a primeira recolha. Exigir evidência independente ou alternativas revistas antes de admitir ferramentas.

## Repetição

Cada chamada lê por stdin binário o lock original ou o tgz correspondente. A saída não concede autorização. O modo archive confere apenas o índice suplementar e não revalida assinaturas.

~~~text
python -m scripts.f01_npm_tools --lock rxjs
python -m scripts.f01_npm_tools --lock fp-ts
python -m scripts.f01_npm_tools --archive minimist@0.0.8
python -m unittest tests.test_f01_npm_tools
~~~
