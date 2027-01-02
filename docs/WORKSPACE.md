# Caderno local de trabalho — F06.3 (preparação)

Abrir [notebook.html](../workbench/notebook.html) diretamente a partir de um checkout local, em Chrome, Chromium ou Edge. Não abrir a vista de código do GitHub. Não é necessário Python, Rust, servidor ou instalação de dependências para utilizar a página.

1. Criar um registo de planeamento de software próprio: título, objetivo/critério de aceitação, notas opcionais e estado.
2. Guardar o registo em memória. Pesquisar ou filtrar o caderno; editar ou remover cada entrada.
3. Exportar JSON e confirmar que o navegador guardou o ficheiro. A exportação não confirma gravação em disco. Uma edição ainda por guardar deve ser guardada ou cancelada antes de exportar.
4. Escolher se pretende substituir o caderno ou acrescentar registos. Só depois abrir o ficheiro JSON previamente exportado. A seleção inicia a leitura. Ao acrescentar, os registos importados recebem identificadores novos, sem substituir entradas existentes; se exceder os limites, todo o lote é recusado. Não é uma fusão semântica nem deduplicação de títulos. Ambos os modos exigem confirmação quando alteram um caderno em uso.
5. Utilizar Desfazer/Refazer para recuperar até 20 alterações do caderno, incluindo importações e remoções. O histórico fica apenas em memória, não acompanha o JSON; uma nova alteração elimina a sequência de refazer. Uma edição por guardar impede a recuperação; operações de escrita são bloqueadas enquanto um ficheiro está a ser importado.
6. Para alterar estados em lote, pesquisar/filtrar os registos pretendidos, escolher o novo estado e confirmar a quantidade. Apenas registos visíveis com estado diferente são alterados; os restantes são preservados. Uma edição por guardar impede a alteração em lote. O resumo mostra sempre a distribuição do caderno completo, independentemente do filtro.

O contrato v1 aceita até 100 registos, identificadores inteiros únicos positivos e campos fechados. A dimensão máxima UTF-8 é 128 KiB tanto na leitura como na exportação. O conteúdo é apresentado como texto, nunca interpretado como HTML ou como instruções; referências nas notas são texto. O navegador e o consumidor Python recusam chaves repetidas (mesmo com escapes equivalentes), números não inteiros, substitutos Unicode isolados e campos fora do contrato. Títulos são de uma linha; objetivos e notas aceitam LF, não CR, para evitar perdas na edição. Cadernos antigos importados com campos não representáveis podem necessitar de correção explícita antes da reimportação. Espaços nos campos válidos são preservados na edição. Não é um verificador de evidência ou autenticidade. Não usa armazenamento do navegador, não abre ligações externas, não inicia tarefas e não lê automaticamente ficheiros. CSP impede ligações da página à rede, sem constituir sandbox do navegador.

Os registos são voláteis. O aviso ao abandonar a página é de melhor esforço e pode não ser mostrado pelo navegador. Exportar manualmente antes de fechar. Os ficheiros não são assinados nem cifrados; utilizar exclusivamente notas sintéticas ou de software próprio, sem dados pessoais, clínicos ou sensíveis. Os estados são de planeamento, não estados reais de execução ou aprovação.

As mensagens aparecem junto à ação. Ao iniciar uma nova edição, a confirmação anterior deixa de estar visível. Quando a pesquisa ou o filtro não devolvem registos, os controlos de lote ficam ocultos até haver resultados. Ver [regras visuais e de acessibilidade](DESIGN.md).

## Provas

`python -m unittest discover -s tests -p test_workspace_notebook.py -v`

O teste estrutural verifica associações dos campos, identificadores e ausência de recursos externos. O teste em Chromium abre a página original e usa o cliente DevTools local já existente para aguardar a Promise de conclusão, com prazo absoluto. Simula a escolha explícita de ficheiros com File/DataTransfer e interceta a exportação antes do diálogo do navegador. Uma prova separada utiliza o input nativo com um ficheiro regular descartável escolhido via DevTools. Exercita criação, edição, filtros, pesquisa, texto não interpretado, exportação, importação, rejeição de documentos inválidos, duplicados e excesso, cancelamento e remoção, importação cumulativa com IDs novos, limite atómico e alterações de estado filtradas, incluindo proteção da edição em curso. Confere também UTF-8 inválido, campos desconhecidos, preservação da edição ao acrescentar e ausência de transbordo horizontal a 360 px. O tempo virtual de --dump-dom foi removido desta prova por não garantir a conclusão de I/O assíncrono; não se altera a cobertura exigida pelo CI existente. A prova adicional de exportação configura um diretório descartável pelo DevTools, verifica o JSON realmente gravado e reabre-o através do input nativo. As provas de histórico exercitam recuperação, limite de 20 alterações, proteção de edição e invalidação do refazer. A configuração de download no teste não garante o comportamento de todos os browsers ou configurações do utilizador. Não comprova leitor de ecrã, revisão visual Windows ou execução científica. Reutiliza a descoberta e o browser existentes; nenhuma alteração aos workflows.

F06.3 continua aberta. Trata-se de uma ferramenta de trabalho manual e autónoma, não de uma interface científica integrada.

## Dossier integrado de planeamento e diagnóstico

Com um caderno exportado e relatórios próprios já guardados, executar a partir do checkout:

```sh
python -m scripts.workspace_dossier --notebook caderno.json --metadata-zip relatorio-a2.zip --audit diagnostico.json --output dossier.html
```

É possível substituir --metadata-zip por --metadata-json, ou omitir uma das duas fontes (A2 ou diagnóstico), mantendo pelo menos uma. Confirmar código 0 antes de abrir dossier.html no navegador ou imprimir. Código 2: documento inválido; 1: falha de transporte/publicação. A opção --output exige destino novo, sem substituir ficheiros existentes. Não há recolha nova ou execução de tarefas.

O dossier reúne planeamento manual, contagens de referências e alterações A2, inventário estruturado quando disponível, agregado de fila e posições/estados de diagnóstico. Não publica identificadores de manifestos, caminhos de origem nem texto livre de inventário A2 sem estrutura. As notas e títulos do caderno são incluídos literalmente, escapados para HTML; não introduzir informação privada. Não relaciona identidades dos documentos nem comprova que correspondem à mesma sessão. Um diagnóstico coerente que declare falhas conserva essas falhas visíveis; código 0 significa produção do dossier, não sucesso do lote original.

Leitura estrita do caderno v1: até 128 KiB, 100 registos, campos fechados, IDs únicos, limites em unidades UTF-16 como no navegador; recusa chaves JSON repetidas, constantes não JSON, representação não inteira de números e substitutos Unicode isolados, com as mesmas regras de texto do importador. A2 e diagnóstico usam os validadores existentes e limites próprios. Ficheiros regulares escolhidos pelo operador, estáveis e locais. Sem rede, scripts, recursos externos ou caminhos seguidos a partir do conteúdo. Testes: `python -m unittest discover -s tests -p test_workspace_dossier.py -v`. F06.3 permanece aberta.

## Validação e fusão em lote

```sh
python -m scripts.workspace_notebook validate --input caderno.json --output validado.json
python -m scripts.workspace_notebook merge --input um.json --input dois.json --input tres.json --output conjunto.json
```

O primeiro comando devolve JSON v1 na ordem de campos do exportador browser. O segundo aceita 2–32 entradas explícitas, conserva IDs e ordem do primeiro caderno e atribui os menores IDs livres aos seguintes. Limites globais: 100 registos e 128 KiB. Não deduplica títulos nem associa identidades persistentes. Se qualquer entrada falhar, não é emitido JSON parcial. Código 0: saída completa; 2: inválido/limite; 1: transporte. Nunca redirecionar a saída para um ficheiro de entrada; usar destino novo, confirmar o código e só depois abrir no navegador. Nenhuma escrita nos originais é realizada pelo comando. Provas: `python -m unittest discover -s tests -p test_workspace_notebook_batch.py -v`.

## Pacote portátil do caderno

```sh
python -m scripts.workspace_package build --output caderno-portatil.zip
python -m scripts.workspace_package verify --input caderno-portatil.zip
```

Após código 0 na verificação de correspondência com um checkout de confiança, extrair para uma pasta nova. Abrir notebook.html e importar caderno-exemplo.json. O dossier-exemplo.html é claramente identificado como fictício. O navegador não necessita de Python ou Rust após a extração. O pacote é reprodutível, tem seis membros fixos, CRC e SHA-256; não inclui registos reais do operador, motores ou instalador. O comando `python -m scripts.package_verify workspace caderno-portatil.zip` verifica apenas integridade estrutural e checksums. A verificação workspace_package compara ainda os cinco membros de conteúdo com o checkout local; nenhuma autentica a origem do checkout ou substitui confiança no distribuidor. Não extrair pacotes não verificados. Testes candidatos: `python -m unittest discover -s tests -p test_workspace_package.py -v`.

## Publicação exclusiva de resultados

Os três comandos aceitam --output NOVO_FICHEIRO para publicar o resultado completo, sem sobrescrever dados existentes. A validação precede a criação de um temporário exclusivo na mesma pasta; escrita integral e fsync precedem a publicação por hard link exclusivo. Se outro produtor criar o destino entretanto, a publicação falha e preserva-o. Exige sistema de ficheiros local com hard links (por exemplo NTFS/ext4) e pasta estável, de confiança; não há fallback destrutivo. Não garante persistência da entrada de diretório após corte de energia. Uma interrupção abrupta ou falha de limpeza pode deixar um temporário .biolab-output-*.tmp; se o destino já foi publicado, permanece completo mesmo com código 1. Confirmar o destino antes de repetir. Sem --output mantém-se stdout; uma redireção de shell pode truncar o destino antes de o programa arrancar, pelo que se recomenda --output.

O publicador comum aceita até 32 MiB por ficheiro em Windows e Linux x86-64. Exige pasta privada estável sem redirecionamentos, até 10 000 entradas durante a operação, pré-alocação verificável e capacidade para a saída e os temporários presentes. Antes de atualizar, parar produtores antigos e reconciliar os resíduos. Se a reserva falhar, verificar a capacidade e o suporte do volume antes de repetir numa pasta compatível. O formato mantém-se. A reserva ativa termina após a tentativa de limpeza. Na instalação protegida permanece também o débito do ficheiro.

Para publicar fontes ou recolher provas, a pasta nova é filha direta do diretório autorizado. Reservar uma unidade de 64 KiB para a pasta e pelo menos uma por membro, arredondando cada tamanho por excesso. O perfil protegido debita o conjunto de uma vez antes da criação. Uma entrada alheia, uma substituição ou uma ligação adicional interrompe a operação. O coletor conserva canais completos para diagnóstico. A publicação de fontes tenta retirar apenas os membros próprios confirmados em caso de falha.

### Entradas temporárias dos benchmarks

As medições de exportação A2, pares de intercâmbio, comparação de filas, alinhamento com leitura de ficheiros e comparação de evidências usam uma pasta exclusiva por caso. Em instalação protegida a pasta fica na raiz vinculada. Só o perfil de desenvolvimento usa a localização temporária do sistema. Não há mudança dos argumentos nem dos formatos.

Antes de atualizar, verificar o suporte de pré-alocação e ligações físicas. Dimensionar o saldo para a soma dos casos e para os restantes produtores. Em Windows, num ensaio sintético com uma amostra por caso, a matriz v1 consumiu 179 unidades de 64 KiB e a v2 mais 290 das 640 disponíveis. São observações desta matriz. Cada medição reserva os tamanhos reais. Falta de saldo interrompe a execução. Não criar outro registo para repetir.

A preparação, as verificações de identidade e a limpeza ficam fora dos intervalos cronometrados. Os bytes originais mantêm-se em memória para comparação até à limpeza. A medição de memória da operação não inclui essa preparação. Uma saída abrupta pode deixar a pasta e os ficheiros. Preservar entradas desconhecidas para reconciliação. Mesmo a remoção confirmada dos nomes não restitui o saldo, pois não prova a libertação física de todos os blocos.

### Medição com leitor separado

O percurso adicional requer Linux x86-64, Python isolado, Landlock ABI 3 ou posterior, seccomp e o [perfil protegido](#perfil-de-publicação-instalado). Usar uma instalação de confiança com o código separado do volume de dados. A raiz da montagem ext4 privada contém o saldo e uma subpasta direta para as entradas. O sistema de ficheiros tem de ter até 40 MiB no total e as opções `rw,nosuid,nodev,noexec`. As pastas e o saldo pertencem ao utilizador sem privilégios e não concedem acesso ao grupo ou a outros. Montagem e administração são pré-condições externas. Não formatar, redimensionar ou repor um volume existente para executar o teste.

Com a revisão declarada de 40 dígitos hexadecimais minúsculos em `REVISAO`, executar `python3 -I -S -B -X utf8 -W error scripts/confined_benchmark.py "$REVISAO"`. O resultado é o relatório v2 com uma amostra por caso. A execução inclui a conferência das comparações de evidências. O ensaio sintético consumiu 306 unidades de 64 KiB. Uma tentativa parcial pode consumir saldo sem publicar resultados. Conferir os resíduos e reconciliar a dívida antes de repetir. A CLI Linux recusa ficheiros regulares herdados, mesmo nos canais padrão. Um canal inválido devolve 1 sem escrever diagnóstico. Usar terminal ou um pipe para um consumidor autorizado e limitado. A abertura de uma redireção pelo próprio shell pode truncar um destino antes de o programa arrancar. O supervisor é um processo dedicado, pois a política do kernel continua até à saída.

Os comandos anteriores mantêm os seus contratos. Não os usar como alternativa a uma recusa deste perfil. Windows, outras arquiteturas e instalações de desenvolvimento não podem produzir esta prova. Consultar os [limites do leitor](ADR-002.md).

### Perfil de publicação instalado

O ficheiro obrigatório [output_profile.json](../scripts/output_profile.json) da árvore de fontes declara `development-v1`. Serve para desenvolvimento com as reservas ativas e não permite qualificar o produto. A instalação protegida exige um perfil local preparado pelo administrador, guardado com o código imutável. Não distribuir o perfil local, que contém caminhos e identidades do sistema.

1. Parar os produtores antigos. Reconciliar a ocupação anterior, incluindo as saídas Python. Colocar a pasta de relatórios sob a raiz de escrita aprovada. Usar o [registo da instalação Rust](QUEUE.md#reservas-persistentes-entre-pastas) já provisionado e o mesmo caminho absoluto fixado na compilação. Nunca iniciar outro saldo ao atualizar.
2. Preparar uma pasta privada de relatórios diretamente na pasta do registo, separada do código. Usar uma montagem ext4 privada em Linux x86-64 ou uma pasta diretamente na raiz de uma unidade local fixa NTFS em Win64. Exigir capacidade total até 40 MiB. Numa área de preparação isolada executar `python -B -m scripts.output_ledger REGISTO_ABSOLUTO PASTA_ABSOLUTA`. Verificar o código zero e recolher integralmente a saída ASCII. Instalar esses bytes como `scripts/output_profile.json` na cópia protegida antes de iniciar os produtores. Não redirecionar diretamente sobre ficheiros existentes. Proteger código, perfil, antecessores e registo contra substituição e alterações externas.
3. Verificar a recusa de destinos exteriores e confirmar o débito numa instalação de ensaio. A publicação só aceita filhos diretos da pasta fixada. Nomes de controlo e temporários ficam reservados. Um perfil ausente, inválido ou alterado durante o processo bloqueia a publicação. O programa não escolhe o saldo através do ambiente.

O débito antecede a criação. Erros de sincronização, contenção, perda do processo ou recusa tardia exigem conferir o destino, resíduos e saldo antes de repetir. Não há estorno automático. O processo Python confere o total dos seus débitos em cada publicação. Se o registo ficar abaixo desse mínimo ou uma escrita do débito ficar incerta, bloqueia novas publicações até encerrar. Reconciliar antes de reiniciar. Este mínimo local não deteta todas as reposições de bytes entre processos. O perfil não limita redireções do shell, outros programas, metadados ou cópias de desenvolvimento. A instalação real exige restrições externas de execução, escrita e quota do volume.

### Migração para o perfil físico

A CLI de preparação emite apenas `quota-v3`. A versão v2 não fixa o mínimo e é recusada. Parar todas as cópias, reconciliar o saldo com as provas independentes e gerar novamente o perfil protegido e os valores Rust sem alterar o registo. Preservar o registo, o saldo e todas as identidades existentes. Recusar a migração se for necessário deslocar objetos sem reconciliação. Manter parados os produtores até haver volume e confinamento adequados. A leitura de `quota-v1` permanece para compatibilidade dos ensaios e instalações anteriores, sem qualificação física. Não instalar esse perfil como alternativa após uma recusa. O código de produção exige o perfil protegido fora do controlo do produtor.

A identidade v3 inclui o volume, a capacidade e o mínimo reconciliado de unidades consumidas. Em Linux inclui também a montagem, que pode mudar após reinício. Reconciliar a ocupação e verificar a proveniência do suporte antes de preparar novamente o perfil. Nunca repor o saldo. Uma alteração de volume ou a ausência de limites impede o débito ou a confirmação. Um débito já efetuado permanece contabilizado. Ver [limites do processo](ADR-002.md).

## Conferência integrada

O auditor comum aceita `workspace-notebook`, `workspace-zip` e `workspace-fixture`, individualmente ou misturados com os restantes tipos. O diagnóstico v7 conserva a distinção entre formato, integridade e correspondência local. Pode ser usado em `workspace_dossier --audit` sem reabrir os originais. Consultar [utilização do auditor](USO.md). Não interpreta nem publica o texto do caderno nesta conferência.

### Instalações com perfil físico

Parar os produtores antes da atualização. Configurar os [limites externos](ADR-002.md#limites-externos-de-publicação) no ambiente protegido antes do arranque. Verificar os limites e a identidade do volume antes de retomar. Se o ambiente não os suporta, manter bloqueada a instalação sem substituir o perfil ou reiniciar o saldo.

### Conferência de arranque

Na instalação protegida executar `python -I -S -B -X utf8 -W error scripts/quota_startup.py`. A saída zero confirma grupo, perfil físico, leitura bloqueada do registo e saldo ainda disponível nesse instante. A opção isolada `--check-limits` só verifica o grupo. Nunca aceitar essa opção para validar o registo. Uma recusa exige conservar o domínio e reconciliar a causa. Não usar nenhum dos resultados para autorizar outro processo. Ver [âmbito do verificador](ADR-002.md#arranque-do-verificador).

### Demonstração com débito persistente

Usar o mesmo comando com uma opção de cada vez. A opção `--check-workspace-plan` reconstrói o exemplo sintético e verifica o ZIP em memória sob os limites do filho. Não prova disponibilidade de disco. Reservar o nome `workspace-demo` na raiz protegida antes de migrar. Se já existir, preservar o conteúdo e reconciliar a instalação antes de prosseguir. A conferência normal valida esse lote quando presente.

Apenas numa instalação física autorizada, com acessos externos controlados, `--publish-workspace` cria a pasta exclusiva e publica o caderno JSON, o dossier HTML, o diagnóstico JSON e o ZIP portátil. O débito atual é de cinco unidades de 64 KiB, incluindo a pasta. A ocupação real é medida separadamente por ficheiro. Não há substituição nem devolução automática de dívida. Uma recusa tardia pode deixar resultados publicados. Não repetir a operação sem reconciliação.

Após reinício usar `--audit-workspace` com a mesma versão protegida. Exige o lote completo mesmo com o saldo esgotado. A ausência da pasta é erro nesta opção. O saldo agregado não identifica a transação nem garante a deteção de todos os recuos. Conservar a referência independente e auditar antes de mudar de versão, pois os bytes do exemplo podem mudar. As CLI diretas mantêm os seus próprios requisitos e não herdam esta proteção.

### Relatórios sintéticos da fila

Na instalação protegida reservar `queue-reports` na raiz de saída. Preservar qualquer pasta preexistente e reconciliar antes da migração. O responsável pela instalação prepara as cópias sintéticas autorizadas de `queue-before-v1.json` e `queue-reopened-v1.json` junto de `output_profile.json`, fora da raiz gravável e sem ligações. Manter as entradas e a versão imutáveis para auditoria. O processo não abre a fila ativa.

Executar `python -I -S -B -X utf8 -W error scripts/quota_startup.py --check-queue-plan` para validar a reabertura em memória. Uma divergência bloqueia o lote antes do débito. Apenas com o domínio físico autorizado, substituir a opção por `--publish-queue` para publicar o resumo atual, a comparação e o diagnóstico em JSON e HTML. A pasta e os quatro ficheiros consomem pelo menos cinco unidades. Depois do reinício usar `--audit-queue` e confrontar o resultado com a prova externa. A auditoria exige essa pasta e verifica também os restantes lotes presentes. Uma falha tardia mantém a dívida. Não repetir nem eliminar resultados sem reconciliação.

### Relatórios de hardware e catálogo

Reservar `hardware-reports` na raiz de saída sem substituir conteúdo anterior. O responsável pela instalação coloca cópias sintéticas autorizadas de `catalog-observation-1.json`, `catalog-observation-2.json` e `adapter-catalog-v1.json` junto de `output_profile.json`. Manter as entradas protegidas contra escrita e sem ligações. A ordem é anterior e atual. O filho não consulta a máquina nem inicia adaptadores.

Executar `python -I -S -B -X utf8 -W error scripts/quota_startup.py --check-hardware-plan`. O plano valida as duas observações e reconstrói o ZIP em memória. Só numa instalação física autorizada substituir a opção por `--publish-hardware`. O lote contém o resumo atual com limites do processo, a comparação dos resumos de hardware, a matriz atual do catálogo e o ZIP sintético das alterações. A comparação simples não inclui limites do processo. O ZIP preserva as duas projeções com limites.

Após reinício, `--audit-hardware` exige este lote e confere os demais presentes sob o mesmo bloqueio. Executar a auditoria específica de cada lote esperado para detetar uma pasta ausente. Comparar a dívida com a referência independente. A verificação local não deteta por si só perda simultânea de uma pasta e do respetivo débito. Uma recusa exige reconciliação antes de qualquer repetição.

### Mínimo observado no registo

Na instalação física, Python e Rust conferem sob o bloqueio do registo os ficheiros diretamente na raiz e o conteúdo de `workspace-demo`, `queue-reports` e `hardware-reports`. Cada uma dessas pastas custa uma unidade. Para cada ficheiro conta o maior valor entre comprimento e alocação, arredondado para unidades de 64 KiB, com mínimo de uma. A verificação é adicional ao mínimo protegido e à dívida própria. A devolução Rust exige saldo suficiente também depois da subtração.

Parar os produtores e reconciliar os ficheiros existentes antes de atualizar ambos os componentes. Não é necessário reescrever o registo. Uma ligação transitória, uma medição incerta ou mais de 10 000 entradas por pasta podem impedir a operação. Preservar a dívida e reconciliar antes de repetir. Este mínimo não percorre outras subárvores Rust, não mede metadados do volume e nunca restitui saldo por ausência de ficheiros. A prova externa continua obrigatória.
