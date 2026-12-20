# Manutenção do software próprio

Proposta parcial para F12.3 do [roadmap](ROADMAP.md). Aplica-se a documentação, CI e software próprio já autorizado; não pressupõe um serviço ativo nem autoriza integrações, novas despesas ou execução científica. Não substitui [AGENTS.md](../AGENTS.md) nem a [política de segurança](../SECURITY.md).

## Responsabilidade e cadência

| Quando | Responsável | Verificação e registo |
|---|---|---|
| Após cada merge | Mantenedor da alteração | Confirmar CI do SHA na main. Distinguir falha, cancelamento e resultado não executado. Abrir ou atualizar uma única issue se existir uma regressão material. |
| Semanalmente | Mantenedor designado pelo proprietário | Rever as falhas abertas, avisos das ferramentas de software já em uso e pendências de revisão. Registar data e decisão na issue existente, sem repetir relatórios sem alterações. |
| Mensalmente, ou antes de uma nova despesa | Proprietário | Rever utilização e custos, cobertura dos responsáveis e exceções em aberto. Qualquer serviço pago ou aumento de orçamento requer autorização prévia. |

Sem responsável identificado, registar a revisão como pendente, nunca como realizada. Uma proposta de atualização do software próprio indica versão, impacto, regressão a cobrir e forma de reversão. Esta proposta não aprova alterações a upstreams nem define uma cadência de revisão científica; esses pontos precisam de decisão separada do proprietário e de revisão qualificada.

## Quando suspender ou retomar

| Sinal | Decisão imediata | Evidência mínima para retomar |
|---|---|---|
| CI pós-merge falha em verificação necessária | Suspender novas integrações dependentes. Registar o SHA, execução e verificação afetada. | Causa identificada, correção ou reversão revista e CI aprovado no SHA corrigido da main. |
| Indício credível de exposição de dados ou de perda de integridade | Suspender a operação afetada e usar o canal indicado em SECURITY.md. Não colocar conteúdo sensível em issues ou logs públicos. | Âmbito apurado, contenção confirmada, verificação de recuperação e autorização do proprietário. |
| Custo ou acesso excede o autorizado | Não iniciar a operação ou suspender a parte afetada. | Limite reposto ou autorização explícita registada; confirmar que a causa não subsiste. |

Quem deteta o problema pode parar a sua própria operação e sinalizar o bloqueio; não pode suspender serviços de terceiros, alterar permissões ou apagar dados por iniciativa própria. Uma retentativa verde, por si só, não demonstra que o problema foi corrigido.

## Registo mínimo

Data UTC, responsável, âmbito, SHA, ligação à evidência, estado, efeito observado, decisão e condição de retoma. Usar PASS, FAIL, NOT_RUN ou BLOCKED_ENVIRONMENT para cada verificação. Registar apenas o necessário; não incluir segredos, dados pessoais ou conteúdo de perfis locais.

F12.3 continua aberto: este documento não demonstra que a cadência foi cumprida, que algum incidente foi resolvido ou que houve revisão científica.
