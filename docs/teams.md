# Teams.md — Motor de Equipos (modo proyecto)

> **Módulo:** `src/teams/` · **API:** `/teams/*` · **BD:** `data/teams.db`
> Añadido en v0.2.0. No modifica el comportamiento de crews, pool, chat,
> `@menciones` ni agentes existentes: es un modo nuevo e independiente.

Harmonia ahora puede orquestar un **equipo de agentes** que trabaja sobre un
proyecto real: planifica, redacta requisitos, diseña, **escribe código**,
ejecuta **pruebas unitarias** con gates deterministas, corrige en bucle,
revisa y documenta. El usuario solo entrega el objetivo y la carpeta.

## Cómo funciona

```text
run_team(run_id)
  plan → requisitos → arquitectura → implementación → QA → revisión → documentación
                                  ▲                                  │
                                  └──── gates fallidos (≤3 ciclos) ──┘
```

1. **Roles** (`src/teams/roles.py`): coordinador, analista de requisitos,
   arquitecto, desarrollador constructor, ingeniero QA, revisor y
   documentador. Cada rol define objetivo, tools, modelo, presupuesto de
   iteraciones y formato de salida.
2. **Agente** (`src/teams/agent.py`): bucle LLM + tools. El modelo recibe los
   esquemas de las herramientas, pide llamadas, se ejecutan en el workspace y
   recibe los resultados hasta terminar o agotar el presupuesto.
3. **Tools de construcción** (`src/teams/tools.py`): `make_dir`, `write_file`,
   `apply_patch`, `read_file`, `list_files`, `search_files`, `run_tests`.
   Todo dentro de la carpeta del proyecto (sin path traversal).
4. **Gates deterministas** (`src/teams/orchestrator.py`): los entregables
   deben existir, las pruebas deben pasar (`pytest` real, `collected > 0`) y el
   revisor debe emitir `VEREDICTO: APROBADO`. Si QA falla, el gate reenvía la
   tarea al constructor con el error exacto (máx. 3 ciclos por defecto).
5. **Estado persistente** (`src/teams/state.py`): runs, tareas, métricas y
   eventos en `data/teams.db`. Un run se puede pausar, reanudar y consultar
   con trazabilidad completa (quién hizo qué, con qué tools y qué pasó).
6. **Política de modelos** (`src/teams/llm.py`): function calling nativo con
   fallback a protocolo de texto, reintentos y escalado de tokens. Los modelos
   Anthropic/Claude están **excluidos** por política; el modelo por rol se
   configura en el `config` del run.

## Uso (API)

```powershell
# 1. Crear el run
Invoke-RestMethod -Method Post -Uri http://127.0.0.1:8000/teams/runs -ContentType application/json -Body (@{
  name = "Mi proyecto"
  goal = "Crear una app de ... con pruebas unitarias y documentación."
  workspace = "C:\Users\deiby\proyectos\mi-proyecto"
  config = @{ max_cycles = 3; timeout = 180 }
} | ConvertTo-Json)

# 2. Iniciarlo (se ejecuta en segundo plano)
Invoke-RestMethod -Method Post -Uri http://127.0.0.1:8000/teams/runs/<id>/start

# 3. Seguimiento
Invoke-RestMethod -Uri http://127.0.0.1:8000/teams/runs/<id>           # estado
Invoke-RestMethod -Uri http://127.0.0.1:8000/teams/runs/<id>/tasks     # tareas por rol
Invoke-RestMethod -Uri http://127.0.0.1:8000/teams/runs/<id>/events    # trazabilidad

# Pausar / reanudar
Invoke-RestMethod -Method Post -Uri http://127.0.0.1:8000/teams/runs/<id>/pause
Invoke-RestMethod -Method Post -Uri http://127.0.0.1:8000/teams/runs/<id>/resume

# Reintentar un run fallido o pausado (desde la fase fallida o una indicada)
Invoke-RestMethod -Method Post -Uri http://127.0.0.1:8000/teams/runs/<id>/retry -ContentType application/json -Body '{"from_phase":"qa"}'
```

## Configuración del run (`config`)

| Clave | Descripción |
|---|---|
| `models` | Modelo por rol, p. ej. `{"constructor": "opencode:deepseek-v4.1-flash"}` |
| `tools` | Override de tools por rol (no muta los roles globales) |
| `role_overrides` | Sobrescribe límites por rol: `{"qa": {"max_tool_calls": 36, "max_tokens": 7000}}` |
| `max_cycles` | Ciclos de corrección máximos (default 3) |
| `timeout` | Timeout por llamada al modelo en segundos (default 180) |
| `max_token_ceiling` | Techo de escalado de tokens (env `TEAMS_MAX_TOKEN_CEILING`, default 8192) |
| `test_command` | Comando del gate de pruebas (default `python -m pytest -q`; soporta vitest/jest/node test) |
| `test_timeout` | Timeout del comando de pruebas en segundos (env `TEAMS_TEST_TIMEOUT`, default 300) |
| `context_max_chars` / `context_doc_max_chars` | Límites del contexto documental por fase |
| `finalize_ratio` (env `TEAMS_FINALIZE_RATIO`) | % del presupuesto de tools antes de forzar resumen final (default 0.75) |
| `TEAMS_HEARTBEAT_SECONDS` (env) | Intervalo de eventos `agent.heartbeat` mientras el modelo responde (default 15 s; 0 lo desactiva) |

### Aislamiento de pytest

Si el workspace no tiene `pytest.ini`/`pyproject.toml`/`setup.cfg`/`tox.ini` propios y el comando usa pytest, el runner inyecta `.teams_pytest.ini` en el workspace para que no herede `testpaths` de un repo padre. El contexto documental es por fase (plan, requisitos, arquitectura, implementación, QA, revisión, documentación) y el resultado del gate de tests se reutiliza en el chequeo final.

## Entregables esperados en el proyecto

```text
<workspace>/
├── docs/
│   ├── 00-plan.md                    # coordinador
│   ├── 01-requisitos.md              # analista (criterios C1..Cn)
│   ├── 02-arquitectura.md            # arquitecto
│   ├── 03-desarrollo.md              # documentador
│   ├── 04-arquitectura-resumen.md    # documentador
│   ├── 05-changelog.md               # documentador
│   ├── 06-qa.md                      # QA
│   ├── 07-revision.md                # revisor (veredicto)
│   └── README.md                     # documentador
├── <código del proyecto>
└── tests/                            # pruebas unitarias (pytest)
```

## Testing

```powershell
python -m pytest tests/test_teams.py -q   # motor de equipos (LLM simulado)
python -m pytest -q                        # suite completa
```

Cubre: aislamiento del workspace, tools de archivos, `run_tests` real,
política sin Claude, camino feliz del orquestador, bucle QA→constructor con
corrección real de código, fallo por entregables ausentes, modo `single_task`
y API de equipos.

## Robustez del bucle agente↔herramientas

El cliente LLM (`src/teams/llm.py`) y el bucle (`src/teams/agent.py`) incluyen
varias capas aprendidas de las ejecuciones reales con modelos razonadores:

| Capa | Qué hace |
|---|---|
| Escalado de tokens | Si una tool call se trunca (`finish_reason=length`), reintenta con 1.5× hasta 8192 tokens |
| Fallback a texto | Si el function calling nativo llega sin argumentos o el proveedor lo rechaza, usa el protocolo `TOOL_CALL {...}` / `FINAL: ...` en texto |
| Presupuesto por llamadas | `max_tool_calls` cuenta llamadas reales (no iteraciones) |
| Finalización forzada | A partir del 70% del presupuesto se llama SIN tools y se exige el resumen final |
| Ventana deslizante | Solo los últimos 6 intercambios herramienta→resultado permanecen en el contexto (evita inflación) |
| Anti-repetición | Una llamada idéntica (mismo tool + mismos argumentos) no se ejecuta más de 3 veces; se exige concluir |
| Anti-bucle de errores | 4 errores consecutivos fuerzan el resumen final; 2 tandas así abortan con el último error |
| Contrato de plan | El agente debe enumerar pasos (máx. 6) antes de usar herramientas |

## Limitaciones v1

- Los modelos razonadores vía OpenCode pueden tardar 20–70 s por llamada y, en
  documentos largos, requieren el reintento por truncado de tokens.
- Pausa/reanudación re-ejecuta la fase en curso (checkpoint por fase, no por
  llamada de tool).
- Sin git integrado (checkpoints de archivo opcionales en backlog).
- La fase de documentación exige nombres exactos (`docs/05-changelog.md`); si
  el agente usa otra convención, el gate reintenta con el error como feedback.
