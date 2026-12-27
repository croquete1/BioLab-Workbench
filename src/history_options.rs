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
    pub(super) fn parse(args: &mut Peekable<impl Iterator<Item = OsString>>) -> Option<Self> {
        let mut files = Self::default();
        loop {
            let field = match args.peek().and_then(|v| v.to_str()) {
                Some("--input") => &mut files.input,
                Some("--output") => &mut files.output,
                _ => return Some(files),
            };
            args.next()?;
            let path = args.next()?;
            if field.is_some() || path.is_empty() || path.as_encoded_bytes().starts_with(b"--") {
                return None;
            }
            *field = Some(PathBuf::from(path));
        }
    }
}
