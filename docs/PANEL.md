# Painel local de demonstração — F06.3 (preparação técnica)

O painel é um protótipo HTML autónomo, com CSS local e elementos HTML nativos. Usa apenas fixtures próprias, sem significado biológico. Não é um laboratório funcional, não apresenta medições reais, não tem ações de execução nem interage com modelos, motores ou adaptadores. Não requer servidor, rede, JavaScript ou pacotes externos.

## Utilização

Em Linux, ou Windows com cmd.exe:

```sh
python scripts/demo_panel.py > biolab-demo.html
```

Abrir o ficheiro no navegador local. Em PowerShell, usar a redireção nativa de stdout através de cmd.exe para preservar UTF-8 independentemente da versão de PowerShell:

```powershell
cmd /c "python scripts\demo_panel.py > biolab-demo.html"
```

Consumir apenas uma geração com código de saída 0. Uma falha de escrita pode deixar bytes parciais no destino. Os diagnósticos operacionais têm flush explícito; se stdout ou stderr falhar durante o processamento, o código é 1. A fronteira do processo impede novo flush dos dois streams no encerramento do CPython. Fixture inválida conserva código 2 se o diagnóstico for escrito com sucesso. A ajuda e os erros de argumentos continuam a ser tratados por argparse. O ficheiro é descartável; não o adicionar ao Git. Não contém dados reais. O comando não lê stdin nem ficheiros externos, não abre navegador nem inicia servidor. O operador escolhe onde guardar a resposta.

## Âmbito e evidência

- Navegação por âncoras internas; cinco regiões identificadas pelos respetivos títulos visíveis, títulos semânticos, tabela com cabeçalhos, texto de estados e detalhes nativos. CSS responsivo; atalho de teclado para o conteúdo principal, visível quando recebe foco. A árvore de acessibilidade computada do painel foi verificada no browser em Windows; anúncios de leitor de ecrã e revisão visual humana continuam pendentes.
- Registos fictícios de estados; sem percentagens de conclusão, pontuações ou resultados científicos.
- Referências v1: representação da saída introduzida em #42, fixture declarada, não execução da CLI pelo painel. A fixture TSV/JSON comum em `tests/fixtures/panel-references-v1.*` é confrontada com o processo CLI Rust real e com o modelo e as linhas da tabela em Python.
- Comparação v1: quatro estados declarativos e ambos os digests, com ausência explícita. Os manifestos do exemplo são distintos dos da secção de referências. O painel não executa a CLI. Os testes Rust e Python confrontam a saída real da CLI e a apresentação com a mesma fixture em `tests/fixtures/panel-comparison-v1.json` (entrada TSV correspondente). Os ficheiros de teste não são lidos pelo gerador em execução.
- Inventário v6: fixture validada pelo consumidor real introduzido em #43; origem declarada da contagem CPU, zero distinto de desconhecido, sem inferência de quotas, capacidade ou ausência física.
- Validação automatizada pelo teste estrutural HTML, execução real do gerador e leitura da árvore de acessibilidade computada em Chromium/Edge no job existente de Windows/Linux. Não substitui a fala de um leitor de ecrã, revisão visual humana ou medição de desempenho.
- F06.3 permanece aberta: falta painel integrado de experiências reais autorizadas, validação visual e de acessibilidade, desempenho e todos os gates originais. Ver ROADMAP.md e STATUS.md.

`python -m unittest discover -s tests -p test_demo_panel.py -v`

## Revisão visual local — 2026-12-08

Base da revisão: main `8c1980846fc4b463c0c93001adda9263bd56fe84`. O ambiente não conseguiu resolver github.com para clonar o repositório; as duas fontes necessárias foram reconstruídas a partir dos conteúdos remotos e confirmadas por `git hash-object`: painel original `fdf6a0748c3d72b6ffcac7c96bb6abeedb871b3c`, consumidor `cc8dfd85426f1916cdbcb6bd8137776d177ce1a4`. Geração por `python scripts/demo_panel.py`. Chromium 144.0.7559.96, Debian Linux, Playwright disponível no ambiente de revisão (não é dependência do projeto). A abertura por file:// foi bloqueada pelo ambiente; o HTML integral gerado foi carregado em memória, em contexto offline. Não equivale a prova de abertura por file:// nem a revisão visual Windows.

| Viewport | Largura scroll/client | Navegação Tab | Details Space/Enter | Pedidos HTTP(S) / erros JS |
|---|---|---|---|---|
| 1280 × 900 | 1280/1280 | PASS | PASS | 0 / 0 |
| 768 × 1024 | 768/768 | PASS | PASS | 0 / 0 |
| 320 × 640 | 320/320 | PASS | PASS | 0 / 0 |

Findings iniciais: sem atalho para saltar a navegação; a palavra Identificador partia-se na tabela a 320 px. Correção: atalho como primeiro Tab, visível em foco; Enter desloca o foco para main (`tabindex=-1`); largura da primeira coluna 46% apenas até 30rem, padding horizontal reduzido. Repetida a prova nas três dimensões com o blob corrigido `4f02d64667a92afe5fac86392d95a8a38ca314a0` e consumidor inalterado: foco em `conteudo`, atalho dentro do viewport, ordem Tab e detalhes preservados; scroll/client iguais, sem pedidos HTTP(S) ou erros JS. A 320 px a palavra Identificador ocupa um único retângulo de texto (104,4 px); a coluna conserva a tabela semântica e os digests podem quebrar linha. Sem JavaScript no painel.

Limitações desta revisão anterior: não independente, apenas software; sem leitor de ecrã, medição de desempenho, browser Windows ou integração científica. F06.3 aberta.

## Revisão da comparação e baseline — 2026-12-08

Main `2546b90750d97f91abf01cc040c55be35df5a20d` (#48, CI pós-merge [48117291606](https://github.com/croquete1/BioLab-Workbench/actions/runs/48117291606)). Fontes reconstruídas a partir dos blobs Git e verificadas com `git hash-object`: painel `3cadb1436a5965048a852396e7744d41106acabc`, consumidor `cc8dfd85426f1916cdbcb6bd8137776d177ce1a4`. Gerador inalterado neste lote. Linux, Chromium 144.0.7559.96, contexto Playwright offline, HTML gerado carregado em memória (não abertura file://). Em cada dimensão, quatro cartões, oito valores de digest/ausência (duas ausências), navegação por atalho e âncora de comparação, detalhes Space/Enter, nenhum pedido HTTP(S) ou erro JS.

| Viewport | Scroll/client | Overflow nos cartões/valores | Mediana de carregamento + layout (10 amostras) |
|---|---|---|---|
| 1280 × 900 | 1280/1280 | 0 | 12,72 ms |
| 768 × 1024 | 768/768 | 0 | 16,72 ms |
| 320 × 640 | 320/320 | 0 | 11,77 ms |

A medição de browser inclui `page.set_content` e a obtenção do retângulo do último cartão, não tempo de abertura do ficheiro ou latência de interação. Geração local: 7300 bytes UTF-8, 10 aquecimentos e 100 amostras de `render_panel`, mediana 0,027 ms e máximo 0,056 ms; igualdade de saída verificada. Estes números são uma fotografia local, não uma garantia de desempenho.

O teste `test_generation_baseline_is_deterministic` mede geração e codificação UTF-8, exclui as asserções do intervalo cronometrado, e publica uma linha `PANEL_BASELINE` com SO, versão Python, tamanho, amostras e tempos em nanossegundos (mediana e máximo). Repetições determinísticas são obrigatórias; não se impõe um limite temporal arbitrário em runners partilhados. Executa nos jobs docs existentes de Windows e Ubuntu. Os valores do CI são registados nas PRs; cada baseline refere-se ao SHA e tamanho da saída medidos. Não são comparáveis diretamente com a medição de browser ou com a amostra local (que exclui codificação).

Ainda falta prova visual Windows, tecnologias assistivas, desempenho de experiências integradas autorizadas e aceitação original da F06.3. Esta medição não altera o estado dos critérios. As contagens atuais estão no [roadmap oficial](ROADMAP.md).


## Nomes acessíveis das regiões

As cinco secções associam `aria-labelledby` ao respetivo `h2`, com IDs únicos e sem mudar os destinos das âncoras. Na reprodução isolada em Chromium/Linux com Playwright, uma secção sem nome expôs apenas o título; a mesma estrutura com `aria-labelledby` expôs uma região nomeada pelo título visível. O teste estrutural verifica as cinco relações e a navegação interna.

### Árvore de acessibilidade computada no browser — 2026-12-19

O teste `e2e_keyboard.KeyboardTests.test_demo_panel_exposes_computed_accessible_semantics` executa o gerador real, abre o HTML sintético local no Chromium headless já instalado e consulta `Accessibility.getFullAXTree` pelo protocolo DevTools existente. Confere o título, quatro landmarks, cinco nomes de região, caption/cabeçalhos da tabela, estados pendente/falhou/cancelado, incerteza e proveniência declaradas, e os exemplos de zero disponível versus VRAM desconhecida. Localmente, Windows 11/Chrome 159.0.8154.112 e Python 3.14.4: 1/1 teste PASS; 312 nós não ignorados, cinco regiões nomeadas.

Isto confirma a semântica computada pelo Chromium para a fixture; não regista anúncios falados, não valida Narrator/NVDA, teclado físico, revisão visual humana nem desempenho de experiências integradas. F06.3 permanece aberta. Sem hardware consultado, dependências ou workflows novos.


### Prova manual com leitor de ecrã

O [protocolo de validação da #44](VALIDATION.md#f063--prova-de-renderização-em-browser-433) pede fala observada. Usar apenas os ficheiros HTML sintéticos preparados para a revisão; não substituir um pelo outro. Abrir o ficheiro local no navegador, ativar o leitor de ecrã e confirmar que a página recebeu foco. No Windows, `Win+Ctrl+Enter` liga ou desliga o Narrador.

| Ficheiro | Passos a observar separadamente |
|---|---|
| Painel A1 | Anotar o título anunciado ao abrir. Com a página focada, premir Tab até ao atalho para o conteúdo, ativá-lo com Enter e anotar o anúncio. Premir Tab novamente e anotar qual é o próximo elemento anunciado. |
| Relatório de comparação | Anotar o título anunciado ao abrir. Navegar por teclado até à ligação «Por tipo», ativá-la e anotar o anúncio no destino. Usar a navegação de tabelas do leitor para ouvir uma célula em «Totais e estados» e transcrever o valor e os cabeçalhos efetivamente anunciados. |

Registar por ensaio: data, SHA que gerou o ficheiro, nome e SHA-256 do HTML, sistema operativo, versão do navegador, leitor de ecrã e idioma. Para cada passo, separar a expectativa da fala literal. Se foi possível executar o passo e não houve anúncio, registar «sem anúncio». Se não foi possível executá-lo, registar «não executado» e a causa.

Não usar como transcrição o texto visível, a árvore de acessibilidade ou a saída do CI. Identificar separadamente ensaios em Windows e Linux, e indicar se o SHA é de uma PR ou da `main`. Este registo, sozinho, não fecha F06.3.


## Coerência das representações v1

Antes da geração, o painel valida a estrutura das duas fixtures próprias de metadados: versão, indicadores de verificação falsos, identidades e digests canónicos, duplicados, contagens e limites por manifesto. A comparação exige ordem canónica e estados coerentes com presença e igualdade dos digests; cada manifesto de origem contém entre 1 e 256 referências. A descrição preserva a ordem original. Uma fixture inválida devolve código 2 sem HTML. As provas Rust/Python partilhadas continuam a verificar as fixtures válidas. Este controlo não lê dados externos, não verifica conteúdo, não autoriza operações e não constitui validação científica.


## Relatório HTML de metadados (A2)

A exportação da #60 é distinta da demonstração A1: apresenta um envelope declarativo validado, sem recolher hardware nem executar tarefas. Consultar METADATA.md. O teste existente de browser inclui uma prova adicional de abertura do relatório original por file://, com verificação de quatro secções, duas tabelas, referências, diferenças, ausências e aviso de não verificação. A página entregue não tem JavaScript.

Uma cópia descartável recebe instrumentação fixa de teste para medir largura efetiva do viewport, largura do documento e da tabela, e foco programático da região deslocável. Em 640 px a tabela pode deslocar-se sem overflow horizontal do documento; em 1280 px deve caber integralmente. Os valores medidos são publicados como A2_LAYOUT nos logs Windows/Linux. O CI confirma a prova no SHA correspondente; não confundir a definição do teste com resultado executado.

Com Chrome/Chromium preexistente, ou Microsoft Edge como alternativa quando nenhum Chrome/Chromium é encontrado: `python -m unittest discover -s tests -p e2e_demo_browser.py -v`. A ordem preserva o Chrome dos runners do CI; o Edge não é instalado nem descarregado pela prova. A prova não certifica navegação por teclado físico, leitura por tecnologia assistiva, avaliação visual humana ou ausência de tráfego de fundo do browser. Nenhuma alteração ao HTML A1/A2, sandbox, workflows ou dependências. F06.3 permanece aberta.


## Completude do pacote A2 no browser

A prova da #61 confirmou identidades e ausências no DOM real, mas não confrontou os digests célula a célula; os valores foram testados estruturalmente na #60. O novo lote amplia o teste existente para comparar as tabelas completas, com ordem, cabeçalhos, estado e ambos os digests, sem alterar a página produzida.

A prova de fronteira gera o ZIP A2 pelo processo real, verifica CRC e SHA256SUMS, extrai exclusivamente os quatro membros fixos para um diretório descartável e confronta os relatórios JSON e HTML com a fixture original. São 256 referências atuais e 512 diferenças de identidades disjuntas, com identificadores de 64 caracteres e digests distintos. O DOM do browser deve conservar as 768 linhas de dados, os dois cabeçalhos e as 512 ausências explícitas. Uma cópia instrumentada mede reflow a 640 px, com tabela deslocável, documento sem overflow horizontal e foco programático. O log A2_MAX_BROWSER regista SO, linhas, tamanho do ZIP e medições efetivas.

Reutilizar o comando de browser acima. O CI confirma resultados no SHA correspondente. Não constitui prova de tecnologia assistiva, navegação física por teclado, desempenho de experiências, autenticidade ou ciência. F06.3/F12.2 permanecem abertas.


## Teclado automatizado com eventos sintetizados — Windows/Linux no CI

O teste `tests/e2e_keyboard.py` corre no job `docs` existente, a seguir ao teste de browser e sem workflow novo. Gera as páginas reais a partir do checkout, sem as alterar: A1, A2, A2 com descritor de adaptador e comparação de inventários. Abre-as no Chrome ou Edge já instalado e envia eventos de teclado sintetizados pelo protocolo DevTools (`Input.dispatchKeyEvent`). Estes eventos entram no pipeline de entrada do browser e não são disparados no DOM. Mesmo assim **não são teclado físico, leitor de ecrã nem tecnologia assistiva**, e o teste não certifica acessibilidade.

Fronteiras do teste:
- Usa só a biblioteca padrão de Python.
- A depuração remota usa uma porta efémera, só em `127.0.0.1`. O cliente recusa alvos que não sejam `ws://127.0.0.1:porta`.
- O perfil é temporário e o browser é terminado no fim.
- Todas as esperas têm prazo. Cada chamada DevTools tem um prazo monotónico absoluto, fixado antes do envio e aplicado a cada envio e a cada leitura (incluindo a resposta a ping, o handshake WebSocket e o HTTP de descoberta, revalidado depois de descodificar). A espera pela navegação dá a cada consulta só o orçamento restante e verifica o prazo antes de aceitar o frame. Uma resposta completada depois do prazo é recusada, mesmo que já esteja no buffer. O tamanho agregado de uma mensagem fragmentada é limitado antes de ler o fragmento seguinte.
- A navegação só é aceite quando o `loaderId` devolvido por `Page.navigate` é o do frame principal e a marca deixada no documento anterior desapareceu. Assim, reabrir o mesmo URL nunca aceita o documento anterior. `errorText` é sempre um erro.
- A espera pela deslocação devolve um estado explícito e verifica o prazo antes da estabilidade. Esgotar o prazo com movimento contínuo, ou chegar ao 10.º frame igual só depois do prazo, dá `settled: false`, e o teste recusa-o.
- O cliente DevTools só fala com `127.0.0.1`, e as páginas são locais (`file:`). Isto **não prova ausência de tráfego de rede**: o próprio browser pode fazer pedidos de fundo. Numa execução local num contentor com proxy de saída, o Chromium tentou ligar-se a serviços da Google, e o proxy recusou. O teste não alega isolamento de rede, que não foi testado.
- Regressões sem browser nem rede (transporte e relógio simulados): resposta fragmentada fora do prazo (o caso RED da revisão: 3 × 6 s com prazo de 15 s), envio lento com a resposta já em buffer, resposta a ping lenta, handshake com timeout no envio, HTTP de descoberta lento, eventos alheios que não prolongam o prazo, limite agregado, handshake lento ou recusado com socket fechado, `errorText`, reabertura do mesmo URL com `loaderId` antigo, frame correto mas tardio, documento anterior ainda ativo e estabilização sem sucesso explícito. No mesmo browser do CI, uma página sintética com movimento contínuo e uma página parada cujo 10.º frame igual só chega depois do prazo (bloqueio de 400 ms) têm de terminar com `settled: false`.
- Os recursos são libertados com `addClassCleanup` logo depois de adquiridos. O socket é fechado se o handshake falhar.

Verificações:
- **Ordem de Tab** nas quatro páginas, incluindo a saída do documento (`BODY`) e o regresso ao atalho, e **Shift+Tab** na ordem inversa.
- **Enter no atalho:** foco em `main#conteudo`, e o Tab seguinte continua no conteúdo.
- **Enter nas ligações** Comparação, Adaptador e Limitações: foco na secção, visível na janela.
- **`details` do A1:** Espaço e Enter alternam o estado com o foco mantido no `summary`.
- **Tabela deslocável a 375×812** em A2, A2 com adaptador e comparação, 5 ensaios cada em navegações novas. Antes de cada ensaio exige uma condição de prontidão objetiva: `readyState` `complete` e dois `requestAnimationFrame`. Regista viewport, `scrollWidth`, `clientWidth`, `scrollLeft` e foco antes e depois. Exige `scrollLeft` > 0 e documento sem transbordo, ou seja, `scrollWidth` do documento ≤ `clientWidth`, que exclui a barra vertical.

Primeira execução local: Windows 11 Pro 10.0.26300, Microsoft Edge 158.0.4370.61 headless, Python 3.15.3, base `81cc9b5`. Resultado: 6 testes OK e 15/15 ensaios de deslocação PASS.

**Observação:** em todos os 15 ensaios, o `scrollLeft` lido imediatamente depois das setas era 0, e chegou a 200 depois de 19–20 frames. A deslocação por teclado é animada neste browser. Isto é compatível com a hipótese de temporização registada para os negativos manuais, mas não a demonstra: esses negativos mantêm a classificação que a revisão lhes atribuiu, e o teste mede só depois de o `scrollLeft` estabilizar (10 frames iguais, prazo de 3 s, com sucesso explícito exigido desde 2026-12-12).

CI no HEAD `c11fd28` (run 48402489710): Linux com Chrome 158.0.8127.88 e Windows com Chrome 158.0.8127.89, 6 testes OK em cada SO e 30 linhas `KEYBOARD_SCROLL` no total (15 por SO). A primeira execução no CI mostrou que a volta ao início depois do último elemento difere entre browsers: o Chrome salta diretamente para o atalho, enquanto o Edge para antes em `BODY`. O teste aceita os dois comportamentos e exige que não haja armadilha de foco. Firefox, outros motores e tecnologia assistiva ficam NOT_RUN. F06.3 permanece aberta.

## Navegação e nomes acessíveis — 2026-12-09

A1, A2 e comparação de inventários: os 11 destinos de secção recebem `tabindex="-1"`, além do main já focável. A ativação da âncora passa a transferir explicitamente o foco para o destino, sem introduzir uma paragem Tab adicional. A indicação visual de foco abrange main e secções. IDs, valores, estados e contratos JSON mantêm-se. Os 19 cabeçalhos de linha da comparação incluem campo e área no nome acessível; o texto visível e as cinco colunas mantêm-se.

Reprodução isolada em Chromium 144.0.7559.96/Linux, viewport 320×640, fragmento com estrutura equivalente à original: Tab/Tab/Enter mudou a âncora mas deixou o foco sem ID; com tabindex=-1 o foco passou a comparacao. A árvore de acessibilidade expôs Estado de leitura antes e Estado de leitura — RAM depois. Prova adicional em memória confirmou três ativações programáticas sucessivas com destino e foco coincidentes. Não equivale a teste integral das páginas; a abertura file:// está bloqueada pela política do ambiente local.

No CI existente, cópias descartáveis das três páginas recebem instrumentação de teste que ativa as ligações internas e confronta destino/foco/fragmento, preservando as provas de abertura original, linhas, reflow e integridade ZIP. Não são acrescentados scripts aos documentos produzidos. Os resultados só são confirmados no CI do SHA exato. Não constitui prova com leitor de ecrã, teclado físico, certificação de acessibilidade ou ciência; F06.3 aberta.

## Prova com eventos de teclado sintetizados em browser real — Windows, 2026-12-09

Eventos de teclado sintetizados pelo automatizador num browser real; não é um teclado físico nem uma ativação programática no DOM. Páginas geradas a partir do checkout, sem alterações e sem instrumentação no HTML. A **evidência da main** (SHA `5569ba1eacf13127ac29d8bfa05bbd3004272daa`) cobre `painel.html` (A1), o relatório A2 HTML da fixture e a comparação de inventários HTML (fixture do teste de browser; SHA-256 da página `e5d65f2a649dd9052c792d02d202a79d08a85838f915ecf22699e1bd2ea85bad`). Separadamente, há **evidência de uma candidata**: o relatório com descritor gerado a partir da #113 no HEAD `1c3c652dce2bf450142b33d2f78f6ef7ba2b867b`. Esse HEAD ainda aceitava um descritor `null` (corrigido depois na #113), por isso essas linhas provam só a apresentação e a navegação da secção, não o contrato da candidata, e não são evidência da main.

Ambiente: Windows 11 Pro 10.0.26300, browser embutido da aplicação Claude (Chromium 156.0.8078.129), páginas servidas por `python -I -m http.server` ligado a 127.0.0.1 num diretório temporário, que foi removido no fim. O foco foi lido por um ouvinte `focusin` ou por leitura de `document.activeElement`, ambos injetados depois do carregamento, sem alterar o documento gerado. Evidência reportada pelo autor: a revisão não reproduziu a sessão Windows.

| Página / verificação | Esperado | Observado | Resultado |
|---|---|---|---|
| A2: ordem de Tab | atalho → 4 ligações de navegação → região da tabela → rodapé → reinício | `#conteudo`, `#referencias`, `#comparacao`, `#inventario`, `#limites`, região "Tabela de diferenças", rodapé `#conteudo`, reinício | PASS |
| A2: Shift+Tab | ordem inversa, sem armadilha de foco | inversa exata ao longo de 7 passos, incluindo a passagem pela interface do browser | PASS |
| A2: Enter no atalho | foco em `main#conteudo`; o Tab seguinte vai para o próximo elemento focável | `MAIN#conteudo`; Tab seguinte na região da tabela | PASS |
| A2: Enter na ligação Comparação | foco em `section#comparacao`, no topo da janela | `SECTION#comparacao`, top 0 | PASS |
| A2 a 375×812: tabela deslocável | a região recebe foco, as setas deslocam-na e a página não transborda | região focada; `scrollLeft` 0 → 200 com 5× seta direita; `scrollWidth` 704 > 325; sem transbordo do documento (2 ensaios) | PASS |
| A1: ordem de Tab | atalho → 5 ligações → `summary` → rodapé → reinício | conforme esperado | PASS |
| A1: `details` | Espaço e Enter alternam o estado, com o foco mantido no `summary` | aberto → fechado (Espaço) → aberto (Enter); foco em SUMMARY | PASS |
| Comparação: ordem de Tab | atalho → 2 ligações → região da tabela → rodapé → reinício | `#conteudo`, `#comparacao`, `#limites`, região "Tabela de comparação de inventários", rodapé, reinício | PASS |
| Comparação: Enter em Limitações e Shift+Tab | foco em `section#limites`; o recuo vai para a região da tabela | `SECTION#limites`; recuo para a região | PASS |
| Comparação a 375×812, **sem** condição de prontidão: tabela deslocável | região focada, setas deslocam, sem transbordo | 8 ensaios com teclas enviadas logo após o carregamento: 6 com `scrollLeft` 200 e 2 com `scrollLeft` 0 (focada nos dois). Os 2 negativos foram os primeiros e não se reproduziram nos 3 ensaios seguintes sem prontidão. Causa não determinada | INCONCLUSIVO |
| Comparação a 375×812, **com** condição de prontidão objetiva: tabela deslocável | antes das teclas: `readyState` `complete` e dois `requestAnimationFrame`; registar largura, scroll e foco antes e depois | 5/5 ensaios. Antes: viewport 375, `scrollWidth` 768, `clientWidth` 325, `scrollLeft` 0, foco em BODY. Depois de 4× Tab e 5× seta direita: região focada, `scrollLeft` 200, sem transbordo | PASS |
| Candidata #113 (`1c3c652`): ordem de Tab | ligação Adaptador entre Inventário e Limitações | `#inventario`, `#adaptador`, `#limites` | PASS (candidata) |
| Candidata #113 (`1c3c652`): Enter em Adaptador | foco em `section#adaptador`, título "Adaptador declarado" | conforme esperado, top 0 | PASS (candidata) |

Totais da main: 10 PASS e 1 INCONCLUSIVO. Candidata: 2 PASS, que não contam para a main. Nenhum resultado negativo foi convertido por hipótese de causa: a linha INCONCLUSIVO mantém-se até haver uma explicação demonstrada ou verificação num teclado físico.

Limitações: só Windows e um motor Chromium; Linux, Firefox e outros motores NOT_RUN. Sem leitor de ecrã nem outra tecnologia assistiva, por isso anúncios, nomes acessíveis falados e modo de navegação virtual continuam por avaliar e nenhum leitor de ecrã é dado como validado. Revisão própria, não independente. F06.3 permanece aberta.

### Encerramento do browser de teclado — 2026-12-15

O CI pós-merge [49511814732](https://github.com/croquete1/BioLab-Workbench/actions/runs/49511814732) da atualização Python registou 23 testes executados em Ubuntu, mas falhou na limpeza do perfil temporário (`ENOTEMPTY` no diretório Default). A causa provável é atividade residual do Chromium, não uma regressão Python demonstrada. O teste passa a pedir encerramento cooperativo por DevTools antes de recorrer a terminate/kill do processo próprio, com prazos explícitos, e repete a limpeza apenas em erros transitórios por até cinco segundos. Erros persistentes ou inesperados continuam a falhar. Regressões simulam ambos os percursos de encerramento e erros de limpeza; CI da candidata por validar. Não prova contenção de processos descendentes, acessibilidade física ou isolamento de rede.

## Percurso de exportação A2: projeção de filas antes da serialização

A CLI descodifica cada ficheiro de fila assim que o lê e não retém os bytes brutos do primeiro enquanto lê o segundo. Os documentos continuam limitados individualmente a 3 MiB. A comparação usa o contrato público de `queue_compare.compare_snapshots`, com validação integral de cada lado. A geração de JSON, HTML ou ZIP recebe somente o modelo agregado; os snapshots descodificados deixam de estar retidos pela CLI antes da serialização. A API de biblioteca mantém a assinatura e a validação, sem prometer libertar bytes pertencentes ao chamador.

Preservar a ordem de acesso (fila atual, anterior, mensagens) e a precedência de transporte: JSON inválido durante a descodificação da fila é representado internamente por uma sentinela de erro, sem traceback nem bytes retidos, até terminar as leituras previstas. O excesso da fila atual continua a impedir acesso a ficheiros seguintes. Nenhuma sentinela é publicada ou tratada como ausência. Erros de leitura dão 1, erros declarativos dão 2 e nenhum relatório parcial é produzido. Formatos e projeções anteriores mantêm-se. Esta alteração não mede RAM/RSS, não altera a fila persistente e não implica autorização, execução ou validação científica. Testes de equivalência e ordem no CI existente; F06.3 continua aberta.

### Medição comparativa da exportação A2

```text
python -m scripts.benchmark_a2_export --samples 9
```

Comparar o percurso anterior (retenção dos buffers e documentos até terminar a serialização) com a leitura/projeção atual, em ficheiros temporários sintéticos com 1/100/10 000 tarefas por snapshot. Ambos usam as mesmas funções de contrato e serialização; o baseline é uma reprodução estrutural do caminho anterior para esta fixture válida, não um checkout separado. O ZIP resultante é confrontado byte a byte e verificado estruturalmente fora da medição. Mediana e p95 de leitura, descodificação, validação, comparação e serialização; pico tracemalloc em execução separada. Sem arranque de processo, escrita stdout, cache de disco a frio ou RSS. O teste normal exerce os casos de 1 e 10 000 tarefas com três amostras e regista uma linha A2_EXPORT_BENCHMARK por caso nos logs existentes, sem limiares temporais. Três amostras são evidência exploratória, não um benchmark de referência nem prova de 10×. Registar SHA, SO, Python e hardware antes de interpretar; resultados por confirmar.

## Painel de diagnósticos de conferência guardados

```text
python -m scripts.report_audit --item a2-zip relatorio.zip --item inventory-summary resumo.json --output diagnostico.json
python -m scripts.report_audit_view diagnostico.json --output diagnostico.html
```

O primeiro comando pode devolver 0, 1 ou 2 com um diagnóstico completo; confirmar o código de saída e a existência de um resultado novo, não confundir um ficheiro existente com publicação bem-sucedida. A falha de publicação devolve 1 e diagnóstico em stderr; não substitui ficheiros existentes. Escolher destinos novos numa pasta local estável com suporte a hard links. O auditor recusa também um destino que, após resolução do caminho, coincida com uma entrada selecionada ainda inexistente; não garante proteção contra alterações concorrentes de diretórios ou ligações. Sem `--output`, stdout permanece disponível, mas a redireção do shell pode truncar entradas ou resultados anteriores. O segundo lê apenas o diagnóstico explicitamente escolhido (ficheiro regular até 16 KiB), valida o contrato fechado v1–v7, posições consecutivas, tipos, estados, flags falsas e conservação das contagens antes de apresentar. Não relê os originais, não confirma que a conferência ocorreu e não reclassifica documentos. O HTML estático local tem resumo, distribuição por tipo derivada dos estados declarados, tabela por posição, cabeçalhos, regiões focáveis, navegação interna, estilos de impressão e limitações visíveis. Sem JavaScript, recursos externos ou caminhos/identificadores dos documentos. Alternativas: `--format text` ou `--format json` (canónico, sem modificar o conteúdo declarado). Código 0 significa apresentação completa de diagnóstico estruturalmente coerente, mesmo se o lote declara falhas; 2 diagnóstico inválido; 1 falha de transporte. Não confundir este código com o processo original. Provas do percurso a partir do auditor real com dados fictícios, originais removidos, limites, mutações, HTML estático e CLI. Testes estruturais de acessibilidade não substituem teste em browser ou revisão humana. F06.3 continua aberta.

### HTML direto da conferência

```text
python -m scripts.report_audit --item a2-zip relatorio.zip --item inventory-summary resumo.json --format html --output diagnostico.html
```

O painel pode ser produzido numa única invocação, sem gravar ou reler JSON intermédio. Reutiliza o mesmo contrato fechado e as mesmas tabelas da apresentação guardada; a proveniência visível distingue conferência desta invocação de diagnóstico recebido, e o código de diagnóstico apresentado não promete sucesso da escrita final. Mantêm-se os códigos do auditor 0/1/2, incluindo saída completa em caso de falhas individuais. A API e as saídas anteriores do visualizador permanecem disponíveis. O contrato partilhado valida também o resultado produzido antes de o publicar. Testes de equivalência das tabelas, códigos, erro de escrita e seleção inválida antes da leitura. Não acrescenta capacidades de execução ou autenticação.

### Diagnósticos com metadados nativos (v2)

O painel aceita diagnósticos v1 dos nove tipos anteriores e v2 com os seis tipos nativos adicionais. O produtor emite v2 apenas quando a seleção inclui pelo menos um tipo novo, mesmo que o documento falhe. O consumidor valida os tipos por versão e rejeita combinações incoerentes. O HTML identifica a versão e distingue integridade física A1 de correspondência com a fixture e licença do checkout corrente. Os diagnósticos v1 conservam os formatos existentes. Mantêm-se o limite de 32 documentos e a proveniência distinta entre conferência atual e diagnóstico guardado.

## CI — limpeza partilhada de perfis Chromium

A correção da corrida de limpeza de #163 (CI 49511814732, ENOTEMPTY) estava limitada ao teclado. A mesma implementação `BrowserDirectory` passa para `tests/browser_support.py` e serve também os sete contextos temporários da suite de abertura real. Mantém perfis próprios, comandos, sandbox, verificações de browser, encerramento cooperativo do teclado e prazos anteriores. O orçamento de espera para repetir limpeza transitória é 5 s; não é um timeout absoluto de cada operação de filesystem. Só ENOTEMPTY/EACCES/EBUSY permitem nova tentativa, sem repetir a execução dos testes ou ignorar falhas persistentes. Seis regressões unitárias novas cobrem remoção real de perfil sintético, erros transitórios, prazo, erro inesperado, idempotência e propagação da exceção do corpo. Ensaio local Linux CPython 3.13.5, seis testes aprovados em 0,008 s, sem browser real. CI Windows/Linux obrigatório; não se presume redução de latência. Na referência pós-merge #278 (49771601378), o passo browser demorou 8 s no Ubuntu e 53 s no Windows; variação dos runners não é regressão comprovada. F06.3 permanece aberta.

### Diagnósticos de documentos de origem (v4)

A conferência aceita também `inventory-projection` (inventário v6 guardado: apenas campos usados pela projeção do resumo, não validação integral de todos os campos), `nvidia-inventory` (consulta NVIDIA guardada) e `queue-snapshot` (descrição JSON v1 da fila). O relatório continua a conter apenas estados, tipos, posições e contagens, sem caminhos, chaves ou valores de hardware. A limitação da projeção é visível no HTML e texto. O painel aceita v1–v4 e a versão mínima necessária é determinada pelos tipos, independentemente da ordem ou de falhas de leitura. Os lotes antigos mantêm os formatos e textos anteriores. Não abre a fila real, recolhe hardware ou autoriza tarefas. Limites por documento: 1 MiB, 64 KiB e 3 MiB respetivamente; 32 documentos e diagnóstico até 16 KiB. F06.3/F02.1 permanecem abertas.

### Diagnósticos de comparação de inventários (v5)

`inventory-comparison` confere a comparação declarativa v1 guardada, incluindo distribuição de VRAM opcional, sem reler originais. O painel mostra apenas estado, tipo, posição e contagens do diagnóstico, não valores ou identidade. V5 exige esse tipo; sem ele mantêm-se os contratos v1–v4 e respetiva ordem. Limite de entrada da comparação 128 KiB; diagnóstico 16 KiB, até 32 documentos. Coerência não comprova observações, cronologia nem capacidade de cálculo.

### Diagnósticos guardados em lotes documentais (v6)

O tipo `audit-diagnostic` representa a conferência estrutural de um diagnóstico previamente guardado. O painel indica que os originais não são relidos nem as falhas internas reclassificadas. Uma entrada coerente não significa que o lote original foi bem-sucedido. O diagnóstico exterior continua limitado a 32 posições e 16 KiB; conserva a versão mínima necessária quando os tipos mais recentes não estão presentes. Sem recursão, caminhos privados ou recursos externos. F06.3 permanece aberta.

O painel v7 distingue os três tipos do caderno portátil: formato do caderno, integridade interna ZIP e correspondência com checkout local. A última não autentica a origem; a primeira não valida conteúdo das notas. A seleção de um tipo novo determina v7 mesmo com falhas; diagnósticos v1–v6 continuam suportados.

### Arranque do browser no CI — P0 #425

Os runs 50099528562 (pós-merge #421) e 50099853375 (#424) falharam em Windows/CPython 3.14.11 no teste de exportação física do caderno, antes da navegação: o marcador DevToolsActivePort não apareceu em 20 s. A causa exata do atraso não foi demonstrada. O cliente passa a admitir uma única segunda tentativa, exclusivamente se o processo estiver vivo e o marcador não for válido dentro do prazo inicial de 20 s. Encerra primeiro o processo anterior; inicia com perfil exclusivo novo e prazo de 40 s. Regista timeout e recuperação, não repete o teste, não recupera saída prematura do processo, erros de ligação ou navegação, nem aceita um marcador tardio ou uma porta inválida. Falha persistente continua a falhar o CI. Os prazos de navegação, transporte, exportação e sandbox não mudam. Os testes simulados e o CI real ainda aguardam prova no SHA candidato; um resultado verde isolado não demonstra eliminação da instabilidade.

### Continuação P0 — prontidão HTTP (#427)

O pós-merge 50110177504 da #426 voltou a falhar em Windows/CPython 3.14.11: após timeout do marcador no primeiro arranque, o segundo encontrou a porta, mas a leitura HTTP de /json/list expirou antes da navegação. A recuperação anterior não resolve todo o percurso de prontidão. Esta candidata distingue timeout de transporte de erro de protocolo e usa sondagens HTTP de até 5 s dentro de um único prazo de descoberta por tentativa (20 s/40 s). Só indisponibilidade transitória (timeout ou ligação recusada) permite nova sondagem; prazo global esgotado permite a segunda tentativa já existente, com novo perfil. Valida o alvo local na porta selecionada, não aceita resposta tardia ou processo terminado, nem recupera erros HTTP/JSON/protocolo, handshake ou navegação. A descoberta tem orçamento separado do marcador; os prazos das interações reais não mudam. Sem alterar sandbox, testes obrigatórios, skips ou workflows. A causa do atraso continua por demonstrar; quatro regressões simuladas e CI integral aguardam confirmação.

### Comparar diagnósticos guardados

```sh
python -m scripts.report_audit_compare compare lote-a.json lote-b.json --output diferencas.json
python -m scripts.report_audit_compare verify diferencas.json --format text
```

A comparação v1 reúne marginais por tipo e estado dos diagnósticos v1–v7 (até 32 posições e 16 KiB por entrada). A diferença é segundo menos primeiro, não uma transição de documento: não emparelha posições, não identifica originais, não estabelece cronologia nem reclassifica estados. Tipos ausentes num lado contribuem zero; todos os tipos presentes na união são representados em ordem canónica. O consumidor autónomo verifica contagens, diferenças, ordem, versões mínimas e conservação dos totais (limite 32 KiB). Não autentica a comparação nem confirma os originais. Código 0 significa comparação/apresentação coerente, mesmo com falhas declaradas; 1 leitura/publicação; 2 estrutura inválida. A saída explícita exige destino novo e hard links num diretório estável; sem execução científica. F06.3 permanece aberta.

### Diagnóstico v8: comparações guardadas

O tipo explícito `audit-comparison` confere a comparação de distribuições, sem reler originais ou os dois diagnósticos de origem. Exige diagnóstico exterior v8 mesmo em caso de falha; v1–v7 mantêm os tipos e versões anteriores. O comando de comparação aceita agora diagnósticos v8: a comparação passa a v2 apenas quando um lado é v8. Comparações v1 continuam limitadas a fontes v1–v7. O conteúdo é marginal, sem recursão ou emparelhamento. O painel e dossier apresentam o tipo e o estado declarado; não autenticam fontes. Limites anteriores mantidos. F06.3 aberta.

### Conferir correspondência e apresentar diferenças em HTML

```sh
python -m scripts.report_audit_compare verify diferencas.json --previous lote-a.json --current lote-b.json --format html --output diferencas.html
```

Sem fontes, `verify` confere apenas a estrutura. Com ambos os diagnósticos explicitamente escolhidos, recalcula a projeção e exige igualdade integral de marginais, versões, totais e diferenças. Igualdade marginal não prova identidade de documentos, ordem das posições ou cronologia. Um único argumento de fonte é seleção inválida; divergência devolve 2 sem publicar, falha de leitura 1. JSON conserva o contrato v1/v2 sem acrescentar uma prova persistente de correspondência. O texto do modo com fontes e o HTML distinguem a proveniência; `compare --format html` também apresenta as diferenças acabadas de calcular. HTML estático com tabelas, cabeçalhos, regiões focáveis, navegação local, impressão e sinais explícitos. Sem JavaScript ou recursos externos. A prova de browser real deste novo HTML permanece pendente; F06.3 aberta.
