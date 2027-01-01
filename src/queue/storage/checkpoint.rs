//! Testemunha de uma publicação da fila transitória. Só comprova a
//! correspondência com o documento visível. Nunca fornece uma fila a repor.
use super::{
    create_exclusive, read_bounded_file, read_opened, replace_file,
    snapshot::{Document, Publication, MAX_DOCUMENT_BYTES},
    sync_parent, verify_bytes, FileId, InitialDocument, QueueError,
};
use crate::queue::{parse_number, LOCK_MARKER};
use std::fmt::Write as _;
use std::fs;
use std::io;
use std::path::{Path, PathBuf};

mod change;
pub use change::{AttemptChange, PublicationChange};
#[cfg(test)]
mod tests;
#[cfg(test)]
pub(super) use tests::creation::{boundary, Creation};

const HEADER: &str = "biolab-scratch-checkpoint\t1\n";
// Dois documentos mais três cabeçalhos, todos de tamanho limitado.
pub(super) const MAX_BYTES: usize = 2 * MAX_DOCUMENT_BYTES + 256;
const MAX_LINE: usize = 64;

#[derive(Clone, Copy, PartialEq, Eq)]
pub(super) struct Image<'a> {
    pub(super) file: FileId,
    pub(super) data: &'a [u8],
}

impl<'a> Image<'a> {
    fn append(self, text: &mut String) -> Result<(), QueueError> {
        writeln!(
            text,
            "{}\t{}\t{}",
            self.file.0,
            self.file.1,
            self.data.len()
        )
        .map_err(|_| QueueError::DocumentChanged)?;
        text.push_str(std::str::from_utf8(self.data).map_err(|_| QueueError::DocumentChanged)?);
        Ok(())
    }

    fn take(input: &mut &'a [u8]) -> Option<Image<'a>> {
        let boundary = input.iter().take(MAX_LINE).position(|&b| b == b'\n')?;
        let mut fields = std::str::from_utf8(&input[..boundary]).ok()?.split('\t');
        let file = (
            parse_number(fields.next()?, u64::MAX)?,
            parse_number(fields.next()?, u64::MAX)?,
        );
        let size = parse_number(fields.next()?, MAX_DOCUMENT_BYTES as u64)? as usize;
        if fields.next().is_some() || size == 0 {
            return None;
        }
        let (data, tail) = input.get(boundary + 1..)?.split_at_checked(size)?;
        *input = tail;
        Some(Self { file, data })
    }
}

fn encode(first: Image<'_>, second: Option<Image<'_>>) -> Result<String, QueueError> {
    let mut text = String::from(HEADER);
    first.append(&mut text)?;
    if let Some(after) = second {
        after.append(&mut text)?;
    }
    if text.len() > MAX_BYTES {
        return Err(QueueError::FileTooLarge);
    }
    Ok(text)
}

fn images(contents: &[u8]) -> Result<(Image<'_>, Option<Image<'_>>), QueueError> {
    if contents.len() > MAX_BYTES {
        return Err(QueueError::FileTooLarge);
    }
    let mut input = contents
        .strip_prefix(HEADER.as_bytes())
        .ok_or(QueueError::DocumentChanged)?;
    let first = Image::take(&mut input).ok_or(QueueError::DocumentChanged)?;
    let second = if input.is_empty() {
        None
    } else {
        Some(Image::take(&mut input).ok_or(QueueError::DocumentChanged)?)
    };
    if !input.is_empty() || encode(first, second)?.as_bytes() != contents {
        return Err(QueueError::DocumentChanged);
    }
    Ok((first, second))
}

pub(super) struct Located {
    pub(super) position: Publication,
    pub(super) file: FileId,
    pub(super) change: Option<PublicationChange>,
}

pub(super) fn locate(
    visible: &[u8],
    record: &[u8],
    record_id: Option<FileId>,
) -> Result<Option<Located>, QueueError> {
    let (old, new) = images(record)?;
    if record_id.is_some_and(|id| old.file == id || new.is_some_and(|next| next.file == id)) {
        return Err(QueueError::DocumentChanged);
    }
    let before = Document::parse(old.data)?;
    if before.version != 2 || !before.allows_image(old.file) {
        return Err(QueueError::BindingMismatch);
    }
    let Some(next) = new else {
        return Ok((old.data == visible).then_some(Located {
            position: Publication::Settled,
            file: old.file,
            change: None,
        }));
    };
    let after = Document::parse(next.data)?;
    if old.file == next.file || !before.allows_image(next.file) || before.header != after.header {
        return Err(QueueError::DocumentChanged);
    }
    let change = change::describe(&before.jobs, &after.jobs).ok_or(QueueError::DocumentChanged)?;
    let (position, file) = if old.data == visible {
        (Publication::Before, old.file)
    } else if next.data == visible {
        (Publication::After, next.file)
    } else {
        return Ok(None);
    };
    Ok(Some(Located {
        position,
        file,
        change: Some(change),
    }))
}

pub(super) fn path(queue: &Path) -> PathBuf {
    let mut name = queue.as_os_str().to_os_string();
    name.push(".checkpoint.lock");
    PathBuf::from(name)
}

pub(super) fn require_absent(queue: &Path) -> Result<(), QueueError> {
    match fs::symlink_metadata(path(queue)) {
        Err(error) if error.kind() == io::ErrorKind::NotFound => Ok(()),
        Err(error) => Err(error.into()),
        Ok(_) => Err(QueueError::DocumentChanged),
    }
}

// Uma fila anterior chamada "x.checkpoint" também usa "x.checkpoint.lock".
// Só reconhecer esse caso pelo marcador v2 exato, nunca pelo nome ou tamanho.
pub(super) fn require_non_scratch(queue: &Path) -> Result<(), QueueError> {
    let record = path(queue);
    match fs::symlink_metadata(&record) {
        Err(error) if error.kind() == io::ErrorKind::NotFound => Ok(()),
        Err(error) => Err(error.into()),
        Ok(metadata) if metadata.len() == LOCK_MARKER.len() as u64 => {
            match read_bounded_file(&record, LOCK_MARKER.len()) {
                Ok((_, bytes)) if bytes == LOCK_MARKER => Ok(()),
                _ => Err(QueueError::DocumentChanged),
            }
        }
        Ok(_) => Err(QueueError::DocumentChanged),
    }
}

pub(super) struct Checkpoint {
    // Exclusão transitória. Não se grava nem fornece uma origem para abrir.
    pub(super) baseline: Option<FileId>,
    file: FileId,
    original: fs::File,
    contents: Box<[u8]>,
    pub(super) pending: bool,
}

impl Checkpoint {
    pub(super) fn create(
        queue: &Path,
        current: Image<'_>,
        before_publication: impl FnOnce() -> Result<(), QueueError>,
    ) -> Result<Self, QueueError> {
        if !Document::parse(current.data)?.allows_image(current.file) {
            return Err(QueueError::BindingMismatch);
        }
        let text = encode(current, None)?;
        let destination = path(queue);
        let prepared = InitialDocument::stage(&destination, text.as_bytes())?;
        before_publication()?;
        #[cfg(test)]
        boundary(Creation::Staged);
        let (file, original) = prepared.publish()?;
        #[cfg(test)]
        boundary(Creation::Registered);
        Ok(Self {
            baseline: None,
            file,
            original,
            contents: text.into_bytes().into_boxed_slice(),
            pending: false,
        })
    }

    pub(super) fn open(queue: &Path, current: Image<'_>) -> Result<Self, QueueError> {
        Self::inspect(queue, current).map(|(record, _)| record)
    }

    pub(super) fn inspect(queue: &Path, current: Image<'_>) -> Result<(Self, Located), QueueError> {
        let (file, original, contents) = read_opened(&path(queue), MAX_BYTES)?;
        let located =
            locate(current.data, &contents, Some(file))?.ok_or(QueueError::DocumentChanged)?;
        if located.file != current.file {
            return Err(QueueError::DocumentChanged);
        }
        Ok((
            Self {
                baseline: None,
                file,
                original,
                contents: contents.into_boxed_slice(),
                pending: located.position != Publication::Settled,
            },
            located,
        ))
    }

    pub(super) fn same_publication(&self, other: &Self) -> bool {
        self.file == other.file && self.contents == other.contents
    }

    pub(super) fn contents(&self) -> &[u8] {
        &self.contents
    }

    pub(super) fn verify(&self, queue: &Path) -> Result<(), QueueError> {
        verify_bytes(&path(queue), self.file, &self.contents, MAX_BYTES)
    }

    fn save(&mut self, queue: &Path, text: String) -> Result<(), QueueError> {
        let record = path(queue);
        (self.file, self.original) = replace_file(
            &record,
            &text,
            Some(self.contents.len()),
            create_exclusive,
            |_| self.verify(queue),
        )?;
        self.contents = text.into_bytes().into_boxed_slice();
        sync_parent(&record).map_err(QueueError::DurabilityUncertain)?;
        self.verify(queue)
    }

    pub(super) fn prepare(
        &mut self,
        queue: &Path,
        before: Image<'_>,
        after: Image<'_>,
    ) -> Result<(), QueueError> {
        if self.pending
            || before.file == after.file
            || before.file.0 != after.file.0
            || encode(before, None)?.as_bytes() != self.contents.as_ref()
        {
            return Err(QueueError::DocumentChanged);
        }
        self.pending = true;
        self.save(queue, encode(before, Some(after))?)?;
        #[cfg(test)]
        tests::prepared()?;
        Ok(())
    }

    pub(super) fn settle(&mut self, queue: &Path, visible: Image<'_>) -> Result<(), QueueError> {
        if self.pending {
            #[cfg(test)]
            tests::settling();
            self.save(queue, encode(visible, None)?)?;
            self.pending = false;
        }
        Ok(())
    }
}
