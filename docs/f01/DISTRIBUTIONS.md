# F01.1 — Proveniência, composição e decisão sobre as distribuições prioritárias

## RDKit 2026.09.3 — correspondência na matriz conda-forge

Revisão técnica por agente — não independente. [Reserva](https://github.com/croquete1/BioLab-Workbench/issues/7#issuecomment-7975537020), base 7429d41310f2a4d6813b90138532804aa676ac53. Proposta de aceitar a igualdade de conteúdo declarado nos logs para comparação documental. A conclusão anterior sobre falta de correspondência dos dois núcleos aplicava-se apenas aos jobs cp315. O [feedstock](https://github.com/conda-forge/rdkit-feedstock/tree/0d4f686ae075bc05edf39602b3217340ebaf0a9e) produz o mesmo nome de núcleo em vários jobs. A pesquisa nos cinco jobs Python x64 de cada sistema encontrou o hash do núcleo publicado no job cp313 em ambos. Os bindings continuam cp315.

| Sistema | Núcleo librdkit | Binding rdkit |
|---|---|---|
| Linux | [140307052525](https://github.com/conda-forge/rdkit-feedstock/actions/runs/45938475795/job/140307052525), h61648e3_0 | [140307052651](https://github.com/conda-forge/rdkit-feedstock/actions/runs/45938475795/job/140307052651), py315h3591770_0 |
| Windows | [116](https://dev.azure.com/conda-forge/84710dde-1620-425b-80d0-4cf5baca359d/_apis/build/builds/1636108/logs/116?api-version=7.1), h1f2d52e_0 | [148](https://dev.azure.com/conda-forge/84710dde-1620-425b-80d0-4cf5baca359d/_apis/build/builds/1636108/logs/148?api-version=7.1), py315h5b87cfc_0 |

Executar `python -m scripts.f01_rdkit_matrix pasta` com os logs originais sem conversão de fins de linha (ID da tabela seguido de .log) e os quatro arquivos do [canal](https://conda.anaconda.org/conda-forge/) sob linux-64 e win-64. O [verificador](../../scripts/f01_rdkit_matrix.py) fixa os oito hashes e exige que a linha SHA256 pertença à inspeção do nome exato. Em Windows, conferência em memória dos quatro arquivos publicados e logs. Não demonstra qual job fez upload, identidade autenticada do produtor ou compatibilidade de execução. A API GitHub de atestações do feedstock devolveu HTTP 404 para cada digest consultado.

Manter a seleção adiada. A divergência run_exports Linux, fecho transitivo, avisos e direitos continuam pendentes. Não trocar o intérprete, substituir a wheel por conda no executor ou transpor a autorização entre perfis. Nenhuma instalação, importação, execução ou redistribuição.

## Alternativas e tipos de letra incorporados

Revisão técnica por agente — não independente. [Reserva](https://github.com/croquete1/BioLab-Workbench/issues/7#issuecomment-7964032574), base 086c72e100bea0345b9b9409567d9dcb5c8ba57f. Análise estática em Windows, sem instalação, compilação ou importação de candidatos. Sem dados ou pesos adicionais. O [verificador](../../scripts/f01_wheel_rights.py) compara as duas alternativas com identidades fixadas e inventaria as fontes da wheel RDKit estável. Não qualifica um produtor.

### Pillow após a correção

O [run oficial 50586443388](https://github.com/python-pillow/Pillow/actions/runs/50586443388) usa a revisão 5c3205589bea62291698c760e7d12bbf12392897, descendente da [correção](https://github.com/python-pillow/Pillow/pull/10641) do [aviso](https://github.com/advisories/GHSA-rr9w-vmjp-9cg9). O blob de src/_imagingmath.c continua e8dcdb80956d75b4ef184edb21389de4a119aa81. O job de publicação no canal de desenvolvimento passou. O de PyPI foi dispensado. O SHA-256 das wheels cp315 13.1.0.dev0 nos dois ZIP originais coincide com os bytes descarregados do [canal scientific-python-nightly-wheels](https://api.anaconda.org/package/scientific-python-nightly-wheels/pillow).

| Sistema | ID do artefacto CI | SHA-256 da wheel |
|---|---|---|
| Linux x64 | 17350657099 | 74b1c722694a2893172ad2b13cb9d9d7d376a184d402ceb101d108f2f56e38dd |
| Windows x64 | 17350269789 | 3f1442863ec96258e882e849ed30d320a616ac924825624beedcc52c825d0240 |

**Aceitar** a correspondência para avaliação documental. Os nomes do canal podem ser reutilizados. Manter a versão de desenvolvimento fora do runner. O GitHub respondeu 404 à consulta de atestações pelos dois digests. A revisão de origem não prova o efeito da correção no binário. A [receita conda-forge](https://github.com/conda-forge/pillow-feedstock/blob/be259d12a064d0804b9a2255514441f712eff572/recipe/recipe.yaml) continua em 13.0.0, revisão 1, sem referência à correção nos quatro patches listados.

### RDKit com ABI estável do CPython

Comparação de duas execuções de abi3_nanobind. O [run 46632384408](https://github.com/kuelumbus/rdkit-pypi/actions/runs/46632384408) em 7df90482ecf88d93da5db170a909476234e365fc produziu as wheels cp312-abi3 de [2026.9.3a1](https://pypi.org/pypi/rdkit/2026.9.3a1/json) correspondentes ao PyPI. O [run 48271609166](https://github.com/kuelumbus/rdkit-pypi/actions/runs/48271609166) em d2388954e2b6032263d4abde5b339a7d68bededf produziu os mesmos nomes com outros bytes. Os commits diferem, pelo que a divergência não demonstra falha de reprodução da mesma revisão.

| Sistema | ID correspondente / posterior | SHA-256 publicado / posterior |
|---|---|---|
| Linux x64 | 15485441136 / 16269828365 | aef995a639a82e8844c8cb1392bcc6b41a7e8202b1c5cafec34f2d8d638a7a79 / f15ded874150144f44a15e15d6e5f2ab731fcf7019de4ccc4ee009e5ba9e5d67 |
| Windows x64 | 15484650406 / 16270755861 | d6c862abdd306dc7d0e4210f4e16c77b28ccf7eab275797f33cf2590aa85d500 / 3ada4816b5a4ebd3623cd07ff5659c088244cfc589848f43296f7269dbfd79e1 |

**Excluir** a variante alfa como substituta do lote cp315. Mantém Requires-Dist para Pillow e NumPy. As consultas de proveniência PyPI por nome e GitHub por SHA-256 publicado no repositório do empacotador devolveram 404. Nenhuma prova autenticada recuperada. A [alternativa WebAssembly](ALTERNATIVES.md) tem identidade de publicação verificada, mas não cobre o contrato Python.

### Evidência de incorporação em RDKit 2026.9.3 cp315

Em ambas as wheels estáveis, a pesquisa dos bytes completos dos cinco tipos de letra em todas as imagens PE e ELF encontrou apenas duas correspondências por sistema, ambas em MolDraw2D. Posições em bytes desde zero.

| Biblioteca | Roboto 2.137, 168 260 bytes | Telex 1.100, 38 940 bytes |
|---|---:|---:|
| libRDKitMolDraw2D-53296aac.so.1 | 3 828 960 | 3 997 248 |
| RDKitMolDraw2D-b5f4a7e34d2ff5178488b38e06e50449.dll | 668 016 | 629 072 |

Roboto foi reconstruído dos literais hexadecimais do [cabeçalho](https://github.com/rdkit/rdkit/blob/2b54009e0b381fa12447402412dd0701d16f8138/Code/GraphMol/MolDraw2D/Fonts/roboto_regular.h). O campo 13 da tabela name indica Apache-2.0. O TTF de Telex coincide com o [segundo cabeçalho](https://github.com/rdkit/rdkit/blob/2b54009e0b381fa12447402412dd0701d16f8138/Code/GraphMol/MolDraw2D/Fonts/telex_regular.h) e indica OFL 1.1. Preservar os textos e créditos também ao avaliar uma biblioteca avulsa. Retirar os TTF externos não remove as cópias incorporadas.

As quatro fontes avulsas coincidem nos dois sistemas. Comic Neue 2.003 e OFL.txt coincidem com os [originais fixados](https://github.com/google/fonts/tree/6b14a9ece26ffab0a37c9a697faf75b36f31f883/ofl/comicneue). A [receita](https://github.com/rdkit/rdkit/blob/2b54009e0b381fa12447402412dd0701d16f8138/Code/GraphMol/MolDraw2D/CMakeLists.txt) refere main. Telex e Amadeus coincidem com [Data/Fonts](https://github.com/rdkit/rdkit/tree/2b54009e0b381fa12447402412dd0701d16f8138/Data/Fonts). O [aviso Amadeus](https://github.com/rdkit/rdkit/blob/2b54009e0b381fa12447402412dd0701d16f8138/Data/Fonts/amadeus_font_license.txt) declara que a fonte chegou sem licença. [FreeSans](https://github.com/rdkit/rdkit/blob/2b54009e0b381fa12447402412dd0701d16f8138/rdkit/Chem/Draw/FreeSans.ttf), revisão 1.79, indica GPL sem versão no campo 13 em inglês. Não presumir exceção.

**Excluir** Amadeus e a redistribuição das wheels intactas que o incluem. Adiar FreeSans até confirmar termos e fonte correspondente. Alterar a wheel invalidaria a identidade conferida. A pesquisa literal não exclui versões transformadas. A composição restante das bibliotecas nativas e os direitos do runtime continuam pendentes.

Repetir com `python -m scripts.f01_wheel_rights linux RDKit.whl roboto_regular.h Pillow-dev.whl RDKit-abi3.whl` e substituir linux por windows no outro lote, passando os caminhos reais. A ferramenta confere os três RECORD por sistema e indica hashes dos avisos e posições das cópias. A comparação de runs, as consultas externas e a leitura das tabelas name são verificações separadas.

## F01.1 — Dependências dos dois perfis x64

Revisão técnica por agente — não independente. [Reserva](https://github.com/croquete1/BioLab-Workbench/issues/7#issuecomment-7963342407), base c929f2de3b16a500f74046d373ba6dcefd27236d. Em Windows, sem instalação, importação ou execução de terceiros. O objetivo é identificar a composição declarada e os obstáculos ao ensaio.

### RDKit e dependências Python

As wheels cp315 de [RDKit 2026.9.3](https://pypi.org/pypi/rdkit/2026.9.3/json) declaram NumPy e Pillow sem limites. A projeção com [NumPy 2.5.5](https://pypi.org/pypi/numpy/2.5.5/json) e [Pillow 13.0.0](https://pypi.org/pypi/pillow/13.0.0/json) não acrescenta outras dependências Python obrigatórias sem extras. São seis arquivos, com os SHA-256 fixados no [inventário](../../scripts/f01_wheel_closure.py) e no [runner](../../scripts/f01_artifact_smoke.py). Desde 2026-12-26, o runner fixa RDKit e NumPy (ver abaixo). O Pillow não entra no ambiente isolado.

| Sistema | Objetos RDKit / NumPy / Pillow | Imports diretos | Nomes externos | SHA-256 do relatório JSON com LF |
|---|---|---:|---:|---|
| Linux | 149 / 20 / 26 | 4 095 | 10 | 0684c9a4ced5562173459cfbcba55128b991635a7723875162b0552c4d8e886f |
| Windows | 156 / 21 / 8 | 2 231 | 23 | c88f33070546b380fddc171733c0cd06e770a075f4452f7b9f38fa2f9110cf7f |

Reproduzir com `python -m scripts.f01_wheel_closure linux RDKit.whl NumPy.whl Pillow.whl`, passando os caminhos reais pela ordem indicada. Substituir linux por windows para o segundo lote. A comparação valida RECORD e inventaria, por sistema, 19 ficheiros de licença em dist-info (1, 17 e 1), com caminho e SHA-256. Os dois manifestos CycloneDX de Pillow no Linux declaram 2 e 24 componentes, o de Windows declara 24. Não somar listas como componentes distintos. Os nomes externos resultam da diferença entre imports e nomes de ficheiro. Não demonstram resolução pelo loader, imports diferidos, código estático, compatibilidade ou direitos. A lista de licenças não cobre avisos fora de dist-info.

Nos quatro documentos de publicação PyPI de NumPy e Pillow, nome e SHA-256 dos sujeitos coincidem. Os publicadores declarados são numpy/numpy-release e python-pillow/Pillow, ambos em wheels.yml. Assinaturas não verificadas. No [índice RDKit](https://pypi.org/simple/rdkit/) nenhum dos 1 105 ficheiros consultados indicava provenance. O [aviso GHSA-rr9w-vmjp-9cg9](https://github.com/advisories/GHSA-rr9w-vmjp-9cg9) inclui Pillow 13.0.0 e não indicava versão corrigida à data da consulta. A presença de ImageMath não demonstra alcance pelo ensaio. A versão 12.3.0 também consta do intervalo afetado.

**Aceitar** a fotografia documental e **adiar** a seleção para execução. Reavaliar Pillow quando existir versão corrigida, exigir proveniência de RDKit e rever ABI, licenças e avisos nativos. Qualquer alteração do âmbito do runner requer nova revisão e autorização por sistema. Nenhuma instalação implícita.

### Mol* e avisos da ferramenta de construção

Na [projeção Sass direto](VIEWER.md#f011--componentes-nativos-do-perfil-sass-direto), as listas de 121 caminhos por sistema partilham 120 caminhos. A partir da [lock fixada](https://github.com/molstar/molstar/blob/1c8f9006168ce7a4d0e4fa590a4d413ec13eead7/package-lock.json), foram confrontados tamanho e SRI dos 122 arquivos npm distintos e os hashes dos 120 avisos indexados (40 conteúdos distintos). Para repetir, obter a união dos caminhos de `scripts.f01_native.inventory` para os dois perfis e verificar cada membro indicado pelo [índice](data/f01-viewer-notices.json) após validar o arquivo. Os dois caminhos sem aviso separado são os binários esbuild específicos de cada plataforma. Conservar os avisos de origem de esbuild, Go e x/sys abaixo. **Aceitar** a correspondência dos avisos indexados e manter adiada a promoção do viewer até validar os componentes efetivos e o build. A projeção não substitui os planos ativos.

## RDKit e Mol* — correspondência dos arquivos publicados

Revisão técnica por agente — não independente. [Reserva F01.1](https://github.com/croquete1/BioLab-Workbench/issues/7#issuecomment-7962198866). Análise em memória sem instalação nem extração para disco. O [verificador local](../../scripts/f01_package_evidence.py) recusa arquivos com SHA-256 diferente antes de os interpretar.

### RDKit 2026.9.3 cp315 x64

No [run 45970542734](https://github.com/kuelumbus/rdkit-pypi/actions/runs/45970542734), tentativa 1, os dois logs registam a mudança para o [commit RDKit](https://github.com/rdkit/rdkit/commit/2b54009e0b381fa12447402412dd0701d16f8138) da tag Release_2026_09_3 e o ID do artefacto correspondente. O commit do empacotador e o merge de teste estão discriminados abaixo. Cada ZIP original contém uma única wheel. Comparação direta com os bytes do [PyPI](https://pypi.org/pypi/rdkit/2026.9.3/json) após verificar os SHA-256 internos da tabela cp315 e externos da API GitHub.

| Sistema e job | ID e SHA-256 do ZIP | Bytes idênticos da wheel |
|---|---|---:|
| [Windows](https://github.com/kuelumbus/rdkit-pypi/actions/runs/45970542734/job/140409611473) | 15187735848 `43234286290b681449e075b068c6452afdf17913f4cceaa47e44aad6552f5c89` | 26 037 419 |
| [Linux](https://github.com/kuelumbus/rdkit-pypi/actions/runs/45970542734/job/140409611486) | 15187410091 `095b9ef1b4d8ed3d1adbc21eab8022023a757bd55c1e10bcda278a77cdef87e6` | 29 677 225 |

Enquanto disponíveis, obter os ZIP pela API de artefactos de kuelumbus/rdkit-pypi e passar os bytes a `verify_rdkit(zip_ci, wheel_pypi, windows=True)` ou `windows=False` para Linux. Um ZIP refeito perde a identidade original. **Aceitar** a correspondência CI–PyPI destas duas wheels. Manter as reservas de [composição nativa](TOOLCHAIN.md#dependências-nativas-dos-candidatos-cpython-315-x64), avisos BSD e de terceiros, dependências e ausência de atestação assinada. Não extrapolar para conda-forge.

### Efeito da receita de RDKit

Correção do inventário anterior. As duas substituições literais comuns a Windows e Linux em [setup.py](https://github.com/kuelumbus/rdkit-pypi/blob/245e983778c3b9d8c0f647be1abaaade23b4acab/setup.py#L132-L154) têm zero correspondências. O [CMake original](https://github.com/rdkit/rdkit/blob/2b54009e0b381fa12447402412dd0701d16f8138/CMakeLists.txt#L447) já pede Development.Module e NumPy sem Development.Embed nessa linha. [SubstructDetails.h](https://github.com/rdkit/rdkit/blob/2b54009e0b381fa12447402412dd0701d16f8138/Code/GraphMol/Substruct/SubstructDetails.h#L26) já exporta RecursiveLocker. A função `verify_rdkit_recipe(setup, cmake, header)` confere os três ficheiros nessa ordem, normalizando CRLF nos dois últimos. O resultado refere-se ao texto destas duas substituições. Não cobre opções de compilação, dependências ou o ramo macOS.

### Mol* 5.14.0

**Aceitar** a correspondência das fontes próprias dos mapas principais do viewer com a [árvore Git](https://github.com/molstar/molstar/tree/1c8f9006168ce7a4d0e4fa590a4d413ec13eead7). A árvore recursiva consultada estava completa. Das 1 552 entradas JS, 1 237 correspondem a texto UTF-8 em src e sete referem imagens JPEG verificadas pelos bytes em build/viewer/images. As outras 308 são as [302 entradas de terceiros](MOLSTAR.md) e as [seis do codificador](VIEWER.md#mol-5140--perfil-de-teste-jscss). As 25 fontes SCSS do mapa CSS coincidem também.

Para reproduzir, passar os bytes do [tarball](https://registry.npmjs.org/molstar/-/molstar-5.14.0.tgz) a `verify_molstar(archive)`. Para reconstruir cada índice de referência, selecionar os caminhos ../../src/ do mapa, retirar ../../ e procurar cada caminho na árvore do gitHead. Ordenar por caminho e concatenar em UTF-8 o identificador do blob, dois espaços, caminho e LF. Os dois SHA-256 em INDEXES foram conferidos contra a árvore. O verificador recalcula os identificadores a partir dos conteúdos publicados.

Os mapas podem ser produzidos separadamente do código executável. Fica **adiada** a aceitação do build pré-compilado até prova do produtor e dos inputs, resolução dos avisos de terceiros e avaliação dos findings da cadeia de build. A licença MIT de raiz não resolve a situação de todos os recursos. Nenhuma seleção de dados, pesos, instalação, execução ou redistribuição decorre destas comparações.

### Duas origens de x/sys na cadeia proposta de Mol*

Após verificação SRI pelo [índice](data/f01-viewer-notices.json), a leitura estática dos binários [esbuild 0.28.2](VIEWER.md#f011--componentes-nativos-do-perfil-sass-direto) encontrou 15 ocorrências de vendor/golang.org/x/sys/cpu em cada um. O [manifesto de Go 1.26.5](https://github.com/golang/go/blob/c19862e5f8415b4f24b189d065ed739517c548ba/src/vendor/modules.txt) associa esse caminho a v0.39.0. Os SHA-256 de [LICENSE](https://github.com/golang/go/blob/c19862e5f8415b4f24b189d065ed739517c548ba/src/vendor/golang.org/x/sys/LICENSE) e [PATENTS](https://github.com/golang/go/blob/c19862e5f8415b4f24b189d065ed739517c548ba/src/vendor/golang.org/x/sys/PATENTS) coincidem com os de Go no inventário nativo.

Só o binário Linux apresenta também 14 ocorrências de golang.org/x/sys/unix e uma linha de dependência Go com v0.0.0-20220715151400-c0bba94af5f8. Preservar separadamente o aviso dessa revisão indicado no inventário. A ausência da linha no Windows não prova exclusão. Estas observações dizem respeito à ferramenta de construção proposta, sem inferir inclusão no viewer ou composição integral.

## Histórico da revisão

**Revisão técnica por agente — não independente.** Atualização documental RDKit, Mol* e OpenMM em 2026-12-19; base BioLab `d55a5177e1dc614535e9bce6ff1efd18cfbe661f`, sobre a base de integração `cc6abc0e11f8d80cd6ec78fe359d5b10a47b3ff0`. Dossier central [#7](https://github.com/croquete1/BioLab-Workbench/issues/7), decisão documental anterior [#111](https://github.com/croquete1/BioLab-Workbench/pull/111). Esta análise complementa [UPSTREAMS.md](../UPSTREAMS.md) sem substituir [REVIEW.md](REVIEW.md). As wheels PyPI cp314 e os ficheiros-fonte `openmm/app/data/` da auditoria anterior foram mantidos apenas em memória. Nesta atualização, quatro arquivos `.conda` RDKit cp315, quatro OpenMM cp315 e o tarball oficial Mol* 5.14.0 foram obtidos e analisados exclusivamente em memória; não foram gravados em ficheiro, extraídos para disco, instalados, importados ou executados. Foram consultados os logs públicos dos builds conda-forge, metadados NPM/Anaconda, os locks Mol* fixados e a API OSV; não foi executado solver, build ou código de upstream. As constatações distinguem declarações, hashes recalculados, inspeção estática e logs upstream. Esta recolha documental não autoriza instalações, importações ou execuções futuras.

## Resultado de engenharia

A identidade de um release e a licença de raiz não provam, por si sós, a cadeia de build nem os direitos de todo o conteúdo redistribuído. As três distribuições continuam **não aprovadas** para integração, execução e redistribuição. A ligação entre build e publicação dos quatro arquivos OpenMM cp315 ficou documentalmente confirmada por correspondência de SHA-256 entre logs oficiais, API conda-forge e bytes recalculados em memória (4/4; sem atestação assinada). A inspeção estática confirma os payloads nativos e os 97 recursos de aplicação nos quatro arquivos, mas não fecha a dependência transitiva, a adequação a hardware, os avisos por componente ou os direitos dos recursos. No candidato RDKit conda-forge, os hashes dos dois bindings correspondem aos logs, enquanto os dois `librdkit` publicados divergem dos hashes impressos pelo build; a causa permanece sem prova. Para Mol* 5.14.0, o tarball confere com os digests NPM e o manifesto/licença correspondem ao `gitHead`; source maps mostram parte da composição do viewer e não incluem os nomes `glob`/`minimatch`. A presença dos avisos dev na cadeia CI/build foi confirmada; continuam por provar a relação exata lock→bundle, a explorabilidade desses caminhos, a inclusão no viewer, os direitos dos recursos, a proveniência assinada e o comportamento offline. A F01.1 permanece aberta.

| Candidato fixado | Evidência nova | Lacuna que altera a decisão |
|---|---|---|
| RDKit 2026.9.3 | Seis wheels PyPI têm hashes coincidentes com os logs de build; as wheels cp315 x64 têm agora inventário estático parcial de `RECORD`, licenças e imports ELF/PE; no conda-forge cp315, os dois bindings coincidem com os logs e os dois `librdkit` não | Discrepância CI→publicação nos arquivos `librdkit` sem causa conhecida; âmbito divergente BSD/MIT no pacote PyPI sem mapeamento; resolução Windows vcpkg sem baseline; código estaticamente ligado, avisos e direitos efetivos continuam por provar; a receita PyPI modifica código e as dependências runtime não estão fixadas |
| Mol* 5.14.0 | Tarball NPM verificado por SHA-1/SHA-512; `package.json` e `LICENSE` byte-exatos ao `gitHead`; viewer prebuilt e source maps estáticos inventariados. Auditoria OSV da lock v3: 835 entradas, 8 correspondências par/aviso em 9 caminhos (18 pares caminho/aviso), todos `dev`; zero em 104 pares não-dev | Tarball não inclui lock nem manifesto/attestation de build; workflow oficial no gitHead executa a árvore de ferramentas dev em PRs. Presença no build comprovada, mas explorabilidade dos caminhos vulneráveis e inclusão no viewer não demonstradas. Direitos dos recursos, divulgação de fontes e operação offline continuam por avaliar |
| OpenMM 8.6.1 | Wheels PyPI cp314 conferidas; quatro arquivos conda-forge cp315 com hash API/log/recalculado coincidente, origem ligada ao run oficial e os três textos de licença incluídos idênticos à origem fixada | Não há wheel PyPI estável cp315; a ligação documental conda não é atestação assinada. Fecho transitivo, compatibilidade efetiva com hardware e direitos dos recursos científicos continuam por provar; os 13 PDB não estão mapeados a entradas do arquivo wwPDB |

## 1. RDKit: cadeia de origem e dependências nativas

### Receita do empacotador correspondente à versão

A pesquisa de commits do empacotador `kuelumbus/rdkit-pypi` encontrou [555c515cc082c6e48460b0215047f990d90ab449](https://github.com/kuelumbus/rdkit-pypi/commit/555c515cc082c6e48460b0215047f990d90ab449), de 2026-11-30, que altera a tag de origem para `Release_2026_09_3`. O commit indica skip CI. O build relevante foi localizado antes do merge: [PR #174 do empacotador](https://github.com/kuelumbus/rdkit-pypi/pull/174), HEAD `7740f183898c8bf3b2f6fa758fba326a1c2c61b2`, run [45970542734](https://github.com/kuelumbus/rdkit-pypi/actions/runs/45970542734) de 2026-11-27, com checkout do merge de teste `245e983778c3b9d8c0f647be1abaaade23b4acab`. Compararam-se os blobs de setup.py, conanfile.py, vcpkg.json, pyproject.toml e .github/workflows/wheels.yml nesse checkout com os do commit integrado: 5/5 iguais. O [registo PyPI da versão](https://pypi.org/project/rdkit/2026.9.3/#files) publica os seis ficheiros abaixo em 2026-11-30. Os digests finais do cibuildwheel nos logs coincidem com os do registo para os seis; não se confundem com o hash do ZIP de artefactos do GitHub nem com o hash de uma wheel antes de repair. O registo não apresenta atestações de proveniência para estes ficheiros. A correspondência entre fontes públicas é evidência documental forte do build, não autenticação independente nem verificação local dos bytes.

| Documento no commit do empacotador | Blob Git | Evidência nova |
|---|---|---|
| [setup.py](https://github.com/kuelumbus/rdkit-pypi/blob/555c515cc082c6e48460b0215047f990d90ab449/setup.py) | aeaeeb15cd6e7aa8d4108be51a30bdb402d9e5e4 | Clona a tag RDKit e tenta duas substituições sem efeito textual nesta versão. Configura visibilidade de símbolos, usa Boost 1.85.0 e recolhe bibliotecas nativas. A tag oficial isolada não representa toda a fonte compilada. |
| [conanfile.py](https://github.com/kuelumbus/rdkit-pypi/blob/555c515cc082c6e48460b0215047f990d90ab449/conanfile.py) | 8db51cecf26f6ae1bee418a22ccd21c64540121e | Boost 1.85.0 em receita modificada chris/mod_boost; expat 2.7.5 declarado. Para Linux/macOS nas condições do manifesto, pixman 0.43.4, Cairo 1.18.0, libpng 1.6.43, Fontconfig 2.15.0 e FreeType 2.13.2. Não é a resolução transitiva nem prova das versões ligadas. |
| [vcpkg.json](https://github.com/kuelumbus/rdkit-pypi/blob/555c515cc082c6e48460b0215047f990d90ab449/vcpkg.json) | 2f5f9dda649b716655f036bbfede680782780cf2 | Cairo e FreeType para Windows, sem versão/baseline neste manifesto. Não permite atribuir as versões das DLLs apenas a este ficheiro. |
| [pyproject.toml](https://github.com/kuelumbus/rdkit-pypi/blob/555c515cc082c6e48460b0215047f990d90ab449/pyproject.toml) | 0da8d792ba272b222070f1503d120bafa0cdc85d | Imagem manylinux com tag latest, atualização de pacotes do SO, várias dependências de build sem versão fixa; repair Linux auditwheel e Windows delvewheel com diretórios adicionais de bibliotecas. Os dois binários têm cadeias distintas. |

### Correspondência documental do build com a publicação

| ABI / plataforma x64 | Job original (2026-11-27) | SHA-256 final no log e no PyPI |
|---|---|---|
| cp313 / Windows | [140409611606](https://github.com/kuelumbus/rdkit-pypi/actions/runs/45970542734/job/140409611606) | `2d7fe9740b39b784e30b32637dc0da312d4c2e3ce26118db9e49ef1bf1cd30e4` |
| cp313 / manylinux_2_28 | [140409611779](https://github.com/kuelumbus/rdkit-pypi/actions/runs/45970542734/job/140409611779) | `12543fa43e5aba0188e6bce9275cc9230cc93894fc161de6c50f5d7f31260a8d` |
| cp314 / Windows | [140409611121](https://github.com/kuelumbus/rdkit-pypi/actions/runs/45970542734/job/140409611121) | `6741ffa134d2b7b43bda3ce56d42bb70dfca4583ba535757c7922da43e597713` |
| cp314 / manylinux_2_28 | [140409611718](https://github.com/kuelumbus/rdkit-pypi/actions/runs/45970542734/job/140409611718) | `da6635735c00cb015f373cbdeedc6e7075163d0555823db37948f1d347267c53` |
| cp315 / Windows | [140409611473](https://github.com/kuelumbus/rdkit-pypi/actions/runs/45970542734/job/140409611473) | `7cfd04e1a7460bd74e83f9cce2f2e3f50512f2975a4c76c9c706abc2c6830871` |
| cp315 / manylinux_2_28 | [140409611486](https://github.com/kuelumbus/rdkit-pypi/actions/runs/45970542734/job/140409611486) | `fe1be414fb8fe5854e073f9a79898fcae69cca53f5e832f645e193cdee3b75e5` |

**Resultado: 6/6 correspondências.** Os seis jobs upstream foram concluídos com sucesso. Estes resultados históricos não são smoke tests BioLab, não comprovam execução isolada na máquina do proprietário e não devem ser usados para encerrar F01.2. Preservam-se IDs, SHA e datas porque logs e artefactos upstream podem expirar.

### Resolução observada no build (não SBOM da wheel)

Os logs dos dois jobs cp313 contêm o grafo Conan e, no Windows, a resolução vcpkg; os jobs cp314/cp315 Windows repetem as nove versões vcpkg abaixo. As versões são de dependências preparadas para o build, não prova de que cada biblioteca foi incorporada ou ligada a um determinado módulo. Os sufixos #n em vcpkg são revisões de port.

**Limite de fixação vcpkg:** no commit do empacotador `555c515cc082c6e48460b0215047f990d90ab449`, `vcpkg.json` contém apenas as dependências `cairo` e `freetype`, sem `builtin-baseline`, restrições de versão ou overrides; não existe `vcpkg-configuration.json`. O workflow executa `vcpkg --triplet x64-windows install` num runner `windows-2022` e não fixa a revisão da ferramenta, imagem ou actions usadas. Os logs provam as versões observadas nos runs consultados, mas não congelam as versões que outra execução resolverá. A referência oficial do vcpkg explica que, sem registry nem `builtin-baseline`, a instalação segue o algoritmo classic e ignora informação de versionamento ([referência de versionamento](https://learn.microsoft.com/en-us/vcpkg/users/versioning); [referência de `vcpkg.json`](https://learn.microsoft.com/en-us/vcpkg/reference/vcpkg-json)).

Os jobs Windows [cp315](https://github.com/kuelumbus/rdkit-pypi/actions/runs/45970542734/job/140409611473) e [cp313](https://github.com/kuelumbus/rdkit-pypi/actions/runs/45970542734/job/140409611606) registaram os mesmos pins de port, mas fingerprints ABI distintos para zlib (`c1a0a430eae15fb6ac62f4c046732a66bd12248f912589fd28b2aa686249cd17` vs `7832eaef63f4e94faa7b1aee9375418dc9e2c78e06c25222548caa6c1cf1b56f`) e libpng (`72478897e982455b0f07b00d48ea236cde236bb27ca537e1996b865a80e0a1b4` vs `5f7aa128e126cbdacff4da01de5171af3a4bfae922f1f3e87e546fd344ca3349`). Um fingerprint ABI é uma chave de build/cache, não um hash do conteúdo do pacote nem prova de defeito; a diferença confirma que as etiquetas de versão, por si sós, não identificam todos os inputs do build.

**Risco do workflow:** o ficheiro [wheels.yml no commit fixado](https://github.com/kuelumbus/rdkit-pypi/blob/555c515cc082c6e48460b0215047f990d90ab449/.github/workflows/wheels.yml) declara `permissions: contents: write` no nível do workflow e disponibiliza `GITHUB_TOKEN` no ambiente do job enquanto constrói código em eventos `pull_request`. O token efetivo depende do evento e das definições do repositório: o GitHub aplica read-only por defeito a PRs de forks, pelo que a configuração estática não prova que esses jobs receberam escrita ([documentação de eventos e permissões](https://docs.github.com/en/actions/reference/workflows-and-actions/events-that-trigger-workflows#workflows-in-forked-repositories)). A declaração ampla e a exposição do token justificam revisão de least privilege; não há evidência de exploração. Nos ficheiros e registos consultados não foi localizada atestação assinada que ligue independentemente estas wheels ao build.

| Família | Windows vcpkg | Linux Conan cp313 |
|---|---|---|
| Brotli | 1.2.1 | 1.2.1 |
| bzip2 | 1.0.8#6 | 1.0.8 |
| Cairo | 1.18.6 | 1.18.0 |
| Expat | 2.10.0 | 2.7.5 |
| Fontconfig | 2.17.1#2 | 2.15.0 |
| FreeType | 2.15.0 | 2.13.2 |
| libpng | 1.6.59#1 | 1.6.43 |
| pixman | 0.46.4#1 | 0.43.4 |
| zlib | 1.4 | 1.4 |

Boost 1.85.0, receita modificada, surge em ambos os grafos Conan cp313 com revisões distintas: Windows `0b626d622d2331ec64898b08eaaadd23`, Linux `e4d0f8905e87fdeb06b6ceb14981a808`. O grafo Conan Windows inclui também Expat 2.7.5, bzip2 1.0.8 e zlib 1.4, ao mesmo tempo que o vcpkg resolve a sua própria cadeia. A discrepância anterior Expat 2.7.5/2.10.0 está portanto explicada na resolução do build; a wheel Windows cp313 observada anteriormente declarou 2.10.0 na DLL. Ainda não está provada a ligação efetiva de cada biblioteca nem se existem duas cópias de código nas wheels. As versões Linux não são atribuídas às DLLs Windows. O log Linux cp313 também regista uma tentativa de download zlib com hash divergente; o job termina com sucesso, mas esta observação exige confirmar a origem final e o digest efetivamente aceite antes de declarar build reproduzível. Não inferir adulteração a partir de uma tentativa falhada.

A cadeia de evidência passa agora de candidato por versão para build identificado com correspondência de hash. Mantêm-se pendentes os avisos aplicáveis às versões efetivamente incorporadas, os termos Microsoft, as alterações locais a RDKit, a composição por artefacto e a auditoria de vulnerabilidades.

### Mapa de licenças a confirmar por biblioteca

O mapa abaixo liga as famílias de bibliotecas identificadas no inventário anterior às fontes primárias. É uma **triagem**, não uma SBOM ou afirmação sobre todas as licenças das versões compiladas. Quando a versão não está ligada ao binário, os documentos de referência não permitem declarar conformidade.

| Família observada | Fonte primária / referência de licença | Prova residual |
|---|---|---|
| Boost (várias bibliotecas) | [Boost Software License](https://www.boost.org/users/license.html), versão 1.0; versão 1.85.0 na receita | Associar a receita modificada e bibliotecas compiladas às licenças e avisos efetivos; não assumir que todos os recursos incorporados se limitam à licença principal |
| Cairo | [Cairo](https://cairo.freedesktop.org/), escolha LGPL-2.1 ou MPL-1.1 declarada pelo projeto | Identificar versão, arquivos efetivamente ligados, opção de licença e obrigações de redistribuição |
| FreeType | [FreeType Licenses](https://freetype.org/license), FTL ou GPLv2 conforme os termos | Confirmar versão, opção e componentes de terceiros; preservar avisos |
| Brotli | [LICENSE oficial](https://github.com/google/brotli/blob/master/LICENSE), MIT | Identificar versão de brotlicommon/brotlidec e texto dessa versão |
| bzip2 | [Projeto oficial](https://sourceware.org/bzip2/), licença de estilo BSD | Fixar versão, texto e avisos aplicáveis |
| Expat | [COPYING oficial](https://github.com/libexpat/libexpat/blob/master/COPYING), MIT | Resolver discrepância de versão e auditar a versão efetivamente usada |
| zlib | [Licença oficial](https://zlib.net/zlib_license.html) | Vincular versão observada e origem ao binário |
| libpng | [Fontes oficiais por versão](https://www.libpng.org/pub/png/pngcode.html) | Obter texto aplicável à versão ligada, não o de outra release |
| Fontconfig | [Projeto oficial](https://www.freedesktop.org/projects/fontconfig/) | Versão, licença específica e dependências/fontes incorporadas ainda não vinculadas |
| pixman | Família identificada no inventário anterior e na receita Conan | Texto primário aplicável à versão Windows não confirmado; manter pendência |
| Microsoft VC Runtime (msvcp140) | [Microsoft: redistribuição Visual C++](https://learn.microsoft.com/en-us/cpp/windows/redistributing-visual-cpp-files), [REDIST Visual Studio 2022](https://learn.microsoft.com/en-us/visualstudio/releases/2022/redistribution) e [FAQ de versões MSVC/Runtime](https://learn.microsoft.com/en-us/lifecycle/faq/visual-c-faq) | A DLL da wheel declara FileVersion 14.44.35230.0. A FAQ associa a família 14.44 ao V143/Visual Studio 2022 v17.14, e lista 14.44.35211 como a versão de runtime aí fornecida; isto não identifica a origem nem os bytes da DLL 14.44.35230. O REDIST permite copiar ficheiros de `VC\redist` sem modificação apenas sob os termos e a licença válidos aplicáveis. Faltam a origem exata, comparação por hash com o ficheiro permitido e prova dos termos/direitos do distribuidor. |

### Textos de licença fixados por versão e revisão

Consulta dos documentos originais por tag, resolvida para SHA completo. Os textos das dependências nativas observadas nas wheels RDKit cp315 estão reunidos em [NOTICES.md](NOTICES.md#rdkit--textos-de-licença-das-dependências-nativas-observadas), com os bytes completos, hashes e revisões fixadas. O texto upstream não prova, por si só, a composição dos binários reparados, qual opção de licença o build escolheu ou que avisos foram efetivamente incluídos.

| Família/versão observada no build | Texto primário na revisão fixada | Blob Git | Termos principais declarados |
|---|---|---|---|
| libpng 1.6.43 | [LICENSE](https://github.com/pnggroup/libpng/blob/ed217e3e601d8e462f7fd1e04bed43ac42212429/LICENSE) | 25f298f0fcfd8757bbd9a6386d8fcb2d644cfce9 | PNG Reference Library License v2 |
| libpng 1.6.59 | [LICENSE](https://github.com/pnggroup/libpng/blob/cd952f49f95bb27154ae77dbb103032d95f6e580/LICENSE) | 1b765ae9f96abea77d3d9a88c543e3b5f4725813 | PNG Reference Library License v2 |
| Expat 2.7.5 | [COPYING](https://github.com/libexpat/libexpat/blob/f31adfd584b7f6c50bbf4d22eb928538ffc9145a/expat/COPYING) | c6d184a8aae845ce7bf4d195b214d8244d457f8f | MIT |
| Expat 2.10.0 | [COPYING](https://github.com/libexpat/libexpat/blob/a70841d9ffa64ddde29ab824ed6305035ebe4c47/expat/COPYING) | c6d184a8aae845ce7bf4d195b214d8244d457f8f | MIT; mesmo blob da versão 2.7.5 |
| Brotli 1.2.1 | [LICENSE](https://github.com/google/brotli/blob/db24a98aed38a16de78cc05ca15cdd8dc2a0d92d/LICENSE) | 33b7cdd2dbaeddce1e35aa1a13f63d71154dc42f | MIT |
| zlib 1.4 | [README, Copyright notice](https://github.com/madler/zlib/blob/99623ef7097352da7993ba614161fd6a311e046e/README) | 265c8b47d316c409ab970894c3c94f40796a2001 | Zlib; preservar as condições de origem, alterações e avisos |

O log Windows cp313 (job 140409611606, 09:09:31 UTC de 2026-11-27) regista ainda a instalação de ficheiros copyright pelos ports e um conjunto agregado de expressões SPDX, incluindo FTL ou GPL-2.0-or-later, LGPL-2.1-only ou MPL-1.1, GPL-3.0-or-later, MIT, Zlib, bzip2-1.0.6 e libpng-2.0. O resumo inclui ferramentas de build; **não atribuir uma licença desse conjunto a uma DLL por associação**, nem interpretar GPL-3.0-or-later como prova de ligação à wheel. Os textos de origem agora fixados em [NOTICES.md](NOTICES.md#rdkit--textos-de-licença-das-dependências-nativas-observadas) não alteram esse limite: o ficheiro do ambiente de build não é o aviso da wheel redistribuída. Permanecem por provar composição, seleção da opção de licença em Cairo/FreeType, direitos de alterações Boost, aplicabilidade dos avisos agregados e os termos Microsoft para o produtor/distribuidor concretos.

### Triagem de segurança por versão observada (2026-12-15)

| Componente e versão no grafo de build | Aviso e fronteira corrigida | Decisão documental |
|---|---|---|
| libpng Linux 1.6.43 (Conan) | [Avisos oficiais libpng](https://www.libpng.org/pub/png/libpng.html), incluindo CVE-2025-64720 e CVE-2025-65018 (corrigidos em 1.6.51), CVE-2025-66293 (1.6.52), CVE-2026-33416 (1.6.56) | Versão observada abrangida; não aceitar o grafo como atualizado. Confirmar presença, ligação e correções aplicadas à distribuição efetiva. |
| libpng Linux 1.6.43 / Windows vcpkg 1.6.59 | [GHSA-qvg3-h654-xq3j / CVE-2026-46675](https://github.com/pnggroup/libpng/security/advisories/GHSA-qvg3-h654-xq3j), publicado 2026-09-29, afeta 1.6.0–1.6.58; corrigido em 1.6.59 | Linux abrangido pelo intervalo. O DLL `libpng16` da wheel Windows contém a string `libpng version 1.6.59`, consistente com o grafo de build; não tem recurso `VERSIONINFO` e a string não autentica o código nem exclui outra cópia. |
| Expat 2.7.5 (Conan Linux e Windows) | [CVE-2026-56132](https://github.com/advisories/GHSA-425r-vwq2-26qv), anterior a 2.8.2; [changelog Expat 2.8.5 fixado](https://github.com/libexpat/libexpat/blob/4b3f0b06f39fb5529cead381694f8929901bc273/expat/Changes) documenta correções adicionais nas versões 2.8.2–2.8.5 | A wheel Windows cp315 contém `libexpat` com `VERSIONINFO` 2.10.0.0, fora deste intervalo; a cadeia de build Conan Windows também contém 2.7.5, sem prova de que código dessa versão esteja ausente ou presente na wheel. Linux não declara `libexpat` em `DT_NEEDED`; ligação estática permanece possível. |

A evidência anterior de UPSTREAMS.md identificou no Linux cp313 as sete bibliotecas Boost embutidas; não identificou libpng ou Expat como bibliotecas separadas embutidas nessa wheel. Não é lícito inferir a ausência ou presença de código estaticamente ligado só a partir dos nomes de ficheiros. Os avisos acima são correspondências de **versões de build**, não provas de explorabilidade em RDKit ou no BioLab. Não foram efetuados testes de exploração. As versões Windows distintas não herdam automaticamente a conclusão Linux. Não se atribui CVE-2025-27363 a FreeType 2.13.2 apenas por a correção de algumas distribuições ter sido publicada em 2.13.3: confirmar primeiro o intervalo do aviso e os patches efetivos.

Não há revisão completa de CVEs para qualquer uma das wheels: bibliotecas nativas e dependências Python numpy/Pillow ainda não têm resolução efetiva integral por SO. A estratégia de correção proposta é selecionar uma distribuição com composição verificável e correções de segurança demonstradas, sem substituir DLLs ou bibliotecas do upstream por conta própria. As versões corrigidas acima são limites dos avisos específicos, não pins aprovados nem uma proposta de downgrade. A aceitação de uma alternativa requer nova correspondência de hashes, inventário, avisos e testes autorizados.

**Proposta R1 revista (não aprovada):** priorizar a comparação documental entre as wheels PyPI RDKit já fixadas e os pacotes conda-forge `2026.09.3` para CPython 3.15. Os metadados publicados identificam os bindings e pins exatos do núcleo; a divergência `run_exports` é um finding de build downstream, não uma falha de instalação demonstrada. A comparação não pode recomendar o pacote nativo enquanto os hashes `librdkit` publicados divergirem dos hashes do build e a causa permanecer sem prova. Além disso, deve resolver composição binária e fecho transitivo por SO, avisos aplicáveis, licenças e direitos antes de qualquer seleção. Não adotar nenhuma distribuição nem declarar instalação reproduzível. Esta prioridade não autoriza solver, download, instalação ou execução.

### Inventário estático das wheels PyPI CPython 3.15 x64 — 2026-12-20

As duas wheels oficiais foram consultadas por HTTPS e mantidas apenas em memória. A análise usou a biblioteca padrão de Python 3.14.4, sem instalar módulos nem gravar ou extrair ficheiros. O tamanho e SHA-256 recalculado coincidem com os metadados do [PyPI RDKit 2026.9.3](https://pypi.org/project/rdkit/2026.9.3/#files) e com os hashes finais dos jobs cp315 já identificados no run [45970542734](https://github.com/kuelumbus/rdkit-pypi/actions/runs/45970542734). O conteúdo de `RECORD` foi conferido contra cada ficheiro, incluindo digest SHA-256 e tamanho; a linha do próprio `RECORD` não tem digest, conforme o formato wheel. As entradas de diretório ZIP foram excluídas dessa comparação.

| Artefacto | Bytes / SHA-256 | `RECORD` | Objetos nativos e imports estáticos |
|---|---|---|---|
| Linux x64 [`cp315-cp315-manylinux_2_28`](https://github.com/kuelumbus/rdkit-pypi/actions/runs/45970542734/job/140409611486) | 29 677 225 / `fe1be414fb8fe5854e073f9a79898fcae69cca53f5e832f645e193cdee3b75e5` | 946 ficheiros listados; 945 ficheiros com hash/tamanho confirmados; sem ficheiros regulares em falta ou não listados | 149 ELF: 63 extensões Python e 86 bibliotecas de suporte; as 86 são alcançáveis pelas tabelas `DT_NEEDED` das extensões. Sete Boost 1.85.0 em bibliotecas partilhadas; nove imports externos de runtime Linux (`glibc`, `libstdc++`, loader e interfaces do SO). |
| Windows x64 [`cp315-cp315-win_amd64`](https://github.com/kuelumbus/rdkit-pypi/actions/runs/45970542734/job/140409611473) | 26 037 419 / `7cfd04e1a7460bd74e83f9cce2f2e3f50512f2975a4c76c9c706abc2c6830871` | 950 ficheiros listados; 949 ficheiros com hash/tamanho confirmados; sem ficheiros regulares em falta ou não listados | 156 PE: 63 extensões Python e 93 DLLs; as 93 são alcançáveis pelas tabelas de imports. Os DLLs incluem 14 payloads de famílias externas (Boost, Brotli, bzip2, Cairo, Fontconfig, FreeType, Expat, libpng, zlib e pixman) e `msvcp140`; 20 imports externos correspondem a APIs do Windows, Python 3.15 e `vcruntime140`. |

As tabelas ELF `DT_NEEDED` e PE Import foram analisadas sem carregar os binários. Demonstram apenas referências estáticas declaradas nessas tabelas: não cobrem chamadas `dlopen`/`LoadLibrary`, imports PE de carregamento diferido (ver [verificação complementar](TOOLCHAIN.md#dependências-nativas-dos-candidatos-cpython-315-x64)), funcionalidades não exercitadas ou código de terceiros ligado estaticamente. A presença de 86/93 bibliotecas no arquivo e a sua alcançabilidade não constituem validação de resolução em runtime. Os DLLs externos e as versões efetivamente embutidas ainda precisam de mapeamento individual a avisos, textos aplicáveis e condições de redistribuição; as anotações de build não são uma SBOM da wheel.

#### Âmbito dos textos de licença incluídos

Nas duas wheels, `.dist-info/METADATA` declara `License: BSD-3-Clause` e apenas `License-File: LICENSE.md`. Contudo, a wheel contém dois textos distintos, ambos conferidos contra as fontes fixadas; no Windows a normalização CRLF→LF é necessária para comparar bytes de conteúdo:

O mesmo metadata declara `Requires-Dist: numpy` e `Requires-Dist: Pillow`, sem limites de versão. Isto confirma apenas as duas dependências Python diretas declaradas, não a resolução nem o fecho transitivo.

| Caminho da wheel | Texto e correspondência na origem fixada | SHA-256 no arquivo Linux / Windows | O que fica por esclarecer |
|---|---|---|---|
| `rdkit/license.txt` | BSD-3-Clause; corresponde a [`rdkit/license.txt`](https://github.com/rdkit/rdkit/blob/2b54009e0b381fa12447402412dd0701d16f8138/license.txt), blob `a44b4f5514d036de96f06f3cded34f634fd14cde`. O [`setup.py`](https://github.com/kuelumbus/rdkit-pypi/blob/555c515cc082c6e48460b0215047f990d90ab449/setup.py#L404-L419) do empacotador copia este ficheiro para a wheel e declara BSD-3-Clause. | `daeb8d194502cbcf34c05c39541a0d02be65bc9bada5b891c1974cd24e9fca30` / `781421976bdc03d5d134863035613c7e67fab4d564410d5fa49c6068559bb575` | A cópia comprova o texto da licença RDKit, não os avisos dos componentes incluídos. |
| `rdkit-2026.9.3.dist-info/licenses/LICENSE.md` | MIT; corresponde a [`LICENSE.md`](https://github.com/kuelumbus/rdkit-pypi/blob/555c515cc082c6e48460b0215047f990d90ab449/LICENSE.md), blob `7a9bc9383d5bad6aa2014c1533653ad35fc40946`, do repositório do empacotador. | `e39092217179a1f07b086c349ef4e2ef3e816742c7643dce5351e2e3b88df9d6` / `f4845fb8a7907beff122616d398e936d0ff1c7b915e173c92fa4928270b2db08` | O metadata declara BSD-3-Clause mas referencia este texto MIT; a fronteira entre a licença do empacotador e o código da wheel não é explicitada. Não escolher uma interpretação jurídica por inferência. |

O código fixado do empacotador declara BSD-3-Clause em `setup.py`, clona a tag RDKit `Release_2026_09_3` e copia a licença RDKit, enquanto a raiz do repositório do empacotador fornece o texto MIT que aparece em `License-File`. Isto explica a origem dos dois textos, mas não documenta o respetivo âmbito dentro da distribuição nem substitui um aviso de terceiros completo. O PyPI não apresenta atestação de proveniência para estes ficheiros ([estado do release](https://pypi.org/project/rdkit/2026.9.3/)).

#### Versões auto-declaradas no conteúdo das DLLs PE

Os seguintes campos `FileVersion` e strings de versão foram lidos estaticamente nas DLLs da wheel Windows cp315. São valores embutidos no próprio artefacto, não hashes/versionamento autenticados do código. As fontes de release confirmam correções para os avisos indicados, mas isto não equivale a uma auditoria integral nem exclui cópias estáticas ou carregadas dinamicamente:

| DLL da wheel | Evidência / versão embutida | Fonte primária fixada / finding de segurança conhecido |
|---|---|---|
| `libexpat-00fff34388ebeb8db402be26933b5741.dll` | `VERSIONINFO FileVersion` 2.10.0.0; string `expat_2.10.0` | [Expat 2.10.0 `Changes`](https://github.com/libexpat/libexpat/blob/a70841d9ffa64ddde29ab824ed6305035ebe4c47/expat/Changes), blob `0124f81edbdd05493b0af2183ae189052a9bab28`, lista correções para CVE-2026-113351, CVE-2026-115506, CVE-2026-117610 e CVE-2026-118370. |
| `freetype-7cdadcbe67bb08eb23ca9069c5c4d8ec.dll` | `VERSIONINFO FileVersion` 2.15.0.0 | [FreeType 2.15.0 `CHANGES`](https://github.com/freetype/freetype/blob/37515cf56ba3349656049edbed89ffc6f6466f2d/docs/CHANGES), blob `59f450b14a56c111d1a93b821e76db95a2cd053c`, regista correções de segurança incluindo CVE-2026-95512. |
| `libz-51687c8607a69e34e3be5c8a1770cbb8.dll` | `VERSIONINFO FileVersion` 1.4.0.0; strings `deflate 1.4` | [zlib 1.4 `ChangeLog`](https://github.com/madler/zlib/blob/99623ef7097352da7993ba614161fd6a311e046e/ChangeLog), blob `228a03afa1d76a84e123979e0ab3df66ccc322dd`, regista correção para CVE-2026-85091 e outras falhas. |
| `libpng16-1144afd47665e8cd96944d6b25ebb151.dll` | String `libpng version 1.6.59`; sem recurso `VERSIONINFO` | [Anúncio libpng 1.6.59](https://github.com/pnggroup/libpng/blob/v1.6.59/ANNOUNCE) e [GHSA-qvg3-h654-xq3j](https://github.com/pnggroup/libpng/security/advisories/GHSA-qvg3-h654-xq3j): release 1.6.59 corrige CVE-2026-46675. A string coincide com o build observado, mas não prova exclusividade dessa versão no artefacto. |
| `cairo-2-2c5e83b02ab678c9514a0b78e7eba4da.dll` / `pixman-1-0-262a36e896780b1a57d4afc16abd50fa.dll` | Strings `1.18.6` / `0.46.4`; sem recurso `VERSIONINFO` | Versões observadas no binário; correspondem aos pins de build descritos acima. Vulnerabilidades e textos de aviso por componente continuam por rever. |
| `bz2-c2ac7656509bbbb3d42b17ffba9adf27.dll` | String `1.0.8, 13-Jul-2019`; sem recurso `VERSIONINFO` | Identidade de versão observada no binário; o texto de licença/avisos efetivamente incluído continua por confirmar. |
| `msvcp140-19e7201c25bff372ad918022fb62814a.dll` | `VERSIONINFO FileVersion` 14.44.35230.0 | Componente Microsoft; consultar os termos de redistribuição e os limites já registados na tabela de licenças acima. |

Não foi encontrado o token de versão esperado nos DLLs Boost 1.85.0, Brotli 1.2.1 ou Fontconfig 2.17.1; para estes componentes, os valores permanecem apenas observados nos logs/manifestos de build. Nenhuma leitura demonstra ausência de código compilado estaticamente, a origem exata dos bytes ou a completude de avisos incluídos.

**Efeito na decisão R1:** as duas wheels cp315 ficam melhor inventariadas, mas a candidata PyPI continua apenas como primeiro candidato de avaliação isolada. A ambiguidade de licença, a falta de aviso por componente e de proveniência atestada, a resolução runtime não fixada (`numpy` e `Pillow`) e a possibilidade de dependências estaticamente ligadas impedem aprovar integração ou redistribuição. Não foram instaladas, importadas ou executadas.

## 2. Mol*: delimitar a distribuição ao viewer

A análise abaixo preserva a fotografia histórica Mol* 5.13.1 no commit `a4e9cc79415213263090ee47bf380d2a33e0118e`; deixou de representar a versão `latest`. Em 2026-12-19, o registo NPM indicava 5.14.0 como `latest`, publicada em 2026-12-12 e ligada ao commit `1c8f9006168ce7a4d0e4fa590a4d413ec13eead7`. A análise atual dessa versão encontra-se na secção 4. Foram lidos para a fotografia 5.13.1:

| Documento no SHA estável | Blob Git | Evidência |
|---|---|---|
| [package.json](https://github.com/molstar/molstar/blob/a4e9cc79415213263090ee47bf380d2a33e0118e/package.json) | 29273a209618a5474ed844207aa0175c8589706e | Versão 5.13.1, Node >=22, MIT, pacote inclui lib, viewer e MVS stories; binários CLI e servidores declarados. |
| [package-lock.json](https://github.com/molstar/molstar/blob/a4e9cc79415213263090ee47bf380d2a33e0118e/package-lock.json) | b6e806b431767e6df980f5bdfbe4bb92a718c340 | JSON lock v3, 826 entradas de packages incluindo a raiz. Cada entrada analisada abaixo tem versão e licença declarada; não são 825 componentes necessariamente distribuídos. |
| [scripts/build.mjs](https://github.com/molstar/molstar/blob/a4e9cc79415213263090ee47bf380d2a33e0118e/scripts/build.mjs) | 221e9130bbf1c9afb87c0a8684f3d1f85ab74c4d | esbuild agrupa aplicações individualmente, incluindo viewer, copia recursos através do plugin, usa source map por defeito e incorpora Date.now() através de uma constante de build. O caminho observado não solicita metafile. |
| [LICENSE](https://github.com/molstar/molstar/blob/a4e9cc79415213263090ee47bf380d2a33e0118e/LICENSE) | 28cd5a5a9fa4ddcf561eaab15bfcd47b0d0b71cc | MIT do projeto; não substitui avisos dos componentes incorporados. |

### Reconciliação parcial do bundle

A leitura anterior do source map indicou 77 nomes de pacotes de terceiros. O lock da release permite fixar **candidatos de versão** para sete nomes concretamente reconhecidos nessa análise. Não comprova que a instalação usada para produzir o tarball seguiu o lock, nem que a resolução de um caminho aninhado coincide com a entrada de raiz.

| Entrada node_modules no lock | Versão declarada | Licença declarada no lock |
|---|---|---|
| react | 18.3.1 | MIT |
| react-dom | 18.3.1 | MIT |
| rxjs | 7.8.2 | Apache-2.0 |
| tslib | 2.8.1 | 0BSD |
| @ungap/structured-clone | 1.3.3 | ISC |
| immutable | 5.1.9 | MIT |
| react-markdown | 10.1.0 | MIT |

O lock também distingue dependências de desenvolvimento, peers e dependências opcionais. Não usar apenas a classificação dev/runtime para determinar o conteúdo real do browser: um componente dev pode ser incorporado pelo bundler. A contagem de 77 famílias do source map e 826 entradas do lock não se pode subtrair para obter uma SBOM. O source map previamente analisado não trazia versões exatas. Recursos gráficos anteriormente identificados sem proveniência continuam fora da recomendação de redistribuição.

### Auditoria histórica do lock da release 5.13.1

A leitura programática do JSON lock v3 no blob fixado acima percorreu as 825 entradas não raiz. Todas têm campos de resolução e integridade declarados, com URL de resolução no domínio registry.npmjs.org. A distribuição dos campos de licença é: MIT 725; ISC 43; Apache-2.0 23; BSD-3-Clause 12; BlueOak-1.0.0 8; BSD-2-Clause 6; duas sem campo license; seis outras expressões individuais (Apache-2.0 AND BSD-3-Clause, Python-2.0, CC-BY-4.0, WTFPL OR MIT, 0BSD, MIT OR CC0-1.0). Total reconciliado: 825. As duas entradas sem licença declarada são `node_modules/glob2base` 0.0.12 e `node_modules/union` 0.5.0, ambas marcadas dev; ausência no lock não significa ausência de licença upstream nem comprova que não entram no bundle. Há 619 entradas marcadas dev e 87 marcadas optional (grupos não necessariamente disjuntos). Não se verificaram bytes dos tarballs nem assinaturas: campos de integridade e URLs são declarações do lock. Os identificadores de dependências devem ser reconciliados com o bundle efetivo antes de preparar avisos de redistribuição. A tentativa de recuperar o tarball npm nesta ronda foi bloqueada pelo acesso disponível, pelo que a análise anterior do source map não foi repetida.

### Resolução das duas omissões de licença do lock

| Entrada em falta | Fonte primária da versão exata | Blob do texto | Resultado |
|---|---|---|---|
| glob2base 0.0.12 | [LICENSE em d3fadacea](https://github.com/yocontra/glob2base/blob/d3fadacea415f4676fd431c90cd2205a2f1e6b26/LICENSE), tag v0.0.12; package.json confirma versão e campo histórico licenses | 7cbe012c64573df69f4f24c943a6e9d79b175802 | MIT; dependência direta de cpx2 9.0.0 (dev) |
| union 0.5.0 | [LICENSE em b69c2c0e](https://github.com/flatiron/union/blob/b69c2c0eb95d48b49e72182e53c1788efa195cc0/LICENSE), tag 0.5.0; package.json confirma versão | b7e5560d77ff8111df561af239c451f89d2bc371 | MIT; dependência direta de http-server 14.1.1 (dev) |

Resultado: os dois campos omitidos têm agora evidência primária de licença no código-fonte das versões fixadas. Assim, 825/825 entradas têm uma declaração no lock ou referência documental de licença para a omissão; 823 são apenas declarações do lock, não licenças de tarballs individualmente verificadas. Não substituir o lock upstream nem afirmar que o conteúdo do bundle está auditado. Se os componentes forem efetivamente distribuídos, verificar os avisos dos tarballs exatos e preservar os copyrights aplicáveis.

### Triagem histórica de quatro avisos na resolução npm 5.13.1

Foram selecionados quatro avisos concretos de componentes observados no lock e lidos os registos OSV do [GitHub Advisory Database fixado](https://github.com/github/advisory-database/tree/01d7863d9cdfb37342625aa59b0aedbb68bd0546). Em JavaScript, percorreu-se o objeto packages das 825 entradas não raiz e comparou-se o nome canónico de cada caminho com package.name de cada aviso npm, rejeitando avisos retirados. Para os intervalos selecionados (exatamente introduced/fixed e versões x.y.z numéricas), compararam-se os três componentes numericamente: introduced inclusivo, fixed exclusivo, união de intervalos. Sem instalar npm, correr código de dependências ou transmitir o lock a terceiros. Resultado: **7 pares entrada/aviso, 5 caminhos únicos, 4 avisos**.

| Caminho no lock (prefixo node_modules/) | Versão | Aviso | Fronteira corrigida do intervalo observado |
|---|---|---|---|
| glob | 13.0.6 | [GHSA-3g3m-2fjr-6pw4](https://github.com/advisories/GHSA-3g3m-2fjr-6pw4) | 13.0.7; existe também intervalo 14.0.0–antes de 14.0.2 |
| test-exclude/node_modules/glob | 10.5.0 | GHSA-3g3m-2fjr-6pw4 | 13.0.7 |
| minimatch | 10.2.5 | [GHSA-g3hv-75wg-m249](https://github.com/advisories/GHSA-g3hv-75wg-m249) | 11.0.1 |
| test-exclude/node_modules/glob/node_modules/minimatch | 9.0.9 | GHSA-g3hv-75wg-m249 | 11.0.1 |
| minimatch | 10.2.5 | [GHSA-c859-jr93-m5j4](https://github.com/advisories/GHSA-c859-jr93-m5j4) | 11.0.8 |
| test-exclude/node_modules/glob/node_modules/minimatch | 9.0.9 | GHSA-c859-jr93-m5j4 | 11.0.8 |
| qs | 6.16.0 | [GHSA-6pq8-jhm2-2vcw](https://github.com/advisories/GHSA-6pq8-jhm2-2vcw) | 6.16.1 |

Os registos fixados são de 2026/10 (GHSA-3g3m, blob 2ce069dc44f48b2a5db05012b03a1e195fdbb752; GHSA-g3hv, 6c3b72e683ced5fccd22a50d88624335d840be1b; GHSA-6pq8, 62078f0a8f3edad59a11787c4fbc972a8a91eecf) e 2026/12 (GHSA-c859, 54005aa39611fd819ea6e23e5615df2de1ddc378). O primeiro glob tem vários consumidores de desenvolvimento (Jest, cpx2); o glob aninhado é de test-exclude. As quatro entradas glob/minimatch são dev. A entrada qs é não-dev, utilizada nas cadeias declaradas de express e union; não está comprovada a presença/utilização no viewer offline. Estes avisos exigem verificação da composição real e da árvore de build. A alteração major de glob/minimatch pode quebrar consumidores; não forçar overrides nem declarar que uma fronteira de um aviso resolve os demais. Para um build futuro aprovado, exigir que o inventário resolvido completo não contenha estas versões afetadas ou que a não aplicabilidade específica seja comprovada e revista; substituir/atualizar consumidores quando necessário, com regressões. Para um bundle publicado, confirmar presença e uso dos componentes antes de atribuir risco de runtime.

**Limite desta fotografia histórica:** foram avaliados quatro avisos contra as 825 entradas de 5.13.1, não todos os avisos. A auditoria mais abrangente da lock 5.14.0 está na secção 4 e também não prova a composição do bundle. Estes resultados de 5.13.1 não devem ser usados para decidir sobre a release atual.

### Escolha técnica proposta

| Alternativa | Vantagem | Limitação |
|---|---|---|
| Consumir o bundle publicado, com avisos próprios completos | Menor custo de manutenção e preservação do artefacto original | Precisa de provar a relação com o lock, componentes, licenças e recursos efetivamente distribuídos; o inventário anterior não é suficiente |
| Build local do viewer a partir do commit estável | Permite produzir inventário de entradas efetivamente ligadas e delimitar os recursos a distribuir | Exige aprovação específica, ambiente isolado e resolução de dependências verificadas; timestamp variável impede prometer reprodução byte a byte sem controlar essa fonte de variação; a fonte continua externa |

**Recomendação histórica de 5.13.1 — substituída:** os sete pares/aviso aqui descritos não são a triagem atual. A proposta vigente para Mol* está na secção 4 e usa a release publicada 5.14.0 e a consulta OSV de 2026-12-19.

## 3. OpenMM: proveniência parcial, dependências diretas e direitos dos recursos

**Revisão técnica por agente — não independente; 2026-12-19.** A referência de origem é OpenMM 8.6.1, commit `b399af4725573963b46d6c1083fdcf7a37615857`. O [registo PyPI 8.6.1](https://pypi.org/project/OpenMM/8.6.1/) disponibiliza wheels Windows e Linux x64 para CPython 3.14, sem wheel estável cp315:

| Plataforma | Ficheiro | Tamanho | SHA-256 recalculado e publicado |
|---|---|---:|---|
| Windows x64 | `openmm-8.6.1-cp314-cp314-win_amd64.whl` | 13 166 129 bytes | `291e40e9977e4c02c116d91d6dae586a8668135f3dece50a682c47b129b2cc8c` |
| Linux x64 | `openmm-8.6.1-cp314-cp314-manylinux_2_34_x86_64.whl` | 14 413 401 bytes | `85fa5b75a16f57b3a6d98341653071f0fce1ae7b0864d99e4b0b6daf36aa1ae2` |

Em Windows com Python 3.14.4, os bytes foram obtidos pelos URLs do JSON oficial PyPI e o tamanho e SHA-256 recalculados coincidiram com os valores da API. Os valores anteriormente associados às duas plataformas estavam errados: `b32f55a3f2c3285208c3b360b7fd3dd5dbb23a6c7fc8688bc6d6e250e1a60999` é do wheel macOS universal2 cp314; `cbf75e64bc1350857c07c67bad71264fb270a15ed8ee7fa59ba0bd106af32589` é do wheel Linux aarch64 cp312. A correspondência verifica os bytes contra o digest publicado pelo mesmo registo; não autentica o publicador nem liga o ficheiro a um run de build.

### Origem do build: receita e run conhecidos, ligação ao artefacto em falta

O repositório separado [openmm/openmm-build-wheels](https://github.com/openmm/openmm-build-wheels) contém o workflow [BuildWheels.yml fixado no commit `944f549a9329f57526319ed33977ccb1038c7546`](https://github.com/openmm/openmm-build-wheels/blob/944f549a9329f57526319ed33977ccb1038c7546/.github/workflows/BuildWheels.yml), blob `178256f67ee85a7f29223a84d5766b7bcf408934`. A receita define `GIT_REVISION: b399af4`, correspondente ao prefixo do commit 8.6.1, aplica patches do empacotador e constrói as wheels. O [run push 34641875867](https://github.com/openmm/openmm-build-wheels/actions/runs/34641875867), de 2026-09-11, terminou com sucesso; passaram o job Linux CPython 3.14 x86 (103403354386) e os dois jobs Windows CPython 3.14 x86 (103403354410 e 103403354493). O workflow configura retenção de artefactos por 10 dias. A API já não lista artefactos para esse run e o log consultado do job Windows 103403354410 responde HTTP 410. O [README do empacotador no mesmo commit](https://github.com/openmm/openmm-build-wheels/blob/944f549a9329f57526319ed33977ccb1038c7546/README.md) descreve a transferência manual dos artefactos e a publicação posterior com Twine.

O registo PyPI classifica os dois wheels x64 como “Without provenance”. A combinação do commit de origem, workflow, run bem-sucedido e instrução de publicação documenta uma cadeia plausível até ao PyPI, mas a API não lista artefactos e o log consultado expirou; não existe atestação que ligue os SHA-256 recalculados ao run. Estado: `BUILD_TRACE_DOCUMENTED` e `ARTIFACT_TO_BUILD_LINK_BLOCKED`; não inferir erro nem integridade do build a partir da falta de atestação.

### Conteúdo nativo e imports diretos

A leitura estática em memória encontrou 571 membros ZIP (536 ficheiros) no wheel Linux e 566 membros (532 ficheiros) no Windows. Cada wheel tem 16 ficheiros nativos. Os 16 incluem o núcleo OpenMM, extensões Python, plugins CPU, Reference e OpenCL; não incluem plugins CUDA ou HIP. Os extras CUDA/HIP declarados no `METADATA` são dependências opcionais separadas, não prova de que esses plugins estejam dentro destes wheels.

Foram lidas as entradas `DT_NEEDED` ELF e as tabelas normais e delay-load PE dos 32 ficheiros nativos. Não houve erro de parsing nem imports PE delay-load. Os imports OpenMM apontam para bibliotecas que estão dentro do próprio wheel. Fora do wheel, Linux referencia `libOpenCL.so.1`; Windows referencia `OpenCL.dll`, `python314.dll` e o runtime MSVC (`msvcp140.dll`, `vcruntime140.dll` e `vcruntime140_1.dll`), além de DLLs do sistema operativo. O loader/driver OpenCL e os runtimes do sistema não são fornecidos por estes arquivos. Este inventário cobre imports diretos declarados nas tabelas lidas; não resolve recursivamente o fecho do sistema, drivers, bibliotecas ligadas estaticamente ou carregamentos dinâmicos em runtime. Não houve importação nem execução das extensões.

O `METADATA` declara `License: Python Software Foundation License (BSD-like)`, dependência base `numpy` sem pin de versão e extras CUDA/HIP. Os wheels não contêm membro de caminho `LICENSE` ou `NOTICE`. O [`setup.py` na origem fixada](https://github.com/openmm/openmm/blob/b399af4725573963b46d6c1083fdcf7a37615857/wrappers/python/setup.py) tem o mesmo campo de metadados; a [documentação de licenças da origem](https://github.com/openmm/openmm/blob/b399af4725573963b46d6c1083fdcf7a37615857/docs-source/licenses/Licenses.txt) distingue MIT para a API, Reference, CPU e camada de aplicação, LGPL para CUDA/OpenCL, e licenças com avisos próprios para componentes terceiros. O pacote base inclui o plugin OpenCL; o campo PSF único e a ausência dos avisos no wheel não demonstram os direitos/obrigações de cada biblioteca incorporada.

### Recursos de aplicação: origem confirmada, direitos por recurso ainda em falta

Cada wheel contém 97 ficheiros regulares em `openmm/app/data/`: 84 XML e 13 PDB. Os 97 caminhos e conteúdos Linux coincidem byte a byte com blobs da árvore OpenMM no commit `b399af4725573963b46d6c1083fdcf7a37615857`. Os 97 ficheiros Windows coincidem com os mesmos ficheiros de origem após normalizar CRLF para LF. Isto confirma a origem do conteúdo; não determina os direitos de redistribuição.

Os XML incluem parâmetros e recursos identificados na [árvore de recursos da origem fixada](https://github.com/openmm/openmm/tree/b399af4725573963b46d6c1083fdcf7a37615857/wrappers/python/openmm/app/data/) como AmberTools, CHARMM36 e CHARMM Drude, além de entradas com referências científicas. A pesquisa dos 97 ficheiros não encontrou declarações explícitas de copyright, licença ou redistribuição. O documento upstream de licenças enumera código e bibliotecas, mas não atribui direitos a cada conjunto de parâmetros ou estrutura PDB. Correspondência com o repositório OpenMM e referência bibliográfica não substituem termos de distribuição dos conjuntos de origem. Exigir prova de direitos para cada conjunto efetivamente selecionado ou excluí-lo do âmbito redistribuído. Estado: `SOURCE_CONTENT_MATCHED`, `RESOURCE_RIGHTS_BLOCKED`.

#### Mapeamento dos marcadores de origem e cabeçalhos — 2026-12-20

Foi consultada a árvore Git completa do commit fixado e o conteúdo integral dos 84 XML, em memória, para contar os atributos `sourcePackage` e `sourcePackageVersion`; dos 13 PDB foram lidos os primeiros cinco registos. O objetivo foi contabilizar marcadores de proveniência e cabeçalhos, não inferir uma licença a partir do nome, citação ou formato.

| Marcador `sourcePackage` nos XML | Ficheiros | Valores `sourcePackageVersion` observados | Limite |
|---|---:|---|---|
| `AmberTools` | 14 | `17` (4), `17.6` (2), `22.0-py38h6177452_1` (4), `24.8` (4) | O valor `22.0-...` contém uma etiqueta de build; não é uma resolução/lock de dependências |
| `AmberTools` e `OpenMM` | 10 | `AmberTools 17` e `OpenMM 7.2` em cada ficheiro | Os dois atributos declaram fontes; não os direitos de cada modelo de solvente |
| `charmm36` | 18 | `toppar_c36_aug15.tgz` (9), `toppar_c36_jul24.tgz` (9) | Nomeia o arquivo de origem, não a licença de cada conjunto incluído |
| `drude` | 2 | `drude_toppar_2019.tgz` e `drude_toppar_2023.tgz` (um de cada) | Nomeia versões do arquivo, não os termos aplicáveis |
| Sem `sourcePackage` | 40 | — | Oito têm um elemento `<Source>` sem pacote (`amberfb15.xml`, seis XML AMOEBA e `charmm_polar_2013.xml`); 32 não têm elementos `<Source>` no ficheiro |

No total, 44/84 XML declaram pelo menos um pacote de origem; os dez XML que declaram ambos os pacotes explicam as 54 ocorrências de atributos `sourcePackage`. Oito XML têm texto `<Source>` sem pacote e 32 não têm esse elemento. O XML e a referência bibliográfica não são prova de licença.

Os primeiros cinco registos dos PDB indicam três grupos, sem licença por ficheiro: sete estruturas de lípidos (`DLPC`, `DLPE`, `DMPC`, `DOPC`, `DPPC`, `POPC`, `POPE`) trazem `REMARK` “Created with OpenMM” nas versões 7.2/7.4.1; `test.pdb` identifica “Villin N68H in explicit water” e geração por `TRJCONV`; cinco PDB de água (`spce`, `swm4ndp`, `tip3p`, `tip4pew`, `tip5p`) começam com registos de coordenadas/cristal sem atribuição visível nesses cabeçalhos. A autoria indicada para um ficheiro ou a ausência de um cabeçalho não prova titularidade nem licença.

#### Âmbito da licença CC0 do arquivo PDB — 2026-12-21

A [política de utilização wwPDB](https://www.wwpdb.org/about/usage-policies) declara que os ficheiros contidos no arquivo PDB estão disponíveis sob CC0 1.0; a [secção 5.1 do charter wwPDB](https://cdn.rcsb.org/wwpdb/img/about/2021_wwPDB_Charter_with_Appendix.pdf) define a distribuição dos conteúdos dos arquivos centrais sob essa licença. Esta evidência abrange dados do arquivo PDB identificados como tais. O inventário OpenMM fixa 13 ficheiros `.pdb`, mas não associa nenhum a um accession/entrada do arquivo, fonte arquivística e versão, nem demonstra correspondência dos bytes com esses registos. A extensão `.pdb` e a presença na árvore OpenMM, por si sós, não permitem aplicar a licença do arquivo a estes ficheiros concretos.

Até estabelecer a proveniência e os termos aplicáveis por ficheiro, manter `PDB_ARCHIVE_MAPPING_UNVERIFIED` e `RESOURCE_RIGHTS_BLOCKED` e excluir os 13 PDB de artefactos BioLab que redistribuam recursos. Isto não conclui que a licença CC0 seja inaplicável nem constitui parecer jurídico; regista que ainda falta a ligação documental. Não foram descarregados dados do arquivo PDB.

O artigo dos autores de [AmberTools (2023)](https://doi.org/10.1021/acs.jcim.3c01153) distingue o código dos force fields: declara os parâmetros Amber no domínio público e distribuídos com AmberTools, enquanto descreve o código como maioritariamente GPL, com componentes sob outros termos. No inventário XML fixado acima, 14 ficheiros declaram AmberTools sem outro pacote e 10 declaram AmberTools e OpenMM; a tabela discrimina as versões declaradas. Estes marcadores são metadados dos XML, não hashes que liguem cada parâmetro ao arquivo de origem. A afirmação pública sustenta o âmbito dos force fields Amber, mas não prova por si só os direitos de cada conteúdo XML convertido, dos componentes co-declarados OpenMM, de `amberfb15.xml` sem `sourcePackage` ou dos PDB. Não alargar os termos do código AmberTools aos dados, nem o domínio público dos force fields a todo o XML OpenMM. A proveniência e os direitos dos recursos selecionados continuam bloqueados até existir mapeamento aplicável por ficheiro.

Para CHARMM aditivo, o arquivo `toppar_c36_jul24.tgz` aparece na árvore [`mackerell-lab/charmm36-force-field`](https://github.com/mackerell-lab/charmm36-force-field/tree/e0b9105f4016308e73d694b05ffc558a9b63a1c0), blob Git `91a928cf23f811b5bb5b324f3e0cab5480d6f39c` (10 995 566 bytes), ao lado de uma [licença MIT de raiz](https://github.com/mackerell-lab/charmm36-force-field/blob/e0b9105f4016308e73d694b05ffc558a9b63a1c0/LICENSE), blob `58c608b5d53cfe671f1649eafb7b6293e33e9268`. A presença conjunta documenta uma fonte de termos para o repositório, mas não estabelece se o âmbito MIT cobre os parâmetros e todo o conteúdo do arquivo.

Para Drude, a [página oficial de MacKerell](https://mackerell.umaryland.edu/charmm_drude_ff.shtml), consultada em 2026-12-20, identifica `drude_toppar_2019.tgz` como versão anterior e `drude_toppar_2023.tgz` como release atual, incluindo ficheiros para OpenMM. Os XML `charmm_polar_2019.xml` e `charmm_polar_2023.xml` declaram, por membro, o caminho, o nome do arquivo de origem e um atributo `md5hash`; estes valores são metadados declarados, não uma verificação dos bytes do arquivo. O repositório [mackerell-lab/drude_toppar no commit `2dfd3d1bdb1f4cb6148468e4b9e4ab9254b44059`](https://github.com/mackerell-lab/drude_toppar/tree/2dfd3d1bdb1f4cb6148468e4b9e4ab9254b44059) documenta ficheiros Drude datados de julho de 2023 e contém `drude_toppar_v2023.tar.gz` (blob Git `a40e886ac6f8df94ab6c6d317444c796d343fc4e`, 1 311 189 bytes) junto da [licença MIT de raiz](https://github.com/mackerell-lab/drude_toppar/blob/2dfd3d1bdb1f4cb6148468e4b9e4ab9254b44059/LICENSE) (blob `58c608b5d53cfe671f1649eafb7b6293e33e9268`). O marcador OpenMM usa `drude_toppar_2023.tgz`, enquanto o arquivo GitHub se chama `drude_toppar_v2023.tar.gz`; a versão indicada coincide, mas a identidade dos bytes e o âmbito dos termos sobre a conversão XML não foram demonstrados. A fonte GitHub só cobre a versão 2023; não fornece prova de licença para o recurso 2019. Esta evidência reduz a lacuna de proveniência sem concluir direitos de redistribuição.

O OpenMM [`Licenses.txt`](https://github.com/openmm/openmm/blob/b399af4725573963b46d6c1083fdcf7a37615857/docs-source/licenses/Licenses.txt) não associa estes direitos aos ficheiros de dados.

O sinal de licença MIT no repositório Drude 2023 ainda não está ligado aos bytes e membros referidos pelos XML; a versão 2019, os recursos AMOEBA e os PDB continuam sem termos associados por ficheiro. Os arquivos CHARMM e Drude não foram descarregados nem comparados contra os hashes MD5 declarados nos XML; os direitos permanecem `RESOURCE_RIGHTS_BLOCKED`. Nenhum upstream foi instalado, importado ou executado.

#### Referência a Tinker nos XML AMOEBA — 2026-12-21

Na árvore OpenMM fixada, os XML AMOEBA identificam três nomes de origem: `amoebabio09.prm` em [`amoeba2009.xml`](https://github.com/openmm/openmm/blob/b399af4725573963b46d6c1083fdcf7a37615857/wrappers/python/openmm/app/data/amoeba2009.xml) e `amoeba2009_gk.xml`; `amoebapro13.prm` em [`amoeba2013.xml`](https://github.com/openmm/openmm/blob/b399af4725573963b46d6c1083fdcf7a37615857/wrappers/python/openmm/app/data/amoeba2013.xml) e `amoeba2013_gk.xml`; e `amoebabio18.prm` em [`amoeba2018.xml`](https://github.com/openmm/openmm/blob/b399af4725573963b46d6c1083fdcf7a37615857/wrappers/python/openmm/app/data/amoeba2018.xml) e `amoeba2018_gk.xml`. Estes são nomes declarados em XML convertido, sem SHA dos arquivos `.prm` nem prova de correspondência dos bytes. Além disso, [`iamoeba.xml`](https://github.com/openmm/openmm/blob/b399af4725573963b46d6c1083fdcf7a37615857/wrappers/python/openmm/app/data/iamoeba.xml) contém forças AMOEBA para água, mas não declara `<Info>`/`<Source>`; pertence ao grupo sem fonte explícita, sem alterar a contagem de 40/84 XML sem `sourcePackage`.

O [acordo de licença Tinker publicado pelo Tinker Core Development Consortium](https://dasher.wustl.edu/tinker/distribution/doc/license.pdf) concede ao licenciado uma licença não exclusiva, intransferível, não sublicenciável, revogável e não comercial, para fins académicos internos; proíbe disponibilizar o software a terceiros sem consentimento prévio escrito. O documento define termos para “Tinker Software”, mas a evidência disponível não liga o seu âmbito aos XML convertidos distribuídos por OpenMM. A coincidência dos nomes `.prm` é um sinal de proveniência e risco que exige esclarecimento; não prova, por si só, que o acordo Tinker governe cada conversão nem que a redistribuição seja proibida ou permitida.

Até existir prova primária de direitos aplicáveis, os XML AMOEBA e `iamoeba.xml` ficam fora de qualquer artefacto BioLab que redistribua recursos, e não podem ser selecionados para execução científica. O candidato R3 mantém-se limitado ao sistema sintético já documentado, sem ler ou redistribuir os 97 recursos; isto não autoriza smoke tests upstream nem altera a decisão de distribuição. Estado: `AMOEBA_SOURCE_NAMES_IDENTIFIED`, `TINKER_LICENSE_SCOPE_UNRESOLVED`, `RESOURCE_RIGHTS_BLOCKED`.

### Compatibilidade e decisão documental R3 — estado atualizado em 2026-12-19

A release estável PyPI 8.6.1 continua sem wheel CPython 3.15. A [PR #187 do feedstock conda-forge](https://github.com/conda-forge/openmm-feedstock/pull/187) foi integrada no commit `1ad7774bf5f7c11690c1d0c242dde07f2d90db9f`, com a receita de [OpenMM 8.6.1](https://github.com/conda-forge/openmm-feedstock/blob/1ad7774bf5f7c11690c1d0c242dde07f2d90db9f/recipe/meta.yaml) a fixar `git_rev: b399af4`. O [run oficial 43277925604](https://github.com/conda-forge/openmm-feedstock/actions/runs/43277925604) foi executado a partir desse commit e terminou com sucesso. Os quatro jobs cp315 Linux/Windows e CUDA 12.9/13.4 registam `BUILD START`, `TEST START/END` e um `-- SHA256` para o `.conda` produzido. Cada SHA do log coincide com a API de publicação e com o SHA-256 recalculado sobre os bytes obtidos em memória. Os logs também mostram um digest separado do arquivo de artefacto carregado pelo CI; esse digest do contentor de upload não foi confundido com o hash do pacote `.conda`.

| Plataforma / build | Artefacto publicado | Job e hash no log | Tamanho | SHA-256 API = recalculado | Resultado |
|---|---|---|---:|---|---|
| Linux x64 / CUDA 13.4 | `openmm-8.6.1-py315ha2fd1d8_1.conda` | [131391200218](https://github.com/conda-forge/openmm-feedstock/actions/runs/43277925604/job/131391200218) | 14 796 597 | `c72130aad6765fab3a5a8b1a588c08c0aed2750a4ef0c014beb93f8ba871531f` | `BUILD_HASH_MATCHED` |
| Linux x64 / CUDA 12.9 | `openmm-8.6.1-py315h904a111_1.conda` | [131391200088](https://github.com/conda-forge/openmm-feedstock/actions/runs/43277925604/job/131391200088) | 14 015 335 | `31f9ff0ae7a33ab566d123be620ff90382d36f71b927d26af3abf2ffe47e521e` | `BUILD_HASH_MATCHED` |
| Windows x64 / CUDA 13.4 | `openmm-8.6.1-py315hcb6335c_1.conda` | [131391201053](https://github.com/conda-forge/openmm-feedstock/actions/runs/43277925604/job/131391201053) | 12 338 951 | `c13d5be4c5532767542ccc776eb5c469bf9a3e35351b4d22491d1d76f2228e81` | `BUILD_HASH_MATCHED` |
| Windows x64 / CUDA 12.9 | `openmm-8.6.1-py315hcadeba4_1.conda` | [131391200653](https://github.com/conda-forge/openmm-feedstock/actions/runs/43277925604/job/131391200653) | 12 413 031 | `79d2cccdf1c98ea79194594dc0d217d39ef542ad131068ac16f143a8f7401fcd` | `BUILD_HASH_MATCHED` |

Os quatro hashes são iguais nas três fontes (`API == log de build == recálculo local`), sem atestação assinada do fornecedor. Os testes `TEST START/END` são os testes de pacote executados pelo feedstock; não são smoke tests do BioLab nem confirmam compatibilidade com as máquinas-alvo. As quatro entradas declaram `LGPL-3.0-or-later`; também declaram dependências CUDA (`cuda-nvrtc`, `cuda-version`, `libcufft`) além de NumPy/SciPy. Linux declara `rocm-core` e OpenCL loader; Windows declara OpenCL loader e runtimes VC/UCRT. A existência dos builds elimina a lacuna de disponibilidade conda-forge cp315, mas não demonstra um pacote CPU-only, compatibilidade efetiva com hardware ou adequação para redistribuição. A lista `depends` não substitui composição binária nem resolução transitiva. A pré-release PyPI 8.7.0b0 continua beta e não é necessária para explicar a compatibilidade cp315.

### Inspeção estática dos quatro arquivos cp315

Os quatro arquivos foram lidos apenas em memória, sem escrever os bytes no workspace ou extrair membros para disco. O contentor `.conda` foi aberto em memória para ler `info/index.json`, `info/about.json`, `info/paths.json`, ficheiros de licença e nomes/conteúdos selecionados do payload. O SHA-256 foi recalculado antes da análise do contentor. Nenhum módulo OpenMM foi importado ou executado, e nenhum solver foi usado.

| Conteúdo por artefacto | Linux CUDA 12.9/13.4 | Windows CUDA 12.9/13.4 | Limite |
|---|---|---|---|
| Entradas no payload | 690 por arquivo | 669 por arquivo | Inventário de caminhos, não SBOM recursiva |
| Ficheiros nativos | 24 `.so` por arquivo | 20 `.dll`/`.pyd` por arquivo | [Tabelas ELF/PE verificadas](TOOLCHAIN.md#dependências-nativas-dos-candidatos-cpython-315-x64), resolução de DLL/DSO pendente |
| Plugins encontrados | CPU, Reference, CUDA, HIP e OpenCL | CPU, Reference, CUDA e OpenCL; sem HIP | Presença estática não prova carregamento, driver ou funcionamento |
| Dependências diretas declaradas | CUDA, OpenCL loader, ROCm, NumPy/SciPy e dependências do runtime | CUDA, OpenCL loader, NumPy/SciPy, VC/UCRT e dependências do runtime | Sem fechamento transitivo, drivers ou pacotes do sistema |
| Recursos `openmm/app/data/` | 97: 84 XML + 13 PDB | 97: 84 XML + 13 PDB | Origem conferida; direitos não demonstrados |

Em cada um dos quatro arquivos, os 97 recursos coincidem byte a byte com os ficheiros da origem no commit OpenMM `b399af4725573963b46d6c1083fdcf7a37615857`. Esta comparação reforça a correspondência do conteúdo, mas não é uma atestação de proveniência da distribuição. Os XML incluem marcadores de origem para AmberTools `24.8`, `22.0`, `17`/`17.6`, CHARMM (`toppar_c36_aug15.tgz`, `toppar_c36_jul24.tgz`) e Drude `2019`/`2023`; 40 dos 84 XML não têm `sourcePackage`. A maioria dos 13 PDB não tem cabeçalho `HEADER`/`TITLE`; apenas `test.pdb` tem cabeçalho. Estes campos permitem agrupar proveniências declaradas, mas não identificar os titulares ou os termos de cada recurso.

Cada pacote inclui `info/licenses/docs-source/licenses/Licenses.txt`, `GPL.txt` e `LGPL.txt`. Os três ficheiros foram extraídos apenas para memória dos metadados dos quatro arquivos cp315 e comparados byte a byte com os ficheiros em `docs-source/licenses/` no commit fixado. Os resultados foram idênticos nos quatro pacotes: `Licenses.txt` (9 305 bytes; SHA-256 `437b7168cc997abea3b5f2a9e0fb6894f96de77b9c69be428ccfcfe9bed58293`), `GPL.txt` (35 147 bytes; SHA-256 `8ceb4b9ee5adedde47b31e975c1d90c73ad27b6b165a1dcd80c7c545eb65b903`) e `LGPL.txt` (7 637 bytes; SHA-256 `9ccf26cfe845e0eb8bb58053e47366e7ab6b697ae010f7650978d4b71b7d1fc1`). As fontes são [Licenses.txt](https://github.com/openmm/openmm/blob/b399af4725573963b46d6c1083fdcf7a37615857/docs-source/licenses/Licenses.txt), [GPL.txt](https://github.com/openmm/openmm/blob/b399af4725573963b46d6c1083fdcf7a37615857/docs-source/licenses/GPL.txt) e [LGPL.txt](https://github.com/openmm/openmm/blob/b399af4725573963b46d6c1083fdcf7a37615857/docs-source/licenses/LGPL.txt). `Licenses.txt` atribui termos a componentes de código/bibliotecas, incluindo MIT para API/Reference/CPU e LGPL para plugins gráficos enumerados; não associa os 97 recursos científicos a licenças ou avisos por conjunto. A declaração de pacote `LGPL-3.0-or-later` e a presença de documentação de licenças não fecham os direitos dos dados. Exigir prova de direitos de cada recurso selecionado ou excluí-lo da distribuição.

**Estado OpenMM cp315:** `BUILD_HASH_MATCHED (4/4; sem atestação assinada)`, `STATIC_MANIFEST_INVENTORIED`, `SOURCE_CONTENT_MATCHED (97/97 por arquivo)`, `DEPENDENCY_CLOSURE_OPEN` e `RESOURCE_RIGHTS_BLOCKED`. Nenhum destes resultados valida importação, execução científica, smoke tests, adequação do hardware, instalação ou redistribuição.

**Proposta R3 revista (não aprovada):** priorizar a avaliação documental dos quatro builds conda-forge cp315 como candidatos para o runtime 3.15; manter as wheels PyPI cp314 como alternativa separada apenas se uma avaliação externa CPython 3.14 for escolhida. Esta comparação deve ponderar a dependência CUDA/OpenCL/ROCm, a declaração LGPL, a proveniência, o fecho transitivo, a composição e os direitos dos 97 recursos. Não aguardar por uma wheel PyPI cp315 como se não existisse candidato estável conda-forge. Nenhuma destas propostas seleciona ou autoriza download, solver, instalação, importação ou execução; os gates de âmbito, segurança, isolamento e aprovação continuam aplicáveis.

## 4. Alternativas de distribuição: decisão comparativa (2026-12-19)

A disponibilidade de uma versão posterior não prova que os findings anteriores ficaram resolvidos. Foram consultados registos públicos e receitas fixadas; nenhuma instalação, resolução de ambiente por solver, compilação ou execução de upstream. Não alterar versões do Python do BioLab nem introduzir gestores de pacotes no produto. Nenhuma alternativa abaixo é aprovada para instalação ou execução.

### RDKit: comparar distribuição modular conda-forge, sem alterar a versão científica

A consulta ao [PyPI RDKit](https://pypi.org/project/rdkit/) continua a identificar 2026.9.3 como release estável. A [2026.9.3a1](https://pypi.org/project/rdkit/2026.9.3a1/) é uma distribuição alpha posterior, com ABI distinta; não há prova de que resolva as bibliotecas em causa. Não usar uma pré-release como correção automática.

O [feedstock conda-forge/rdkit](https://github.com/conda-forge/rdkit-feedstock/tree/0d4f686ae075bc05edf39602b3217340ebaf0a9e) prepara a versão 2026.09.3, a mesma versão de origem com normalização diferente no nome. A [receita meta.yaml](https://github.com/conda-forge/rdkit-feedstock/blob/0d4f686ae075bc05edf39602b3217340ebaf0a9e/recipe/meta.yaml), blob `a40cf79ec219683faaa2ac3a5c74d950e7d293ac`, declara o SHA-256 do arquivo de fonte `3c7c113ccd3e9196f7914d895839e23a3c937da1228b9e0c1c4b50558fe17d75` e dois patches (pg_regress.patch, pyproject.patch). É o hash declarado da fonte, não de um pacote instalado. Divide a distribuição em librdkit, librdkit-dev, rdkit, rdkit-dev e rdkit-postgresql. O binding Python declara dependência exata do subpacote librdkit e dependências próprias numpy, pandas, matplotlib-base, Pillow, pycairo, reportlab e sqlalchemy. O núcleo nativo declara Cairo, FreeType, Expat, Boost e Eigen no host de build. A separação melhora a possibilidade de auditar as bibliotecas por pacote, mas aumenta o número de componentes a rever e não demonstra quais versões o solver selecionará. Não assumir que os pacotes conda resolvem os CVEs da wheel.

| Plataforma x64 / Python 3.15 | Ficheiro publicado no canal conda-forge main | Configuração do build no feedstock |
|---|---|---|
| Windows | win-64/rdkit-2026.09.3-py315h5b87cfc_0.conda | [.ci_support/win_64_python3.15.____cp315.yaml](https://github.com/conda-forge/rdkit-feedstock/blob/0d4f686ae075bc05edf39602b3217340ebaf0a9e/.ci_support/win_64_python3.15.____cp315.yaml), blob f448ab51c522e1998356fa5a95af3a4e380afca2, VS2022 |
| Linux | linux-64/rdkit-2026.09.3-py315h3591770_0.conda | [.ci_support/linux_64_python3.15.____cp315.yaml](https://github.com/conda-forge/rdkit-feedstock/blob/0d4f686ae075bc05edf39602b3217340ebaf0a9e/.ci_support/linux_64_python3.15.____cp315.yaml), blob 06f94619eba611d13f9c0749b2ebbc4cf04119f8, GCC 15 |

Fonte de publicação: [lista de ficheiros 2026.09.3](https://anaconda.org/conda-forge/rdkit/files/manage?page=0&version=2026.09.3). As duas configurações declaram Boost 1.90, Python 3.15, NumPy 2, Expat e FreeType major 2, Cairo major 1. Existe ainda uma pinagem de configuração librdkit 2026.03.2, enquanto a receita declara pin exata do subpacote produzido. Os metadados dos dois bindings publicados exigem `librdkit` 2026.09.3 com build exato; os hashes dos bindings e dos dois arquivos nativos foram recalculados em memória e comparados com a API e o log, conforme a tabela seguinte. Esta correspondência não prova um ambiente instalado. Em 2026-12-17, o endpoint API e os índices de canal com SHA-256 estavam inacessíveis; a consulta de 2026-12-19 à API oficial devolveu os metadados dos quatro artefactos cp315 x64. O licenciamento do canal, dos pacotes e dos binários efetivos continua sujeito a revisão; não requerer um canal comercial.

### Reconciliação dos metadados dos bindings cp315 publicados

Consulta GET só de leitura, em 2026-12-19, às APIs oficiais [librdkit 2026.09.3](https://api.anaconda.org/release/conda-forge/librdkit/2026.09.3) e [rdkit 2026.09.3](https://api.anaconda.org/release/conda-forge/rdkit/2026.09.3). As entradas `distributions` identificam nome, plataforma, build, data de publicação, tamanho e SHA-256 declarado pelo registo para os quatro artefactos abaixo; todos indicam upload em 2026-11-27 e licença BSD-3-Clause. Os bytes dos quatro arquivos foram lidos em memória e os hashes recalculados; não houve escrita em disco, extração, instalação ou importação.

| Plataforma x64 | Artefacto `.conda` | Tamanho (bytes) | SHA-256 declarado pela API |
|---|---|---:|---|
| Linux | `librdkit-2026.09.3-h61648e3_0.conda` | 10 930 008 | `edd93f470fcdcb947fa0ed0a6b5290619cf40abe432804dfafcc90ac406641ea` |
| Linux | `rdkit-2026.09.3-py315h3591770_0.conda` | 20 668 871 | `1b0330428475c1a05f137508428f9c4d1ea624a6b07a0e1ff5dc8e68bafc22e4` |
| Windows | `librdkit-2026.09.3-h1f2d52e_0.conda` | 13 206 263 | `0181a801ebe152f3c42af25c6fcaa62107f5ace82195788df3a75d22f272b256` |
| Windows | `rdkit-2026.09.3-py315h5b87cfc_0.conda` | 17 880 043 | `69beeca9592937ddba64151787da0eeaac358f74b76656167e489fdba349dddb` |

As fichas dos bindings cp315 publicadas pela [Anaconda para Windows](https://anaconda.org/conda-forge/rdkit/files/modal/info/6b09184db2d9a2968da2d1ca) e [Linux](https://anaconda.org/conda-forge/rdkit/files/modal/info/6b0909b1263dbb5bc444b22b) declaram, respetivamente, `librdkit 2026.09.3 h1f2d52e_0` e `librdkit 2026.09.3 h61648e3_0`, em concordância com as quatro entradas da API. Os metadados dos bindings cp313 ([Windows](https://anaconda.org/conda-forge/rdkit/files/modal/info/6b09167a883d6697e756a692), [Linux](https://anaconda.org/conda-forge/rdkit/files/modal/info/6b090955dd70c8b36744b234)) confirmam os mesmos builds nativos para outra ABI Python. A receita fixada em `0d4f686` declara pin exata de `librdkit` no `run_exports` e no binding. Isto reconcilia a configuração de build que ainda referia 2026.03.2 ao nível dos metadados declarados; não comprova que o núcleo publicado corresponda aos bytes usados no build.

Os SHA-256 da tabela são valores declarados pela API e recalculados sobre os quatro arquivos: os dois bindings coincidem com o log do build; os dois núcleos nativos não, como detalhado na secção seguinte. A API de release não devolve `info/run_exports.json`; a leitura estática confirmou que o `run_exports` Linux publicado contém o `weak` `h9b810ca_0`, enquanto Windows contém `h1f2d52e_0`. O log do build mostra `h9b810ca_0` na receita renderizada, mas regista o pacote final `librdkit` como build `h61648e3_0`, que é o pin exato declarado pelo binding cp315. A documentação oficial conda-forge explica que `run_exports` propaga compatibilidade ABI e restrições para pacotes construídos contra uma biblioteca ([pinned dependencies](https://conda-forge.org/docs/maintainer/pinning_deps/)); não é, por si só, a lista `depends` consumida ao instalar o binding pré-compilado. Por isso, a divergência fica classificada como finding de metadados para builds downstream separado do conflito entre os hashes do build e do arquivo `librdkit` publicado. O binding publicado declara a dependência direta exata `librdkit 2026.09.3 h61648e3_0`; não há evidência de que o `run_exports` impeça instalar esse par, nem prova de que qualquer ambiente resolva. Continua por esclarecer a correção do export e a origem da diferença dos arquivos. A proveniência prefix.dev não foi verificada criptograficamente.

| Restrições observadas na metadata dos pacotes cp315 | Windows e Linux cp315 |
|---|---|
| Python | >=3.15,<3.16.0a0; python_abi 3.15.* *_cp315 |
| Cairo | >=1.18.6,<2.0a0 |
| Boost | libboost e libboost-python >=1.90.0,<1.91.0a0 |
| Expat | libexpat >=2.11.0,<3.0a0 |
| FreeType | libfreetype e libfreetype6 >=2.14.3 |
| PostgreSQL client | libpq >=18.7,<19.0a0 |
| NumPy | >=1.25,<3 |
| Restantes dependências Python declaradas | matplotlib-base, pandas, Pillow, pycairo, reportlab, sqlalchemy |
| Específicas Windows | ucrt >=10.0.20348.0, vc >=14.3,<15, vc14_runtime >=14.44.35211 |
| Específicas Linux | __glibc >=2.17,<3.0.a0, libgcc e libstdcxx >=15 |

**Resultado material:** para o candidato conda-forge observado, os metadados do pacote nativo `librdkit` declaram Expat `>=2.11.0` e o log associa `libexpat 2.11.0` a duas bibliotecas ChemDraw; estes valores ficam acima da fronteira corrigida 2.8.2 de CVE-2026-56132; não aplicar automaticamente a esta distribuição o finding Expat 2.7.5 das wheels RDKit PyPI. A observação do log não prova o conteúdo integral do arquivo nem exclui cópias estáticas. Não se encontrou pin direto de libpng; a sua ausência na anotação DSO não prova ausência de cópia ou caminho transitivo. Exigir a versão efetivamente resolvida e composição por SO. A presença de libpq é dependência direta mesmo excluindo a saída `rdkit-postgresql`, e Boost 1.90 difere da wheel PyPI 1.85; equivalência científica não é presumida.

Os hashes dos quatro artefactos foram recalculados em memória: os dois bindings coincidem com os logs do build e os dois `librdkit` divergem, conforme a secção seguinte. O `run_exports` interno dos dois pacotes nativos foi lido; os índices completos de repodata e o fecho transitivo continuam por recuperar. Não há solver executado, SBOM efetiva ou parsing ELF/PE dos bindings ou dos núcleos. A evidência documental aumentou, sem aprovar a distribuição. Antes de seleção, resolver o conflito dos arquivos nativos e rever o grafo transitivo efetivo, licenças/avisos e conteúdo binário; se esta prova não for obtida, adiar.

**Estado da comparação R1:** a evidência nova corrigiu a natureza do finding `run_exports` e confirmou a ligação dos bindings cp315 aos hashes de build. A divergência dos dois arquivos `librdkit`, a composição e o grafo transitivo continuam sem resolução. A proposta revista mantém a seleção bloqueada até que a discrepância seja esclarecida e versões, avisos, licenças e direitos sejam demonstrados por SO. Nenhum pacote foi selecionado.

### Metadados dos núcleos nativos — 2026-12-17

Revisão técnica por agente — não independente. Consolidam-se os dados registados na [issue #7](https://github.com/croquete1/BioLab-Workbench/issues/7#issuecomment-7790978191). O [espelho público prefix.dev](https://prefix.dev/channels/conda-forge/packages/librdkit), com sincronização indicada a 2026-12-17 00:02 UTC, apresenta os dois núcleos exatos exigidos pelos bindings cp315. É uma fonte secundária de metadados de canal, não uma atestação de build. A associação indicada a 0d4f686 não tem verificação criptográfica.

| SO | Núcleo nativo (2026.09.3) | Tamanho aproximado reportado | Pinagem weak run export mostrada |
|---|---|---:|---|
| Linux x64 | h61648e3_0 | 10,42 MB | h9b810ca_0 — divergente |
| Windows x64 | h1f2d52e_0 | 12,59 MB | h1f2d52e_0 — coincidente |

A licença declarada é BSD-3-Clause, sem prova dos avisos internos. Ambos declaram Cairo >=1.18.6,<2.0a0, libboost >=1.90.0,<1.91.0a0, libexpat >=2.11.0,<3.0a0, libfreetype/libfreetype6 >=2.14.3. As dependências específicas incluem eigen-abi >=5.0.1.80,<5.0.1.81.0a0 e libgcc/libstdcxx >=15 e __glibc >=2.17,<3.0.a0 em Linux; eigen-abi >=5.0.1.100,<5.0.1.101.0a0 e ucrt, vc, vc14_runtime em Windows. São restrições, não versões resolvidas nem comprovação de ligação.

**Reconciliação independente das fontes de metadados:** a [receita fixada](https://github.com/conda-forge/rdkit-feedstock/blob/0d4f686ae075bc05edf39602b3217340ebaf0a9e/recipe/meta.yaml), blob a40cf79ec219683faaa2ac3a5c74d950e7d293ac, declara pinagem exata do subpacote librdkit no run export e no binding. As fichas primárias dos bindings Linux [cp311](https://anaconda.org/conda-forge/rdkit/files/modal/info/6b090b38d006260c7b320756), [cp312](https://anaconda.org/conda-forge/rdkit/files/modal/info/6b0909743d65fb81d86d1256), [cp313](https://anaconda.org/conda-forge/rdkit/files/modal/info/6b090955dd70c8b36744b234), [cp314](https://anaconda.org/conda-forge/rdkit/files/modal/info/6b0909dcf6209beae644b23a) e [cp315](https://anaconda.org/conda-forge/rdkit/files/modal/info/6b0909b1263dbb5bc444b22b) referem h61648e3_0; a ficha adicional [Windows cp312](https://anaconda.org/conda-forge/rdkit/files/modal/info/6b0917c25b6314e65cda9ee0) refere h1f2d52e_0, tal como cp313 e cp315 já documentados. A fotografia de prefix.dev indicava Linux h9b810ca_0. A verificação direta subsequente do arquivo Linux confirmou que esse valor está no `run_exports` publicado, embora divirja da receita, do build e dos bindings. A mesma divergência foi reportada no espelho para 2026.09.2, mas não permite identificar a causa da inconsistência atual.

Na consulta de 2026-12-19, os endpoints primários de release forneceram SHA-256 declarado para os quatro artefactos; os bytes dos dois arquivos nativos foram recalculados e coincidiram com a API. A leitura interna confirma o `run_exports` divergente Linux e o coincidente Windows, como detalhado a seguir. As restrições Expat não provam ausência de cópias incorporadas nem resolvem libpng. Mantêm-se por provar a composição binária, o fecho transitivo, avisos e licenças dos artefactos e a causa da divergência Linux. A seleção continua BLOCKED_EVIDENCE. R1 não passa de proposta documental; R2/R3 mantêm-se inalteradas.

### Verificação direta dos arquivos nativos `librdkit` — 2026-12-19

Foram consultados os dois arquivos oficiais do [registo conda-forge librdkit 2026.09.3](https://api.anaconda.org/release/conda-forge/librdkit/2026.09.3), servidos por [conda-forge Linux](https://conda.anaconda.org/conda-forge/linux-64/librdkit-2026.09.3-h61648e3_0.conda) e [conda-forge Windows](https://conda.anaconda.org/conda-forge/win-64/librdkit-2026.09.3-h1f2d52e_0.conda). O tamanho e SHA-256 declarado foram obtidos primeiro pela API; os bytes foram lidos em memória e o SHA-256 recalculado antes de abrir o contentor. Os dois valores coincidiram. Sem extração do payload para disco, instalação, importação, execução ou solver. Foram interpretados apenas `info/index.json`, `info/run_exports.json`, `info/about.json` e `info/paths.json`; `info/licenses/license.txt` foi lido em memória só para registar tamanho e digest, sem comparação com a licença-fonte ou análise jurídica.

| SO x64 | Tamanho (bytes) | Build em `info/index.json` | SHA-256 declarado e recalculado | `weak` em `info/run_exports.json` | Resultado |
|---|---:|---|---|---|---|
| Linux | 10 930 008 | `h61648e3_0` | `edd93f470fcdcb947fa0ed0a6b5290619cf40abe432804dfafcc90ac406641ea` | `librdkit 2026.09.3 h9b810ca_0` | Diverge do build do próprio arquivo e da pinagem do binding. |
| Windows | 13 206 263 | `h1f2d52e_0` | `0181a801ebe152f3c42af25c6fcaa62107f5ace82195788df3a75d22f272b256` | `librdkit 2026.09.3 h1f2d52e_0` | Coincide com o build do arquivo e com a pinagem do binding. |

O [manifesto fixado](https://github.com/conda-forge/rdkit-feedstock/blob/0d4f686ae075bc05edf39602b3217340ebaf0a9e/recipe/meta.yaml), blob `a40cf79ec219683faaa2ac3a5c74d950e7d293ac`, aplica `pin_subpackage('librdkit', exact=True)` ao `run_exports` e o binding fixa `librdkit` exatamente. O `info/about.json` Linux identifica o feedstock `0d4f686ae075bc05edf39602b3217340ebaf0a9e` e o fluxo `github_45938475795`; são metadados internos, não uma atestação assinada do conteúdo. O [run oficial](https://github.com/conda-forge/rdkit-feedstock/actions/runs/45938475795), HEAD `0d4f686ae075bc05edf39602b3217340ebaf0a9e`, terminou com sucesso. No [job Linux x64 CPython 3.15](https://github.com/conda-forge/rdkit-feedstock/actions/runs/45938475795/job/140307052651), o log imprime a receita renderizada com `run_exports` e host do binding em `h9b810ca_0`; mais tarde regista `BUILD START` e `Packaging librdkit-2026.09.3-h61648e3_0.conda`. O arquivo verificado contém o mesmo `run_exports` renderizado, mas o seu `info/index.json` identifica `h61648e3_0`. Isto confirma que a diferença não surgiu apenas no espelho secundário nem na API de publicação. O ponto exato da divergência está entre a pinagem renderizada e a identidade do pacote final; o log não explica a causa. O sucesso do workflow não valida esta coerência, e não foi executado um solver. Isto permanece um finding e impede selecionar a distribuição.

O `info/paths.json` Linux lista 296 caminhos do payload, incluindo 39 sob `share/RDKit/Data/`: fontes de funcionalidades, fontes tipográficas, exemplos de estruturas/dados e fixtures. O pacote inclui `info/licenses/license.txt` (1 580 bytes; SHA-256 `daeb8d194502cbcf34c05c39541a0d02be65bc9bada5b891c1974cd24e9fca30`); `info/index.json` declara BSD-3-Clause. A presença dessa licença principal não resolve os direitos dos recursos incorporados, nem o texto foi comparado com a licença-fonte. O `info/about.json` regista libpng 1.6.59, libexpat 2.11.0 e FreeType 2.14.3 no ambiente de build; isto não prova ligação dinâmica/estática nem ausência de cópias renomeadas. A lista de caminhos não é análise de dependências binárias. Não foi feita inspeção ELF/PE nem do payload. A composição, os direitos dos recursos e os findings libpng/Expat continuam abertos.

### Diagnóstico de vínculos DSO no run oficial — Linux x64 CPython 3.15

Leitura dirigida do log do [run oficial conda-forge 45938475795](https://github.com/conda-forge/rdkit-feedstock/actions/runs/45938475795), job [Linux x64 CPython 3.15, 140307052651](https://github.com/conda-forge/rdkit-feedstock/actions/runs/45938475795/job/140307052651), identificado também no `info/about.json` do arquivo. O log contém 825 anotações `Needed DSO`, agrupadas pelo nome de output do build:

Os identificadores reproduzem o campo `found in`; salvo indicação, o prefixo de canal é `conda-forge/linux-64::`. `sysroot_linux-64` vem do `CDT/compiler package conda-forge/noarch`; `librdkit` é identificado como `local/linux-64` no próprio run.

| Output no log | Anotações | Provedores DSO nomeados pelo log (versão e build) |
|---|---:|---|
| `librdkit` | 320 | `cairo==1.18.6=h3c89d7e_0`; `libboost==1.90.0=h1101c1b_3`; `libexpat==2.11.0=hd2095e1_0`; `libfreetype6==2.14.3=h5e6c136_2`; `libgcc==16.2.0=ha9f2e26_7`; `libstdcxx==16.2.0=h934c35e_7`; `sysroot_linux-64==2.17=h0157908_18` |
| `rdkit` | 482 | `local/linux-64::librdkit==2026.09.3=h61648e3_0`; `libboost-python==1.90.0=py315h13da942_3`; `libboost==1.90.0=h1101c1b_3`; `cairo==1.18.6=h3c89d7e_0`; `libgcc==16.2.0=ha9f2e26_7`; `libstdcxx==16.2.0=h934c35e_7`; `sysroot_linux-64==2.17=h0157908_18` |
| `rdkit-postgresql` | 23 | `local/linux-64::librdkit==2026.09.3=h61648e3_0`; `libboost==1.90.0=h1101c1b_3`; `libgcc==16.2.0=ha9f2e26_7`; `libstdcxx==16.2.0=h934c35e_7`; `sysroot_linux-64==2.17=h0157908_18` |

Em particular, o log associa `lib/libRDKitChemDraw.so.1.2026.09.3` e `lib/libRDKitRDChemDrawLib.so.1.2026.09.3` a `lib/libexpat.so.1` do build `libexpat` 2.11.0 (`hd2095e1_0`). É observação do diagnóstico de build, não inspeção dos artefactos finais nem fecho transitivo. Não identifica ligações estáticas, não percorre recursivamente os provedores, não cobre Windows e não verifica avisos/licenças. `libpng` não aparece nestas anotações; isso não prova ausência de cópia ou ligação direta/indireta. A associação do binding cp315 Linux e Windows ao build está agora documentada por SHA-256; a associação dos pacotes `librdkit` fica em conflito, detalhado a seguir. Os outputs `librdkit-dev` e `rdkit-postgresql` não foram comparados com os artefactos publicados. O finding de composição binária mantém a seleção bloqueada; o `run_exports` permanece um finding separado para builds downstream.

### Reconciliação dos hashes do build e dos pacotes publicados — cp315

O [run conda-forge 45938475795](https://github.com/conda-forge/rdkit-feedstock/actions/runs/45938475795), HEAD `0d4f686ae075bc05edf39602b3217340ebaf0a9e`, terminou com sucesso. Para Linux cp315, o [job 140307052651](https://github.com/conda-forge/rdkit-feedstock/actions/runs/45938475795/job/140307052651) imprime hashes em `inspect_artifacts` para `librdkit` e `rdkit`; para Windows cp315, a verificação Azure do mesmo commit, [build 1636108/job 1437f12d-1840-555e-1d60-298e0be353dc](https://dev.azure.com/conda-forge/84710dde-1620-425b-80d0-4cf5baca359d/_build/results?buildId=1636108&view=logs&jobId=1437f12d-1840-555e-1d60-298e0be353dc), terminou com sucesso em 2026-11-27. Os hashes publicados foram recalculados sobre os arquivos oficiais lidos em memória. Os bindings coincidem; os núcleos nativos não:

| SO x64 / pacote | SHA-256 impresso pelo log de build | SHA-256 da API e dos bytes publicados | Tamanho publicado | Resultado |
|---|---|---|---:|---|
| Linux / `rdkit-2026.09.3-py315h3591770_0.conda` | `1b0330428475c1a05f137508428f9c4d1ea624a6b07a0e1ff5dc8e68bafc22e4` | `1b0330428475c1a05f137508428f9c4d1ea624a6b07a0e1ff5dc8e68bafc22e4` | 20 668 871 | `BUILD_HASH_MATCHED` |
| Windows / `rdkit-2026.09.3-py315h5b87cfc_0.conda` | `69beeca9592937ddba64151787da0eeaac358f74b76656167e489fdba349dddb` | `69beeca9592937ddba64151787da0eeaac358f74b76656167e489fdba349dddb` | 17 880 043 | `BUILD_HASH_MATCHED` |
| Linux / `librdkit-2026.09.3-h61648e3_0.conda` | `f221307f8b7c2c3c84edfcca8eff69a36486e93df18abd1a2d6c33f744057df9` | `edd93f470fcdcb947fa0ed0a6b5290619cf40abe432804dfafcc90ac406641ea` | 10 930 008 | `BUILD_HASH_MISMATCH` |
| Windows / `librdkit-2026.09.3-h1f2d52e_0.conda` | `2edb9ea002c0d1ee7cb9d3ae588b2d86c45e35ad4fbe122ec92a65e7248950e0` | `0181a801ebe152f3c42af25c6fcaa62107f5ace82195788df3a75d22f272b256` | 13 206 263 | `BUILD_HASH_MISMATCH` |

Para os dois `librdkit`, o SHA-256 atual publicado coincide entre API e bytes recalculados, mas diverge do hash que o log atribui ao pacote homónimo. Os logs e metadados internos associam o pacote ao run/feedstock fixado, mas não explicam se houve alteração, substituição ou outra diferença entre o arquivo inspecionado no build e o publicado. O inventário de artefactos retido no run GitHub e no build Azure está vazio, pelo que não foi possível recuperar os bytes originais do build para comparação. Não atribuir causa, adulteração, falha de integridade ou incompatibilidade sem essa evidência. Os hashes do binding são coerentes e não anulam o conflito do núcleo.

**Efeito na aceitação:** o vínculo de build/publicação fica confirmado para os dois bindings cp315, não para o par de núcleos. O hash correspondente em dois de quatro pacotes principais não fecha a distribuição modular completa; a divergência `librdkit` e o finding `run_exports` Linux mantêm a comparação RDKit conda-forge `BLOCKED_EVIDENCE`. Não se executou solver, instalação ou teste de compatibilidade. Contactar o upstream, obter novos artefactos ou selecionar uma publicação alternativa está fora desta reserva documental.

### Mol*: release estável 5.14.0 e consulta OSV integral da lock

Em 2026-12-19, o [registo oficial NPM](https://registry.npmjs.org/molstar) indicava `latest: 5.14.0`, publicada em 2026-12-12. O metadado da versão declara `gitHead` `1c8f9006168ce7a4d0e4fa590a4d413ec13eead7`, igual ao commit fixado abaixo. O [package-lock.json](https://github.com/molstar/molstar/blob/1c8f9006168ce7a4d0e4fa590a4d413ec13eead7/package-lock.json), blob `251df40273d6e809f6d479ff27769e1baf5b25f7`, é lock npm v3 com 835 entradas não raiz: 631 marcadas `dev` e 204 não marcadas `dev`. Todas têm `resolved` e `integrity`; 833 declaram `license` no lock e as duas omissões (`glob2base` 0.0.12 e `union` 0.5.0) mantêm a evidência de licença por código-fonte já descrita para as versões exatas. Isto não verifica os tarballs nem prova que a árvore corresponde aos bytes do pacote ou viewer publicado.

Foi feita uma consulta em lote ao endpoint [OSV querybatch](https://api.osv.dev/v1/querybatch) sobre os 328 pares únicos de nome canónico/versão retirados das entradas do lock, com a resposta recebida em 2026-12-19. O nome foi extraído do último segmento `node_modules/`, preservando os dois segmentos de nomes `@scope/package`; as versões foram comparadas com a resolução exata. O resultado contém 8 correspondências únicas par/aviso para cinco GHSAs, repetidas em 18 pares caminho/aviso e nove caminhos. Todos os caminhos correspondentes têm `dev: true`. Não houve correspondências OSV nos 104 pares únicos de nome/versão das 204 entradas não-dev. A resposta OSV é um retrato da base consultada nessa data, não uma base imutável nem certificação de segurança.

| Caminho no lock (prefixo `node_modules/`) | Versão | GHSAs aplicáveis no retrato OSV |
|---|---|---|
| `@jest/reporters/node_modules/glob` | 13.0.7 | [GHSA-c6wh-w8c3-cv3g](https://github.com/advisories/GHSA-c6wh-w8c3-cv3g), [GHSA-qxr8-q827-836c](https://github.com/advisories/GHSA-qxr8-q827-836c) |
| `jest-config/node_modules/glob` | 13.0.7 | GHSA-c6wh-w8c3-cv3g, GHSA-qxr8-q827-836c |
| `jest-runtime/node_modules/glob` | 13.0.7 | GHSA-c6wh-w8c3-cv3g, GHSA-qxr8-q827-836c |
| `test-exclude/node_modules/glob` | 10.5.0 | [GHSA-3g3m-2fjr-6pw4](https://github.com/advisories/GHSA-3g3m-2fjr-6pw4), GHSA-c6wh-w8c3-cv3g |
| `@jest/reporters/node_modules/minimatch` | 10.2.6 | [GHSA-g3hv-75wg-m249](https://github.com/advisories/GHSA-g3hv-75wg-m249), [GHSA-c859-jr93-m5j4](https://github.com/advisories/GHSA-c859-jr93-m5j4) |
| `jest-config/node_modules/minimatch` | 10.2.6 | GHSA-g3hv-75wg-m249, GHSA-c859-jr93-m5j4 |
| `jest-runtime/node_modules/minimatch` | 10.2.6 | GHSA-g3hv-75wg-m249, GHSA-c859-jr93-m5j4 |
| `test-exclude/node_modules/minimatch` | 10.2.6 | GHSA-g3hv-75wg-m249, GHSA-c859-jr93-m5j4 |
| `test-exclude/node_modules/glob/node_modules/minimatch` | 9.0.9 | GHSA-g3hv-75wg-m249, GHSA-c859-jr93-m5j4 |

A correção publicada de `glob` para os dois avisos novos é 14.0.6; os caminhos com 13.0.7 e 10.5.0 continuam afetados. O lock principal `glob` 15.0.3, `minimatch` 11.0.12 e `qs` 6.17.2 não coincide com estes cinco avisos. A ausência de findings nas dependências marcadas não-dev reduz a preocupação declarativa de runtime, mas os nove caminhos vulneráveis pertencem a ferramentas de desenvolvimento.

#### Presença dos avisos dev no workflow upstream fixado

O workflow [`.github/workflows/node.yml` no gitHead fixado](https://github.com/molstar/molstar/blob/1c8f9006168ce7a4d0e4fa590a4d413ec13eead7/.github/workflows/node.yml), blob `e23b6adf867623cf7cd11b245b4757caf233fad7`, corre em `push` e `pull_request` para `master`. Executa `npm ci`, `npm run lint`, `npm run jest` (depois de `npm install --no-save gl@^8.1.6`) e `npm run build`; usa `actions/checkout@v2` e `actions/setup-node@v2` sem pins por SHA e não declara `permissions`. A etapa `npm ci` não usa `--omit=dev` e o workflow não define `NODE_ENV=production`; segundo a [documentação oficial do npm](https://docs.npmjs.com/cli/npm-ci/), as dependências dev não são omitidas por defeito fora do modo production.

Isto confirma a presença da árvore dev que contém os caminhos vulneráveis no processo CI/build e que a cadeia de ferramentas é executada em PRs. Não prova que os caminhos vulneráveis recebem entradas exploráveis, que algum advisory foi explorado ou que `glob`/`minimatch` vulneráveis estão incluídos no viewer publicado. O finding de build está confirmado; explorabilidade e inclusão no bundle continuam abertas. Mantêm-se a delimitação R2 ao viewer prebuilt/offline e o bloqueio de promoção até resolver os findings, sem instalação/importação/execução neste lote.

### Proveniência e composição estática do tarball Mol* 5.14.0

O [registo NPM da versão](https://registry.npmjs.org/molstar/5.14.0) identifica `gitHead` `1c8f9006168ce7a4d0e4fa590a4d413ec13eead7`, versão 5.14.0, licença declarada MIT e o tarball [molstar-5.14.0.tgz](https://registry.npmjs.org/molstar/-/molstar-5.14.0.tgz). O arquivo foi mantido em memória; os 17 849 399 bytes deram SHA-1 `cc3d046cb8f0753b58e80121ce3f7aa6e3d89f78` e SRI `sha512-ApmUlkulVo7Op2ZyIqxsZyoJTvi4xhS012E8g09VnbPJ7YfGsxO9vkzkoBAxm+4jEiobgtbjrFgLTcjYqEXfYg==`, coincidentes com os valores do registo. A comparação byte a byte confirmou `package/package.json` e `package/LICENSE` com [package.json](https://github.com/molstar/molstar/blob/1c8f9006168ce7a4d0e4fa590a4d413ec13eead7/package.json) e [LICENSE](https://github.com/molstar/molstar/blob/1c8f9006168ce7a4d0e4fa590a4d413ec13eead7/LICENSE) no commit indicado. Isto liga a identidade do arquivo ao registo e a dois ficheiros de origem; não é verificação das assinaturas NPM nem atestação assinada do processo de build. O registo expõe dois objetos de assinatura, não usados nesta análise, e não fornece `dist.attestations`.

A inspeção encontrou 6 528 ficheiros regulares e 84 750 809 bytes descompactados. O tarball inclui o viewer pré-compilado `build/viewer/molstar.js` (5 279 856 bytes), aplicações MVS, estilos, HTML e recursos. Também publica binários para 11 comandos, incluindo utilitários e servidores; portanto, o pacote NPM integral é mais amplo que o âmbito pretendido de viewer offline. O manifesto declara Node >=22 e dependências diretas que incluem ferramentas/servidores; o pacote não contém `package-lock.json` nem um ficheiro separado `NOTICE`, `COPYING` ou inventário de licenças de terceiros. O lock v3 da origem no `gitHead` tem 835 entradas não-raiz e as dependências diretas da raiz coincidem com o manifesto publicado, mas essa igualdade não prova que o lock foi usado para produzir o tarball.

O tarball contém quatro source maps (36 083 418 bytes no total), todos com `sourcesContent`: `molstar.css.map` (25 fontes), `molstar.js.map` (1 552), `mvs-stories.css.map` (26) e `mvs-stories.js.map` (1 422). Os dois mapas JS enumeram 78 famílias de pacotes em fontes `node_modules`; por nome, todas existem no lock fixado, correspondendo a 80 caminhos do lock. Os caminhos mapeados declaram 77 licenças MIT, uma Apache-2.0, uma ISC e uma 0BSD; a [comparação complementar](MOLSTAR.md) distingue os três candidatos por conteúdo, sem atestar a instalação. `glob` e `minimatch`, que surgem nos nove caminhos `dev` com findings OSV acima, não aparecem nas fontes dos dois mapas JS. Isto delimita a evidência do bundle observado. O workflow fixado acima confirma que a árvore dev entra no CI/build, mas não prova que os caminhos vulneráveis sejam exercidos nem que estes pacotes façam parte do viewer publicado; a ausência nos mapas também não exclui outros artefactos ou rotas de carregamento. Tampouco é um inventário completo de avisos. A inclusão de `sourcesContent` aumenta o conteúdo-fonte redistribuído e exige avaliar obrigações e necessidade de publicação. Ver a [comparação estática do viewer Mol*](MOLSTAR.md) com 301 fontes coincidentes em ficheiros e uma em mapas do pacote. A proveniência do build continua aberta.

**Resultado Mol* 5.14.0:** `TARBALL_DIGEST_MATCHED`, `SOURCE_MANIFEST_AND_LICENSE_MATCHED`, `VIEWER_STATICALLY_INVENTORIED`, `BUNDLE_NAMES_RECONCILED_BY_NAME`. Permanecem `BUILD_PROVENANCE_UNATTESTED`, `LOCK_TO_BUNDLE_PARTIAL`, `BUILD_TOOLCHAIN_PRESENT + EXPLOITABILITY_AND_BUNDLE_INCLUSION_OPEN`, `RESOURCE_RIGHTS_OPEN`, `SOURCE_MAP_DISCLOSURE_REVIEW_OPEN` e `OFFLINE_BEHAVIOR_UNVERIFIED`. Nenhum pacote foi instalado, importado, resolvido, compilado ou executado.

**Proposta R2 revista (não aprovada):** manter como objetivo um viewer offline separado e usar Mol* 5.14.0 apenas como baseline documental. Não promover o pacote NPM integral nem declarar o bundle viewer aprovado: isolar um artefacto viewer-only com manifesto e avisos próprios, provar a cadeia de build e a exposição dos findings, estabelecer direitos dos recursos e do `sourcesContent`, e testar offline após a revisão humana exigida. O tarball contém um viewer prebuilt, mas a inspeção estática não demonstra execução offline nem adequação como distribuição mínima. Nenhuma instalação, build, incorporação ou execução é autorizada por esta proposta.

### Aceitação das alternativas num único lote futuro

| Candidato | Requisito material que falta | Evidência necessária antes da seleção |
|---|---|---|
| RDKit conda-forge | Vínculo entre build e publicação dos quatro pacotes cp315 | Hashes recalculados: os dois bindings coincidem com os logs; os dois `librdkit` divergem do hash de build. Os artefactos originais do CI não estão retidos. A causa não foi estabelecida; `run_exports` Linux divergente é finding separado. `PARTIAL_BUILD_LINK + BUILD_HASH_MISMATCH + DOWNSTREAM_METADATA_FINDING` |
| RDKit conda-forge | Grafo efetivo, composição e seleção | Repodata/solver, fecho transitivo e composição binária por SO não verificados. Expat 2.11 fica fora do finding de versão analisado; ligação efetiva, libpng e cópias incorporadas não estão excluídos. Estado: `BLOCKED_EVIDENCE` |
| Mol* viewer | Findings de build e composição | Tarball SHA-1/SHA-512 e manifesto/licença comparados com o `gitHead`; viewer e quatro mapas estáticos inventariados. 78 nomes de pacotes conciliados com 80 caminhos do lock por nome; `glob`/`minimatch` ausentes dos dois mapas JS. Presença no workflow CI/build confirmada; mapping exato nome/versão, explorabilidade, inclusão no viewer, avisos, direitos dos recursos e operação offline continuam em aberto |
| OpenMM conda-forge | Ligação documental build→publicação e composição estática cp315 | Run 43277925604, quatro jobs oficiais; hashes do log, API e recálculo em memória coincidem (4/4). Payload por SO, plugins e dependências diretas inspecionados; 97/97 recursos por arquivo coincidem com a origem fixada. Falta atestação assinada, fecho transitivo, compatibilidade efetiva com hardware e direitos de cada recurso |
| OpenMM PyPI | Wheel estável cp314 e cadeia de build | Os dois hashes de wheel foram recalculados; o run 34641875867 e a receita estão identificados, mas os artefactos expiraram e os logs consultados não ligam os hashes ao build. PyPI continua sem wheel estável cp315 |

Estas propostas substituem as recomendações de distribuição R1–R3 apenas para decisão documental do proprietário; não alteram a escolha já documentada da arquitetura, a política de segurança ou o caminho crítico. A atualização técnica de OpenMM não elimina a necessidade de decisão item a item no SHA candidato, e o conflito de `librdkit` impede recomendar essa alternativa enquanto não houver nova evidência primária que explique os hashes. Nenhuma distribuição está pronta para integrar. Se a prova não puder ser obtida, manter o candidato bloqueado é mais rigoroso do que fechar um critério sem evidência.

### RDKit: alternativa por compilação da fonte oficial — avaliação documental (2026-12-21)

**Revisão técnica por agente — não independente.** Avaliação limitada aos ficheiros declarativos no release oficial [`Release_2026_09_3`](https://github.com/rdkit/rdkit/tree/2b54009e0b381fa12447402412dd0701d16f8138), commit `2b54009e0b381fa12447402412dd0701d16f8138`. O `license.txt` fixado (blob `a44b4f5514d036de96f06f3cded34f634fd14cde`) declara BSD 3-Clause para RDKit; não prova os termos das dependências.

| Área | Evidência no commit fixado | Lacuna para um build auditável |
|---|---|---|
| Ambiente documentado | [`Docs/Book/Install.md`](https://github.com/rdkit/rdkit/blob/2b54009e0b381fa12447402412dd0701d16f8138/Docs/Book/Install.md), blob `f57382afed38353459786e243e5bf22958399714`: CMake >=3.18, compilador C++20, cabeçalhos Python, SQLite e NumPy; os exemplos conda instalam nomes de pacotes sem versões nem lock de ambiente. | Toolchain, pacotes, solver, fecho transitivo e artefactos não estão fixados para Windows/Linux. |
| Bindings Python | [`CMakeLists.txt`](https://github.com/rdkit/rdkit/blob/2b54009e0b381fa12447402412dd0701d16f8138/CMakeLists.txt), blob `0568784c2c9afecfee31fef8915d60e175449d57`: wrappers Python e Boost.Python estão ligados por defeito; CMake pede Python >=3.9, NumPy e Boost >=1.81.0. As pesquisas CMake não usam `EXACT`. | Requer versões e builds efetivos de Python, NumPy e Boost fixados por SO, além de licença/avisos da composição binária. Uma versão mínima não é um lock. |
| Conteúdo obtido no configure/build | `better-enums` é referido por SHA Git completo `c35576bed0295689540b39873126129adfa0b4c8`. Porém, `RDK_BUILD_DESCRIPTORS3D` está ligado por defeito e, quando Eigen não é encontrado, [`External/Eigen/CMakeLists.txt`](https://github.com/rdkit/rdkit/blob/2b54009e0b381fa12447402412dd0701d16f8138/External/Eigen/CMakeLists.txt), blob `1d7ccf2a3440f648051eb562b4e0edcfadd163d3`, obtém Eigen 3.4.0 por tag Git superficial, sem SHA. `RDK_BUILD_CPP_TESTS` também está ligado por defeito; o CMake aceita um Catch2 instalado de série 3 ou obtém a tag v3.4.0 se não o encontrar. | É necessário fixar e fornecer todas as fontes antes do configure, impedir resolução de tags móveis, decidir as opções efetivamente necessárias e registar hashes dos inputs/outputs. Não se executou o fetch do CMake nem se verificou um build offline. |
| Componentes compilados | O CMake liga por defeito, entre outros, ChemDraw, CoordGen, MAE Parser, MolInterchange e PubChemShape; InChI, Avalon e PostgreSQL têm opções separadas. | Falta uma allowlist da operação `CCO`, composição efetiva, inventário de licenças/avisos e prova de que componentes opcionais foram excluídos. A licença de raiz não cobre automaticamente este conjunto. |

**Avaliação:** compilar a fonte no commit oficial poderia evitar depender diretamente das wheels PyPI do empacotador terceiro e do par `librdkit` conda-forge com hashes divergentes, mas a evidência atual não demonstra inputs reprodutíveis, build offline, composição licenciada ou binários equivalentes em qualquer SO. A compilação-fonte não é uma alternativa pronta nem uma correção dos findings: exige primeiro lock completo de dependências/toolchains, proveniência e hashes de saída, delimitação dos componentes e revisão dos termos. Não foi descarregado, compilado, instalado, importado ou executado upstream. R1 permanece a prioridade PyPI já aprovada documentalmente; esta secção não seleciona um novo caminho, não abre `RDKIT_PROVENANCE_GATE`, não altera autorizações nem fecha critério F01.1. O proprietário aprovou esta conclusão no HEAD `d2c5276868c4f8e6520f10e065a2f54099227283` (base `bd8577efa3dcfa44f479b800bf1a82836fd7f4c2`), registada na [issue #7, comentário #7907473723](https://github.com/croquete1/BioLab-Workbench/issues/7#issuecomment-7907473723). A PR #485 foi integrada em `1af147066a2817ea53a2ee27b56e0e1602c47c65`; CI pré-merge [50767278638](https://github.com/croquete1/BioLab-Workbench/actions/runs/50767278638) e pós-merge [50768973944](https://github.com/croquete1/BioLab-Workbench/actions/runs/50768973944) passaram 8/8 checks obrigatórios Windows/Linux e Rust; upstream-smoke foi ignorado pelo gate em ambos. A conclusão não é parecer jurídico nem autorização de execução.

## 5. Critérios residuais e sequência de decisão

A [comparação de alternativas](ALTERNATIVES.md) confirma a proveniência Sigstore de RDKit MinimalLib para WebAssembly e de quatro dependências candidatas do viewer. As wheels CPython, o build do viewer e os binários OpenMM continuam sem prova equivalente. Manter as restrições de execução e distribuição.

| Prioridade | Lacuna residual | Evidência de aceitação exigida | Estado |
|---|---|---|---|
| P0 RDKit | Associação documental das seis wheels ao build histórico | SHA-256 final coincidente nos logs e no PyPI, checkout e receita identificados | DOCUMENTARY_MATCH (6/6; não atestação) |
| P0 RDKit | Bibliotecas ligadas, licenças e avisos efetivos | Inventário estático parcial das wheels PyPI cp315 x64: 149 objetos ELF e 156 PE, imports/alcance no arquivo e dois textos de licença identificados. Código de terceiros ligado estaticamente, escopo BSD/MIT, avisos por componente, direitos e resolução efetiva continuam sem prova | PARTIAL_STATIC_INVENTORY + BLOCKED_EVIDENCE |
| P0 RDKit alternativa | Associação build→publicação cp315 | Os dois bindings coincidem com hash de build/API/bytes recalculados; os dois `librdkit` não coincidem com o log. O arquivo publicado bate com API e recálculo, mas os artefactos originais CI expiraram/não estão retidos. A causa permanece desconhecida | PARTIAL_BUILD_LINK + BUILD_HASH_MISMATCH |
| P0 RDKit alternativa | `run_exports`, resolução e grafo | Linux exporta `h9b810ca_0`, enquanto build/binding usam `h61648e3_0`; é um finding downstream separado. Repodata, solver e grafo transitivo não verificados | DOWNSTREAM_METADATA_FINDING + BLOCKED_EVIDENCE |
| P0 RDKit PyPI | Fixação e segurança do build Windows cp315 | `vcpkg.json` não fixa baseline/versões; configuração e imagem/ações de build não são fixadas; workflow declara `contents: write` e expõe `GITHUB_TOKEN`, embora as permissões efetivas em PRs de forks sejam read-only por defeito. Os logs preservam versões observadas, não uma resolução reproduzível | BLOCKED_BUILD_INPUTS + WORKFLOW_AUTHORITY_REVIEW |
| P0 RDKit alternativa | Seleção da distribuição corrigida | Revisão documental no regime F01 assistido dos artefactos, composição/fecho transitivo por SO, avisos e licenças sem findings aplicáveis não resolvidos, incluindo libpng e código estaticamente ligado | BLOCKED_EVIDENCE |
| P0 Mol* | Resolução declarada no lock da release e omissões de licença | Release 5.14.0 publicada; 835 entradas, 833 com licença declarada e 2 omissões documentadas por fontes das versões exatas; sem verificação de tarballs | DOCUMENTARY_INVENTORY |
| P0 Mol* | Avisos OSV da resolução 5.14.0 | 8 correspondências por par/aviso, 18 por caminho/aviso em 9 caminhos `dev`, 5 GHSAs; zero em 104 pares não-dev. Presença na cadeia CI/build confirmada; explorabilidade e composição efetiva do viewer permanecem abertas | PARTIAL_SCAN + BUILD_TOOLCHAIN_PRESENT + EXPLOITABILITY_AND_BUNDLE_INCLUSION_OPEN |
| P0 Mol* | Bundle ↔ resolução exata e recursos | Inventário estático parcial: tarball verificado por digest NPM; 78 famílias do mapa JS correspondem por nome a 80 caminhos lock, a [comparação das fontes](MOLSTAR.md) distingue a candidata 5.0.0 de escape-string-regexp das outras duas versões. O tarball não contém lock/attestation; quatro mapas têm `sourcesContent`. Faltam proveniência do build, manifesto/avisos completos, direitos dos recursos e decisão sobre fontes incluídas | PARTIAL_STATIC_RECONCILIATION + BUILD_AND_RIGHTS_OPEN |
| P0 OpenMM PyPI | Origem do build e ligação aos bytes publicados cp314 | Commit, workflow e run 34641875867 documentados; artefactos expiraram e os logs consultados não ligam os SHA-256 recalculados ao run | BUILD_TRACE_DOCUMENTED + ARTIFACT_TO_BUILD_LINK_BLOCKED |
| P0 OpenMM conda-forge | Origem do build e ligação aos bytes publicados cp315 | Feedstock PR #187, commit `1ad7774`, run 43277925604 e quatro jobs identificados; hashes do pacote coincidem entre log, API e recálculo em memória, sem atestação assinada | BUILD_HASH_MATCHED (4/4; DOCUMENTARY, NOT ATTESTED) |
| P0 OpenMM conda-forge | Inventário estático do pacote cp315 | 690 entradas/24 nativos por arquivo Linux e 669/20 por arquivo Windows; plugins e dependências diretas registados; [imports ELF/PE](TOOLCHAIN.md#dependências-nativas-dos-candidatos-cpython-315-x64) identificados nos 88 objetos, sem resolução transitiva | STATIC_MANIFEST_INVENTORIED + DEPENDENCY_CLOSURE_OPEN |
| P0 OpenMM PyPI | Hashes, imports diretos e recursos | SHA-256 dos wheels cp314 conferidos com PyPI; 16 binários por wheel analisados sem erros de parsing; imports externos diretos incluem OpenCL e runtimes; 97 ficheiros (84 XML/13 PDB) coincidem com a origem fixada | HASH_MATCHED + DIRECT_IMPORTS_INVENTORIED + SOURCE_CONTENT_MATCHED; fecho transitivo não resolvido |
| P0 OpenMM conda-forge | Recursos e direitos de distribuição | 97/97 ficheiros de cada artefacto coincidem com a árvore-fonte; marcadores XML identificam alguns pacotes de origem, mas não atribuem direitos. `Licenses.txt` coincide com o upstream; termos não mapeiam cada parâmetro/estrutura. Excluir recursos sem direitos demonstrados ou obter termos por conjunto | SOURCE_CONTENT_MATCHED + RESOURCE_RIGHTS_BLOCKED |
| P0 OpenMM AMOEBA | Proveniência e âmbito dos parâmetros | Seis XML AMOEBA declaram nomes de origem `amoebabio09.prm`, `amoebapro13.prm` e `amoebabio18.prm`; `iamoeba.xml` não declara fonte. A licença oficial Tinker restringe o software licenciado, mas não há prova de que cubra os XML convertidos OpenMM. Excluir estes recursos de artefactos BioLab ou obter esclarecimento escrito aplicável | AMOEBA_SOURCE_NAMES_IDENTIFIED + TINKER_LICENSE_SCOPE_UNRESOLVED |
| P0 OpenMM | Textos de licença incluídos no pacote | `Licenses.txt`, `GPL.txt` e `LGPL.txt` dos quatro arquivos cp315 coincidem byte a byte com os blobs na origem fixada; hashes registados acima. Confirma presença e identidade dos avisos, não a aplicabilidade por componente | LICENSE_TEXTS_MATCHED (12/12) |
| P0 OpenMM | Direitos dos dados e parâmetros | Os documentos de licença não atribuem termos aos 97 recursos. A política wwPDB cobre dados do arquivo PDB sob CC0, mas não existe mapeamento dos 13 PDB OpenMM a entradas/fonte do arquivo nem prova de correspondência; não redistribuir recursos até verificar direitos ou excluí-los do âmbito | RESOURCE_RIGHTS_BLOCKED + PDB_ARCHIVE_MAPPING_UNVERIFIED |
| P0 RDKit PyPI | Triagem de segurança de libpng/Expat nos grafos de build | As strings/recursos da wheel Windows cp315 indicam Expat 2.10.0 e libpng 1.6.59, em versões que corrigem os avisos citados; Conan inclui Expat 2.7.5 e cópia estática não foi excluída. Linux não declara Expat/libpng em `DT_NEEDED`, sem excluir ligação estática. No conda-forge, Expat direto observado é 2.11 e libpng transitivo continua por confirmar | PARTIAL_VERSION_METADATA + STATIC_LINKAGE_OPEN |
| P0 F01.1 | Segurança integral dos candidatos e dos artefactos incorporados | Mol* tem consulta OSV exata ao lock 5.14.0; RDKit/OpenMM têm evidência documental adicional de build e conteúdo, não auditoria integral de CVEs, binários, dependências embutidas ou exposição de findings dev | PARTIAL_SECURITY_AUDIT |
| P0 F01.2/F02.3 | Execução autorizada e isolamento aplicável | O harness sintético da #454 foi revisto no SHA exato e passou CI 8/8 em Windows/Linux. Proveniência RDKit bloqueada antes da autorização por SO; os smoke tests upstream não foram executados | BLOCKED_PROVENANCE + BLOCKED_OWNER_SCOPE_APPROVAL + UPSTREAM_NOT_RUN |
| P0 F01.3 | Decisão ADR e contrato de mensagens | A opção B foi aprovada em #111. A #457 provou o protocolo v1 por processo sintético (seis testes, CI pré/pós 8/8); não prova compatibilidade upstream, isolamento F02.3 ou execução científica | ARCHITECTURE_DECIDED + SYNTHETIC_CONTRACT_PROVEN; F01.1/F01.2 GATES_OPEN |

Não são novos critérios do roadmap. Os estados distinguem ausência de prova de decisão negativa e de falha executada. Sem garantia de que os três candidatos venham a ser selecionados. Os oito candidatos restantes mantêm as decisões documentais da #111, sem alteração de prioridade ou exclusão definitiva de fases.

### Verificação da elegibilidade da F01.2 em 2026-12-21

O runner bloqueia a execução antes de consultar a autorização enquanto vigorar `blocked-no-pypi-attestation`. Nenhuma das seis wheels cp315 x64 Linux/Windows observadas anuncia proveniência no PyPI. Após resolver este bloqueio e rever os recursos permitidos, é necessária aprovação separada por SO.

O [índice JSON PyPI](https://pypi.org/simple/rdkit/) com Accept application/vnd.pypi.simple.v1+json contém pares 2026.9.1, 2026.9.2 e 2026.9.3 com cp315-cp315 para manylinux x86_64 e win_amd64. Nenhum tem campo provenance preenchido. Para os dois nomes completos da 2026.9.3 em [RDKIT_WHEELS](../../scripts/f01_artifact_smoke.py), GET em `https://pypi.org/integrity/rdkit/2026.9.3/{filename}/provenance` devolveu HTTP 404. Os pedidos de atestação por SHA-256 ao repositório do empacotador no GitHub também devolveram 404, resultado inconclusivo sobre outros canais ou permissões. Os hashes dos logs não substituem a atestação.

Reproduzir o plano sem executar o candidato com `python -m scripts.f01_artifact_smoke --plan`. Os SHA-256 dos âmbitos bloqueados na base d96863a (substituídos a 2026-12-26, ver secção seguinte) eram `4cdc9b1f46bf8cfeb4f51b2806c84f5a60c3cf7622f0cb14b9e3df44666efa40` para Linux e `4a01732c28f1af029126a5c16f922c6fdd345067ab9ea6b0a8716f7ac71628a5` para Windows. A elegibilidade integra o hash. Não solicitar aprovação com estes valores. Uma distribuição com prova de origem verificável exige nova validação, revisão do runner e regeneração do plano no SHA final.

### Aceitação da proveniência sem atestação — 2026-12-26

Em regime de smoke tests F01.2 assistidos (AGENTS.md, [#578](https://github.com/croquete1/BioLab-Workbench/pull/578)), o proprietário aceitou a limitação das duas wheels fixadas em `RDKIT_WHEELS` (`rdkit-2026.9.3-cp315-cp315-manylinux_2_28_x86_64.whl`, SHA-256 `fe1be414…b75e5`, e `rdkit-2026.9.3-cp315-cp315-win_amd64.whl`, SHA-256 `7cfd04e1…30871`): origem oficial PyPI e hash fixado, sem atestação do publicador. O gate passa a `owner-accepted-unattested`. Isto não é verificação de proveniência: o plano e cada resultado de smoke registam `provenance_limitation`, e `verified` fica reservado a uma atestação real. Os âmbitos da #579 eram `62f132f315f6d1919d9bf8a179924ba87d858712f4bb783eadad9c0b101425c3` (Linux) e `18eaa9ce6db33a622c8ff068349fec867664e4b6640dc1ce1aab5aceb94dba06` (Windows), substituídos depois de juntar o NumPy (ver secção seguinte). A execução continua a exigir o dispatch do proprietário na main e um comentário de aprovação exato por SO e SHA no issue #7, gerado por `--plan` depois do merge. A aceitação não abrange modelos, pesos, datasets nem os restantes componentes F01.1.

### Decisões delegadas pelo proprietário — avaliação F01.2

No comentário [7873764266](https://github.com/croquete1/BioLab-Workbench/issues/7#issuecomment-7873764266), o proprietário aprovou prioridades R1/R2/R3 apenas no SHA base `cc6abc0e11f8d80cd6ec78fe359d5b10a47b3ff0`; a revisão posterior pediu alterações. Em chat, a 2026-12-19, o proprietário instruiu o agente a decidir e corrigir as lacunas para fechar F01. Esta instrução é registada como delegação de decisão para este lote, não como aprovação científica independente, parecer jurídico ou licença de redistribuição. As decisões abaixo baseiam-se na evidência documentada no HEAD revisto `16cbba1aad701bf1791f40e140693c5ccf4fa5d1` e delimitam **candidatos de smoke test F01.2**, não seleções de integração:

- **R1 — RDKit:** usar a distribuição PyPI 2026.9.3 CPython 3.15 x64 como primeiro candidato de avaliação, porque os seis hashes de wheels coincidem com os logs oficiais e o par `librdkit` conda-forge tem conflito de hash sem causa demonstrada. A inspeção adicional confirmou os hashes, `RECORD` e imports estáticos das duas wheels cp315 x64, mas identificou `BSD-3-Clause` no metadata e um `LICENSE.md` MIT sem âmbito explícito. Suspender a consideração dos dois arquivos `librdkit` conda-forge até explicação primária. A escolha para smoke test não aprova a wheel para integração; fecho transitivo, avisos/direitos de componentes, âmbito das licenças, findings, proveniência atestada e compatibilidade continuam abertos.
- **R2 — Mol*:** limitar a avaliação ao viewer prebuilt 5.14.0 e excluir os 11 comandos, servidores, MVS stories e source maps do artefacto-alvo inicial. Os source maps contêm `sourcesContent`; a ausência de `glob`/`minimatch` nos mapas JS não limpa a cadeia de build. A distribuição final fica bloqueada por proveniência, resolução exata, avisos/avisos terceiros, direitos dos recursos e prova de funcionamento offline.
- **R3 — OpenMM:** usar os arquivos conda-forge estáveis 8.6.1 CPython 3.15 x64 como candidato de smoke test, pois os quatro hashes coincidem entre API, logs e bytes recalculados. Manter as wheels PyPI CPython 3.14 como alternativa comparativa externa, sem instalá-las neste lote. O smoke test deve usar somente sistema sintético, sem ler/redistribuir os 97 recursos; direitos desses recursos, avisos por componente, fecho transitivo e compatibilidade de hardware continuam abertos.

Estas decisões delimitam candidatos para avaliação, sem aprovar integração ou redistribuição. O harness da #454 foi revisto pelo proprietário como revisor humano qualificado no SHA `7306c5be5cf4f3a7dc98f03c805fe6c80311b127`, passou CI pré/pós-merge 8/8 e prova apenas payloads sintéticos. Continua sem aprovação separada do âmbito, comandos e recursos por SO para instalar, importar ou executar upstreams. F01.1 mantém direitos e dependências por resolver; F01.3 tem a decisão ADR e a prova sintética do protocolo registadas, mas a aceitação continua sujeita aos gates F01.1/F01.2 e de integração aplicáveis. A contagem da checklist não muda nesta atualização.

### Revisão técnica desta atualização

Revisão por agente — não independente, conforme exceção documental da manutenção. As alterações OpenMM anteriores foram feitas sob a reserva [#7874053431](https://github.com/croquete1/BioLab-Workbench/issues/7#issuecomment-7874053431) e a reserva complementar de estado [#7875703509](https://github.com/croquete1/BioLab-Workbench/issues/7#issuecomment-7875703509). Esta atualização Mol* foi feita sob a reserva [#7875839109](https://github.com/croquete1/BioLab-Workbench/issues/7#issuecomment-7875839109), com base `cc6abc0e11f8d80cd6ec78fe359d5b10a47b3ff0`; diffs revistos contra o HEAD anterior da PR #453. Finding Mol* delimitado por verificação in-memory do tarball, digests do registo, comparação dos ficheiros de origem, inventário de mapas e cruzamento de nomes com o lock. Não foram verificadas assinaturas, executado upstream, resolvido o lock, demonstrada proveniência de build ou apurados direitos de todos os componentes/recursos. Findings ainda abertos: divergência `librdkit`, direitos dos recursos OpenMM e Mol*, versões exatas lock→bundle, exposição na cadeia de build, source maps, composição transitiva, adequação a hardware, segurança integral e revisão/execução isolada F01.2. A decisão de candidatos para avaliação foi tomada pelo agente sob instrução expressa do proprietário no chat de 2026-12-19; não é aprovação de integração, parecer jurídico ou autorização de smoke tests. Nenhum critério foi fechado nesta atualização documental.

### Revisão técnica da composição RDKit PyPI cp315 — 2026-12-20

Revisão por agente — não independente. Reserva [#7886501970](https://github.com/croquete1/BioLab-Workbench/issues/7#issuecomment-7886501970), base `ba0bc7b4f4c9e08488c734bb211bbbe9849ed561`; foram revistos os diffs de `docs/F01-DISTRIBUTIONS.md` e `docs/STATUS.md` contra essa base. Os artefactos foram lidos apenas em memória; verificaram-se hash/tamanho PyPI, todas as linhas SHA-256/tamanho de `RECORD`, cabeçalhos ELF/PE e as tabelas `DT_NEEDED`/Import. O texto BSD coincide com o blob RDKit `a44b4f5514d036de96f06f3cded34f634fd14cde`; o texto MIT coincide com o blob do empacotador `7a9bc9383d5bad6aa2014c1533653ad35fc40946`. Não foram verificadas atestações, imports diferidos ou dinâmicos, composição estaticamente ligada, versões binárias de todos os componentes, avisos completos, direitos ou funcionamento em runtime. A diferença de âmbito BSD/MIT é registada como finding documental, sem conclusão jurídica. Nenhum critério foi fechado.

### Revisão técnica da fixação vcpkg e do workflow RDKit Windows — 2026-12-20

Revisão por agente — não independente. Base BioLab `d39df3c9eed14be54831efe91df8275fda964f5d`; fontes primárias fixadas no empacotador `kuelumbus/rdkit-pypi` `555c515cc082c6e48460b0215047f990d90ab449`. Foram lidos `vcpkg.json`, `.github/workflows/wheels.yml` e os logs Windows cp315/cp313 do run `45970542734`; confirmou-se que não há baseline, restrições/overrides de versão ou `vcpkg-configuration.json`. O workflow usa label `windows-2022`, tags móveis de actions, permissão `contents: write` ao nível de workflow e variável `GITHUB_TOKEN` disponível ao job de build; o token de PRs de forks é read-only por defeito segundo a documentação do GitHub. Os logs documentam pins e fingerprints ABI observados, que não são um lock nem hashes de artefactos. Finding de cadeia de fornecimento e reprodutibilidade; não se afirma exploração, corrupção ou falha da wheel. O proprietário aprovou em regime F01 assistido esta recomendação no comentário [#7888795118](https://github.com/croquete1/BioLab-Workbench/pull/462#issuecomment-7888795118): exigir evidência de inputs fixados ou mitigação local, privilégio mínimo efetivo e proveniência verificável antes de qualquer smoke test. A aprovação mantém RDKit PyPI como R1; não seleciona distribuição, não aprova redistribuição nem autoriza instalação/importação/execução. A PR #462 foi aprovada no HEAD `6701ac00ac6dd9d3ee12a38bb33655da93696ee8` e integrada por squash em `ce1e6fa9f9f01a8cc8e4619aaf78cfb02365be61`. Sem interpretação jurídica e sem critério fechado.

### Revisão técnica dos avisos Mol* na cadeia de build — 2026-12-20

Revisão por agente — não independente. Base BioLab `dd6e7ff9aee71750f5b6cf8f92f79d91eb27b53a`; gitHead Mol* 5.14.0 `1c8f9006168ce7a4d0e4fa590a4d413ec13eead7`; `.github/workflows/node.yml`, blob `e23b6adf867623cf7cd11b245b4757caf233fad7`. A leitura estática confirmou que o workflow em PRs executa `npm ci`, lint, Jest e build, sem omitir explicitamente dependências dev; os nove caminhos OSV vulneráveis são marcados `dev` na lock exata. Fica confirmada a presença na cadeia CI/build. Não foram demonstrados exploração, entrada adversarial aos caminhos, nem inclusão no viewer distribuído. As ações estão em tags `@v2` sem pins SHA e o workflow não declara `permissions`. Não foi executado código upstream, instalado pacote nem descarregado tarball. R2 permanece viewer prebuilt/offline e bloqueada para promoção até resolução dos findings; nenhum critério foi fechado.

## NumPy no smoke test RDKit — 2026-12-26

O primeiro dispatch aprovado ([run 51982398767](https://github.com/croquete1/BioLab-Workbench/actions/runs/51982398767), SHA `4edaa1d`) falhou nos dois sistemas antes de qualquer resultado. Não houve execução fora do isolamento.

- **Linux:** o container terminou com código diferente de zero. A causa provável é a ausência de NumPy: o `rdkit/rdBase.so` liga-se a `libboost_numpy315.so.1.85.0` e o Boost.NumPy importa o NumPy no arranque. Esta leitura é estática, porque o `--log-driver none` não guarda a saída.
- **Windows:** o runner é lançado com `python -m`, por isso `f01_artifact_smoke` era carregado duas vezes (como `__main__` e como `scripts.f01_artifact_smoke`). As duas classes `WheelSpec` nunca eram iguais e o `f01_sandbox` recusava sempre a especificação. O ponto de entrada passa a delegar no módulo importado.

Por decisão do proprietário (cartão de 2026-12-26 17:29 UTC), o candidato inclui agora as wheels NumPy 2.5.5 já inventariadas no [fecho de dependências](../../scripts/f01_wheel_closure.py): `9c3e1ac3…6fcdc` (Linux) e `ae9cfe4e…6fdca` (Windows). Estas wheels têm atestação PyPI publicada com o publicador `numpy/numpy-release`, mas o runner não verifica a assinatura e o hash continua a ser o controlo. A dependência é extraída com as mesmas verificações do RDKit e junta-se à árvore sem sobrepor caminhos. A sonda confirma `numpy.__version__ == "2.5.5"` antes de importar o RDKit. Os âmbitos da #580 eram `040ad0ac…7ac1` (Linux) e `5a50c249…5065` (Windows), substituídos na secção seguinte. As aprovações anteriores do #7 deixam de corresponder e é preciso gerar outras com `--plan` depois do merge.

## Segundo smoke test RDKit — 2026-12-26

O segundo dispatch aprovado ([run 51985713423](https://github.com/croquete1/BioLab-Workbench/actions/runs/51985713423), SHA `c8a164e`) já correu o RDKit com o NumPy nos dois sistemas, mas nenhum resultado foi aceite:

- **Windows:** a sonda terminou e devolveu o resultado, que o validador recusou. A causa é que `rdBase.rdkitVersion` devolve `2026.09.3`, com o mês em dois dígitos, e o validador comparava com a versão PyPI `2026.9.3`. A própria sonda já exigia `2026.09.3`. O validador passa a usar `RDKIT_RUNTIME_VERSION`.
- **Linux:** o container terminou com código 0, mas o `docker cp` não lê ficheiros em tmpfs, por isso o resultado escrito em `/tmp` nunca podia ser recolhido. O resultado passa a sair pelo stdout, com o mesmo marcador do Windows, num log `json-file` limitado a 64 KiB e a um ficheiro. O `docker inspect` exige essa configuração. Em caso de falha, o erro mostra a última linha do stderr do candidato, com no máximo 300 caracteres ASCII imprimíveis.

Isolamento, limites e entradas mantêm-se. Os novos âmbitos são `4e4b23de24fa5fc5c09353b2d186e27d697e50656d9766e57af889d4e5eec498` (Linux) e `60119f404ca417dac69b63a27dcacf9be5079084696124ad1776ebb122b1d5bb` (Windows), e as aprovações têm de ser refeitas.

## Resultado do smoke test RDKit — 2026-12-26

Este smoke test F01.2 corre em regime assistido e não é independente. A evidência é medição de software, não validação científica.

O [run 51989550959](https://github.com/croquete1/BioLab-Workbench/actions/runs/51989550959) passou nos dois sistemas. Foi despoletado pelo proprietário na main (`0b25824`), com as aprovações exatas por SO no #7 ([Linux](https://github.com/croquete1/BioLab-Workbench/issues/7#issuecomment-8100129204), [Windows](https://github.com/croquete1/BioLab-Workbench/issues/7#issuecomment-8100132208)). Os registos completos dos dois sistemas estão em [f01-rdkit-smoke.json](data/f01-rdkit-smoke.json).

| Medida | Linux (ubuntu-24.04, Docker) | Windows (windows-2025, AppContainer) |
|---|---|---|
| RDKit / Python | 2026.09.3 / 3.15.3 | 2026.09.3 / 3.15.3 |
| Entrada sintética | `CCO`: 3 átomos, C2H6O | `CCO`: 3 átomos, C2H6O |
| Rede durante a execução | bloqueada (`--network none`) | bloqueada (sem capacidades de rede) |
| Tempo da sonda / CPU | 544 ms / 0,69 s | 435 ms / 0,34 s |
| Pico de memória | 63,7 MiB de RSS (limite de 512 MiB) | 42,9 MiB de working set, 123 MiB de commit (limite de 512 MiB) |
| Árvore RDKit + NumPy | 130 145 939 bytes | 102 265 874 bytes |
| Disco | rootfs só de leitura, tmpfs de 32 MiB | VHDX de 1 GiB, com 949 538 816 bytes livres no fim |
| GPU/VRAM | indisponível, sem passthrough | indisponível no runner |
| Limpeza | container removido | 0 processos ativos depois da sonda |

Incompatibilidades e falhas registadas pelo caminho, todas corrigidas no runner e nenhuma no RDKit: o NumPy é uma dependência obrigatória (#580); a versão de runtime é `2026.09.3` e não a versão PyPI (#581); o `docker cp` não lê tmpfs (#581); havia uma cópia dupla do módulo com `python -m` no Windows (#580).

Limitações: as wheels RDKit não têm atestação do publicador (aceite pelo proprietário); a assinatura da atestação NumPy não é verificada pelo runner; o teste cobre uma única operação sintética. A F01.2 continua aberta, porque o OpenMM e o Mol* ainda não têm smoke tests.

## Preparação do smoke test OpenMM — 2026-12-26

Este runner segue o regime de smoke tests F01.2 assistidos e não é revisão independente. O proprietário aceitou as duas wheels OpenMM sem atestação (cartão de 2026-12-26 19:07 UTC, «OpenMM já, Mol* a seguir»), e o gate passa a `owner-accepted-unattested`. Isto aceita a limitação, não a verifica, e o resultado de cada smoke regista-a.

- **Artefactos:** as wheels PyPI OpenMM 8.6.1 cp314 já inventariadas acima (`openmm-8.6.1-cp314-cp314-manylinux_2_34_x86_64.whl`, `85fa5b75…a1ae2`; `openmm-8.6.1-cp314-cp314-win_amd64.whl`, `291e40e9…2cc8c`). Não há wheel estável cp315. A consulta `https://pypi.org/integrity/openmm/8.6.1/<ficheiro>/provenance` não devolve atestação para nenhuma das duas; o empacotador publica com Twine à mão. A dependência é NumPy 2.5.5 cp314 (`c48960d4…f4abe` e `20145b11…bc710`), com atestação PyPI do publicador `numpy/numpy-release`, cuja assinatura o runner não verifica.
- **Runtime:** CPython 3.14.11, a mesma série do job `python-recent`. No Linux é a imagem `python@sha256:1a2244eb9c1f40330594e20bc12c862ec8c3aba4ad6f8d027305f24e5330f561` (índice `3.14.11-trixie`), com o entrypoint `/usr/local/bin/python3.14`. No Windows é o `setup-python` com 3.14.11. O workflow só aceita `candidate` como escolha fechada (`rdkit` ou `openmm`) e confirma a versão exata antes do smoke.
- **Operação:** a sonda usa só a plataforma `Reference`. Cria duas partículas abstratas de massa 1 com uma ligação harmónica (r0 = 0,1 nm, k = 1000 kJ/mol/nm²), a 0,12 nm. Confirma a energia potencial de 0,2 kJ/mol, faz 10 passos Verlet de 1 fs e verifica que a energia total não deriva. Não usa `openmm.app`, campos de força, PDB nem CUDA/OpenCL. O plugin OpenCL vem na wheel mas não é selecionado.
- **Isolamento e limites:** os mesmos do RDKit (Docker sem rede, rootfs só de leitura e tmpfs no Linux; AppContainer, Job Object e VHDX no Windows; 512 MiB, 32 processos e 45 s).
- **Verificação estática:** `inspect_wheel` aceita as quatro wheels: OpenMM com 87 292 416 e 86 426 472 bytes expandidos, NumPy com 52 766 434 e 42 007 678 bytes. Nada foi importado nem executado.
- **Âmbitos com o gate aberto:** `70df7506196030b44542112384eb070020254f840bded73f27e0432bab7f07c8` (Linux) e `a3869351581a1e57b7c881c8b3d9fe197099881ac417127562f82ac3a49c8889` (Windows). Com o gate fechado eram `a288915b…3f39` e `645ddaa3…fc10`.

## Resultado do smoke test OpenMM — 2026-12-26

Este smoke test F01.2 corre em regime assistido e não é independente. A evidência é medição de software, não validação científica.

O [run 52005943710](https://github.com/croquete1/BioLab-Workbench/actions/runs/52005943710) passou nos dois sistemas. Foi despoletado pelo proprietário na main (`9f4d328`), com `candidate=openmm` e as aprovações exatas por SO no #7 ([Linux](https://github.com/croquete1/BioLab-Workbench/issues/7#issuecomment-8101387130), [Windows](https://github.com/croquete1/BioLab-Workbench/issues/7#issuecomment-8101389195)). Antes disso, o [run 51997198277](https://github.com/croquete1/BioLab-Workbench/actions/runs/51997198277) usou por engano `candidate=rdkit` com as mesmas aprovações e foi recusado nos dois SO antes de qualquer descarga. Isto confirma que uma aprovação não serve para outro candidato. Os registos estão em [f01-openmm-smoke.json](data/f01-openmm-smoke.json).

| Medida | Linux (ubuntu-24.04, Docker) | Windows (windows-2025, AppContainer) |
|---|---|---|
| OpenMM / Python | 8.6.1 / 3.14.11 | 8.6.1 / 3.14.11 |
| Operação sintética | Reference; 2 partículas; 0,2 kJ/mol; 10 passos | Reference; 2 partículas; 0,2 kJ/mol; 10 passos |
| Rede durante a execução | bloqueada (`--network none`) | bloqueada (sem capacidades de rede) |
| Tempo da sonda / CPU | 416 ms / 0,53 s | 420 ms / 0,48 s |
| Pico de memória | 67,4 MiB de RSS (limite de 512 MiB) | 60,6 MiB de working set, 144 MiB de commit (limite de 512 MiB) |
| Árvore OpenMM + NumPy | 140 058 850 bytes | 128 434 150 bytes |
| Disco | rootfs só de leitura, tmpfs de 32 MiB | VHDX de 1 GiB, com 924 626 944 bytes livres no fim |
| GPU/VRAM | indisponível, sem passthrough | indisponível no runner |
| Limpeza | container removido | 0 processos ativos depois da sonda |

Incompatibilidades registadas: não há wheel OpenMM cp315, por isso o runtime é CPython 3.14.11. A wheel traz o plugin OpenCL, que não é selecionado. Limitações: as wheels OpenMM não têm atestação (aceite pelo proprietário), as licenças por componente continuam por resolver (F01.1) e o teste cobre uma única operação sintética. A F01.2 continua aberta até ao smoke test do Mol*.

## Preparação do smoke test Mol* — 2026-12-26

Este runner segue o regime de smoke tests F01.2 assistidos e não é revisão independente. O proprietário aceitou os dois tarballs npm sem atestação (cartão de 2026-12-26 21:06 UTC, «Sim, Mol* 5.13.1 e tslib 2.8.1»), e o gate `MOLSTAR_PROVENANCE_GATE` fica `owner-accepted-unattested`. Isto aceita a limitação, não a verifica.

- **Artefactos:** [molstar-5.13.1.tgz](https://registry.npmjs.org/molstar/-/molstar-5.13.1.tgz), 17 782 753 bytes, SHA-256 `08e9292fb427bbebe9e1ecaef9e1b1066e2323dc4327e83692c4a5c3f14fff4e`; [tslib-2.8.1.tgz](https://registry.npmjs.org/tslib/-/tslib-2.8.1.tgz), 18 477 bytes, SHA-256 `66f635d5eeabae44807534976913a102cf615b9a045368359c9f79ae6ee2119e`. O runner confere também a integridade sha512 publicada pelo registo npm. O registo não devolve atestação de proveniência para nenhum dos dois.
- **Instalação:** sem npm e sem scripts de instalação. O runner aceita só ficheiros e diretórios regulares sob `package/`, recusa ligações, travessias, nomes reservados do Windows e duplicados sem distinção de maiúsculas, e confirma o nome e a versão no `package.json`. Do Mol* instala apenas o `package.json`, a `LICENSE` e o fecho estático dos `require()` literais de quatro módulos `lib/commonjs` (leitor CIF, modelo mmCIF, `Structure` e tarefas). São 299 ficheiros e 2 040 418 bytes (2 130 777 com o tslib), com a lista de caminhos fixada pelo SHA-256 `c8fc3d8b834bda0f3a1c30efb2eb280479693e55216ee3669452de385c8a82ab`. O único `require` externo do fecho é o `tslib`, instalado completo. O viewer, o WebGL e os bundles de `build/` ficam de fora.
- **Runtime:** Node v22.24.0. No Linux é a imagem `node@sha256:c88745c2d38bc82ba20d2bdfdb18423b1d2b8968dbcfc6dbae140044ed14b31e` (índice `22.24.0-bookworm-slim`), com o entrypoint `/usr/local/bin/node`. No Windows é o `node.exe` do runner, copiado para o VHDX só se o SHA-256 coincidir com o [publicado](https://nodejs.org/dist/v22.24.0/SHASUMS256.txt) (`f691be79…a825`), e lançado dentro do mesmo AppContainer por um wrapper Python. O CPython 3.15.3 do workflow só orquestra. As duas plataformas usam `--disable-wasm-trap-handler --preserve-symlinks`. O segundo evita que o `require()` resolva o caminho real até à raiz do VHDX, que o AppContainer não pode ler (EPERM no run 52035156514); a árvore do candidato não tem ligações.
- **Operação:** a sonda lê um bloco mmCIF sintético de três átomos (C, C, O; componente `UNL`), constrói a trajetória e `Structure.ofModel`, e confirma 1 frame, 3 átomos, 3 elementos e os símbolos `C,C,O`. Antes de carregar o Mol*, confirma que a escrita no `package.json` falha e que a ligação a 1.1.1.1:443 é recusada.
- **Isolamento e limites:** os mesmos do RDKit e do OpenMM (Docker sem rede, rootfs só de leitura e tmpfs no Linux; AppContainer, Job Object e VHDX no Windows; 512 MiB, 32 processos e 45 s).
- **Verificação estática:** o fecho foi lido como texto a partir do tarball descarregado, sem executar código. Nada foi instalado, importado ou executado.
- **Âmbitos:** `598d195e7e1d162193ce3b9bdbec331178dfee977e996a90dfbf39dfda5f2deb` (Linux) e `c333d18595102accb6e6a527f053cbda57da7a39f3bbebff397d9fd79afd5bbb` (Windows). A limitação registada no âmbito descreve os tarballs npm, e não wheels PyPI (correção da #585 antes de qualquer aprovação).

## Resultado do smoke test Mol* — 2026-12-27

Este smoke test F01.2 corre em regime assistido e não é independente. A evidência é medição de software, não validação científica.

O [run 52038213840](https://github.com/croquete1/BioLab-Workbench/actions/runs/52038213840) passou nos dois sistemas. Foi despoletado pelo proprietário na main (`ca64ce0`), com `candidate=molstar` e as aprovações exatas por SO no #7 ([Linux](https://github.com/croquete1/BioLab-Workbench/issues/7#issuecomment-8108398963), [Windows](https://github.com/croquete1/BioLab-Workbench/issues/7#issuecomment-8108400172)). Os registos estão em [f01-molstar-smoke.json](data/f01-molstar-smoke.json).

| Medida | Linux (ubuntu-24.04, Docker) | Windows (windows-2025, AppContainer) |
|---|---|---|
| Mol* / runtime | 5.13.1 / Node v22.24.0 | 5.13.1 / Node v22.24.0 |
| Entrada sintética | mmCIF de 3 átomos: 1 frame, 3 elementos, `C,C,O` | mmCIF de 3 átomos: 1 frame, 3 elementos, `C,C,O` |
| Rede durante a execução | bloqueada (`--network none`) | bloqueada (sem capacidades de rede) |
| Tempo da sonda / CPU | 367 ms / 0,42 s | 423 ms / 0,56 s |
| Pico de memória | 91,3 MiB de RSS (limite de 512 MiB) | 91,6 MiB de working set (limite de 512 MiB) |
| Árvore instalada (299 ficheiros Mol* + tslib) | 2 130 777 bytes | 2 130 777 bytes |
| Disco | rootfs só de leitura, tmpfs de 32 MiB | VHDX de 1 GiB, com 964 411 392 bytes livres no fim |
| GPU/VRAM | indisponível, sem passthrough | indisponível no runner |
| Limpeza | container removido | 0 processos ativos depois da sonda |

Antes deste run, houve três tentativas em que o Linux passou e o Windows falhou. As três falhas vieram do runner, nenhuma do Mol*:

- [Run 52026701699](https://github.com/croquete1/BioLab-Workbench/actions/runs/52026701699): o staging só de leitura não podia ser apagado (WinError 5). Corrigido na #587.
- [Run 52032931097](https://github.com/croquete1/BioLab-Workbench/actions/runs/52032931097): a sonda terminou sem resultado e sem diagnóstico. O diagnóstico foi acrescentado na #588.
- [Run 52035156514](https://github.com/croquete1/BioLab-Workbench/actions/runs/52035156514): o `require()` do Node resolvia o caminho real até à raiz do VHDX, que o AppContainer não pode ler (EPERM). Corrigido com `--preserve-symlinks` na #589, sem alargar o ACL do sandbox.

Incompatibilidades registadas: no AppContainer, o Node precisa de `--preserve-symlinks`. A sonda cobre apenas o leitor mmCIF e o modelo, a partir de `lib/commonjs`, sem visualizador, WebGL nem DOM.

Limitações: os tarballs npm não têm atestação (limitação aceite pelo proprietário). O `node.exe` do Windows vem do runner, com hash fixado. Os direitos dos recursos do viewer continuam por avaliar (F01.1), e o teste cobre uma única operação sintética. Com este resultado, RDKit, OpenMM e Mol* têm smoke tests aprovados nos dois sistemas.
