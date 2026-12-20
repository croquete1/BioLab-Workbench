# Manutenção do software próprio

Proposta parcial para F12.3 do [roadmap](ROADMAP.md). Aplica-se a documentação, CI e software próprio já autorizado; não pressupõe um serviço ativo nem autoriza integrações, novas despesas ou execução científica. Não substitui [AGENTS.md](../AGENTS.md) nem a [política de segurança](../SECURITY.md).

## Responsabilidade e cadência

| Quando | Responsável | Verificação e registo |
|---|---|---|
| Após cada merge | Mantenedor da alteração | Confirmar os oito jobs no CI de push do SHA exato na main. Distinguir pendente, falha, cancelamento e resultado não executado. Para regressões materiais sem informação sensível, abrir ou atualizar uma única issue; encaminhar incidentes pelo canal privado indicado em SECURITY.md. |
| Semanalmente | Mantenedor designado pelo proprietário | Rever as falhas abertas, avisos das ferramentas de software já em uso e pendências de revisão. Registar data, responsável e decisão numa única issue permanente de manutenção, mesmo quando não existam regressões abertas. Usar «sem alterações» apenas se também não houver novidades nos avisos ou nas pendências de revisão. Se surgir apenas um assunto reservado, manter o registo no canal privado; o registo público pode indicar só que a revisão ocorreu, sem caracterizar o resultado. Reutilizar o registo nas revisões seguintes. Ligar apenas issues não sensíveis; manter qualquer incidente de segurança, as suas referências e evidências no canal privado indicado em SECURITY.md. |
| Mensalmente, ou antes de uma nova despesa | Proprietário | Rever utilização e custos, cobertura dos responsáveis e exceções em aberto. Qualquer serviço pago ou aumento de orçamento requer autorização prévia. |

Sem responsável identificado, registar a revisão como pendente, nunca como realizada. Uma proposta de atualização do software próprio indica versão, impacto, regressão a cobrir e forma de reversão. Esta proposta não aprova alterações a upstreams nem define uma cadência de revisão científica; esses pontos precisam de decisão separada do proprietário e de revisão qualificada.

## Quando suspender ou retomar

| Sinal | Decisão imediata | Evidência mínima para retomar |
|---|---|---|
| CI pós-merge pendente, falhado, incompleto ou cancelado | Manter as integrações dependentes suspensas até cumprir a evidência mínima de retoma; uma execução terminada com falha ou cancelamento não levanta a suspensão. Registar o SHA, a execução e o job afetado. Se necessário, preparar uma correção ou reversão pelo processo de revisão normal. | Confirmar 8/8 jobs aprovados na mesma tentativa do push, no SHA exato da main. Jobs ausentes, ignorados, cancelados ou de outro SHA não contam. Se houve falha, demonstrar também a causa e a respetiva correção ou reversão revista. |
| Indício credível de exposição de dados ou de perda de integridade | Suspender a operação afetada e usar o canal indicado em SECURITY.md. Não colocar conteúdo sensível em issues ou logs públicos. | Âmbito apurado, contenção confirmada, verificação de recuperação e autorização do proprietário. |
| Custo ou acesso excede o autorizado | Não iniciar a operação ou suspender a parte afetada. | Limite reposto ou autorização explícita registada; confirmar que a causa não subsiste. |

Quem deteta o problema pode parar a sua própria operação e sinalizar o bloqueio; não pode suspender serviços de terceiros, alterar permissões ou apagar dados por iniciativa própria. Uma retentativa verde, por si só, não demonstra que o problema foi corrigido.

## Registo mínimo

Data UTC, responsável, âmbito, SHA, ligação à evidência, estado, efeito observado, decisão e condição de retoma. Usar PASS ou FAIL apenas para verificações executadas com resultado conhecido. Usar NOT_RUN quando não se executou a verificação e BLOCKED_ENVIRONMENT quando o ambiente impediu a verificação; registar a causa em ambos os casos. Enquanto uma execução aguarda resultado, anotar como pendente; se foi cancelada, registar o cancelamento e o motivo conhecido. Nenhum destes estados equivale a PASS. Registar apenas o necessário; não incluir segredos, dados pessoais ou conteúdo de perfis locais.

F12.3 continua aberto: este documento não demonstra que a cadência foi cumprida, que algum incidente foi resolvido ou que houve revisão científica.
