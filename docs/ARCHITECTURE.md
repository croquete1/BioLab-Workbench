# Arquitetura proposta — ADR-000 (por aprovar)

```mermaid
flowchart TD
  U[Investigador / operador] --> UI[Workbench local + Mol*]
  UI --> C[Núcleo Rust e fila persistente]
  C --> P[Política / aprovação / limites]
  P --> A[Adaptadores isolados]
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
- **Registo de execução:** ID de tarefa, âmbito, aprovação, versão/commit, parâmetros, inputs/outputs, hash, duração, uso de recursos, estado, erro e referência científica.
- **Estados de execução:** pendente, a executar, concluído, falhou, cancelado. **Estados de interpretação:** não avaliado, inconclusivo, consistente/inconsistente com referência; nunca “medicamento aprovado”.
- **Modelo de ameaça inicial:** código de terceiros, conteúdo externo malicioso, fuga de dados, consumo de recursos, resultados adulterados e utilização indevida. Operações privilegiadas e funções de risco fora do âmbito inicial.
- **Decisão em aberto:** fork DrugClaw ou integração seletiva. Não incorporar o runtime completo por conveniência sem medir superfície de ataque, dependências e manutenção.
