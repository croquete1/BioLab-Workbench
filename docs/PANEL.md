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

- Navegação por âncoras internas; cinco regiões identificadas pelos respetivos títulos visíveis, títulos semânticos, tabela com cabeçalhos, texto de estados e detalhes nativos. CSS responsivo; atalho de teclado para o conteúdo principal, visível quando recebe foco. A validação visual parcial da versão anterior em Chromium está documentada abaixo; a secção de comparação foi novamente verificada em Chromium/Linux conforme a revisão abaixo; tecnologias assistivas ainda não foram verificadas.
- Registos fictícios de estados; sem percentagens de conclusão, pontuações ou resultados científicos.
- Referências v1: representação da saída introduzida em #42, fixture declarada, não execução da CLI pelo painel. A fixture TSV/JSON comum em `tests/fixtures/panel-references-v1.*` é confrontada com o processo CLI Rust real e com o modelo e as linhas da tabela em Python.
- Comparação v1: quatro estados declarativos e ambos os digests, com ausência explícita. Os manifestos do exemplo são distintos dos da secção de referências. O painel não executa a CLI. Os testes Rust e Python confrontam a saída real da CLI e a apresentação com a mesma fixture em `tests/fixtures/panel-comparison-v1.json` (entrada TSV correspondente). Os ficheiros de teste não são lidos pelo gerador em execução.
- Inventário v6: fixture validada pelo consumidor real introduzido em #43; origem declarada da contagem CPU, zero distinto de desconhecido, sem inferência de quotas, capacidade ou ausência física.
- Validação automatizada pelo teste estrutural HTML e execução real do gerador em Windows/Linux no CI existente. Não substitui teste em browser, acessibilidade assistiva ou medição de desempenho.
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

Ainda falta prova visual Windows, tecnologias assistivas, desempenho de experiências integradas autorizadas e aceitação original da F06.3. Não se alteram os 39 critérios.


## Nomes acessíveis das regiões

As cinco secções associam `aria-labelledby` ao respetivo `h2`, com IDs únicos e sem mudar os destinos das âncoras. Na reprodução isolada em Chromium/Linux com Playwright, uma secção sem nome expôs apenas o título; a mesma estrutura com `aria-labelledby` expôs uma região nomeada pelo título visível. O teste estrutural verifica as cinco relações e a navegação interna, não simula uma tecnologia assistiva. A reprodução foi feita com um fragmento HTML, não com o painel integral; validação em leitor de ecrã e browser Windows continuam pendentes. Sem alterações aos metadados ou à execução.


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


## Navegação e nomes acessíveis — 2026-12-09

A1, A2 e comparação de inventários: os 11 destinos de secção recebem `tabindex="-1"`, além do main já focável. A ativação da âncora passa a transferir explicitamente o foco para o destino, sem introduzir uma paragem Tab adicional. A indicação visual de foco abrange main e secções. IDs, valores, estados e contratos JSON mantêm-se. Os 19 cabeçalhos de linha da comparação incluem campo e área no nome acessível; o texto visível e as cinco colunas mantêm-se.

Reprodução isolada em Chromium 144.0.7559.96/Linux, viewport 320×640, fragmento com estrutura equivalente à original: Tab/Tab/Enter mudou a âncora mas deixou o foco sem ID; com tabindex=-1 o foco passou a comparacao. A árvore de acessibilidade expôs Estado de leitura antes e Estado de leitura — RAM depois. Prova adicional em memória confirmou três ativações programáticas sucessivas com destino e foco coincidentes. Não equivale a teste integral das páginas; a abertura file:// está bloqueada pela política do ambiente local.

No CI existente, cópias descartáveis das três páginas recebem instrumentação de teste que ativa as ligações internas e confronta destino/foco/fragmento, preservando as provas de abertura original, linhas, reflow e integridade ZIP. Não são acrescentados scripts aos documentos produzidos. Os resultados só são confirmados no CI do SHA exato. Não constitui prova com leitor de ecrã, teclado físico, certificação de acessibilidade ou ciência; F06.3 aberta.

## Prova de teclado em browser real — Windows, 2026-12-09

Primeira prova com eventos de teclado reais, não ativações programáticas. Páginas geradas a partir do checkout, sem alterações e sem instrumentação no HTML: `painel.html` (A1), a comparação de inventários HTML (fixture do teste de browser) e o relatório A2 HTML da fixture no SHA `5569ba1eacf13127ac29d8bfa05bbd3004272daa`, mais o relatório A2 com descritor de adaptador da #113 (HEAD `1c3c652dce2bf450142b33d2f78f6ef7ba2b867b`). Ambiente: Windows 11 Pro 10.0.26300, browser embutido da aplicação Claude (Chromium 156.0.8078.129), páginas servidas por `python -I -m http.server` ligado a 127.0.0.1 num diretório temporário. As teclas foram enviadas pelo automatizador do browser. O foco foi lido por um ouvinte `focusin` injetado na página já carregada, sem alterar o documento gerado.

| Verificação | Esperado | Observado | Resultado |
|---|---|---|---|
| A2: ordem de Tab | atalho → 4 ligações de navegação → região da tabela → rodapé → reinício | `#conteudo`, `#referencias`, `#comparacao`, `#inventario`, `#limites`, região "Tabela de diferenças", rodapé `#conteudo`, reinício | PASS |
| A2: Shift+Tab | ordem inversa, sem armadilha de foco | inversa exata ao longo de 7 passos, incluindo a passagem pela interface do browser | PASS |
| A2: Enter no atalho | foco em `main#conteudo`; o Tab seguinte vai para o próximo elemento focável | `MAIN#conteudo`; Tab seguinte na região da tabela | PASS |
| A2: Enter na ligação Comparação | foco em `section#comparacao`, no topo da janela | `SECTION#comparacao`, top 0 | PASS |
| A2 a 375×812: tabela deslocável | a região recebe foco, as setas deslocam-na e a página não transborda | região focada; `scrollLeft` 0 → 200 com 5× seta direita; `scrollWidth` 704 > 325; sem transbordo do documento | PASS |
| A1: ordem de Tab | atalho → 5 ligações → `summary` → rodapé → reinício | conforme esperado | PASS |
| A1: `details` | Espaço e Enter alternam o estado, com o foco mantido no `summary` | aberto → fechado (Espaço) → aberto (Enter); foco em SUMMARY | PASS |
| A2 com adaptador (#113): ordem de Tab | ligação Adaptador entre Inventário e Limitações | `#inventario`, `#adaptador`, `#limites` | PASS |
| A2 com adaptador: Enter em Adaptador | foco em `section#adaptador`, título "Adaptador declarado" | conforme esperado, top 0 | PASS |
| Comparação de inventários: ordem de Tab | atalho → 2 ligações → região da tabela → rodapé → reinício | `#conteudo`, `#comparacao`, `#limites`, região "Tabela de comparação de inventários", rodapé, reinício | PASS |
| Comparação: Enter em Limitações e Shift+Tab | foco em `section#limites`; o recuo vai para a região da tabela | `SECTION#limites`; recuo para a região | PASS |
| Comparação a 375×812: tabela deslocável | região focada, setas deslocam, sem transbordo | 5 ensaios: 3 com `scrollLeft` 200 (2 com pausa ou leitura de layout antes das teclas), 2 com 0, ambos com teclas enviadas logo após o carregamento; sem transbordo do documento | PASS com ressalva |

Os dois ensaios com `scrollLeft` 0 na comparação não se reproduziram quando havia uma pausa entre o carregamento e as teclas. No mesmo ambiente, o relatório A2 com a sequência direta deslocou. A hipótese, não confirmada, é que as teclas sintetizadas chegaram antes da estabilização do layout emulado e não houve defeito do HTML. Fica registado para nova verificação num teclado físico.

Limitações: só Windows e um motor Chromium; Linux, Firefox e outros motores NOT_RUN. As teclas são sintetizadas pelo automatizador, não por um teclado físico. Sem leitor de ecrã nem outra tecnologia assistiva, por isso anúncios, nomes acessíveis falados e modo de navegação virtual continuam por avaliar. Revisão própria, não independente. F06.3 permanece aberta.
