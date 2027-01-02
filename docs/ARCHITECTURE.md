# Arquitetura do núcleo local

O proprietário aprovou a opção B do [ADR-001](ADR-001.md) no regime F01 assistido. O núcleo Rust mínimo comunica com adaptadores externos por contratos versionados. O fork integral do DrugClaw foi rejeitado. A decisão não autoriza instalações, execução de candidatos ou redistribuição.

## Componentes disponíveis na F02

- A [CLI](CORE.md) e a biblioteca Rust validam os metadados. O [contrato v1](ADAPTERS.md) delimita um pedido e uma resposta por stream. A única operação é `fixture-echo`. O diagnóstico de um lote conserva o descritor e os tamanhos, sem conservar os conteúdos dos pares.
- O [inventário](HARDWARE.md) e a comparação em Python distinguem requisitos declarados, valores desconhecidos, medições e limites do processo. O catálogo é uma coleção de declarações. A presença de uma entrada não concede acesso.
- A [fila persistente](QUEUE.md) usa documentos TSV locais, bloqueio exclusivo e substituição do documento. A variante com áreas associa cada tentativa à respetiva área. O estado da tarefa, a observação da árvore de processos e a custódia da área são independentes.
- A [fila simples](QUEUE.md#criação-e-reabertura-da-fila-simples) distingue criação, inspeção e confirmação de uma reabertura. A revisão mantém referências aos ficheiros originais enquanto aguarda a decisão, com o bloqueio livre. O núcleo volta a conferir a origem ao adquirir o bloqueio. As três variantes de fila e o registo transitório usam a mesma rotina de substituição.
- A [recuperação das áreas com nome](QUEUE-RECOVERY.md) exige uma nova observação e a guarda original para remover saídas. O histórico permite rever alterações. [Depois da perda da guarda](QUEUE-RECOVERY.md#perda-de-todas-as-guardas-de-áreas-com-nome), uma captura anterior permite conferir a conservação das associações e os cancelamentos exatos. Não restitui a guarda. Uma falha de durabilidade posterior à substituição exige reabertura e conferência.
- A [entrega partilhada](QUEUE.md#entrega-vinculada-ao-supervisor) separa a observação do processo, a escolha de continuar ou cancelar e a leitura limitada. O supervisor externo conserva o canal de entrada. A fila associa os dois canais de saída à tentativa e verifica a decisão contra o estado do filho original.
- Na [fila de eco](QUEUE.md#eco-com-uma-única-fila), o contrato da sonda, a reserva e o resultado partilham a tentativa. As mensagens seguem o mesmo parser do percurso com áreas. Os processos ficam nos testes, fora da biblioteca. O [perfil partilhado](QUEUE.md#fila-e-supervisor-no-mesmo-volume) usa duas pastas no mesmo volume e um bloqueio separado para a extensão do supervisor.
- A [fila transitória](QUEUE.md#escritas-transitórias-após-perda-do-dono) reserva os objetos antes do início. Só o dono tem descritores. O SO liberta os objetos quando se fecha o último. Uma interrupção exige uma decisão explícita e nunca restitui uma saída perdida. O [registo de publicação](QUEUE.md#publicação-da-fila-transitória) permite detetar a substituição isolada da fila após a perda do dono. Na recuperação só vale o documento visível conferido com o registo. O [diagnóstico de alterações](F02.md#identificar-as-tarefas-de-uma-publicação-interrompida) usa a mesma validação das duas imagens e omite as chaves. A indicação de uma transição não permite reconstruir uma fila nem autorizar a sua repetição.

A [prova nativa do eco](QUEUE.md#isolamento-do-eco-fixo) está em `tests/fixtures`. Na [entrega partilhada](QUEUE.md#árvore-nativa-da-entrega), uma testemunha exterior observa o supervisor e o trabalhador confinado. A testemunha comunica a reserva física em uso e a saída da árvore pelos canais do filho original. A fila cruza essa prova com as reservas próprias, a decisão e a observação do chamador. A biblioteca não recebe comandos nem lança processos.

## Arquitetura pretendida para as fases seguintes

```mermaid
flowchart TD
  U[Investigador / operador] --> UI[Workbench local + Mol*]
  UI --> C[Núcleo Rust e fila persistente]
  C --> P[Política / aprovação / limites]
  P --> R[Gestor local de recursos e reservas]
  R --> A[Adaptadores isolados]
  A --> T[ToolUniverse / fontes científicas]
  A --> B[Biomni / modelo local]
  A --> D[DeepMol / RDKit]
  A --> S[Motores científicos candidatos]
  A --> E[Artefactos e evidências versionados]
  E --> UI
```

A aplicação visual, a política de execução, as reservas e os adaptadores científicos do diagrama continuam a ser objetivos. Os nomes de candidatos mostram fronteiras possíveis de integração. Cada componente, dataset e conjunto de pesos exige a sua própria avaliação.

- **Interface:** aplicação local com viewer Mol* em WebView ou interface web local, decisão após protótipo. Não portar o motor 3D para Slint sem necessidade.
- **Adaptadores:** processos separados, protocolos versionados (MCP/JSON conforme suporte), versões fixadas e rede desligada por defeito. Não confiar nas permissões do agente para isolamento.
- **Recursos:** inventário de dispositivos, perfis escolhidos pelo utilizador, reservas e limites por tarefa, métricas e diagnóstico. Separar backend de cálculo da interface 3D; CPU e GPU de acordo com capacidade real do motor e SO. Avaliar CUDA, ROCm/HIP e SYCL segundo o motor e o sistema disponíveis, sem escolher por fabricante. Multi-GPU local opcional com reserva por dispositivo; não confundir com computação distribuída. Validar desempenho e equivalência com cargas sintéticas sem conteúdo biológico.
- **Registo de execução:** ID de tarefa, âmbito, aprovação, versão/commit, parâmetros, inputs/outputs, hash, duração, uso de recursos, estado, erro e referência científica.
- **Estados de execução:** em fila, em curso, concluído, falhou, cancelado e interrompido. **Estados de interpretação:** não avaliado, inconclusivo, consistente/inconsistente com referência; nunca “medicamento aprovado”.
- **Modelo de ameaça inicial:** código de terceiros, conteúdo externo malicioso, fuga de dados, consumo de recursos, resultados adulterados e utilização indevida. Operações privilegiadas e funções de risco fora do âmbito inicial.

## Confinamento do leitor de medições

O [ADR-002](ADR-002.md) propõe um leitor Linux separado sem escrita. O supervisor mantém o saldo e as entradas até à validação final. A [operação](WORKSPACE.md#medição-com-leitor-separado) é optativa e recusa um volume não qualificado.

## Decisão F02.3 sobre reservas nativas

A revisão técnica não independente foi autorizada pelo proprietário para as correções de quotas e isolamento da F02.3. O merge fica com o proprietário. Mantêm-se a revisão posterior, a validação por plataforma e as restrições de execução e divulgação científica.

O núcleo mantém a proibição de código Rust inseguro. A biblioteca própria biolab-native-quota 0.1.0 (Apache-2.0) isola a interface nativa. Em Windows usa eventos nomeados globais sem herança e FileStandardInfo no identificador do ficheiro. Em Linux x86-64 reserva nomes abstratos AF_UNIX no espaço de nomes de rede com descritores CLOEXEC, sem escuta nem troca de mensagens. O último fecho liberta cada posição. Um processo externo pode ocupar nomes e causar recusa de serviço. Os nomes não concedem permissões. A indisponibilidade da primitiva recusa a reserva.

Os cinco benchmarks que gravam entradas sintéticas usam a mesma reserva que as publicações. A [pasta por caso](WORKSPACE.md#entradas-temporárias-dos-benchmarks) admite apenas os conjuntos de nomes fixados por esses produtores. A limpeza seletiva substitui a remoção recursiva. O perfil instalado ignora o diretório temporário indicado pelo ambiente para estas entradas.

A publicação Python em lote partilha com a fila a reserva ativa e, em instalação protegida, o registo persistente. O conjunto tem até quatro membros e reserva uma unidade adicional para a pasta. Esta provisão não mede todos os metadados do sistema de ficheiros. Continua a ser necessária uma quota externa sobre o volume e o isolamento dos outros escritores.

O contador local isolado permitia duplicar o orçamento. Um ficheiro de coordenação por pasta não abrange outras filas e exige reconciliar substituições e resíduos. As posições nativas dispensam um serviço, mas custam até 672 identificadores por domínio. Validar a ABI e a libertação após falha em cada plataforma. A fronteira não se estende entre espaços de nomes Linux, máquinas ou versões antigas. Antes da atualização, terminar donos antigos e reconciliar os objetos retidos. O formato persistente não muda.

O publicador Python usa o mesmo domínio de 640 posições de 64 KiB do Rust. Liga diretamente às APIs nativas para manter as CLI autónomas, sem lançar um auxiliar nem instalar um serviço. Exige ensaio de compatibilidade entre linguagens. Antes da escrita confirma a alocação no descritor com FileAllocationInfo ou fallocate com KEEP_SIZE. Mede novamente após escrita, sincronização e reabertura. Confere a identidade, o número de ligações e os bytes antes de remover o temporário. A recusa pode deixar resíduos para reconciliação. As verificações por caminho pressupõem uma pasta privada estável. O [perfil instalado](WORKSPACE.md#perfil-de-publicação-instalado) vincula a pasta de saída e o registo persistente Rust. A árvore de desenvolvimento conserva apenas as reservas ativas. Continua necessária uma fronteira física administrada que abranja todas as raízes, metadados e escritores.

A reserva cobre escritores cooperantes durante a operação. O limite de armazenamento total, incluindo históricos já publicados, metadados, perfis, picos e resíduos após falha, exige ainda uma quota física do volume e isolamento de todos os escritores. A F02.3 continua aberta.

### Decisão F02.3 sobre continuidade das reservas

Fixar apenas o caminho permitia começar com outro registo válido após reinício e publicar noutro volume. A [compilação operacional](QUEUE.md#reservas-persistentes-entre-pastas) passa a exigir também a identidade da raiz, da pasta do saldo e do próprio registo. A opção de configuração em execução permitiria redirecionar escritores. O custo da fixação é recompilar por domínio e após mudança dos objetos. A criação administrativa de saldos exige ferramenta separada da instalação operacional. Permanecem necessárias proteção de diretórios e montagens, controlo externo de acessos e quota de volume. A conferência por caminho não é atómica com a operação seguinte e não deteta reposição de bytes no mesmo objeto nem reutilização de identificadores.

Exigir um [registo fixo por domínio](QUEUE.md#reservas-persistentes-entre-pastas) nas publicações, nos marcadores das áreas, nas extensões temporárias e no produtor. Sem `debug_assertions` é obrigatório fixar o caminho comum na compilação e provisioná-lo antes das reservas. Só em desenvolvimento se admite a alternativa portátil junto do executável. Em produção o supervisor entrega bytes sob custódia e recusa a interface antiga de arranque por caminho. A enumeração isolada perde as pastas desconhecidas. Uma lista persistente de caminhos permitiria dirigir leituras para locais externos. O registo guarda apenas a versão, identidades da pasta e do ficheiro, e 640 células de 64 KiB de capacidade cada. As células ocupadas formam um prefixo. Cada transação bloqueia o ficheiro, confere o saldo, atualiza apenas as células necessárias e sincroniza antes de devolver o controlo. Cada processo mantém o total das suas próprias reservas. A espera pelo bloqueio é limitada. Leituras divergentes ou falhas de sincronização bloqueiam alterações. O registo adicional facultativo mantém a exclusão durante a sessão inteira. Sem novos serviços ou dependências.

Verificar concorrência, cópia, formato inválido, saída abrupta a meio de uma escrita e reinício noutra pasta. O teste usa uma fila sintética. A manutenção exige reconciliação externa das dívidas antigas. A reinstalação noutro diretório exige transferir o controlo de capacidade antes de mudar de domínio. Falta provar o confinamento e a quota do volume em ambos os sistemas.

### Conferência de volume na transação Rust

A [biblioteca nativa](../src/native-quota/lib.rs) consulta o objeto do registo já bloqueado. Em Linux x86-64 de 64 bits usa [fstatfs](https://man7.org/linux/man-pages/man2/statfs.2.html), os indicadores da montagem e o identificador em fdinfo. A família ext partilha um identificador, pelo que a verificação de ext4 na instalação e a proteção da montagem continuam necessárias. Em Win64 obtém o GUID pelo [identificador aberto](https://learn.microsoft.com/en-us/windows/win32/api/fileapi/nf-fileapi-getfinalpathnamebyhandlew) e consulta a capacidade real da raiz. Requer Windows com GetDiskSpaceInformationW. Os dois percursos recusam mais de 40 MiB e exigem igualdade com o valor fixado. Uma falha bloqueia a transação, incluindo devoluções incertas. Mantém-se a exigência de supervisão externa dos processos, das montagens e de todos os acessos fora da fila.

### Controlo externo de recursos

Na [política de publicação](ADR-002.md#limites-externos-de-publicação) o sistema operativo limita o grupo. Rust e Python recusam limites ausentes, excessivos ou instáveis. O núcleo mantém a proibição de Rust inseguro. A biblioteca nativa concentra as duas consultas Win64 com comprimentos conferidos. A observação do grupo não autentica o controlador.
