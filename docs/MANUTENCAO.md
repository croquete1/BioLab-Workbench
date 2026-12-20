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
| CI pós-merge pendente, falhado, incompleto ou cancelado | Manter as integrações dependentes suspensas até cumprir a evidência mínima de retoma; uma execução terminada com falha ou cancelamento não levanta a suspensão. Registar o SHA, a execução e o job afetado. Se necessário, preparar uma correção ou reversão pelo processo de revisão normal. | Confirmar que cada um dos oito jobs esperados terminou com sucesso numa única tentativa do CI de push, no SHA exato da main. Uma entrada repetida não substitui um job em falta. Jobs ausentes, ignorados, cancelados ou de outro SHA não contam. Se houve falha, demonstrar também a causa e a respetiva correção ou reversão revista. |
| Indício credível de exposição de dados ou de perda de integridade | Suspender a operação afetada e usar o canal indicado em SECURITY.md. Não colocar conteúdo sensível em issues ou logs públicos. | Âmbito apurado, contenção confirmada, verificação de recuperação e autorização do proprietário. |
| Custo ou acesso excede o autorizado | Não iniciar a operação ou suspender a parte afetada. | Limite reposto ou autorização explícita registada; confirmar que a causa não subsiste. |

Quem deteta o problema pode parar a sua própria operação e sinalizar o bloqueio; não pode suspender serviços de terceiros, alterar permissões ou apagar dados por iniciativa própria. Uma retentativa verde, por si só, não demonstra que o problema foi corrigido.

## Registo mínimo

Data UTC, responsável, âmbito, SHA, ligação à evidência, estado, efeito observado, decisão e condição de retoma. Usar PASS ou FAIL apenas para verificações executadas com resultado conhecido. Usar NOT_RUN quando não se executou a verificação e BLOCKED_ENVIRONMENT quando o ambiente impediu a verificação; registar a causa em ambos os casos. Enquanto uma execução aguarda resultado, anotar como pendente; se foi cancelada, registar o cancelamento e o motivo conhecido. Nenhum destes estados equivale a PASS. Registar apenas o necessário; não incluir segredos, dados pessoais ou conteúdo de perfis locais.

F12.3 continua aberto: este documento não demonstra que a cadência foi cumprida, que algum incidente foi resolvido ou que houve revisão científica.

## Evidência para aceitar F12.3

O [registo permanente #477](https://github.com/croquete1/BioLab-Workbench/issues/477) guarda as verificações técnicas do Codex e as decisões do proprietário. Uma tarefa agendada, o merge da documentação ou um CI verde não demonstram por si só que o processo foi aplicado.

| Parte do critério | Evidência a registar | O que não conta |
|---|---|---|
| Manutenção recorrente | Pelo menos duas revisões semanais completas em semanas consecutivas, com data UTC, responsável, SHA, verificações realizadas e decisão. Um problema sem solução deve ficar com responsável e data para nova verificação. | Uma verificação parcial, duas revisões na mesma semana, repetir a evidência anterior ou uma agenda sem execução. |
| Regressões e suspensão | Rever o CI pós-merge do SHA atual da main e as regressões abertas. Registar uma amostra de decisão de suspensão e de retoma; assinalar se foi um ensaio documental ou um caso real. Se não houve incidente, não inventar um. | CI de outro SHA, resultados parciais, ou um ensaio apresentado como operação real. |
| Custos e exceções | Registo datado do proprietário com as rubricas revistas e a decisão de manter, corrigir ou adiar. Publicar apenas a conclusão não sensível. Se não houver acesso aos valores, indicar «não verificado» e quem pode confirmar. | Inferir custo zero da ausência de faturas ou confundir uma estimativa com utilização observada. |
| Atualização de dependências externas | Para ferramentas de manutenção já autorizadas, registar versão atual, fonte oficial do aviso, decisão e responsável. Se houver proposta concreta de atualização, exigir PR separada, revisão do impacto e validação no SHA candidato, mantendo os controlos existentes. | Atualizar por rotina sem verificar o impacto, ou dar por revistas dependências fora deste âmbito. A atualização de upstreams fora deste âmbito continua por validar separadamente. |
| Revisão científica periódica | Referência à decisão do proprietário que identifica o revisor qualificado e ao registo dessa revisão, validado pelo próprio revisor. | Revisão do Codex, CI ou aprovação apenas técnica. Não preencher esta linha em nome do revisor. |

Antes de propor o fecho, o proprietário confirma a evidência de todas as linhas e a respetiva integração na main. Se faltar prova suficiente em qualquer linha, manter F12.3 aberto e indicar no registo o que está pendente. Um resultado «não verificado» informa o estado, mas não satisfaz a aceitação. Não alterar a contagem oficial neste documento.

### Ensaio de mesa da suspensão e do registo

| Entrada hipotética | Decisão esperada |
|---|---|
| Job em falta ou cancelado, mesmo com os restantes aprovados | Manter as integrações dependentes suspensas; não assinalar PASS. |
| Execução 8/8 de outro SHA, ou jobs somados de tentativas diferentes | Rejeitar como prova de retoma. |
| Oito resultados aprovados, mas com um job repetido a ocupar o lugar de um job em falta | Rejeitar como prova de retoma. |
| CI de push 8/8 no SHA certo, mas causa da falha anterior por demonstrar | Manter pendente a retoma até existir a correção ou reversão revista. |
| Sem regressões abertas, mas com aviso de dependência novo | Registar a novidade e a decisão; não escrever «sem alterações». |
| Só existe um incidente reservado | Registar os detalhes no canal privado; no registo público, se necessário, anotar apenas que a revisão ocorreu. |
| Duas entradas em semanas consecutivas, mas uma não revê avisos ou pendências | Registar a revisão parcial; a cadência continua por comprovar. |

Estes cenários verificam se o plano tem uma decisão explícita para cada entrada; não simulam um serviço ativo nem substituem as revisões reais.
