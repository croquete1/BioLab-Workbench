"""Git dos repositórios descartáveis de teste, sem manutenção em segundo plano."""
import os

# O Git pode terminar o commit antes de o filho de manutenção sair. Exigir
# execução síncrona tanto na via atual de maintenance como na de gc.
FOREGROUND_GIT = ("git", "-c", "maintenance.autoDetach=false", "-c", "gc.autoDetach=false")


def fixture_environment() -> dict[str, str]:
    # Só os clones de controlo entre diretórios temporários usam transporte.
    # Não herdar worktree, índice, configuração, hooks ou remotos do operador.
    return {
        **{key: value for key, value in os.environ.items() if not key.upper().startswith("GIT_")},
        "GIT_CONFIG_GLOBAL": os.devnull,
        "GIT_CONFIG_NOSYSTEM": "1",
        "GIT_ALLOW_PROTOCOL": "file",
        "GIT_TERMINAL_PROMPT": "0",
    }
