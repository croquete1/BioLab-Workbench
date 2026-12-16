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

### Comparação de sessões: validações reutilizadas

`python -m scripts.benchmark_evidence_compare --samples 31` mede a comparação de duas sessões sintéticas guardadas (63 cargas declaradas, 1/256 registos gráficos e NVIDIA por observação, com/sem distribuição geral de VRAM). Inclui leitura limitada, descodificação, validação e comparação; exclui a produção das fixtures, serialização de saída e arranque do processo. O percurso de referência reproduz as validações repetidas anteriores através das APIs públicas atuais; não é uma execução de outro SHA. Alterna a ordem, exige igualdade dos resultados antes e durante a medição, e mede o pico de alocações rastreadas separadamente. CI: nove amostras por cenário, sem limiares temporais. O novo percurso valida duas matrizes, quatro inventários e quatro resumos NVIDIA, quando presentes, e reutiliza quatro projeções de inventário nas quatro comparações; nenhum predicado de validação é removido. Mantém precedência da validação anterior sobre leitura do segundo documento, formatos, estados e flags. Os resultados não medem RSS, capacidade física, ciência nem ganho global. F09.1 aberta; resultados do CI a confirmar antes do merge.
