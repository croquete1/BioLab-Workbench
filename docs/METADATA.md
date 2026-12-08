# Relatório local consolidado — entrega A2

O relatório reúne três descrições declarativas existentes numa única saída JSON: referências v1, diferenças v1 e inventário v6. Não executa a CLI Rust, não recolhe hardware, não lê ficheiros indicados pelo documento e não executa tarefas. Usar apenas metadados fictícios ou próprios autorizados, sem dados biológicos ou clínicos.

## Contrato de entrada v1

O comando lê um objeto JSON UTF-8 por stdin, até 1 MiB, com exatamente quatro campos:

| Campo | Contrato |
|---|---|
| schema_version | Inteiro 1 |
| references | Saída de `describe-manifest 1` para o manifesto atual |
| comparison | Saída de `describe-comparison 1` que inclui esse mesmo manifesto como lado atual |
| inventory | Inventário v6, apenas os campos já consumidos pelo resumo existente |

As duas descrições devem coincidir em identidades e digests do manifesto atual, independentemente da ordem das referências. Não se admite uma descrição de um manifesto diferente, mesmo com a mesma contagem. Os validadores existentes rejeitam versões, duplicados, digests, estados e contagens incoerentes. Não se certifica a existência nem o conteúdo das referências.

## Experimentar sem observar hardware

A partir da raiz do checkout, criar uma entrada fictícia com este código Python (por exemplo, numa sessão interativa). Os dois ficheiros de fixture correspondem à mesma comparação; os testes Rust confirmam as descrições contra o executável real.

```python
import json
from pathlib import Path
from scripts.demo_panel import fixture_inventory

fixtures = Path("tests/fixtures")
data = {
    "schema_version": 1,
    "references": json.loads((fixtures / "a2-current-v1.json").read_text(encoding="utf-8")),
    "comparison": json.loads((fixtures / "panel-comparison-v1.json").read_text(encoding="utf-8")),
    "inventory": fixture_inventory(),
}
Path("entrada-a2.json").write_text(json.dumps(data), encoding="utf-8")
```

Em Linux ou Windows cmd.exe:

```sh
python scripts/metadata_report.py < entrada-a2.json > relatorio-a2.json
```

Em PowerShell:

```powershell
cmd /c "python scripts\metadata_report.py < entrada-a2.json > relatorio-a2.json"
```

Confirmar código de saída 0; não consumir ficheiros vazios ou parciais. Remover apenas os dois ficheiros descartáveis criados para este exemplo quando já não forem necessários. Não os publicar no Git.

## Saída e limites

A saída inclui `schema_version`, as duas descrições validadas, `inventory_summary` com o texto do consumidor existente, e os indicadores `content_verified`, `review_verified` e `compute_capabilities_verified` sempre falsos. Preserva ordem das listas, digests, ausência explícita, unidades e estados desconhecidos. Campos não consumidos do inventário, como nomes de dispositivo, não são republicados. As referências canónicas são incluídas; não usar identificadores que revelem informação privada.

JSON determinístico para a mesma entrada, UTF-8, chaves ordenadas; código 2 e stdout vazio para entrada inválida, código 1 para falha operacional de leitura/escrita, código 0 após flush. A escrita interrompida pode deixar bytes parciais. Não é verificação criptográfica de conteúdo, avaliação de hardware, autorização, contrato de adaptador executável ou prova científica.

## Validação

`python -m unittest discover -s tests -p test_metadata_report.py -v`

`cargo test --locked --offline --test manifest_cli --test comparison_cli`

As fixtures comuns ligam a prova do produtor Rust ao consumidor Python, mas não constituem execução encadeada dos dois programas. F02.1/F09.1 permanecem abertas; consultar o roadmap.
