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

- Navegação por âncoras internas; títulos semânticos, tabela com cabeçalhos, texto de estados e detalhes nativos. CSS responsivo; revisão visual e com tecnologias assistivas ainda não executada.
- Registos fictícios de estados; sem percentagens de conclusão, pontuações ou resultados científicos.
- Referências v1: representação da saída introduzida em #42, fixture declarada, não execução da CLI.
- Inventário v6: fixture validada pelo consumidor real introduzido em #43; zero distinto de desconhecido, sem inferência de quotas, capacidade ou ausência física.
- Validação automatizada pelo teste estrutural HTML e execução real do gerador em Windows/Linux no CI existente. Não substitui teste em browser, acessibilidade assistiva ou medição de desempenho.
- F06.3 permanece aberta: falta painel integrado de experiências reais autorizadas, validação visual e de acessibilidade, desempenho e todos os gates originais. Ver ROADMAP.md e STATUS.md.

`python -m unittest discover -s tests -p test_demo_panel.py -v`
