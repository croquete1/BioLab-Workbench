# Protocolo de validação

1. Definir o benchmark permitido, pergunta, referência, métrica, tolerância e critérios de falha antes de executar. Começar com exemplos públicos benignos e não sensíveis; revisão de âmbito antes de cálculos.
2. Registar origem e licença dos dados; congelar versão e hashes. Evitar fuga treino/teste e seleção retrospetiva de resultados.
3. Executar em ambiente isolado, com limites e sem depender de serviços pagos; capturar versão do motor, ambiente, parâmetros e artefactos.
4. Comparar com baseline/referência, repetir independentemente e reportar desvios, incerteza e falhas. Não alterar tolerâncias para obter aprovação.
5. Verificar se fontes sustentam afirmações, se a visualização deriva dos dados reais e se as conclusões excedem o âmbito do modelo. Revisão humana obrigatória antes de divulgação científica.
6. Guardar metadados e evidências necessárias, eliminar temporários da própria operação e respeitar políticas de retenção e quotas.

## Separação entre software e ciência
O regime individual temporário de AGENTS.md permite apenas revisão técnica de alterações elegíveis de software/documentação. Não altera este protocolo, a aprovação humana, a revisão independente científica, os limites de execução, os direitos de dados ou as condições de divulgação.

## Critérios de abandono/reorientação
Não avançar para uma plataforma geral ou rede distribuída se o MVP não demonstrar reprodução confiável, vantagem de usabilidade/reprodutibilidade em relação a ferramentas existentes e interesse de pelo menos um investigador externo. Considerar contribuir diretamente para upstream.

## Evidência de aceitação
Cada critério encerrado inclui referência ao commit/PR, comando, resultado, ambiente, limitações e revisão. Resultados sintéticos só provam comportamento de software; não validam ciência. CI verde não substitui revisão científica.

### Verificação da checklist
Para marcar um critério, acrescentar exatamente uma referência `Evidência: https://github.com/croquete1/BioLab-Workbench/commit/<SHA completo>` na linha correspondente. O commit deve já existir na main. Não é permitido acrescentar um segundo marcador de evidência, mesmo malformado. A checklist usa Markdown restrito: não admite blocos delimitados por três ou mais acentos graves ou tils, nem comentários HTML, para evitar contabilizar critérios ou referências ocultos. O validador não é um renderizador Markdown completo. O validador ignora referências Git de substituição (`refs/replace`) e grafts, isola as variáveis de ambiente `GIT_*` herdadas e exige a raiz de um checkout para impedir o redirecionamento acidental para outro repositório ou para um repositório pai. Não constitui uma fronteira de segurança contra um checkout local adulterado; a configuração e os objetos locais devem ser de confiança. O validador verifica tipo de objeto e ancestralidade face à referência local sincronizada `refs/remotes/origin/main`; atualizar essa referência antes do comando local. O CI usa histórico completo. Esta verificação não comprova que o commit contém evidência suficiente, nem substitui revisão humana, CI pós-merge ou proteção da branch.

Manutenção do validador da checklist (#19): apenas as linhas de tarefa canónicas são contabilizadas; variantes com outros marcadores de lista, indentação, lista numerada ou citação são rejeitadas, evitando divergência entre apresentação e contagem. Confirmar a estrutura integral e a sintaxe de todas as referências antes das consultas de evidência Git. Mantêm-se a verificação de ancestralidade, a revisão humana e os restantes gates. Não é um renderizador Markdown completo.

Manutenção (#29): preservar também a rejeição de critérios explicitamente identificados com checkbox malformado (por exemplo, colchetes excedentes ou separadores Unicode após o checkbox). A deteção complementa as variantes de tarefa já rejeitadas e ocorre antes das consultas de evidência. A prosa portuguesa e o formato canónico mantêm-se; não altera estados, política de aprovação ou verificação de ancestralidade.

## Cobertura de browser dos diagnósticos e da distribuição de VRAM

O teste existente `python -m unittest discover -s tests -p e2e_keyboard.py -v` passa a gerar também o painel de diagnóstico de uma conferência real de 32 documentos sintéticos (11 coerentes, 11 inválidos, 10 indisponíveis) e a comparação de inventários com distribuição opcional de 512 valores distintos de VRAM. O primeiro painel é gerado depois de apagar os documentos de entrada; o segundo usa duas observações fictícias com 256 registos cada. Não executa cargas de cálculo nem recolhe hardware.

As páginas HTML reais, sem alteração ou instrumentação incorporada, são abertas em Chromium/Edge preexistente. Verificar todas as células das duas tabelas por página em 375 e 1280 px, 32 posições de auditoria, 19 campos de inventário e 512 valores de distribuição; referências internas válidas, ausência de elementos com recursos externos declarados e ausência de overflow do documento. Reutilizar Tab/Shift+Tab/Enter sintetizados no pipeline do browser, foco de secções e atalho para o conteúdo. Conferir separadamente cada região deslocável (quatro ensaios), com o mesmo prazo de estabilização e sem aceitar timeout como sucesso. Os logs DIAGNOSTIC_BROWSER e DIAGNOSTIC_SCROLL registam SO, dimensão, linhas e medições. O tempo de navegação até prontidão inclui DevTools, carregamento e frames: é diagnóstico exploratório, não benchmark de desempenho do programa, sem limiar temporal novo.

Sem novas dependências ou workflows. Não prova ausência de tráfego de fundo do browser, navegação física por teclado, tecnologia assistiva, avaliação visual humana ou autenticidade do diagnóstico. F06.3 permanece aberta; CI Windows/Linux da candidata obrigatório.

### F06.3 — prova de renderização em browser (#433)

A [PR #440](https://github.com/croquete1/BioLab-Workbench/pull/440) integrou o teste de abertura do HTML gerado a partir de dados sintéticos. No commit integrado `6938ea8cfdf62cc4815c93f7c2e1bfb8449f7bcb`, o [CI pós-merge 50342580286](https://github.com/croquete1/BioLab-Workbench/actions/runs/50342580286) passou 8/8. O teste `test_audit_comparison_cli_opens_and_reflows` executou sem skips no perfil de browser em [Ubuntu](https://github.com/croquete1/BioLab-Workbench/actions/runs/50342580286/job/155298753142) e [Windows](https://github.com/croquete1/BioLab-Workbench/actions/runs/50342580286/job/155298753668), ambos com 14/14 testes do perfil. É evidência de renderização e adaptação do HTML em Chromium, não de anúncios por leitor de ecrã.

O issue [#433](https://github.com/croquete1/BioLab-Workbench/issues/433) foi fechado depois da prova de browser integrada por #440 e da respetiva documentação em #444. Isto confirma a renderização do relatório de comparação, não a fala de um leitor de ecrã; F06.3 continua aberta.

Para a prova assistiva da [#44](https://github.com/croquete1/BioLab-Workbench/issues/44), usar apenas HTML sintético; registar SHA, sistema, browser, leitor de ecrã e idioma. Confirmar e transcrever o anúncio do título e cabeçalhos, a secção de destino após ativar uma âncora por teclado e o contexto das células ao navegar na tabela. Distinguir resultados observados, falhas e passos não executados. A nova regressão em `tests/e2e_keyboard.py` consulta a árvore de acessibilidade computada do Chromium pelo CDP e verifica landmarks, regiões, cabeçalhos, estados, incerteza, proveniência e zero/desconhecido. Complementa as verificações DOM; não observa fala, não substitui leitor de ecrã e não fecha F06.3.

### F06.3 — árvore de acessibilidade computada do painel (#445)

A [PR #445](https://github.com/croquete1/BioLab-Workbench/pull/445) foi integrada no commit `80a8f75db9efdc0f81288a5777aaa3c6a2d63003`. CI pré-merge [50507877177](https://github.com/croquete1/BioLab-Workbench/actions/runs/50507877177) e pós-merge [50508334429](https://github.com/croquete1/BioLab-Workbench/actions/runs/50508334429) passaram 8/8 em cada execução. Nos jobs docs pós-merge de [Ubuntu](https://github.com/croquete1/BioLab-Workbench/actions/runs/50508334429/job/155846784337) e [Windows](https://github.com/croquete1/BioLab-Workbench/actions/runs/50508334429/job/155846784565), a nova identidade concluiu 30/30 testes `keyboard`, sem skips não autorizados. Os logs `PANEL_AX_TREE` registam cinco regiões e 319/312 nós não ignorados, respetivamente.

A evidência limita-se à árvore AX computada pelo Chromium da fixture sintética. Não verifica fala de leitor de ecrã ou revisão visual humana; a prova assistiva da #44 e os restantes gates de F06.3 continuam abertos.
