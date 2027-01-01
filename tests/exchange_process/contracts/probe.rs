pub(super) const BOUNDED: &[u8] = include_bytes!("../../fixtures/adapter-bounded-v1.tsv");
fn in_clean_scratch(scratch: &TaskWorkspace, probe: impl FnOnce() -> Invocation) -> Invocation {
    let marker = fs::read_dir(scratch.path())
        .unwrap()
        .next()
        .unwrap()
        .unwrap()
        .file_name();
    let result = probe();
    let remaining: Vec<_> = fs::read_dir(scratch.path())
        .unwrap()
        .map(|e| e.unwrap().file_name())
        .collect();
    assert_eq!(remaining, [marker]);
    result
}

pub(super) fn probe(descriptor: &AdapterDescriptor, request: &Request, mode: &str) -> Invocation {
    let scratch = TaskWorkspace::create(&std::env::temp_dir(), "probe").unwrap();
    let result = in_clean_scratch(&scratch, || {
        probe_in(descriptor, request, mode, scratch.path())
    });
    scratch.finish().unwrap();
    result
}

pub(super) fn probe_in(
    descriptor: &AdapterDescriptor,
    request: &Request,
    mode: &str,
    folder: &std::path::Path,
) -> Invocation {
    let mut child = ChildGuard(Some(
        fixture_command("echo_probe.py", mode)
            .current_dir(folder)
            .spawn()
            .unwrap(),
    ));
    let mut input = child.0.as_mut().unwrap().stdin.take().unwrap();
    write_request("1", descriptor, request, &mut input).unwrap();
    drop(input);
    let result = finish_before(child, Duration::from_secs(30));
    assert!(!result.stdout_over_limit);
    result
}
