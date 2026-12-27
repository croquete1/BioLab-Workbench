# BioLab Workbench

**Bancada local de investigação biomédica computacional, com resultados rastreáveis.**

[![CI](https://github.com/croquete1/BioLab-Workbench/actions/workflows/docs.yml/badge.svg?branch=main)](https://github.com/croquete1/BioLab-Workbench/actions/workflows/docs.yml)
[![Licença: Apache-2.0](https://img.shields.io/badge/licen%C3%A7a-Apache--2.0-blue.svg)](LICENSE)
[![Rust 1.89+](https://img.shields.io/badge/rust-1.89%2B-orange.svg)](Cargo.toml)
[![Python 3.13](https://img.shields.io/badge/python-3.13-3776ab.svg)](docs/INSTALL.md)

[Começar](#começar) · [Documentação](docs/README.md) · [Roadmap](docs/ROADMAP.md) · [Contribuir](CONTRIBUTING.md) · [Segurança](SECURITY.md)

O BioLab Workbench pretende reunir ferramentas de investigação computacional numa aplicação local, para reproduzir evidência pública, comparar resultados e visualizar estruturas moleculares em 3D. Corre no computador do utilizador, em Windows e Linux, sem serviços pagos obrigatórios.

> [!IMPORTANT]
> **Protótipo técnico em desenvolvimento.** O diagnóstico de hardware, os contratos de metadados e a demonstração offline já funcionam. Ainda não há motores científicos integrados, visualização 3D nem uma release instalável.

![Painel de demonstração do BioLab Workbench, com dados fictícios](docs/assets/painel-demo.svg)

*Painel de demonstração offline. Todos os dados apresentados são fictícios.*

## Funcionalidades

| Funcionalidade | Estado |
| --- | --- |
| Inventário de CPU, RAM, armazenamento e gráficos, com consulta NVIDIA opcional | Disponível |
| Comparação de inventários de hardware guardados | Disponível |
| Validação e comparação de manifestos de evidência (CLI em Rust) | Disponível |
| Relatórios locais em JSON, HTML e ZIP com hashes SHA-256 | Disponível |
| Caderno local de planeamento, no navegador e sem rede | Disponível |
| Seleção automática de CPU/GPU e gestão de cargas | Planeado |
| Motores científicos, modelos locais e visualização molecular 3D | Planeado |
| Computação distribuída | Condicional a validação, revisão e consentimento |

O que está disponível é software de preparação. Não constitui prova de eficácia científica nem de capacidade de cálculo.

## Começar

São necessários Git e Python 3.13, sem pacotes adicionais. O núcleo em Rust é opcional. O [guia de instalação](docs/INSTALL.md) cobre a preparação completa, os problemas conhecidos e a desinstalação.

```sh
git clone https://github.com/croquete1/BioLab-Workbench.git
cd BioLab-Workbench
```

### Ver a demonstração

```sh
python -m scripts.demo_panel --output painel.html
```

Abrir `painel.html` no navegador. O ficheiro de destino não pode existir previamente. Para gerar um pacote ZIP portátil e conferir a sua integridade, ver [DEMO.md](docs/DEMO.md).

### Diagnosticar o computador

```sh
python scripts/hardware_inventory.py | python scripts/hardware_summary.py
```

O diagnóstico só lê informação e não a envia para lado nenhum. Os relatórios podem identificar a máquina, por isso convém não os publicar. Para guardar, comparar e exportar inventários, ver [HARDWARE.md](docs/HARDWARE.md).

### Usar o caderno local

Abrir [workbench/notebook.html](workbench/notebook.html) a partir do checkout, diretamente no navegador. Permite criar, pesquisar, importar e exportar planos de trabalho. Ver [WORKSPACE.md](docs/WORKSPACE.md).

### Experimentar o núcleo Rust

```sh
cargo fetch --locked
cargo run --locked --offline -- check-reference 1 fixture-1 abcdef0123456789abcdef0123456789abcdef0123456789abcdef0123456789
```

O exemplo valida o formato de um identificador e de um digest fictícios, não o conteúdo associado. Os restantes comandos estão em [CORE.md](docs/CORE.md) e a produção de relatórios em [METADATA.md](docs/METADATA.md).

Para comparar os requisitos com os recursos e experimentar a recuperação de uma fila sintética, consulte o [guia da F02](docs/F02.md).

## Arquitetura

| Camada | Tecnologia | Estado |
| --- | --- | --- |
| Núcleo local e contratos de dados | Rust | Em desenvolvimento |
| Diagnóstico e validação | Python, só biblioteca padrão | Disponível |
| Apresentação | HTML autónomo | Disponível |
| Integrações científicas | Adaptadores em processos isolados | Planeado |
| Visualização 3D | Mol* | Candidato |

A arquitetura separa interface, autorização, execução, recursos e evidência. A [proposta completa](docs/ARCHITECTURE.md) descreve também as tecnologias candidatas, que ainda não são dependências do projeto.

## Roadmap

O desenvolvimento está organizado em 14 fases, cada uma com critérios de aceitação verificáveis. As fases F00 (fundação) e F01 (auditoria e seleção de componentes externos) estão encerradas. Segue-se a F02, dedicada ao núcleo local e ao isolamento.

O [roadmap](docs/ROADMAP.md) é a fonte oficial dos critérios concluídos e o [estado do projeto](docs/STATUS.md) resume o que falta. As evidências anteriores estão no [histórico](docs/HISTORICO.md).

## Utilização responsável

O projeto destina-se exclusivamente a investigação computacional benigna e autorizada. Não é um dispositivo médico, não faz diagnóstico e não apoia decisões terapêuticas. Não são permitidos dados clínicos pessoais, execução arbitrária de código nem resultados fabricados.

Ver [uso permitido, limitações e licenças](docs/USO.md).

## Contribuir

Ler o [guia de contribuição](CONTRIBUTING.md) antes de propor alterações. Para comunicar uma vulnerabilidade, seguir a [política de segurança](SECURITY.md) e não publicar detalhes numa issue.

## Créditos de projetos avaliados

Agradecemos à equipa e aos contribuidores do [OpenMM](https://github.com/openmm/openmm) pelo motor de simulação e pelas adaptações C++ de Cholesky e Eigenvalue avaliadas no BioLab. A implementação original do [JAMA](https://math.nist.gov/javanumerics/jama/) é um trabalho conjunto da The MathWorks e do National Institute of Standards and Technology (NIST).

OpenMM e JAMA estão [excluídos da distribuição BioLab](docs/f01/REVIEW.md#separar-a-distribuição-biolab-da-avaliação-privada-de-openmm).

## Licença

O código original está disponível sob a licença [Apache-2.0](LICENSE). Os componentes externos mantêm as suas próprias licenças, avaliadas separadamente.
