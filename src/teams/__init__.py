"""Motor de equipos multi-agente de Harmonia (modo proyecto).

Módulo aditivo: no modifica crews, pool, chat ni agentes existentes.
Componentes:
- state: persistencia SQLite de runs/tareas/eventos (data/teams.db).
- tools: herramientas de construcción aisladas al workspace del proyecto.
- llm: cliente LLM con política de modelos (sin Anthropic/Claude) y
  protocolo de tool-calling con fallback.
- roles: perfiles de rol del equipo (objetivo, tools, presupuesto).
- agent: bucle de ejecución de un agente (LLM + tools + presupuesto).
- orchestrator: máquina de fases con gates deterministas, bucles de
  corrección, checkpoints y pausa/reanudar.
"""

from src.teams.state import (
    add_event,
    create_run,
    create_task,
    get_run,
    init_db,
    list_events,
    list_runs,
    list_tasks,
    update_run,
    update_task,
)
from src.teams.orchestrator import run_team

__all__ = [
    "run_team",
    "init_db",
    "create_run",
    "get_run",
    "update_run",
    "list_runs",
    "create_task",
    "update_task",
    "list_tasks",
    "add_event",
    "list_events",
]
