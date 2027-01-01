//! Diretório temporário exclusivo por tarefa (F02.3, primeira fatia).
//!
//! Cria um diretório novo e exclusivo dentro de uma raiz indicada, valida caminhos de
//! saída por allowlist, recolhe as saídas com limites de trabalho e remove o diretório
//! em `finish` (devolve o erro) ou, por melhor esforço, em `Drop` (não devolve nada). Não é um sandbox:
//! não cria nem isola processos, rede, CPU ou memória, não impõe quotas do SO e não
//! garante limpeza se o processo terminar abruptamente (isso exige recuperação à parte).

mod contents;
mod creation;
pub(crate) mod inventory;
mod reference;
mod removal;
pub(crate) mod retention;
mod writing;

pub use inventory::{
    inspect_workspace_root, WorkspaceCandidate, WorkspaceInventory, WorkspaceMarkerStatus,
    MAX_REPORTED_WORKSPACE_CANDIDATES, MAX_WORKSPACE_SCAN_ENTRIES,
};
pub(crate) use reference::ObjectReference;
pub(crate) use writing::{create_exclusive, handle_id, Custody, PendingWrite, RemovalSite};
pub use writing::{ReconcileAction, RemovalProgress};

use std::collections::BTreeSet;
use std::fmt;
use std::fs;
use std::io;
use std::path::{Component, Path, PathBuf};
use std::sync::atomic::{AtomicU64, Ordering};
use std::time::{SystemTime, UNIX_EPOCH};

const MAX_TASK_ID_LENGTH: usize = 64;
const MAX_NAME_LENGTH: usize = 64;
pub const MAX_DEPTH: usize = 4;
/// Comprimento máximo de um caminho de saída: quatro nomes e três separadores.
pub const MAX_OUTPUT_PATH_BYTES: usize = MAX_DEPTH * MAX_NAME_LENGTH + MAX_DEPTH - 1;
/// Limite da declaração em memória, independente das quotas da recolha efetiva.
pub const MAX_PLANNED_OUTPUTS: usize = 256;
const CREATE_ATTEMPTS: u32 = 16;
/// Marcador de dono na raiz do diretório de trabalho. Reservado: não é saída válida.
pub const OWNER_MARKER: &str = "_biolab-owner";
const MAX_MARKER_BYTES: u64 = 256;

/// Limites de recolha de saídas; não são quotas de disco do sistema operativo.
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub struct Quota {
    pub max_files: usize,
    pub max_total_bytes: u64,
    /// Entradas visitadas (ficheiros e diretórios); limita o trabalho da recolha.
    pub max_entries: usize,
}

/// Conjunto fechado de destinos admitidos. Uma tentativa interrompida pode
/// deixar apenas um subconjunto. A presença de todos os ficheiros não é exigida.
#[derive(Debug)]
pub struct OutputPlan {
    files: BTreeSet<String>,
    directories: BTreeSet<String>,
    quota: Quota,
    retention: Option<retention::Reservation>,
}

impl OutputPlan {
    pub(crate) fn allows(&self, relative: &str) -> bool {
        self.files.contains(relative)
    }

    pub fn new(paths: &[&str], quota: Quota) -> Result<Self, WorkspaceError> {
        if paths.len() > MAX_PLANNED_OUTPUTS {
            return Err(WorkspaceError::TooManyFiles);
        }
        let mut files = BTreeSet::new();
        let mut directories = BTreeSet::new();
        for &path in paths {
            parse_output_path(path)?;
            if !files.insert(path.to_owned()) {
                return Err(WorkspaceError::InvalidOutputPath);
            }
            for (separator, _) in path.match_indices('/') {
                directories.insert(path[..separator].to_owned());
            }
        }
        // Um destino não pode também ser pai de outro, em nenhuma ordem.
        if !files.is_disjoint(&directories) {
            return Err(WorkspaceError::InvalidOutputPath);
        }
        Ok(Self {
            files,
            directories,
            quota,
            retention: None,
        })
    }
}

#[derive(Debug, Clone, PartialEq, Eq)]
pub struct Output {
    /// Caminho relativo canónico, com `/` como separador.
    pub relative: String,
    pub bytes: u64,
}

#[derive(Debug)]
pub enum WorkspaceError {
    InvalidTaskId,
    InvalidRoot,
    InvalidOutputPath,
    /// Nome fora da allowlist, ligação simbólica, junção ou outro reparse point, ficheiro
    /// especial, ficheiro com mais de uma ligação física ou, em Unix, entrada noutro
    /// dispositivo (ponto de montagem).
    ForbiddenEntry,
    TooDeep,
    TooManyFiles,
    TooManyEntries,
    QuotaExceeded,
    /// O destino declarado já existe. Uma escrita nunca o substitui.
    OutputExists,
    InvalidChunk,
    /// Não é seguro continuar a escrever ou emitir uma confirmação de retoma.
    WriteUnconfirmed,
    /// O ficheiro observado deixou de conter os bytes entregues pela guarda.
    ContentChanged,
    /// O diretório deixou de ser o que foi criado ou não foi possível confirmá-lo.
    /// Durante uma remoção por etapas algumas entradas podem já ter sido apagadas.
    IdentityChanged,
    /// O diretório de trabalho já não existe. `finish` trata isto como limpeza concluída.
    Missing,
    Exhausted,
    Io(io::Error),
}

impl fmt::Display for WorkspaceError {
    fn fmt(&self, f: &mut fmt::Formatter<'_>) -> fmt::Result {
        match self {
            Self::InvalidTaskId => f.write_str("identificador de tarefa inválido"),
            Self::InvalidRoot => f.write_str("raiz de temporários inválida"),
            Self::InvalidOutputPath => f.write_str("caminho de saída fora da allowlist"),
            // O nome não é citado: vem de quem escreveu no diretório e não é confiável.
            Self::ForbiddenEntry => f.write_str("entrada proibida no diretório de trabalho"),
            Self::TooDeep => f.write_str("profundidade de saídas acima do limite"),
            Self::TooManyFiles => f.write_str("número de saídas acima da quota"),
            Self::TooManyEntries => f.write_str("entradas visitadas acima do limite"),
            Self::OutputExists => f.write_str("destino de saída já ocupado"),
            Self::InvalidChunk => f.write_str("bloco de saída fora dos limites"),
            Self::WriteUnconfirmed => f.write_str("escrita por confirmar"),
            Self::ContentChanged => f.write_str("conteúdo da saída divergente"),
            Self::IdentityChanged => {
                f.write_str("identidade do diretório de trabalho não confirmada")
            }
            Self::QuotaExceeded => f.write_str("tamanho total das saídas acima da quota"),
            Self::Missing => f.write_str("o diretório de trabalho já não existe"),
            Self::Exhausted => f.write_str("não foi possível criar um diretório exclusivo"),
            Self::Io(error) => write!(f, "erro de sistema de ficheiros: {}", error.kind()),
        }
    }
}

impl std::error::Error for WorkspaceError {}

impl From<io::Error> for WorkspaceError {
    fn from(error: io::Error) -> Self {
        Self::Io(error)
    }
}

/// Mesmas regras canónicas dos identificadores de evidência v1.
fn valid_task_id(id: &str) -> bool {
    let bytes = id.as_bytes();
    let alphanumeric = |byte: &u8| byte.is_ascii_lowercase() || byte.is_ascii_digit();
    !bytes.is_empty()
        && bytes.len() <= MAX_TASK_ID_LENGTH
        && bytes.first().is_some_and(alphanumeric)
        && bytes.last().is_some_and(alphanumeric)
        && bytes.iter().all(|byte| alphanumeric(byte) || *byte == b'-')
}

/// Nome de componente permitido: minúsculas, dígitos, `.`, `_` e `-`, sem começar por `.`.
/// Exclui à partida separadores, `..`, nomes reservados com `:` e diferenças só de caixa.
fn valid_name(name: &str) -> bool {
    let bytes = name.as_bytes();
    !bytes.is_empty()
        && bytes.len() <= MAX_NAME_LENGTH
        && bytes[0] != b'.'
        // O Windows ignora pontos finais: "a." e "a" seriam o mesmo ficheiro.
        && bytes[bytes.len() - 1] != b'.'
        && bytes.iter().all(|byte| {
            byte.is_ascii_lowercase() || byte.is_ascii_digit() || matches!(byte, b'.' | b'_' | b'-')
        })
        && !is_windows_reserved(name)
}

pub(crate) fn is_windows_reserved(name: &str) -> bool {
    let stem = name.split('.').next().unwrap_or("").trim_end_matches(' ');
    ["con", "prn", "aux", "nul", "conin$", "conout$"]
        .iter()
        .any(|device| stem.eq_ignore_ascii_case(device))
        || stem.get(..3).is_some_and(|port| {
            (port.eq_ignore_ascii_case("com") || port.eq_ignore_ascii_case("lpt"))
                && ((stem.len() == 4 && stem.as_bytes()[3].is_ascii_digit())
                    || matches!(&stem[3..], "¹" | "²" | "³"))
        })
}

/// Valida um caminho de saída relativo, separado por `/`, e devolve os componentes.
pub fn parse_output_path(relative: &str) -> Result<Vec<&str>, WorkspaceError> {
    // Limitar antes de dividir: a alocação nunca depende de entradas fora do contrato.
    if relative.len() > MAX_OUTPUT_PATH_BYTES {
        return Err(WorkspaceError::InvalidOutputPath);
    }
    let parts: Vec<&str> = relative.splitn(MAX_DEPTH + 1, '/').collect();
    // O nome do marcador de dono é reservado em qualquer componente.
    if parts.is_empty()
        || parts.len() > MAX_DEPTH
        || !parts
            .iter()
            .all(|part| valid_name(part) && *part != OWNER_MARKER)
    {
        return Err(WorkspaceError::InvalidOutputPath);
    }
    Ok(parts)
}

pub(crate) fn unique_suffix() -> String {
    static COUNTER: AtomicU64 = AtomicU64::new(0);
    let nanos = SystemTime::now()
        .duration_since(UNIX_EPOCH)
        .map_or(0, |elapsed| elapsed.as_nanos());
    let count = COUNTER.fetch_add(1, Ordering::Relaxed);
    // Unicidade vem de create_dir exclusivo; o sufixo só reduz colisões.
    format!("{:x}-{:x}-{:x}", std::process::id(), nanos, count)
}

/// Identidade registada na criação: ficheiro marcador com um token desta instância e a
/// identidade do diretório no sistema de ficheiros (Unix: dispositivo/inode; Windows: número
/// de série do volume/índice do ficheiro, lidos por handle). O token distingue esta instância de diretórios
/// substitutos acidentais; não é segredo e não resiste a um processo com as mesmas
/// permissões que o copie (fora do âmbito, ver TOCTOU na documentação).
#[derive(Debug, Clone, PartialEq, Eq)]
struct Identity {
    file_id: (u64, u64),
    marker_id: (u64, u64),
    token: String,
}

#[derive(Debug, Clone, Copy, PartialEq, Eq)]
enum Cleanup {
    Automatic,
    Unpublished(removal::Entry),
    PendingObservation,
    RemovalUnconfirmed,
    Removed,
}

/// Diretório exclusivo de uma tarefa. É removido em `finish` ou, por melhor esforço, em `Drop`.
/// A posse por `GuardedAttempt` exige confirmação explícita antes da remoção.
#[derive(Debug)]
pub struct TaskWorkspace {
    root: PathBuf,
    path: PathBuf,
    identity: Identity,
    cleanup: Cleanup,
    marker_charge: Option<creation::MarkerCharge>,
}

impl TaskWorkspace {
    /// Cria `<raiz>/<tarefa>-<sufixo>`; falha se a raiz não for um diretório real.
    pub fn create(root: &Path, task_id: &str) -> Result<Self, WorkspaceError> {
        let mut work = Self::prepare(root, task_id)?;
        work.cleanup = Cleanup::Automatic;
        Ok(work)
    }

    fn prepare(root: &Path, task_id: &str) -> Result<Self, WorkspaceError> {
        if !crate::queue::publication_budget::root::directory(root) {
            return Err(WorkspaceError::InvalidRoot);
        }
        if !valid_task_id(task_id) {
            return Err(WorkspaceError::InvalidTaskId);
        }
        // Mesma semântica de diretório real usada em todos os outros caminhos.
        let metadata = fs::symlink_metadata(root).map_err(|_| WorkspaceError::InvalidRoot)?;
        if !is_real_dir(&metadata) {
            return Err(WorkspaceError::InvalidRoot);
        }
        let root = fs::canonicalize(root).map_err(|_| WorkspaceError::InvalidRoot)?;
        let charge = creation::MarkerCharge::reserve()?;
        for _ in 0..CREATE_ATTEMPTS {
            let path = root.join(format!("{task_id}-{}", unique_suffix()));
            match create_private_dir(&path) {
                Ok(()) => return creation::initialize(root, path, unique_suffix(), charge),
                Err(error) if error.kind() == io::ErrorKind::AlreadyExists => continue,
                Err(error) => return Err(error.into()),
            }
        }
        Err(WorkspaceError::Exhausted)
    }

    pub fn path(&self) -> &Path {
        &self.path
    }

    /// Até à gravação da fila, esta instância só pode retirar o seu marcador
    /// original e a pasta vazia. Não adotar saídas durante uma falha de arranque.
    pub(crate) fn unpublished(root: &Path) -> Result<Self, WorkspaceError> {
        Self::prepare(root, "attempt")
    }

    pub(crate) fn check_unpublished(&self) -> Result<(), WorkspaceError> {
        let Cleanup::Unpublished(original) = self.cleanup else {
            return Err(WorkspaceError::IdentityChanged);
        };
        if removal::Inventory::marker(self)? != original {
            return Err(WorkspaceError::IdentityChanged);
        }
        removal::Inventory::empty(original).verify_empty(self)
    }

    /// Caminho absoluto para uma saída permitida; cria os diretórios intermédios.
    ///
    /// Confirma primeiro a identidade do diretório de trabalho; recusa intermédios que não
    /// sejam diretórios reais e um destino existente que não seja ficheiro regular. As
    /// verificações são por caminho: não protegem contra substituição concorrente.
    pub fn output_path(&self, relative: &str) -> Result<PathBuf, WorkspaceError> {
        if matches!(self.cleanup, Cleanup::RemovalUnconfirmed | Cleanup::Removed) {
            return Err(WorkspaceError::IdentityChanged);
        }
        let parts = parse_output_path(relative)?;
        // Em produção a entrega ocorre por bytes sob custódia.
        if !cfg!(debug_assertions) {
            return Err(WorkspaceError::ForbiddenEntry);
        }
        self.verify_identity()?;
        let mut path = self.path.clone();
        for directory in &parts[..parts.len() - 1] {
            path.push(directory);
            match fs::symlink_metadata(&path) {
                Ok(metadata) if is_real_dir(&metadata) && self.same_device(&metadata) => {}
                Ok(_) => return Err(WorkspaceError::ForbiddenEntry),
                Err(error) if error.kind() == io::ErrorKind::NotFound => fs::create_dir(&path)?,
                Err(error) => return Err(error.into()),
            }
        }
        path.push(parts[parts.len() - 1]);
        match fs::symlink_metadata(&path) {
            // Um destino existente tem de ser um ficheiro regular com uma única ligação física.
            Ok(metadata) if is_real_file(&path, &metadata) && self.same_device(&metadata) => {}
            Ok(_) => return Err(WorkspaceError::ForbiddenEntry),
            Err(error) if error.kind() == io::ErrorKind::NotFound => {}
            Err(error) => return Err(error.into()),
        }
        Ok(path)
    }

    /// Lista as saídas, sem seguir ligações; falha por inteiro em qualquer violação.
    pub fn collect_outputs(&self, quota: Quota) -> Result<Vec<Output>, WorkspaceError> {
        self.collect(quota, None, None)
    }

    /// Recusa também diretórios vazios fora dos prefixos declarados e trocas
    /// de tipo entre ficheiro e diretório. Não lê o conteúdo das saídas.
    pub fn collect_allowed(&self, plan: &OutputPlan) -> Result<Vec<Output>, WorkspaceError> {
        self.collect(plan.quota, Some(plan), None)
    }

    fn collect(
        &self,
        quota: Quota,
        plan: Option<&OutputPlan>,
        inventory: Option<&mut removal::Inventory>,
    ) -> Result<Vec<Output>, WorkspaceError> {
        self.verify_identity()?;
        let mut walk = Walk {
            quota,
            plan,
            inventory,
            outputs: Vec::new(),
            total: 0,
            visited: 0,
            device: self.device(),
        };
        walk.visit(&self.path, "", 0)?;
        walk.outputs.sort_by(|a, b| a.relative.cmp(&b.relative));
        Ok(walk.outputs)
    }

    /// Dispositivo do diretório de trabalho (Unix), para recusar entradas noutro sistema de
    /// ficheiros montado dentro dele. No Windows, pastas de montagem são reparse points e já
    /// são recusadas; não há comparação adicional.
    fn device(&self) -> Option<u64> {
        if cfg!(unix) {
            Some(self.identity.file_id.0)
        } else {
            None
        }
    }

    fn same_device(&self, metadata: &fs::Metadata) -> bool {
        same_device(self.device(), metadata)
    }

    /// Falha com `IdentityChanged` sempre que a identidade não possa ser confirmada.
    /// A ausência do diretório é distinguida (`Missing`) para a limpeza ser idempotente;
    /// qualquer outro erro de observação conta como identidade não confirmada.
    fn verify_identity(&self) -> Result<(), WorkspaceError> {
        match self.verify_bound_marker() {
            Err(WorkspaceError::ForbiddenEntry) => Err(WorkspaceError::IdentityChanged),
            result => result,
        }
    }

    // O inventário distingue um objeto comprovadamente diferente de uma
    // identidade que não foi possível observar. Ambas as situações bloqueiam.
    fn verify_bound_marker(&self) -> Result<(), WorkspaceError> {
        if self.read_marker()? != self.identity.token.as_bytes() {
            return Err(WorkspaceError::IdentityChanged);
        }
        Ok(())
    }

    fn read_marker(&self) -> Result<Vec<u8>, WorkspaceError> {
        self.verify_location()?;
        let metadata = match fs::symlink_metadata(&self.path) {
            Ok(metadata) => metadata,
            Err(error) if error.kind() == io::ErrorKind::NotFound => {
                return Err(WorkspaceError::Missing)
            }
            Err(_) => return Err(WorkspaceError::IdentityChanged),
        };
        if !is_real_dir(&metadata) {
            return Err(WorkspaceError::IdentityChanged);
        }
        // Identidade não observável nunca conta como igual.
        match file_id(&self.path, &metadata) {
            Ok(current) if current == self.identity.file_id => {}
            _ => return Err(WorkspaceError::IdentityChanged),
        }
        let marker = self.path.join(OWNER_MARKER);
        match fs::symlink_metadata(&marker) {
            Ok(metadata)
                if self.same_device(&metadata)
                    && is_real_file(&marker, &metadata)
                    && metadata.len() <= MAX_MARKER_BYTES =>
            {
                let id =
                    file_id(&marker, &metadata).map_err(|_| WorkspaceError::IdentityChanged)?;
                if id != self.identity.marker_id {
                    return Err(WorkspaceError::ForbiddenEntry);
                }
            }
            _ => return Err(WorkspaceError::IdentityChanged),
        }
        // Ler no máximo um byte além do limite, mesmo que o ficheiro cresça depois da
        // verificação de tamanho (não é proteção contra substituição concorrente).
        let mut content = Vec::new();
        let read = fs::File::open(&marker).and_then(|file| {
            use std::io::Read;
            if writing::handle_id(&file).ok() != Some(self.identity.marker_id) {
                return Err(io::Error::other("marcador diferente"));
            }
            file.take(MAX_MARKER_BYTES + 1).read_to_end(&mut content)
        });
        read.map_err(|_| WorkspaceError::IdentityChanged)?;
        Ok(content)
    }

    /// Remove o diretório e devolve o erro, em vez de o ignorar como em `Drop`.
    pub fn finish(mut self) -> Result<(), WorkspaceError> {
        self.remove()
    }

    pub(crate) fn defer_cleanup(&mut self) {
        self.cleanup = Cleanup::PendingObservation;
    }

    pub(crate) fn removed(&self) -> Result<bool, WorkspaceError> {
        match self.cleanup {
            Cleanup::PendingObservation => Ok(false),
            Cleanup::Removed => Ok(true),
            _ => Err(WorkspaceError::IdentityChanged),
        }
    }

    pub(crate) fn finish_observed(&mut self, plan: &OutputPlan) -> Result<(), WorkspaceError> {
        if self.cleanup != Cleanup::PendingObservation {
            return Err(WorkspaceError::IdentityChanged);
        }
        // Não iniciar a remoção se houver uma entrada não declarada, quota
        // excedida ou dúvida sobre a identidade. Revalidar antes de remover.
        self.verify_location()?;
        let inventory = removal::Inventory::capture(self, plan)?;
        self.remove_inventory(inventory)
    }

    fn remove_inventory(&mut self, inventory: removal::Inventory) -> Result<(), WorkspaceError> {
        // Após iniciar a remoção, um erro ou pânico exige reconciliação.
        // Nunca adotar um novo inventário por cima de uma remoção parcial.
        self.cleanup = Cleanup::RemovalUnconfirmed;
        inventory.remove(self)?;
        self.confirm_absence()
    }

    fn confirm_absence(&mut self) -> Result<(), WorkspaceError> {
        // try_exists seguiria uma ligação pendente criada no mesmo caminho.
        match fs::symlink_metadata(&self.path) {
            Err(error) if error.kind() == io::ErrorKind::NotFound => {
                if let Some(mut charge) = self.marker_charge.take() {
                    charge.0.confirm_removed();
                }
                self.cleanup = Cleanup::Removed;
                Ok(())
            }
            Ok(_) | Err(_) => Err(WorkspaceError::IdentityChanged),
        }
    }

    fn verify_location(&self) -> Result<(), WorkspaceError> {
        if !crate::queue::publication_budget::root::directory(&self.root) {
            return Err(WorkspaceError::InvalidRoot);
        }
        // Só remover se ainda for um diretório real, filho direto da raiz canónica.
        if self.path.parent() != Some(self.root.as_path())
            || self
                .path
                .components()
                .any(|part| matches!(part, Component::ParentDir))
        {
            return Err(WorkspaceError::InvalidRoot);
        }
        Ok(())
    }

    fn remove(&mut self) -> Result<(), WorkspaceError> {
        if self.cleanup == Cleanup::Removed {
            return Ok(());
        }
        let automatic = self.cleanup == Cleanup::Automatic;
        // Uma recusa ou remoção parcial termina a tentativa. Drop não
        // pode tomar uma nova decisão depois de finish devolver um erro.
        self.cleanup = Cleanup::RemovalUnconfirmed;
        self.verify_location()?;
        match self.verify_identity() {
            Ok(()) => {
                // remove_dir_all da std não segue ligações simbólicas (desde Rust 1.58.1), mas
                // não promete parar em pontos de montagem: recusar antes de apagar.
                check_cleanup_tree(&self.path, self.device(), MAX_WORKSPACE_SCAN_ENTRIES)?;
                self.verify_identity()?;
                fs::remove_dir_all(&self.path)?;
                return self.confirm_absence();
            }
            // A ausência prévia pode ser uma deslocação. Só a limpeza
            // administrativa, que não produz confirmação, é idempotente.
            Err(WorkspaceError::Missing) if automatic => {}
            // Identidade não confirmada: situação ambígua, não apagar nada.
            Err(error) => return Err(error),
        }
        self.cleanup = Cleanup::Removed;
        Ok(())
    }
}

impl Drop for TaskWorkspace {
    fn drop(&mut self) {
        // Melhor esforço em erro ou pânico; falhas não podem ser comunicadas a partir de Drop
        // e nada corre se o processo terminar abruptamente.
        match self.cleanup {
            Cleanup::Automatic => {
                let _ = self.remove();
            }
            Cleanup::Unpublished(marker) => {
                let _ = self.remove_inventory(removal::Inventory::empty(marker));
            }
            _ => {}
        }
    }
}

/// Estado de uma recolha: limites e contadores acumulados.
struct Walk<'a> {
    quota: Quota,
    plan: Option<&'a OutputPlan>,
    inventory: Option<&'a mut removal::Inventory>,
    outputs: Vec<Output>,
    total: u64,
    visited: usize,
    device: Option<u64>,
}

impl Walk<'_> {
    fn visit(
        &mut self,
        directory: &Path,
        prefix: &str,
        depth: usize,
    ) -> Result<(), WorkspaceError> {
        for entry in fs::read_dir(directory)? {
            let entry = entry?;
            self.visited += 1;
            if self.visited > self.quota.max_entries {
                return Err(WorkspaceError::TooManyEntries);
            }
            let name = entry.file_name();
            let name = name.to_str().unwrap_or("\u{fffd}");
            let relative = if prefix.is_empty() {
                name.to_owned()
            } else {
                format!("{prefix}/{name}")
            };
            // O marcador de dono na raiz já foi verificado e não é saída (conta como entrada
            // visitada). Noutro nível o nome é reservado e a entrada é recusada.
            if prefix.is_empty() && name == OWNER_MARKER {
                continue;
            }
            if !valid_name(name) || name == OWNER_MARKER {
                return Err(WorkspaceError::ForbiddenEntry);
            }
            // symlink_metadata não segue ligações; junções Windows também não são diretórios aqui.
            let metadata = fs::symlink_metadata(entry.path())?;
            let kind = metadata.file_type();
            if kind.is_symlink()
                || is_reparse_point(&metadata)
                || !same_device(self.device, &metadata)
            {
                return Err(WorkspaceError::ForbiddenEntry);
            }
            if kind.is_dir() {
                if self
                    .plan
                    .is_some_and(|p| !p.directories.contains(&relative))
                {
                    return Err(WorkspaceError::ForbiddenEntry);
                }
                if depth + 1 >= MAX_DEPTH {
                    return Err(WorkspaceError::TooDeep);
                }
                if let Some(inventory) = &mut self.inventory {
                    inventory.record(&relative, &entry.path(), &metadata)?;
                }
                self.visit(&entry.path(), &relative, depth + 1)?;
            } else if kind.is_file() {
                if self.plan.is_some_and(|p| !p.allows(&relative))
                    || !is_real_file(&entry.path(), &metadata)
                {
                    return Err(WorkspaceError::ForbiddenEntry);
                }
                if self.outputs.len() >= self.quota.max_files {
                    return Err(WorkspaceError::TooManyFiles);
                }
                self.total = add_bytes(self.total, metadata.len(), self.quota.max_total_bytes)?;
                if let Some(inventory) = &mut self.inventory {
                    inventory.record(&relative, &entry.path(), &metadata)?;
                }
                self.outputs.push(Output {
                    relative,
                    bytes: metadata.len(),
                });
            } else {
                return Err(WorkspaceError::ForbiddenEntry);
            }
        }
        Ok(())
    }
}

/// Em Unix, uma entrada noutro dispositivo é um sistema de ficheiros montado dentro do
/// diretório de trabalho. Não deteta bind mounts do mesmo dispositivo (pré-condição
/// documentada). Sem dispositivo esperado (Windows) não há comparação.
fn same_device(expected: Option<u64>, metadata: &fs::Metadata) -> bool {
    match expected {
        Some(device) => device_of(metadata) == Some(device),
        None => true,
    }
}

#[cfg(unix)]
fn device_of(metadata: &fs::Metadata) -> Option<u64> {
    use std::os::unix::fs::MetadataExt;
    Some(metadata.dev())
}

#[cfg(not(unix))]
fn device_of(_: &fs::Metadata) -> Option<u64> {
    None
}

/// Contar toda a árvore, incluindo o marcador, antes da primeira remoção.
/// Em Windows também há um limite, mesmo sem st_dev.
fn check_cleanup_tree(
    root: &Path,
    device: Option<u64>,
    mut remaining: usize,
) -> Result<(), WorkspaceError> {
    let mut pending = vec![root.to_owned()];
    while let Some(directory) = pending.pop() {
        for entry in fs::read_dir(&directory)? {
            let entry = entry?;
            remaining = remaining
                .checked_sub(1)
                .ok_or(WorkspaceError::TooManyEntries)?;
            let path = entry.path();
            let metadata = fs::symlink_metadata(&path)?;
            if !same_device(device, &metadata) {
                return Err(WorkspaceError::ForbiddenEntry);
            }
            if is_real_dir(&metadata) {
                pending.push(path);
            }
        }
    }
    Ok(())
}

/// Soma com verificação: excesso aritmético ou acima do limite falham fechados.
fn add_bytes(total: u64, bytes: u64, max: u64) -> Result<u64, WorkspaceError> {
    total
        .checked_add(bytes)
        .filter(|sum| *sum <= max)
        .ok_or(WorkspaceError::QuotaExceeded)
}

pub(crate) fn directory_id(path: &Path) -> Result<(u64, u64), WorkspaceError> {
    // Em Unix um separador final ou "/." força a resolução do último link,
    // mesmo com symlink_metadata. Observar o componente sem esse sufixo.
    #[cfg(unix)]
    let normalized = path.components().collect::<PathBuf>();
    #[cfg(unix)]
    let path = normalized.as_path();
    let metadata = fs::symlink_metadata(path).map_err(|_| WorkspaceError::IdentityChanged)?;
    if !is_real_dir(&metadata) {
        return Err(WorkspaceError::IdentityChanged);
    }
    file_id(path, &metadata).map_err(|_| WorkspaceError::IdentityChanged)
}

fn is_real_dir(metadata: &fs::Metadata) -> bool {
    metadata.is_dir() && !metadata.file_type().is_symlink() && !is_reparse_point(metadata)
}

/// Ficheiro regular, sem ligação simbólica nem reparse point e com uma única ligação física.
/// Uma ligação física adicional pode ser o mesmo ficheiro que outro fora do diretório de
/// trabalho: recolhê-lo ou escrever nele afetaria esse ficheiro. Qualquer falha ao observar
/// conta como recusa.
pub(crate) fn is_real_file(path: &Path, metadata: &fs::Metadata) -> bool {
    regular_file(metadata) && has_links(path, metadata, 1)
}

fn regular_file(metadata: &fs::Metadata) -> bool {
    metadata.is_file() && !metadata.file_type().is_symlink() && !is_reparse_point(metadata)
}

/// Única transição em que o publicador espera dois nomes. Só permite
/// reconhecer o par privado antes de retirar o temporário. Ler ou alterar
/// uma entrada da fila continua a exigir is_real_file e uma única ligação.
pub(crate) fn is_publication_pair(temporary: &Path, target: &Path, expected: (u64, u64)) -> bool {
    temporary != target
        && temporary.parent() == target.parent()
        && [temporary, target].into_iter().all(|path| {
            fs::symlink_metadata(path).is_ok_and(|metadata| {
                regular_file(&metadata)
                    && has_links(path, &metadata, 2)
                    && file_id(path, &metadata).ok() == Some(expected)
            })
        })
}

#[cfg(unix)]
fn has_links(_: &Path, metadata: &fs::Metadata, count: u64) -> bool {
    use std::os::unix::fs::MetadataExt;
    metadata.nlink() == count
}

/// No Windows a contagem é lida por handle, aberto sem seguir reparse points; o próprio
/// handle volta a confirmar que não é um reparse point.
#[cfg(windows)]
fn has_links(path: &Path, _: &fs::Metadata, count: u64) -> bool {
    windows_handle::inspect(path)
        .is_ok_and(|info| info.number_of_links() == count && !windows_handle::is_reparse(&info))
}

#[cfg(unix)]
pub(crate) fn file_id(_: &Path, metadata: &fs::Metadata) -> io::Result<(u64, u64)> {
    use std::os::unix::fs::MetadataExt;
    Ok((metadata.dev(), metadata.ino()))
}

#[cfg(windows)]
pub(crate) fn file_id(path: &Path, _: &fs::Metadata) -> io::Result<(u64, u64)> {
    let info = windows_handle::inspect(path)?;
    windows_handle::object_id(&info)
}

/// Leitura por handle com `winapi-util` (sem `unsafe` neste crate): a std estável mantém
/// `windows_by_handle` instável. Aprovado pelo proprietário na #122.
/// O índice de 64 bits é único em NTFS; em ReFS a Microsoft não o garante (o marcador continua
/// exigido). Um handle que não possa ser aberto conta como recusa.
#[cfg(windows)]
mod windows_handle {
    use std::fs;
    use std::io;
    use std::os::windows::fs::OpenOptionsExt;
    use std::path::Path;
    use winapi_util::file::{information, Information};

    const FILE_READ_ATTRIBUTES: u32 = 0x0080;
    const FILE_FLAG_OPEN_REPARSE_POINT: u32 = 0x0020_0000;
    const FILE_FLAG_BACKUP_SEMANTICS: u32 = 0x0200_0000;
    const FILE_ATTRIBUTE_REPARSE_POINT: u64 = 0x0400;

    /// Abre só para ler atributos, sem seguir reparse points (também diretórios).
    pub fn open_attributes(path: &Path) -> io::Result<fs::File> {
        fs::OpenOptions::new()
            .access_mode(FILE_READ_ATTRIBUTES)
            .custom_flags(FILE_FLAG_OPEN_REPARSE_POINT | FILE_FLAG_BACKUP_SEMANTICS)
            .open(path)
    }

    pub fn inspect(path: &Path) -> io::Result<Information> {
        information(&open_attributes(path)?)
    }

    pub fn object_id(info: &Information) -> io::Result<(u64, u64)> {
        if is_reparse(info) {
            return Err(io::Error::other("reparse point"));
        }
        Ok((info.volume_serial_number(), info.file_index()))
    }

    pub fn is_reparse(info: &Information) -> bool {
        info.file_attributes() & FILE_ATTRIBUTE_REPARSE_POINT != 0
    }
}

#[cfg(unix)]
fn create_private_dir(path: &Path) -> io::Result<()> {
    use std::os::unix::fs::DirBuilderExt;
    fs::DirBuilder::new().mode(0o700).create(path)
}

#[cfg(not(unix))]
fn create_private_dir(path: &Path) -> io::Result<()> {
    fs::create_dir(path)
}

#[cfg(windows)]
fn is_reparse_point(metadata: &fs::Metadata) -> bool {
    use std::os::windows::fs::MetadataExt;
    const FILE_ATTRIBUTE_REPARSE_POINT: u32 = 0x400;
    metadata.file_attributes() & FILE_ATTRIBUTE_REPARSE_POINT != 0
}

#[cfg(not(windows))]
fn is_reparse_point(_: &fs::Metadata) -> bool {
    false
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn original_marker_identity_is_required_even_before_handover() {
        let root = TaskWorkspace::create(&std::env::temp_dir(), "marker-test").unwrap();
        let work = TaskWorkspace::create(root.path(), "child").unwrap();
        let marker = work.path().join(OWNER_MARKER);
        let original = root.path().join("saved");
        fs::rename(&marker, &original).unwrap();
        fs::copy(&original, &marker).unwrap();
        let result = work.finish();
        assert!(matches!(result, Err(WorkspaceError::IdentityChanged)));
        assert_eq!(fs::read(&marker).unwrap(), fs::read(&original).unwrap());
    }

    /// Observação por handle que falha conta como recusa: o caminho não abre, mas os
    /// metadados são de um ficheiro e de um diretório reais (injeção determinística).
    #[cfg(windows)]
    #[test]
    fn failed_handle_observation_is_never_accepted() {
        let directory = std::env::temp_dir().join(format!("biolab-ws-unit-{}", unique_suffix()));
        fs::create_dir(&directory).unwrap();
        let file = directory.join("a.txt");
        fs::write(&file, b"x").unwrap();
        let file_metadata = fs::symlink_metadata(&file).unwrap();
        let directory_metadata = fs::symlink_metadata(&directory).unwrap();
        let unreadable = directory.join("missing");
        assert!(is_real_file(&file, &file_metadata));
        assert!(!is_real_file(&unreadable, &file_metadata));
        assert!(file_id(&directory, &directory_metadata).is_ok());
        assert!(file_id(&unreadable, &directory_metadata).is_err());
        fs::remove_dir_all(&directory).unwrap();
    }

    /// Prova sintética da política de montagens, sem montar nada: um dispositivo esperado
    /// diferente do real faz as entradas contarem como noutro sistema de ficheiros.
    #[cfg(unix)]
    #[test]
    fn entries_on_another_device_are_refused() {
        use std::os::unix::fs::MetadataExt;
        let directory = std::env::temp_dir().join(format!("biolab-ws-unit-{}", unique_suffix()));
        fs::create_dir(&directory).unwrap();
        fs::create_dir(directory.join("sub")).unwrap();
        fs::write(directory.join("sub").join("a.txt"), b"x").unwrap();
        let real = fs::symlink_metadata(&directory).unwrap().dev();
        let other = Some(real.wrapping_add(1));

        check_cleanup_tree(&directory, Some(real), 2).unwrap();
        assert!(matches!(
            check_cleanup_tree(&directory, other, 2),
            Err(WorkspaceError::ForbiddenEntry)
        ));
        let quota = Quota {
            max_files: 8,
            max_total_bytes: 64,
            max_entries: 8,
        };
        let walk = |device| {
            let mut walk = Walk {
                quota,
                plan: None,
                inventory: None,
                outputs: Vec::new(),
                total: 0,
                visited: 0,
                device,
            };
            walk.visit(&directory, "", 0).map(|_| walk.outputs.len())
        };
        assert_eq!(walk(Some(real)).unwrap(), 1);
        assert!(matches!(walk(other), Err(WorkspaceError::ForbiddenEntry)));
        fs::remove_dir_all(&directory).unwrap();
    }

    #[test]
    fn cleanup_budget_counts_marker_and_nested_entries_before_deleting() {
        let work = TaskWorkspace::create(&std::env::temp_dir(), "bounded-cleanup").unwrap();
        let child = work.path().join("child");
        fs::create_dir(&child).unwrap();
        fs::write(child.join("out"), b"keep").unwrap();
        for device in [None, work.device()] {
            for limit in 0..3 {
                assert!(matches!(
                    check_cleanup_tree(work.path(), device, limit),
                    Err(WorkspaceError::TooManyEntries)
                ));
            }
            check_cleanup_tree(work.path(), device, 3).unwrap();
        }
        assert_eq!(fs::read(child.join("out")).unwrap(), b"keep");
        work.finish().unwrap();
    }

    #[test]
    fn failed_removal_is_not_retried_by_drop() {
        let mut work = TaskWorkspace::create(&std::env::temp_dir(), "single-cleanup").unwrap();
        let path = work.path().to_owned();
        let marker = path.join(OWNER_MARKER);
        let token = fs::read(&marker).unwrap();
        fs::write(&marker, b"changed").unwrap();
        assert!(matches!(
            work.remove(),
            Err(WorkspaceError::IdentityChanged)
        ));
        fs::write(&marker, token).unwrap();
        work.verify_identity().unwrap();
        drop(work);
        assert!(marker.is_file());
        fs::remove_file(marker).unwrap();
        fs::remove_dir(path).unwrap();
    }

    #[test]
    fn byte_sum_fails_closed_at_the_boundary_and_on_overflow() {
        assert_eq!(add_bytes(10, 5, 15).unwrap(), 15);
        assert!(matches!(
            add_bytes(10, 6, 15),
            Err(WorkspaceError::QuotaExceeded)
        ));
        // Com o limite máximo, a soma exata ainda é aceite e o excesso aritmético é recusado.
        assert_eq!(add_bytes(u64::MAX - 1, 1, u64::MAX).unwrap(), u64::MAX);
        assert!(matches!(
            add_bytes(u64::MAX, 1, u64::MAX),
            Err(WorkspaceError::QuotaExceeded)
        ));
        assert!(matches!(
            add_bytes(u64::MAX / 2 + 1, u64::MAX / 2 + 1, u64::MAX),
            Err(WorkspaceError::QuotaExceeded)
        ));
    }
}
