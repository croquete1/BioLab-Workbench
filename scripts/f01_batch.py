"""Conferir o lote F01 sem executar candidatos nem gerar autorizações."""
import argparse
from http.client import HTTPException
import json
from urllib.error import HTTPError
from urllib.request import Request

from scripts import f01_artifact_smoke as smoke
from scripts import f01_build_plan as builds

# Ordem fixa Linux, Windows. Uma mudança exige rever o lote antes de o reutilizar.
SYSTEMS = ("linux", "windows")
PLANS = {
    "rdkit": (
        "c47bd99ff2b176128fb5736bf7b88a752bf0e49ec6d20caf304905aee27440c2",
        "4630eaace5751f855811a1d3740ac79cea55d72e3d7bac1f355af45869393858",
    ),
    "molstar": (
        "6cca2cb9ad8f00b0421538ceb184e947c26d26567c670e9ad987fbdbfb950e9e",
        "0dd0a95652de149170453330a4d29814d5d9ff148181b83802e9ba3b71e842be",
    ),
    "openmm": (
        "29a3657e5289664ae59697f8dee0359ee85f47b1526cdd84dbe8449c433ccfe5",
        "6c2860c7d96717014df14144f07a9360f82e1dbdca271d615b864c081fa46914",
    ),
}
SCOPES = (
    # Âmbitos com a limitação de proveniência aceite pelo proprietário (regime
    # de smoke tests F01.2 assistidos). O lote continua sem executar nem autorizar:
    # a execução exige ainda o comentário exato por SO e o dispatch na main.
    "4e4b23de24fa5fc5c09353b2d186e27d697e50656d9766e57af889d4e5eec498",
    "60119f404ca417dac69b63a27dcacf9be5079084696124ad1776ebb122b1d5bb",
)


def registry_status(url: str) -> str:
    """Apenas disponibilidade HTTP. Nem um 200 autentica o produtor."""
    try:
        with smoke._open_without_redirects(Request(url), timeout=10) as response:
            if response.status == 200 and response.read(1):
                return "REVIEW_REQUIRED"
    except HTTPError as exc:
        exc.close()
        if exc.code == 404:
            return "HTTP_404"
    except (OSError, HTTPException, smoke.ArtifactError):
        pass
    return "UNKNOWN"


def batch(*, check_registries: bool = False) -> dict:
    if (builds.SOURCES.keys() != PLANS.keys() or set(smoke.RDKIT_WHEELS) != set(SYSTEMS)
            or set(builds.SYSTEMS) != {f"{system}-x64" for system in SYSTEMS}):
        raise ValueError("Cobertura do lote divergente")
    plans = []
    scopes = []
    urls = {"molstar": "https://registry.npmjs.org/-/npm/v1/attestations/molstar@5.14.0"}
    for index, system in enumerate(SYSTEMS):
        for candidate, pins in PLANS.items():
            document = builds.plan(candidate, f"{system}-x64")
            digest = builds.fingerprint(document)
            if digest != pins[index] or document["execution_authorized"] is not False:
                raise ValueError(f"Rever plano {candidate}/{system}")
            plans.append({"sha256": digest, "plan": document})
        scope = smoke.scope_document(system)
        digest = builds.fingerprint(scope)
        expected_enabled = smoke.RDKIT_PROVENANCE_GATE in smoke.PROVENANCE_GATES_ALLOWING_SMOKE
        if digest != SCOPES[index] or scope["eligibility"]["smoke_enabled"] is not expected_enabled:
            raise ValueError(f"Rever âmbito RDKit/{system}")
        scopes.append({"sha256": digest, "scope": scope})
        filename = scope["platforms"][system]["filename"]
        urls[f"rdkit-{system}"] = f"https://pypi.org/integrity/rdkit/2026.9.3/{filename}/provenance"

    return {
        "schema": "f01-review-batch-v1", "execution": "NOT_RUN",
        "builds": plans, "smoke_scopes": scopes,
        "registries": {
            key: {"url": url, "status": registry_status(url) if check_registries else "NOT_CHECKED"}
            for key, url in urls.items()
        },
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check-registries", action="store_true")
    options = parser.parse_args()
    try:
        print(json.dumps(batch(check_registries=options.check_registries), sort_keys=True))
    except ValueError as error:
        parser.error(str(error))
