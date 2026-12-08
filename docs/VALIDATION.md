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
