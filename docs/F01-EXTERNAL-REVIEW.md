# F01.2 — pedido de revisão externa

O [dossier #7](https://github.com/croquete1/BioLab-Workbench/issues/7) mantém a decisão. A [PR #577](https://github.com/croquete1/BioLab-Workbench/pull/577) é pública. O revisor pode ler o diff e os resultados públicos sem convite de escrita, tokens do projeto, dados ou binários. Confirmar experiência relevante, independência face à autoria e ao produtor e eventuais conflitos. Obter opiniões complementares se uma pessoa só cobrir um sistema. A revisão técnica do agente e o CI não contam como aprovação humana.

## Âmbito da primeira revisão

Registar no parecer o SHA completo do HEAD e da base, os ficheiros efetivamente vistos, a identidade do revisor, os limites da revisão, as falhas encontradas, as correções verificadas e a decisão por sistema. Usar a interface de revisão do GitHub ou um relatório de autoria verificável ligado à PR. Reconfirmar o diff e o CI após alterações. Comunicar falhas sensíveis por canal privado.

1. Conferir [a entrada e a saída do runner](../scripts/f01_artifact_smoke.py), incluindo recusa antes do download, SHA e âmbito por SO, entradas ambíguas, saída contínua, tempo, erro e cancelamento. Verificar a identidade do recurso antes de permitir limpeza.
2. Em [isolamento](../scripts/f01_sandbox.py), distinguir os limites configurados dos medidos. Rever rede, filesystem, privilégios, CPU, memória, processos, quota, acesso a GPU e limpeza após falha. Comparar o utilizador e os mounts Linux com o perfil real. No Windows, comparar token, ACL, VHDX e Job Object. Confirmar nos logs os dois volumes e ausência de processos remanescentes. A quota exercida pelo processo de preparação não demonstra as permissões do candidato.
3. Decidir apenas a integração da alteração revista. Para execução, rever separadamente cada artefacto, os comandos e recursos por SO e a aprovação do proprietário. Não iniciar workflows manuais durante a revisão.

## Seis planos para exame sem instalação

### Identidade das fontes na revisão da #577

Em Windows, na [reserva](https://github.com/croquete1/BioLab-Workbench/issues/7#issuecomment-8001895099), consultei as árvores GitHub recursivas sem truncamento e os ficheiros fixados, apenas em memória. As três referências de versão resolvem para os commits de SOURCES. A API GitHub de commits devolveu a raiz prevista em cada caso e os estados de assinatura abaixo. Essa indicação do GitHub refere-se ao commit. Atestações de construção e direitos continuam a exigir prova separada.

| Revisão | Entradas sem diretórios | Ficheiros conferidos | Bytes conferidos | Assinatura segundo GitHub |
|---|---:|---:|---:|---|
| [RDKit Release_2026_09_3](https://github.com/rdkit/rdkit/commit/2b54009e0b381fa12447402412dd0701d16f8138) | 6538 | 9 | 67655 | unsigned |
| [Mol* v5.14.0](https://github.com/molstar/molstar/commit/1c8f9006168ce7a4d0e4fa590a4d413ec13eead7) | 1976 | 6 | 527003 | unsigned, incluindo a tag anotada |
| [OpenMM 8.6.1](https://github.com/openmm/openmm/commit/b399af4725573963b46d6c1083fdcf7a37615857) | 2263 | 22 | 345237 | valid |

Para repetir, fornecer a `python -m scripts.f01_batch --check-sources` um fluxo binário em stdin na ordem molstar, openmm, rdkit. Para cada projeto enviar primeiro o inventário `git ls-tree -rz --full-tree <commit>`, depois os bytes originais de cada caminho em `sorted(source.files)` de [SOURCES](../scripts/f01_build_plan.py). Prefixar cada bloco, incluindo cada inventário, pelo seu tamanho em oito bytes sem sinal, big-endian. Não incluir outros ficheiros. O verificador exige o SHA-256 da árvore e de cada ficheiro, o identificador do blob no caminho e um modo regular. A prova cobre os 37 ficheiros selecionados. Os outros conteúdos estão representados apenas pelo inventário. O lote real truncado, com byte adicional ou com o último byte alterado foi recusado.

OpenMM tem nove symlinks. Os 97 caminhos do [índice de exclusão](f01-openmm-exclusions.json) coincidem com a árvore e correspondem a 89 blobs. O blob `7fbcb44d1565b9f4152823048ae4802f353459f1` aparece em `wrappers/python/openmm/app/data/test.pdb` e `examples/python-examples/input.pdb`. Ambos ficam excluídos. A comparação usou metadados, sem ler os conteúdos desses recursos.

### Distribuições publicadas

Conferi os identificadores com [as distribuições fixadas](F01-DISTRIBUTIONS.md). Nenhum pacote foi instalado, importado ou executado.

- [RDKit PyPI](https://pypi.org/pypi/rdkit/2026.9.3/json) mantém as URLs e hashes cp315 x64 sem marca de retirada. Após SHA-256, zipfile.testzip passou em memória nos 1096 membros Linux e 1098 Windows. Nenhum nome termina em .map. Os dois pedidos de proveniência devolveram 404.
- [Mol* npm](https://registry.npmjs.org/molstar/5.14.0) mantém gitHead e SRI. O arquivo de 17849399 bytes passou verify_molstar em [f01_package_evidence.py](../scripts/f01_package_evidence.py), incluindo os índices dos mapas JS e CSS. O pedido de atestação devolveu 404. Os mapas do pacote publicado não identificam as saídas do perfil mínimo.
- [OpenMM conda-forge](https://api.anaconda.org/release/conda-forge/openmm/8.6.1) mantém os quatro SHA-256 cp315 CUDA 12.9 e 13.4 de Linux e Windows na etiqueta main. Comparação de metadados, sem nova transferência dos pacotes. Estes pacotes não correspondem à construção privada CPU.

### Provas ainda necessárias

Na raiz do checkout revisto, usar `python -m scripts.f01_batch`. Confrontar os seis campos sha256 dos planos com PLANS e os dois âmbitos com SCOPES em [f01_batch.py](../scripts/f01_batch.py). Ler source, input_sha256, tool_sha256, recipe, requirements e pending de cada plano. Exigir execution_authorized falso e execution igual a NOT_RUN. Para cada par Linux e Windows, aplicar os mesmos critérios de [reprodução e atribuição](F01-BUILDS.md).

| Via | Evidência a obter do produtor | Exclusão que se mantém |
|---|---|---|
| RDKit por fonte | Identidade do produtor e da ferramenta, materiais fixados, duas construções independentes por SO, atestações que liguem as wheels aos mapas originais, inventário e avisos | Uma wheel nova exige âmbito próprio. Os hashes PyPI não a identificam. |
| Mol* mínimo | Perfil viewer sem encoder, metafile e saídas JS/CSS autenticadas, avisos dos componentes realmente incluídos e prova de funcionamento local sem rede | Não aceitar o pacote completo ou os bundles PDBe pelo simples facto de terem assinatura. |
| OpenMM CPU privado | Direitos de uso e transferência antes de qualquer entrega, retenção e custódia identificadas, composição por objeto e mapas das quatro medições | Não publicar binários nem utilizar os 97 recursos excluídos. Suspender se a receita depender deles. |

Nenhum destes pedidos concede acesso ou autoriza build. A qualificação do produtor não substitui a revisão independente do isolamento. Após as aprovações aplicáveis, registar por ensaio o SO e imagem, hardware, versão, hashes, parâmetros, unidades, tempo, RAM, VRAM ou indisponibilidade, disco, falhas e limitações. Anexar resultados negativos ao dossier. Só propor o fecho com evidência real em ambos os sistemas na main e CI pós-merge.
