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

Consumir apenas uma geração com código de saída 0. O ficheiro é descartável; não o adicionar ao Git. Não contém dados reais. O comando não lê stdin nem ficheiros externos, não abre navegador nem inicia servidor. O operador escolhe onde guardar a resposta.

## Âmbito e evidência

- Navegação por âncoras internas; títulos semânticos, tabela com cabeçalhos, texto de estados e detalhes nativos. CSS responsivo; atalho de teclado para o conteúdo principal, visível quando recebe foco. A validação visual parcial da versão anterior em Chromium está documentada abaixo; a secção de comparação requer nova prova de browser, e tecnologias assistivas ainda não foram verificadas.
- Registos fictícios de estados; sem percentagens de conclusão, pontuações ou resultados científicos.
- Referências v1: representação da saída introduzida em #42, fixture declarada, não execução da CLI.
- Comparação v1: quatro estados declarativos e ambos os digests, com ausência explícita. Os manifestos do exemplo são distintos dos da secção de referências. O painel não executa a CLI. Os testes Rust e Python confrontam a saída real da CLI e a apresentação com a mesma fixture em `tests/fixtures/panel-comparison-v1.json` (entrada TSV correspondente). Os ficheiros de teste não são lidos pelo gerador em execução.
- Inventário v6: fixture validada pelo consumidor real introduzido em #43; zero distinto de desconhecido, sem inferência de quotas, capacidade ou ausência física.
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

Limitações: revisão não independente, apenas software; sem leitor de ecrã, medição de desempenho, browser Windows ou integração científica. CI Windows/Linux do novo HEAD continua obrigatório; F06.3 aberta.
