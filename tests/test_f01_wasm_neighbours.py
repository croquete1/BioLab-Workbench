import unittest

from scripts.f01_wasm_neighbours import classify, table_evidence


def row(index, calls, *paths):
    return dict(index=index, calls=calls, path_constants=paths, indirect_types=[],
                type_index=0, sha256=str(index))


class NeighbourTests(unittest.TestCase):
    def test_table_counts_distinct_targets_including_imports(self):
        report = classify(dict(references={}, imports=[dict(index=0, type_index=0)],
                               functions=[dict(row(1, []), indirect_types=[0, 1]),
                                          dict(row(2, []), type_index=1)]))
        segment = bytes.fromhex("01 00 41 01 0b 04 00 01 02 02")
        result = table_evidence(report, segment)
        self.assertEqual(result["disconnected_table_counts"], {"ambiguous": 1, "single": 1})
        for bad in (segment[1:], segment[:-1], segment + b"x"):
            with self.assertRaises(ValueError):
                table_evidence(report, bad)

    def test_conflicts_and_cycles(self):
        report = classify(dict(
            references={"a": ["repo", "a", "1", "lib"], "b": ["repo", "b", "2", "lib"],
                        "c": ["repo", "c", "3", None]},
            functions=[
                row(1, [2, 3, 4, 5, 6], "a"), row(2, [1]), row(3, [8]),
                row(4, [9]), row(5, [10]), row(6, [7]), row(7, [6, 11]),
                row(8, [], "a"), row(9, [], "b"), row(10, [], "c"),
                row(11, [8]), row(12, [12]),
            ],
        ))
        rows = {r["index"]: r for r in report["triage"]}
        self.assertEqual([r["group"] for r in rows.values()], [
            "reciprocal_only", "same_path", "same_target", "mixed_or_unknown",
            "caller_only", "none", "callee_only", "none",
        ])
        self.assertEqual((rows[7]["from_anchor"], rows[7]["to_anchor"]), (2, 2))
        self.assertIsNone(rows[12]["to_anchor"])
        self.assertFalse(rows[7]["paths"])

    def test_duplicate_needs_matching_type(self):
        source = row(1, [])
        report = classify(dict(references={}, functions=[
            source, dict(source, index=2), dict(source, index=3, type_index=4),
        ]))
        self.assertEqual([r["identical"] for r in report["triage"]], [[2], [1], []])
