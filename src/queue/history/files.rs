//! Publicação exclusiva em pasta local estável. Não substituir nem apagar
//! o destino, mesmo se falhar uma verificação após a criação da ligação.
use super::{FileId, HistoryError, RecoveryHistory, TrackedSnapshot, MAX_HISTORY_BYTES};
use crate::queue::{
    storage::{checked_bounded_path, read_bounded_file, read_opened, storage_parent},
    sync_parent, MAX_TRACKED_BYTES,
};
use crate::workspace::{
    create_exclusive, directory_id, handle_id, is_publication_pair, is_windows_reserved,
    unique_suffix, ObjectReference,
};
use std::fs::{self, File};
use std::io::{self, Seek, Write};
use std::path::{Path, PathBuf};

use HistoryError::{DestinationChanged, FileUnavailable, InputChanged, PublishedUnconfirmed};

fn absolute(path: &Path) -> Result<PathBuf, HistoryError> {
    let name = path
        .file_name()
        .and_then(|v| v.to_str())
        .ok_or(FileUnavailable)?;
    if name.ends_with([' ', '.'])
        || name.contains(':')
        || name.chars().any(char::is_control)
        || is_windows_reserved(name)
    {
        return Err(FileUnavailable);
    }
    let absolute = std::path::absolute(path).map_err(|_| FileUnavailable)?;
    if absolute.file_name() != path.file_name() {
        return Err(FileUnavailable);
    }
    Ok(absolute)
}

pub(in crate::queue) struct Input {
    path: PathBuf,
    parent: FileId,
    _folder: ObjectReference,
    original: ObjectReference,
    pub(super) bytes: Vec<u8>,
    limit: usize,
}

impl Input {
    pub(super) fn path(&self) -> &Path {
        &self.path
    }

    pub(in crate::queue) fn contents(&self) -> &[u8] {
        &self.bytes
    }

    /// Quando a identidade da raiz já é conhecida, rejeitar uma entrada
    /// dentro das áreas antes da primeira leitura do ficheiro.
    pub(super) fn outside(path: &Path, root: FileId) -> Result<Self, HistoryError> {
        Self::outside_bounded(path, root, MAX_HISTORY_BYTES)
    }

    pub(in crate::queue) fn outside_bounded(
        path: &Path,
        root: FileId,
        limit: usize,
    ) -> Result<Self, HistoryError> {
        if limit > MAX_HISTORY_BYTES {
            return Err(HistoryError::TooLarge);
        }
        let path = absolute(path)?;
        let parent = storage_parent(&path, root).map_err(|_| FileUnavailable)?;
        let input = Self::bounded(&path, limit)?;
        if input.parent != parent {
            return Err(InputChanged);
        }
        Ok(input)
    }

    pub(super) fn load(path: &Path) -> Result<Self, HistoryError> {
        Self::bounded(path, MAX_HISTORY_BYTES)
    }

    fn bounded(path: &Path, limit: usize) -> Result<Self, HistoryError> {
        let path = absolute(path)?;
        let folder = path.parent().ok_or(FileUnavailable)?;
        let parent = directory_id(folder).map_err(|_| FileUnavailable)?;
        let reference = ObjectReference::directory(folder, parent).map_err(|_| FileUnavailable)?;
        let (id, _reader, bytes) = read_opened(&path, limit).map_err(|_| FileUnavailable)?;
        // Adquirir a referência antes de soltar o leitor. No Windows, conservar
        // acesso aos dados impediria a abertura exclusiva durante a decisão.
        let original = ObjectReference::file(&path, id).map_err(|_| InputChanged)?;
        if directory_id(folder).ok() != Some(parent) {
            return Err(InputChanged);
        }
        Ok(Self {
            path,
            parent,
            _folder: reference,
            original,
            bytes,
            limit,
        })
    }

    pub(in crate::queue) fn verify(&self, root: FileId) -> Result<(), HistoryError> {
        if storage_parent(&self.path, root).ok() != Some(self.parent) {
            return Err(InputChanged);
        }
        let (id, bytes) = read_bounded_file(&self.path, self.limit).map_err(|_| InputChanged)?;
        if !self.original.matches_file(id) || bytes != self.bytes {
            return Err(InputChanged);
        }
        Ok(())
    }
}

impl TrackedSnapshot {
    /// Ler uma fotografia local sem abrir a fila, criar um bloqueio, conferir
    /// áreas ou converter tarefas em curso em interrupções. Requer pasta estável.
    pub(in crate::queue) fn with_file<T>(
        path: &Path,
        inspect: impl FnOnce(&Self) -> T,
    ) -> Result<T, HistoryError> {
        let input = Input::bounded(path, MAX_TRACKED_BYTES)?;
        let snapshot = Self::parse(&input.bytes).map_err(|_| HistoryError::InvalidSnapshot(1))?;
        input.verify(snapshot.tracking.root)?;
        let result = inspect(&snapshot);
        input.verify(snapshot.tracking.root)?;
        Ok(result)
    }
}

/// A leitura não autoriza qualquer operação com base nos campos do ficheiro.
pub fn read_history_file(path: &Path) -> Result<Vec<u8>, HistoryError> {
    load_checked(path).map(|(input, _)| input.bytes)
}

fn load_checked(path: &Path) -> Result<(Input, RecoveryHistory), HistoryError> {
    let input = Input::load(path)?;
    let history = RecoveryHistory::parse(&input.bytes)?;
    input.verify(history.snapshot.tracking.root)?;
    Ok((input, history))
}

impl RecoveryHistory {
    /// Validar o ficheiro inteiro e a sua identidade antes de o comparar.
    pub fn from_file(path: &Path) -> Result<Self, HistoryError> {
        load_checked(path).map(|(_, history)| history)
    }
}

pub(in crate::queue) struct Destination {
    path: PathBuf,
    parent: FileId,
    _folder: ObjectReference,
    root: FileId,
}

impl Destination {
    #[cfg(test)]
    pub(in crate::queue) fn check_discard(folder: &Path) {
        let root = folder.join("areas");
        fs::create_dir(&root).unwrap();
        let path = folder.join("archive.tsv");
        let target = Self::new(&path, directory_id(&root).unwrap(), ".tsv").unwrap();
        let left = folder.join("source-one");
        let right = folder.join("source-two");
        fs::create_dir(&left).unwrap();
        fs::create_dir(&right).unwrap();
        let a = left.join("queue.tmp-1-0");
        let b = right.join(".biolab-history-1-a-0.tmp");
        fs::write(&a, b"partial").unwrap();
        fs::write(&b, b"kept").unwrap();
        {
            let staged = target.stage_from(4, [Some(&a), Some(&b)]).unwrap();
            assert_eq!(staged.folders.len(), 2);
            assert!(staged.folders.iter().all(|f| f._charge.is_some()));
        }
        {
            let same = left.join("other");
            let staged = target.stage_from(4, [Some(&a), Some(&same)]).unwrap();
            assert_eq!(staged.folders.len(), 1);
        }
        assert!(target
            .stage_from(4, [Some(&root.join("forbidden")), None])
            .is_err());
        for directory in [left.as_path(), right.as_path(), folder] {
            let staged = target.stage_from(4, [Some(&a), Some(&b)]).unwrap();
            let temp = staged.temp.clone();
            let late = directory.join("late.tmp-2-1");
            fs::write(&late, b"preserve").unwrap();
            assert!(matches!(
                staged.publish(b"test"),
                Err(HistoryError::PublicationCapacity)
            ));
            assert!(!temp.try_exists().unwrap());
            assert!(!path.try_exists().unwrap());
            assert_eq!(fs::read(&late).unwrap(), b"preserve");
            fs::remove_file(late).unwrap();
        }
        assert_eq!(fs::read(a).unwrap(), b"partial");
        assert_eq!(fs::read(b).unwrap(), b"kept");
        let empty = target.stage(4).unwrap();
        let temp = empty.temp.clone();
        drop(empty);
        assert!(!temp.exists());
        let mut altered = target.stage(4).unwrap();
        let temp = altered.temp.clone();
        altered.file.as_mut().unwrap().write_all(b"keep").unwrap();
        drop(altered);
        assert_eq!(fs::read(temp).unwrap(), b"keep");
        assert!(!path.exists());
    }

    pub(in crate::queue) fn new(
        path: &Path,
        root: FileId,
        suffix: &str,
    ) -> Result<Self, HistoryError> {
        let path = absolute(path)?;
        let name = path
            .file_name()
            .and_then(|v| v.to_str())
            .ok_or(FileUnavailable)?;
        if !name.ends_with(suffix) || name.len() == suffix.len() {
            return Err(FileUnavailable);
        }
        let parent = storage_parent(&path, root).map_err(|_| FileUnavailable)?;
        let folder = path.parent().ok_or(FileUnavailable)?;
        let reference = ObjectReference::directory(folder, parent).map_err(|_| FileUnavailable)?;
        let target = Self {
            path,
            parent,
            _folder: reference,
            root,
        };
        target.check()?;
        Ok(target)
    }

    pub(super) fn check(&self) -> Result<(), HistoryError> {
        if !crate::queue::publication_budget::root::file(&self.path) {
            return Err(HistoryError::PublicationCapacity);
        }
        if storage_parent(&self.path, self.root).ok() != Some(self.parent) {
            return Err(DestinationChanged);
        }
        match fs::symlink_metadata(&self.path) {
            Ok(_) => Err(DestinationChanged),
            Err(error) if error.kind() == io::ErrorKind::NotFound => Ok(()),
            Err(_) => Err(FileUnavailable),
        }
    }

    /// Conservar a identidade verificada na publicação até à operação
    /// dependente. Não voltar a adquirir o ficheiro só pelo nome.
    pub(in crate::queue) fn publish_retained(
        &self,
        bytes: &[u8],
        limit: usize,
        queue_path: &Path,
    ) -> Result<Input, HistoryError> {
        self.stage_from(bytes.len(), [Some(queue_path), None])?
            .publish_bounded(bytes, limit)
    }

    #[cfg(test)]
    fn stage(&self, bound: usize) -> Result<StagedFile<'_>, HistoryError> {
        self.stage_from(bound, [None, None])
    }

    pub(super) fn stage_from(
        &self,
        bound: usize,
        sources: [Option<&Path>; 2],
    ) -> Result<StagedFile<'_>, HistoryError> {
        if bound > MAX_HISTORY_BYTES {
            return Err(HistoryError::TooLarge);
        }
        let mut reservation = crate::queue::publication_budget::reserve(bound)
            .ok_or(HistoryError::PublicationCapacity)?;
        self.check()?;
        let previous = crate::queue::publication_budget::account_previous(&self.path)
            .map_err(|_| HistoryError::PublicationCapacity)?;
        let mut folders: Vec<SourceFolder> = Vec::new();
        for path in sources.into_iter().flatten() {
            let path = absolute(path)?;
            let id = storage_parent(&path, self.root).map_err(|_| InputChanged)?;
            if id == self.parent || folders.iter().any(|folder| folder.id == id) {
                continue;
            }
            let reference = ObjectReference::directory(path.parent().ok_or(InputChanged)?, id)
                .map_err(|_| InputChanged)?;
            let charge = crate::queue::publication_budget::account_previous(&path)
                .map_err(|_| HistoryError::PublicationCapacity)?;
            folders.push(SourceFolder {
                path,
                id,
                _reference: reference,
                _charge: charge,
            });
        }
        check_sources(&folders, self.root)?;
        self.check()?;
        let temp = self
            .path
            .with_file_name(format!(".biolab-history-{}.tmp", unique_suffix()));
        let file = create_exclusive(&temp).map_err(|_| FileUnavailable)?;
        reservation.track_private();
        let id = handle_id(&file).map_err(|_| FileUnavailable)?;
        let staged = StagedFile {
            target: self,
            temp,
            file: Some(file),
            id,
            reservation,
            _previous: previous,
            folders,
        };
        staged.check()?;
        if !staged
            .reservation
            .prepare(staged.file.as_ref().ok_or(FileUnavailable)?)
            .map_err(|_| FileUnavailable)?
        {
            return Err(HistoryError::PublicationCapacity);
        }
        Ok(staged)
    }
}

// Apenas caminhos locais do operador. Nunca extrair pastas do histórico.
struct SourceFolder {
    path: PathBuf,
    id: FileId,
    _reference: ObjectReference,
    _charge: Option<crate::queue::publication_budget::Reservation<'static>>,
}

fn check_sources(folders: &[SourceFolder], root: FileId) -> Result<(), HistoryError> {
    for folder in folders {
        if storage_parent(&folder.path, root).ok() != Some(folder.id) {
            return Err(InputChanged);
        }
    }
    Ok(())
}

/// Apenas um nome privado adquirido por create_new pode ser limpo. O diretório
/// tem de estar protegido contra escritores e mudanças de montagem concorrentes.
pub(super) struct StagedFile<'a> {
    target: &'a Destination,
    folders: Vec<SourceFolder>,
    temp: PathBuf,
    file: Option<File>,
    id: FileId,
    reservation: crate::queue::publication_budget::Reservation<'static>,
    _previous: Option<crate::queue::publication_budget::Reservation<'static>>,
}

impl StagedFile<'_> {
    pub(super) fn check(&self) -> Result<(), HistoryError> {
        check_sources(&self.folders, self.target.root)?;
        self.target.check()?;
        if checked_bounded_path(&self.temp, MAX_HISTORY_BYTES).ok() != Some(self.id) {
            return Err(DestinationChanged);
        }
        Ok(())
    }

    fn remove_private(&mut self, bytes: &[u8]) -> Result<(), HistoryError> {
        if storage_parent(&self.temp, self.target.root).ok() != Some(self.target.parent) {
            return Err(DestinationChanged);
        }
        let _original =
            crate::queue::storage::verified_file(&self.temp, self.id, bytes, bytes.len())
                .map_err(|_| DestinationChanged)?;
        self.unlink()?;
        // Só este percurso confirma a remoção sem publicação.
        self.reservation.confirm_removed();
        Ok(())
    }

    fn unlink(&mut self) -> Result<(), HistoryError> {
        if !crate::queue::publication_budget::root::file(&self.temp) {
            return Err(HistoryError::PublicationCapacity);
        }
        if storage_parent(&self.temp, self.target.root).ok() != Some(self.target.parent) {
            return Err(DestinationChanged);
        }
        fs::remove_file(&self.temp).map_err(|_| FileUnavailable)?;
        Ok(())
    }

    pub(super) fn publish(self, bytes: &[u8]) -> Result<(), HistoryError> {
        self.publish_bounded(bytes, MAX_HISTORY_BYTES).map(drop)
    }

    fn publish_bounded(mut self, bytes: &[u8], limit: usize) -> Result<Input, HistoryError> {
        if bytes.len() > self.reservation.bound || bytes.len() > limit || limit > MAX_HISTORY_BYTES
        {
            return Err(HistoryError::TooLarge);
        }
        self.check()?;
        let file = self.file.as_mut().ok_or(FileUnavailable)?;
        if !self.reservation.ready(file).map_err(|_| FileUnavailable)?
            || file.stream_position().map_err(|_| FileUnavailable)? != 0
        {
            return Err(DestinationChanged);
        }
        let mut file = self.file.take().ok_or(FileUnavailable)?;
        if file.write_all(bytes).is_err() {
            let prefix = file
                .stream_position()
                .ok()
                .and_then(|n| usize::try_from(n).ok())
                .and_then(|n| bytes.get(..n));
            drop(file);
            if let Some(prefix) = prefix {
                let _ = self.remove_private(prefix);
            }
            return Err(FileUnavailable);
        }
        let synced = file.sync_all();
        drop(file);
        let result = (|| {
            synced.map_err(|_| FileUnavailable)?;
            self.check()?;
            let original =
                crate::queue::storage::verified_file(&self.temp, self.id, bytes, bytes.len())
                    .map_err(|_| DestinationChanged)?;
            if !self
                .reservation
                .permits(&original, bytes.len())
                .map_err(|_| FileUnavailable)?
            {
                return Err(HistoryError::PublicationCapacity);
            }
            use crate::queue::publication_budget::still_covered;
            if !still_covered(
                &self.target.path,
                self.temp.file_name(),
                self._previous.as_ref(),
            ) || self
                .folders
                .iter()
                .any(|folder| !still_covered(&folder.path, None, folder._charge.as_ref()))
            {
                return Err(HistoryError::PublicationCapacity);
            }
            self.check()?;
            fs::hard_link(&self.temp, &self.target.path).map_err(|error| {
                if error.kind() == io::ErrorKind::AlreadyExists {
                    DestinationChanged
                } else {
                    FileUnavailable
                }
            })?;
            Ok(original)
        })();
        let mut original = result.inspect_err(|_| {
            let _ = self.remove_private(bytes);
        })?;
        original.rewind().map_err(|_| PublishedUnconfirmed)?;
        crate::queue::storage::verify_contents(&mut original, bytes)
            .map_err(|_| PublishedUnconfirmed)?;
        if !is_publication_pair(&self.temp, &self.target.path, self.id) {
            return Err(PublishedUnconfirmed);
        }
        // A ligação definitiva mantém a alocação após retirar o nome
        // privado, inclusive se a confirmação posterior falhar.
        self.unlink().map_err(|_| PublishedUnconfirmed)?;
        let path = &self.target.path;
        sync_parent(path).map_err(|_| PublishedUnconfirmed)?;
        let input = Input::outside_bounded(path, self.target.root, limit)
            .map_err(|_| PublishedUnconfirmed)?;
        if !input.original.matches_file(self.id)
            || input.bytes != bytes
            || input.parent != self.target.parent
            || storage_parent(path, self.target.root).ok() != Some(self.target.parent)
        {
            return Err(PublishedUnconfirmed);
        }
        Ok(input)
    }
}

impl Drop for StagedFile<'_> {
    fn drop(&mut self) {
        // Depois de iniciar a escrita, apenas o percurso com os bytes
        // originais pode confirmar e retirar o nome privado.
        if let Some(file) = self.file.take() {
            drop(file);
            let _ = self.remove_private(&[]);
        }
    }
}

/// Guardar o histórico completo apenas após validar todas as fotografias.
pub fn save_capture(path: &Path, bytes: &[u8]) -> Result<(), HistoryError> {
    save_capture_from(path, bytes, [None, None])
}

/// Somar os resíduos das pastas locais da fila e da captura anterior.
pub fn save_capture_from(
    path: &Path,
    bytes: &[u8],
    sources: [Option<&Path>; 2],
) -> Result<(), HistoryError> {
    let history = RecoveryHistory::parse(bytes)?;
    Destination::new(path, history.snapshot.tracking.root, ".tsv")?
        .stage_from(bytes.len(), sources)?
        .publish(bytes)
}

/// A CLI produz o relatório integral antes de pedir a publicação.
pub fn save_report(
    history: &RecoveryHistory,
    path: &Path,
    report: &str,
) -> Result<(), HistoryError> {
    save_report_from(history, path, report, [None, None])
}

/// Somar os resíduos das pastas locais da fila e do histórico de entrada.
pub fn save_report_from(
    history: &RecoveryHistory,
    path: &Path,
    report: &str,
    sources: [Option<&Path>; 2],
) -> Result<(), HistoryError> {
    let suffix = if report.starts_with("<!doctype html>") {
        ".html"
    } else {
        ".json"
    };
    Destination::new(path, history.snapshot.tracking.root, suffix)?
        .stage_from(report.len(), sources)?
        .publish(report.as_bytes())
}
