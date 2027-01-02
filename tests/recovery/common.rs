use biolab_core::queue::ProcessCleanup;
use biolab_core::workspace::{OutputPlan, Quota};
pub(super) const EMPTY: ProcessCleanup = ProcessCleanup::ConfirmedEmpty;
pub(super) const QUOTA: Quota = Quota {
    max_files: 1,
    max_total_bytes: 3,
    max_entries: 4,
};

pub(super) fn plan() -> OutputPlan {
    OutputPlan::new(&["out/item"], QUOTA).unwrap()
}
