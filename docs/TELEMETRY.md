# Observação NVIDIA de leitura — F09.1

Esta ferramenta é autónoma do [inventário de hardware](HARDWARE.md), das sessões de benchmark e da futura gestão de recursos. Não inicia cargas nem controla temperatura/potência.

## Utilização explícita

```text
python -m scripts.nvidia_telemetry capture > observacao.json
python -m scripts.nvidia_telemetry verify observacao.json
```

O comando capture reutiliza o caminho absoluto de sistema e o executor limitado do diagnóstico NVIDIA existente. Uma única consulta fixa, sem shell, sem comandos fornecidos pelo operador, sem instalação e sem modificar clocks, limites, drivers ou configurações. Pode não funcionar com todas as instalações de drivers; não procura executáveis alternativos no PATH. Timeout de 10 segundos para criação/leitura/espera, seguido da limpeza limitada já existente. Não constitui sandbox.

A consulta usa os campos documentados pelo fabricante: [NVIDIA System Management Interface](https://docs.nvidia.com/deploy/nvidia-smi/) e [exemplos de consultas NVIDIA](https://nvidia.custhelp.com/app/answers/detail/a_id/3751/kw/info%20bar). A disponibilidade efetiva depende do dispositivo e do driver.

## Contrato JSON v1

| Campo por registo | Unidade | Desconhecido |
| --- | --- | --- |
| vram_total_bytes | bytes, convertidos de MiB inteiros | null |
| vram_used_bytes | bytes, convertidos de MiB inteiros | null |
| vram_free_bytes | bytes, convertidos de MiB inteiros | null |
| temperature_celsius | graus Celsius inteiros | null |
| power_milliwatts | mW, convertidos de W com até três casas decimais | null |

Conversão inteira, sem float ou arredondamento adicional. Aceitar N/A e [N/A], não converter ausência em zero. Limite de representação de temperatura −273 a 1000 °C, não limiar de segurança; valores sem unidade esperada ou fora do contrato são inválidos. Não exigir soma de VRAM livre/utilizada igual ao total (reserva e arredondamento podem intervir); não somar capacidades entre registos. Potência é uma observação do campo power.draw do driver, que pode refletir uma média ou leitura instantânea dependente do dispositivo: não representa energia acumulada, medição durante benchmark ou consumo do computador. Não estimar energia a partir de uma fotografia.

Estados observed (todos os campos presentes), partial (pelo menos um campo desconhecido), unavailable, unsupported e invalid. Os últimos três não representam zero dispositivos: received_records é null; uma observação válida vazia tem zero registos. Até 256 registos e 64 KiB por entrada/saída. Endereço PCI validado e utilizado apenas para rejeitar duplicados na consulta, nunca publicado. Ordenar por valores, preservar multiplicidades, não correlacionar identidades com inventários ou sessões. Flags de identidade, capacidade, energia e causalidade permanecem falsas. Omissão de identificadores diretos não garante anonimização de uma combinação rara de valores.

Capture devolve 0 se escrever o relatório completo, mesmo quando o estado declara indisponibilidade. Verify devolve 0 para contrato coerente, 2 para dados inválidos, 1 para falha de transporte; não consulta hardware. Confirmar o estado e o código, não confundir coerência com capacidade física.

## Validação e limites

Provas sintéticas de conversão exata, zero/null, ordem e multiplicidades, limites, duplicados, dados malformados, contrato fechado, consulta fixa simulada e CLI offline. Não executar sondagem física no CI. F09.1 permanece aberta: medir nas duas máquinas de referência, com metodologia e condições de aceitação originais; energia acumulada e utilização durante carga não são verificadas. Nenhuma seleção de backend, quota ou proteção térmica é implementada nesta entrega.

## Comparar observações guardadas

```text
python -m scripts.nvidia_telemetry compare anterior.json atual.json > comparacao.json
```

Valida integralmente os dois relatórios, pela ordem fornecida, antes de emitir JSON. Não consulta o hardware, não usa a ordem dos registos para identificar dispositivos e não presume que são a mesma máquina. Para cada uma das cinco métricas, apresenta números de valores conhecidos e desconhecidos, mínimo/máximo conhecidos e união ordenada das multiplicidades por valor (até 512). Um zero de multiplicidade significa nenhum valor conhecido daquela categoria entre os registos recebidos; não significa ausência física ou ausência de valores desconhecidos. Se a enumeração falhou, as contagens desse lado são null e a comparação dessa categoria fica unknown. Uma lista válida vazia tem zero valores conhecidos e desconhecidos; mínimos e máximos são null se não há valores conhecidos. As distribuições são marginais e não permitem atribuir uma alteração a uma GPU. Não calcula soma, variação por dispositivo, causalidade, energia, cronologia ou estabilidade durante uma carga. Limite de 512 KiB de saída; os relatórios originais mantêm 64 KiB. Código 0 para comparação completa, 2 para contrato inválido, 1 para transporte. Testes com 256 registos por lado e 512 valores distintos nas cinco métricas, estados mistos, inversão de lados, ausência de sondagem e precedência de falhas.

## Associação a sessões sintéticas

A opção `--include-telemetry` de `scripts.benchmark_session` associa duas observações, antes/depois, ao relatório de sessão v2. A alternativa offline `scripts.benchmark_evidence assemble` aceita o par de opções `--telemetry-before` e `--telemetry-after`. Consultar [HARDWARE.md](HARDWARE.md). Comparações de sessões incluem contagens de conhecidos/desconhecidos e extremos por métrica, mantendo o limite existente; as distribuições completas permanecem disponíveis no comparador autónomo. Não associar estas fotografias a energia acumulada, utilização durante a carga, identidade de dispositivo ou causalidade.

Na associação offline, a matriz é validada primeiro; cada observação de hardware é conferida antes de ler a seguinte, e cada relatório de telemetria é validado antes de abrir o seguinte. Mantém-se a ordem dos grupos (benchmark, hardware, telemetria), os pares obrigatórios e os limites. Um relatório anterior com JSON válido mas contrato inválido devolve 2 mesmo quando o relatório seguinte está ausente; se o anterior for válido, a ausência do seguinte devolve 1. Nenhum resultado parcial é emitido nesses casos. Os verificadores de sessões guardadas conservam a validação integral.

Na projeção marginal de uma sessão, os conhecidos/desconhecidos e extremos de cada métrica são obtidos diretamente sobre os registos validados, sem histogramas temporários. O espaço auxiliar não cresce com o número de valores distintos; o comparador autónomo continua a produzir distribuições completas. A fronteira pública de projeção valida o relatório e a comparação interna reutiliza apenas relatórios já conferidos. As opções de tipo de inventário e distribuição são verificadas antes de ler os documentos; com opções válidas, mantém-se a precedência descrita acima. Não implica aceleração temporal medida.
