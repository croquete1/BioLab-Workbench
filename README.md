# BioLab Workbench

**Bancada local de investigação biomédica computacional**

[Estado do projeto](docs/STATUS.md) · [Roadmap](docs/ROADMAP.md) · [Demonstração](docs/DEMO.md) · [Arquitetura](docs/ARCHITECTURE.md) · [Apache-2.0](LICENSE)

> **Em desenvolvimento — protótipo técnico.** Já é possível experimentar o diagnóstico de hardware, os contratos de metadados e a demonstração offline. Ainda não existe uma aplicação científica instalável.

## Visão

O BioLab Workbench pretende reunir ferramentas de investigação computacional numa aplicação local para reproduzir evidência pública permitida, comparar resultados e visualizar estruturas moleculares reais em 3D. A prioridade é a qualidade dos resultados, a rastreabilidade e a utilização eficiente dos recursos de cada computador.

O projeto privilegia Windows e Linux, processamento local, componentes reutilizáveis e ausência de serviços pagos obrigatórios.

## O que já funciona

| Funcionalidade | Disponibilidade |
| --- | --- |
| Inventário de CPU, RAM, armazenamento e gráficos | Implementado; diagnóstico de leitura |
| Consulta NVIDIA e VRAM | Implementada; consulta opcional a nvidia-smi |
| Comparação de inventários guardados | Implementada; diferenças declarativas |
| Validação e comparação de manifestos | CLI Rust; contratos versionados |
| Relatório local consolidado | JSON, HTML estático e pacote ZIP com hashes |
| Demonstração offline | Painel HTML com dados fictícios e instruções |
| Conferência de integridade ZIP | CLI local; checksums, não autenticidade |
| Seleção automática de CPU/GPU e gestão de cargas | Planeada; não implementada |
| Motores científicos, modelos e visualização molecular 3D | Planeados; não integrados |
| Computação distribuída | Condicional a validação, revisão e consentimento |

As funcionalidades disponíveis são entregas de software preparatórias, não provas de eficácia científica ou de capacidade de cálculo. A [checklist do roadmap](docs/ROADMAP.md) é a fonte oficial dos critérios concluídos.

## Caderno local de trabalho

A página [workbench/notebook.html](workbench/notebook.html), aberta diretamente num navegador a partir do checkout local, permite criar e editar planos de trabalho de software, pesquisar, alterar estados em lote, desfazer/refazer alterações e importar/exportar JSON. Sem rede, instalação ou execução científica. Consultar [instruções e limitações](docs/WORKSPACE.md). O comando local `python -m scripts.workspace_dossier` reúne o caderno exportado e relatórios A2/diagnósticos guardados num HTML autónomo e imprimível. O comando `python -m scripts.workspace_notebook` valida e funde cadernos locais em lote. O comando `python -m scripts.workspace_package build --output caderno-portatil.zip` gera um pacote portátil com exemplos fictícios, licença e hashes; não é um instalador.

## Começar a experimentar

### 1. Obter o código

Requisitos para os exemplos: Git e Python 3.13 (série obrigatória do CI); 3.14 e 3.15 são testados por um job informativo e foram verificados localmente em Windows (ver STATUS.md). Preparação completa, problemas conhecidos e desinstalação em [INSTALL.md](docs/INSTALL.md). Para compilar o núcleo Rust, consultar as toolchains em [CORE.md](docs/CORE.md). Não são necessários motores científicos, modelos, datasets, contas externas ou pacotes Python adicionais.

Abrir um terminal numa pasta de trabalho escolhida pelo utilizador:

```sh
git clone https://github.com/croquete1/BioLab-Workbench.git
cd BioLab-Workbench
python --version
```

Se já existir um checkout, entrar nessa pasta em vez de clonar novamente.

### 2. Experimentar a demonstração offline

Windows (PowerShell/cmd.exe) ou Linux:

```sh
python -m scripts.demo_package --output biolab-demo.zip
```

Usar um destino novo numa pasta local com suporte a hard links. Para gerar apenas o HTML, usar `python -m scripts.demo_panel --output painel.html`. Os produtores recusam destinos existentes; stdout continua disponível sem a opção, mas a redireção da shell pode truncar ficheiros.

Confirmar código de saída 0 após a geração. Antes de extrair, verificar a coerência interna do pacote próprio:

```sh
python scripts/package_verify.py demo biolab-demo.zip
```

Confirmar também o código 0 do verificador. Os checksums não comprovam autenticidade ou segurança de conteúdo. Extrair apenas pacotes de origem conhecida e autorizada para uma pasta local e abrir `painel.html` no navegador. O computador de destino não precisa de Python nem de um servidor.

O pacote inclui o painel fictício, instruções, licença e hashes SHA-256. Não é uma release, uma simulação científica ou uma interface 3D. Ver [demonstração e verificação do pacote](docs/DEMO.md).

### 3. Identificar os recursos do computador

Na raiz do repositório, em PowerShell ou Linux:

```sh
python scripts/hardware_inventory.py | python scripts/hardware_summary.py
```

Para observar também os limites do grupo do processo, usar [`--process-limits`](docs/METADATA.md#limites-visíveis-do-processo). Um processo pode ver vários processadores lógicos e ter uma quota equivalente a uma fração de CPU.

```sh
python -B -m scripts.hardware_inventory --process-limits | python -B -m scripts.hardware_summary --process-limits
```

Para guardar e comparar [os limites do processo no relatório A2](docs/METADATA.md#limites-do-processo-no-relatório-a2), usar `--inventory-kind process` para a observação completa ou `--inventory-kind process-summary` para o resumo JSON. Ambos exigem `--structured-inventory`. O relatório distingue os tetos do grupo da memória disponível e da contagem de processadores visíveis.

Para consultar [um descritor ou um catálogo com a mesma observação](docs/CORE.md#matriz-com-limites-do-processo), indicar o tipo de inventário em `adapter_resources` ou `adapter_catalog`. Cada linha compara um pedido com os tetos do grupo. As leituras opcionais de VRAM total e livre aparecem em separado.

Para comparar todos os descritores com duas leituras guardadas, executar este exemplo sintético na raiz do projeto. Abrir o novo ficheiro HTML localmente e expandir os detalhes de cada descritor para consultar os tetos do grupo e as distribuições de VRAM.

```sh
python -B -m scripts.catalog_changes --catalog tests/fixtures/adapter-catalog-v1.json --previous tests/fixtures/catalog-observation-1.json --previous-kind process --current tests/fixtures/catalog-observation-2.json --current-kind process --format html --synthetic --output comparacao-local.html
```

Para [guardar e conferir a comparação](docs/METADATA.md#comparação-portátil-do-catálogo), mudar para `--format zip --synthetic --output comparacao-local.zip` e executar `python -B -m scripts.catalog_verify comparacao-local.zip`. O verificador recalcula o HTML e o JSON sem extrair o ZIP. A consistência interna não comprova a origem das leituras.

Para dados próprios, retirar `--synthetic` e indicar os dois ficheiros. Cada tipo pode ser `inventory`, `summary`, `process` ou `process-summary`. As opções `--previous-nvidia`, `--current-nvidia`, `--previous-telemetry` e `--current-telemetry` recebem leituras opcionais separadas. Para integração, usar `--format json` sem `--synthetic`. Sem `--output` a resposta vai para a saída padrão. O programa recusa substituir ficheiros.

A margem é a diferença entre o valor observado e o pedido. A primeira linha do catálogo de exemplo pede 2 GiB de RAM e a leitura passa de 3 para 1 GiB disponíveis. A margem desce 2 GiB. Os tetos do processo são apresentados separadamente. A ordem das leituras é declarada e não há seleção, reserva ou execução.

Consulta adicional para dispositivos NVIDIA, quando disponível:

```sh
python scripts/nvidia_inventory.py
```

O inventário consulta novamente o sistema em cada execução. A capacidade instalada ou disponível pode mudar sem alterações ao software. Os dados reportados não comprovam compatibilidade de um motor, débito de cálculo, reservas ou quotas. Guardar os relatórios localmente e não publicar identificadores da máquina.

Para ler um inventário v6 previamente guardado, sem pipe:

```sh
python scripts/hardware_summary.py --input "atual.json"
```

No Windows, o inventário v6 não obtém a VRAM; a consulta NVIDIA guardada pode ser acrescentada ao resumo textual, numa secção separada, sem endereços PCI nem versão do driver:

```sh
python scripts/nvidia_inventory.py > nvidia.json
python scripts/hardware_summary.py --input "atual.json" --nvidia nvidia.json
```

Para obter um resumo JSON estruturado, sem nomes de dispositivos ou endereços PCI:

```sh
python scripts/hardware_summary.py --input "atual.json" --format json
```

Os valores de recursos continuam a ser observações declaradas; não constituem prova de identidade, capacidade de cálculo ou anonimização completa.

Para comparar dois inventários v6 previamente guardados e ler as diferenças no terminal:

```sh
python scripts/hardware_compare.py --previous anterior.json --current atual.json --format text
```

A opção `--format html` também permite produzir uma comparação visual offline dos dois inventários, com os mesmos estados e unidades, para abrir no navegador. Se tiver guardado os dois resumos JSON v1 em vez dos inventários v6, usar `--input-kind summary`:

```sh
python scripts/hardware_compare.py --input-kind summary --previous resumo-anterior.json --current resumo-atual.json --format text
```

A comparação não exige conservar os inventários brutos neste modo. Não elimina ficheiros nem garante anonimização.

Consultar [diagnóstico, limites e instruções para guardar e comparar inventários](docs/HARDWARE.md).

### 4. Validar o núcleo de metadados

Com a toolchain Rust indicada no projeto já instalada:

```sh
cargo build --locked --offline
cargo run --locked --offline -- check-reference 1 fixture-1 abcdef0123456789abcdef0123456789abcdef0123456789abcdef0123456789
```

Este exemplo valida apenas o formato de um identificador e digest fictícios; não verifica o conteúdo associado. O núcleo também aceita manifestos TSV, compara referências e produz descrições JSON.

Para combinar uma descrição `describe-pair` guardada com um inventário guardado, sem pipe:

```sh
python scripts/metadata_report.py --input "descricoes-a2.json" --inventory "atual.json"
```

Para reutilizar um resumo JSON v1 guardado, acrescentar `--inventory-kind summary` e fornecer esse resumo em `--inventory`, mantendo o mesmo relatório sem depender do inventário bruto.

Consultar [relatório de metadados](docs/METADATA.md). Estão disponíveis exportações JSON, HTML e ZIP, com instruções próprias para a redireção de ficheiros em Windows e Linux. Para um ZIP de metadados próprio, usar `python scripts/package_verify.py metadata relatorio.zip`, substituindo o nome pelo ficheiro guardado.

Para identificar o que mudou entre duas exportações, a [comparação de recursos A2](docs/METADATA.md#variações-de-requisitos-e-de-recursos-observados) separa a variação dos requisitos da variação observada, incluindo medições em falta.

### 5. Conferir a reabertura de uma fila

Na raiz do projeto, gerar uma [previsão de reabertura](docs/CORE.md#conferência-de-reabertura) e confrontá-la com uma segunda leitura. Os exemplos usam apenas descrições sintéticas.

```sh
python -B -m scripts.queue_recovery --before tests/fixtures/queue-before-v1.json --format html --synthetic --output previsao.html
python -B -m scripts.queue_recovery --before tests/fixtures/queue-before-v1.json --after tests/fixtures/queue-reopened-v1.json --format html --synthetic --output leitura.html
python -B -m scripts.queue_recovery --before tests/fixtures/queue-before-v1.json --after tests/fixtures/queue-reopened-v1.json --format html --synthetic --verify leitura.html
```

O [núcleo Rust](docs/CORE.md#conferência-de-reabertura) também aceita dois TSV em stdin sem expor chaves na resposta. Uma divergência devolve código 3. O diagnóstico não abre a fila para operação nem retoma tarefas. Para consultar uma exportação de metadados já guardada, `python -B -m scripts.a2_view zip relatorio.zip --output vista.html` cria uma [vista de leitura A2](docs/METADATA.md#vista-de-leitura-a2) no novo destino.

### Recuperar a fila e localizar as áreas de cada tentativa

Experimente a [recuperação com áreas registadas](docs/QUEUE-RECOVERY.md). Na raiz do projeto, escolha um nome de saída novo e use uma consola que preserve os bytes de stdout.

```sh
cargo run --quiet --locked --offline --example recovery_review > recuperacao.html
```

Abra `recuperacao.html` localmente. A demonstração mostra um cancelamento, uma libertação sem recibo e uma pasta sem associação. Usa apenas uma árvore temporária sintética. Para uma fila existente com o novo formato, `review-recovery 1 RAIZ --pair` verifica duas fotografias antes de gerar o relatório. O diagnóstico nunca retoma tarefas nem apaga áreas.

Para experimentar no terminal o [registo de interrupções e o cancelamento por tentativa](docs/QUEUE-RECOVERY.md#decisões-no-terminal), use o exercício abaixo. Pode desistir com `q` em cada etapa. O exemplo confere os estados finais e a preservação da saída sintética antes de limpar a sua própria pasta.

```sh
cargo run --quiet --locked --offline --example recovery_review -- --practice
```

Numa fila existente, `preview-recovery` produz a pré-visualização HTML. O comando separado `record-recovery` exige a revisão atual no terminal e pode gravar estados. `check-tracked-cancellation` confere duas fotografias sem abrir a fila.

## Arquitetura e recursos

| Camada | Tecnologia / direção |
| --- | --- |
| Núcleo local | Rust; CLI e contratos de dados existentes |
| Diagnóstico e validação | Python, biblioteca padrão |
| Apresentação | HTML autónomo existente; interface científica futura |
| Persistência e fila | SQLite candidata; por aprovar |
| Integrações científicas | Adaptadores isolados; candidatos em avaliação |
| Visualização 3D | Mol* candidato; por integrar |

A arquitetura proposta separa interface, política de autorização, execução, recursos e evidência. Consultar [ARCHITECTURE.md](docs/ARCHITECTURE.md) para a proposta completa; as tecnologias candidatas não são dependências já integradas.

### Adaptação a cada máquina

O objetivo da futura gestão de recursos é escolher a melhor configuração **validada para cada tarefa**, em qualquer computador suportado:

- CPU, NVIDIA/CUDA, AMD/ROCm-HIP e Intel/SYCL conforme suporte comprovado do motor e sistema operativo.
- Reavaliação de RAM, VRAM, disponibilidade de dispositivos e alterações de hardware.
- Perfis económico, equilibrado, desempenho máximo (opt-in), personalizado e pausa.
- Desempenho útil, eficiência energética e responsividade, sem reduzir precisão ou exceder limites.

O inventário dinâmico já existe. Seleção de backend, gestão de cargas, proteção térmica e utilização de múltiplas GPUs ainda dependem das provas e aprovações aplicáveis. Nenhum modelo de computador é um requisito fixo.

## Roadmap e validação

O desenvolvimento é organizado em 14 fases e 47 critérios. A fundação F00 está concluída; F01–F13 permanecem abertas. A F13 (BioLab Compute Hub) prevê uma instalação única e interface própria para redes externas aprovadas, com componentes oficiais geridos pelo BioLab, quando licenciados e autorizados. Folding@home e BOINC são candidatos; Rosetta@home e World Community Grid dependem de validação individual. Nenhuma integração ou execução externa está disponível. A revisão qualificada dos candidatos, direitos de utilização e decisão arquitetural é o bloqueio principal da integração científica.

| Área | Documentação |
| --- | --- |
| Progresso e evidências | [STATUS.md](docs/STATUS.md) |
| Critérios e dependências | [ROADMAP.md](docs/ROADMAP.md) |
| Ferramentas candidatas | [UPSTREAMS.md](docs/UPSTREAMS.md) |
| Protocolo de validação | [VALIDATION.md](docs/VALIDATION.md) |
| Contrato do núcleo Rust | [CORE.md](docs/CORE.md) |
| Regras de desenvolvimento | [AGENTS.md](AGENTS.md) e [ENGINEERING.md](docs/ENGINEERING.md) |
| Uso permitido, limitações e licenças | [USO.md](docs/USO.md) |
| Instalação e desinstalação | [INSTALL.md](docs/INSTALL.md) |

Para validar o software num checkout Git com histórico completo:

```sh
git fetch origin main
python scripts/check_roadmap.py
python scripts/check_upstreams.py
python -m unittest discover -s tests -v
cargo fmt --all -- --check
cargo clippy --locked --offline --all-targets -- -D warnings
cargo test --locked --offline
```

O CI existente valida documentação e Rust em Windows e Ubuntu, incluindo a matriz de compatibilidade Rust e as provas de integração descritas nos documentos técnicos. A aprovação do CI não substitui revisão científica. Consultar [execuções do CI](https://github.com/croquete1/BioLab-Workbench/actions).

## Utilização responsável

A plataforma destina-se exclusivamente a investigação computacional benigna e autorizada. Não é um dispositivo médico, sistema de diagnóstico, ferramenta de decisão terapêutica ou método de aprovação de medicamentos.

Não são permitidos dados clínicos pessoais, execução arbitrária de código, resultados fabricados ou utilização científica sem aprovação aplicável. As demonstrações estão identificadas como fictícias. As licenças de código, dados e pesos de terceiros são avaliadas separadamente. Ver [uso permitido, limitações e licenças](docs/USO.md), incluindo como interpretar os indicadores das saídas.

## Contribuir

Ler [CONTRIBUTING.md](CONTRIBUTING.md) e [AGENTS.md](AGENTS.md) antes de propor alterações. Cada contribuição deve respeitar as reservas de trabalho, os testes Windows/Linux, a revisão aplicável e os critérios de aceitação.

Para reporte responsável de vulnerabilidades, consultar [SECURITY.md](SECURITY.md); o documento não comprova a existência de um canal privado configurado.

## Créditos de projetos avaliados

Agradecemos à equipa e aos contribuidores do [OpenMM](https://github.com/openmm/openmm) pelo motor de simulação e pelas adaptações C++ de Cholesky e Eigenvalue avaliadas no BioLab. A implementação original do [JAMA](https://math.nist.gov/javanumerics/jama/) é um trabalho conjunto da The MathWorks e do National Institute of Standards and Technology (NIST).

OpenMM e JAMA estão [excluídos da distribuição BioLab](docs/F01-REVIEW.md#separar-a-distribuição-biolab-da-avaliação-privada-de-openmm).

## Licença

Código original sob [Apache-2.0](LICENSE). Os direitos de utilização e redistribuição de componentes externos não decorrem da licença deste repositório.
