# API.md - Referencia de API REST + WebSocket

> **Base URL**: `http://127.0.0.1:8000` (por defecto)
> **Docs Interactivas**: `http://127.0.0.1:8000/docs` (Swagger) | `/redoc` (ReDoc)
> **OpenAPI Spec**: `http://127.0.0.1:8000/openapi.json`

---

## 🔐 Autenticación y perímetro

**Actual**: sin autenticación. La API está pensada para **un único usuario en
localhost** y por defecto escucha en `127.0.0.1`.

- No la expongas a Internet ni a una LAN no confiable con `--host 0.0.0.0`.
- CORS solo permite los orígenes del dev server de Vite (`5173`/`4173`); la UI
  servida por FastAPI es same-origin.
- El WebSocket rechaza orígenes remotos.
- Los errores 500 devuelven un mensaje genérico; el detalle queda en el log.
- Los tokens/claves se guardan en texto plano junto al usuario.

**Futuro**: JWT Bearer Token + rate limiting + despliegue detrás de reverse
proxy con TLS si se necesita multiusuario o LAN.

---

## 📋 Endpoints por Dominio

### Health & System

| Método | Endpoint | Descripción |
|--------|----------|-------------|
| `GET` | `/` | Info básica del sistema |
| `GET` | `/health` | Health check completo (Ollama, MCP, DB) |
| `GET` | `/health/ollama` | Health check solo Ollama |
| `GET` | `/health/mcp` | Health check servidores MCP |
| `GET` | `/stats` | Estadísticas globales del sistema (+ pool, scheduler, gauges) |
| `GET` | `/metrics` | Métricas Prometheus (text exposition) |

---

### Crew Pool (`/pool`) — Fase 2

| Método | Endpoint | Descripción |
|--------|----------|-------------|
| `POST` | `/pool/submit` | Encola crew (202) y retorna job_id |
| `GET` | `/pool/jobs` | Lista jobs (`?status=completed&limit=50`) |
| `GET` | `/pool/jobs/{job_id}` | Estado/resultado de un job |
| `POST` | `/pool/jobs/{job_id}/wait` | Long-poll hasta terminar (`?timeout=3600`) |
| `DELETE` | `/pool/jobs/{job_id}` | Cancela job (best-effort) |
| `GET` | `/pool/stats` | Stats del pool (max_concurrent, by_status) |

#### `POST /pool/submit`
```json
// Request
{"tema": "Arquitectura microservicios", "pipeline": "standard", "config": {"use_mcp": false}}

// Response 202
{
  "job_id": "7f3a2c1e",
  "tema": "Arquitectura microservicios",
  "pipeline": "standard",
  "status": "pending",
  "created_at": "2026-12-10T20:00:00"
}
```

**Agente `.md` como crew (1 agente)**:
```json
{
  "tema": "Prepara el acta de la última reunión",
  "pipeline": "custom_agent",
  "config": {
    "custom_agent_id": "custom:jefe-de-gabinete",
    "custom_model": "fast",
    "custom_tools": [],
    "verbose": false
  }
}
```
- `custom_agent_id` es obligatorio; el agente debe existir en `agents_custom/`.
- `custom_tools` ausente = usa las tools del `.md`; `[]` = sin tools.
- Al terminar (éxito o fallo), actualiza el `.md` con una entrada de bitácora (`channel=crew`) y los contadores.

**Límite de concurrencia**: `CREW_POOL_MAX_CONCURRENT` (default 2). Protege los 16GB de RAM cuando se ejecutan crews con llama3.2:3b en CPU.

---

### Schedules (`/schedules`) — Fase 2

| Método | Endpoint | Descripción |
|--------|----------|-------------|
| `POST` | `/schedules` | Programa crew (delay_seconds o run_at; opcional interval_seconds) |
| `GET` | `/schedules` | Lista programaciones (`?include_cancelled=true`) |
| `GET` | `/schedules/{schedule_id}` | Detalle |
| `DELETE` | `/schedules/{schedule_id}` | Cancela programación |

#### `POST /schedules`
```json
// One-shot: dentro de 60 segundos
{"tema": "Revisión diaria", "pipeline": "research_only", "delay_seconds": 60}

// Recurrente: cada 3600 segundos
{"tema": "Reporte horario", "pipeline": "research_only", "delay_seconds": 10, "interval_seconds": 3600}

// Fecha específica (UTC ISO 8601)
{"tema": "Reporte nocturno", "pipeline": "standard", "run_at": "2026-12-11T02:00:00Z"}
```

**Nota**: El scheduler requiere que la API esté corriendo con `SCHEDULER_ENABLED=true`. Los jobs disparados se encolan en el CrewPool (mismo límite de concurrencia).

---

### Métricas Prometheus (`GET /metrics`)

Métricas expuestas:

| Métrica | Tipo | Labels |
|---------|------|--------|
| `sistema_crews_total` | Counter | `status` (completed/failed) |
| `sistema_crew_duration_seconds` | Histogram | — |
| `sistema_agent_executions_total` | Counter | `agent`, `status` |
| `sistema_agent_duration_seconds` | Histogram | `agent` |
| `sistema_tool_calls_total` | Counter | `tool`, `status` |
| `sistema_llm_tokens_total` | Counter | `kind` (prompt/completion/total) |
| `sistema_mcp_calls_total` | Counter | `server`, `status` |
| `sistema_crews_active` | Gauge | — |
| `sistema_agents_active` | Gauge | — |

Se alimentan automáticamente vía suscripción al MessageBus (sin acoplar los crews a Prometheus). Ver `docs/observability.md` para dashboards Grafana y consultas PromQL.

#### `POST /schedules` con cron
```json
{"tema": "Reporte diario", "pipeline": "research_only", "cron": "0 9 * * 1-5", "max_retries": 2, "retry_backoff_seconds": 60, "priority": 5}
```
- `cron`: 5 campos UTC (`min hora día mes día_semana`, 0=Domingo); soporta `*`, `*/n`, `a-b`, listas.
- Recurrente por intervalo: `{"delay_seconds": 10, "interval_seconds": 3600}` (el siguiente run empieza al terminar el anterior → sin solapamiento).
- `max_retries` + `retry_backoff_seconds`: reintentos exponenciales (n, 2n, 4n...).

**Scrape config ejemplo** (`prometheus.yml`):
```yaml
scrape_configs:
  - job_name: sistema_agentes
    static_configs:
      - targets: ["localhost:8000"]
```

**Response `/health`**:
```json
{
  "status": "healthy|degraded",
  "ollama": {
    "fast": {"status": "healthy", "response_preview": "..."},
    "reasoning": {"status": "healthy", "response_preview": "..."},
    "code": {"status": "unhealthy", "error": "..."}
  },
  "mcp": {
    "filesystem": true,
    "git": false,
    "sqlite": true,
    "http": true
  },
  "database": {
    "total_crews": 10,
    "completed_crews": 8,
    "failed_crews": 0,
    "avg_duration_seconds": 45.2
  }
}
```

---

### Crews (`/crews`)

| Método | Endpoint | Descripción |
|--------|----------|-------------|
| `POST` | `/crews/run` | Ejecutar crew (async) |
| `POST` | `/crews/run/sync` | Ejecutar crew (sync, para testing) |
| `GET` | `/crews/presets` | Listar presets disponibles |
| `GET` | `/crews/presets/{name}` | Detalle de preset |
| `POST` | `/crews/custom` | Ejecutar crew desde config JSON |
| `GET` | `/crews/flows` | Listar flows disponibles |
| `GET` | `/crews/executions` | Historial de ejecuciones |
| `GET` | `/crews/executions/{crew_id}` | Detalle de ejecución |
| `DELETE` | `/crews/executions/{crew_id}` | Eliminar del historial |

#### `POST /crews/run`
```json
// Request
{
  "tema": "Arquitectura de microservicios con Python",
  "pipeline": "standard",
  "config": {
    "agent_models": {"investigador": "reasoning"},
    "use_mcp": true
  }
}

// Response (202 Accepted)
{
  "crew_id": "a1b2c3d4",
  "tema": "Arquitectura de microservicios con Python",
  "pipeline": "standard",
  "status": "running",
  "resultado": null,
  "metrics": null,
  "error": null
}
```

#### Pipeline de agentes `.md` (`custom_agent` / `custom_pipeline`)
```json
// Un agente
{
  "tema": "Prepara el acta de la reunión",
  "pipeline": "custom_agent",
  "config": {
    "custom_agent_id": "custom:redactor-de-actas",
    "custom_model": "fast",
    "custom_tools": []
  }
}

// Varios agentes encadenados por contexto
{
  "tema": "Analiza y redacta el informe",
  "pipeline": "custom_pipeline",
  "config": {
    "custom_pipeline": [
      {"agent_id": "custom:jefe-de-gabinete", "task": "Extrae decisiones y riesgos", "model": "reasoning"},
      {"agent_id": "custom:redactor-de-actas", "task": "Redacta el informe final", "model": "fast"}
    ]
  }
}
```
- Cada paso recibe como `context` las tareas anteriores; al terminar se actualiza la bitácora de cada `.md`.
- `custom_tools: []` desactiva tools para ese agente; si se omite, usa las del frontmatter.
- Validación: todos los `agent_id` deben existir en `agents_custom/`.

#### `GET /crews/executions?status=completed&limit=20&offset=0`
```json
{
  "crews": [
    {
      "crew_id": "a1b2c3d4",
      "tema": "Arquitectura microservicios",
      "status": "completed",
      "started_at": "2026-12-10T10:00:00",
      "completed_at": "2026-12-10T10:05:30",
      "duration_seconds": 330
    }
  ],
  "total": 15
}
```

#### `GET /crews/executions/{crew_id}`
```json
{
  "crew_id": "a1b2c3d4",
  "tema": "Arquitectura microservicios",
  "config": {"pipeline": "standard", "agent_models": {...}},
  "status": "completed",
  "result": "Markdown output...",
  "started_at": "2026-12-10T10:00:00",
  "completed_at": "2026-12-10T10:05:30",
  "duration_seconds": 330,
  "agents": [
    {
      "id": "uuid",
      "name": "investigador",
      "role": "Investigador Técnico Senior",
      "task": "Investigar arquitectura...",
      "status": "completed",
      "input": {"tema": "..."},
      "output": "Hallazgos...",
      "duration_seconds": 120,
      "tokens": 2500,
      "model": "reasoning"
    }
  ]
}
```

---

### Agents (`/agents`)

| Método | Endpoint | Descripción |
|--------|----------|-------------|
| `GET` | `/agents/types` | Catálogo de tipos de agentes (templates) |
| `GET` | `/agents/types/{type}` | Detalle de tipo |
| `POST` | `/agents/instances` | Crear instancia de agente |
| `GET` | `/agents/instances` | Listar instancias creadas |
| `GET` | `/agents/instances/{id}` | Detalle de instancia |
| `DELETE` | `/agents/instances/{id}` | Eliminar instancia |
| `POST` | `/agents/instances/{id}/tools` | Añadir tool a instancia |
| `GET` | `/agents/registry/stats` | Stats del registry |

#### `GET /agents/types`
```json
{
  "investigador": {
    "key": "investigador",
    "name": "Investigador Técnico Senior",
    "role": "Investigador Técnico Senior",
    "description": "Especialista en research técnico...",
    "tags": ["research", "analysis", "fact-checking"],
    "default_model": "reasoning",
    "default_tools": ["filesystem", "http", "git"]
  }
}
```

#### `POST /agents/instances`
```json
// Request
{
  "agent_type": "investigador",
  "instance_id": "mi_investigador_1",
  "model": "reasoning",
  "tools": ["filesystem", "http"],
  "config_overrides": {"max_iter": 3}
}

// Response
{
  "instance_id": "mi_investigador_1",
  "agent_type": "investigador",
  "role": "Investigador Técnico Senior",
  "model": "reasoning",
  "tools": ["read_file", "list_files", "http_get"],
  "config": {"modelo": "reasoning", "herramientas": [...]}
}
```

---

### Agentes personalizados (`.md`) y Chat

Los agentes personalizados viven en `agents_custom/<slug>.md` (frontmatter YAML + secciones de perfil). Se crean desde **nombre + contexto**; el LLM configurado redacta la configuración. El `.md` es un **perfil vivo**: se actualiza con cada respuesta del chat.

| Método | Endpoint | Descripción |
|--------|----------|-------------|
| `GET` | `/agents/custom` | Lista agentes personalizados (incluye interacciones/aprendizajes) |
| `POST` | `/agents/custom` | Crea agente desde `name` + `context` (201); `use_ai=false` usa plantilla determinista |
| `GET` | `/agents/custom/{agent_id}` | Detalle + `.md` completo |
| `PUT` | `/agents/custom/{agent_id}` | Guarda `.md` editado (valida frontmatter) |
| `DELETE` | `/agents/custom/{agent_id}` | Elimina el `.md` y su conversación |
| `POST` | `/agents/custom/{agent_id}/consolidate` | Destila la `# Bitácora` en `# Conocimiento` con el LLM |
| `GET` | `/agents/chat/{agent_id}` | Historial persistido (`custom:<slug>` o `builtin:<key>`) |
| `POST` | `/agents/chat` | Envía mensaje; responde el agente o los mencionados con `mentions` |
| `DELETE` | `/agents/chat/{agent_id}` | Borra el historial de conversación |

#### `POST /agents/custom`
```json
// Request
{
  "name": "Redactor de Actas",
  "context": "Convierte notas de reunión en actas: decisiones, responsables, fechas y próximos pasos.",
  "model": "fast",
  "use_ai": true
}

// Response 201 (extracto)
{
  "id": "custom:redactor-de-actas",
  "agent_id": "redactor-de-actas",
  "name": "Redactor de Actas",
  "role": "Secretario de reuniones",
  "model": "fast",
  "tools": [],
  "tags": ["documentación", "reuniones"],
  "md": "---\nname: redactor-de-actas\nrole: Secretario de reuniones\n..."
}
```

> La generación con IA es bloqueante (CPU): `fast` tarda ≈30–60s; si el LLM falla se usa una plantilla válida y editable. `display_name` conserva el nombre humano y `name` es el slug del archivo.

#### `POST /agents/chat`
```json
// Request
{
  "agent_id": "custom:redactor-de-actas",
  "message": "Resume estas notas: ...",
  "model": "fast",
  "temperature": 0.5,
  "max_tokens": 900
}

// Response 200
{
  "reply": "...",
  "model": "fast",
  "agent_id": "custom:redactor-de-actas",
  "duration_seconds": 27.8,
  "activity_updated": true,
  "messages": [
    {"role": "user", "content": "Resume estas notas: ...", "timestamp": "..."},
    {"role": "assistant", "content": "...", "timestamp": "...", "model": "fast", "duration_seconds": 27.8}
  ]
}
```

#### Llamadas directas con `@`
```json
// Request: el mensaje va SOLO al asistente mencionado
{
  "agent_id": "custom:jefe-de-gabinete",
  "message": "@Redactor de Actas revisa estas notas y prepara el acta",
  "mentions": ["custom:redactor-de-actas"],
  "model": "slot:reasoning",
  "temperature": 0.2,
  "max_tokens": 900
}

// Response 200
{
  "reply": "Acta lista...",
  "model": "openai/deepseek-v4.1-flash",
  "agent_id": "custom:jefe-de-gabinete",
  "duration_seconds": 5.0,
  "direct_replies": [
    {
      "agent_id": "custom:redactor-de-actas",
      "agent_name": "Redactor de Actas",
      "reply": "Acta lista...",
      "model": "openai/deepseek-v4.1-flash",
      "duration_seconds": 5.0,
      "call_id": "call-ab12cd34"
    }
  ],
  "messages": [
    {"role": "user", "content": "@Redactor de Actas revisa..."},
    {"role": "assistant", "content": "Acta lista...", "agent_id": "custom:redactor-de-actas", "agent_name": "Redactor de Actas", "direct_call": true}
  ]
}
```
- `mentions` contiene IDs (`custom:<slug>` o `builtin:<key>`). Si se omite, el backend intenta resolver `@Nombre`/`@slug` del texto.
- Si hay menciones válidas, **no responde el agente actual**: se llama directamente a los mencionados.
- El destino recibe el contexto de los últimos mensajes del chat de origen y su propio historial; usa **su propio modelo/slot** configurado en su `.md`, no el modelo del chat de origen.
- La llamada y la respuesta se guardan en ambos historiales.
- Se publican `agent.call.started`, `agent.call.completed` y `agent.call.failed` en el MessageBus/WebSocket.

#### Modelos de imagen y vídeo
```json
{
  "agent_id": "custom:jefe-de-gabinete",
  "message": "Una ilustración de un gato astronauta",
  "model": "openai:dall-e-3",
  "media_size": "1024x1024",
  "media_count": 1,
  "media_duration": 5
}
```

La respuesta conserva `reply` (texto/caption) y añade:

```json
{
  "content_blocks": [
    {"type": "text", "text": "Imagen generada con dall-e-3."},
    {"type": "image", "url": "/media/202612/abc.png", "mime": "image/png", "width": 1024, "height": 1024, "size_bytes": 123456}
  ],
  "modality": "image",
  "messages": [
    {"role": "assistant", "content": "Imagen generada...", "content_blocks": [...], "modality": "image"}
  ]
}
```

- Modalidades detectadas: `chat`, `image`, `video`, `audio`, `embedding`; el chat enruta imágenes/vídeos al adaptador de media.
- Imágenes: `POST {base}/images/generations` (`data[].url` o `data[].b64_json`).
- Vídeo: `POST {base}/videos` o endpoint configurado; si devuelve `id/status`, se hace polling hasta completar.
- La media se copia a `MEDIA_DIR` (`data/media` por defecto) y se sirve en `/media/...`; también se aceptan URLs/base64 devueltas por el modelo.
- Los endpoints se pueden ajustar por proveedor en Configuración → Conexiones → **Endpoints de imagen / vídeo**.

El historial se limita a los últimos 16 mensajes enviados al LLM y a 200 persistidos. Los agentes de sistema usan `builtin:<key>` (p. ej. `builtin:investigador`).

**Perfil vivo (automático)**: tras una respuesta exitosa, el `.md` suma `interactions`, actualiza `last_used`/`last_channel` y añade una entrada a `# Bitácora` (máx. 12). Si `auto_learn: true` y `interactions % 5 == 0`, se lanza una consolidación en segundo plano que destila la bitácora en `# Conocimiento` (máx. 30 viñetas). El endpoint manual permite forzarla y responde con el detalle actualizado.

#### `POST /agents/custom/{agent_id}/consolidate`
```json
// Request (modelo opcional; por defecto el del agente)
{"model": "fast"}

// Response 200: mismo formato que GET /agents/custom/{agent_id}
{
  "agent_id": "jefe-de-gabinete",
  "knowledge_count": 7,
  "knowledge_updated_at": "2026-12-11T05:55:52Z",
  "body": "... # Conocimiento ...",
  "md": "---\nname: jefe-de-gabinete\n..."
}
```

---

### LLM Providers (`/llm`)

| Método | Endpoint | Descripción |
|--------|----------|-------------|
| `GET` | `/llm/config` | Perfiles `fast/reasoning/code/embedding` + conexiones y endpoints de media; claves enmascaradas |
| `GET` | `/llm/providers` | Presets: Ollama, OpenAI, Anthropic, NVIDIA NIM, OpenCode Go, custom |
| `GET` | `/llm/models` | Catálogo: slots + locales + proveedores; cada modelo incluye `kind` (`chat/image/video`) |
| `GET` | `/media/{path}` | Sirve imágenes/vídeos generados desde `MEDIA_DIR` |
| `PUT` | `/llm/config` | Guarda perfiles y/o conexiones; limpia el cache |
| `POST` | `/llm/test` | Prueba conexión real con un modelo sin guardar |
| `POST` | `/llm/reset` | Restaura Ollama local y borra claves guardadas |
| `GET` | `/llm/health` | Estado de los slots configurados |

#### `PUT /llm/config`
```json
{
  "connections": {
    "opencode": {
      "base_url": "https://opencode.ai/inference/go/openai/v1",
      "api_key": "oc_sk_..."
    },
    "nvidia": {
      "base_url": "https://integrate.api.nvidia.com/v1",
      "api_key": "nvapi-..."
    }
  },
  "profiles": {
    "reasoning": {
      "provider": "opencode",
      "model": "deepseek-v4.1-flash",
      "temperature": 0.3,
      "max_tokens": 4096,
      "timeout": 180
    }
  }
}
```
- Las conexiones se guardan en `data/llm_connections.json`; los slots en `data/llm_config.json`.
- Si `api_key` se omite o va vacío, se conserva la guardada; `clear_key: true` la borra.
- Las conexiones también se alimentan de `OPENAI_API_KEY`, `ANTHROPIC_API_KEY`, `NVIDIA_API_KEY`, `OPENCODE_API_KEY` o `CUSTOM_LLM_API_KEY`.
- La respuesta nunca incluye la key completa: `api_key_set` + `api_key_hint`.

#### `GET /llm/models`
```json
{
  "slots": [
    {"id": "slot:reasoning", "slot": "reasoning", "provider": "opencode", "model": "deepseek-v4.1-flash"}
  ],
  "providers": [
    {"id": "ollama", "label": "Ollama local", "models": [{"id": "ollama:llama3.2:3b", "model": "llama3.2:3b"}]},
    {"id": "opencode", "label": "OpenCode Go / compatible", "models": [{"id": "opencode:kimi-k3", "model": "kimi-k3"}]}
  ]
}
```
- El chat acepta `model: "reasoning"`, `"slot:reasoning"` o `"opencode:kimi-k3"`.
- Si el modelo razonador agota `max_tokens` antes de escribir contenido, el backend reintenta con más presupuesto y, si aún falla, devuelve un error accionable en lugar de “respuesta vacía”.

#### `POST /llm/test`
```json
// Request
{"slot": "fast", "provider": "openai", "model": "gpt-4o-mini", "api_key": "sk-..."}
// Response 200
{"ok": true, "provider": "openai", "model": "openai/gpt-4o-mini", "latency_seconds": 1.2, "reply": "OK"}
```

> Las claves se guardan en `data/llm_config.json` (local). También se leen de `OPENAI_API_KEY`, `ANTHROPIC_API_KEY`, `NVIDIA_API_KEY`, `OPENCODE_API_KEY` o `CUSTOM_LLM_API_KEY`.

---

### Tasks (`/tasks`)

| Método | Endpoint | Descripción |
|--------|----------|-------------|
| `GET` | `/tasks/specs` | Lista TaskSpecs base |
| `GET` | `/tasks/specs/{name}` | Detalle TaskSpec |
| `GET` | `/tasks/pipelines` | Lista pipelines |
| `GET` | `/tasks/pipelines/{name}` | Detalle pipeline |
| `POST` | `/tasks/pipelines` | Registrar pipeline custom |
| `GET` | `/tasks/pipeline-specs` | PipelineSpecs completos (para UI) |
| `GET` | `/tasks/pipeline-specs/{name}` | PipelineSpec detallado |
| `GET` | `/tasks/enums` | Valores de enums (status, priority, format) |

#### `GET /tasks/pipeline-specs`
```json
{
  "standard": {
    "name": "standard",
    "description": "Pipeline estándar...",
    "version": "1.0.0",
    "tasks": [
      {
        "name": "investigar",
        "description": "Analiza los requisitos...",
        "expected_output": "Lista estructurada...",
        "agent_role": "Investigador Técnico Senior",
        "agent_name": "investigador",
        "context_tasks": [],
        "priority": "HIGH",
        "timeout_seconds": 300,
        "output_format": "MARKDOWN",
        "output_file": "outputs/investigacion_{tema}.md",
        "tags": ["research", "analysis", "phase-1"]
      }
    ],
    "default_agent_model": "reasoning",
    "max_parallel_tasks": 1,
    "fail_fast": true,
    "memory_enabled": true,
    "tags": ["standard", "production-ready"]
  }
}
```

#### `GET /tasks/enums`
```json
{
  "task_status": ["pending", "running", "completed", "failed", "skipped"],
  "task_priority": ["LOW", "NORMAL", "HIGH", "CRITICAL"],
  "output_format": ["MARKDOWN", "JSON", "YAML", "PYTHON", "TEXT", "MERMAID", "OPENAPI"]
}
```

---

### MCP (`/mcp`)

| Método | Endpoint | Descripción |
|--------|----------|-------------|
| `GET` | `/mcp/runtime` | Node/npx, plataforma y ruta de `mcp_servers.json` |
| `GET` | `/mcp/servers` | Lista servidores (secretos enmascarados) |
| `GET` | `/mcp/servers/{name}` | Config de servidor |
| `POST` | `/mcp/servers` | Registrar/actualizar y persistir |
| `PUT` | `/mcp/servers/{name}` | Actualizar servidor existente |
| `DELETE` | `/mcp/servers/{name}` | Desregistrar y borrar |
| `POST` | `/mcp/servers/{name}/start` | Handshake + descubrir tools |
| `POST` | `/mcp/servers/{name}/stop` | Detener servidor |
| `POST` | `/mcp/servers/{name}/restart` | Reiniciar |
| `GET` | `/mcp/health` | Estado actual (no arranca servidores) |
| `GET` | `/mcp/tools?start=false` | Tools descubiertas (por servidor) |
| `GET` | `/mcp/tools/flat?start=false` | Lista plana de tools |
| `GET` | `/mcp/tools/{server}/{tool}` | Spec de tool |
| `POST` | `/mcp/tools/call` | Llamar tool directamente |
| `POST` | `/mcp/discover?server=...&force=true` | Forzar descubrimiento/arranque |
| `GET` | `/mcp/tools/crewai/{server}` | Tools CrewAI listas para usar |

#### `POST /mcp/servers`
```json
{
  "name": "drive",
  "transport": "http",
  "url": "https://mcp.ejemplo.com/mcp",
  "headers": {"Authorization": "Bearer ..."},
  "env": {},
  "enabled": true,
  "auto_start": true,
  "timeout": 30
}
```
- `transport`: `stdio`, `http` (Streamable HTTP) o `sse`.
- En `stdio`, `command` + `args` (ej. `npx -y @modelcontextprotocol/server-filesystem .`).
- Los valores de `env`/`headers` con `KEY/TOKEN/SECRET/AUTH` se devuelven como `••••••••`; al reenviar el valor enmascarado se conserva el secreto.
- Persistencia en `data/mcp_servers.json`. Los servidores creados aquí con `auto_start=true` arrancan con la API; los de `.env` respetan `MCP_AUTO_START`.

#### `POST /mcp/tools/call`
```json
// Request
{
  "server": "filesystem",
  "tool": "read_file",
  "arguments": {"path": "README.md"}
}

// Response
{
  "server": "filesystem",
  "tool": "read_file",
  "result": "# Sistema Multi-Agente...\n..."
}
```

---

### Conexiones externas (`/connections`)

| Método | Endpoint | Descripción |
|--------|----------|-------------|
| `GET` | `/connections` | Conexiones públicas (tokens enmascarados) + presets |
| `GET` | `/connections/services` | Presets de Drive/Figma/Canva/custom |
| `PUT` | `/connections/{service}` | Guardar base URL, token, test path y enabled |
| `DELETE` | `/connections/{service}` | Restablecer y borrar token |
| `POST` | `/connections/{service}/test` | Prueba real GET con el token guardado |

#### `PUT /connections/{service}`
```json
{
  "base_url": "https://api.figma.com/v1",
  "api_key": "figd_...",
  "enabled": true,
  "test_path": "/me",
  "clear_key": false
}
```
- `service`: `google_drive`, `figma`, `canva` o `custom`.
- El token se guarda en `data/service_connections.json`; la API solo devuelve `api_key_set` + `api_key_hint`.
- `enabled=true` exige token; para guardar primero sin token deja `enabled=false`.
- Tools disponibles: `drive_list_files`, `drive_get_file`, `figma_get_file`, `figma_list_comments`, `canva_list_designs`, `canva_get_design`, `service_request` (solo GET) y `service_connections`.
- OAuth2 con redirect/refresh automático aún no está implementado; usa un access token vigente o una API key.

---

### WebSocket (`/ws/{client_id}`)

**Conexión**: `ws://127.0.0.1:8000/ws/my_client`

#### Protocolo Cliente → Servidor
```json
// Suscribirse a topics
{"action": "subscribe", "topics": ["crew.*", "agent.*", "tool.*"]}

// Desuscribirse
{"action": "unsubscribe", "topics": ["crew.*"]}

// Ping
{"action": "ping"}

// Snapshot estado
{"action": "get_status"}
```

#### Protocolo Servidor → Cliente
```json
// Bienvenida
{"type": "welcome", "client_id": "my_client", "server_time": 1234567890.123}

// Confirmación suscripción
{"type": "subscribed", "topics": ["crew.*", "agent.*"]}

// Evento del sistema
{
  "type": "event",
  "topic": "crew.started",
  "payload": {"crew_id": "abc123", "tema": "Test"},
  "event_id": "evt_001",
  "timestamp": "2026-12-10T10:00:00",
  "source": "crew_flow",
  "correlation_id": "corr_abc123"
}

// Pong
{"type": "pong", "timestamp": 1234567890.456}

// Error
{"type": "error", "message": "Acción desconocida: foo"}

// Status snapshot
{"type": "status", "stats": {...}, "connections": 3}
```

#### Topics Disponibles
| Categoría | Topics |
|-----------|--------|
| Crew | `crew.started`, `crew.running`, `crew.completed`, `crew.failed`, `crew.step.started`, `crew.step.completed` |
| Agent | `agent.started`, `agent.completed`, `agent.error` |
| Task | `task.started`, `task.completed`, `task.failed` |
| Tool | `tool.called`, `tool.completed`, `tool.error` |
| MCP | `mcp.connected`, `mcp.disconnected`, `mcp.tools.discovered` |
| Llamadas directas | `agent.call.started`, `agent.call.completed`, `agent.call.failed` |
| System | `system.health_check`, `system.shutdown` |
| Wildcard | `*` (todos los eventos) |

---

## 📝 Schemas Comunes

### CrewRunRequest
```json
{
  "tema": "string (1-500 chars)",
  "pipeline": "string (default: standard)",
  "config": {
    "agent_models": {"investigador": "reasoning"},
    "agent_tools": {"investigador": ["filesystem", "http"]},
    "use_mcp": true,
    "max_rpm": 10,
    "memory_enabled": true
  }
}
```

### CrewRunResponse
```json
{
  "crew_id": "string",
  "tema": "string",
  "pipeline": "string",
  "status": "running|completed|failed",
  "resultado": "string|null",
  "metrics": {
    "duration_seconds": 120,
    "agents_used": ["investigador", "redactor"],
    "tasks_completed": 3
  } | null,
  "error": "string|null"
}
```

### Error Response (estándar)
```json
{
  "detail": "Error message",
  "error_code": "VALIDATION_ERROR|NOT_FOUND|INTERNAL_ERROR",
  "details": {}
}
```

---

## 🚀 Ejemplos de Uso

### Ejecutar Crew Completo (cURL)
```bash
# Async (recomendado)
curl -X POST http://127.0.0.1:8000/crews/run \
  -H "Content-Type: application/json" \
  -d '{"tema": "Sistema de pagos", "pipeline": "full"}'

# Sync (testing)
curl -X POST http://127.0.0.1:8000/crews/run/sync \
  -H "Content-Type: application/json" \
  -d '{"tema": "Test rápido", "pipeline": "research_only"}'
```

### Python Client
```python
import httpx
import asyncio

async def run_crew(tema: str, pipeline: str = "standard"):
    async with httpx.AsyncClient() as client:
        # Ejecutar
        resp = await client.post(
            "http://127.0.0.1:8000/crews/run",
            json={"tema": tema, "pipeline": pipeline}
        )
        crew_id = resp.json()["crew_id"]
        
        # Polling hasta completado
        while True:
            await asyncio.sleep(2)
            status = await client.get(f"http://127.0.0.1:8000/crews/executions/{crew_id}")
            data = status.json()
            if data["status"] in ("completed", "failed"):
                return data
```

### WebSocket Client (JavaScript)
```javascript
const ws = new WebSocket("ws://127.0.0.1:8000/ws/my_client");

ws.onopen = () => {
  ws.send(JSON.stringify({
    action: "subscribe",
    topics: ["crew.*", "agent.*", "task.*"]
  }));
};

ws.onmessage = (event) => {
  const msg = JSON.parse(event.data);
  if (msg.type === "event") {
    console.log(`[${msg.topic}]`, msg.payload);
  }
};
```

---

## ⚡ Rate Limiting & Cuotas

**Actual**: Sin límites (localhost)
**Recomendado Producción**:
- 10 req/s por IP (token bucket)
- 100 crews/hora por usuario
- WebSocket: max 10 conexiones por cliente

---

## 🔄 Versioning

| Versión | Fecha | Cambios |
|---------|-------|---------|
| v1.0 | 2026-12-10 | API inicial: crews, agents, tasks, mcp, ws |

---

## 🔗 Enlaces Relacionados

- Swagger UI: `http://127.0.0.1:8000/docs`
- ReDoc: `http://127.0.0.1:8000/redoc`
- OpenAPI JSON: `http://127.0.0.1:8000/openapi.json`
- WebSocket Test: `ws://127.0.0.1:8000/ws/test_client`