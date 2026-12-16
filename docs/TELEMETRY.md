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
