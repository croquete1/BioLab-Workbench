//! Formato v1, delimitado por LF e limitado antes de recolher seleções.
//! A contagem inicial torna detetável a perda de um sufixo de passos inteiros.
use super::{FileId, HistoryError, RecoveryHistory};
use crate::queue::{parse_number, TrackedSnapshot, MAX_ATTEMPTS, MAX_JOBS, MAX_JOB_ID};
use crate::recovery::ReconcileAction as Action;
use std::collections::BTreeMap;

pub const MAX_HISTORY_BYTES: usize = 32 * 1024 * 1024;
pub const MAX_HISTORY_STEPS: usize = 32;
pub(super) const PREFIX: &str = "biolab-recovery-history\t1\t";
pub(super) const BOUNDARY: &str = "===\t";
pub(super) const STORAGE: &str = "storage\t";

fn snapshot(raw: &str, step: usize) -> Result<(TrackedSnapshot, [FileId; 3]), HistoryError> {
    let invalid = HistoryError::InvalidSnapshot(step);
    let (line, document) = raw
        .strip_prefix(STORAGE)
        .and_then(|s| s.split_once('\n'))
        .ok_or(invalid)?;
    let mut fields = line.split('\t');
    let mut read = || {
        fields
            .next()
            .and_then(|n| parse_number(n, u64::MAX))
            .ok_or(invalid)
    };
    let mut file_id = || -> Result<FileId, HistoryError> { Ok((read()?, read()?)) };
    let [parent, lock, file] = [file_id()?, file_id()?, file_id()?];
    if fields.next().is_some()
        || parent.0 != lock.0
        || parent.0 != file.0
        || parent == lock
        || parent == file
        || file == lock
    {
        return Err(invalid);
    }
    let parsed = TrackedSnapshot::parse(document.as_bytes()).map_err(|_| invalid)?;
    parsed
        .tracking
        .require_separate_storage(&[parent, lock, file])
        .map_err(|_| invalid)?;
    Ok((parsed, [parent, lock, file]))
}

/// Mesmo par decimal canónico para o terminal, a comparação de dois TSV e o histórico.
pub fn parse_attempt(text: &str) -> Option<(u64, u32)> {
    let (id, number) = text.split_once('/')?;
    let id = parse_number(id, MAX_JOB_ID)?;
    let number = parse_number(number, u64::from(MAX_ATTEMPTS))?;
    (id != 0 && number != 0).then_some((id, number as u32))
}

pub(super) enum Decision {
    Interrupt,
    Cancel(Vec<(u64, u32)>),
    Reconcile(BTreeMap<u64, (u32, Action)>),
}

impl Decision {
    pub(super) fn parse(text: &str, step: usize) -> Result<Self, HistoryError> {
        let invalid = HistoryError::InvalidDecision(step);
        let mut fields = text.split('\t');
        match fields.next() {
            Some("interrupt") if fields.next().is_none() => Ok(Self::Interrupt),
            Some("cancel") => {
                let mut selected = Vec::new();
                for raw in fields {
                    if selected.len() >= MAX_JOBS {
                        return Err(invalid);
                    }
                    selected.push(parse_attempt(raw).ok_or(invalid)?);
                }
                if selected.is_empty() {
                    return Err(invalid);
                }
                Ok(Self::Cancel(selected))
            }
            Some("reconcile") => {
                let mut selected = BTreeMap::new();
                for raw in fields {
                    if selected.len() >= MAX_JOBS {
                        return Err(invalid);
                    }
                    let (kind, item) = raw.split_once('/').ok_or(invalid)?;
                    let action = match kind {
                        "retry" => Action::Retry,
                        "finish" => Action::Finish,
                        _ => return Err(invalid),
                    };
                    let (id, attempt) = parse_attempt(item).ok_or(invalid)?;
                    if selected.insert(id, (attempt, action)).is_some() {
                        return Err(invalid);
                    }
                }
                if selected.is_empty() {
                    return Err(invalid);
                }
                Ok(Self::Reconcile(selected))
            }
            _ => Err(invalid),
        }
    }
}

impl RecoveryHistory {
    /// O passo zero é apenas a fotografia inicial. Cada passo posterior
    /// exige uma mudança efetiva e uma fotografia completa logo a seguir.
    pub fn parse(bytes: &[u8]) -> Result<Self, HistoryError> {
        Self::decode(bytes).map(|(history, _)| history)
    }

    pub(super) fn decode(bytes: &[u8]) -> Result<(Self, &str), HistoryError> {
        if bytes.len() > MAX_HISTORY_BYTES {
            return Err(HistoryError::TooLarge);
        }
        let (count, body) = std::str::from_utf8(bytes)
            .ok()
            .and_then(|text| text.strip_prefix(PREFIX))
            .and_then(|text| text.split_once('\n'))
            .ok_or(HistoryError::Format)?;
        let count =
            parse_number(count, MAX_HISTORY_STEPS as u64).ok_or(HistoryError::Format)? as usize;
        if body.matches(BOUNDARY).take(count + 1).count() != count {
            return Err(HistoryError::Format);
        }
        let mut documents = body.split(BOUNDARY);
        let first = documents.next().ok_or(HistoryError::Format)?;
        let (initial, ids) = snapshot(first, 0)?;
        let mut history = Self::initial(initial, ids);
        for (index, record) in documents.enumerate() {
            let step = index + 1;
            let (line, raw) = record.split_once('\n').ok_or(HistoryError::Format)?;
            let decision = Decision::parse(line, step)?;
            let (observed, ids) = snapshot(raw, step)?;
            history.apply(decision)?;
            history.verify(&observed, ids)?;
        }
        Ok((history, body))
    }
}
