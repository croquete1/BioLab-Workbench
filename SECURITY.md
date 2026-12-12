# Política de segurança

## Âmbito e estado
O BioLab Workbench está em desenvolvimento inicial, sem release de produção suportada. A main e as candidatas têm estados distintos. Consultar [estado e continuidade](docs/STATUS.md) e [regras do projeto](AGENTS.md). O software não é um dispositivo médico nem um sistema de decisão clínica.

## Reporte responsável
- Utilizar a opção de reporte privado de vulnerabilidades do GitHub, se estiver ativa no repositório, no separador Security. A disponibilidade desse canal ainda não foi confirmada.
- Se o reporte privado não estiver disponível, pedir ao proprietário um canal privado de contacto, sem publicar detalhes técnicos sensíveis numa issue pública. Não inventar endereços de contacto.
- Incluir o SHA afetado, ambiente, comportamento esperado/observado, impacto, logs sanitizados e uma reprodução mínima com dados sintéticos de software. Não enviar credenciais, dados pessoais, dados clínicos ou materiais restritos.
- Não testar contra sistemas de terceiros sem autorização. Não incluir instruções, materiais ou exemplos biológicos perigosos.

## Triagem e correção
O mantenedor deve confirmar receção, âmbito e impacto; registar a versão afetada; limitar a divulgação; preparar correção e teste de regressão; obter revisão independente e validar o SHA corrigido antes da integração. Coordenar a divulgação com o autor do reporte. Não prometer prazos de resposta ou cobertura de versões ainda não estabelecidos.

Se a correção ou a reprodução envolver recursos não autorizados, interromper essa atividade e solicitar revisão de âmbito. Não enfraquecer os controlos de segurança para reproduzir uma falha.

## Limites
Esta política define o processo proposto. Não confirma que o reporte privado esteja ativo, que exista uma equipa de resposta dedicada ou que o projeto tenha sido auditado. Não estabelece autorização para execução científica, divulgação de resultados ou testes fora do âmbito aprovado.
