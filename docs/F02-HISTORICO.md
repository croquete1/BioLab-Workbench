# F02 — Histórico de validação

O [estado em vigor](STATUS.md) e o [roadmap](ROADMAP.md) prevalecem sobre estas notas. As contagens, bases disponíveis e restrições de publicação abaixo referem-se à data de cada ensaio nas frentes #9, #11 e #596. A [reserva #596](https://github.com/croquete1/BioLab-Workbench/issues/596) retoma o trabalho sobre a main após a aceitação da F01. A preservação destas provas não substitui a validação do novo commit.

## F02.2 e F02.3 · Isolamento, perda e capacidade física

Na comparação local de `0916302b` com `d097f3d3`, em Windows, abrir uma fila com referência incompatível alterou a data de escrita da pasta de reservas. O [teste de regressão](../tests/queue_cli/scratch.rs) reproduziu o efeito. Depois de antecipar a conferência da referência, antes do commit, passaram em Windows e Linux as provas entre versões com quatro tarefas por fila. A recusa preservou as duas modalidades de eco, incluindo a data da pasta. Na fila sem produtor, duas tarefas passaram a interrompidas e as restantes continuaram em espera.

Em `9bc5a32` houve uma falha intermitente da testemunha em Linux. A causa exata dessa ocorrência ficou por demonstrar. Na reprodução dirigida, fechar a entrada podia terminar o trabalhador antes da perda do supervisor e uma falha de observação deixava um filho por recolher. Em Windows e Linux, uma confirmação tardia ainda permitia retomar a tarefa.

O [PR #598](https://github.com/croquete1/BioLab-Workbench/pull/598) manteve a entrada do trabalhador aberta até à observação da saída. Em `0916302b` uma recusa simulada ao lançar o supervisor deixava dois descritores abertos em Linux. Com a [correção](https://github.com/croquete1/BioLab-Workbench/commit/f5fad23b1e6dbbc1ed57896d31fe8eeef587d71a) não ficou nenhum. Antes do commit passaram 39 testes Python de processos e armazenamento e 20 casos Rust de perda e entrega em Windows e Linux. A versão preserva também as correções dos leitores de recursos do [PR #599](https://github.com/croquete1/BioLab-Workbench/pull/599).

Na leitura local em Windows das duas filas de teste de `19be381`, uma dedicada e outra partilhada, cada publicação conservava duas tarefas em curso e duas em espera. A inspeção indicou referência incompatível e a comparação recusou a recuperação. Mantiveram-se os caminhos, identidades, datas de escrita, tamanhos e SHA-256 dos ficheiros. Não se executou o binário anterior nem se reabriu qualquer das filas.

O [CI de `ded2522ef76e9c80154d75847c6ab07aafd8b86a`](https://github.com/croquete1/BioLab-Workbench/actions/runs/52150928343) passou as oito verificações em Windows e Linux. Inclui a perda de todas as guardas Rust perante um trabalhador ainda vivo e a ordem inversa no [eco com uma única fila](QUEUE.md#eco-com-uma-única-fila). O teste de volume cheio devolveu os 2 MiB em cinco rondas locais. Numa bateria adicional em modo otimizado no Windows falharam três dos sete casos de eco na quarta ronda concorrente. No mesmo SHA, doze rondas seguintes com oito threads passaram os 84 casos. A causa da falha inicial não ficou demonstrada.

A [verificação externa](QUEUE.md#isolamento-do-eco-fixo) acrescenta a leitura das políticas de Windows e dos filtros do filho de Linux. O prazo comum cobre a leitura, a preparação e a decisão de entrega. No [CI de `15be38a`](https://github.com/croquete1/BioLab-Workbench/actions/runs/52153349600), os quatro trabalhos Linux passaram mas o eco foi recusado no Windows Server 2025, mesmo com entradas válidas. A prova direta localiza os campos divergentes sem entregar dados do trabalhador. A [reserva agregada](QUEUE.md#reservas-físicas-do-eco-confinado) exercita separadamente a recusa pelo SO do byte 2 097 153 e o regresso da capacidade após morte. No [CI de `7b38ab7`](https://github.com/croquete1/BioLab-Workbench/actions/runs/52154409579) o teste usou a pasta das reservas em vez de procurar outra pasta temporária. O eco passou em ambos os sistemas. Sete trabalhos terminaram com sucesso. O oitavo foi cancelado durante a prova F01.2 de Windows. Não constitui CI integral. Localmente passaram cinco rondas de 33 casos de processos e cinco rondas de sete casos concorrentes por sistema, com ZIP de fontes idêntico.

A medição [das reservas Rust](QUEUE.md#abertura-e-reserva) revelou 131 072 bytes atribuídos para 65 536 bytes declarados em NTFS. A correção fixa o fim antes de materializar. Doze repetições locais em Windows confirmaram as três medições do lote por ronda. Em Linux, cinco rondas no volume de 2 MiB obtiveram duas recusas `ENOSPC` por ronda e devolveram a capacidade integral.

O commit [`722cb70b3e3f5b38e41b1c630c5562be5c096a8c`](https://github.com/croquete1/BioLab-Workbench/commit/722cb70b3e3f5b38e41b1c630c5562be5c096a8c) não iniciou CI. Em duas cópias Git completas desse commit, Windows 11 e Linux x86-64 passaram 165 verificações de processo e 40 de perda em cinco rondas por sistema. O ZIP de fontes foi idêntico, SHA-256 `4a5f092a94eb6de36a067b9b412f22a59ae657a1fab9a21c30b93633108c8585`. O ensaio adicional em `tmpfs` de 2 MiB confirmou a devolução integral do espaço nas duas configurações e dez recusas de crescimento por falta de espaço em cinco rondas Rust. Sem prova de quota global no anfitrião.

Na [revisão `d996e72fe5c46ee6067a8601fc544aceaf7d2447`](https://github.com/croquete1/BioLab-Workbench/commit/d996e72fe5c46ee6067a8601fc544aceaf7d2447) a [medição por identidade](QUEUE.md#medição-obrigatória-na-fila-de-eco) passou as provas locais em Windows 11 e Linux x86-64. Por sistema, cinco rondas com 40 casos de perda e 165 de processos no total. O ZIP de fontes foi idêntico em duas cópias Git completas, SHA-256 `60e85e3e36ad381506834517add274b318f254323c2d8f9fbb7f31bbfdcfa495`. Em Linux, cinco rondas no volume de 2 MiB devolveram todo o espaço. CI remoto `NOT_RUN` por decisão do proprietário.

A [revisão `1546db36d441f017432f73ba2efb9e4f33428c34`](https://github.com/croquete1/BioLab-Workbench/commit/1546db36d441f017432f73ba2efb9e4f33428c34) corrigiu a aceitação de uma simples declaração de árvore vazia após perda da fila de eco. Cópias Git completas em Windows 11 e Linux x86-64 passaram 488 e 491 casos Rust, respetivamente, com as oito omissões previstas por sistema. Cinco rondas por plataforma somaram 55 casos de perda e 165 de processos. O volume de 2 MiB em Linux recusou dez escritas e voltou à capacidade inicial. ZIP de fontes idêntico, SHA-256 `68fd9430970a1830239f893ac1d287f456a15e9670e6db919c2e05e05161f6af`. CI remoto `NOT_RUN`.

A [revisão `40c9b1b2e62e31aee269092d1566ac2795b67423`](https://github.com/croquete1/BioLab-Workbench/commit/40c9b1b2e62e31aee269092d1566ac2795b67423) corrigiu a confirmação de uma decisão antiga após troca de nome não reconhecido ou substituição de pasta sem marcador. Os dois casos falharam antes da correção em Windows. A [verificação de associações](QUEUE-RECOVERY.md#perda-de-todas-as-guardas-de-áreas-com-nome) passou também após morte real do dono com uma saída completa e uma parcial. As demonstrações no terminal confirmaram as duas desistências e a conclusão em ambos os sistemas. Cópias Git completas passaram 494 casos Rust em Windows 11 e 497 em Linux x86-64, mais 33 verificações de metadados e 110 casos de preservação em cinco rondas por sistema. ZIP de fontes idêntico, SHA-256 `1851363baa664401ef2ac679783687473021393be98d36a8b08c38913263ccbc`. CI remoto `NOT_RUN`.

No [commit `19be381`](https://github.com/croquete1/BioLab-Workbench/commit/19be3818604dbcbc864dcf6d51f5b62e8e614af5), passaram 498 testes Rust em Windows 11 e 501 em Linux x86-64 no Docker local, com oito auxiliares ignorados em cada sistema. Passaram ainda 33 integrações de metadados, cinco alvos otimizados, 75 provas de perda e entrega e 165 de processos por sistema. O ZIP de fonte foi idêntico em ambas as cópias Git. Em Linux o volume de teste de 2 MiB terminou vazio nas cinco repetições das duas ordens de perda. Em Windows as 32 extensões atingiram 2 097 152 bytes atribuídos no mesmo volume.

Um teste adicional sobre esse código reproduziu nos dois sistemas a aceitação de um eco válido produzido noutra pasta. A correção na [entrega partilhada](QUEUE.md#entrega-vinculada-ao-supervisor) liga também a conclusão normal aos canais originais. A proteção anterior na prova de perda não abrangia essa chamada. Sem mudança nos critérios de aceitação.

## F02.2 · Perda do observador e reconciliação de tentativas

Continuação local da reserva #11 pelo agente em `codex/f02-11-supervisao-nativa`. Base `92e87f866d093a22d2844a939ec77405fe215f19`, referência local de main `6fc9b2ace7e4bc77f627f80f83c955e0c932fe49`. Âmbito em `src/queue*`, `src/recovery*`, CLI, exemplo local, fixtures de processos, testes, mínimos de cobertura e documentação correspondente. Mantém-se a decisão de trabalhar offline, sem consultas remotas, publicação ou GitHub Actions.

Aceitação definida antes da alteração

- Perder efetivamente o supervisor e o observador da árvore sintética. Distinguir a observação por uma testemunha que já conservava os descritores da perda de confirmação. Verificar os processos conhecidos em Windows e Linux e preservar áreas sem guarda.
- Resolver num único lote as retomas e a limpeza terminal com guardas originais. Conferir todas as observações e inventários antes de remover. Publicar a fila e as associações em conjunto. Provar recusa, nova tentativa após falha do SO e conservação das restantes áreas.
- Permitir ao operador conferir o percurso completo a partir de fotografias locais, com tentativas e seleções explícitas. Incluir os casos em que ficam áreas pendentes. Recusar alterações a tarefas alheias ou a passos intermédios. Nenhuma fotografia restitui a guarda ou constitui prova de saída.

Extensão da mesma reserva em `0e33c0338455ae937907be6af9498ee682211cf7`. Incluir a leitura e publicação exclusiva de capturas na CLI e em `src/queue/history/`, com integração opcional na decisão do operador. Antes de gravar, recusar entradas ou destinos trocados, existentes ou dentro da raiz. A desistência não cria documentos. Separar a publicação da fila da entrega da captura. Em caso de falha tardia, recuperar a prova a partir da fila visível sem reaplicar a decisão.

Extensão da mesma reserva em `e2908cfd191ef07d662e49757935839811381f97` para o diagnóstico e a seleção de guardas em memória, em `src/recovery/`, com o mesmo formato de histórico, exemplo, testes e documentação. Distinguir a ausência de uma guarda da escrita incompleta, do inventário divergente e da remoção já observada. Dar a cada tarefa uma correspondência explícita com a tentativa e com a observação da árvore, sem depender da posição em vetores. Exigir cobertura exata do lote, preservar tarefas alheias e reaproveitar os controlos existentes. Sem nova autorização, adoção de áreas órfãs ou serialização de guardas.

Revisão do lote em `97e19ded929214eca0848cb809422d5477f365b8`. A preparação do pedido ainda mantinha um empréstimo exclusivo da fila durante a espera. Na mesma reserva, exigir que o chamador possa continuar a usar a fila ou fechá-la enquanto aguarda observações. A gravação deve recusar qualquer mudança de abertura ou de fotografia antes da primeira remoção, incluindo alterações a tarefas fora do pedido.

No ensaio local com duas filas sintéticas e IDs iguais, a seleção da segunda ainda aceitava o par numérico e o estado de observação da primeira. Exigir também a correlação em memória com o lote original, incluindo perante outro pedido idêntico na mesma abertura. Manter a responsabilidade do supervisor de confiança pela observação real. Separar ainda uma falha de transporte do recibo após publicação de uma falha anterior à publicação.

Extensão da mesma reserva em `b2d42c132da0db2c9437439908b7bee2f12a974d`. Depois de perder o recibo, o operador pode conhecer a última fotografia sem saber que mudanças ficaram visíveis. Comparar a última fotografia com a fila atual ou com outro histórico validado, em `src/queue/history/`, CLI e vista local, incluindo exemplo e testes. Exigir uma origem de armazenamento compatível, distinguir substituição de edição no mesmo ficheiro e comparar a totalidade de até 20 000 diferenças. Só classificar como compatível com um passo após recalcular e comparar a projeção inteira. Sem inferir autoria ou executar a mudança, sem aceitar um relatório como pedido e sem divulgar chaves ou caminhos.

Extensão da mesma reserva em `2215cb93d9031eb4709363ef88b4088aca574bb4` para juntar os dois diagnósticos, no mesmo núcleo de histórico, CLI, vista, exemplo e provas de SO. Em ambos os sistemas, perder o recibo de libertação da primeira área deixou a fila inalterada e uma área em falta. Após o cancelamento da segunda tentativa, a comparação da fila só registou essa decisão. A inspeção estrita do histórico anterior recusou a fila nova, como previsto. Exigir uma leitura conjunta e identificada separadamente, com o mesmo bloqueio, que mostre também discrepâncias em áreas sem mudança de estado e nomes anteriores agora associados a outras tentativas. Manter a recusa da verificação estrita quando os documentos diferem. Não usar os nomes lidos do histórico para aceder a caminhos.

Extensão de testes da reserva em `f52ef1179055b5e85cb2182d81d1391ccf53cf4c`. Conservar em `tests/queue_cli/comparison.rs` uma prova suplementar das sete classificações já ensaiada localmente nos dois sistemas. Cruzar todos os pares de tarefas válidos para uma tentativa positiva fixa, com associações presentes ou retiradas e identidade do documento igual ou diferente. Comparar a classificação e os IDs com uma tabela definida à parte, sem usar a projeção de produção para calcular a resposta esperada. Atualizar os mínimos de cobertura.

### Evidência de recuperação em lote e conferência local

Revisão técnica por agente — não independente. Diff da base `92e87f866d093a22d2844a939ec77405fe215f19` a `f52ef1179055b5e85cb2182d81d1391ccf53cf4c`. O lote está na branch local da #11. A referência de main é a fotografia local indicada na reserva. Sem consulta remota, publicação, GitHub Actions, integração, execução científica ou alteração das regras de autorização.

- A [reconciliação](../src/recovery/reconcile.rs) exige guardas originais e verifica o lote inteiro antes da primeira remoção. A [seleção](../src/recovery/batch.rs) deixa a fila disponível enquanto o chamador recolhe observações. Em desenvolvimento, uma confirmação só numérica de outra fila era aceite. A prova de regressão exige agora a mesma seleção em memória e rejeita uma tentativa anterior, outra fila, outro pedido e a edição de uma tarefa alheia.
- A [prova nativa](../tests/exchange_process/tracked/observer.rs) perde o supervisor e o observador. Uma testemunha que já conservava os descritores pode confirmar a saída dos dois processos conhecidos. A falha dessa observação preserva o lote. No ensaio em que também morre o dono das áreas, a resposta da testemunha deixa intactas as saídas completas e parciais e não restitui a guarda.
- O [histórico](QUEUE-RECOVERY.md#histórico-de-recuperação) conserva a sequência de decisões. Perder o recibo depois de a fila mudar exige nova leitura, sem repetir a operação. O [diagnóstico conjunto](QUEUE-RECOVERY.md#conferir-a-fila-e-as-áreas-em-conjunto) distingue o estado dos registos da observação das pastas. Na prova de recusa na segunda remoção, a fila manteve os mesmos bytes e o relatório identificou a primeira pasta em falta. A inspeção estrita continua a recusar uma fotografia desatualizada.
- O TSV da fila mantém a versão anterior. A gravação do histórico é opcional e exige destinos novos. Não foram adicionadas dependências. A CLI de leitura não aceita um histórico como ordem nem usa os nomes nele declarados para abrir caminhos.

[Protocolo de validação](VALIDATION.md#supervisão-nativa-da-fila) em cópias Git completas e sem remotos de rede do SHA `f52ef11`. Windows 11 x64 10.0.26200, CPython 3.14.4. Linux x86-64 Debian 13 sobre WSL2, CPython 3.13.5, imagem local `sha256:70dbf50b5d553898100308e1a24e282a75ccacee677a60364693d33cc8e5bc44`, UID 65534, sem rede externa ou capabilities. Em ambos passaram `git fsck --full --strict`, formatação, Clippy com avisos e incompatibilidades da versão mínima tratados como erro, Rustdoc privado sem avisos e builds normal e otimizado.

| Prova local | Windows | Linux |
|---|---|---|
| Rust 1.100.1, 15 alvos | 392 aprovados e oito omissões previstas | 397 aprovados e oito omissões previstas |
| Processos, fila, CLI, recuperação e áreas em release | 215 aprovados | 220 aprovados |
| Recusas de remoção pelo SO | Oito recusas, erro 32 | Oito recusas, erro 13 |
| Dez rondas de supervisão | 90/90, zero processos das fixtures observados por CIM antes e depois | 90/90, duas tarefas no cgroup antes e depois |
| Integração de metadados | 28/28 | 28/28 |
| Seleção de validação, comparação e pacote | 212/212 | 211 aprovados e uma omissão Windows |
| Bateria Python completa | 1 176 aprovados e dez omissões previstas | Falha com quatro erros de navegador, 1 179 aprovados e três omissões |
| Navegador e teclado | 16/16 e 33/33 | `NOT_RUN`, sem Chromium ou Edge elegível |
| Rust 1.89.0 e 1.90.0 | `NOT_RUN`, ausentes | `NOT_RUN`, ausentes |

A seleção incluiu ainda `tests.test_release_source`, `tests.test_roadmap`, `tests.test_queue_compare`, `tests.test_queue_matching`, `tests.test_queue_summary`, `tests.test_queue_verify` e `tests.test_ci_rust_versions`. Em Linux, os três casos de navegador do caderno e o percurso de importação após extração falharam por falta de navegador elegível. Os testes continuam na descoberta. A verificação das versões falhou ao procurar Rust 1.90.0 nos dois sistemas. O ensaio adicional de Rust 1.95.0 em Windows passou com 392 aprovações e oito omissões previstas. `cargo audit --no-fetch --no-yanked` em Windows não indicou correspondências nos 1 695 avisos locais da revisão `a2b2d223778c83426a56eee2f20ae3eb3127c50e`. Os bytes das três crates fixadas coincidiram com os hashes do lockfile e o índice em cache. Sem confirmação de atualidade externa.

Nos dois terminais, a desistência e a resposta incorreta preservaram a fila. A criação de um destino alheio e a substituição da entrada por uma cópia idêntica impediram a publicação. Após a confirmação dos dois passos, a CLI produziu a mesma captura a partir dos documentos guardados. A inspeção mostrou o cancelamento e a ausência de uma pasta temporariamente deslocada, sem modificar a fila. Os ensaios de SO incluíram também a recusa de leitura do histórico e, em Linux, de escrita no diretório de saída.

No limite combinado de 32 MiB, 32 passos e 10 000 tentativas, a CLI otimizada produziu o mesmo HTML de 1 672 601 bytes nos dois sistemas. Foram conferidas as posições 0, 256, 9 984 e 10 000. Uma alteração na última tarefa do último passo foi recusada antes da primeira página. Um byte adicional foi recusado por ficheiro e por stdin. As [provas de inspeção](../tests/queue_cli/inspection.rs) cobrem também 20 000 tarefas de duas filas sem IDs comuns, com os mesmos nomes atribuídos a tentativas diferentes.

O ZIP de fonte e o CycloneDX de `f52ef11` coincidiram nos dois sistemas. SHA-256 respetivos `a84c6b9a0a8284655cb7f7c302cf92a326a1b261f7e890e1ab6ff5976c657f2e` e `9b65a1180f4e7a6de3be9afe2b887e74489f87ec49a82866c19d4b9859931a04`. A recompilação a partir dos 455 membros extraídos passou 19 casos da CLI de histórico em cada sistema. Cada uma das três vistas da demonstração foi idêntica entre sistemas. Chrome 159 em Windows passou a navegação por teclado, filtros do histórico, impressão e verificação de largura a 320, 390, 768 e 1 440 px. As capturas suplementares em Firefox Linux emitiram um aviso `CanCreateUserNamespace … EPERM` e não satisfazem o requisito Chromium.

A tabela suplementar foi incorporada em `0f49808cb0a1a38ce6eb693a143e34a067715250` depois da matriz acima. As 13 122 comparações, incluindo o conjunto exato de IDs alterados, coincidiram em Windows e Linux. Com duas tarefas, observaram-se 17 casos compatíveis com interrupção, 17 com cancelamento e 88 com reconciliação. Os restantes distinguem fotografias coincidentes, mudança de identidade, edição com a mesma identidade e outras diferenças. O mínimo Rust sobe para 393 aprovações em Windows e 398 em Linux. Esta alteração só acrescenta prova de regressão, controlos de cobertura e documentação.

Mantêm-se **4/47 critérios e 1/14 fases**. F02.2 e F02.3 continuam abertas. A prioridade seguinte é a revisão independente da continuidade de custódia e da contenção após perda do observador. A testemunha cobre apenas os processos conhecidos. Não comprova a libertação de todos os recursos de um ambiente real. Conservar qualquer área sem guarda. Faltam ainda as ferramentas indicadas, a sincronização autorizada, revisão, integração e provas pré e pós-merge sobre os SHAs aplicáveis.

## F02.2 · Armazenamento durante a custódia

Continuação local da reserva #11 pelo agente em `codex/f02-11-supervisao-nativa`, base `59d6e826b598e05fefa8d91c84acb31074b3ce14`, referência local de main `6fc9b2ace7e4bc77f627f80f83c955e0c932fe49`. Fila Rust, persistência, escrita por blocos, testes da recuperação, cobertura e documentação. Mantém-se o percurso local sem consultas remotas, GitHub Actions ou publicação.

Aceitação antes da alteração. Aplicar a separação da fila e das áreas também na API direta, antes de criar ficheiros ou registar interrupções. A falta do bloqueio numa fila com áreas não deve criar um substituto. Conferir o diretório, o bloqueio original e o documento durante a abertura, incluindo entre blocos de uma saída, antes da confirmação e antes de remover áreas. Demonstrar a conservação dos bytes e dos estados em caso de divergência, a reabertura com o par original e o funcionamento do TSV v1. Nenhum restauro de posse a partir de metadados.

### Evidência de continuidade do armazenamento

Revisão técnica por agente — não independente. Diff de `59d6e826b598e05fefa8d91c84acb31074b3ce14` a `6d8a2cc1d5991b416cc76b92ed20c96f20ab9a7d`, com a implementação de `dba17546381b3de5c57ded98d30904d236dc3859` e o [guia de operação](QUEUE-RECOVERY.md#continuidade-do-armazenamento). O TSV v1 conserva a abertura anterior. Não há migração automática, alteração de direitos ou execução de adaptadores.

Antes da correção, seis [regressões do armazenamento](../tests/recovery/tracked/storage.rs) em Windows e sete em Linux falharam na base. O núcleo admitia criação dentro da raiz e reconstituição de um bloqueio ausente, continuava a escrever com o par deslocado ou o bloqueio alterado e aceitava mais um bloco após a edição de outra tarefa. Em Unix, a edição do marcador com o mesmo tamanho também passou despercebida. Durante o desenvolvimento reproduziram-se ainda dois casos nos dois sistemas. Uma ligação física criada durante a sincronização deixava a gravação sem aviso de confirmação incerta. Depois de reabrir com uma cópia idêntica do bloqueio, a guarda sobrevivente aceitava iniciar a reconciliação.

A [persistência](../src/queue/storage.rs) confere a pasta, o descritor bloqueado, os bytes canónicos e a identidade do documento. A [guarda](../src/recovery.rs) conserva as identidades que têm de sobreviver à substituição normal do documento. Os casos anteriores passaram. Uma prova adicional com 10 000 tarefas guardou os primeiros 64 bytes, alterou o último registo e observou a recusa do byte seguinte sem alterar o prefixo. A cobertura mínima inclui cada novo teste pelo nome.

[Protocolo local](VALIDATION.md#supervisão-nativa-da-fila) em cópias Git completas, sem remotos, no SHA `6d8a2cc`. Windows 11 x64 10.0.26200, CPython 3.14.4. Linux x86-64 Debian 13 sobre WSL2, CPython 3.13.5, imagem local `sha256:70dbf50b5d553898100308e1a24e282a75ccacee677a60364693d33cc8e5bc44`, UID 65534, sem rede externa ou capabilities. Nos dois sistemas passaram `git fsck --full --strict`, formatação, Clippy com avisos e incompatibilidades de versão mínima tratados como erro, Rustdoc privado sem avisos e builds normal e otimizado.

| Prova | Windows | Linux |
|---|---|---|
| Rust 1.100.1, 15 alvos | 347 aprovados, oito omissões previstas | 352 aprovados, oito omissões previstas |
| Processos, fila, CLI, recuperação e áreas em release | 174 aprovados | 179 aprovados |
| Recusas de remoção pelo SO | Seis recusas, erro 32, fila preservada | Seis recusas, erro 13, fila preservada |
| Dez rondas de supervisão | 70/70, zero processos das fixtures observados por CIM antes e depois | 70/70, duas tarefas no cgroup antes e depois |
| Integração de metadados | 24/24 | 24/24 |
| Seleção de validação, comparação e pacote | 210/210 | 209 aprovados e uma omissão Windows |
| Bateria Python completa | 1 174 aprovados, dez omissões previstas | Falhou com quatro erros de navegador, 1 177 aprovados e três omissões |
| Navegador e teclado | 16/16 e 33/33 | `NOT_RUN`, sem navegador elegível |
| Rust 1.89.0 e 1.90.0 | `NOT_RUN`, ausentes | `NOT_RUN`, ausentes |

A seleção incluiu ainda `tests.test_release_source`, `tests.test_roadmap`, `tests.test_queue_compare`, `tests.test_queue_matching`, `tests.test_queue_summary`, `tests.test_queue_verify` e `tests.test_ci_rust_versions`. A primeira execução integral em Linux também registou um erro em `test_f01_sysroot.SysrootTests.test_pinned_ranges`. A causa não ficou determinada. Três repetições isoladas e a nova execução integral passaram esse caso sem alterar limites. As quatro falhas persistentes exigem um Chromium compatível em Linux.

Em ambos os terminais a desistência conservou a fila. A criação de outra pasta candidata enquanto o operador revia as interrupções impediu a gravação. Após nova leitura, só a tarefa `2/1` foi cancelada entre as duas interrompidas. Os dois ficheiros de saída mantiveram os bytes originais e o exercício `--practice` limpou a sua pasta. Em Linux repetiram-se as duas desistências do exercício.

Rust 1.95.0 em Windows passou com 347 aprovações e oito omissões previstas. As três dependências externas coincidiram com os checksums e o estado local sem retirada. `cargo audit --no-fetch --no-yanked` em Windows não indicou correspondências nos 1 691 avisos locais da revisão `3efcfee55d810116c8a14adfd04077b56cf006b0`, sem prova de atualidade externa. O ZIP de fonte do SHA revisto e o CycloneDX coincidiram nos dois sistemas. SHA-256 respetivos `71445525b1159d4b4e877ccdcfe17207da9043f4c685307abf9d2e85ca9d7ed2` e `8da8a20a2365288f54f2d887904b2609b35c415e9e2b68fe0352f732f854d674`.

Mantêm-se 4/47 critérios e 1/14 fases. F02.2 e F02.3 abertas. A revisão independente da posse, da contenção e do fim dos processos após a perda do observador continua pendente. Até lá, conservar áreas sem guarda e impedir a retoma dessas tentativas. Faltam ainda as ferramentas indicadas na matriz e a validação de integração autorizada. Sem publicação, CI remoto ou execução científica.

## F02.2 · Revisão e registo local de interrupções e cancelamentos

Continuação da reserva local #11 pelo agente em `codex/f02-11-supervisao-nativa` sobre `dfdf58648364f898021c483281f880a4ae690361`. Âmbito em `src/queue.rs`, `src/queue/`, CLI e relatório, testes de fila e metadados, controlos de cobertura, exemplos e documentação. Referência local de main `6fc9b2ace7e4bc77f627f80f83c955e0c932fe49`, sem contacto externo, atualização de PRs ou GitHub Actions.

Aceitação antes da alteração. A abertura normal de uma fila com áreas interrompe todos os registos em curso. A pré-visualização e a desistência de uma decisão do operador têm de conservar os bytes, sem criar um bloqueio em falta. A gravação admite apenas o registo explícito de interrupções ou o cancelamento de tentativas interrompidas identificadas individualmente. Recusar dados redirecionados como confirmação, libertar o bloqueio durante a decisão e reconferir a abertura, as identidades, a fila inteira e o diagnóstico das áreas antes da substituição. Distinguir uma falha de confirmação posterior à gravação de uma recusa anterior. Exercitar a CLI e a API com cópias sintéticas, incluindo concorrência, desistência, erro de transporte e conservação das saídas. Nenhum arranque, sinal de processo, remoção de áreas ou alteração de política.

A conferência posterior de um cancelamento deve aceitar apenas o par completo com as alterações pedidas. Uma tentativa diferente, um ID omitido, a troca de uma área ou a edição de outra tarefa invalidam a conferência. Devolver só contagens no comprovativo de comparação. Incluir um exercício interativo confinado à fila sintética do exemplo.

### Evidência do percurso do operador

Revisão técnica por agente — não independente. Diff de `dfdf58648364f898021c483281f880a4ae690361` a `df905509975b4d58a962e2cdec9df70b76ec4499`, antes deste registo. O núcleo foi alterado em `17c143b`, o [terminal](../src/change_cli.rs), a pré-visualização e o exercício em `64fcafe` e o [guia](QUEUE-RECOVERY.md#decisões-no-terminal) em `df90550`.

O teste de uma cópia válida da fila com o respetivo bloqueio dentro de uma área produzia uma proposta. Corrigido antes do commit. O percurso administrativo confere as identidades dos diretórios antecessores e recusa um destino na raiz das áreas ou abaixo dela. A repetição com a mesma cópia devolveu código 2, sem HTML e com os bytes preservados. A gravação exige outra abertura sob bloqueio e nova leitura da fila e das áreas. A prova continua sujeita aos limites do armazenamento local, sem proteção integral contra corridas.

Protocolo de [supervisão nativa](VALIDATION.md#supervisão-nativa-da-fila), em cópias completas Git sem remotos no SHA indicado. Windows 11 x64 10.0.26200, CPython 3.14.4. Linux x86-64 Debian 13 em WSL2, CPython 3.13.5, imagem local `sha256:70dbf50b5d553898100308e1a24e282a75ccacee677a60364693d33cc8e5bc44` sem rede externa, UID 65534 e sem capabilities. Os dois ambientes passaram `git fsck --full --strict`, formatação, Clippy estrito, compilação normal e otimizada e `cargo doc --locked --offline --no-deps --document-private-items` com avisos tratados como erros.

| Prova do SHA `df90550` | Windows | Linux |
|---|---|---|
| Rust 1.100.1, 15 alvos, 14 casos obrigatórios adicionais nesta extensão | 338 aprovados e oito omissões previstas | 342 aprovados e oito omissões previstas |
| Processos, fila, CLI, recuperação e áreas em release | 166 aprovados | 170 aprovados |
| Recusas de remoção pelo SO nos seis cenários | Erro 32, fila preservada | Erro 13, fila preservada |
| Supervisão, dez rondas de sete testes | 70/70, zero processos das fixtures observados antes e depois em CIM | 70/70, duas tarefas no cgroup antes e depois |
| Integração de metadados | 24/24 | 24/24 |
| Seleção de validação, dependências, documentação, processos e pacote | 164/164 | 163 aprovados, uma omissão Windows |
| Bateria Python completa | 1 174 aprovados, dez omissões previstas | Falhou com quatro erros de navegador nos percursos do caderno, 1 177 aprovados e três omissões |
| Compiladores 1.89.0 e 1.90.0 | `NOT_RUN`, ausentes | `NOT_RUN`, ausentes |

Nas duas consolas, Windows e pseudoterminal Linux, `record-recovery` desistiu sem gravar, recusou a decisão depois de surgir outra pasta enquanto aguardava e confirmou as duas interrupções após nova leitura. O cancelamento posterior de `2/1` alterou apenas a segunda tarefa. Foram comparados os documentos completos e os dois ficheiros de saída. O exercício `--practice` confirmou as duas etapas e não deixou a pasta da demonstração. Em Linux foram ainda testadas desistências em ambas as etapas.

No ensaio suplementar de `check-tracked-cancellation`, com semente 74193, cada sistema aceitou 64 seleções, recusou 128 pedidos inválidos e identificou 128 documentos divergentes. A troca da tarefa cancelada mantendo os totais e a mudança isolada do marcador de uma tarefa fora da seleção foram detetadas. O SHA-256 da sequência de códigos e bytes de stdout foi `408512da2dd582a1fafea6738fa74b67c683183e748247ed85942a41541bf7ea` nos dois SO. Repetidos os percursos completos de 79 e 40 páginas de diferenças e as 48 combinações da semente 74192, com resultados idênticos nos dois ambientes.

Os dois relatórios HTML passaram no Windows com Playwright 1.62.1 e Chrome 159.0.8154.113 locais, sandbox ativa, sem rede, nas larguras 320, 390, 768 e 1366 px. Os 28 percursos de ida e volta por teclado conservaram o foco no destino. Cinco entradas visíveis na impressão de cada relatório, sem transbordo horizontal ou avisos de consola observados. As baterias Windows `browser` e `keyboard` passaram 16/16 e 33/33. A prova complementar de portabilidade repetiu os quatro percursos no Windows sobre o ZIP produzido em Linux e confirmou os 127 bytes exportados numa nova cópia Linux. O navegador Linux continua em falta.

A compilação adicional com Rust 1.95.0 em Windows passou com 338 aprovações e oito omissões previstas. As três crates mantêm os checksums e o estado local sem retirada. `cargo audit --no-fetch --no-yanked` não encontrou correspondências na base local de 1 691 avisos, revisão `3efcfee55d810116c8a14adfd04077b56cf006b0`, sem prova de atualidade externa. O ZIP de fonte do SHA revisto coincidiu nos dois sistemas, SHA-256 `ac0c29c46da525ee11dbeb036b17bd338c7a42212cfb0957ac9ee3014b92f22b`. A lista de componentes CycloneDX também coincidiu, SHA-256 `038c5a78dd3be36fc599439f68c903cbf54ee4adb753829f902543d752e50650`.

Sem publicação, integração, CI remoto ou execução científica. Mantêm-se 4/47 critérios e 1/14 fases. F02.2 e F02.3 continuam abertas. O cancelamento conserva os ficheiros. Continua por demonstrar, com revisão independente, a posse e o fim de toda a árvore quando o próprio observador se perde. Até essa prova, a ausência de uma guarda bloqueia a limpeza e a retoma da tentativa. Repetir as quatro provas de navegador em Linux e a matriz Rust em falta quando houver instalações locais elegíveis.

## F02.2 · Fila com registo persistente das áreas

Reserva local #11 pelo agente na branch `codex/f02-11-supervisao-nativa` sobre `cf20a797198c4af897f115ece9494e3591a8dbee`. Abrange fila, recuperação, inventário, CLI, respetivos testes, cobertura Rust e documentação. Referência local de main `6fc9b2ace7e4bc77f627f80f83c955e0c932fe49`. Sem atualização remota de PRs ou reservas no percurso offline.

Aceitação definida antes da implementação

- Conservar o TSV v1 e exigir adesão explícita ao novo formato. Gravar estado, tentativa e identificação local da área em conjunto. Recusar lotes incompletos, inválidos ou fora da ordem FIFO antes de entregar uma guarda.
- Sobreviver à saída abrupta do dono em vários pontos. Identificar a tentativa e comparar a raiz, a pasta e o marcador após reabertura. Distinguir uma pasta ausente de uma remoção confirmada e preservar as saídas. Nenhum dado persistido reconstitui uma guarda.
- Exercitar retoma e conclusão com as guardas originais, cancelamento e falhas antes e depois da substituição. Recusar uma recolocação administrativa que perca o registo de uma área. Conferir os documentos completos pela CLI sem iniciar tarefas.
- Verificar a identidade e os bytes do ficheiro antes da limpeza e da publicação. Produzir um relatório local completo, legível sem rede, e uma demonstração sintética repetível. Incluir a apresentação e a demonstração nos testes do percurso de recuperação.
- Nos testes de processos e em `tests/fixtures/custody_blocked.rs`, cruzar a fila com a perda do supervisor, falha de observação e recusa de remoção pelo SO. Verificar os ficheiros das restantes tentativas e o diagnóstico após a reabertura.
- Perante duas fotografias válidas mas incompatíveis, identificar todos os IDs e campos divergentes sem divulgar os valores. Recusar qualquer arranque que torne impossível enumerar a raiz dentro do limite do inventário.
- Na integração A2 de metadados e respetivo controlo de cobertura Python, cruzar os 36 pares de estados com a projeção antiga e testar a demonstração, a política de conteúdo do HTML e a limpeza efetiva dos temporários.

### Evidência da fila com áreas

Revisão técnica por agente — não independente. Diff de `cf20a797198c4af897f115ece9494e3591a8dbee` até `803bbcbcc73d8cc7428f11531a871071e26fe217`. A implementação usa os commits `811e950` e `242d330`, a cobertura `c092402` e o [guia de utilização](QUEUE-RECOVERY.md) `803bbcb`. A validação seguinte é do SHA completo indicado, antes deste registo de evidência.

A nova fila é opcional. O documento único conserva a tentativa e a identificação local da pasta. Depois de perder o supervisor, um observador com guarda original pode reconfirmar a árvore e a remoção. Sem a guarda, o cancelamento revisto preserva os ficheiros. O [relatório local](../src/recovery_view.rs) distingue metadados coincidentes, ausência observada e candidatos sem associação.

Durante a revisão corrigi três riscos. Uma alteração externa da fila podia ser sobrescrita. A comparação por handle e bytes antes da publicação e da limpeza recusa também a troca por uma cópia idêntica com outra identidade. Uma confirmação terminal podia atravessar aberturas. Agora cada abertura exige nova captura e observação. Um prefixo de arranques podia exceder o teto do inventário. A preparação conta também entradas estranhas antes de criar a primeira área.

Duas cópias completas e descartáveis do Git, sem remotos, com `git index-pack --stdin --strict`, `git fsck --full --strict` e HEAD conferido. Protocolo e comandos em [Validação](VALIDATION.md#supervisão-nativa-da-fila). Windows 11 x64 10.0.26200, CPython 3.14.4. Linux x86-64 Debian 13 em WSL2, CPython 3.13.5, imagem local `sha256:70dbf50b5d553898100308e1a24e282a75ccacee677a60364693d33cc8e5bc44` sem rede externa, UID 65534, sem capabilities, quatro CPUs, 6 GiB, limite de 512 processos. Raiz e montagem do pack e do registo Cargo só de leitura, cópia de teste em tmpfs.

| Prova | Windows | Linux |
|---|---|---|
| Rust 1.100.1, rustfmt, Clippy estrito com compatibilidade MSRV, build normal e otimizado | Aprovado, PE | Aprovado, ELF |
| 15 alvos Rust com os 23 novos casos obrigatórios | 324 aprovados, 8 omissões previstas | 328 aprovados, 8 omissões previstas |
| Release de processos, fila, CLI, recuperação e áreas | 17 + 46 + 15 + 49 + 29 | 17 + 48 + 15 + 49 + 31 |
| Recusa do SO na primeira e na segunda área, interrupção e conclusão terminal | Erro 32, fila preservada | Erro 13, fila preservada |
| Dez rondas de supervisão | 70/70, zero processos das fixtures nas consultas CIM antes e depois | 70/70, duas tarefas no cgroup antes e depois de cada ronda |
| Seleção de validação, dependências, documentação, processos e pacote de fonte | 164/164 | 163 aprovados e uma omissão específica de Windows |
| Integrações de metadados | 24/24 | 24/24 |
| Rust 1.89.0 e 1.90.0 | `NOT_RUN`, versões ausentes | `NOT_RUN`, versões ausentes |

A prova adicional Windows com Rust 1.95.0 em destino separado passou os 15 alvos com 324 aprovações e oito omissões previstas. As três dependências externas conservam versão e checksum e aparecem sem retirada na cache. `cargo audit --no-fetch --no-yanked` passou com a base local de 1 691 avisos, revisão `3efcfee55d810116c8a14adfd04077b56cf006b0`. A atualidade externa não foi verificada. O ZIP de fonte gerado nas duas cópias teve o mesmo SHA-256 `ed3fd8ffad22141af12e2b79c853aba0e9b2913630de8dfdb318c37d5352fd1e`.

Na medição funcional adicional, os binários otimizados produziram os mesmos bytes nas 79 páginas das duas listas disjuntas de 10 000 IDs e nas 40 páginas de 10 000 tarefas com oito campos alterados. Foram conferidos ID, campos, contagens e posição seguinte de cada página. Os 48 pares de listas de 64 IDs esparsos com semente 74192 deram as diferenças previstas nos dois SO. A projeção A2 concordou nos 36 pares de estados. A troca isolada do marcador apenas foi detetada no formato com áreas.

O HTML sintético passou em Chrome 159.0.8154.113 e Playwright 1.62.1 locais no Windows. Larguras 320, 390, 768 e 1366 px, navegação por Tab e Enter entre resumo e grupos, impressão com cinco linhas, sem transbordo horizontal, erros de consola ou pedidos externos observados. A prova de CSS confere o hash da política de conteúdo.

Em Windows, `scripts.run_ci_tests unit` passou com 1 174 aprovações e dez omissões previstas. As baterias `browser` e `keyboard` passaram 16/16 e 33/33. Em Linux, `scripts.run_ci_tests unit` falhou com quatro erros de navegador nos percursos do caderno, 1 177 aprovações e três omissões. Não encontrei Chrome, Chromium ou Edge Linux utilizável nas imagens locais verificadas. Manter a sandbox ativa e repetir a bateria com um navegador Linux preexistente elegível.

Na prova portátil complementar, o ZIP de 35 140 bytes produzido em Linux coincidiu com o de Windows (`d5dbb89684b144b46b09c972991335283d3f6956adf9879d96e66241aa391df5`). Os quatro percursos de `tests.portable_workspace` correram no Chrome de Windows com os argumentos verificados. Uma segunda cópia Linux confirmou a exportação real de 127 bytes com `scripts.workspace_notebook validate` (`2b73bc32f0e60c246baf0d884ef3630c961bfbaa9dd2e8cd013661f24bbe2dcd`). A prova portátil não substitui os quatro percursos nativos em falta.

F02.2 e F02.3 abertas. Continuam 4/47 critérios e 1/14 fases. Falta a reconciliação de áreas quando também desaparece a guarda original. O próximo passo é estabelecer, com revisão independente, que provas de posse e de fim de todos os processos podem sobreviver à perda do observador. Até lá, preservar as áreas e bloquear a retoma sem guarda. A implementação exige uma raiz protegida contra alterações concorrentes e não fornece isolamento de produção. Sem integração, CI remoto, nova autorização, execução científica ou fecho de critérios.

## F02.2 e F02.3 · Perda de todas as guardas

Reserva local #11 pelo agente em `codex/f02-11-supervisao-nativa` sobre `c8825f1c4f2aae68b2d457b607c002c74a98e145`. Âmbito nos testes de recuperação e de dependências, validadores de cobertura e documentação. Referência local de main em `6fc9b2ace7e4bc77f627f80f83c955e0c932fe49`. Sem atualização remota de reservas ou PRs.

Aceitação definida antes da alteração. Terminar o supervisor sem destrutores em execução, após o registo da interrupção e após uma libertação individual. Exigir duas tentativas interrompidas, nenhum arranque implícito, preservação das saídas restantes e estabilidade numa segunda abertura. Recusar alterações não revistas ao manifesto, à versão mínima e ao compilador fixado.

O comando `cargo update --offline` encontrou zero alterações compatíveis na cache local. A árvore para todos os alvos mantém winapi-util 0.1.11, windows-sys 0.61.2 e windows-link 0.2.1. A versão 0.101.0 de windows-sys excede o limite 0.61.* de winapi-util. O contrato de dependências verifica também o canal Rust 1.100.1, a versão mínima 1.89, a edição e a proibição de publicar. Versões externas e atualidade da base RustSec por confirmar. Sem alterações aos artefactos F01 ou aos workflows.

Extensão da reserva em `ef6854780eb97a65018c9fd0649ded71de3debdd` para `scripts/release_source.py`, `tests/test_release_source.py` e documentação. Reproduzida a aceitação de um script de compilação declarado, de `build.rs` implícito e de uma secção de funcionalidades sem mudança do lock. Exigir recusa pelo contrato partilhado de produção e verificação de fonte.

Em `ef6854780eb97a65018c9fd0649ded71de3debdd`, Rust 1.100.1, Linux x86_64 em WSL2 sem privilégios e Windows x64, passaram formatação, Clippy estrito, build, 302 e 298 testes Rust respetivamente, com oito omissões previstas por sistema. Os 37 casos de recuperação também passaram em release. A nova prova terminou o supervisor nos três pontos previstos. As dez rondas de supervisão voltaram à contagem inicial em ambos os sistemas. A base RustSec local de 1 691 avisos não indicou correspondências. A rejeição do checkout parcial na distribuição exige validar num checkout completo local sem remotos. Sem fecho de critérios, integração, ensaio científico ou revisão independente. A recuperação de áreas sem guardas continua por resolver.

## F02.2 e F02.3 · Retoma de várias tentativas sob custódia

Reserva local #11 pelo agente em `codex/f02-11-supervisao-nativa` sobre `359fa9a54f8d579a50f44f3bc7961ad898bb23e7`. Âmbito em `src/queue.rs`, `src/recovery.rs`, `src/workspace/writing.rs`, testes de recuperação e processos, validadores de cobertura Rust e documentação da F02. A referência local de main mantém-se em `6fc9b2ace7e4bc77f627f80f83c955e0c932fe49`. Sem consulta externa de reservas, PRs ou base remota.

Aceitação antes da implementação

- Antes de remover a primeira área, conferir a abertura, a tentativa, o estado, a observação da árvore e o inventário de todas as tarefas do lote. Recusar qualquer membro inválido sem consumir um prefixo de saídas.
- Revalidar a ausência das áreas antes da gravação única da fila. Uma falha de limpeza ou persistência nunca permite publicar uma parte do lote. Distinguir a gravação da fila da remoção física, que não é reversível.
- Provar recusa em cancelamento, perda de abertura e árvore viva ou incerta, incluindo processos reais. Manter as APIs anteriores, a confirmação obrigatória pelo supervisor e o formato TSV v1.
- Extensão sobre `e2d973d1fa5a8571ee8f817105fb994344c5a88a` em `tests/fixtures/custody_blocked.rs`. Exigir uma recusa real do SO durante a remoção, tanto na primeira como na segunda área. Executar em Linux sem privilégios e em Windows com um ficheiro em uso. Não contar esta prova específica nos 15 alvos.

### Evidência local da retoma

Em `e2d973d1fa5a8571ee8f817105fb994344c5a88a`, Rust 1.100.1, Linux Debian 13 x86_64 em WSL2 sem privilégios e Windows x64 10.0.26200. Formatação, Clippy estrito, compilação e `python -m scripts.run_ci_rust` offline passaram nos dois sistemas. Os 15 alvos deram 301 aprovações em Linux e 297 em Windows, com oito omissões previstas por sistema. A seleção em release passou com 130 e 126, respetivamente. As dez repetições da supervisão regressaram à contagem inicial de tarefas em Linux e não deixaram processos observados em Windows.

Em `942af373efeaacbec64761035d5eff1b09461539`, a [prova de recusa de remoção](VALIDATION.md) passou nas duas posições do lote em cada sistema. O Linux devolveu o erro 13 e o Windows o erro 32. A fila persistida manteve ambas as tentativas interrompidas. A primeira área podia já ter desaparecido quando falhou a segunda. A [recuperação](QUEUE.md#retoma-em-lote-sob-custódia) recusa a reutilização de uma área parcialmente removida.

Revisão técnica pelo agente, sem independência, do diff sobre a base reservada. A retoma com recibos separados permitia começar a limpeza sem verificar o último membro. A nova chamada valida o lote completo antes da primeira remoção. Mantêm-se a necessidade de guardas originais, o modelo de escritor único e as quotas lógicas. Faltam isolamento, limites impostos pelo SO, recuperação sem guardas e revisão independente aplicável.

Quatro imagens locais adicionais, inspecionadas sem arrancar processos, só revelaram Rust 1.100.1 e nenhum Chromium nos caminhos e pacotes verificados. Continuam por demonstrar os quatro casos de navegador em Linux e a matriz Rust 1.89 e 1.90 nos dois sistemas. Sem GitHub Actions, publicação ou execução científica. F02.2 e F02.3 abertas, 4/47 critérios e 1/14 fases. Próximo passo local possível na fila, testar interrupção do supervisor durante a limpeza e preservar a recusa de retoma sem prova de custódia.

## F02.2 e F02.3 · Continuidade da guarda e escrita limitada

Reserva local #11 pelo agente em `codex/f02-11-supervisao-nativa`, base `d267fab60f98f813f106174c89a602435cd4a24f`. Caminhos reservados em `src/{lib,queue,recovery,workspace}.rs`, submódulos de recuperação e temporários, testes associados, validadores locais de cobertura e compatibilidade e documentação da F02. A referência local de `origin/main` é `6fc9b2ace7e4bc77f627f80f83c955e0c932fe49`. Sem contactos externos, a atualidade da referência, dos PRs e das reservas remotas não foi verificada.

Aceitação local antes de editar código

- Procurar ferramentas em instalações, caches e camadas locais sem instalar pela rede. Exigir os quatro testes com Chromium em Linux e as compilações e testes efetivos em Rust e Cargo 1.89.0 e 1.90.0 por SO. Distinguir as ausências das falhas e das provas complementares.
- Conservar a identidade da tentativa e da área sob custódia durante falha do processo responsável. Testar com processos reais, reabertura e cancelamento. Recusar prova desatualizada, posse incerta ou árvore sem confirmação de saída. Nunca reconstruir autoridade a partir de caminhos ou marcadores.
- Limitar escrita cooperativa a saídas novas, declaradas e dentro das quotas antes de alterar o disco. Recusar sobreposição, ligações, substituições observáveis, falha parcial e tentativas inativas. Distinguir o limite desta API de isolamento imposto pelo SO.
- Extensão da reserva no SHA `69343b8531999dd2632b0182ab8d5cd32378916c` para `tests/{browser_support,e2e_demo_browser,test_browser_support,test_ci_runner}.py` e validadores de cobertura Python. Admitir como alternativa em Linux instalações de sistema fora do PATH, verificando a identidade e os acessos do executável antes do arranque. Manter a falha na ausência de navegador real.
- Extensão da escrita limitada em `55ebc9c6392b872beec6286d1cf7ed42af7a1611`, nos mesmos módulos Rust e respetivos testes. Reservar a dimensão antes do primeiro bloco. Confirmar a tentativa antes de cada escrita e conclusão, com cancelamento entre blocos. Erro, abandono ou falha da sincronização impedem retoma e só permitem descarte após confirmação da árvore e do inventário.
- Extensão da preparação no SHA `ea01761ec5e67807a6c2cc1e032dc03db8b5e5fa`, em `src/workspace.rs`, no submódulo de criação e nos testes de cobertura Rust. Em caso de conflito, falha curta ou pânico antes da entrega, não remover um marcador sem prova da criação exclusiva e do objeto aberto. Recusar uma cópia com os mesmos bytes desde a criação. Limpar apenas o prefixo próprio confirmado e a pasta vazia.

### Provas locais de 26 de dezembro de 2026

A [guarda conservada pelo observador](QUEUE.md#custódia-pelo-observador) relaciona a tentativa, a abertura da fila e a área atribuída antes de entregar trabalho. Se a abertura se perder depois da remoção, a confirmação antiga é recusada. A guarda original pode obter outra após observar de novo a árvore vazia e confirmar a ausência sob a mesma raiz. Uma entrada reaparecida revoga a confirmação. O [escritor por blocos](QUEUE.md#escrita-por-blocos) reserva os limites antes da criação e volta a conferir a tarefa entre blocos. Erro, abandono ou cancelamento impedem usar uma saída parcial para retomar.

Revisão técnica pelo agente, sem independência, da base indicada até `ba31cbbb30623753de19ff289c8dcd37345ae060`. Encontrei na preparação uma remoção incondicional do marcador em caso de falha da abertura exclusiva. A limpeza normal também aceitava uma cópia com os mesmos bytes no mesmo diretório. Reproduzi esta segunda falha com o novo teste em Windows sobre `ea01761`. A [preparação corrigida](../src/workspace/creation.rs) só remove um marcador criado pela própria instância e confirmado pelo ficheiro aberto. Preserva marcadores anteriores, conteúdo divergente e entradas inesperadas. Os quatro casos de regressão são obrigatórios nos dois SO.

| Prova local | Linux x86-64 GNU | Windows x86-64 MSVC |
|---|---|---|
| Ambiente | Debian 13, kernel WSL2 6.18.58.1, Python 3.13.5 | Windows 10.0.26200, Python 3.14.4 |
| Rust 1.100.1, 15 alvos | 293 aprovados, 8 omissões previstas | 289 aprovados, 8 omissões previstas |
| Quatro alvos em `release` | 123 aprovados, 6 omissões previstas | 119 aprovados, 6 omissões previstas |
| Processos, dez rondas de sete casos | 3 tarefas no grupo antes e após cada ronda | 0 processos Python da fixture antes e após cada ronda |
| Rust e Cargo 1.89.0 e 1.90.0 | Ambos `NOT_RUN` | Ambos `NOT_RUN`. Controlo adicional 1.95.0 com 289 aprovações |
| Suporte e caderno no navegador | 31 de suporte aprovados, 4 erros por ausência de navegador | 31 de suporte e 4 percursos aprovados com Chrome 159.0.8154.113 |
| Descoberta Python integral | 1 184 testes, 1 177 aprovados, 3 omissões previstas e os mesmos 4 erros | 1 184 testes, 1 174 aprovados e 10 omissões previstas |

A prova Rust e a de processos usam a revisão de código acima. O [protocolo nativo](VALIDATION.md#supervisão-nativa-da-fila) inclui formatação, Clippy com avisos e incompatibilidades com o mínimo tratados como erros, compilações normal e otimizada, `python -m scripts.run_ci_rust --toolchain 1.100.1`, 22 casos de metadados e verificação dos estados de saída. Em Linux usei a imagem local `sha256:fea599573ea800cd85d0f1a6b0c4f7fce52b7c929f7162dc4d94d8b7929f704a`, sem rede externa ou volumes do anfitrião, com UID 65534 e sem capacidades adicionais. Em Windows, a amostragem CIM confirmou processos ativos e ausência final dos processos observados. A auditoria local do `Cargo.lock` com cargo-audit 0.23.0 não encontrou correspondências nem avisos entre os 1 691 registos da revisão RustSec `bc59f0e1a3b483937cc168f612e1fee83e0216ec`. Não houve atualização remota nem consulta de retiradas no registo.

As linhas de navegador e descoberta Python são de `ea01761ec5e67807a6c2cc1e032dc03db8b5e5fa`, antes da correção adicional do marcador. Com `python -m scripts.run_ci_tests`, as baterias `browser` e `keyboard` no Windows passaram 16 e 33 casos. Nos quatro percursos do caderno, o ZIP de Linux coincidiu byte a byte com o de Windows. Chrome correu no Windows e Linux validou as exportações. Esta prova de portabilidade não satisfaz o requisito do navegador em Linux.

A pesquisa local incluiu nomes canónicos e abreviados, manifestos Rust, diretórios do sistema, caches de desenvolvimento, instaladores, WSL e 162 camadas distintas de 36 imagens Linux. Numa 37.ª imagem, sem iniciar processos, conferi os 59 caminhos de navegador, 12 seletores de Rust e os 378 pacotes presentes. O único manifesto encontrado nessa sondagem indicava Rust 1.100.1. As buscas em arquivos e caches tiveram exclusões e entradas indisponíveis. O seletor abreviado `1.95` conduziu a Rust e Cargo 1.95.0 no Windows, confirmado por versão efetiva, compilação e testes. Não encontrei instalações utilizáveis de 1.89.0 ou 1.90.0 nem navegador Linux. A [descoberta do navegador](VALIDATION.md#quatro-percursos-do-caderno) inclui mais oito destinos fixos de sistema sob controlo de root. A ausência continua a gerar erro.

**Continuam abertas F02.2 e F02.3.** Mantêm-se 4/47 critérios e 1/14 fases. Para repetir as células em falta são necessários um navegador Linux compatível com a sandbox e distribuições nativas verificadas das duas versões de Rust por SO. Falta a reconciliação após perda da própria guarda, a imposição das quotas e da contenção pelo SO e a revisão independente aplicável. Nenhuma operação administrativa do TSV substitui a comprovação da limpeza. Sem contactos externos, GitHub Actions, publicação, integração, execução científica ou fecho de critérios.

## F02.2 e F02.3 · Verificação local e libertação dos temporários

Reserva local #11 pelo agente em `codex/f02-11-supervisao-nativa`, base `57ed47d2efdb4b81ac1b2bdc4c0f43128f06aaa5`. Âmbito em `src/{lib,queue,recovery,workspace}.rs`, testes de fila, intercâmbio, temporários e navegador, validadores locais de cobertura e compatibilidade e documentação associada. A referência local de `origin/main` mantém-se em `6fc9b2ace7e4bc77f627f80f83c955e0c932fe49`. Sem consulta externa de PRs ou reservas, GitHub Actions, publicação, execução científica ou alteração das permissões.

Aceitação local antes de editar código

- Exercitar os quatro testes do caderno com navegador real e sandbox ativa. Conservar qualquer erro e distinguir o SO do navegador do SO que produz o pacote.
- Exigir Rust e Cargo 1.89.0 e 1.90.0 efetivos por SO. Só contar uma versão com compilação e testes nativos no SHA indicado. Não instalar pela rede nem substituir a versão em falta.
- Ligar a retoma de uma tentativa interrompida à observação da árvore vazia e à remoção explícita da sua área temporária. Recusar diretórios desaparecidos ou substituídos, entradas não declaradas, quotas excedidas, cancelamento e confirmações desatualizadas. Não criar um executor ou alterar a política de isolamento.
- Extensão da mesma reserva em `src/workspace/removal.rs` e respetivos testes. Preservar entradas novas e substituições observáveis entre o inventário e a remoção. Manter a área sob guarda antes do arranque da árvore de teste, incluindo em falha ao reabrir a fila. Não emitir confirmação em caso de remoção parcial.
- Em `tests/queue.rs`, provocar a morte do processo que detém a guarda. Exigir a recolha dos dois processos, preservação da área sem dono e ausência de retoma implícita mesmo após o cancelamento e a limpeza de uma segunda tarefa na mesma raiz.

### Resultados locais de 26 de dezembro de 2026

F02.2 e F02.3 continuam abertas. A contagem mantém-se em **4/47 critérios e 1/14 fases**. Revisão técnica por agente, sem independência. Não se alteraram as decisões de F01, a política de autorização, o isolamento de produção, os workflows ou as dependências. Sem integração, CI remoto ou prova científica.

A [guarda de temporários](QUEUE.md#retoma-com-guarda-de-temporários) associa a primeira tarefa e o plano de saídas antes de entregar a pasta. A reabertura recusada com os descendentes vivos preservou os ficheiros. A [remoção seletiva](QUEUE.md#saídas-declaradas-e-remoção-seletiva) recusou substituições observáveis, preservou entradas tardias e bloqueou uma segunda recolha após remoção parcial. Um cancelamento concorrente impediu a retoma de todo o lote. O caminho administrativo anterior permanece disponível para compatibilidade.

O [protocolo local](VALIDATION.md#supervisão-nativa-da-fila) correu em cópias completas e descartáveis de `bbde5c9f09073442161a71c31e122edc0a1488c9`. Ambos os SO usaram Rust 1.100.1 em x86-64, compilador `20ddd01716a87c0fcf06ae4752d85a4abc15bcdf`. Linux usou a imagem Debian 13 local `sha256:fea599573ea800cd85d0f1a6b0c4f7fce52b7c929f7162dc4d94d8b7929f704a` em WSL2, com rede externa desativada, UID 65534, sem capabilities ou volumes do anfitrião, raiz só de leitura e limites conferidos de CPU, memória e processos. Windows usou o anfitrião 11, compilação 26200. Nenhuma prova equivale a uma avaliação independente da sandbox.

| Prova | Linux GNU | Windows MSVC |
|---|---|---|
| Rust 1.100.1, formatação, Clippy com avisos e incompatibilidades de versão mínima tratados como erros, compilação normal e otimizada | Aprovados, ELF | Aprovados, PE |
| Testes Rust em 15 alvos | 263 aprovados, 8 omissões previstas | 259 aprovados, 8 omissões previstas |
| Repetição otimizada de processos, fila, retoma e temporários | 11 + 48 + 13 + 31 aprovados | 11 + 46 + 13 + 29 aprovados |
| Dez rondas de sete provas de supervisão | 70 aprovadas, 3 tarefas no cgroup antes e depois de cada ronda | 70 aprovadas, 0 processos de teste residuais por consulta CIM |
| Rust 1.89.0 e 1.90.0 | `NOT_RUN` para ambas | `NOT_RUN` para ambas |
| Compatibilidade adicional com Rust 1.95.0 | Não disponível | 259 aprovados, 8 omissões previstas |

As consultas locais por versão não localizaram os executáveis de rustc e Cargo 1.89.0 ou 1.90.0 em nenhum dos dois ambientes. A análise estática e a prova adicional em Windows não completam a matriz. Em `b44b8a9224139368ef802f0a0d6cf1145da844af` a auditoria local de `Cargo.lock` com cargo-audit 0.23.0, sem atualização, não encontrou avisos na base RustSec `bc59f0e1a3b483937cc168f612e1fee83e0216ec` de 1 691 entradas. A consulta de retiradas remotas ficou desativada. As versões, hashes e o estado de retirada no índice local das três dependências externas foram conferidos separadamente.

Nos dois SO, a morte forçada do processo que mantinha a guarda deixou a tarefa interrompida e o seu ficheiro parcial intacto. A tarefa seguinte usou uma pasta diferente, mesmo com o mesmo plano de saídas. Só o dono exterior do teste eliminou a área antiga, depois de recolher os processos. Esta prova cobre preservação e ausência de retoma implícita. Não transfere a posse dos temporários para outro supervisor.

Os [quatro percursos do caderno](VALIDATION.md#quatro-percursos-do-caderno) em `e3fd18fd751758341e367f01a7ac3b2b3d2576a8` passaram em Chrome 159.0.8154.113 no Windows. DevTools confirmou plataforma comunicada, perfil, argumentos previstos e ausência das opções proibidas verificadas. Passaram também os 16 testes de navegador, os 33 de teclado e os 27 testes de descoberta e suporte. Na bateria Python Windows passaram 1 170 testes e houve dez omissões previstas. Os 27 testes de descoberta e suporte passaram igualmente em Linux. A imagem não contém navegador compatível. Os quatro erros nativos mantêm-se explícitos e a bateria Python Linux falhou com 1 173 aprovações, três omissões previstas e esses quatro erros.

Na prova de portabilidade, o ZIP de 35 140 bytes produzido em Linux coincidiu com o ZIP Windows (`d5dbb89684b144b46b09c972991335283d3f6956adf9879d96e66241aa391df5`, SHA-256). Após os quatro percursos no Windows, um segundo contentor Linux voltou a validar os 127 bytes da exportação real (`2b73bc32f0e60c246baf0d884ef3630c961bfbaa9dd2e8cd013661f24bbe2dcd`). O navegador deste percurso correu exclusivamente em Windows.

**Próximos passos.** Disponibilizar por via local de confiança um Chromium Linux compatível com a sandbox ativa e as toolchains Rust 1.89.0 e 1.90.0 completas por SO. Repetir as células ainda em falta no mesmo SHA. Na F02, provar a reconciliação após perda do dono da guarda e a contenção efetiva de escrita, rede e recursos, com revisão independente e autorização aplicáveis antes de usar um executor real. Sem esses requisitos não declarar fecho nem autorizar execução.

## F02.2 · Supervisão nativa e perda do supervisor

Continuação local da #11 pelo agente em `codex/f02-11-supervisao-nativa`, base `ec4e4f51cf6e8b32b6d2567b86266e150055ea04`. Reserva de `tests/test_process_tree.py`, auxiliares sintéticos em `tests/fixtures/`, testes da fila e dos processos de intercâmbio, contrato de metadados da fila em `src/queue.rs`, instruções e prova local em CORE, VALIDATION, ENGINEERING, STATUS e ROADMAP. Última referência disponível de `origin/main` em `6fc9b2ace7e4bc77f627f80f83c955e0c932fe49`, sem consulta remota de main, PRs ou reservas por decisão do proprietário.

Exigir a versão Rust fixada em ambos os sistemas, testes nativos completos e comparação com a reabertura real. Distinguir a morte do líder da perda do supervisor. Confirmar a identidade e o fim dos descendentes antes de considerar a limpeza concluída. Testar falha de captura e observação, cancelamento concorrente, prazo, incerteza e preservação de operações alheias. Só processos de teste próprios e temporários exclusivos. Sem executor, alteração de isolamento ou de autorização, execução científica, contacto externo ou GitHub Actions.

Extensão da reserva #11 em `fab064f59d139950da32fc80757d42bbf2d2b0af` aos validadores locais `scripts/ci_{python,rust}_baseline.py`, `scripts/run_ci_{tests,rust}.py` e respetivas regressões. Os relatórios nativos continham 21 testes Rust além dos nomes exigidos. Exigir também as identidades F02 das duas plataformas, do diagnóstico de reabertura e da prova de árvores reais, conservando todas as anteriores e as mesmas regras de omissão. Sem alterar workflows.

### Provas de 26 de dezembro de 2026

Resolvido o bloqueio nativo de Rust em Linux. Na base reservada passaram a formatação, Clippy e a compilação, mas falharam os oito testes de intercâmbio com `NotFound`. A imagem Debian disponibiliza `python3` sem o alias `python`. O commit `b8b2586782b683e0b7f1c88051246a67d505bdc9` corrigiu a chamada isolada da fixture. Os oito testes passaram nos dois SO.

O [protocolo local](VALIDATION.md#supervisão-nativa-da-fila) foi executado no SHA de código `02708c9a4653dd051712af9d84c1699216c8502e`. Cópias descartáveis completas, sem remotos, verificadas com `git fsck --full --strict`. Rust 1.100.1, commit `20ddd01716a87c0fcf06ae4752d85a4abc15bcdf`. Mesmo SHA-256 do manifesto rustup nos dois SO, `b204f61c687c86eaf5940ceb0d338c8438c40e84e028d01ff0cc83c1767acb58`.

| Prova | Linux x86-64 | Windows x86-64 |
|---|---|---|
| Ambiente | Debian 13 sobre WSL2 6.18.58.1, CPython 3.13.5, GNU | Windows 11 26200, CPython 3.14.4, MSVC |
| Formatação, Clippy sem avisos, build offline normal e otimizado | Aprovados, ELF | Aprovados, PE |
| Rust em 14 alvos | 239 aprovados, 8 omissões previstas | 235 aprovados, 8 omissões previstas |
| Repetição otimizada de processos, fila e diretórios | 9 + 47 + 28 aprovados | 9 + 45 + 26 aprovados |
| Integrações de metadados com o binário nativo | 22 aprovadas | 22 aprovadas |
| Supervisão, dependências e reabertura | 21 aprovados | 21 aprovados |
| Validadores de testes e ligações documentais | 66 aprovados, uma omissão exclusiva de Windows | 67 aprovados |
| Sete testes de supervisão em dez rondas | 70/70, 4 tarefas no cgroup antes e após cada ronda | 70/70, zero processos das fixtures no CIM antes e após cada ronda |

O contentor usou a imagem já disponível `sha256:fea599573ea800cd85d0f1a6b0c4f7fce52b7c929f7162dc4d94d8b7929f704a`, sem pull, rede, montagens do anfitrião ou privilégios. Raiz só de leitura, áreas temporárias limitadas, UID 65534, capacidades efetivas nulas, seccomp ativo, proibição de novos privilégios, 2 CPU, 2 GiB e 128 tarefas. Confirmada a remoção por nome exclusivo e etiqueta. Esta imagem local de desenvolvimento não foi qualificada para produção.

A [prova de supervisão](QUEUE.md#supervisão-e-retoma-observada) confirmou a morte do supervisor e o fim dos dois descendentes sem terminar a segunda árvore. A observação inconclusiva manteve a tentativa interrompida. A confirmação válida permitiu recolocação explícita e início da tentativa 2 só nos metadados. As quatro combinações de SO e perfil de compilação coincidiram nos códigos 0, 3 e 2 e nos bytes de cada resposta. O caso coerente preservou 3 007 tentativas em nove tarefas, com duas interrupções. SHA-256 do JSON `3dab628d7e9f76cdc29e8e287b96f6617802eafb0f376288d12bd438bc7ba8ee`.

O manifesto e o lockfile ficaram inalterados. A cache local confirmou as três checksums e indicou que as versões não tinham sido retiradas. `cargo audit --no-fetch --no-yanked` não reportou vulnerabilidades com os 1 691 avisos da base local `bc59f0e1a3b483937cc168f612e1fee83e0216ec` de 24 de dezembro. A prova de compatibilidade Rust 1.89.0 e 1.90.0 não foi executada por ausência das versões locais.

O SHA documental `59a5bd1f049f0c6333765ab3dc6c187e1ee0065e` repetiu as provas nativas da tabela. A bateria Python alargada descobriu 1 175 testes. Windows teve 1 165 aprovações e dez omissões. Linux teve 1 168 aprovações, três omissões e quatro erros de navegador nos módulos `test_workspace_notebook` e `test_workspace_package`. Chromium Linux indisponível. Sem dispensa de testes nem alteração da sandbox.

A verificação dos descartáveis encontrou três ficheiros de bytecode no checkout. O modo isolado de CPython ignora a variável que os desativa no pai. A fixture passou a impedir a escrita antes de importar os auxiliares e a conferir também o fecho dos handles do líder suspenso.

No SHA de código `58d768657534d161772f68b538ff670643d93e0f`, as provas nativas da tabela e a bateria alargada repetiram os resultados, incluindo os quatro erros de navegador em Linux. A omissão no grupo de 67 testes é `test_windows_junction_to_outside_is_refused`, executado em Windows. Passaram ainda 91 testes locais do roadmap e do inventário de upstreams em cada SO. Nenhum ficheiro de bytecode em `scripts` ou `tests/fixtures` após as provas nativas nos dois SO. A auditoria numa cópia limpa da mesma revisão da base de avisos reproduziu o relatório byte a byte, sem incorporar ficheiros locais não seguidos.

Revisão técnica pelo agente, não independente, do diff entre a base reservada e o SHA de código. Corrigidos o alias do intérprete, a retoma atrasada, a perda de observação, a leitura dos marcadores e a recolha em erro. A perda do supervisor foi ensaiada com observador exterior ativo, processos próprios e topologia conhecida. O resultado não qualifica árvores arbitrárias, perda simultânea do observador, isolamento de produção ou execução científica. Não houve consulta externa, GitHub Actions, publicação, integração ou alteração de permissões. Mantêm-se 4/47 critérios e 1/14 fases. Para a aceitação F02.2/F02.3 falta revisão independente e prova do percurso real, incluindo contenção desde a criação e libertação coordenada de recursos, antes da integração e validação pós-merge.

### Revalidação Linux exata do SHA `ca005e44144548392f3e063a40aee24aa678e9f5` — 27 de dezembro de 2026

O código F02 não mudou desde `19c0b7c1b0541d66c0bd6e102b3ab0fa354d5377`; `ca005e4` acrescenta apenas evidência documental. A cópia Linux foi reconstruída dos objetos Git locais, sem remotos; `git fsck --full --strict` passou. A referência `6fc9b2ace7e4bc77f627f80f83c955e0c932fe49` foi usada apenas como fotografia congelada para validar a estrutura, não como main atual.

| Prova no SHA atual | Linux x86-64 | Windows x86-64 |
|---|---|---|
| Ferramentas | Imagem local Debian 13, Python 3.13.5, Rust/Cargo 1.100.1 | CPython 3.14.4, Rust/Cargo 1.100.1, evidência anterior no mesmo código |
| Árvore locked/offline, formatação, Clippy com `-D warnings -D clippy::incompatible_msrv`, builds debug/release | Aprovados | Aprovados na evidência anterior |
| Rust | Runner de 15 alvos: 302 aprovados, 8 omissões previstas | Runner de 15 alvos: 298 aprovados, 8 omissões previstas |
| Rust release: intercâmbio, fila, recuperação e áreas | 131 aprovados, 6 omissões previstas | Seleção release aprovada na evidência anterior |
| Python F02, dependências e distribuição | 51/51 aprovados (`test_process_tree`, `test_dependency_lock`, `test_queue_recovery`, `test_release_source`) | 51 testes aprovados na evidência anterior |
| Python CI e documentação | 66 aprovados, 1 omissão prevista (`test_windows_junction_to_outside_is_refused`) | 67 aprovados na evidência anterior |
| Integração metadata e pacote fonte | 22/22 aprovados, incluindo build offline do ZIP de fonte | Evidência anterior preservada |
| Supervisão repetida | 70/70; `pids.current` ficou em 1 antes e depois de cada ronda | 70/70; zero processos das fixtures no CIM após cada ronda |
| Pacote fonte gerado em Linux neste SHA | ZIP `e4120d0922324de50be9da27a694db4143aace21bd3249d1207adf37378b585e0`; CycloneDX `d23b5e18f20a19a9c4d03e1966e6fc08d1a2c4945cac11813f3b227baffa1b3c` | Não regenerado neste lote |

A imagem local `apollo-acceptance-gh-689:20261226` tem digest `sha256:70dbf50b5d553898100308e1a24e282a75ccacee677a60364693d33cc8e5bc44`. Todos os comandos usaram `--pull=never`, rede desativada, sistema de ficheiros raiz só de leitura, montagens de fonte, Git e Cargo só de leitura, capacidades retiradas e `no-new-privileges`; os artefactos de build ficaram em `tmpfs`. O contentor correu como UID 0, pelo que esta validação não qualifica uma sandbox rootless nem isolamento de produção. As três crates — `winapi-util 0.1.11`, `windows-sys 0.61.2` e `windows-link 0.2.1` — coincidem com o lockfile e checksums da cache local.

`python3 -X utf8 -m scripts.check_roadmap --main-ref 6fc9b2ace7e4bc77f627f80f83c955e0c932fe49` confirmou 4/47 critérios. F02.2 e F02.3 continuam abertas. Ainda faltam Rust 1.89.0 e 1.90.0 nos dois SO, navegador Linux compatível, reconciliação após perda da guarda, revisão independente e qualificação da contenção e libertação de recursos. A fila não adota nem apaga automaticamente áreas órfãs; uma confirmação de processo fornecida pelo chamador não autentica uma observação do SO. Sem GitHub Actions, publicação, integração, contactos externos, execução científica ou fecho de critérios.

### F02.2 — Inventário de áreas candidatas após perda das guardas

Continuação local da reserva #11 em `codex/f02-11-supervisao-nativa`, a partir de `9c7f8d484cb58c24ca1e250977084a769d003e37`. Âmbito acrescentado: `src/main.rs`, `src/workspace.rs`, `src/workspace/inventory.rs`, `tests/queue_cli.rs`, validadores da matriz Rust e documentação de F02. A fotografia local de `origin/main` permanece `6fc9b2ace7e4bc77f627f80f83c955e0c932fe49`; não houve contacto externo nem atualização de PRs ou reservas.

`describe-workspaces 1 caminho` identifica nomes que seguem a convenção de criação e apresenta apenas metadados. O varrimento rejeita mais de 10 000 entradas e limita a saída a 256 candidatos, reportando os omitidos. Marcador presente significa apenas ficheiro pequeno, regular e de ligação única; não confirma posse, tarefa, fila ou estado dos processos. O comando não lê marcadores nem saídas, não percorre subpastas, não altera ficheiros e fixa como falsas a verificação de snapshot, posse, ausência de processos, retoma, limpeza e execução.

| Validação local | Linux x86-64 | Windows x86-64 |
|---|---|---|
| Ambiente | Debian 13 local, Python 3.13.5, Rust/Cargo 1.100.1; UID 65534, sem rede e fonte/cache só de leitura | Windows 11 x64, CPython 3.14.4, Rust/Cargo 1.100.1 |
| Formatação, Clippy estrito, build locked/offline debug e release | Aprovados | Aprovados |
| Runner Rust, 15 alvos | 305 aprovados, 8 omissões previstas | 301 aprovados, 8 omissões previstas |
| Validação de CI e documentação Python | Não executada neste lote | 82 testes aprovados |
| Dependências, recuperação da fila e árvore de processos Python | Não executados neste lote | 21 testes aprovados |
| Roadmap | Não executado neste lote | `check_roadmap` confirmou 4/47 contra a fotografia local de `origin/main` |

Os testes Rust incluem estados ausente, presente não verificado e hard link, preservação de conteúdo, 257 candidatos adicionais para a fronteira de saída, recusa acima de 10 000 entradas e argumentos CLI inválidos. `git diff --check` passou. A enumeração é uma pista de revisão humana, não reconcilia áreas. F02.2/F02.3 continuam abertas: falta associação autenticada, observação da árvore de processos e reconciliação após perda das guardas. Nenhum critério foi encerrado; não houve execução científica, GitHub Actions, publicação ou integração.

## F02.2 · Conferência local da reabertura

Reserva local #11 da frente A2 pelo agente em `codex/f02-11-recuperacao-local`, base `d8f5125fcd5f7d1d24b6824482fedc07ecc91ba1`. Âmbito em `scripts/queue_recovery*.py`, testes de fila e navegador, exemplos próprios em `tests/fixtures/queue-*`, README, núcleo, validação, engenharia, estado e roadmap. Sem alteração à execução, permissões, isolamento, filas do operador ou contratos v1. A comparação existente apresenta pares de estados, mas não responde se a segunda descrição corresponde à reabertura imediata.

| Prova local | Aceitação |
|---|---|
| Projeção | Preservar todas as tentativas, a ordem, a primeira tarefa em espera e os estados finais. Só `running` passa a `interrupted`. |
| Conferência | Distinguir falta, adição, conflito de identidade, tentativa alterada e transição inesperada mesmo quando os totais coincidem. Separar divergência de erro. |
| Persistência sintética | Confrontar as descrições antes e depois com `Queue::open` e `describe-queue 1` reais do projeto. Conferir a segunda abertura. |
| Relatório | JSON e HTML locais, sem identificadores, com recusas de entradas inválidas, saídas preexistentes e relatórios modificados. Testar Windows, Linux e teclado no navegador disponível. |

Continuação da mesma reserva #11 no SHA `8ea95cdc921444ce7857ff92affa348f20eae016` para ligar a conferência às exportações A2. A medição das duas exportações anteriores encontrou tabelas de 704 px numa área de 270 px. Em `scripts/a2_view*.py`, `scripts/metadata_html.py`, auxiliares de fila, testes, documentação de metadados e ficheiros já reservados, exigir uma vista opcional sem rolagem horizontal, ligação apenas a agregados coincidentes e preservação byte por byte da geração e verificação v1.

Extensão #11 na base `b94e1b890facaf5262bbe97533ddff91d4bfdd83` em `src/queue.rs`, `src/main.rs`, `tests/queue_cli.rs`, `tests/e2e_metadata.py` e documentação já reservada. A única descrição Rust da fila obriga a emitir identificadores para conferir uma reabertura. Exigir um diagnóstico nativo só por stdin sobre dois TSV completos, sem novas dependências ou escrita na fila. Confrontar com a abertura sintética e com o diagnóstico Python. Distinguir divergência, dados inválidos e falhas de transporte, sem revelar registos.

### Resultados locais da conferência

- `8ea95cdc921444ce7857ff92affa348f20eae016` introduziu a [projeção e conferência da fila](QUEUE.md#conferência-de-reabertura). Duas das nove tarefas passam de em curso a interrompidas. Permanecem 3 007 tentativas, duas tarefas canceladas e uma falhada. O controlo negativo troca estados e tentativas mantendo os totais. Há duas transições inesperadas, uma subida e uma descida de tentativas. O código 3 distingue a divergência dos erros 1 e 2.
- `b94e1b890facaf5262bbe97533ddff91d4bfdd83` acrescentou a [vista de leitura A2](METADATA.md#vista-de-leitura-a2). A vista confere o ZIP ou JSON e só inclui o diagnóstico se os dois documentos reproduzirem todos os agregados da fila. A exportação canónica de referência manteve o SHA-256 `eb258694e7ef60f7511c8a2999a279744232b81ffc199b84cb01e0e3c3a0426b`. Foram recusados um HTML modificado com manifesto recalculado e um par com totais iguais mas estados trocados.
- `a76617b87a095bf081c965ce7a27c6df4c460679` acrescentou `check-queue-recovery 1` ao núcleo. Os dois TSV são verificados em memória, sem exportar chaves. A prova de saída abrupta e morte forçada usa bytes persistidos pelos processos próprios de teste. Foi detetada uma intervenção após a reabertura. Os 36 pares de estados concordaram com o diagnóstico Python e uma alteração apenas na última das 10 000 tarefas foi detetada.

No Windows x64, Clippy sem avisos, formatação e compilação offline com Rust 1.100.1. Na revisão nativa passaram 230 testes Rust em 14 alvos, com oito omissões previstas, e os 22 testes de integração de metadados. Na revisão da vista com Python 3.14.4, a bateria completa registou 1 170 testes, com 1 160 aprovados e dez omissões previstas. A primeira tentativa com 3.12.16 expôs incompatibilidade de versão, codificação e recusa correta do clone parcial. Para a prova completa foram reconstituídos os objetos alcançáveis do SHA exato numa pasta temporária sem remotos, sem objetos em falta, com `git fsck --full --strict`. Foi usado UTF-8 no pai e nos filhos.

Com Chromium local, a seleção do binário em cache e os limites a ligações externas mantiveram a sandbox do navegador. Passaram os 14 testes de navegador e os 33 de teclado. As três páginas da fila apresentaram 448 células em 24 combinações de página e largura. Nas quatro vistas A2, verificados acesso por teclado, hashes declarados, matrizes, semântica e largura de 154 tabelas em 28 combinações de 320 a 1 280 px. As exportações anteriores são preservadas. Sem leitor de ecrã nem teclado físico.

Em Linux x64, os 17 testes dos novos diagnósticos passaram no contentor Ubuntu descartável de leitura limitada, sem rede, montagens do anfitrião ou privilégios, Python 3.12.3 e módulos portáteis verificados de 3.12.16. Os seis documentos da fila e quatro vistas A2 foram reproduzidos byte por byte face ao Windows. Verificação de cada vista a partir do ZIP e do JSON. Rust e Chromium nativos em Linux não foram ensaiados neste lote.

Revisão técnica pelo agente, sem independência, dos diffs entre a base reservada e os três SHAs acima. Corrigidos o reconhecimento de entradas nulas, a distinção de falhas de transporte, o acesso em ecrãs estreitos e a dependência desnecessária de `unittest.mock` na preparação de exemplos. Sem alterações à política, ao isolamento ou às operações da fila. Trabalho local solicitado pelo proprietário, sem contactos, GitHub Actions, publicação, integração ou fecho de critérios. Mantêm-se 4/47 critérios e 1/14 fases. Para avançar na aceitação da F02.2, repetir as provas nativas em Linux com a ferramenta aprovada disponível e cumprir a [revisão da supervisão e limpeza](QUEUE.md#f022--revisão-técnica-do-isolamento-de-processos).

## F02.1 · Catálogo portátil e verificação no navegador

Continuação da reserva local #9 pelo agente em `codex/f02-9-a2-recursos-locais`, base `944228f3da0509c3bd88fedff6fead1aa7a9c00b`. Âmbito em `scripts/catalog_*`, formato e leitura comum de pacotes, testes correspondentes, README, roadmap, estado, validação, engenharia e metadados. O ensaio inicial no Chromium com 375 px deixou apenas 319 px visíveis para tabelas de 865 e 850 px. Exigir leitura sem deslocação horizontal, sem perda de cabeçalhos, operação por teclado e conferência integral da comparação guardada com os mesmos dados projetados. Preservar JSON e pacotes anteriores.

A revisão de código local `c8107e4829eeebdae7201438bcc2ff95bd54be2b` acrescenta [a comparação portátil](METADATA.md#comparação-portátil-do-catálogo) e conserva o JSON anterior. O teste com 32 identificadores de 64 caracteres em 320 px revelou 3 828 px até à primeira tabela. Depois de recolher o índice longo foram medidos 326 px, com acesso ao último descritor por teclado. A tabela usa rótulos por célula no ecrã estreito. A conferência volta a gerar todos os membros, incluindo instruções e HTML, mesmo quando os hashes foram refeitos.

- Windows x64, Python 3.12.16 e Chromium Headless 161.0.8219.4 local. Passaram 143 testes de catálogo, recursos, limites, telemetria, pacotes, navegador e infraestrutura de testes, mais 31 em `tests.e2e_keyboard` com seleção local do executável. No Playwright sem rede e com JavaScript da página desligado, as duas comparações sintéticas passaram em 320, 375, 768, 1 056, 1 057 e 1 280 px. Conferidos 1 296 valores apresentados em 36 tabelas face ao JSON, cabeçalhos na árvore de acessibilidade, detalhes abertos, percurso de ida e volta e ausência de deslocação horizontal. Os 12 pedidos observados carregaram apenas os dois documentos locais.
- Linux x64, Python 3.12.3 de Ubuntu da cache e módulos portáteis verificados de 3.12.16. Passaram os 20 testes de catálogo e os dois ZIPs do Windows foram conferidos no contentor descartável, só de leitura, sem rede, privilégios ou montagem do anfitrião. As duas saídas de cada formato coincidiram byte por byte com o Windows. SHA-256 dos ZIPs de demonstração Linux/Linux `da23b3ceec6c4ddfaf06103e0e819278a276192ac6fa5c6242cd3706e8bf8ba6` e Linux/Windows `9b2c94d14ca6ed978d62669883101c7ff7cc24e5991717bd8a42bf5c0acb2470`. Estes exemplos incluem projeções sintéticas de VRAM.

Revisão técnica pelo agente, sem independência, do diff entre a base reservada e a revisão de código. Verificados limites, privacidade das projeções, recusas e navegação. O proprietário solicitou validação e avanço locais. Sem leitor de ecrã físico, navegador em Linux, consulta remota, CI, publicação ou alteração de permissões. O próximo passo local é verificar a recuperação das descrições de fila com o contrato Rust. Permanecem 4/47 critérios e 1/14 fases.

## F02.1 e F09.1 — comparação do catálogo local

Reserva local #9 pelo agente em `codex/f02-9-a2-recursos-locais`, base `fba7c75cb929aafa058b6ad89efcc768dc8c9a55`. Âmbito em `scripts/catalog_changes.py`, testes correspondentes, README e estado. Aceitação por comparação de todas as linhas com a projeção individual, preservação de dados desconhecidos e recusa de entradas inválidas. Sem execução de adaptadores ou seleção de recursos.

A revisão local `fc545d8181192b8278679d229d6105495cf5615e` acrescenta [a comparação de duas observações](../README.md) em HTML e JSON para até 32 descritores. O [primeiro inventário sintético](../tests/fixtures/catalog-observation-1.json) e o [segundo](../tests/fixtures/catalog-observation-2.json) exercitam a passagem de uma margem positiva a negativa. O programa recusa substituir resultados e mantém os dados de telemetria de cada lado separados.

No Windows x64, Python 3.12.16, passaram 49 testes dos módulos de catálogo, recursos, limites e telemetria. No Linux x64, os sete testes de `test_catalog_changes` passaram em Ubuntu da cache com Python 3.12.3 e módulos portáteis verificados de 3.12.16. O contentor descartável correu sem rede, sem privilégios e sem montagem do anfitrião. As duas comparações sintéticas Linux com Linux e Linux com Windows, com fontes de VRAM diferentes, geraram quatro saídas idênticas nos dois sistemas. O HTML foi verificado estruturalmente, sem ensaio em navegador.

Revisão técnica pelo agente, sem independência. Trabalho preparatório local, sem consulta remota nem integração. F02.1 e F09.1 continuam abertas. Contagem de 4/47 critérios e 1/14 fases.

## F02.1 e F09.1 — variações de recursos em A2, 25/12/2026

Extensão da reserva local #9 na base `739ca4269595b9d950a69282e97873701389e73a` pelo mesmo agente, para os consumidores `adapter_resources` e `adapter_catalog`, leitura de inventário partilhada com A2, testes e documentação. Verificar os modos de processo, a concordância entre as três apresentações e a manutenção dos formatos históricos. Sem criar regras de admissão, seleção ou novos acessos.

Na validação conjunta da #9 na revisão `a1eb097e3356582d123746c12efbf369cf04e294`, reservar também o auxiliar de testes `probe_environment` e os três consumidores comuns em `tests/test_hardware_inventory.py`, `tests/test_roadmap.py` e `tests/test_release_source.py`. Reutilizar apenas os trechos correspondentes da correção local `17777373cb8e46cd2dcb557411657f30c8fd8596` já presente na #7. A ordem de execução dos testes não pode alterar o ambiente herdado pelos processos Git.

Em `a1eb097`, a [matriz com limites do processo](ADAPTERS.md#matriz-com-limites-do-processo) passou a aceitar a mesma observação bruta ou reduzida que o relatório A2. Cada uma das 32 linhas pode consultar até 256 registos por fonte. Os testes cobrem ausência, zero, estado parcial, limites, origem incoerente, campos repetidos, independência entre linhas e as versões anteriores. Revisão técnica por agente — não independente.

- Windows x64, Python 3.14.4 e Rust 1.100.1, cópias completas dos objetos locais de `a1eb097`. Em `python -B -m scripts.run_ci_tests unit` passaram 1 128 de 1 138 testes, com 10 omissões de plataforma previstas. Passaram os 20 de `python -B -m scripts.run_ci_tests metadata`, incluindo a reconstrução offline do pacote de código-fonte. Formatação, compilação e Clippy passaram. Os dois comandos documentados recusaram substituir ficheiros. Um leitor sem elevação confirmou a taxa de 455 por 10 000, 512 MiB de memória do grupo e 32 processos num Job Object temporário.
- Linux x64, Ubuntu da cache local, Python 3.12.3 com biblioteca portátil verificada, sem rede. Passaram os 32 testes dos três módulos de limites e de `test_catalog_process_limits` em cada uma das duas configurações de cgroup descritas abaixo. Com meio processador de quota, as três linhas concordaram com a consulta direta dos limites medidos. As 12 saídas sintéticas da matriz para três exemplos, dois formatos e duas representações foram idênticas às do Windows. As 18 exportações A2 e as oito comparações também coincidiram. O leitor recusou as três projeções com reserva simulada. Não se executou a bateria Linux completa.
- A ordem adicional `test_roadmap` antes de `test_adapter_resources` revelou uma falha que a descoberta alfabética não detetava. Após `199730b1ec2b8d5daa2a6d55e9e9d37d7167be2b` passaram os 135 testes dirigidos, com os testes de documentação, inventário do Job Object e matriz no mesmo processo. Processos novos confirmaram a preservação de dois valores vazios do ambiente Git. Mantêm-se o código de produção de `a1eb097`, a árvore assinada da F01.2 e todas as restrições de execução.

Continuação local da reserva #9 pelo agente em `codex/f02-9-a2-recursos-locais`, base `2c9e0b66c487f1ea44495a6e37025078043fa44c`. Âmbito em `scripts/process_limits_summary.py`, `scripts/a2_process_limits.py`, produtor e HTML de metadados, verificador e comparação A2, testes, README e documentação. A aceitação desta entrega exige conservar os limites declarados no mesmo relatório do inventário, conferir a aritmética em JSON e ZIP, recusar incoerências, reproduzir os bytes antigos e distinguir dados ausentes, tetos explícitos e quotas fracionárias nos dois sistemas. Sem alteração da admissão, do isolamento ou da política.

Na revisão de código `df0b540a0fd0ae54ef1827a7bf7fdd16e6329852`, a [observação do grupo em A2](METADATA.md#limites-do-processo-no-relatório-a2) passou a acompanhar o inventário no relatório, no ZIP e no dossier. Revisão técnica por agente — não independente. Corrigida a diferença de ordem entre os tetos de memória do HTML produzido diretamente e os do HTML reconstruído do ZIP Windows.

No Windows x64, Python 3.14.4, `python -B -m scripts.run_ci_tests unit` registou 1 131 testes, 1 121 aprovados e as dez omissões de plataforma previstas. Passaram os 19 testes de `python -B -m scripts.run_ci_tests metadata`, incluindo a reconstrução a partir da fonte, em cópias integrais dos objetos locais. Rust 1.100.1 passou formatação, compilação offline e Clippy com avisos tratados como erros. O leitor sem elevação confirmou os limites do Job Object temporário no ZIP verificado. O teste com o inventário real usou ficheiros descartáveis.

No Linux x64, Ubuntu com Python 3.12.3 na imagem de diagnóstico local e biblioteca portátil verificada, passaram os 26 testes de `test_process_limits`, `test_process_limits_summary` e `test_a2_process_limits` sem adaptar os módulos de teste. Os relatórios das duas configurações Linux abaixo conservaram os limites medidos. Nos três exemplos fictícios, os 18 resultados de duas representações de entrada e três formatos de saída coincidiram byte a byte com o Windows. As oito comparações dos dois exemplos Linux também coincidiram. O ZIP de demonstração e as exportações anteriores conservaram os hashes e foram recusadas as tentativas de alteração e substituição. Sem compilação Rust Linux, teste de navegador ou CI remoto neste lote.

**4/47 e 1/14.** São provas de software declarativo. Permanecem em aberto a qualificação da F01.2, o contrato operacional, a capacidade efetiva e a admissão.

Reserva local do agente para #9 em `codex/f02-9-a2-recursos-locais`, base em cache `6fc9b2ace7e4bc77f627f80f83c955e0c932fe49`. Âmbito em scripts/a2_compare.py, scripts/a2_resource_changes.py, testes unitários e de integração A2, README, METADATA, ROADMAP, ENGINEERING e STATUS. Revisão técnica por agente — não independente. Sem sincronização remota ou CI.

Em `5cd3434ed5fe8a404ad3ee54a34b49290800f1f5`, o modo [--resource-changes](METADATA.md#variações-de-requisitos-e-de-recursos-observados) preservou os hashes JSON e texto do exemplo anterior sem a opção. No Windows x64, passaram 48 testes Python dirigidos e os 18 de `python -m scripts.run_ci_tests metadata`, incluindo a reconstrução a partir da fonte numa cópia integral local. Com Rust 1.100.1, passaram a formatação, a compilação, o Clippy com avisos tratados como erros e 225 testes. Oito entradas auxiliares ou de medição ficaram assinaladas como ignoradas pelo executor Rust.

O Linux local, sem rede e com UID 65534, usou o Python 3.12.3 da imagem de diagnóstico e módulos portáveis da biblioteca padrão 3.12.16 com hashes verificados. Com as mesmas entradas sintéticas da CLI Rust do Windows, gerou os dois relatórios em JSON e ZIP. As quatro combinações de leitura em texto e JSON coincidiram byte a byte entre sistemas. Foram recusadas quatro substituições e uma entrada adulterada. Não se compilou o núcleo Rust para Linux. Os dados desta comparação são fictícios.


### Diagnóstico do inventário e dos limites do processo

No Windows x64, em `1b9a45b12070c4a796f508c81184c5a4e5352612`, Python 3.14.4, a bateria local `python -m scripts.run_ci_tests unit` executou 1 121 testes numa cópia integral do histórico. Passaram 1 111. As dez omissões previstas correspondem aos métodos POSIX referidos abaixo. O exemplo de comparação com a indicação das quotas reproduziu em Linux e Windows os mesmos bytes de texto e JSON para as quatro combinações de entradas.

Complemento da mesma reserva em `scripts/cpu_topology.py`, `scripts/graphics_inventory.py`, `scripts/hardware_inventory.py`, `scripts/hardware_summary.py`, `scripts/process_limits.py`, `scripts/process_limits_summary.py` e respetivos testes. No Linux mínimo, ambas as formas de invocar o inventário falhavam pela ausência de `ctypes`. A partir de `495fbfdcf6f54b59f658e33fa5a4ccaa828ccb75` as consultas específicas de Windows só são carregadas nesse percurso. As duas formas produziram inventários v6 válidos nos testes Linux. A comparação A2 aceitou dois inventários reais do ambiente de diagnóstico com os descritores sintéticos, um em JSON e outro em ZIP.

No código de `1b9a45b12070c4a796f508c81184c5a4e5352612`, passaram os 17 testes dos [limites do processo](METADATA.md#limites-visíveis-do-processo) em Windows e Linux. No Windows passou também o teste com o Job Object temporário aplicado ao leitor, com taxa de 455 em 10 000, 512 MiB de memória e 32 processos. No Linux, em duas configurações com 22 processadores lógicos visíveis, os limites medidos coincidiram com os configurados. A primeira tinha 100 000 µs por período de 100 000 µs, 128 MiB e 12 tarefas. A segunda tinha 50 000 µs no mesmo período, 96 MiB e 10 tarefas. As leituras confirmam apenas os valores do grupo visível.

No diagnóstico Linux adicional foram executados com sucesso os dez métodos POSIX omitidos no Windows. Um carregador local excluiu dos seis módulos de teste apenas a importação não utilizada de `unittest.mock`, por faltar `_contextvars` na imagem mínima. Os corpos e as asserções desses métodos foram preservados. Os 17 testes novos não precisaram dessa adaptação. Não houve execução integral da bateria em Linux nem CI remoto.

**4/47.** O histórico é declarativo. Permanecem em aberto a qualificação do produtor da F01.2, o contrato operacional e a comprovação da capacidade física. Nenhum ensaio ou alteração da política decorre desta preparação.
