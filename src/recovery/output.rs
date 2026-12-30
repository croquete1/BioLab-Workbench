//! Um bloco de cada vez. A fila não fica emprestada entre entregas.

use super::{CustodiedAttempt, ReleaseError};
use crate::queue::{Job, Queue, RecoveryError};
use crate::workspace::{Output, PendingWrite, WorkspaceError};
use std::sync::Arc;

/// O mesmo teto do payload de um frame de intercâmbio. Uma saída pode usar
/// mais de um frame se o plano admitir a soma dos seus bytes.
pub const MAX_OUTPUT_CHUNK_BYTES: usize = crate::exchange::MAX_PAYLOAD_BYTES;

/// A única saída em curso nesta tentativa. Erro ou abandono deixam a guarda
/// disponível apenas para descarte verificado. A escrita parcial não é retomável.
#[must_use = "concluir a escrita ou descartar a área após confirmar a saída da árvore"]
pub struct OutputStream<'a> {
    running: &'a Job,
    opening: &'a Arc<()>,
    writer: Option<PendingWrite<'a>>,
}

fn check_attempt(queue: &Queue, running: &Job, opening: &Arc<()>) -> Result<(), ReleaseError> {
    if !Arc::ptr_eq(queue.opening(), opening) {
        return Err(ReleaseError::Observation(RecoveryError::DifferentOpening));
    }
    queue.check_running(running)?;
    // A tentativa em memória continua igual mesmo que o ficheiro persistido
    // ou o bloqueio sejam substituídos entre entregas.
    queue.check_document()?;
    Ok(())
}

impl CustodiedAttempt {
    /// O contrato de mensagens confere todas as áreas antes de escrever a primeira.
    pub(crate) fn check_active(&self, queue: &Queue) -> Result<(), ReleaseError> {
        let guard = &self.guard;
        check_attempt(queue, &guard.running, &self.opening)?;
        queue.check_binding(
            guard.running.id,
            guard.custody.root_id(),
            guard.binding.as_ref(),
        )?;
        guard.custody.check_release(&guard.workspace, &guard.plan)?;
        Ok(())
    }

    /// Conferir a quota total, o número de ficheiros e os pais em falta
    /// antes de criar a pasta ou o ficheiro. O tamanho declarado é exato.
    pub fn begin_output(
        &mut self,
        queue: &Queue,
        relative: &str,
        declared: u64,
    ) -> Result<OutputStream<'_>, ReleaseError> {
        let guard = &mut self.guard;
        check_attempt(queue, &guard.running, &self.opening)?;
        let writer = guard
            .custody
            .begin(&guard.workspace, &guard.plan, relative, declared)?;
        Ok(OutputStream {
            running: &guard.running,
            opening: &self.opening,
            writer: Some(writer),
        })
    }

    /// Conveniência para bytes já em memória. Para entrada incremental,
    /// reservar primeiro e reapresentar a fila antes de cada bloco.
    pub fn write_output(
        &mut self,
        queue: &Queue,
        relative: &str,
        data: &[u8],
    ) -> Result<Output, ReleaseError> {
        let size = u64::try_from(data.len()).map_err(|_| WorkspaceError::QuotaExceeded)?;
        let mut output = self.begin_output(queue, relative, size)?;
        for chunk in data.chunks(MAX_OUTPUT_CHUNK_BYTES) {
            output.append(queue, chunk)?;
        }
        output.complete(queue)
    }
}

impl OutputStream<'_> {
    /// Recusar o bloco inteiro se já não couber ou a tentativa mudou.
    /// Um ficheiro vazio conclui-se diretamente, sem blocos vazios.
    pub fn append(&mut self, queue: &Queue, bytes: &[u8]) -> Result<(), ReleaseError> {
        let writer = self.writer.take().ok_or(WorkspaceError::WriteUnconfirmed)?;
        check_attempt(queue, self.running, self.opening)?;
        if bytes.is_empty() || bytes.len() > MAX_OUTPUT_CHUNK_BYTES {
            return Err(WorkspaceError::InvalidChunk.into());
        }
        self.writer = Some(writer.append(bytes)?);
        Ok(())
    }

    /// Exigir o tamanho exato e sincronizar o ficheiro antes de devolver os
    /// metadados. Não anuncia sucesso à fila nem publica um resultado.
    pub fn complete(self, queue: &Queue) -> Result<Output, ReleaseError> {
        let writer = self.writer.ok_or(WorkspaceError::WriteUnconfirmed)?;
        check_attempt(queue, self.running, self.opening)?;
        Ok(writer.complete()?)
    }
}
