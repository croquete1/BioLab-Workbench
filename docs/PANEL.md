# Painel local de demonstração — F06.3 (preparação técnica)

O painel é um protótipo HTML autónomo, com CSS local e elementos HTML nativos. Usa apenas fixtures próprias, sem significado biológico. Não é um laboratório funcional, não apresenta medições reais, não tem ações de execução nem interage com modelos, motores ou adaptadores. Não requer servidor, rede, JavaScript ou pacotes externos.

As [regras visuais comuns](DESIGN.md) descrevem o alinhamento das secções, o foco por teclado, as tabelas e a impressão.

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
- F06.3 permanece aberta: falta painel integrado de experiências reais autorizadas, validação visual e de acessibilidade, desempenho e todos os gates originais. Ver ROADMAP.md e STATUS.md. As provas de browser, teclado e revisão visual já registadas estão no [histórico](HISTORICO.md#evidências-retiradas-dos-guias).

`python -m unittest discover -s tests -p test_demo_panel.py -v`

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

## Percurso de exportação A2: projeção de filas antes da serialização

A CLI descodifica cada ficheiro de fila assim que o lê e não retém os bytes brutos do primeiro enquanto lê o segundo. Os documentos continuam limitados individualmente a 3 MiB. A comparação usa o contrato público de `queue_compare.compare_snapshots`, com validação integral de cada lado. A geração de JSON, HTML ou ZIP recebe somente o modelo agregado; os snapshots descodificados deixam de estar retidos pela CLI antes da serialização. A API de biblioteca mantém a assinatura e a validação, sem prometer libertar bytes pertencentes ao chamador.

Preservar a ordem de acesso (fila atual, anterior, mensagens) e a precedência de transporte: JSON inválido durante a descodificação da fila é representado internamente por uma sentinela de erro, sem traceback nem bytes retidos, até terminar as leituras previstas. O excesso da fila atual continua a impedir acesso a ficheiros seguintes. Nenhuma sentinela é publicada ou tratada como ausência. Erros de leitura dão 1, erros declarativos dão 2 e nenhum relatório parcial é produzido. Formatos e projeções anteriores mantêm-se. Esta alteração não mede RAM/RSS, não altera a fila persistente e não implica autorização, execução ou validação científica. Testes de equivalência e ordem no CI existente; F06.3 continua aberta.
