//! Extensão opcional de uma revisão interativa. A gravação da fila e a
//! publicação do histórico são duas operações distintas, sempre nesta ordem.
use super::{
    capture::Prepared,
    files::{Destination, Input, StagedFile},
    Capture, FileId, HistoryError, RecoveryHistory,
};
use crate::queue::{Queue, TrackedSnapshot};
use std::path::Path;

enum Baseline {
    Initial(String),
    Existing(Input),
}

pub(in crate::queue) struct HistoryPlan {
    baseline: Baseline,
    decision: String,
    destination: Destination,
    root: FileId,
}

pub(in crate::queue) struct PendingArchive<'a> {
    plan: &'a HistoryPlan,
    prepared: Prepared<'a>,
    target: StagedFile<'a>,
}

impl HistoryPlan {
    pub(in crate::queue) fn new(
        snapshot: &TrackedSnapshot,
        ids: [FileId; 3],
        decision: String,
        previous: Option<&Path>,
        destination: &Path,
    ) -> Result<Self, HistoryError> {
        let root = snapshot.tracking.root;
        let destination = Destination::new(destination, root, ".tsv")?;
        let baseline = if let Some(path) = previous {
            let input = Input::load(path)?;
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

    pub(in crate::queue) fn stage(&self) -> Result<PendingArchive<'_>, HistoryError> {
        self.check_input()?;
        let prepared = self.prepare()?;
        let target = self.destination.stage()?;
        Ok(PendingArchive {
            plan: self,
            prepared,
            target,
        })
    }
}

impl PendingArchive<'_> {
    pub(in crate::queue) fn publish(self, queue: &Queue, root: &Path) -> Result<(), HistoryError> {
        self.plan.check_input()?;
        let bytes = self.prepared.capture(queue, root)?;
        self.target.publish(bytes.as_bytes())?;
        queue
            .check_document()
            .map_err(|_| HistoryError::PublishedUnconfirmed)
    }
}
