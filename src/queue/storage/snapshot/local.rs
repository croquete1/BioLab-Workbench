//! Observação do armazenamento v2 sem liquidar a publicação, recuperar
//! tentativas nem abrir as áreas transitórias para escrita.
use super::{
    checkpoint::Located, pair, Document, Publication, PublicationReview, ScratchSummary,
    MAX_DOCUMENT_BYTES,
};
use crate::queue::{
    compare_reopening, pending_attempts,
    scratch::{
        echo::{shared_directories, DeliveryLease, EchoContract},
        Kind, ScratchError,
    },
    storage::{
        read_opened, scratch_header, storage_parent, verify_bytes, Checkpoint, FileId, Image,
        StorageSite,
    },
    Job, LockGuard, PendingAttempt, Queue, QueueError, ReopeningSummary,
};
use crate::recovery::AttemptId;
use crate::workspace::{directory_id, ObjectReference};
use std::fs::File;
use std::path::{Path, PathBuf};
use std::sync::Arc;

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

/// Observação sob o bloqueio existente, sem tomar posse das reservas.
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub struct LocalObservation {
    pub compiled_artifact_match: Option<bool>,
    pub slots_have_entries: bool,
    pub delivery_has_entries: Option<bool>,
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
    if doc.site.delivery.is_some() {
        let pin = doc.pin.ok_or(QueueError::BindingMismatch)?;
        let directories = shared_directories(path, root)?;
        let entries = Entries {
            slots: has_entries(&root.join("slots"))?,
            delivery: Some(has_entries(&root.join("delivery"))?),
        };
        Ok((
            directories.slots,
            Kind::SharedEcho(pin.to_owned(), directories),
            entries,
        ))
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

// Conservar os ficheiros e diretórios evita a reutilização das identidades.
// O bloqueio exclusivo é libertado quando a observação termina.
struct Originals {
    path: PathBuf,
    root: PathBuf,
    outer: FileId,
    kind: Kind,
    file: FileId,
    bytes: Vec<u8>,
    record: Checkpoint,
    _queue: File,
    _marker: Arc<File>,
    _parent: ObjectReference,
    _directories: Vec<ObjectReference>,
}

fn retain<T>(
    path: &Path,
    root: &Path,
    report: impl FnOnce(&Document<'_>, Located, LocalObservation) -> T,
) -> Result<(T, Originals), QueueError> {
    let path = Queue::resolve_storage_path(path)?;
    let root = std::path::absolute(root)?;
    let outer = directory_id(&root).map_err(|_| QueueError::BindingMismatch)?;
    storage_parent(&path, outer)?;
    let lock = LockGuard::existing(&path, false)?;
    let (file, original, bytes) = read_opened(&path, MAX_DOCUMENT_BYTES)?;
    let doc = Document::parse(&bytes)?;
    if doc.version != 2 {
        return Err(QueueError::BindingMismatch);
    }
    let (slots, kind, entries) = layout(&path, &root, outer, &doc)?;
    let site = StorageSite::capture(&path, slots, &lock)?;
    let parent = site.retain_parent(&path)?;
    let directories = kind
        .retain_directories(&root, slots)
        .map_err(|_| QueueError::BindingMismatch)?;
    if doc.header != scratch_header(slots, site, &kind).as_bytes() {
        return Err(QueueError::BindingMismatch);
    }
    let (record, located) = Checkpoint::inspect(&path, Image { file, data: &bytes })?;
    let compatible = doc
        .pin
        .map(EchoContract::compiled_pin_matches)
        .transpose()?;
    let observation = LocalObservation {
        compiled_artifact_match: compatible,
        slots_have_entries: entries.slots,
        delivery_has_entries: entries.delivery,
    };
    let output = report(&doc, located, observation);
    verify_bytes(&path, file, &bytes, MAX_DOCUMENT_BYTES)?;
    record.verify(&path)?;
    site.verify(&path, slots, &lock)?;
    let confirmed = layout(&path, &root, outer, &doc)?;
    if confirmed != (slots, kind, entries) {
        return Err(QueueError::BindingMismatch);
    }
    let originals = Originals {
        path,
        root,
        outer,
        kind: confirmed.1,
        file,
        bytes,
        record,
        _queue: original,
        _marker: Arc::clone(&lock.file),
        _parent: parent,
        _directories: directories,
    };
    Ok((output, originals))
}

fn observe<T>(
    path: &Path,
    root: &Path,
    report: impl FnOnce(&Document<'_>, Located, LocalObservation) -> T,
) -> Result<T, QueueError> {
    retain(path, root, report).map(|(output, _)| output)
}

/// Revisão local de uso único. Conserva os originais, sem bloquear outros
/// donos, reservar espaço ou autorizar a execução de uma tarefa.
#[must_use = "examinar a publicação antes de decidir se deve reabrir a fila"]
pub struct ScratchReopeningReview {
    publication: PublicationReview,
    pending: Vec<PendingAttempt>,
    originals: Originals,
    delivery: Option<DeliveryLease>,
    pub(in crate::queue::storage) baseline: Option<FileId>,
}

/// Só a observação dos ficheiros locais pode dar origem a esta revisão.
/// Não se aceita uma cópia, um relatório JSON ou uma lista de IDs.
pub fn review_reopening(path: &Path, root: &Path) -> Result<ScratchReopeningReview, QueueError> {
    let ((publication, pending), originals) = retain(path, root, |doc, located, local| {
        (
            PublicationReview::new(doc, located, Some(local)),
            pending_attempts(&doc.jobs),
        )
    })?;
    Ok(ScratchReopeningReview {
        publication,
        pending,
        originals,
        delivery: None,
        baseline: None,
    })
}

impl ScratchReopeningReview {
    pub fn publication(&self) -> &PublicationReview {
        &self.publication
    }

    pub fn pending(&self) -> &[PendingAttempt] {
        &self.pending
    }

    pub(in crate::queue) fn paths(&self) -> (&Path, &Path) {
        (&self.originals.path, &self.originals.root)
    }

    pub(in crate::queue) fn outer_root(&self) -> FileId {
        self.originals.outer
    }

    /// A comparação só pode recusar uma revisão local já adquirida. Inclui
    /// as duas imagens de uma publicação pendente. Um resumo igual ou uma
    /// cópia recebida não substituem as referências originais na reabertura.
    pub fn require_publication(&self, expected: &[u8]) -> Result<(), QueueError> {
        if expected.len() > super::MAX_PUBLICATION_BYTES || self.reviewed_pair()? != expected {
            return Err(QueueError::DocumentChanged);
        }
        Ok(())
    }

    pub(in crate::queue) fn has_baseline(&self) -> bool {
        self.baseline.is_some()
    }

    /// Incluir também a imagem não visível de uma gravação pendente.
    /// Nunca reconstruir o registo a partir do resumo da fila.
    pub(in crate::queue) fn reviewed_pair(&self) -> Result<Vec<u8>, QueueError> {
        self.recheck()?;
        let queue = &self.originals.bytes;
        let checkpoint = self.originals.record.contents();
        let bytes = [queue.as_slice(), &super::BOUNDARY[1..], checkpoint].concat();
        if pair(&bytes)?.is_none() {
            return Err(QueueError::DocumentChanged);
        }
        Ok(bytes)
    }

    pub(in crate::queue) fn same_document(
        &self,
        previous: &super::super::RunningPublication,
    ) -> bool {
        self.originals.file == previous.file
    }

    pub(in crate::queue) fn original_jobs(&self) -> Result<Vec<Job>, QueueError> {
        Ok(Document::parse(&self.originals.bytes)?.jobs)
    }

    // O fluxo de mensagens pode bloquear. Não conservar o bloqueio da fila
    // enquanto se espera. Exigir o mesmo par e a mesma origem no fim.
    pub(in crate::queue) fn recheck(&self) -> Result<(), QueueError> {
        let (path, root) = self.paths();
        let fresh = review_reopening(path, root)?;
        let current = &fresh.originals;
        if self.publication != fresh.publication
            || self.originals.outer != current.outer
            || self.originals.kind != current.kind
        {
            return Err(QueueError::DocumentChanged);
        }
        self.check_pair(&current.path, current.file, &current.bytes, &current.record)
    }

    pub(in crate::queue) fn matches_origin(
        &self,
        path: &Path,
        root: FileId,
        site: StorageSite,
        kind: &Kind,
    ) -> bool {
        // O cabeçalho v2 identifica slots e delivery, mas não a pasta
        // que os contém. A testemunha tem de pertencer à mesma abertura.
        self.originals.path == path
            && &self.originals.kind == kind
            && self
                .originals
                .bytes
                .starts_with(scratch_header(root, site, kind).as_bytes())
    }

    pub(in crate::queue::storage) fn check_pair(
        &self,
        path: &Path,
        file: FileId,
        bytes: &[u8],
        record: &Checkpoint,
    ) -> Result<(), QueueError> {
        let prior = &self.originals;
        // O cabeçalho já foi comparado com a pasta e o bloqueio atuais.
        // Incluir a alternativa não visível mesmo que o resumo seja igual.
        if path != prior.path
            || file != prior.file
            || bytes != prior.bytes
            || !record.same_publication(&prior.record)
        {
            return Err(QueueError::DocumentChanged);
        }
        Ok(())
    }

    // A reabertura administrativa também serve quando há um supervisor
    // ativo. Só a retoma exige exclusão antes da primeira escrita.
    pub(in crate::queue) fn claim_delivery(&mut self) -> Result<(), ScratchError> {
        if let Kind::SharedEcho(_, directories) = &self.originals.kind {
            self.recheck()?;
            if self
                .publication
                .local
                .and_then(|local| local.delivery_has_entries)
                != Some(false)
            {
                return Err(ScratchError::UnexpectedEntry);
            }
            self.delivery = Some(directories.idle(|_| {})?);
        }
        Ok(())
    }

    pub(in crate::queue) fn delivery(&self) -> Option<&DeliveryLease> {
        self.delivery.as_ref()
    }

    pub(in crate::queue) fn check_layout(&self) -> Result<(), QueueError> {
        let local = self.publication.local.ok_or(QueueError::BindingMismatch)?;
        let root = &self.originals.root;
        if local.slots_have_entries
            || local.compiled_artifact_match == Some(false)
            || directory_id(root).map_err(|_| QueueError::BindingMismatch)? != self.originals.outer
        {
            return Err(QueueError::BindingMismatch);
        }
        if let Some(guard) = &self.delivery {
            // Em Windows a própria guarda cria scratch.active. Verificar
            // o conteúdo integral sob exclusão, incluindo esse marcador.
            guard.verify().map_err(|_| QueueError::BindingMismatch)?;
        } else if let Some(occupied) = local.delivery_has_entries {
            if has_entries(&root.join("delivery"))? != occupied {
                return Err(QueueError::BindingMismatch);
            }
        }
        Ok(())
    }
}

/// Exige o bloqueio já existente e confere as identidades locais da fila,
/// do registo e dos diretórios. Não prova a saída do processo nem a custódia.
pub fn inspect_local(path: &Path, root: &Path) -> Result<ScratchInspection, QueueError> {
    observe(path, root, |doc, located, observation| ScratchInspection {
        summary: doc.summary(located.position),
        compiled_artifact_match: observation.compiled_artifact_match,
        slots_have_entries: observation.slots_have_entries,
        delivery_has_entries: observation.delivery_has_entries,
        pending: pending_attempts(&doc.jobs),
    })
}

/// A versão zero distingue a espera inicial de uma tentativa reposta em fila.
/// A lista não inclui chaves e é observada no mesmo instante que o registo.
#[derive(Debug, PartialEq, Eq)]
pub struct WaitingInspection {
    pub publication: PublicationReview,
    pub waiting: Vec<AttemptId>,
}

pub fn inspect_waiting(path: &Path, root: &Path) -> Result<WaitingInspection, QueueError> {
    observe(path, root, |doc, located, local| WaitingInspection {
        publication: PublicationReview::new(doc, located, Some(local)),
        waiting: doc
            .jobs
            .iter()
            .filter(|job| job.state == crate::queue::State::Queued)
            .map(|job| AttemptId {
                job_id: job.id,
                attempt: job.attempts,
            })
            .collect(),
    })
}

/// Identifica a alteração pendente numa única observação local. Nunca
/// liquida o registo, escreve no documento ou conserva o bloqueio.
pub fn review_local_publication(path: &Path, root: &Path) -> Result<PublicationReview, QueueError> {
    observe(path, root, |doc, located, observation| {
        PublicationReview::new(doc, located, Some(observation))
    })
}

/// Confronta o par anterior (fila, linha `===`, registo) com a publicação
/// local estabilizada. A cópia não prova proveniência nem ordem temporal.
pub fn check_local_reopening(
    path: &Path,
    root: &Path,
    previous: &[u8],
) -> Result<Option<ReopeningSummary>, QueueError> {
    compare_settled(path, root, previous, |_, jobs, _, current, replaced| {
        let summary = compare_reopening(jobs, current)?;
        // A reabertura só substitui a fila se interromper tentativas.
        (replaced == (summary.running_to_interrupted > 0)).then_some(summary)
    })
    .map(|result| result.map(|(summary, _)| summary))
}

pub(in crate::queue) fn compare_settled<T>(
    path: &Path,
    root: &Path,
    previous: &[u8],
    compare: impl FnOnce(ScratchSummary, Vec<Job>, ScratchSummary, &[Job], bool) -> Option<T>,
) -> Result<Option<(T, ScratchReopeningReview)>, QueueError> {
    let Some((prior, original)) = pair(previous)? else {
        return Ok(None);
    };
    let (reviewed, originals) = retain(path, root, |doc, located, observation| {
        if located.position != Publication::Settled
            || observation.slots_have_entries
            || observation.compiled_artifact_match == Some(false)
            || prior.header != doc.header
            || original.file.0 != located.file.0
        {
            return None;
        }
        let result = compare(
            prior.summary(original.position),
            prior.jobs,
            doc.summary(located.position),
            &doc.jobs,
            original.file != located.file,
        )?;
        let publication = PublicationReview::new(doc, located, Some(observation));
        Some((result, publication, pending_attempts(&doc.jobs)))
    })?;
    // A comparação e a eventual continuação têm exatamente os mesmos
    // originais. A identidade anterior só exclui um candidato à escrita.
    Ok(reviewed.map(|(result, publication, pending)| {
        let review = ScratchReopeningReview {
            publication,
            pending,
            originals,
            delivery: None,
            baseline: Some(original.file),
        };
        (result, review)
    }))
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
        let changed = observe(&queue, &root, |_, _, _| {
            fs::rename(file, &saved).unwrap();
            fs::copy(&saved, file).unwrap();
        });
        assert!(changed.is_err());
        assert_eq!(fs::read(file).unwrap(), fs::read(&saved).unwrap());
        fs::remove_file(file).unwrap();
        fs::rename(&saved, file).unwrap();
    }
    let changed = observe(&queue, &root, |_, _, _| {
        fs::rename(&root, &saved).unwrap();
        fs::create_dir(&root).unwrap();
    });
    assert!(changed.is_err());
    fs::remove_dir(&root).unwrap();
    fs::rename(&saved, &root).unwrap();
    let appeared = observe(&queue, &root, |_, _, _| {
        fs::write(root.join("preserve"), b"unexpected").unwrap();
    });
    assert!(appeared.is_err());
    assert!(inspect_local(&queue, &root).unwrap().slots_have_entries);
    assert_eq!(fs::read(root.join("preserve")).unwrap(), b"unexpected");
}
