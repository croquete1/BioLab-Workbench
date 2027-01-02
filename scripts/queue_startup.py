"""Relatórios de duas descrições protegidas, sem acesso à fila ativa."""
import json

from . import queue_compare, queue_recovery, queue_summary
from .startup_inputs import inputs
from .output_ledger import _require

FOLDER = "queue-reports"
INPUTS = ("queue-before-v1.json", "queue-reopened-v1.json")


def _json(value: dict) -> bytes:
    return (json.dumps(value, sort_keys=True, separators=(",", ":"), allow_nan=False) + "\n").encode()


def plan() -> dict[str, bytes]:
    with inputs(INPUTS) as read:
        old = queue_summary.decode_snapshot(read(INPUTS[0], queue_summary.MAX_QUEUE_INPUT))
        previous = queue_summary.summarize_queue(old)
        new = queue_summary.decode_snapshot(read(INPUTS[1], queue_summary.MAX_QUEUE_INPUT))
        result = queue_recovery._diagnose(old, previous, new, synthetic=True)
        _require(result["outcome"] == "consistent")
        comparison = queue_compare._compare_validated(old["jobs"], new["jobs"], previous, result["observed"])
    return {
        "atual.json": _json(result["observed"]),
        "comparacao.json": _json(comparison),
        "recuperacao.json": queue_recovery.render(result, "json"),
        "recuperacao.html": queue_recovery.render(result, "html"),
    }
