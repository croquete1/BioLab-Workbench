# Uso permitido, limitações e licenças

Documento de referência para operadores e contribuidores (preparação F12.1). As regras de autoridade estão em [AGENTS.md](../AGENTS.md); o estado oficial dos critérios está no [roadmap](ROADMAP.md). Este documento não concede autorizações novas nem encerra critérios.

## Natureza do software

O BioLab Workbench é um protótipo técnico local de investigação computacional. **Não é** um dispositivo médico, um sistema de diagnóstico ou de decisão clínica, uma ferramenta de recomendação terapêutica, nem um método de aprovação de medicamentos. Não existe ainda release de produto, motor científico, modelo, dataset ou visualização 3D integrados.

## Usos permitidos nesta etapa

- Experimentar a demonstração offline com dados fictícios identificados como tal ([DEMO.md](DEMO.md)).
- Fazer o diagnóstico de leitura do próprio computador e comparar inventários guardados ([HARDWARE.md](HARDWARE.md)), com consentimento de quem usa a máquina.
- Validar, descrever e comparar metadados declarativos (referências, manifestos, descritores de adaptador) e gerar relatórios locais ([CORE.md](CORE.md), [METADATA.md](METADATA.md)).
- Contribuir com software e documentação dentro das reservas e gates descritos em [CONTRIBUTING.md](../CONTRIBUTING.md).

## Usos não permitidos

- Dados clínicos ou pessoais de saúde, dados de pessoas identificáveis, ou experiências em pessoas ou animais.
- Investigação sobre agentes patogénicos, toxinas, otimização de virulência, evasão imunitária ou qualquer desenho ou otimização de agentes biológicos perigosos; contornar filtros ou limites de âmbito.
- Executar código arbitrário, comandos não autorizados, ferramentas ou recursos de terceiros não aprovados, ou tarefas de terceiros através do projeto.
- Apresentar saídas como resultados experimentais, eficácia clínica, candidatos aprovados ou capacidade de cálculo comprovada.
- Fabricar, editar ou selecionar retrospetivamente resultados, pontuações ou progresso.
- Descarregar ou redistribuir modelos, datasets ou pesos sem verificação de licença, direitos e autorização.

Em caso de dúvida sobre o âmbito, não executar e pedir revisão (ver [SECURITY.md](../SECURITY.md#reporte-responsável)).

## Como interpretar as saídas

| Saída | O que significa | O que não significa |
|---|---|---|
| `format_valid: true` | A representação cumpre o contrato versionado | Conteúdo existente, correto ou revisto |
| `content_verified`, `review_verified`, `artifact_verified` sempre `false` | O software não verificou conteúdo, revisão nem artefacto | — |
| `resources_reserved`, `execution_authorized` sempre `false` | Nenhum recurso reservado nem execução autorizada | — |
| `compute_capabilities_verified: false` | O inventário descreve observações de leitura | Capacidade de cálculo, compatibilidade ou quotas |
| Estados `unsupported`, `unavailable`, `partial` | Informação ausente ou incompleta, distinguida explicitamente | Zero, sucesso ou ausência de hardware |
| SHA-256 em pacotes ZIP | Integridade dos bytes face à lista do próprio pacote | Autenticidade, assinatura ou origem |
| CI verde | Testes de software passaram no SHA indicado | Validação científica ou física |

Fixtures e demonstrações sintéticas provam comportamento de software, não ciência.

## Limitações conhecidas

- Diagnóstico de hardware: leitura do SO e consulta opcional a `nvidia-smi`; sem benchmark, sem medição de temperatura ou energia, sem seleção de backend nem gestão de cargas (F09 aberta).
- Metadados: o núcleo não calcula hashes de ficheiros, não lê caminhos indicados nos documentos e não executa adaptadores.
- Diretório de trabalho por tarefa (F02.3, em aberto): não é um sandbox nem impõe quotas de escrita. Pressupõe que não há montagens dentro da pasta de trabalho, não protege contra substituição concorrente de ficheiros durante as verificações (TOCTOU) e tem identidade mais fraca em ReFS. Não autoriza a execução de adaptadores. Ver [CORE.md](CORE.md#diretório-de-trabalho-exclusivo-por-tarefa-f023-proposta).
- Interface: HTML estático offline; tecnologia assistiva não avaliada; sem visualização molecular.
- Plataformas: Windows e Linux; macOS não testado. Problemas conhecidos de toolchain em [INSTALL.md](INSTALL.md).
- Sem release reproduzível, SBOM ou assinatura (F12.2 aberta).

## Dados e privacidade

O software trabalha localmente, sem telemetria nem serviços pagos obrigatórios. Inventários podem conter informação identificável da máquina. Preferir os resumos, que omitem nomes, endereços PCI e caminhos, e partilhá-los só quando necessário. Mesmo assim, **os resumos não garantem anonimização**: a combinação de contagens, capacidades e estados pode continuar a identificar uma máquina, por isso devem ser tratados como possivelmente privados (ver [HARDWARE.md](HARDWARE.md)). Não publicar inventários brutos, logs sensíveis, credenciais ou ficheiros grandes no Git. Limpar os ficheiros descartáveis criados nos exemplos.

## Licenças

- Código e documentação próprios: [Apache-2.0](../LICENSE). A demonstração portátil inclui o texto da licença. Esta licença não abrange as dependências.
- Dependências declaradas (não vendorizadas no repositório): o núcleo Rust declara `winapi-util` 0.1.11 apenas para Windows, com as transitivas `windows-sys` 0.61.2 e `windows-link` 0.2.1 fixadas no `Cargo.lock`. São descarregadas pelo Cargo com as checksums do lockfile e têm licenças próprias (`Unlicense OR MIT` e `MIT OR Apache-2.0`), registadas em [CORE.md](CORE.md#diretório-de-trabalho-exclusivo-por-tarefa-f023-proposta) ("Dependência Windows"). Em Linux não há dependências externas. Os scripts Python usam a biblioteca padrão.
- O repositório não inclui código vendorizado, modelos, datasets ou pesos de terceiros.
- Os candidatos externos e o estado da sua auditoria estão em [UPSTREAMS.md](UPSTREAMS.md). Acesso público não concede redistribuição: direitos de código, dados e pesos são verificados separadamente antes de qualquer integração.
- Ferramentas instaladas pelo operador (Python, Rust, navegador, drivers) têm licenças próprias e não são distribuídas pelo projeto.

## Segurança e incidentes

Vulnerabilidades seguem [SECURITY.md](../SECURITY.md). Um procedimento de incidentes está proposto à parte na #140, que é uma alteração de política de segurança e depende de revisão independente. Este documento não altera os gates de segurança nem a revisão independente exigida em AGENTS.md.

## Medir o diagnóstico offline de lotes (opt-in)

Comparar revisões na mesma máquina, SO e toolchain, com cargas externas reduzidas:

```text
python -m scripts.benchmark_exchange_log --samples 9
cargo test --release --locked --offline --test exchange_log_cli -- --ignored --exact exchange_log_baseline_manual --nocapture --test-threads=1
```

O produtor Python compara duas estratégias no mesmo processo, em ordem alternada: retenção de todos os frames antes da montagem e montagem par a par. Utiliza ficheiros sintéticos próprios e temporários, 1/8/32 pares, frames de 1/4096/66560 bytes, incluindo a leitura de ficheiros; o resultado é confrontado byte a byte fora da medição. O pico de alocações rastreadas por tracemalloc é medido separadamente, não é RSS. A cache de disco não é purgada; não representa I/O a frio. A montagem par a par mantém o envelope completo em memória e não publica um prefixo em caso de falha; só conserva os dois frames correntes além do envelope, em vez de todos os frames lidos.

O benchmark Rust usa frames sintéticos válidos, 1/8/32 pares com payload de 0/4096/65536 bytes, cada terceiro par rejected. Verifica contagens e bytes antes da medição. Exclui a construção do envelope, I/O e arranque de processo; 8 aquecimentos, 31 amostras de 8 chamadas, mediana e p95 do lote em nanossegundos. Registar SHA, hardware e condições. Os testes normais verificam fixtures, sem exigir limiares temporais. Nenhum destes ensaios mede desempenho científico, isolamento ou capacidade física de cálculo.
