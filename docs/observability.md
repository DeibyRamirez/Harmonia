# Observability.md - Métricas, Logs y Dashboards

> **Fase 2**: Prometheus `/metrics`, logging JSON con `correlation_id`, dashboards Grafana.

---

## 📊 Métricas Prometheus

Endpoint: `GET http://127.0.0.1:8000/metrics` (requiere API corriendo).

> **Docker:** si usas `deploy/observability/docker-compose.yml`, Prometheus
> corre en un contenedor y necesita alcanzar el host. Arranca la API con
> `API_HOST=0.0.0.0` (o `python main.py api --host 0.0.0.0`) solo mientras uses
> el stack de observabilidad y en una red de confianza; por defecto la API
> escucha en `127.0.0.1`.

| Métrica | Tipo | Labels | Origen del evento |
|---------|------|--------|-------------------|
| `sistema_crews_total` | Counter | `status` (completed/failed) | `crew.completed`, `crew.failed` |
| `sistema_crew_duration_seconds` | Histogram | — | `crew.completed` (`duration_seconds`) |
| `sistema_agent_executions_total` | Counter | `agent`, `status` | `agent.completed`, `agent.error` |
| `sistema_agent_duration_seconds` | Histogram | `agent` | `agent.completed` |
| `sistema_tool_calls_total` | Counter | `tool`, `status` | `tool.completed`, `tool.error` |
| `sistema_llm_tokens_total` | Counter | `kind` (prompt/completion/total) | `llm.tokens.used` (emitido por CrewFlow) |
| `sistema_mcp_calls_total` | Counter | `server`, `status` | `mcp.tool.called` (emitido por MCPClient) |
| `sistema_crews_active` | Gauge | — | `crew.started` / `crew.completed|failed` |
| `sistema_agents_active` | Gauge | — | `agent.started` / `agent.completed|error` |

**Diseño**: `MetricsCollector` se suscribe al `MessageBus`; ningún crew/tool conoce
Prometheus (bajo acoplamiento, Open/Closed).

### Ejemplo de consultas (PromQL)

```promql
# Crews completados por hora
sum(increase(sistema_crews_total{status="completed"}[1h]))

# p95 de duración de crews
histogram_quantile(0.95, sum by (le) (rate(sistema_crew_duration_seconds_bucket[5m])))

# Tokens/minuto
sum(rate(sistema_llm_tokens_total[1m])) * 60

# Tools más usadas
topk(5, sum by (tool) (increase(sistema_tool_calls_total[24h])))
```

---

## 📈 Stack Prometheus + Grafana (Docker)

Artefactos listos en `deploy/observability/`:

```
deploy/observability/
├── docker-compose.yml          # Prometheus :9090 + Grafana :3000
├── prometheus.yml              # scrape host.docker.internal:8000/metrics
└── grafana/
    ├── provisioning/
    │   ├── datasources/prometheus.yml
    │   └── dashboards/dashboards.yml
    └── dashboards/sistema_agentes.json   # 8 paneles listos
```

**Arrancar**:

```bash
# 1. API del sistema
python main.py api

# 2. Stack de observabilidad
cd deploy/observability
docker compose up -d
```

- Prometheus: http://localhost:9090
- Grafana: http://localhost:3000 (admin/admin) → dashboard "Sistema Multi-Agente Local" (auto-provisionado)

> Sin Docker: instala Prometheus nativo y apunta el scrape a `localhost:8000`.

---

## 📝 Logging estructurado

Configuración en `.env`:

```bash
LOG_LEVEL=INFO
LOG_FORMAT=text   # text | json
```

- `text`: formato legible con colores (CLI).
- `json`: una línea JSON por log, ideal para Loki/ELK:

```json
{"text": "Crew c91da05b completed in 248.7s: completed", "record": {"level": {"name": "INFO"}, "time": {"repr": "..."}, "extra": {"correlation_id": "c91da05b"}}}
```

### correlation_id

`src/core/logging.py` implementa un `ContextVar` inyectado en cada record:

- `CrewFlow.kickoff()` abre `correlation_scope(self.crew_id)` → **todos** los logs
  de la ejecución (incluidos los de tools dentro del crew) llevan el mismo id.
- Uso manual:

```python
from src.core.logging import correlation_scope, get_correlation_id

with correlation_scope("mi-operacion-123"):
    logger.info("esto lleva correlation_id=mi-operacion-123")
```

El mismo id se persiste en `SystemEvent.correlation_id` cuando se usa el MessageBus
con `correlation_id=...`.

---

## 🔭 Health & Stats

| Endpoint | Uso |
|----------|-----|
| `GET /health` | Ollama + MCP + BD |
| `GET /stats` | BD + pool + scheduler + gauges live |
| `GET /pool/stats` | cola, jobs por estado |
| `GET /metrics` | Prometheus text exposition |
