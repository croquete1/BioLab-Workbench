"""Triagem por vizinhos imediatos. Não propagar inferências como origem."""
import argparse
from collections import Counter, defaultdict, deque
import json
from pathlib import Path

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


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("package", type=Path)
    parser.add_argument("log", type=Path)
    args = parser.parse_args()
    print(json.dumps(classify(analyse(args.package.read_bytes(), args.log.read_bytes())),
                     sort_keys=True))
