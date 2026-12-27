//! Testes da primeira fatia F02.3: temporários exclusivos, allowlist, quotas e limpeza.
//! Só sistema de ficheiros, com conteúdo sintético; nenhum processo é criado.

use biolab_core::workspace::{
    parse_output_path, Output, OutputPlan, Quota, TaskWorkspace, WorkspaceError,
    MAX_OUTPUT_PATH_BYTES, MAX_PLANNED_OUTPUTS, OWNER_MARKER,
};
use std::fs;
use std::path::{Path, PathBuf};
use std::sync::atomic::{AtomicU64, Ordering};

const QUOTA: Quota = Quota {
    max_files: 8,
    max_total_bytes: 1_024,
    max_entries: 32,
};

/// Raiz própria de cada teste, removida no fim mesmo em falha.
struct Root(PathBuf);

impl Root {
    fn new() -> Self {
        static N: AtomicU64 = AtomicU64::new(0);
        let path = std::env::temp_dir().join(format!(
            "biolab-ws-test-{}-{}",
            std::process::id(),
            N.fetch_add(1, Ordering::Relaxed)
        ));
        fs::create_dir(&path).unwrap();
        Self(path)
    }
    fn entries(&self) -> usize {
        fs::read_dir(&self.0).unwrap().count()
    }
}

impl Drop for Root {
    fn drop(&mut self) {
        let _ = fs::remove_dir_all(&self.0);
    }
}

fn write(workspace: &TaskWorkspace, relative: &str, bytes: usize) {
    fs::write(workspace.output_path(relative).unwrap(), vec![b'x'; bytes]).unwrap();
}

#[test]
fn plan_rejects_ambiguous_names_conflicts_and_unbounded_declarations() {
    for paths in [
        vec!["a", "a"],
        vec!["a", "a/b"],
        vec!["a/b/c", "a"],
        vec!["a/b", "a/b/c"],
        vec!["../other"],
        vec!["a//b"],
        vec!["a/_biolab-owner"],
        vec!["nul.txt"],
        vec!["foo:stream"],
    ] {
        assert!(matches!(
            OutputPlan::new(&paths, QUOTA),
            Err(WorkspaceError::InvalidOutputPath)
        ));
    }
    let names = (0..=MAX_PLANNED_OUTPUTS)
        .map(|i| format!("sub/item-{i}"))
        .collect::<Vec<_>>();
    let paths = names.iter().map(String::as_str).collect::<Vec<_>>();
    OutputPlan::new(&paths[..MAX_PLANNED_OUTPUTS], QUOTA).unwrap();
    assert!(matches!(
        OutputPlan::new(&paths, QUOTA),
        Err(WorkspaceError::TooManyFiles)
    ));
}

#[test]
fn planned_collection_accepts_only_declared_files_and_ancestor_directories() {
    let root = Root::new();
    let area = TaskWorkspace::create(&root.0, "fixed").unwrap();
    let plan = OutputPlan::new(&["a", "sub/file", "sub/optional"], QUOTA).unwrap();
    assert!(area.collect_allowed(&plan).unwrap().is_empty());
    write(&area, "sub/file", 2);
    write(&area, "a", 3);
    let partial = area.collect_allowed(&plan).unwrap();
    assert_eq!(partial, area.collect_outputs(QUOTA).unwrap());
    assert_eq!(partial.len(), 2);
    assert_eq!(partial[0].relative, "a");
    for relative in ["sub/other", "other"] {
        write(&area, relative, 0);
        assert!(matches!(
            area.collect_allowed(&plan),
            Err(WorkspaceError::ForbiddenEntry)
        ));
        fs::remove_file(area.path().join(relative)).unwrap();
    }
    for relative in ["sub/other", "other", "sub/optional"] {
        fs::create_dir(area.path().join(relative)).unwrap();
        assert!(matches!(
            area.collect_allowed(&plan),
            Err(WorkspaceError::ForbiddenEntry)
        ));
        fs::remove_dir(area.path().join(relative)).unwrap();
    }
    let file_instead = OutputPlan::new(&["a/nested", "sub/file"], QUOTA).unwrap();
    assert!(matches!(
        area.collect_allowed(&file_instead),
        Err(WorkspaceError::ForbiddenEntry)
    ));
    assert_eq!(area.collect_allowed(&plan).unwrap(), partial);
}

#[test]
fn planned_collection_enforces_each_quota_and_refuses_hard_links() {
    let root = Root::new();
    let area = TaskWorkspace::create(&root.0, "limited").unwrap();
    write(&area, "sub/item", 3);
    let collect = |files, bytes, entries| {
        let plan = OutputPlan::new(
            &["sub/item"],
            Quota {
                max_files: files,
                max_total_bytes: bytes,
                max_entries: entries,
            },
        )
        .unwrap();
        area.collect_allowed(&plan)
    };
    assert_eq!(collect(1, 3, 3).unwrap()[0].bytes, 3);
    assert!(matches!(
        collect(0, 3, 3),
        Err(WorkspaceError::TooManyFiles)
    ));
    assert!(matches!(
        collect(1, 2, 3),
        Err(WorkspaceError::QuotaExceeded)
    ));
    assert!(matches!(
        collect(1, 3, 2),
        Err(WorkspaceError::TooManyEntries)
    ));
    let external = root.0.join("external");
    fs::hard_link(area.path().join("sub/item"), &external).unwrap();
    assert!(matches!(
        collect(1, 3, 3),
        Err(WorkspaceError::ForbiddenEntry)
    ));
    area.finish().unwrap();
    assert_eq!(fs::read(external).unwrap(), b"xxx");
}

#[test]
fn creates_distinct_private_directories_and_cleans_up_on_finish_and_drop() {
    let root = Root::new();
    let a = TaskWorkspace::create(&root.0, "fixture-task").unwrap();
    let b = TaskWorkspace::create(&root.0, "fixture-task").unwrap();
    assert_ne!(a.path(), b.path());
    assert_eq!(
        a.path().parent(),
        Some(fs::canonicalize(&root.0).unwrap().as_path())
    );
    #[cfg(unix)]
    {
        use std::os::unix::fs::PermissionsExt;
        let mode = fs::metadata(a.path()).unwrap().permissions().mode();
        assert_eq!(mode & 0o777, 0o700);
    }
    write(&a, "out/deep/x.txt", 3);
    let path_b = b.path().to_owned();
    a.finish().unwrap();
    // Cancelamento ou erro: sair de âmbito também remove.
    drop(b);
    assert!(!path_b.exists());
    assert_eq!(root.entries(), 0);
}

#[test]
fn cleans_up_when_a_task_panics() {
    let root = Root::new();
    let path = root.0.clone();
    let result = std::panic::catch_unwind(move || {
        let workspace = TaskWorkspace::create(&path, "fixture-task").unwrap();
        write(&workspace, "partial.bin", 10);
        panic!("falha simulada");
    });
    assert!(result.is_err());
    assert_eq!(root.entries(), 0);
}

#[test]
fn rejects_invalid_task_ids_and_roots() {
    let root = Root::new();
    for id in ["", "-a", "a-", "A", "a/b", "..", "a b", &"a".repeat(65)] {
        assert!(matches!(
            TaskWorkspace::create(&root.0, id),
            Err(WorkspaceError::InvalidTaskId)
        ));
    }
    let missing = root.0.join("missing");
    assert!(matches!(
        TaskWorkspace::create(&missing, "t"),
        Err(WorkspaceError::InvalidRoot)
    ));
    let file = root.0.join("file");
    fs::write(&file, b"x").unwrap();
    assert!(matches!(
        TaskWorkspace::create(&file, "t"),
        Err(WorkspaceError::InvalidRoot)
    ));
}

#[cfg(unix)]
#[test]
fn rejects_symlinked_root() {
    let root = Root::new();
    let real = root.0.join("real");
    fs::create_dir(&real).unwrap();
    let link = root.0.join("link");
    std::os::unix::fs::symlink(&real, &link).unwrap();
    assert!(matches!(
        TaskWorkspace::create(&link, "t"),
        Err(WorkspaceError::InvalidRoot)
    ));
}

#[test]
fn output_allowlist_rejects_escape_and_ambiguous_names() {
    for path in [
        "a.txt",
        "dir/a.txt",
        "a/b/c/d.bin",
        "results_1.csv",
        "x-y.z",
    ] {
        assert!(parse_output_path(path).is_ok(), "{path}");
    }
    for path in [
        "",
        "/etc/passwd",
        "../x",
        "a/../x",
        "./x",
        ".hidden",
        "a//b",
        "a/",
        "a\\b",
        "c:x",
        "C.txt",
        "con",
        "nul.txt",
        "com1",
        "lpt9.log",
        "a b",
        "a.",
        "a/b./c",
        "con.",
        "a/b/c/d/e",
        "ü",
        &"a".repeat(65),
    ] {
        assert!(
            matches!(
                parse_output_path(path),
                Err(WorkspaceError::InvalidOutputPath)
            ),
            "{path:?}"
        );
    }
}

#[test]
fn collects_outputs_within_quota_in_canonical_order() {
    let root = Root::new();
    let workspace = TaskWorkspace::create(&root.0, "t").unwrap();
    write(&workspace, "b.txt", 2);
    write(&workspace, "a/c.txt", 3);
    write(&workspace, "a/b/d/e.bin", 0);
    assert_eq!(
        workspace.collect_outputs(QUOTA).unwrap(),
        vec![
            Output {
                relative: "a/b/d/e.bin".into(),
                bytes: 0
            },
            Output {
                relative: "a/c.txt".into(),
                bytes: 3
            },
            Output {
                relative: "b.txt".into(),
                bytes: 2
            },
        ]
    );
}

#[test]
fn enforces_file_count_size_and_depth_quotas() {
    let root = Root::new();
    let workspace = TaskWorkspace::create(&root.0, "t").unwrap();
    write(&workspace, "big.bin", 1_025);
    assert!(matches!(
        workspace.collect_outputs(QUOTA),
        Err(WorkspaceError::QuotaExceeded)
    ));
    let workspace = TaskWorkspace::create(&root.0, "t").unwrap();
    for index in 0..9 {
        write(&workspace, &format!("f{index}"), 1);
    }
    assert!(matches!(
        workspace.collect_outputs(QUOTA),
        Err(WorkspaceError::TooManyFiles)
    ));
    let workspace = TaskWorkspace::create(&root.0, "t").unwrap();
    // Criado fora da API: a recolha não confia em quem escreveu o diretório.
    fs::create_dir_all(workspace.path().join("a/b/c/d")).unwrap();
    assert!(matches!(
        workspace.collect_outputs(QUOTA),
        Err(WorkspaceError::TooDeep)
    ));
}

#[test]
fn collection_rejects_names_outside_the_allowlist() {
    let root = Root::new();
    let workspace = TaskWorkspace::create(&root.0, "t").unwrap();
    fs::write(workspace.path().join("Upper.txt"), b"x").unwrap();
    assert!(matches!(
        workspace.collect_outputs(QUOTA),
        Err(WorkspaceError::ForbiddenEntry)
    ));
}

#[cfg(unix)]
#[test]
fn symlinks_are_rejected_and_never_followed_on_cleanup() {
    use std::os::unix::fs::symlink;
    let root = Root::new();
    let outside = root.0.join("outside");
    fs::create_dir(&outside).unwrap();
    fs::write(outside.join("keep.txt"), b"keep").unwrap();
    let workspace = TaskWorkspace::create(&root.0, "t").unwrap();
    symlink(&outside, workspace.path().join("escape")).unwrap();
    assert!(matches!(
        workspace.collect_outputs(QUOTA),
        Err(WorkspaceError::ForbiddenEntry)
    ));
    // output_path também recusa atravessar a ligação.
    assert!(matches!(
        workspace.output_path("escape/x.txt"),
        Err(WorkspaceError::ForbiddenEntry)
    ));
    symlink(outside.join("keep.txt"), workspace.path().join("file-link")).unwrap();
    workspace.finish().unwrap();
    assert_eq!(fs::read(outside.join("keep.txt")).unwrap(), b"keep");
    assert_eq!(root.entries(), 1);
}

#[cfg(unix)]
#[test]
fn special_files_are_rejected() {
    use std::os::unix::net::UnixListener;
    let root = Root::new();
    let workspace = TaskWorkspace::create(&root.0, "t").unwrap();
    let _listener = UnixListener::bind(workspace.path().join("sock")).unwrap();
    assert!(matches!(
        workspace.collect_outputs(QUOTA),
        Err(WorkspaceError::ForbiddenEntry)
    ));
}

#[test]
fn concurrent_creation_yields_exclusive_directories() {
    let root = Root::new();
    let base: &Path = &root.0;
    let paths: Vec<PathBuf> = std::thread::scope(|scope| {
        let handles: Vec<_> = (0..16)
            .map(|_| {
                scope.spawn(move || {
                    let workspace = TaskWorkspace::create(base, "same-task").unwrap();
                    let path = workspace.path().to_owned();
                    std::mem::forget(workspace);
                    path
                })
            })
            .collect();
        handles
            .into_iter()
            .map(|handle| handle.join().unwrap())
            .collect()
    });
    let mut unique = paths.clone();
    unique.sort();
    unique.dedup();
    assert_eq!(unique.len(), 16);
    assert_eq!(root.entries(), 16);
}

#[test]
fn finish_tolerates_directory_already_removed() {
    let root = Root::new();
    let workspace = TaskWorkspace::create(&root.0, "t").unwrap();
    fs::remove_dir_all(workspace.path()).unwrap();
    workspace.finish().unwrap();
}

#[test]
fn entry_limit_bounds_the_walk_even_without_files() {
    let root = Root::new();
    let workspace = TaskWorkspace::create(&root.0, "t").unwrap();
    for index in 0..40 {
        fs::create_dir(workspace.path().join(format!("d{index}"))).unwrap();
    }
    assert!(matches!(
        workspace.collect_outputs(QUOTA),
        Err(WorkspaceError::TooManyEntries)
    ));
}

#[test]
fn replaced_directory_is_neither_used_collected_nor_deleted() {
    let root = Root::new();
    let workspace = TaskWorkspace::create(&root.0, "t").unwrap();
    let path = workspace.path().to_owned();
    // Mover em vez de apagar mantém o inode original vivo, para não ser reutilizado.
    fs::rename(&path, root.0.join("moved-away")).unwrap();
    // Outro dono cria um diretório com o mesmo nome e conteúdo próprio, sem o marcador.
    fs::create_dir(&path).unwrap();
    fs::write(path.join("third-party.txt"), b"keep").unwrap();
    assert!(matches!(
        workspace.output_path("new.txt"),
        Err(WorkspaceError::IdentityChanged)
    ));
    assert!(matches!(
        workspace.collect_outputs(QUOTA),
        Err(WorkspaceError::IdentityChanged)
    ));
    assert!(matches!(
        workspace.finish(),
        Err(WorkspaceError::IdentityChanged)
    ));
    assert_eq!(fs::read(path.join("third-party.txt")).unwrap(), b"keep");
    assert!(!path.join("new.txt").exists());
}

#[test]
fn missing_or_altered_marker_means_uncertain_identity_and_nothing_is_deleted() {
    for alteration in ["missing", "altered", "directory"] {
        let root = Root::new();
        let workspace = TaskWorkspace::create(&root.0, "t").unwrap();
        write(&workspace, "result.txt", 4);
        let marker = workspace.path().join(OWNER_MARKER);
        fs::remove_file(&marker).unwrap();
        match alteration {
            "altered" => fs::write(&marker, b"other-token").unwrap(),
            "directory" => fs::create_dir(&marker).unwrap(),
            _ => {}
        }
        let path = workspace.path().to_owned();
        assert!(
            matches!(workspace.finish(), Err(WorkspaceError::IdentityChanged)),
            "{alteration}"
        );
        assert_eq!(fs::read(path.join("result.txt")).unwrap(), b"xxxx");
    }
}

#[test]
fn owner_marker_is_reserved_and_not_an_output() {
    let root = Root::new();
    let workspace = TaskWorkspace::create(&root.0, "t").unwrap();
    for path in [OWNER_MARKER, "a/_biolab-owner", "_biolab-owner/x"] {
        // O contrato público e o uso concreto rejeitam o nome reservado da mesma forma.
        assert!(matches!(
            parse_output_path(path),
            Err(WorkspaceError::InvalidOutputPath)
        ));
        assert!(matches!(
            workspace.output_path(path),
            Err(WorkspaceError::InvalidOutputPath)
        ));
    }
    write(&workspace, "a.txt", 1);
    assert_eq!(
        workspace.collect_outputs(QUOTA).unwrap(),
        vec![Output {
            relative: "a.txt".into(),
            bytes: 1
        }]
    );
}

#[test]
fn final_destination_must_be_absent_or_a_regular_file() {
    let root = Root::new();
    let workspace = TaskWorkspace::create(&root.0, "t").unwrap();
    fs::create_dir(workspace.path().join("taken")).unwrap();
    assert!(matches!(
        workspace.output_path("taken"),
        Err(WorkspaceError::ForbiddenEntry)
    ));
    write(&workspace, "file.txt", 1);
    assert!(workspace.output_path("file.txt").is_ok());
    // Um intermédio que é ficheiro também é recusado.
    assert!(matches!(
        workspace.output_path("file.txt/x"),
        Err(WorkspaceError::ForbiddenEntry)
    ));
}

#[cfg(unix)]
#[test]
fn final_destination_symlink_is_refused() {
    let root = Root::new();
    let outside = root.0.join("outside.txt");
    fs::write(&outside, b"keep").unwrap();
    let workspace = TaskWorkspace::create(&root.0, "t").unwrap();
    std::os::unix::fs::symlink(&outside, workspace.path().join("link.txt")).unwrap();
    assert!(matches!(
        workspace.output_path("link.txt"),
        Err(WorkspaceError::ForbiddenEntry)
    ));
    assert_eq!(fs::read(&outside).unwrap(), b"keep");
}

#[test]
fn replaced_by_file_is_not_deleted() {
    let root = Root::new();
    let workspace = TaskWorkspace::create(&root.0, "t").unwrap();
    let path = workspace.path().to_owned();
    fs::remove_dir_all(&path).unwrap();
    fs::write(&path, b"keep").unwrap();
    assert!(matches!(
        workspace.finish(),
        Err(WorkspaceError::IdentityChanged)
    ));
    assert_eq!(fs::read(&path).unwrap(), b"keep");
}

#[test]
fn nested_marker_name_is_rejected_and_the_real_marker_is_preserved() {
    let root = Root::new();
    let workspace = TaskWorkspace::create(&root.0, "t").unwrap();
    write(&workspace, "a/ok.txt", 1);
    // Criado fora da API: o nome reservado num subdiretório não é saída válida.
    fs::write(workspace.path().join("a").join(OWNER_MARKER), b"x").unwrap();
    assert!(matches!(
        workspace.collect_outputs(QUOTA),
        Err(WorkspaceError::ForbiddenEntry)
    ));
    let marker = fs::read(workspace.path().join(OWNER_MARKER)).unwrap();
    fs::remove_file(workspace.path().join("a").join(OWNER_MARKER)).unwrap();
    assert_eq!(workspace.collect_outputs(QUOTA).unwrap().len(), 1);
    // A recolha não altera o marcador legítimo, e a limpeza continua possível.
    assert_eq!(
        fs::read(workspace.path().join(OWNER_MARKER)).unwrap(),
        marker
    );
    workspace.finish().unwrap();
}

#[test]
fn marker_counts_as_a_visited_entry() {
    let root = Root::new();
    let workspace = TaskWorkspace::create(&root.0, "t").unwrap();
    write(&workspace, "a.txt", 1);
    let tight = Quota {
        max_entries: 1,
        ..QUOTA
    };
    // Marcador + uma saída = 2 entradas visitadas.
    assert!(matches!(
        workspace.collect_outputs(tight),
        Err(WorkspaceError::TooManyEntries)
    ));
    let enough = Quota {
        max_entries: 2,
        ..QUOTA
    };
    assert_eq!(workspace.collect_outputs(enough).unwrap().len(), 1);
}

#[cfg(windows)]
#[test]
fn junction_root_is_rejected_on_windows() {
    // Fixture descartável: junção criada com mklink /J (não exige privilégios elevados).
    let root = Root::new();
    let real = root.0.join("real");
    fs::create_dir(&real).unwrap();
    let junction = root.0.join("junction");
    let status = std::process::Command::new("cmd")
        .args(["/C", "mklink", "/J"])
        .arg(&junction)
        .arg(&real)
        .stdout(std::process::Stdio::null())
        .status()
        .unwrap();
    assert!(status.success(), "mklink /J falhou");
    assert!(matches!(
        TaskWorkspace::create(&junction, "t"),
        Err(WorkspaceError::InvalidRoot)
    ));
    assert_eq!(fs::read_dir(&real).unwrap().count(), 0);
    fs::remove_dir(&junction).unwrap();
}

#[test]
fn hard_links_are_neither_collected_nor_written_through() {
    let root = Root::new();
    let outside = root.0.join("outside.txt");
    fs::write(&outside, b"keep").unwrap();
    let workspace = TaskWorkspace::create(&root.0, "t").unwrap();
    // Ligação física para um ficheiro fora do diretório de trabalho.
    fs::hard_link(&outside, workspace.path().join("linked.txt")).unwrap();
    assert!(matches!(
        workspace.collect_outputs(QUOTA),
        Err(WorkspaceError::ForbiddenEntry)
    ));
    assert!(matches!(
        workspace.output_path("linked.txt"),
        Err(WorkspaceError::ForbiddenEntry)
    ));
    // A limpeza remove só a ligação; o ficheiro de fora fica intacto.
    workspace.finish().unwrap();
    assert_eq!(fs::read(&outside).unwrap(), b"keep");
    assert_eq!(root.entries(), 1);
}

#[test]
fn hard_linked_marker_is_not_a_confirmed_identity() {
    let root = Root::new();
    let workspace = TaskWorkspace::create(&root.0, "t").unwrap();
    fs::hard_link(
        workspace.path().join(OWNER_MARKER),
        root.0.join("marker-copy"),
    )
    .unwrap();
    assert!(matches!(
        workspace.collect_outputs(QUOTA),
        Err(WorkspaceError::IdentityChanged)
    ));
    fs::remove_file(root.0.join("marker-copy")).unwrap();
    workspace.finish().unwrap();
    assert_eq!(root.entries(), 0);
}

#[cfg(windows)]
#[test]
fn junction_inside_the_workspace_is_rejected_and_not_followed_on_cleanup() {
    // Fixture descartável: junção para um diretório fora do diretório de trabalho.
    let root = Root::new();
    let outside = root.0.join("outside");
    fs::create_dir(&outside).unwrap();
    fs::write(outside.join("keep.txt"), b"keep").unwrap();
    let workspace = TaskWorkspace::create(&root.0, "t").unwrap();
    let junction = workspace.path().join("escape");
    let status = std::process::Command::new("cmd")
        .args(["/C", "mklink", "/J"])
        .arg(&junction)
        .arg(&outside)
        .stdout(std::process::Stdio::null())
        .status()
        .unwrap();
    assert!(status.success(), "mklink /J falhou");
    assert!(matches!(
        workspace.collect_outputs(QUOTA),
        Err(WorkspaceError::ForbiddenEntry)
    ));
    assert!(matches!(
        workspace.output_path("escape/x.txt"),
        Err(WorkspaceError::ForbiddenEntry)
    ));
    workspace.finish().unwrap();
    assert_eq!(fs::read(outside.join("keep.txt")).unwrap(), b"keep");
    assert_eq!(root.entries(), 1);
}

#[test]
fn output_path_parsing_is_bounded_before_splitting() {
    // Muitos separadores: recusado pelo comprimento, sem materializar componentes.
    assert!(matches!(
        parse_output_path(&"/".repeat(100_000)),
        Err(WorkspaceError::InvalidOutputPath)
    ));
    // Fronteira: quatro componentes de 64 bytes (259 bytes) aceites; cinco recusados.
    let name = "a".repeat(64);
    let four = [name.as_str(); 4].join("/");
    assert_eq!(four.len(), MAX_OUTPUT_PATH_BYTES);
    assert_eq!(parse_output_path(&four).unwrap().len(), 4);
    assert!(matches!(
        parse_output_path(&format!("{four}/b")),
        Err(WorkspaceError::InvalidOutputPath)
    ));
    assert!(matches!(
        parse_output_path("a/b/c/d/e"),
        Err(WorkspaceError::InvalidOutputPath)
    ));
}

#[test]
fn oversized_marker_is_not_a_confirmed_identity() {
    let root = Root::new();
    let workspace = TaskWorkspace::create(&root.0, "t").unwrap();
    let marker = workspace.path().join(OWNER_MARKER);
    let mut content = fs::read(&marker).unwrap();
    content.resize(300, b'x');
    fs::write(&marker, &content).unwrap();
    assert!(matches!(
        workspace.collect_outputs(QUOTA),
        Err(WorkspaceError::IdentityChanged)
    ));
    let path = workspace.path().to_owned();
    assert!(matches!(
        workspace.finish(),
        Err(WorkspaceError::IdentityChanged)
    ));
    assert!(path.exists());
}

#[test]
fn missing_directory_is_reported_and_cleanup_stays_idempotent() {
    let root = Root::new();
    let workspace = TaskWorkspace::create(&root.0, "t").unwrap();
    fs::remove_dir_all(workspace.path()).unwrap();
    assert!(matches!(
        workspace.output_path("a.txt"),
        Err(WorkspaceError::Missing)
    ));
    assert!(matches!(
        workspace.collect_outputs(QUOTA),
        Err(WorkspaceError::Missing)
    ));
    // Nada é recriado e `finish` trata a ausência como limpeza concluída.
    assert_eq!(root.entries(), 0);
    workspace.finish().unwrap();
}

#[test]
fn single_link_files_are_collected_at_quota_boundaries() {
    // Ficheiros com uma única ligação física, incluindo zero bytes, no limite exato.
    let root = Root::new();
    let workspace = TaskWorkspace::create(&root.0, "t").unwrap();
    write(&workspace, "empty.txt", 0);
    write(&workspace, "full.bin", 10);
    let exact = Quota {
        max_files: 2,
        max_total_bytes: 10,
        max_entries: 3,
    };
    assert_eq!(
        workspace.collect_outputs(exact).unwrap(),
        vec![
            Output {
                relative: "empty.txt".into(),
                bytes: 0
            },
            Output {
                relative: "full.bin".into(),
                bytes: 10
            },
        ]
    );
    let one_byte_short = Quota {
        max_total_bytes: 9,
        ..exact
    };
    assert!(matches!(
        workspace.collect_outputs(one_byte_short),
        Err(WorkspaceError::QuotaExceeded)
    ));
}

#[test]
fn substitute_with_a_copied_marker_is_not_the_same_directory() {
    // O original continua vivo (renomeado) e o substituto tem uma cópia exata do marcador:
    // só a identidade observada (inode ou índice de ficheiro) os distingue.
    let root = Root::new();
    let workspace = TaskWorkspace::create(&root.0, "t").unwrap();
    let path = workspace.path().to_owned();
    let marker = fs::read(path.join(OWNER_MARKER)).unwrap();
    fs::rename(&path, root.0.join("moved-away")).unwrap();
    fs::create_dir(&path).unwrap();
    fs::write(path.join(OWNER_MARKER), &marker).unwrap();
    fs::write(path.join("third-party.txt"), b"keep").unwrap();
    assert!(matches!(
        workspace.output_path("new.txt"),
        Err(WorkspaceError::IdentityChanged)
    ));
    assert!(matches!(
        workspace.collect_outputs(QUOTA),
        Err(WorkspaceError::IdentityChanged)
    ));
    assert!(matches!(
        workspace.finish(),
        Err(WorkspaceError::IdentityChanged)
    ));
    assert_eq!(fs::read(path.join("third-party.txt")).unwrap(), b"keep");
    assert!(root.0.join("moved-away").join(OWNER_MARKER).exists());
}
