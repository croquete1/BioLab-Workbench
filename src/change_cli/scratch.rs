//! Percurso administrativo. A CLI nunca cria um observador, não inicia
//! tarefas nem converte uma declaração do operador em prova de saída.
use super::{failure, invalid, read_bounded, CliError, AFTER_WRITE, SCHEMA_VERSION, USAGE};
use crate::recovery_cli::scratch as reports;
use biolab_core::queue::{
    parse_job_version,
    scratch::{
        check_recovery_decision, RecoveryAction, RecoveryItem, RecoveryPlan, RecoveryStage,
        ScratchError, MAX_PUBLICATION_BYTES, MAX_SLOTS,
    },
    QueueError,
};
use biolab_core::recovery::AttemptId;
use biolab_core::recovery_view::terminal::confirm_scratch;
use std::ffi::OsString;
use std::io::{BufRead, Read, Write};
use std::path::PathBuf;

#[cfg(test)]
mod tests;

enum Decision {
    Settle,
    Interrupt,
    Abandon(Vec<AttemptId>),
    CancelWaiting(Vec<AttemptId>),
    Resolve(Vec<RecoveryItem>),
}

fn resolve(args: impl Iterator<Item = OsString>) -> Option<Decision> {
    let mut items: Vec<RecoveryItem> = Vec::new();
    for arg in args {
        if items.len() == MAX_SLOTS {
            return None;
        }
        let (action, version) = arg.to_str()?.split_once('/')?;
        let id = parse_job_version(version)?;
        if items.iter().any(|item| item.id().job_id == id.job_id) {
            return None;
        }
        items.push(match action {
            "hold" if id.attempt > 0 => RecoveryItem::Hold(id),
            "abandon" if id.attempt > 0 => RecoveryItem::Abandon(id),
            "cancel-waiting" => RecoveryItem::CancelWaiting(id),
            _ => return None,
        });
    }
    (!items.is_empty()).then_some(Decision::Resolve(items))
}

struct Request {
    path: PathBuf,
    root: PathBuf,
    decision: Decision,
    previous: Option<PathBuf>,
}

impl Request {
    fn parse(mut args: impl Iterator<Item = OsString>) -> Option<Self> {
        if args.next()? != SCHEMA_VERSION {
            return None;
        }
        let path = PathBuf::from(args.next().filter(|s| !s.is_empty())?);
        let root = PathBuf::from(args.next().filter(|s| !s.is_empty())?);
        let action = args.next()?;
        let mut previous = None;
        let decision = match action.to_str()? {
            "settle" if args.next().is_none() => Decision::Settle,
            "interrupt" if args.next().is_none() => Decision::Interrupt,
            "resolve" => resolve(args)?,
            "resolve-after" => {
                previous = Some(PathBuf::from(args.next().filter(|s| !s.is_empty())?));
                resolve(args)?
            }
            "abandon" | "cancel-waiting" => {
                let mut ids = Vec::new();
                for arg in args {
                    if ids.len() == MAX_SLOTS {
                        return None;
                    }
                    let id = parse_job_version(arg.to_str()?)?;
                    if (action == "abandon" && id.attempt == 0) || ids.contains(&id) {
                        return None;
                    }
                    ids.push(id);
                }
                if ids.is_empty() {
                    return None;
                }
                if action == "abandon" {
                    Decision::Abandon(ids)
                } else {
                    Decision::CancelWaiting(ids)
                }
            }
            _ => return None,
        };
        Some(Self {
            path,
            root,
            decision,
            previous,
        })
    }

    fn action(&self) -> RecoveryAction<'_> {
        match &self.decision {
            Decision::Settle => RecoveryAction::Settle,
            Decision::Interrupt => RecoveryAction::Interrupt,
            Decision::Abandon(ids) => RecoveryAction::Abandon(ids),
            Decision::CancelWaiting(ids) => RecoveryAction::CancelWaiting(ids),
            Decision::Resolve(items) => RecoveryAction::Resolve(items),
        }
    }

    fn prepare(&self) -> Result<RecoveryPlan, ScratchError> {
        match (&self.previous, self.action()) {
            (Some(source), RecoveryAction::Resolve(items)) => {
                RecoveryPlan::prepare_remaining_from_file(&self.path, &self.root, source, items)
            }
            (None, action) => RecoveryPlan::prepare(&self.path, &self.root, action),
            _ => Err(ScratchError::Selection),
        }
    }
}

pub(crate) fn preview(args: impl Iterator<Item = OsString>) -> Result<String, CliError> {
    let request = Request::parse(args).ok_or_else(|| invalid(USAGE))?;
    let plan = request
        .prepare()
        .map_err(|error| invalid(error.to_string()))?;
    reports::plan(&plan)
}

pub(crate) fn check(
    args: impl Iterator<Item = OsString>,
    input: &mut impl Read,
) -> Result<String, CliError> {
    let request = Request::parse(args).ok_or_else(|| invalid(USAGE))?;
    if request.previous.is_some() {
        return Err(invalid(USAGE));
    }
    let previous = read_bounded(input, MAX_PUBLICATION_BYTES)?;
    let compared =
        check_recovery_decision(&request.path, &request.root, &previous, request.action())
            .map_err(|error| invalid(error.to_string()))?
            .ok_or_else(|| {
                CliError::Divergent("a decisão diverge ou a publicação está por confirmar".into())
            })?;
    reports::comparison(compared)
}

pub(crate) fn record(
    args: impl Iterator<Item = OsString>,
    terminal: bool,
    input: &mut impl BufRead,
    output: &mut impl Write,
    errors: &mut impl Write,
) -> u8 {
    let Some(request) = Request::parse(args) else {
        return failure(errors, 2, USAGE);
    };
    if !terminal {
        return failure(
            errors,
            2,
            "a decisão exige entrada e saída num terminal interativo",
        );
    }
    let plan = match request.prepare() {
        Ok(plan) => plan,
        Err(error) => {
            let code = match error {
                ScratchError::Queue(QueueError::Locked | QueueError::DocumentChanged) => 3,
                ScratchError::Queue(QueueError::Io(_)) => 1,
                _ => 2,
            };
            return failure(errors, code, &error.to_string());
        }
    };
    match confirm_scratch(&plan, input, output) {
        Ok(true) => {}
        Ok(false) => return failure(errors, 4, "decisão abandonada sem gravar"),
        Err(_) => return failure(errors, 1, "falha no terminal antes de gravar"),
    }
    let batch = plan.is_batch();
    let saved = match plan.record() {
        Ok(receipt) => receipt,
        Err(error) => {
            let code = match (&error.stage, &error.cause) {
                (RecoveryStage::Preparation, _) => 2,
                (
                    RecoveryStage::Reopening,
                    ScratchError::Queue(QueueError::Locked | QueueError::DocumentChanged),
                ) => 3,
                _ => AFTER_WRITE,
            };
            if batch && code == AFTER_WRITE {
                let progress = error.confirmed;
                let message = format!(
                    "{} Alterações confirmadas nesta chamada. Interrupções {} · Desistências {} · Cancelamentos em espera {}. Confira a fila antes de repetir.",
                    error, error.newly_interrupted, progress.abandoned, progress.cancelled_waiting
                );
                return failure(errors, code, &message);
            }
            return failure(errors, code, &error.to_string());
        }
    };
    let after = saved.after;
    if writeln!(
        output,
        "Fila conferida. Tarefas alteradas {} · Novas interrupções {} · Em espera {} · Interrompidas {} · Canceladas {} · Tentativas {}",
        saved.changed, saved.newly_interrupted, after.queued, after.interrupted, after.cancelled, after.total_attempts,
    ).and_then(|_| output.flush()).is_err() {
        return failure(errors, AFTER_WRITE, "decisão gravada. Confira a fila antes de repetir");
    }
    0
}
