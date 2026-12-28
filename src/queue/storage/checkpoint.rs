//! Testemunha de uma publicação da fila transitória. Só comprova a
//! correspondência com o documento visível. Nunca fornece uma fila a repor.
use super::{
    create_document, create_exclusive, read_bounded_file, read_opened, replace_file,
    snapshot::{Document, Publication, MAX_DOCUMENT_BYTES},
    sync_parent, verify_bytes, FileId, QueueError,
};
use crate::queue::{parse_number, Job, State, LOCK_MARKER};
use std::fmt::Write as _;
use std::fs;
use std::io;
use std::path::{Path, PathBuf};

#[cfg(test)]
mod tests;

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

pub(super) fn images(contents: &[u8]) -> Result<(Image<'_>, Option<Image<'_>>), QueueError> {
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
    let before = Document::parse(first.data)?;
    if before.version != 2 || !before.allows_image(first.file) {
        return Err(QueueError::BindingMismatch);
    }
    if let Some(next) = second {
        let after = Document::parse(next.data)?;
        if first.file == next.file
            || !before.allows_image(next.file)
            || before.header != after.header
            || !valid_change(&before.jobs, &after.jobs)
        {
            return Err(QueueError::DocumentChanged);
        }
    }
    Ok((first, second))
}

pub(super) fn locate(
    visible: &[u8],
    record: &[u8],
    record_id: Option<FileId>,
) -> Result<Option<(Publication, FileId)>, QueueError> {
    let (old, new) = images(record)?;
    if record_id.is_some_and(|id| old.file == id || new.is_some_and(|next| next.file == id)) {
        return Err(QueueError::DocumentChanged);
    }
    if old.data == visible {
        let position = if new.is_some() {
            Publication::Before
        } else {
            Publication::Settled
        };
        return Ok(Some((position, old.file)));
    }
    Ok(new
        .filter(|next| next.data == visible)
        .map(|next| (Publication::After, next.file)))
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
    file: FileId,
    original: fs::File,
    contents: Box<[u8]>,
    pub(super) pending: bool,
}

impl Checkpoint {
    pub(super) fn create(queue: &Path, current: Image<'_>) -> Result<Self, QueueError> {
        if !Document::parse(current.data)?.allows_image(current.file) {
            return Err(QueueError::BindingMismatch);
        }
        let text = encode(current, None)?;
        let (file, original) = create_document(&path(queue), text.as_bytes())?;
        Ok(Self {
            file,
            original,
            contents: text.into_bytes().into_boxed_slice(),
            pending: false,
        })
    }

    pub(super) fn open(queue: &Path, current: Image<'_>) -> Result<Self, QueueError> {
        Self::inspect(queue, current).map(|(record, _)| record)
    }

    pub(super) fn inspect(
        queue: &Path,
        current: Image<'_>,
    ) -> Result<(Self, Publication), QueueError> {
        let (file, original, contents) = read_opened(&path(queue), MAX_BYTES)?;
        let (position, observed) =
            locate(current.data, &contents, Some(file))?.ok_or(QueueError::DocumentChanged)?;
        if observed != current.file {
            return Err(QueueError::DocumentChanged);
        }
        Ok((
            Self {
                file,
                original,
                contents: contents.into_boxed_slice(),
                pending: position != Publication::Settled,
            },
            position,
        ))
    }

    pub(super) fn verify(&self, queue: &Path) -> Result<(), QueueError> {
        verify_bytes(&path(queue), self.file, &self.contents, MAX_BYTES)
    }

    fn save(&mut self, queue: &Path, text: String) -> Result<(), QueueError> {
        let record = path(queue);
        (self.file, self.original) =
            replace_file(&record, &text, create_exclusive, |_| self.verify(queue))?;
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

// Uma intenção só pode corresponder a uma publicação da API. A alternativa
// não visível nunca é aplicada, nem sequer para reparar o documento.
fn valid_change(before: &[Job], after: &[Job]) -> bool {
    if after.len() > before.len() {
        return after.starts_with(before)
            && after[before.len()..]
                .iter()
                .all(|item| item.state == State::Queued && item.attempts == 0);
    }
    if before.len() != after.len() {
        return false;
    }
    let mut kind = None;
    let mut changed = 0;
    let mut waiting_skipped = false;
    for (old, new) in before.iter().zip(after) {
        if old == new {
            waiting_skipped |= old.state == State::Queued;
            continue;
        }
        let step = (old.state, new.state);
        if kind.is_some_and(|first| first != step)
            || old.id != new.id
            || old.key != new.key
            || old.adapter_id != new.adapter_id
            || old.validate_transition(new.state).is_err()
            || new.attempts != old.attempts + u32::from(new.state == State::Running)
            || (new.state == State::Running && waiting_skipped)
        {
            return false;
        }
        kind = Some(step);
        changed += 1;
    }
    if let Some((State::Running, end)) = kind {
        return changed == 1
            || (end == State::Interrupted && after.iter().all(|job| job.state != State::Running));
    }
    changed > 0 && changed <= crate::queue::scratch::MAX_SLOTS
}
