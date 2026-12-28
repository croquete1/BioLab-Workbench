# Sistema visual das vistas locais

O [caderno](WORKSPACE.md), o [painel de demonstração](PANEL.md), o dossier e os relatórios de inventário e diagnóstico abrem diretamente do disco. A página tem de se manter legível sem rede, fontes descarregadas, ferramentas de compilação ou ficheiros CSS adjacentes.

## Aplicar os estilos

[report_style.py](../scripts/report_style.py) contém o CSS fixo. Escolher o nível mais pequeno que serve a vista e incorporá-lo uma vez em `<style>`.

| Nível | Responsabilidade |
| --- | --- |
| `BASE` | Cores, dimensões, foco, avisos e secções. O [caderno autónomo](../workbench/notebook.html) contém uma cópia literal deste bloco. |
| `REPORT` | Acrescenta navegação, artigos, texto pré-formatado e impressão. Usado pelo dossier. |
| `TABLES` | Acrescenta cabeçalhos, linhas, legendas e regiões de deslocamento. Usado pelo painel, pela comparação de inventários e pelas duas vistas de diagnóstico. |

Ao mudar `BASE`, atualizar também o início do estilo do caderno. O [teste de paridade](../tests/test_local_design.py) deteta divergências. Manter no gerador apenas o que é específico da vista, como o número de colunas de uma tabela. Não interpolar dados de entrada no CSS.

## Medidas

Os valores em píxeis pressupõem uma raiz de 16 px. Usar as variáveis em `rem` para acompanhar a escala da página.

| Elemento | Regra |
| --- | --- |
| Página | Até 76 rem, centrada. Cabeçalho, conteúdo e rodapé partilham a mesma margem lateral. |
| Margens, preenchimento das secções e intervalo entre secções | `--gutter`, `--inset` e `--gap` valem 16 px. Até 30 rem, inclusive, passam a 12 px. |
| Secções | Uma borda de 1 px, raio de 8 px. O primeiro título começa no limite do preenchimento. Evitar somar a margem predefinida do navegador. |
| Conteúdo relacionado | 8 px entre rótulo e campo ou entre linhas de um artigo. 12 px entre blocos. 16 px entre grupos do formulário. |
| Pesquisa e filtro | Reservar 19,5 rem para a pesquisa, 13,5 rem para o filtro e 1 rem entre ambos. Abaixo de 34 rem disponíveis, empilhar os campos. Conferir o alinhamento com fontes de sistema de larguras diferentes. |
| Controlos | Altura mínima de 44 px. Adaptar a altura do seletor ao texto escolhido e prever espaço para opções longas em navegadores sem `field-sizing`. Reservar 8 px de margem de deslocação para o contorno de foco de 3 px com afastamento de 3 px. |
| Avisos | Faixa de 4 px à esquerda, fundo âmbar e texto explícito. Usar o fundo verde apenas como reforço da informação. |

## Orientar a tarefa

- Preservar a tipografia de sistema, os rótulos textuais e os controlos nativos. Consultar o responsável antes de alterar a tipografia ou a iconografia do sistema.
- Colocar a escolha antes da ação que depende dela. A seleção de um ficheiro inicia a leitura, pelo que o modo de importação vem primeiro, também na ordem de tabulação.
- Distinguir a ação principal, as alternativas e a remoção pelo texto e pelo tratamento visual. Manter a confirmação das operações destrutivas e a recuperação pelo histórico.
- Nos cinco menus de secções, usar `nav > ul > li > a`. Uma ligação já visível a 2 px da margem pode receber o foco sem que o navegador desloque a página. O contorno de 3 px e o afastamento de 3 px exigem pelo menos 6 px livres. Cada item reserva 8 px em cada extremo e compensa esse espaço nas margens. Só a ligação focada pode deslocar-se dentro do item. Ao perder o foco, regressa à posição inicial. Manter também `scroll-margin-block` para a deslocação nativa.
- Mostrar a mensagem junto à ação. Conservar as regiões de anúncio no documento e evitar repetir contagens iguais. Ao filtrar, indicar os registos visíveis e o total. Sem resultados, retirar as operações em lote da navegação.
- Conservar avisos e limitações no fluxo de leitura. Os exemplos fictícios e os diagnósticos declarativos têm de continuar identificados, incluindo na impressão.
- Em tabelas largas, manter a legenda dentro da largura visível. Em cada região com deslocação horizontal, declarar em `--columns` o número de colunas. A partir de 24, 32 e 40 rem de largura útil cabem três, quatro e cinco colunas completas. Abaixo de 24 rem cabem duas. Manter a região identificada e acessível por teclado. Na impressão, retirar a largura mínima e a navegação.

## Verificar uma alteração

Com Chrome, Chromium ou Edge instalado, a partir da raiz do projeto, executar os testes com exemplos sintéticos.

```sh
python -B -m unittest -v tests.test_local_design tests.test_workspace_notebook tests.test_workspace_package
python -B -m scripts.run_ci_tests browser
python -B -m scripts.run_ci_tests keyboard
```

Conferir a 320, 768 e 1280 px, também com teclado e ampliação. No caderno, verificar o modo escuro, o texto completo do modo de acrescentar, uma edição pendente e uma pesquisa vazia. Percorrer os campos nos dois sentidos com Tab e Shift+Tab. Verificar se o contorno continua visível quando uma caixa de texto começa junto ao fundo do ecrã.

Com a pesquisa focada, alternar entre a janela larga e a estreita sem recarregar a página. O campo visível, o filtro e o rascunho devem ser preservados. Deslocar a página para o início sem mudar o foco e redimensionar outra vez. A leitura deve permanecer no início.

Durante uma leitura de ficheiro pendente, mover o foco para o editor ou para uma ação da lista. Uma recusa ou cancelamento deve conservar a posição; o aviso continua na região de ficheiros. Ao acrescentar, recuperar a ação do mesmo registo; ao substituir, voltar à pesquisa, mesmo se o novo registo reutilizar o ID. Se o utilizador se afastou deliberadamente do controlo focado, não deslocar a leitura para o aviso. Conferir com 320 × 320, 360 × 400 e 320 × 700 px. Esta prova de foco e DOM não verifica a fala do leitor de ecrã.

No painel, navegar até ao inventário e abrir e fechar os detalhes. Nos relatórios, conferir a última coluna, as legendas e a pré-visualização de impressão. O teste de geometria não verifica os anúncios de um leitor de ecrã nem a saída numa impressora física.

### Foco e escala

1. Depois de ir ao inventário, colocar a primeira ligação a 2 px do topo e focá-la. A ligação deve ficar ativa e com pelo menos 6 px livres de imediato e após duas atualizações do ecrã. Confirmar também com Shift+Tab. Nas cinco vistas com menu, repetir nos dois extremos, inclusive quando o navegador mantém a posição de deslocação. As outras ligações devem permanecer no lugar.
2. Conferir as declarações CSS e as dimensões desenhadas. A 125%, por exemplo, uma borda de 1 px CSS pode ocupar um píxel físico e o navegador devolver 0,8 px CSS. Os [testes de geometria](../tests/local_design_geometry.py) comparam as vistas com uma amostra independente de medidas fixas no mesmo motor. As escalas integrais exigem as espessuras exatas. Remover uma borda, reduzir o foco ou encolher um controlo deve falhar também nas escalas fracionárias.
3. Ao redimensionar o caderno, verificar o ecrã pedido e comparar a janela real com a medição do navegador em branco, feita antes da abertura do HTML. Repetir com uma segunda janela dimensionada por CSS para exigir exatamente 1 280 × 950, 320 × 700, 700 × 320 e 360 × 700 px. Em ambas, verificar o campo ativo, o rascunho, o filtro, a contagem e a posição de leitura.

Se mudar a vista inicial, conferir a [pré-visualização do README](assets/painel-demo.svg). O SVG usa texto e formas simples, sem fontes ou imagens embebidas. As medidas correspondem ao painel em Chromium a 960 × 578 px CSS. O teste compara o texto com o cabeçalho e a primeira secção do HTML. Confirmar também o alinhamento, o aviso e os três registos de exemplo.

## Compatibilidade dos pacotes

Os novos HTML alteram os bytes dos pacotes de demonstração A1 e do caderno. Para comparar um pacote antigo com a versão que o produziu, usar o checkout correspondente. A validação estrutural do ZIP e a correspondência exata com o checkout são verificações distintas.

O HTML canónico dos [metadados A2](METADATA.md) é comparado byte a byte pelo [verificador](../scripts/a2_verify.py). Mantém os estilos da sua versão. Alterar essa representação exige tratar a compatibilidade das exportações anteriores. O dossier apresenta a projeção dos metadados validados sem modificar o original.
