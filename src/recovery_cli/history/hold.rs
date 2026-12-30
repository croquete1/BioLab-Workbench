//! Conferência estrita de uma referência guardada pelo operador. O único
//! resultado é um resumo dos vínculos. Nunca expõe nomes ou chaves.
use super::{diagnostic, invalid, location, selection, CliError, CliReply, HistoryOptions, USAGE};
use biolab_core::queue::history::{check_recovery_hold, parse_attempt};
use std::ffi::OsString;
use std::path::PathBuf;

pub(in crate::recovery_cli) struct Request {
    reference: PathBuf,
    path: PathBuf,
    root: PathBuf,
    cancellations: Vec<(u64, u32)>,
}

impl Request {
    pub(super) fn parse(args: &mut impl Iterator<Item = OsString>) -> Result<Self, CliError> {
        if args.next().is_none_or(|value| value != "--since") {
            return Err(invalid(USAGE));
        }
        let reference = location(args.next())?;
        let path = location(args.next())?;
        let root = location(args.next())?;
        let line = selection(args)?;
        let mut fields = line.split('\t');
        let cancellations = match fields.next() {
            Some("interrupt") => Vec::new(),
            Some("cancel") => fields
                .map(|pair| parse_attempt(pair).ok_or_else(|| invalid(USAGE)))
                .collect::<Result<_, _>>()?,
            _ => return Err(invalid(USAGE)),
        };
        Ok(Self {
            reference,
            path,
            root,
            cancellations,
        })
    }

    pub(super) fn response(self, files: HistoryOptions) -> Result<CliReply, CliError> {
        let (Some(evidence), None) = (files.input, files.output) else {
            return Err(invalid(USAGE));
        };
        let report = check_recovery_hold(
            &self.reference,
            &evidence,
            &self.path,
            &self.root,
            &self.cancellations,
        )
        .map_err(diagnostic)?;
        Ok(CliReply::Content(format!(
            concat!(
                r#"{{"schema_version":1,"scope":"tracked_recovery_hold","outcome":"associations_retained","#,
                r#""previous_steps":{},"new_steps":{},"newly_interrupted":{},"newly_cancelled":{},"#,
                r#""interrupted":{},"pending_terminal":{},"retained_bindings":{},"#,
                r#""contents_verified":false,"ownership_verified":false,"processes_confirmed_empty":false,"#,
                r#""recovery_authorized":false,"cleanup_authorized":false,"execution_authorized":false}}"#,
            ),
            report.previous_steps,
            report.new_steps,
            report.newly_interrupted,
            report.newly_cancelled,
            report.interrupted,
            report.pending_terminal,
            report.retained_bindings
        )))
    }
}
