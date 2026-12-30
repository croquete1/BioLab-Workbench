//! Uma identidade é o par dispositivo/objeto dentro da mesma fotografia.
//! Mesmo depois de perder a guarda, um marcador não identifica duas áreas.
use super::{FileId, QueueError, TrackedSnapshot, Tracking};
use std::collections::{HashMap, HashSet};

impl Tracking {
    fn objects(&self) -> impl Iterator<Item = FileId> + '_ {
        self.areas
            .values()
            .flat_map(|area| [area.stamp.directory, area.stamp.marker])
    }

    fn repeated<'a>(&'a self, storage: &'a [FileId]) -> impl Iterator<Item = FileId> + 'a {
        let mut seen = HashSet::with_capacity(2 * self.areas.len() + storage.len());
        self.objects()
            .chain(storage.iter().copied())
            .filter(move |id| !seen.insert(*id))
    }

    pub(super) fn require_distinct(&self) -> Result<(), QueueError> {
        if self.repeated(&[]).next().is_some() {
            return Err(QueueError::BindingMismatch);
        }
        Ok(())
    }

    fn claims_any(&self, ids: &[FileId]) -> bool {
        ids.contains(&self.root) || self.objects().any(|id| ids.contains(&id))
    }

    /// Até à confirmação, o documento anterior pode voltar a ser observado.
    /// Proteger também os objetos que a nova versão pretende libertar.
    pub(in crate::queue) fn reserved_for_publication(
        &self,
        proposed: Option<&Self>,
        candidate: FileId,
    ) -> bool {
        self.claims_any(&[candidate]) || proposed.is_some_and(|next| next.claims_any(&[candidate]))
    }

    /// O chamador já conferiu os três objetos de armazenamento entre si.
    pub(in crate::queue) fn require_separate_storage(
        &self,
        ids: &[FileId; 3],
    ) -> Result<(), QueueError> {
        if self.claims_any(ids) {
            return Err(QueueError::BindingMismatch);
        }
        Ok(())
    }
}

/// Grupos locais à fotografia, sem expor as identidades do sistema de ficheiros.
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub struct BindingConflict {
    pub job_id: u64,
    pub attempt: u32,
    pub directory_group: Option<usize>,
    pub marker_group: Option<usize>,
}

#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub struct StorageGroups {
    pub parent_group: Option<usize>,
    pub lock_group: Option<usize>,
    pub document_group: Option<usize>,
}

#[derive(Debug, PartialEq, Eq)]
pub struct BindingReview {
    pub job_count: usize,
    pub binding_count: usize,
    pub repeated_objects: usize,
    /// Só a leitura local sob bloqueio observa os objetos da fila.
    pub storage: Option<StorageGroups>,
    pub conflicts: Vec<BindingConflict>,
}

/// Diagnóstico de uma cópia v1. Nenhum nome é consultado no disco.
pub fn review_tracked_bindings(bytes: &[u8]) -> Result<BindingReview, QueueError> {
    binding_review(bytes, None)
}

/// Apenas o diagnóstico pode ler uma fotografia com objetos repetidos.
/// Nunca devolver a fotografia ou convertê-la numa abertura operacional.
pub(in crate::queue) fn binding_review(
    bytes: &[u8],
    local: Option<(FileId, [FileId; 3])>,
) -> Result<BindingReview, QueueError> {
    let snapshot = TrackedSnapshot::read_claims(bytes)?;
    let tracking = &snapshot.tracking;
    if local.is_some_and(|(root, ids)| root != tracking.root || ids.contains(&root)) {
        return Err(QueueError::BindingMismatch);
    }
    let ids = local.as_ref().map_or(&[][..], |(_, ids)| ids.as_slice());
    let mut groups = HashMap::new();
    for id in tracking.repeated(ids) {
        // A ordem depende das tarefas e das funções, nunca do valor do ID.
        let next = groups.len() + 1;
        groups.entry(id).or_insert(next);
    }
    let group = |id| groups.get(&id).copied();
    let conflicts = tracking
        .areas
        .iter()
        .filter_map(|(&job_id, area)| {
            let directory_group = group(area.stamp.directory);
            let marker_group = group(area.stamp.marker);
            (directory_group.is_some() || marker_group.is_some()).then_some(BindingConflict {
                job_id,
                attempt: area.attempt,
                directory_group,
                marker_group,
            })
        })
        .collect();
    let storage = local.map(|(_, [parent, lock, document])| StorageGroups {
        parent_group: group(parent),
        lock_group: group(lock),
        document_group: group(document),
    });
    Ok(BindingReview {
        job_count: snapshot.jobs.len(),
        binding_count: tracking.areas.len(),
        repeated_objects: groups.len(),
        storage,
        conflicts,
    })
}

#[test]
fn both_images_reserve_objects_until_release_has_been_published() {
    let raw = format!(
        "biolab-tracked-queue\t1\t{}\t7\t8\t1\nbiolab-queue\t1\n\
         1\tprivate\tfixture\tinterrupted\t1\n---\n\
         1\t1\tattempt-1-2-3\t7\t9\t7\t10\t12\n",
        super::PLATFORM
    );
    let active = TrackedSnapshot::parse(raw.as_bytes()).unwrap().tracking;
    let mut released = active.clone();
    released.areas.clear();
    for id in [(7, 9), (7, 10)] {
        assert!(active.reserved_for_publication(None, id));
        assert!(active.reserved_for_publication(Some(&released), id));
        assert!(released.reserved_for_publication(Some(&active), id));
        assert!(!released.reserved_for_publication(None, id));
        assert!(!active.reserved_for_publication(Some(&released), (8, id.1)));
    }
}

#[test]
fn a_new_batch_cannot_claim_an_existing_object_or_any_part_of_its_storage() {
    use crate::queue::{Binding, Queue, State};
    use crate::workspace::{directory_id, TaskWorkspace};
    use std::fs;

    let owner = TaskWorkspace::create(&std::env::temp_dir(), "bound-batch").unwrap();
    let path = owner.path().join("queue");
    let areas = owner.path().join("areas");
    fs::create_dir(&areas).unwrap();
    let root = directory_id(&areas).unwrap();
    let mut queue = Queue::create_tracked(&path, &areas).unwrap();
    queue
        .submit_batch(&[("a", "fixture"), ("b", "fixture")])
        .unwrap();
    let make_binding = |area: &TaskWorkspace| Binding {
        name: area
            .path()
            .file_name()
            .unwrap()
            .to_str()
            .unwrap()
            .to_owned(),
        stamp: area.area_stamp(),
        attempt: 1,
    };
    let a = TaskWorkspace::create(&areas, "attempt").unwrap();
    let b = TaskWorkspace::create(&areas, "attempt").unwrap();
    let first = make_binding(&a);
    let second = make_binding(&b);
    let original = fs::read(&path).unwrap();
    for object in queue
        .storage_origin()
        .unwrap()
        .observed_ids()
        .into_iter()
        .chain([first.stamp.directory, first.stamp.marker])
    {
        let mut other = second.clone();
        other.stamp.marker = object;
        assert!(matches!(
            queue.start_bound([(1, root, Some(&first)), (2, root, Some(&other))].into_iter()),
            Err(QueueError::BindingMismatch)
        ));
        assert!(queue
            .jobs()
            .iter()
            .all(|job| job.state == State::Queued && job.attempts == 0));
        assert_eq!(fs::read(&path).unwrap(), original);
    }
    queue
        .start_bound(std::iter::once((1, root, Some(&first))))
        .unwrap();
    let first_guard = queue.note_live_area(queue.get(1).unwrap());
    let started = fs::read(&path).unwrap();
    let mut other = second.clone();
    other.stamp.directory = first.stamp.marker;
    assert!(matches!(
        queue.start_bound(std::iter::once((2, root, Some(&other)))),
        Err(QueueError::BindingMismatch)
    ));
    assert_eq!(fs::read(&path).unwrap(), started);
    queue
        .start_bound(std::iter::once((2, root, Some(&second))))
        .unwrap();
    assert!(queue
        .jobs()
        .iter()
        .all(|job| job.state == State::Running && job.attempts == 1));
    assert!(a.path().is_dir() && b.path().is_dir());
    let _second_guard = queue.note_live_area(queue.get(2).unwrap());
    let id = queue.submit("c", "fixture").unwrap();
    let before_loss = fs::read(&path).unwrap();
    assert!(queue
        .check_prefix(std::iter::once(queue.get(id).unwrap()))
        .unwrap());
    let c = TaskWorkspace::create(&areas, "attempt").unwrap();
    let third = make_binding(&c);
    // Perda depois da conferência inicial, durante a preparação do lote.
    let prepared = std::iter::once_with(|| {
        drop(first_guard);
        (id, root, Some(&third))
    });
    assert!(matches!(
        queue.start_bound(prepared),
        Err(QueueError::CustodyRequired)
    ));
    assert_eq!(fs::read(&path).unwrap(), before_loss);
    let waiting = queue.get(id).unwrap();
    assert_eq!((waiting.state, waiting.attempts), (State::Queued, 0));
    assert!(a.path().is_dir() && b.path().is_dir());
}
