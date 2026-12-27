# Política de segurança

## Âmbito e estado
O BioLab Workbench está em desenvolvimento inicial, sem release de produção suportada. A main e as candidatas têm estados distintos. Consultar [estado e continuidade](docs/STATUS.md) e [regras do projeto](AGENTS.md). O software não é um dispositivo médico nem um sistema de decisão clínica.

## Reporte responsável
- Para vulnerabilidades de segurança, utilizar o reporte privado do GitHub: separador Security, [Report a vulnerability](https://github.com/croquete1/BioLab-Workbench/security/advisories/new). Ativação confirmada por consultas só de leitura à API do repositório em 2026-12-09, 2026-12-13 e 2026-12-18 (`gh api repos/croquete1/BioLab-Workbench/private-vulnerability-reporting` → `enabled: true`). É uma fotografia, não uma garantia de disponibilidade permanente: a configuração pode mudar, por isso convém voltar a confirmar antes de enviar o relato.
- O formulário do GitHub destina-se a vulnerabilidades e pode exigir resumo, detalhes, prova de conceito e impacto ([documentação oficial](https://docs.github.com/en/code-security/how-tos/report-and-fix-vulnerabilities/report-privately)). Não o utilizar para incidentes que não sejam claramente vulnerabilidades: a adequação do canal a esses casos não está confirmada e a política não pressupõe que o rascunho de advisory aceite ou proteja esses relatos.
- Se o formulário estiver indisponível, falhar ou não for aplicável, abrir uma issue pública apenas com o pedido "contacto privado", sem tipo de incidente, descrição, dados, caminhos nem SHA afetado. Não existe outro canal privado confirmado; esse pedido público não garante resposta privada nem prazo. Não inventar endereços de contacto nem publicar detalhes na issue.
- Num relato de vulnerabilidade, incluir o SHA afetado, ambiente, comportamento esperado/observado, impacto e logs sanitizados; acrescentar uma reprodução mínima com dados sintéticos de software quando útil. Não enviar credenciais, dados pessoais, dados clínicos ou materiais restritos.
- Não testar contra sistemas de terceiros sem autorização. Não incluir instruções, materiais ou exemplos biológicos perigosos.

## Triagem e correção
O mantenedor deve confirmar receção, âmbito e impacto; registar a versão afetada; limitar a divulgação; preparar correção e teste de regressão; obter revisão independente e validar o SHA corrigido antes da integração. Coordenar a divulgação com o autor do reporte. Não prometer prazos de resposta ou cobertura de versões ainda não estabelecidos.

Se a correção ou a reprodução envolver recursos não autorizados, interromper essa atividade e solicitar revisão de âmbito. Não enfraquecer os controlos de segurança para reproduzir uma falha.

## Reporte de incidentes

Um incidente é qualquer evento que comprometa segurança, privacidade, direitos, âmbito permitido ou integridade da evidência, mesmo sem vulnerabilidade no código.

| Tipo | Exemplos | Canal |
|---|---|---|
| Vulnerabilidade | Escape de limites, leitura de caminhos não pedidos, execução não autorizada | Reporte privado (acima) |
| Segredo ou dado pessoal exposto | Credencial, inventário bruto identificável ou dado clínico num commit, log ou artefacto | Apenas pedido mínimo de contacto público até existir um canal privado confirmado; não repetir o dado |
| Uso fora do âmbito | Pedido ou execução relacionada com agentes perigosos, dados clínicos ou tarefas de terceiros | Apenas pedido mínimo de contacto público |
| Integridade da evidência | Resultado, pontuação, hash ou estado de CI fabricado ou alterado; critério marcado sem prova | Reporte privado apenas se constituir vulnerabilidade; caso contrário, pedido mínimo de contacto público |
| Direitos e licenças | Recurso de terceiros incluído sem licença ou autorização verificável | Apenas pedido mínimo de contacto público |
| Cadeia de fornecimento / CI | Ação, toolchain ou dependência adulterada; segredo de CI exposto | Reporte privado apenas se constituir vulnerabilidade; caso contrário, pedido mínimo de contacto público |

Nenhum tipo de incidente exige divulgação pública. Para incidentes que não sejam claramente vulnerabilidades, ou quando a adequação do formulário não estiver confirmada, não submeter detalhes nesse formulário nem publicar tipo, descrição, SHA ou dados. Usar apenas a alternativa mínima acima; não há garantia de resposta privada nem prazo.

Procedimento do mantenedor, sem prazos prometidos:
1. **Conter:** parar a operação afetada, não executar mais nada no âmbito em causa e preservar a evidência necessária (SHA, comandos, logs sanitizados). Revogar e substituir credenciais expostas; a eliminação de um commit não anula a exposição.
2. **Registar:** data, SHA ou versão afetada, tipo, impacto conhecido e incerteza, sem copiar dados sensíveis para canais públicos.
3. **Corrigir:** regressão que reproduza a causa, correção em PR com revisão aplicável (independente quando a alteração tocar segurança, autorização, isolamento ou execução), CI no SHA exato e pós-merge.
4. **Comunicar:** informar quem reportou e, quando aplicável, os afetados; corrigir publicamente afirmações ou critérios incorretos no [estado](docs/STATUS.md) e no roadmap, sem apagar o histórico.
5. **Aprender:** registar a lição reutilizável em [ENGINEERING.md](docs/ENGINEERING.md#registo-de-aprendizagem) e reavaliar os gates afetados. Nunca reduzir controlos para encerrar um incidente.

O [uso permitido e as limitações](docs/USO.md) definem o âmbito a partir do qual se avalia o uso indevido. Este procedimento acrescenta passos de resposta; não substitui nem relaxa os gates de segurança, a revisão independente ou a aprovação humana já exigidos em AGENTS.md.

## Limites
Esta política define o processo proposto. O canal privado do GitHub estava ativo nas consultas de 2026-12-09, 2026-12-13 e 2026-12-18 (ver acima), sem garantia de disponibilidade permanente; não existe uma equipa de resposta dedicada, prazos garantidos nem auditoria de segurança do projeto. Não estabelece autorização para execução científica, divulgação de resultados ou testes fora do âmbito aprovado.
