//! Observação do armazenamento v2 sem liquidar a publicação, recuperar
//! tentativas nem abrir as áreas transitórias para escrita.
use super::{pair, Document, Publication, ScratchSummary, MAX_DOCUMENT_BYTES};
use crate::queue::{
    compare_reopening,
    scratch::{
        echo::{shared_directories, EchoContract},
        Kind,
    },
    storage::{
        read_bounded_file, scratch_header, storage_parent, verify_bytes, Checkpoint, FileId, Image,
        StorageSite,
    },
    LockGuard, Queue, QueueError, ReopeningSummary, State, MAX_ATTEMPTS,
};
use crate::workspace::directory_id;
use std::path::Path;

#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub struct PendingAttempt {
    pub job_id: u64,
    pub attempt: u32,
    pub state: State,
    pub attempt_limit_reached: bool,
}

#[derive(Debug, PartialEq, Eq)]
pub struct ScratchInspection {
    pub summary: ScratchSummary,
    /// Compara apenas a referência no cabeçalho com a compilada. A fila
    /// de escrita e releitura não tem artefacto externo.
    pub compiled_artifact_match: Option<bool>,
    /// Uma entrada visível é motivo para preservar a pasta. A ausência
    /// de entradas não prova disponibilidade de espaço nem saída do dono.
    pub slots_have_entries: bool,
    pub delivery_has_entries: Option<bool>,
    pub pending: Vec<PendingAttempt>,
}

#[derive(Clone, Copy, PartialEq, Eq)]
struct Entries {
    slots: bool,
    delivery: Option<bool>,
}

fn has_entries(path: &Path) -> Result<bool, QueueError> {
    Ok(std::fs::read_dir(path)?.next().transpose()?.is_some())
}

fn layout(
    path: &Path,
    root: &Path,
    outer: FileId,
    doc: &Document<'_>,
) -> Result<(FileId, Kind, Entries), QueueError> {
    if directory_id(root).map_err(|_| QueueError::BindingMismatch)? != outer {
        return Err(QueueError::BindingMismatch);
    }
    if doc.shared {
        let pin = doc.pin.ok_or(QueueError::BindingMismatch)?;
        let (slots, delivery) = shared_directories(path, root)?;
        let entries = Entries {
            slots: has_entries(&root.join("slots"))?,
            delivery: Some(has_entries(&root.join("delivery"))?),
        };
        Ok((slots, Kind::SharedEcho(pin.to_owned(), delivery.1), entries))
    } else {
        let kind = doc
            .pin
            .map_or(Kind::RoundTrip, |pin| Kind::Echo(pin.to_owned()));
        Ok((
            outer,
            kind,
            Entries {
                slots: has_entries(root)?,
                delivery: None,
            },
        ))
    }
}

fn observe<T>(
    path: &Path,
    root: &Path,
    report: impl FnOnce(&Document<'_>, Publication, FileId, Option<bool>, Entries) -> T,
) -> Result<T, QueueError> {
    let path = Queue::resolve_storage_path(path)?;
    let root = std::path::absolute(root)?;
    let outer = directory_id(&root).map_err(|_| QueueError::BindingMismatch)?;
    storage_parent(&path, outer)?;
    let lock = LockGuard::existing(&path, false)?;
    let (file, bytes) = read_bounded_file(&path, MAX_DOCUMENT_BYTES)?;
    let doc = Document::parse(&bytes)?;
    if doc.version != 2 {
        return Err(QueueError::BindingMismatch);
    }
    let (slots, kind, entries) = layout(&path, &root, outer, &doc)?;
    let site = StorageSite::capture(&path, slots, &lock)?;
    if doc.header != scratch_header(slots, site, &kind).as_bytes() {
        return Err(QueueError::BindingMismatch);
    }
    let (record, position) = Checkpoint::inspect(&path, Image { file, data: &bytes })?;
    let compatible = doc
        .pin
        .map(EchoContract::compiled_pin_matches)
        .transpose()?;
    let output = report(&doc, position, file, compatible, entries);
    verify_bytes(&path, file, &bytes, MAX_DOCUMENT_BYTES)?;
    record.verify(&path)?;
    site.verify(&path, slots, &lock)?;
    if layout(&path, &root, outer, &doc)? != (slots, kind, entries) {
        return Err(QueueError::BindingMismatch);
    }
    Ok(output)
}

/// Exige o bloqueio já existente e confere as identidades locais da fila,
/// do registo e dos diretórios. Não prova a saída do processo nem a custódia.
pub fn inspect_local(path: &Path, root: &Path) -> Result<ScratchInspection, QueueError> {
    observe(path, root, |doc, position, _, compatible, entries| {
        ScratchInspection {
            summary: doc.summary(position),
            compiled_artifact_match: compatible,
            slots_have_entries: entries.slots,
            delivery_has_entries: entries.delivery,
            pending: doc
                .jobs
                .iter()
                .filter(|job| matches!(job.state, State::Running | State::Interrupted))
                .map(|job| PendingAttempt {
                    job_id: job.id,
                    attempt: job.attempts,
                    state: job.state,
                    attempt_limit_reached: job.attempts >= MAX_ATTEMPTS,
                })
                .collect(),
        }
    })
}

/// Confronta o par anterior (fila, linha `===`, registo) com a publicação
/// local estabilizada. A cópia não prova proveniência nem ordem temporal.
pub fn check_local_reopening(
    path: &Path,
    root: &Path,
    previous: &[u8],
) -> Result<Option<ReopeningSummary>, QueueError> {
    let Some((prior, _, original)) = pair(previous)? else {
        return Ok(None);
    };
    observe(path, root, |doc, position, file, compatible, entries| {
        if position != Publication::Settled
            || entries.slots
            || compatible == Some(false)
            || prior.header != doc.header
            || original.0 != file.0
        {
            return None;
        }
        let summary = compare_reopening(prior.jobs, &doc.jobs)?;
        // A reabertura só substitui a fila se interromper tentativas.
        let replaced = original != file;
        (replaced == (summary.running_to_interrupted > 0)).then_some(summary)
    })
}

#[test]
fn replacement_during_local_inspection_discards_the_entire_report() {
    use crate::{queue::scratch::ScratchQueue, workspace::TaskWorkspace};
    use std::fs;

    let owner = TaskWorkspace::create(&std::env::temp_dir(), "scratch-read").unwrap();
    let queue = owner.path().join("queue");
    let root = owner.path().join("root");
    let saved = owner.path().join("saved");
    fs::create_dir(&root).unwrap();
    drop(ScratchQueue::create(&queue, &root).unwrap());
    for file in [&queue, &queue.with_extension("checkpoint.lock")] {
        let changed = observe(&queue, &root, |_, _, _, _, _| {
            fs::rename(file, &saved).unwrap();
            fs::copy(&saved, file).unwrap();
        });
        assert!(changed.is_err());
        assert_eq!(fs::read(file).unwrap(), fs::read(&saved).unwrap());
        fs::remove_file(file).unwrap();
        fs::rename(&saved, file).unwrap();
    }
    let changed = observe(&queue, &root, |_, _, _, _, _| {
        fs::rename(&root, &saved).unwrap();
        fs::create_dir(&root).unwrap();
    });
    assert!(changed.is_err());
    fs::remove_dir(&root).unwrap();
    fs::rename(&saved, &root).unwrap();
    let appeared = observe(&queue, &root, |_, _, _, _, _| {
        fs::write(root.join("preserve"), b"unexpected").unwrap();
    });
    assert!(appeared.is_err());
    assert!(inspect_local(&queue, &root).unwrap().slots_have_entries);
    assert_eq!(fs::read(root.join("preserve")).unwrap(), b"unexpected");
}
