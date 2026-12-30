//! Caminhos indicados pelo operador. As opções só são aceites pelos
//! comandos que leem ou guardam históricos de recuperação.
use std::ffi::OsString;
use std::iter::Peekable;
use std::path::PathBuf;

#[derive(Default)]
pub(super) struct HistoryOptions {
    pub(super) input: Option<PathBuf>,
    pub(super) output: Option<PathBuf>,
}

impl HistoryOptions {
    pub(super) fn path(path: OsString) -> Option<PathBuf> {
        (!path.is_empty() && !path.as_encoded_bytes().starts_with(b"--")).then(|| path.into())
    }

    pub(super) fn parse(args: &mut Peekable<impl Iterator<Item = OsString>>) -> Option<Self> {
        let mut files = Self::default();
        loop {
            let field = match args.peek().and_then(|v| v.to_str()) {
                Some("--input") => &mut files.input,
                Some("--output") => &mut files.output,
                _ => return Some(files),
            };
            args.next()?;
            if field.is_some() {
                return None;
            }
            *field = Some(Self::path(args.next()?)?);
        }
    }
}
