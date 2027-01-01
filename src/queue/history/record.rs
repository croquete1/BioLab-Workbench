//! Extensão opcional de uma revisão interativa. A gravação da fila e a
//! publicação do histórico são duas operações distintas, sempre nesta ordem.
use super::{
    capture::Prepared,
    files::{Destination, Input, StagedFile},
    Capture, FileId, HistoryError, RecoveryHistory,
};
use crate::queue::{storage::Origin, Queue, QueueError, RecoveryError, TrackedSnapshot};
use std::path::{Path, PathBuf};
use std::sync::Arc;

enum Baseline {
    Initial(String),
    Existing(Input),
}

pub(crate) struct HistoryPlan {
    queue_path: PathBuf,
    baseline: Baseline,
    decision: String,
    destination: Destination,
    root: FileId,
}

pub(crate) struct PendingArchive<'a> {
    plan: &'a HistoryPlan,
    prepared: Prepared<'a>,
    target: StagedFile<'a>,
}

/// O observador conserva uma fotografia, sem reter o bloqueio da fila.
pub(crate) struct ReviewedQueue {
    queue_path: PathBuf,
    opening: Arc<()>,
    origin: Origin,
    snapshot: TrackedSnapshot,
}

impl ReviewedQueue {
    pub(crate) fn capture(queue: &Queue) -> Result<Self, QueueError> {
        queue.check_document()?;
        Ok(Self {
            queue_path: queue.storage_path().to_owned(),
            opening: Arc::clone(queue.opening()),
            origin: queue.storage_origin()?,
            snapshot: TrackedSnapshot::from_open_queue(queue)?,
        })
    }

    pub(crate) fn verify(&self, queue: &Queue) -> Result<(), RecoveryError> {
        if !Arc::ptr_eq(&self.opening, queue.opening()) {
            return Err(RecoveryError::DifferentOpening);
        }
        queue.check_document()?;
        if queue.storage_origin()? != self.origin
            || queue.tracking() != Some(&self.snapshot.tracking)
            || queue.jobs() != self.snapshot.jobs()
        {
            return Err(QueueError::DocumentChanged.into());
        }
        Ok(())
    }

    pub(crate) fn history(
        &self,
        decision: String,
        previous: Option<&Path>,
        destination: &Path,
    ) -> Result<HistoryPlan, HistoryError> {
        HistoryPlan::new(
            &self.snapshot,
            &self.queue_path,
            self.origin.observed_ids(),
            decision,
            previous,
            destination,
        )
    }
}

impl HistoryPlan {
    pub(in crate::queue) fn new(
        snapshot: &TrackedSnapshot,
        queue_path: &Path,
        ids: [FileId; 3],
        decision: String,
        previous: Option<&Path>,
        destination: &Path,
    ) -> Result<Self, HistoryError> {
        let root = snapshot.tracking.root;
        let destination = Destination::new(destination, root, ".tsv")?;
        let baseline = if let Some(path) = previous {
            let input = Input::outside(path, root)?;
            input.verify(root)?;
            let previous = RecoveryHistory::parse(&input.bytes)?;
            if previous.observed_ids != ids
                || previous.snapshot.tracking != snapshot.tracking
                || previous.snapshot.jobs != snapshot.jobs
            {
                return Err(HistoryError::CurrentChanged);
            }
            Baseline::Existing(input)
        } else {
            Baseline::Initial(Capture::Begin.prepare()?.encode(snapshot, ids, 0)?)
        };
        let plan = Self {
            queue_path: queue_path.to_owned(),
            baseline,
            decision,
            destination,
            root,
        };
        plan.prepare()?.check_capacity()?;
        Ok(plan)
    }

    fn prepare(&self) -> Result<Prepared<'_>, HistoryError> {
        let previous = match &self.baseline {
            Baseline::Initial(raw) => raw.as_bytes(),
            Baseline::Existing(input) => &input.bytes,
        };
        Capture::After {
            previous,
            decision: &self.decision,
        }
        .prepare()
    }

    fn check_input(&self) -> Result<(), HistoryError> {
        if let Baseline::Existing(input) = &self.baseline {
            input.verify(self.root)?;
        }
        Ok(())
    }

    pub(crate) fn stage(&self) -> Result<PendingArchive<'_>, HistoryError> {
        self.check_input()?;
        let prepared = self.prepare()?;
        let source = match &self.baseline {
            Baseline::Initial(_) => None,
            Baseline::Existing(input) => Some(input.path()),
        };
        let target = self
            .destination
            .stage_from(prepared.check_capacity()?, [source, Some(&self.queue_path)])?;
        Ok(PendingArchive {
            plan: self,
            prepared,
            target,
        })
    }
}

impl PendingArchive<'_> {
    pub(crate) fn publish(self, queue: &Queue, root: &Path) -> Result<(), HistoryError> {
        self.plan.check_input()?;
        let bytes = self.prepared.capture(queue, root)?;
        self.target.publish(bytes.as_bytes())?;
        queue
            .check_document()
            .map_err(|_| HistoryError::PublishedUnconfirmed)
    }
}
