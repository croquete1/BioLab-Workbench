//! Apenas a bancada sintética. O supervisor cria o espaço privado antes do
//! filho e mantém descritores fora da fila. Sem adoção por caminho ou TSV.
use crate::queue::{
    storage::checked_bounded_path, LockGuard, ProcessCleanup, Queue, QueueError, State,
    TrackedSnapshot,
};
use crate::recovery::ReleaseError;
use crate::workspace::{
    directory_id, handle_id, ObjectReference, OutputPlan, Quota, TaskWorkspace, OWNER_MARKER,
};
use std::collections::HashSet;
use std::fs::{self, File};
use std::io::{self, Read};
use std::path::{Path, PathBuf};
use std::process::{Child, Command, Stdio};
use std::time::{Duration, Instant};

type Result<T> = std::result::Result<T, ReleaseError>;
type Id = (u64, u64);
const CASE: &str =
    "queue::fixture::retirement::only_the_original_disposable_pair_can_be_retired_after_owner_exit";
const CHILD: &str = "BIOLAB_TEST_RETIRE_PAIR";
const OUTPUTS: [&[u8]; 2] = [b"one", b"p"];

fn require(ok: bool) -> Result<()> {
    ok.then_some(()).ok_or(QueueError::BindingMismatch.into())
}

struct Pinned {
    path: PathBuf,
    id: Id,
    _reference: ObjectReference,
    bytes: Option<Vec<u8>>,
}

impl Pinned {
    fn directory(path: PathBuf) -> Result<Self> {
        let id = directory_id(&path)?;
        let reference = ObjectReference::directory(&path, id)?;
        Ok(Self {
            path,
            id,
            _reference: reference,
            bytes: None,
        })
    }

    fn file(path: PathBuf, max: usize) -> Result<Self> {
        let id = checked_bounded_path(&path, max)?;
        let reference = ObjectReference::file(&path, id)?;
        let bytes = Self::read(&path, id, max)?;
        Ok(Self {
            path,
            id,
            _reference: reference,
            bytes: Some(bytes),
        })
    }

    fn read(path: &Path, id: Id, max: usize) -> Result<Vec<u8>> {
        let file = File::open(path).map_err(QueueError::from)?;
        require(handle_id(&file)? == id)?;
        let mut bytes = Vec::new();
        file.take(max as u64 + 1)
            .read_to_end(&mut bytes)
            .map_err(QueueError::from)?;
        require(bytes.len() <= max)?;
        Ok(bytes)
    }

    fn verify(&self) -> Result<()> {
        if let Some(bytes) = &self.bytes {
            require(checked_bounded_path(&self.path, bytes.len())? == self.id)?;
            require(Self::read(&self.path, self.id, bytes.len())? == *bytes)
        } else {
            require(directory_id(&self.path)? == self.id)
        }
    }

    fn count(&self, n: usize) -> Result<()> {
        self.verify()?;
        let mut entries = fs::read_dir(&self.path).map_err(QueueError::from)?;
        for _ in 0..n {
            require(matches!(entries.next(), Some(Ok(_))))?;
        }
        require(entries.next().is_none())
    }

    fn remove(self) -> Result<()> {
        require(crate::queue::publication_budget::root::file(&self.path))?;
        self.verify()?;
        let Self {
            path,
            bytes,
            _reference,
            ..
        } = self;
        // Libertar o handle após a remoção e antes de confirmar a ausência em Windows.
        if bytes.is_some() {
            fs::remove_file(&path)
        } else {
            fs::remove_dir(&path)
        }
        .map_err(QueueError::from)?;
        drop(_reference);
        require(matches!(fs::symlink_metadata(path), Err(e) if e.kind()==io::ErrorKind::NotFound))
    }
}

struct Area {
    folder: Pinned,
    marker: Pinned,
    item: Pinned,
}

impl Area {
    fn capture(path: PathBuf, expected: &[u8]) -> Result<Self> {
        let folder = Pinned::directory(path)?;
        folder.count(2)?;
        let marker = Pinned::file(folder.path.join(OWNER_MARKER), 256)?;
        let item = Pinned::file(folder.path.join("item"), expected.len())?;
        require(item.bytes.as_deref() == Some(expected))?;
        require(marker.id.0 == folder.id.0 && item.id.0 == folder.id.0)?;
        Ok(Self {
            folder,
            marker,
            item,
        })
    }
    fn verify(&self) -> Result<()> {
        self.folder.count(2)?;
        self.marker.verify()?;
        self.item.verify()
    }
    fn remove(self) -> Result<()> {
        self.verify()?;
        self.item.remove()?;
        self.folder.count(1)?;
        self.marker.remove()?;
        self.folder.remove()
    }
}

fn verify_pair(root: &Pinned, pair: &[Area; 2]) -> Result<()> {
    root.count(2)?;
    for area in pair {
        require(area.folder.id.0 == root.id.0)?;
        area.verify()?;
    }
    Ok(())
}

// Uma sessão de teste tem exatamente dois descartáveis. Não aceitar um
// inventário fornecido pelo filho, nem pesquisar outras raízes.
struct Evidence {
    parent: Pinned,
    root: Pinned,
    lock: ObjectReference,
    original: TrackedSnapshot,
    pair: [Area; 2],
}

impl Evidence {
    fn capture(session: &TaskWorkspace) -> Result<Self> {
        let parent = Pinned::directory(session.path().to_owned())?;
        let path = parent.path.join("queue");
        let lock_path = LockGuard::path(&path);
        let lock = ObjectReference::file(&lock_path, checked_bounded_path(&lock_path, 128)?)?;
        let root = Pinned::directory(parent.path.join("areas"))?;
        let original = TrackedSnapshot::parse(&Pinned::file(path, 4096)?.bytes.unwrap())?;
        require(original.jobs().len() == 2 && original.binding_count() == 2)?;
        require(original.tracking.root == root.id && root.id.0 == parent.id.0)?;
        let capture = |index: usize| -> Result<Area> {
            let job = &original.jobs()[index];
            require(
                job.id == index as u64 + 1
                    && job.state == State::Running
                    && job.attempts == 1
                    && job.adapter_id == "fixture"
                    && job.key == ["a", "b"][index],
            )?;
            let binding = original
                .tracking
                .areas
                .get(&job.id)
                .ok_or(QueueError::BindingMismatch)?;
            let area = Area::capture(root.path.join(&binding.name), OUTPUTS[index])?;
            require(
                area.folder.id == binding.stamp.directory && area.marker.id == binding.stamp.marker,
            )?;
            Ok(area)
        };
        let pair = [capture(0)?, capture(1)?];
        verify_pair(&root, &pair)?;
        Ok(Self {
            parent,
            root,
            lock,
            original,
            pair,
        })
    }

    fn check(&self, queue: &Queue, observation: ProcessCleanup) -> Result<()> {
        observation
            .require_empty()
            .map_err(ReleaseError::Observation)?;
        self.parent.verify()?;
        require(queue.storage_path() == self.parent.path.join("queue"))?;
        require(self.lock.matches_file(handle_id(&queue.retain_marker())?))?;
        queue.check_document()?;
        queue.check_root(&self.root.path)?;
        require(queue.tracking() == Some(&self.original.tracking))?;
        let mut expected = self.original.jobs.clone();
        for job in &mut expected {
            job.state = State::Cancelled;
        }
        require(queue.jobs() == expected)?;
        verify_pair(&self.root, &self.pair)
    }

    fn retire(self, queue: &mut Queue, observation: ProcessCleanup) -> Result<()> {
        self.check(queue, observation)?;
        for (index, area) in self.pair.into_iter().enumerate() {
            self.parent.verify()?;
            queue.check_document()?;
            self.root.count(2 - index)?;
            area.remove()?;
        }
        self.root.count(0)?;
        queue.check_document()?;
        queue.commit_reconciliation(&HashSet::new(), &HashSet::from([1, 2]))?;
        Ok(())
    }
}

fn producer() -> ! {
    assert!(std::env::args().skip(1).eq(["--exact", CASE]));
    let root = Path::new("areas");
    fs::create_dir(root).unwrap();
    let mut queue = Queue::create_tracked(Path::new("queue"), root).unwrap();
    queue
        .submit_batch(&[("a", "fixture"), ("b", "fixture")])
        .unwrap();
    let quota = Quota {
        max_files: 1,
        max_total_bytes: 3,
        max_entries: 2,
    };
    let jobs = queue
        .jobs()
        .iter()
        .map(|job| (job.clone(), OutputPlan::new(&["item"], quota).unwrap()))
        .collect();
    let mut owners = queue.start_custodied_batch(root, jobs).unwrap();
    owners[0].write_output(&queue, "item", OUTPUTS[0]).unwrap();
    let mut partial = owners[1].begin_output(&queue, "item", 3).unwrap();
    partial.append(&queue, OUTPUTS[1]).unwrap();
    File::create_new("ready").unwrap();
    std::thread::sleep(Duration::from_secs(30));
    panic!("faltou o corte do produtor")
}

struct Producer(Child);
impl Drop for Producer {
    fn drop(&mut self) {
        if !matches!(self.0.try_wait(), Ok(Some(_))) {
            let _ = self.0.kill();
            let _ = self.0.wait();
        }
    }
}

#[test]
fn only_the_original_disposable_pair_can_be_retired_after_owner_exit() {
    match std::env::var(CHILD) {
        Ok(value) if value == "pair" => producer(),
        Err(std::env::VarError::NotPresent) => (),
        _ => panic!("modo inesperado"),
    }
    let mut session = TaskWorkspace::create(&std::env::temp_dir(), "pair").unwrap();
    session.defer_cleanup();
    let path = session.path().join("queue");
    let mut command = Command::new(std::env::current_exe().unwrap());
    command
        .args(["--exact", CASE])
        .env_clear()
        .env(CHILD, "pair")
        .env("RUST_TEST_NOCAPTURE", "1")
        .stderr(Stdio::inherit())
        .current_dir(session.path())
        .stdin(Stdio::null())
        .stdout(Stdio::null());
    #[cfg(windows)]
    for key in ["SystemRoot", "WINDIR"] {
        if let Some(value) = std::env::var_os(key) {
            command.env(key, value);
        }
    }
    let mut child = Producer(command.spawn().unwrap());
    let deadline = Instant::now() + Duration::from_secs(15);
    while !session.path().join("ready").exists() {
        assert!(child.0.try_wait().unwrap().is_none() && Instant::now() < deadline);
        std::thread::sleep(Duration::from_millis(10));
    }
    assert!(matches!(
        Queue::open_tracked(&path),
        Err(QueueError::Locked)
    ));
    let document = Pinned::file(path.clone(), 4096).unwrap();
    let proof = Evidence::capture(&session).unwrap();
    assert!(child.0.try_wait().unwrap().is_none());
    child.0.kill().unwrap();
    let exit = child.0.wait().unwrap();
    #[cfg(windows)]
    assert_eq!(exit.code(), Some(1));
    #[cfg(unix)]
    assert_eq!(
        std::os::unix::process::ExitStatusExt::signal(&exit),
        Some(9)
    );
    // O único produtor é o próprio filho fixo. Não inicia descendentes.
    let observed = ProcessCleanup::ConfirmedEmpty;
    document.verify().unwrap();
    drop(document);
    let mut queue = Queue::open_tracked(&path).unwrap();
    let snapshot = TrackedSnapshot::parse(&fs::read(&path).unwrap()).unwrap();
    assert_eq!(snapshot.tracking, proof.original.tracking);
    assert!(snapshot
        .jobs()
        .iter()
        .all(|job| job.state == State::Interrupted));
    queue.cancel_reviewed(&snapshot, &[2]).unwrap();
    assert!(proof.check(&queue, observed).is_err());
    let current = TrackedSnapshot::parse(&fs::read(&path).unwrap()).unwrap();
    queue.cancel_reviewed(&current, &[1]).unwrap();
    for state in [
        ProcessCleanup::ProcessesRemaining,
        ProcessCleanup::Unconfirmed,
    ] {
        assert!(matches!(
            proof.check(&queue, state),
            Err(ReleaseError::Observation(_))
        ));
    }
    let old = queue.jobs().to_vec();
    let root = proof.root.path.clone();
    let before = fs::read(&path).unwrap();
    let foreign = proof.pair[1].folder.path.join("extra");
    fs::write(&foreign, b"preserve").unwrap();
    assert!(proof.check(&queue, observed).is_err());
    assert_eq!(fs::read(&path).unwrap(), before);
    assert_eq!(fs::read(&foreign).unwrap(), b"preserve");
    proof.pair[0].verify().unwrap();
    // Só a própria bancada conhece e retira a entrada injetada.
    fs::remove_file(foreign).unwrap();
    proof.retire(&mut queue, observed).unwrap();
    assert!(fs::read_dir(&root).unwrap().next().is_none());
    drop(queue);
    let mut queue = Queue::open_tracked(&path).unwrap();
    assert_eq!(queue.submit("a", "fixture").unwrap(), 1);
    assert_eq!(queue.submit("b", "fixture").unwrap(), 2);
    assert!(queue.requeue_batch(&[1, 2]).is_err());
    assert_eq!(queue.jobs(), old);
    assert_eq!(queue.inspect_areas(&root).unwrap().pending_terminal, 0);
    assert_eq!(
        TrackedSnapshot::parse(&fs::read(&path).unwrap())
            .unwrap()
            .binding_count(),
        0
    );
    drop(queue);
    session.finish().unwrap();
}

#[test]
fn replacement_or_extra_entry_prevents_the_first_removal() {
    let session = TaskWorkspace::create(&std::env::temp_dir(), "refusal").unwrap();
    let path = session.path().join("areas");
    fs::create_dir(&path).unwrap();
    let root = Pinned::directory(path.clone()).unwrap();
    let make = |name: &str, data: &[u8]| {
        let folder = path.join(name);
        fs::create_dir(&folder).unwrap();
        fs::write(folder.join(OWNER_MARKER), b"marker").unwrap();
        fs::write(folder.join("item"), data).unwrap();
        Area::capture(folder, data).unwrap()
    };
    let pair = [make("first", OUTPUTS[0]), make("second", OUTPUTS[1])];
    verify_pair(&root, &pair).unwrap();
    let extra = path.join("second/extra");
    fs::write(&extra, b"preserve").unwrap();
    assert!(verify_pair(&root, &pair).is_err());
    assert_eq!(fs::read(&extra).unwrap(), b"preserve");
    fs::remove_file(extra).unwrap();
    let item = path.join("second/item");
    fs::write(&item, b"x").unwrap();
    assert!(verify_pair(&root, &pair).is_err());
    fs::write(&item, b"p").unwrap();
    verify_pair(&root, &pair).unwrap();
    let saved = session.path().join("saved");
    fs::rename(&item, &saved).unwrap();
    fs::write(&item, b"p").unwrap();
    assert!(verify_pair(&root, &pair).is_err());
    for name in [&item, &saved] {
        assert_eq!(fs::read(name).unwrap(), b"p");
    }
    assert_eq!(fs::read(path.join("first/item")).unwrap(), b"one");
    drop(pair);
    drop(root);
    session.finish().unwrap();
}
