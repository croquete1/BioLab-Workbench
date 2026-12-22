"""Triagem por vizinhos imediatos. Não propagar inferências como origem."""
import argparse
from collections import Counter, defaultdict, deque
import io
import json
from pathlib import Path
import tarfile

from scripts import f01_wasm_coverage as coverage
from scripts import f01_wasm_rights as rights
from scripts.f01_wasm_attribution import analyse


def distances(anchors: set[int], edges: dict[int, set[int]]) -> dict[int, int]:
    depth = dict.fromkeys(anchors, 0)
    queue = deque(anchors)
    while queue:
        current = queue.popleft()
        for neighbour in edges.get(current, ()):
            if neighbour not in depth:
                depth[neighbour] = depth[current] + 1
                queue.append(neighbour)
    return depth


def classify(report: dict) -> dict:
    functions = {row["index"]: row for row in report["functions"]}
    incoming = defaultdict(set)
    anchors = {i for i, row in functions.items() if row["path_constants"]}
    duplicates = defaultdict(set)
    for i, row in functions.items():
        duplicates[row["type_index"], row["sha256"]].add(i)
        for target in row["calls"]:
            incoming[target].add(i)

    outgoing = {i: set(row["calls"]).intersection(functions) for i, row in functions.items()}
    from_anchor = distances(anchors, outgoing)
    to_anchor = distances(anchors, incoming)
    results = []
    for i, row in functions.items():
        if i in anchors:
            continue
        before = incoming[i] & anchors
        after = set(row["calls"]) & anchors
        paths = {path for j in before | after for path in functions[j]["path_constants"]}
        references = [report["references"][p] for p in paths]
        sources = {(repo, path) for repo, path, _, _ in references}
        targets = {ref[3] for ref in references}
        if not paths:
            group = "none"
        elif not before or not after:
            group = "caller_only" if before else "callee_only"
        elif len(before | after) == 1:
            group = "reciprocal_only"
        elif len(sources) == 1:
            group = "same_path"
        elif len(targets) == 1 and None not in targets:
            group = "same_target"
        else:
            group = "mixed_or_unknown"
        results.append(dict(index=i, group=group, callers=sorted(before), callees=sorted(after),
                            from_anchor=from_anchor.get(i), to_anchor=to_anchor.get(i),
                            paths=sorted(paths), indirect=bool(row["indirect_types"]),
                            identical=sorted(duplicates[row["type_index"], row["sha256"]] - {i})))
    report["triage"] = results
    report["counts"] = dict(Counter(entry["group"] for entry in results))
    return report


def table_evidence(report: dict, payload: bytes) -> dict:
    stream = io.BytesIO(payload)
    if stream.read(5) != b"\x01\x00\x41\x01\x0b":
        raise ValueError("Segmento inicial inesperado")
    slots = [rights._number(stream) for _ in range(rights._number(stream))]
    if stream.read(1):
        raise ValueError("Dados excedentes na tabela")
    types = {x["index"]: x["type_index"] for x in report["functions"] + report["imports"]}
    candidates = defaultdict(set)
    for index in slots:
        candidates[types[index]].add(index)
    used = {k for x in report["functions"] for k in x["indirect_types"]}
    counts = Counter()
    for row in report["triage"]:
        index = row["index"]
        signature = types[index]
        possible = candidates[signature]
        if index not in possible:
            evidence = "outside"
        elif signature not in used:
            evidence = "unused_type"
        else:
            evidence = "single" if len(possible) == 1 else "ambiguous"
        row["initial_table"] = evidence
        if row["from_anchor"] is None and row["to_anchor"] is None:
            counts[evidence] += 1
    report["disconnected_table_counts"] = dict(counts)
    return report


def investigate(package: bytes, log: bytes) -> dict:
    report = classify(analyse(package, log))
    with tarfile.open(fileobj=io.BytesIO(package)) as archive:
        module = rights._member(archive, "package/dist/RDKit_minimal.wasm")
    section = next(x for x in report["sections"] if x.get("id") == 9)
    stream = io.BytesIO(module)
    stream.seek(section["offset"] + 1)
    return table_evidence(report, coverage._block(stream))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("package", type=Path)
    parser.add_argument("log", type=Path)
    args = parser.parse_args()
    print(json.dumps(investigate(args.package.read_bytes(), args.log.read_bytes()),
                     sort_keys=True))
