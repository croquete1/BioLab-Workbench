include!(concat!(
    env!("CARGO_MANIFEST_DIR"),
    "/tests/fixtures/observe_meter.rs"
));

pub(super) fn sample(root: &Path) -> io::Result<Vec<Allocation>> {
    decode(&observe(root, Path::new("python"), "measure")?)
}
