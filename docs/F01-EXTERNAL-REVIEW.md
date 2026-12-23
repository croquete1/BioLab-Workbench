# F01.2 — pedido de revisão externa

O [dossier #7](https://github.com/croquete1/BioLab-Workbench/issues/7) mantém a decisão. A [PR #577](https://github.com/croquete1/BioLab-Workbench/pull/577) é pública. O revisor pode ler o diff e os resultados públicos sem convite de escrita, tokens do projeto, dados ou binários. Confirmar experiência relevante, independência face à autoria e ao produtor e eventuais conflitos. Obter opiniões complementares se uma pessoa só cobrir um sistema. A revisão técnica do agente e o CI não contam como aprovação humana.

## Âmbito da primeira revisão

Registar no parecer o SHA completo do HEAD e da base, os ficheiros efetivamente vistos, a identidade do revisor, os limites da revisão, as falhas encontradas, as correções verificadas e a decisão por sistema. Usar a interface de revisão do GitHub ou um relatório de autoria verificável ligado à PR. Reconfirmar o diff e o CI após alterações. Comunicar falhas sensíveis por canal privado.

1. Conferir [a entrada e a saída do runner](../scripts/f01_artifact_smoke.py), incluindo recusa antes do download, SHA e âmbito por SO, entradas ambíguas, saída contínua, tempo, erro e cancelamento. Verificar a identidade do recurso antes de permitir limpeza.
2. Em [isolamento](../scripts/f01_sandbox.py), distinguir os limites configurados dos medidos. Rever rede, filesystem, privilégios, CPU, memória, processos, quota, acesso a GPU e limpeza após falha. Comparar o utilizador e os mounts Linux com o perfil real. No Windows, comparar token, ACL, VHDX e Job Object. Confirmar nos logs os dois volumes e ausência de processos remanescentes. A quota exercida pelo processo de preparação não demonstra as permissões do candidato.
3. Decidir apenas a integração da alteração revista. Para execução, rever separadamente cada artefacto, os comandos e recursos por SO e a aprovação do proprietário. Não iniciar workflows manuais durante a revisão.

## Seis planos para exame sem instalação

Na raiz do checkout revisto, usar `python -m scripts.f01_batch`. Confrontar os seis campos sha256 dos planos com PLANS e os dois âmbitos com SCOPES em [f01_batch.py](../scripts/f01_batch.py). Ler source, input_sha256, tool_sha256, recipe, requirements e pending de cada plano. Exigir execution_authorized falso e execution igual a NOT_RUN. Para cada par Linux e Windows, aplicar os mesmos critérios de [reprodução e atribuição](F01-BUILDS.md).

| Via | Evidência a obter do produtor | Exclusão que se mantém |
|---|---|---|
| RDKit por fonte | Identidade do produtor e da ferramenta, materiais fixados, duas construções independentes por SO, atestações que liguem as wheels aos mapas originais, inventário e avisos | Uma wheel nova exige âmbito próprio. Os hashes PyPI não a identificam. |
| Mol* mínimo | Perfil viewer sem encoder, metafile e saídas JS/CSS autenticadas, avisos dos componentes realmente incluídos e prova de funcionamento local sem rede | Não aceitar o pacote completo ou os bundles PDBe pelo simples facto de terem assinatura. |
| OpenMM CPU privado | Direitos de uso e transferência antes de qualquer entrega, retenção e custódia identificadas, composição por objeto e mapas das quatro medições | Não publicar binários nem utilizar os 97 recursos excluídos. Suspender se a receita depender deles. |

Nenhum destes pedidos concede acesso ou autoriza build. A qualificação do produtor não substitui a revisão independente do isolamento. Após as aprovações aplicáveis, registar por ensaio o SO e imagem, hardware, versão, hashes, parâmetros, unidades, tempo, RAM, VRAM ou indisponibilidade, disco, falhas e limitações. Anexar resultados negativos ao dossier. Só propor o fecho com evidência real em ambos os sistemas na main e CI pós-merge.
