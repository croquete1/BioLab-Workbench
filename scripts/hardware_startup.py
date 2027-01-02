"""Produzir relatórios a partir de observações sintéticas, sem sondar a máquina."""
import json

from .output_ledger import _require
from .startup_inputs import inputs

FOLDER = "hardware-reports"
INPUTS = ("catalog-observation-1.json", "catalog-observation-2.json", "adapter-catalog-v1.json")


def _encode(value: dict) -> bytes:
    return (json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"),
                       allow_nan=False) + "\n").encode("utf-8")


def plan() -> dict[str, bytes]:
    from . import adapter_catalog, adapter_resources, catalog_verify, hardware_compare, hardware_summary

    with inputs(INPUTS) as read:
        snapshots = []
        summaries = []
        for name in INPUTS[:2]:
            raw = read(name, hardware_summary.MAX_INPUT)
            summary = hardware_summary.parse_report(raw, output_format="json", process_limits=True)
            summaries.append(_encode(json.loads(summary)["inventory_summary"]))
            snapshots.append({"inventory": adapter_resources.decode(raw, hardware_summary.MAX_INPUT),
                              "inventory_kind": "process", "nvidia": None, "free_vram": None})
        catalog = adapter_catalog.decode_catalog(read(INPUTS[2], adapter_catalog.MAX_CATALOG))
        comparison = hardware_compare.parse_comparison(
            summaries[0], current_payload=summaries[1], input_kind="summary")
        matrix = adapter_catalog.build(catalog, **snapshots[1])
        archive = catalog_verify.build(catalog, *snapshots, synthetic=True)
        _require(catalog_verify.verify(archive)["synthetic"] is True)
        return {
            "resumo-processo.json": summary.encode("utf-8"),
            "comparacao-hardware.json": comparison,
            "catalogo.json": _encode(matrix),
            "alteracoes-catalogo.zip": archive,
        }
