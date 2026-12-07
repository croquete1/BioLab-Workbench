# Arquitetura proposta — ADR-000 (por aprovar)

```mermaid
flowchart TD
  U[Investigador / operador] --> UI[Workbench local + Mol*]
  UI --> C[Núcleo Rust e fila persistente]
  C --> P[Política / aprovação / limites]
  P --> R[Gestor local de recursos e reservas]
  R --> A[Adaptadores isolados]
  A --> T[ToolUniverse / fontes científicas]
  A --> B[Biomni / modelo local]
  A --> D[DeepMol / RDKit]
  A --> S[Motores científicos candidatos]
  A --> E[Artefactos e evidências versionados]
  E --> UI
```

- **Núcleo:** Rust, inicialmente CLI e contratos de dados; SQLite candidata para metadados e fila. Nenhuma base externa obrigatória.
- **Interface:** aplicação local com viewer Mol* em WebView ou interface web local, decisão após protótipo. Não portar o motor 3D para Slint sem necessidade.
- **Adaptadores:** processos separados, protocolos versionados (MCP/JSON conforme suporte), versões fixadas e rede desligada por defeito. Não confiar nas permissões do agente para isolamento.
- **Recursos:** inventário de dispositivos, perfis escolhidos pelo utilizador, reservas e limites por tarefa, métricas e diagnóstico. Separar backend de cálculo da interface 3D; CPU e GPU de acordo com capacidade real do motor e SO. NVIDIA/CUDA como primeira referência, AMD/ROCm-HIP e Intel/SYCL como candidatos. Multi-GPU local opcional com reserva por dispositivo; não confundir com computação distribuída. Validar desempenho e equivalência com cargas sintéticas sem conteúdo biológico.
- **Registo de execução:** ID de tarefa, âmbito, aprovação, versão/commit, parâmetros, inputs/outputs, hash, duração, uso de recursos, estado, erro e referência científica.
- **Estados de execução:** pendente, a executar, concluído, falhou, cancelado. **Estados de interpretação:** não avaliado, inconclusivo, consistente/inconsistente com referência; nunca “medicamento aprovado”.
- **Modelo de ameaça inicial:** código de terceiros, conteúdo externo malicioso, fuga de dados, consumo de recursos, resultados adulterados e utilização indevida. Operações privilegiadas e funções de risco fora do âmbito inicial.
- **Decisão em aberto:** fork DrugClaw ou integração seletiva. Não incorporar o runtime completo por conveniência sem medir superfície de ataque, dependências e manutenção.
