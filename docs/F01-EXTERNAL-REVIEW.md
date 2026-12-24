# F01.2 — pedido de revisão externa

O [dossier #7](https://github.com/croquete1/BioLab-Workbench/issues/7) mantém a decisão. A [PR #577](https://github.com/croquete1/BioLab-Workbench/pull/577) é pública. O revisor pode ler o diff e os resultados públicos sem convite de escrita, tokens do projeto, dados ou binários. Confirmar experiência relevante, independência face à autoria e ao produtor e eventuais conflitos. Obter opiniões complementares se uma pessoa só cobrir um sistema. A revisão técnica do agente e o CI não contam como aprovação humana.

## Âmbito da primeira revisão

Registar no parecer o SHA completo do HEAD e da base, os ficheiros efetivamente vistos, a identidade do revisor, os limites da revisão, as falhas encontradas, as correções verificadas e a decisão por sistema. Usar a interface de revisão do GitHub ou um relatório de autoria verificável ligado à PR. Reconfirmar o diff e o CI após alterações. Comunicar falhas sensíveis por canal privado.

1. Conferir [a entrada e a saída do runner](../scripts/f01_artifact_smoke.py), incluindo recusa antes do download, SHA e âmbito por SO, entradas ambíguas, saída contínua, tempo, erro e cancelamento. Verificar a identidade do recurso antes de permitir limpeza.
2. Em [isolamento](../scripts/f01_sandbox.py), distinguir os limites configurados dos medidos. Rever rede, filesystem, privilégios, CPU, memória, processos, quota, acesso a GPU e limpeza após falha. Comparar o utilizador e os mounts Linux com o perfil real. No Windows, comparar token, ACL, VHDX e Job Object. Confirmar nos logs os dois volumes e ausência de processos remanescentes. A quota exercida pelo processo de preparação não demonstra as permissões do candidato.
3. Decidir apenas a integração da alteração revista. Para execução, rever separadamente cada artefacto, os comandos e recursos por SO e a aprovação do proprietário. Não iniciar workflows manuais durante a revisão.

## Seis planos para exame sem instalação

### Preparação da entrega atestada

O [preflight](../scripts/f01_preflight.py) prepara dados de revisão offline. Na base `6fc9b2ace7e4bc77f627f80f83c955e0c932fe49` o repositório público BioLab tem ID 1487464566, proprietário 16768315 e apenas docs.yml na main. Os nomes de workflows de produção e os argumentos de verificação são requisitos propostos. Não existe produtor local qualificado. O SHA seguinte exemplifica a preparação e não identifica uma compilação.

```powershell
foreach ($candidate in 'rdkit','molstar','openmm') {
    foreach ($system in 'linux-x64','windows-x64') {
        python -m scripts.f01_preflight $candidate $system 6fc9b2ace7e4bc77f627f80f83c955e0c932fe49
        if ($LASTEXITCODE -ne 0) { throw 'Contrato F01 inválido' }
    }
}
```

Para um produtor externo, usar a revisão própria e acrescentar `--origin organização/repositório ID_REPOSITÓRIO ID_PROPRIETÁRIO` a partir de uma fonte independente da entrega. A inspeção OpenMM rejeita a origem local. A separação de identificadores não prova independência nem privacidade. Confirmar antes da transferência os direitos de uso e custódia e o ambiente privado. Não colocar a entrega no Git ou em Actions público.

O contrato inclui o perfil, materiais exigidos, emissor e identidade esperados na verificação, jobs, limites, duas construções e pendências. RDKit conserva 22 materiais e o perfil v2, Mol* substitui os digests pelos do viewer direto (16 materiais), OpenMM acrescenta o documento de ligação v2 aos 33 materiais de base. Não usar os hashes dos planos de base como identificadores dos perfis derivados.

Para uma entrega autorizada acrescentar `--inspect` e fornecer stdin binário. Cada bloco começa pelo comprimento de oito bytes sem sinal em big-endian. Não recodificar a entrada na shell.

1. Primeiro bloco JSON com contract_sha256 calculado por fingerprint do contrato, root igual ao SHA-256 do primeiro artefacto e components indexado por SHA-256 do componente. Cada valor contém dependencies (lista de hashes filhos), materials (URI do contrato), license, notice e rights (SHA-256 dos documentos originais). A união dos materiais tem de coincidir com o contrato. Incluir as ferramentas e dependências transitivas no grafo. Quando não houver aviso separado, fornecer evidência fundamentada da inaplicabilidade. Não usar texto vazio.
2. Na ordem de frames do contrato, enviar cada bloco original. RDKit inclui wheel, mapas, dependências por objeto e o par de deltas de [staging](../scripts/f01_staging.py). Mol* inclui num único bloco os três blocos internos de metafile, JS e CSS. OpenMM segue a [entrega nativa](../scripts/f01_openmm_delivery.py). Seguem-se SBOM, inventário de recursos e relatório de isolamento. Terminar com cada documento distinto por ordem lexical dos digests, sem bytes adicionais.
3. Preservar o manifesto devolvido e o seu SHA-256 para confronto com evidência assinada pelo produtor em cada execução. A serialização de fingerprint usa JSON ASCII, chaves ordenadas e separadores compactos. Conferir separadamente os sujeitos assinados, o signatário, as transferências e os dois resultados independentes. Relatórios de isolamento podem diferir entre runs. Exigir equivalência dos artefactos conforme o plano.

#### Produtor próprio e migração para f01-preflight-v3

A prova [f01_tree.py](../scripts/f01_tree.py) prolonga o ensaio de ficheiros mediados Linux. O supervisor é o único gestor do diretório temporário. Transfere o ficheiro de dados para a árvore dinâmica após deduzir a saída fixa. Um cliente sintético no contentor cria diretórios pelo canal de Docker exec, deriva um nome do SHA-256 da compilação, move o ficheiro grande e liberta 64 KiB. Cada nova escrita é preparada por um processo separado com Landlock e limite rígido igual ao comprimento autorizado. Só publicar a saída após confirmação dos bytes. A soma de tamanhos lógicos inclui o ficheiro inicial, a saída fixa e os novos ficheiros. O cliente relê a saída, ocupa o espaço restante, testa excesso, elimina o cache e o ficheiro inicial e confirma recuperação.

Até 64 operações, profundidade máxima de quatro componentes, 64 KiB por nova escrita e 45 segundos para o cliente. Recusar nomes desconhecidos, caminhos absolutos ou relativos com travessia, ligações e substituições. O contentor não recebe montagem nem identificador de ficheiro do anfitrião. O protocolo não é POSIX e não permite árvores de compilação arbitrárias. Não contar estes bytes novamente como capacidade adicional.

Alternativa sem montagem em [f01_native_quota.py](../scripts/f01_native_quota.py). Num processo separado sem privilégios no runner Linux x64, [Landlock ABI 3](https://docs.kernel.org/userspace-api/landlock.html) restringe escrita e truncamento a ficheiros preexistentes e impede criar novas saídas. O limite rígido [RLIMIT_FSIZE](https://man7.org/linux/man-pages/man2/getrlimit.2.html) aplica-se por ficheiro. Ensaiar separadamente um ficheiro de 10 GiB e dois de 5 GiB. Os tamanhos somados só ficam limitados porque o conjunto de destinos é fechado. Exigir releitura integral, recusa por EFBIG em cada destino e recusa de criação de ficheiro adicional. Depois, GCC lê C fixo pela entrada padrão e substitui cada destino por assembly. Não executar a saída.

Esta prova não recebe comandos, fontes externas, caminhos ou credenciais por argumento. O perfil é complementar ao Docker. Não restringe todas as leituras nem isola a rede e não está autorizado a executar candidatos. Não somar as capacidades dos dois ensaios. A criação dinâmica de ficheiros temporários, o limite agregado para árvores arbitrárias e a integração com a sandbox continuam pendentes.

O perfil Ubuntu 24.04 prepara XFS antes das sondas isoladas. [f01_xfs.py](../scripts/f01_xfs.py) verifica a assinatura de InRelease com o chaveiro Ubuntu do runner e fixa o índice e os SHA-256 de xfsprogs 6.6.0-1ubuntu2, libinih1 55-1ubuntu2 e liburcu8t64 0.14.0-3.1build1. Extrai as ferramentas num diretório temporário sem instalar pacotes ou executar scripts de instalação. O preparador recusa UID zero. Usa [mkfs.xfs](https://man7.org/linux/man-pages/man8/mkfs.xfs.8.html) sobre um ficheiro regular, verifica com xfs_repair em modo de leitura e compara o superbloco. A imagem esparsa de 11 GiB inclui margem para metadados. Não é uma reserva física.

O relatório xfs_preparation conta montagens visíveis em /proc/self/mountinfo com pquota ou prjquota, sem identificar caminhos. Nenhuma é usada automaticamente. Uma imagem formatada não prova [quota de projeto](https://man7.org/linux/man-pages/man8/xfs_quota.8.html). Exigir um ambiente previamente provisionado com XFS dedicado, herança de projeto e limite rígido de 10 GiB imposto fora do processo. Validar também a recusa de excesso e a escrita do compilador antes de aceitar o perfil. Não montar dispositivos no job nem alterar o daemon partilhado.

Na fase Linux de fluxo dedicado, o supervisor conserva blocks.bin após a releitura integral e recolhe a saída de mawk -W dump numa compilação fixa por entrada padrão. A árvore temporária só aceita nomes definidos pelo supervisor. Com 10 GiB ocupados, tenta acrescentar um byte e exige recusa. Liberta exatamente o comprimento do resultado, grava build/fixture.tmp, sincroniza, repete o teste de excesso e renomeia para build/fixture.dump. Relê e compara a saída e a soma dos tamanhos. O SHA-256 do fluxo refere-se ao conteúdo anterior ao truncamento. O relatório mediated_tree regista a fase posterior. A quota é de tamanhos lógicos no supervisor. Não há montagem nem acesso nativo do compilador aos caminhos. O campo docker_driver é uma observação do runner. Não constitui prova de quota por projeto.

Os campos producer_owner_id e receipt_owner_id referem-se ao proprietário do workflow GitHub da prova. A chave efémera não tem uma identidade externa autenticada. Conferir os dados com as respostas de run e jobs, mantendo independent_signer_verified falso.

Ensaio NTFS do perfil sintético Windows. O volume físico expansível reserva mais 256 MiB para metadados. A quota do utilizador é de 10 GiB. Antes de usar [fsutil quota](https://learn.microsoft.com/en-us/windows-server/administration/windows-commands/fsutil-quota), conferir imagem VHDX, disco não sistémico, partição, etiqueta aleatória, NTFS e caminho do volume. Sem fallback para a unidade do sistema. O processo restrito deve ver 10 GiB livres, escrever e reler 2560 blocos de 4 MiB, observar quota esgotada com espaço físico restante e ver recusado o byte seguinte. Após encolher o ficheiro para 10 112 MiB, a fixture deve criar a pasta build e compilar para fixture.pyc. Não executar o bytecode. O campo disk_capacity_verified refere-se apenas a este perfil. O ensaio Linux continua limitado pelo tmpfs e o fluxo sequencial mantém-se separado.

O novo ensaio de fluxo dedicado substitui a medição anterior runner_storage no anfitrião. O supervisor cria armazenamento temporário exclusivo com margem inicial de 20 GiB livres. Um processo isolado gera os dados e só pode enviá-los por uma via unidirecional. O supervisor aceita exatamente 10 737 418 240 bytes, recusa truncamento ou excesso sem gravar o byte adicional, sincroniza e compara o SHA-256 após releitura integral. Só depois envia o digest esperado e os dados por outra via a um segundo processo isolado que verifica o conteúdo. Limite de 240 segundos por processo. Em falha, descartar a prova e limpar os recursos.

Esta fase tem raiz de trabalho só de leitura, sem montagem do diretório do anfitrião. No Linux, Docker exec transporta os dados sem terminal. No Windows, os processos no AppContainer herdam apenas os canais padrão previstos. O ficheiro temporário não é entregue aos processos. Em runner_storage, isolated_stream_bytes mede o fluxo, sandbox_access falso indica ausência de acesso ao ficheiro do anfitrião e filesystem_capacity_verified continua falso. Não somar este espaço ao da fase de compilação. Não há acesso aleatório, criação de árvores de ficheiros nem autorização para candidatos.

Prova de capacidade simultânea. No Linux, o processo sem privilégios grava 5 GiB em tmpfs e compara o SHA-256 após releitura integral. No Windows, um processo AppContainer escreve e sincroniza 2528 blocos de 4 MiB com índice e conteúdo aleatório comum, relê todos os blocos e confirma o fim do ficheiro. O supervisor exige saída limpa, Job Object vazio e tamanho exato. O ficheiro permanece no mesmo espaço durante a carga seguinte até à limpeza. O limite inferior verificado não é a capacidade máxima.

A carga intercala leitura e hash com compilação de uma fixture fixa em cada passagem durante pelo menos 20 segundos. Linux compara a representação produzida por mawk -W dump. Windows compara objetos de código CPython. Nenhum resultado é usado como programa. Faltam espaço útil integral e toolchains dos candidatos. Para obter 10 GiB sem ampliar o teto de escrita, separar a quota de dados dos metadados num volume dedicado, sem bind do anfitrião e com controlo da quota fora do processo. O perfil atual não oferece esse volume. Manter disk_capacity_verified falso.

Antes do marcador de cancelamento, cada perfil relê e valida por SHA-256 a mesma carga de 16 MiB durante pelo menos 20 segundos, com mínimo de 20 passagens completas. A prova mede atividade sintética repetida, sem demonstrar compilação sustentada. Após a limpeza do isolamento, runner_storage escreve 10 GiB de blocos aleatórios num ficheiro temporário exclusivo, sincroniza, relê, compara tamanho e SHA-256 e remove o ficheiro. Exige inicialmente o dobro do espaço e preserva uma margem durante a escrita. O campo runner_storage é separado de observed. O ficheiro nunca é montado nem disponibilizado à sandbox.

Para cada PR, check_probe_pair em scripts/f01_qualification.py recebe candidato, sistema, HEAD, exportação REST do run e resposta de jobs. Confere origem, conclusão, tentativa, ordem, perfis e IDs distintos. Recalcular o digest do relatório completo e verificar a assinatura separadamente. Os dois jobs continuam sob o mesmo proprietário. A verificação não atribui confiança externa à chave efémera.

Na prova de cancelamento, o processo escreve 16 MiB e aguarda até 60 segundos. Linux só aceita o marcador posterior à escrita e ao controlo dos limites. Depois de SIGKILL exige saída 137, ausência de OOM e PID zero, seguida de remoção do contentor. Windows passa a executar a carga no Job Object com AppContainer e VHDX expansível limitado a 10 GiB. Exige ficheiro completo, marcador após sincronização, Job Object ativo antes de terminar e vazio depois, processo terminado e limpeza. Não se enche o disco. Os valores volume_bytes e available_bytes distinguem capacidade NTFS e espaço livre medido antes da desmontagem. O recibo inclui estes resultados. O perfil não aceita candidatos.

Atualização sobre os seis perfis abaixo. O job probe conserva os testes anteriores e acrescenta uma medição com limites de compilação. Linux verifica cgroup v2 com 2 CPUs, 6 GiB, swap desativado e 128 processos, sem rede e com raiz só de leitura. O tmpfs de 10 GiB é um teto nominal condicionado pela memória. Windows configura e relê CPU, memória e processos num Job Object vazio. O teste não amplia a quota da sandbox de smoke nem associa o candidato ao novo Job Object. As sondas têm prazo inferior a uma hora.

Um segundo job receipt em Ubuntu sem checkout nem permissões de repositório aceita apenas o digest hexadecimal do relatório. Assina com Ed25519 efémera a linha f01-synthetic-v1 que inclui repositório, SHA, execução, tentativa e digest. Verifica a assinatura, testa alteração e regista chave pública e assinatura. Para auditar, recalcular fingerprint do JSON com observed e comparar com o último campo da linha. Verificar os IDs dos runners pela API de jobs. A chave nasce no próprio job, sem âncora de identidade externa. Estes recibos não são SLSA nem satisfazem build/sign.

Alternativas a avaliar antes da produção incluem um volume separado com quota rígida e verificação de espaço disponível, um serviço de assinatura de outro proprietário que verifique os bytes e a proveniência em ambiente privado, e reutilização de parecer independente autenticado do mesmo âmbito. Sem utilização de serviços externos, entrega de artefactos ou alteração de permissões neste lote.

Os seis caminhos previstos na #577 contêm apenas sondas sintéticas. Para reproduzir cada definição usar `python -m scripts.f01_qualification rdkit linux-x64 --render`, substituindo o candidato por molstar ou openmm e o sistema por windows-x64 conforme aplicável. O teste `python -m unittest tests.test_f01_qualification` compara os seis ficheiros com o gerador.

Em PR e push para main com alterações abrangidas, o job probe verifica a identidade declarada, a revisão do workflow, a primeira tentativa, a plataforma e CPython. Regista o contrato da revisão testada e a imagem do runner. Seguem-se os testes do produtor e o isolamento sintético existente. O SHA de integração da PR pode diferir do HEAD. Os limites impressos são requisitos de compilação, não medições. Os testes não demonstram isolamento de uma compilação com esses limites.

O inventário pode passar a apresentar workflow_blob mesmo sem produtor elegível. O evento, os jobs sintéticos e as permissões impedem que estas sondas preencham o contrato de produção com build e sign separados. Não há assinatura de artefactos, publicação, execução de candidatos ou transferência de material privado. Antes de qualquer produção faltam revisão independente do isolamento, autorização aplicável, ambiente do produtor com limites demonstrados e provas dos materiais. O perfil público OpenMM apenas exercita o contrato sintético. Manter a produção fora deste proprietário.

Na [main 6fc9b2a](https://github.com/croquete1/BioLab-Workbench/tree/6fc9b2ace7e4bc77f627f80f83c955e0c932fe49) a árvore fdf3564c8eec0880539aa0351734eda39e508dac não contém nenhum dos seis workflows previstos. O repositório público 1487464566 pertence a 16768315. O ruleset 29015986 protege main mas admite zero aprovações obrigatórias. Actions tem leitura por defeito, sem aprovação de PR pelo token, sem imposição global de SHA para actions e sem ambientes configurados. Revalidar estes dados mutáveis antes de propor alterações. Não há demonstração de separação entre compilação e assinatura. OpenMM exige ainda produtor privado com outro proprietário.

Para repetir o inventário, passar ao comando de cada perfil a opção --own-inventory com um objeto JSON em stdin. Usar as respostas REST do repositório, de branches/main e de git/trees/{sha}?recursive=1 nos campos repository, branch e tree. Obter sha de branch.commit.commit.tree.sha. Conferir separadamente rulesets/29015986, actions/permissions, actions/permissions/workflow e environments. O comparador deteta divergências de identidade, revisão e árvore declarada. Não autentica exportações nem valida o conteúdo dos workflows.

Regenerar contratos v1 e v2. Conservar os documentos originais. Acrescentar ao conjunto ordenado de documentos um registo por componente gerado por scripts.f01_preflight.rights_record(record, key), serializado com json.dumps(binding, sort_keys=True, separators=(",", ":")).encode("ascii") sem terminador. O hash esperado é recalculado a partir do grafo. Cada registo liga a prova original ao contrato, artefacto, componente, materiais, filhos, licença e aviso para análise privada. Um texto comum pode servir vários componentes. O vínculo não comprova suficiência jurídica, autenticidade nem completude do grafo.

Conferência estática da [reserva #7](https://github.com/croquete1/BioLab-Workbench/issues/7), sem instalação ou execução dos pacotes.

- RDKit. Os oito textos locais do [inventário nativo](F01-RDKIT-NOTICES.md) coincidiram por SHA-256 com os originais obtidos nas revisões Git indicadas. Faltam a correspondência aos objetos da compilação própria, as alterações da receita Boost e a opção efetiva de licença FreeType.
- Mol*. Dos 59 textos distintos no [índice](f01-viewer-notices.json), 26 coincidiram com as cópias locais dos 78 pacotes mapeados. Para os restantes 33 foram lidos 70 arquivos npm em memória, conferindo tamanho, SRI SHA-512 e SHA-256 dos avisos por caminho. Os 30 pacotes sem aviso separado continuam sem atribuição admitida. Falta comparar o metafile real e os recursos incorporados.
- OpenMM. Para as três revisões do [histórico](f01-openmm-contributions.json), os dez ficheiros originais obtidos por revisão e caminho passaram a conferência de tamanho e SHA-256 em f01_openmm_composition.history. Quatro cabeçalhos JAMA/TNT modificados. Falta demonstrar os consumidores efetivos nos mapas e o âmbito dos direitos de modificação.

Para evitar nova recolha de pareceres, só considerar uma revisão humana qualificada independente já existente se for autenticável e cobrir o mesmo SHA, configuração, ambientes, isolamento e âmbito, com conflitos e findings resolvidos. Não foi identificada essa evidência. A reprodução técnica e o dossier offline permitem reduzir o trabalho de revisão. Mantêm-se a revisão exigida e a aprovação humana prévia.

#### Requisitos herdados de f01-preflight-v2

Para cada perfil aplicam-se também as seguintes condições.

- RDKit exige uma wheel cp315 do perfil fixado, com metadados e RECORD íntegros. O bloco link-maps contém um bloco por caminho nativo em ordem lexical, cada qual com o mapa original ELF LLD ou COFF. O bloco object-dependencies é um objeto JSON indexado pelos mesmos caminhos. Cada valor tem sha256 da imagem, map_sha256 do mapa, imports e objects. Estes últimos associam o nome importado e o identificador do objeto no mapa ao SHA-256 do componente fornecedor no grafo. Cada imagem é dependência direta da raiz. A união dos fornecedores coincide com as dependências da imagem. O leitor verifica endereços das contribuições reconhecidas, rejeita mapas sem objetos e exige cobertura dos nomes extraídos. A revisão continua a exigir prova de que cada fornecedor corresponde aos bytes efetivos, incluindo ligações estáticas, símbolos gerados e código carregado em tempo de execução.
- Mol* exige um nó por registo de arquivo contribuinte, identificado por fingerprint do campo archive devolvido por contributions. O campo notice deve apontar para um aviso desse registo. Incluir todos os textos de aviso dos contribuintes na sequência final de documentos, deduplicados por digest. Rever os bytes que o metafile não atribui.
- OpenMM exige que cada imagem medida conste das dependências diretas da raiz e que os plugins apontem para o hash do núcleo medido. Continuam a aplicar-se as âncoras de ligação, os limites de uso privado e as exclusões.

Na [reserva #8005343963](https://github.com/croquete1/BioLab-Workbench/issues/7#issuecomment-8005343963), verifiquei em memória os SHA-256 das duas wheels PyPI fixadas antes de usar wheel_inventory. Em Linux encontrei 149 imagens ELF distintas e 3969 importações somadas por imagem, fingerprint do inventário `8072a89905eb1c8303447da8c10e5b6d9fb8cdca46b2bba2b5afdc4e88ce1ebd`. Em Windows encontrei 156 imagens PE distintas e 2017 importações, fingerprint `5ac05c2ee6a38f3a96ffa589adc7545710a08fcef2970c72029edbb245aae114`. Não extrapolar estas contagens para builds próprios. Os mapas originais continuam indisponíveis.

O verificador mede os bytes dos três relatórios comuns. Não interpreta licenças, não verifica assinaturas e não permite execução. Uma referência a uma licença não comprova a aplicabilidade aos bytes produzidos.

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

#### Canais alternativos e ambiente do produtor

Na [reserva #8004346664](https://github.com/croquete1/BioLab-Workbench/issues/7#issuecomment-8004346664), consultei os SHA-256 das duas wheels, do tarball e dos quatro arquivos conda acima. O GET GitHub por sujeito usou [users](https://docs.github.com/en/rest/users/attestations) para kuelumbus e [orgs](https://docs.github.com/en/rest/orgs/attestations) para molstar e conda-forge, com o segmento final `attestations/sha256:<digest>`. Sete respostas 404. Como controlo, a organização cli devolveu uma atestação para o [ficheiro de checksums v2.108.0](https://github.com/cli/cli/releases/tag/v2.108.0), SHA-256 4fd0bf8b248d6a2c9f8a2701af24241e577d0995c5bba6cdcc2e4cf81ed13cac. O controlo confirma o funcionamento dessa consulta, sem garantir acesso às outras contas.

O POST para https://rekor.sigstore.dev/api/v1/index/retrieve com o campo hash igual a `sha256:<digest>` devolveu HTTP 200 e lista vazia nos sete casos. A pesquisa só cobre o índice consultado. Não excluir registos sob outra identidade, manifesto ou serviço. Se o produtor fornecer um bundle, verificar assinatura, identidade, sujeito, materiais e recibos antes de o aceitar.

| Execução e job | Imagem declarada no log Linux | Imagem declarada no log Windows |
|---|---|---|
| RDKit cp315 | [ubuntu-26.04 20261116.88.1](https://github.com/kuelumbus/rdkit-pypi/actions/runs/45970542734/job/140409611486) | [windows-2022 20261116.370.1](https://github.com/kuelumbus/rdkit-pypi/actions/runs/45970542734/job/140409611473) |
| OpenMM cp315 CUDA 13.4 | [ubuntu-26.04 20261101.186.1](https://github.com/conda-forge/openmm-feedstock/actions/runs/43277925604/job/131391200218) | [windows-2022 20261101.353.1](https://github.com/conda-forge/openmm-feedstock/actions/runs/43277925604/job/131391201053) |
| BioLab sintético b210a41 | [ubuntu-26.04 20261214.36.1](https://github.com/croquete1/BioLab-Workbench/actions/runs/51393615623/job/158794370182) | [windows-2025-vs2026 20261213.340.1](https://github.com/croquete1/BioLab-Workbench/actions/runs/51393615623/job/158794370452) |

Para Mol*, a listagem Actions no gitHead fixado devolveu zero runs. Não inferir o ambiente do pacote a partir do lock. Os logs acima descrevem o anfitrião e não comprovam a imagem interior ou os bytes ligados. A [prova complementar](../.github/workflows/f01-environments.yml) pede os rótulos dos planos e regista a versão observada em cada execução. A matriz protegida usa latest e continua separada. A fixture Linux usa Ubuntu e a Windows usa recursos sintéticos. Nenhuma qualifica sozinha o produtor real.

No perfil F01 v1, exigir apenas os campos definidos no statement, predicado e metadados. O fluxo com recibo valida o produto auxiliar antes da comparação. Um campo de composição adicional exige revisão explícita, mesmo quando repetido nas duas construções. Os 22 materiais RDKit, 16 Mol* e 33 OpenMM por plataforma têm URI distintos dentro de cada plano. Esta contagem inclui fontes, ferramentas e entradas declaradas. A atribuição transitiva final continua dependente dos mapas e avisos ligados às saídas.

Na raiz do checkout revisto, usar `python -m scripts.f01_batch`. Confrontar os seis campos sha256 dos planos com PLANS e os dois âmbitos com SCOPES em [f01_batch.py](../scripts/f01_batch.py). Ler source, input_sha256, tool_sha256, recipe, requirements e pending de cada plano. Exigir execution_authorized falso e execution igual a NOT_RUN. Para cada par Linux e Windows, aplicar os mesmos critérios de [reprodução e atribuição](F01-BUILDS.md).

| Via | Evidência a obter do produtor | Exclusão que se mantém |
|---|---|---|
| RDKit por fonte | Identidade do produtor e da ferramenta, materiais fixados, duas construções independentes por SO, atestações que liguem as wheels aos mapas originais, inventário e avisos | Uma wheel nova exige âmbito próprio. Os hashes PyPI não a identificam. |
| Mol* mínimo | Perfil viewer sem encoder, metafile e saídas JS/CSS autenticadas, avisos dos componentes realmente incluídos e prova de funcionamento local sem rede | Não aceitar o pacote completo ou os bundles PDBe pelo simples facto de terem assinatura. |
| OpenMM CPU privado | Direitos de uso e transferência antes de qualquer entrega, retenção e custódia identificadas, composição por objeto e mapas das quatro medições | Não publicar binários nem utilizar os 97 recursos excluídos. Suspender se a receita depender deles. |

Nenhum destes pedidos concede acesso ou autoriza build. A qualificação do produtor não substitui a revisão independente do isolamento. Após as aprovações aplicáveis, registar por ensaio o SO e imagem, hardware, versão, hashes, parâmetros, unidades, tempo, RAM, VRAM ou indisponibilidade, disco, falhas e limitações. Anexar resultados negativos ao dossier. Só propor o fecho com evidência real em ambos os sistemas na main e CI pós-merge.
