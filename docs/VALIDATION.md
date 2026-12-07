# Protocolo de validação

1. Definir o benchmark permitido, pergunta, referência, métrica, tolerância e critérios de falha antes de executar. Começar com exemplos públicos benignos e não sensíveis; revisão de âmbito antes de cálculos.
2. Registar origem e licença dos dados; congelar versão e hashes. Evitar fuga treino/teste e seleção retrospetiva de resultados.
3. Executar em ambiente isolado, com limites e sem depender de serviços pagos; capturar versão do motor, ambiente, parâmetros e artefactos.
4. Comparar com baseline/referência, repetir independentemente e reportar desvios, incerteza e falhas. Não alterar tolerâncias para obter aprovação.
5. Verificar se fontes sustentam afirmações, se a visualização deriva dos dados reais e se as conclusões excedem o âmbito do modelo. Revisão humana obrigatória antes de divulgação científica.
6. Guardar metadados e evidências necessárias, eliminar temporários da própria operação e respeitar políticas de retenção e quotas.

## Critérios de abandono/reorientação
Não avançar para uma plataforma geral ou rede distribuída se o MVP não demonstrar reprodução confiável, vantagem de usabilidade/reprodutibilidade em relação a ferramentas existentes e interesse de pelo menos um investigador externo. Considerar contribuir diretamente para upstream.

## Evidência de aceitação
Cada critério encerrado inclui referência ao commit/PR, comando, resultado, ambiente, limitações e revisão. Resultados sintéticos só provam comportamento de software; não validam ciência. CI verde não substitui revisão científica.
