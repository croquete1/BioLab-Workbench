use super::{FixtureAttempt, FixtureError};
use crate::adapter::{parse_catalog, parse_descriptor, AdapterDescriptor};
use crate::exchange::{Request, FIXTURE_ECHO, MAX_PAYLOAD_BYTES, MAX_REQUEST_ID};
use crate::exchange_log::MAX_PAIRS;
use crate::queue::{Job, Queue, QueueError, State, StorageSite, MAX_ATTEMPTS};
use crate::recovery::{AttemptContinuity, ReleaseError};
use crate::workspace::{inventory::FileId, OutputPlan, Quota};
use crate::{valid_identifier, SCHEMA_VERSION};
use std::collections::BTreeMap;
use std::path::{Path, PathBuf};

pub const ECHO_FILE: &str = "echo.bin";
pub(super) const ATTEMPTS_PER_JOB: u64 = MAX_ATTEMPTS as u64;
pub(in crate::queue) const LAST_FIXTURE_JOB: u64 = MAX_REQUEST_ID / ATTEMPTS_PER_JOB;

/// A gravação é opcional. O limite é o do conteúdo de um único eco,
/// não inclui o marcador de posse nem representa uma reserva de disco.
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum CaptureEcho {
    MetadataOnly,
    File { max_bytes: u64 },
}

#[derive(Clone, Copy)]
pub struct FixtureSpec<'a> {
    pub key: &'a str,
    pub descriptor: &'a [u8],
    pub payload: &'a [u8],
    pub capture: CaptureEcho,
}

struct Plan {
    id: u64,
    attempts: u32,
    previous: Option<AttemptContinuity>,
    descriptor: AdapterDescriptor,
    payload: Vec<u8>,
    capture: CaptureEcho,
}

impl Plan {
    fn check(&self, job: &Job, has_binding: bool) -> Result<(), FixtureError> {
        if self.id != job.id
            || self.descriptor.adapter_id != job.adapter_id
            || self.attempts != job.attempts
            || self
                .previous
                .as_ref()
                .is_some_and(|record| !record.matches(job.state, has_binding))
        {
            return Err(FixtureError::ContractConflict);
        }
        Ok(())
    }

    fn output(&self) -> Result<OutputPlan, FixtureError> {
        let files = match self.capture {
            CaptureEcho::MetadataOnly => &[][..],
            CaptureEcho::File { .. } => &[ECHO_FILE][..],
        };
        let quota = Quota {
            max_files: files.len(),
            max_entries: 1 + files.len(),
            max_total_bytes: if files.is_empty() {
                0
            } else {
                self.payload.len() as u64
            },
        };
        OutputPlan::new(files, quota).map_err(|error| ReleaseError::from(error).into())
    }

    fn request(&self) -> Request {
        echo_request(
            self.id,
            self.attempts + 1,
            &self.descriptor,
            self.payload.clone(),
        )
    }
}

// A submissão reserva o intervalo de tentativas da tarefa. Uma resposta
// tardia não pode satisfazer o próximo pedido da mesma fila.
pub(in crate::queue) fn echo_request(
    id: u64,
    attempt: u32,
    descriptor: &AdapterDescriptor,
    payload: Vec<u8>,
) -> Request {
    debug_assert!((1..=LAST_FIXTURE_JOB).contains(&id));
    debug_assert!((1..=MAX_ATTEMPTS).contains(&attempt));
    Request {
        request_id: (id - 1) * ATTEMPTS_PER_JOB + u64::from(attempt),
        adapter_id: descriptor.adapter_id.clone(),
        adapter_version: descriptor.adapter_version,
        operation: FIXTURE_ECHO,
        payload,
    }
}

pub(in crate::queue) fn match_descriptor<'a>(
    catalog: &'a [AdapterDescriptor],
    bytes: &[u8],
) -> Result<&'a AdapterDescriptor, FixtureError> {
    let descriptor = parse_descriptor(SCHEMA_VERSION, bytes).map_err(FixtureError::Descriptor)?;
    catalog
        .iter()
        .find(|entry| **entry == descriptor)
        .ok_or(FixtureError::NotInCatalog)
}

/// Contratos retidos pelo observador, no máximo 32 por instância. Não se
/// reconstroem payloads nem direitos de escrita a partir das chaves do TSV.
pub struct FixtureContracts {
    path: PathBuf,
    site: StorageSite,
    root: FileId,
    catalog: Vec<AdapterDescriptor>,
    plans: BTreeMap<String, Plan>,
}

impl FixtureContracts {
    pub fn new(queue: &Queue, version: &str, catalog: &[u8]) -> Result<Self, FixtureError> {
        let catalog = parse_catalog(version, catalog).map_err(FixtureError::Catalog)?;
        queue.check_document()?;
        Ok(Self {
            path: queue.storage_path().to_owned(),
            site: queue.storage_site(),
            root: queue.tracking().ok_or(QueueError::CustodyRequired)?.root,
            catalog,
            plans: BTreeMap::new(),
        })
    }

    fn check_source(&self, queue: &Queue, count: usize) -> Result<(), FixtureError> {
        if !(1..=MAX_PAIRS).contains(&count) {
            return Err(FixtureError::BatchSize);
        }
        self.check_origin(queue)
    }

    pub(super) fn check_origin(&self, queue: &Queue) -> Result<(), FixtureError> {
        let tracking = queue.tracking().ok_or(QueueError::BindingMismatch)?;
        if self.path != queue.storage_path()
            || self.site != queue.storage_site()
            || self.root != tracking.root
        {
            return Err(QueueError::BindingMismatch.into());
        }
        queue.check_document()?;
        // Uma versão antiga pode omitir precisamente a última tarefa e voltar
        // a oferecer o seu intervalo de IDs. Conferir os 32 planos no máximo.
        for (key, plan) in &self.plans {
            let job = queue.by_key(key).ok_or(FixtureError::MissingContract)?;
            plan.check(job, tracking.areas.contains_key(&job.id))?;
        }
        Ok(())
    }

    fn descriptor(&self, spec: &FixtureSpec<'_>) -> Result<&AdapterDescriptor, FixtureError> {
        if !valid_identifier(spec.key) {
            return Err(QueueError::InvalidKey.into());
        }
        if spec.payload.len() > MAX_PAYLOAD_BYTES {
            return Err(FixtureError::PayloadLimit);
        }
        let matching = match_descriptor(&self.catalog, spec.descriptor)?;
        if let CaptureEcho::File { max_bytes } = spec.capture {
            if matching.requirements.disk_mib == 0
                || max_bytes > MAX_PAYLOAD_BYTES as u64
                || (spec.payload.len() as u64) > max_bytes
            {
                return Err(FixtureError::OutputLimit);
            }
        }
        Ok(matching)
    }

    /// Verificar o lote completo antes da única submissão. Repetir uma chave
    /// requer o mesmo contrato original, incluindo os bytes e o limite de saída.
    pub fn submit(
        &mut self,
        queue: &mut Queue,
        specs: &[FixtureSpec<'_>],
    ) -> Result<Vec<u64>, FixtureError> {
        self.check_source(queue, specs.len())?;
        let mut additions = BTreeMap::new();
        let mut requests = Vec::with_capacity(specs.len());
        for spec in specs {
            let descriptor = self.descriptor(spec)?;
            if let Some(previous) = self.plans.get(spec.key).or_else(|| additions.get(spec.key)) {
                if previous.descriptor != *descriptor
                    || previous.payload != spec.payload
                    || previous.capture != spec.capture
                {
                    return Err(FixtureError::ContractConflict);
                }
            } else {
                if queue.by_key(spec.key).is_some() {
                    return Err(FixtureError::MissingContract);
                }
                if self.plans.len() + additions.len() >= MAX_PAIRS {
                    return Err(FixtureError::BatchSize);
                }
                let id = queue.next_id + additions.len() as u64;
                if id > LAST_FIXTURE_JOB {
                    return Err(FixtureError::RequestIdExhausted);
                }
                additions.insert(
                    spec.key.to_owned(),
                    Plan {
                        id,
                        attempts: 0,
                        previous: None,
                        descriptor: descriptor.clone(),
                        payload: spec.payload.to_vec(),
                        capture: spec.capture,
                    },
                );
            }
            requests.push((spec.key, descriptor.adapter_id.as_str()));
        }
        let result = queue.submit_batch(&requests);
        if matches!(result, Ok(_) | Err(QueueError::DurabilityUncertain(_))) {
            self.plans.append(&mut additions);
        }
        Ok(result?)
    }

    /// Regista apenas a mudança de estado e as áreas. Não inicia processos.
    /// Em caso de `FixtureError::Start`, inspecionar as guardas retidas.
    pub fn start(
        &mut self,
        queue: &mut Queue,
        root: &Path,
        ids: &[u64],
    ) -> Result<Vec<FixtureAttempt>, FixtureError> {
        self.check_source(queue, ids.len())?;
        let mut starts = Vec::with_capacity(ids.len());
        let mut prepared = Vec::with_capacity(ids.len());
        for &id in ids {
            let job = queue.get(id).ok_or(QueueError::UnknownJob)?;
            let plan = self
                .plans
                .get(&job.key)
                .ok_or(FixtureError::MissingContract)?;
            job.validate_transition(State::Running)?;
            starts.push((job.clone(), plan.output()?));
            prepared.push((
                job.key.clone(),
                plan.request(),
                plan.descriptor.clone(),
                plan.capture,
            ));
        }
        let mut owners = queue.start_retaining_outputs(root, starts);
        let visible = match &mut owners {
            Ok(guards) => guards.as_mut_slice(),
            Err(error) => error.retained_mut(),
        };
        // Uma falha anterior à publicação não devolve guardas. Se o rename
        // aconteceu, o observador conserva o vínculo mesmo no caminho de erro.
        for ((key, ..), guard) in prepared.iter().zip(visible) {
            let plan = self.plans.get_mut(key).expect("contrato conferido");
            plan.attempts += 1;
            plan.previous = Some(guard.retain_continuity());
        }
        let owners = owners.map_err(FixtureError::Start)?;
        Ok(owners
            .into_iter()
            .zip(prepared)
            .map(|(owner, (_, request, descriptor, capture))| {
                FixtureAttempt::new(owner, request, descriptor, capture)
            })
            .collect())
    }
}
