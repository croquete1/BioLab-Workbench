//! Baseline opt-in do contrato de metadados; não mede cálculo científico.

use biolab_core::comparison::{compare_manifests, describe_comparison, Comparison};
use biolab_core::manifest::{count_manifest, parse_manifest, MAX_REFERENCES};
use std::fmt::Write as _;
use std::hint::black_box;
use std::time::Instant;

const A: &str = "aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa";
const B: &str = "bbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbb";
const SIZES: [usize; 3] = [1, 64, MAX_REFERENCES];
const WARMUP: usize = 8;
const SAMPLES: usize = 31;
const BATCH: usize = 8;

fn fixture(rows: usize) -> (String, String, Comparison) {
    let mut previous = String::new();
    let mut current = String::new();
    let shift = rows / 2;
    let mut expected = Comparison {
        added: shift,
        removed: shift,
        ..Comparison::default()
    };
    for index in 0..rows {
        writeln!(previous, "fixture-{index:056}\t{A}").expect("fixture própria");
    }
    for index in shift..(rows + shift) {
        let digest = if index % 2 == 0 { B } else { A };
        writeln!(current, "fixture-{index:056}\t{digest}").expect("fixture própria");
        if index < rows {
            if index % 2 == 0 {
                expected.changed += 1;
            } else {
                expected.unchanged += 1;
            }
        }
    }
    (previous, current, expected)
}

fn assert_equivalent(previous: &[u8], current: &[u8], rows: usize, expected: Comparison) {
    assert_eq!(parse_manifest("1", current).unwrap().len(), rows);
    assert_eq!(count_manifest("1", current).unwrap(), rows);
    assert_eq!(compare_manifests("1", previous, current).unwrap(), expected);
    let details = describe_comparison("1", previous, current).unwrap();
    assert_eq!(details.counts, expected);
    assert_eq!(details.entries.len(), rows + expected.removed);
}

#[test]
fn metadata_baseline_fixtures_are_equivalent() {
    for rows in SIZES {
        let (previous, current, expected) = fixture(rows);
        assert_equivalent(previous.as_bytes(), current.as_bytes(), rows, expected);
    }
}

fn measure<T>(mut operation: impl FnMut() -> T) -> (u128, u128) {
    for _ in 0..WARMUP {
        let _ = black_box(operation());
    }
    let mut times = Vec::with_capacity(SAMPLES);
    for _ in 0..SAMPLES {
        let start = Instant::now();
        for _ in 0..BATCH {
            let _ = black_box(operation());
        }
        // Incluir a libertação do resultado; excluir criação da fixture e I/O.
        times.push(start.elapsed().as_nanos());
    }
    times.sort_unstable();
    let p95 = (SAMPLES * 95).div_ceil(100) - 1;
    (times[SAMPLES / 2], times[p95])
}

fn report(rows: usize, operation: &str, result: (u128, u128)) {
    println!(
        "METADATA_BASELINE rows={rows} operation={operation} samples={SAMPLES} batch={BATCH} median_batch_ns={} p95_batch_ns={}",
        result.0, result.1
    );
}

#[test]
#[ignore = "medição manual opt-in, sem limite temporal em CI partilhado"]
fn metadata_baseline_manual() {
    println!(
        "METADATA_BASELINE os={} arch={} debug_assertions={} warmup={WARMUP}",
        std::env::consts::OS,
        std::env::consts::ARCH,
        cfg!(debug_assertions)
    );
    for rows in SIZES {
        let (previous, current, expected) = fixture(rows);
        let previous = previous.as_bytes();
        let current = current.as_bytes();
        assert_equivalent(previous, current, rows, expected);
        report(
            rows,
            "count_manifest",
            measure(|| count_manifest("1", black_box(current)).unwrap()),
        );
        report(
            rows,
            "parse_manifest_len",
            measure(|| parse_manifest("1", black_box(current)).unwrap().len()),
        );
        report(
            rows,
            "compare_manifests",
            measure(|| compare_manifests("1", black_box(previous), black_box(current)).unwrap()),
        );
        report(
            rows,
            "describe_comparison",
            measure(|| {
                describe_comparison("1", black_box(previous), black_box(current)).unwrap()
            }),
        );
    }
}
