# Config.md - Configuración del Sistema

> **Fuente**: `.env` + `src/config/settings.py` (Pydantic Settings)
> **Validación**: Automática al inicio, tipada, con valores por defecto

---

## 📁 Archivos de Configuración

| Archivo | Propósito | Prioridad |
|---------|-----------|-----------|
| `.env` | Configuración actual (no commitear) | Alta |
| `.env.example` | Template para nuevos entornos | Media |
| `data/llm_config.json` | Proveedores/modelos/API keys guardados desde la UI | Máxima (runtime) |
| `src/config/settings.py` | Definición, validación, computed properties | Código |

---

## 🔧 Variables de Entorno (.env)

### Ollama Configuration
```bash
# URL base del servidor Ollama
OLLAMA_BASE_URL=http://localhost:11434

# Modelos por tipo de tarea (formato: ollama/<modelo>)
OLLAMA_FAST_MODEL=ollama/llama3.2:3b          # Clasificación, extracción, formateo
OLLAMA_REASONING_MODEL=ollama/llama3:8b       # Análisis, planificación, decisiones
OLLAMA_CODE_MODEL=ollama/codellama:7b         # Generación/revisión código
OLLAMA_EMBEDDING_MODEL=ollama/nomic-embed-text # Memoria semántica, búsqueda vectorial

# Timeouts por modelo (segundos)
OLLAMA_TIMEOUT_FAST=60
OLLAMA_TIMEOUT_REASONING=180
OLLAMA_TIMEOUT_CODE=300
```

### Cloud LLM Providers (opcional)
```bash
# API keys de proveedores cloud. También se configuran desde la UI
# (Configuración), que guarda en data/llm_config.json.
OPENAI_API_KEY=
ANTHROPIC_API_KEY=
NVIDIA_API_KEY=
OPENCODE_API_KEY=
CUSTOM_LLM_API_KEY=
```

Cada slot (`fast`, `reasoning`, `code`, `embedding`) apunta a un proveedor:
`ollama`, `openai`, `anthropic`, `nvidia`, `opencode` o `custom`
(OpenAI-compatible). La configuración guardada desde la UI tiene prioridad
sobre las variables de entorno y se aplica tras `LLMConfig.clear_cache()`.

**OpenCode Go**: Base URL `https://opencode.ai/inference/go/openai/v1`, modelo
sin prefijo (`kimi-k3`). El backend añade `x-opencode-session` y el prefijo
`openai/` de LiteLLM. Para pay-as-you-go: `https://opencode.ai/inference/openai/v1`.

**NVIDIA NIM**: Base URL `https://integrate.api.nvidia.com/v1`, modelo
`meta/llama-3.3-70b-instruct` (o cualquier ID de build.nvidia.com).


### API Server
```bash
# 127.0.0.1 = solo tu equipo (por defecto y recomendado).
# Usa 0.0.0.0 solo para LAN/Docker: la API no tiene autenticación.
API_HOST=127.0.0.1
API_PORT=8000
API_RELOAD=false
```

### Database
```bash
# SQLAlchemy async URL (SQLite local)
DATABASE_URL=sqlite+aiosqlite:///./data/sistema_agentes.db

# Para PostgreSQL futuro:
# DATABASE_URL=postgresql+asyncpg://user:pass@localhost:5432/sistema_agentes

# Memoria de conversaciones por agente (SQLite local).
# Los JSON antiguos de data/chats/ se migran automáticamente.
CHAT_DB_PATH=./data/chat_memory.db
```

**Migraciones** (Alembic, soporta async):
```bash
python main.py db current            # revisión actual
python main.py db upgrade            # aplicar pendientes
python main.py db revision -m "x"    # autogenerar desde modelos
python main.py db stamp <rev>        # marcar sin ejecutar
python main.py db archive --days 30  # archivar completadas antiguas a JSONL
```

**Soft delete**: `DELETE /crews/executions/{crew_id}` marca `deleted_at` (recuperable);
las listas lo excluyen por default (`include_deleted=true` para verlas).

### Logging
```bash
LOG_LEVEL=INFO                    # DEBUG, INFO, WARNING, ERROR, CRITICAL
LOG_FORMAT=json                   # json | text
```

### MCP Servers (Feature Flags — opt-in)
> Requiere Node.js + `npx`. Dejar `false` si no está instalado.

```bash
MCP_FILESYSTEM_ENABLED=false
MCP_FILESYSTEM_PATH=.

MCP_GIT_ENABLED=false
MCP_GIT_REPO_PATH=.

MCP_SQLITE_ENABLED=false
MCP_SQLITE_DB_PATH=./data/sistema_agentes.db

MCP_HTTP_ENABLED=false
MCP_DOCKER_ENABLED=false

# Iniciar MCP automáticamente al arrancar la API
MCP_AUTO_START=false

# Servidores creados desde la UI (se pueden añadir/editar en /ui/#/mcp)
MCP_SERVERS_PATH=./data/mcp_servers.json
```

- La UI permite servidores **stdio**, **Streamable HTTP** y **SSE**; los de UI con `auto_start=true` arrancan aunque `MCP_AUTO_START=false`.
- Los secretos de `env`/`headers` se enmascaran en la API y se conservan si no se cambian.

### Conexiones externas (Drive/Figma/Canva)

```bash
# Ruta opcional; por defecto data/service_connections.json
SERVICE_CONNECTIONS_PATH=./data/service_connections.json
```

- Los tokens se guardan localmente y nunca se devuelven completos al navegador.
- Tools de solo lectura: `drive_list_files`, `drive_get_file`, `figma_get_file`, `figma_list_comments`, `canva_list_designs`, `canva_get_design`, `service_request`.
- Para usarlas en un agente `.md`, añádelas a `tools` en el frontmatter y activa **Usar tools del perfil** al ejecutar el crew.

### Media generada (imagen/vídeo)

```bash
# Directorio local; en el futuro ejecutable de escritorio: ./media
MEDIA_DIR=./data/media
MAX_MEDIA_MB=200
```

- Las imágenes/vídeos generados se copian a `MEDIA_DIR` y se sirven en `/media/...`.
- Los endpoints por proveedor se configuran en **Configuración → Conexiones de proveedores → Endpoints de imagen/vídeo** (`/images/generations`, `/videos`).
- El límite `MAX_MEDIA_MB` protege contra respuestas enormes.

### CrewAI Settings
```bash
# Memoria ChromaDB: requiere CHROMA_OPENAI_API_KEY aunque uses Ollama.
# Alternativa local: memoria de largo plazo en SQLite (AgentMemory).
CREW_MEMORY_ENABLED=false
CREW_CACHE_ENABLED=true
CREW_MAX_RPM=10
CREW_VERBOSE=true
```

### Crew Pool & Scheduler (Fase 2)
```bash
# Máximo de crews simultáneos. Bajar a 1 en máquinas con <16GB RAM.
CREW_POOL_MAX_CONCURRENT=2

# Scheduler in-process (one-shot + recurrente)
SCHEDULER_ENABLED=true
SCHEDULER_POLL_SECONDS=1.0
```

---

## 🎯 Modelos Ollama Recomendados

| Key | Modelo | Tamaño | Uso | RAM Mínima |
|-----|--------|--------|-----|------------|
| `fast` | `llama3.2:3b` | ~2 GB | Clasificación, extracción, formateo simple | 4 GB |
| `reasoning` | `llama3:8b` | ~4.7 GB | Análisis, planificación, redacción, arquitectura | 8 GB |
| `code` | `codellama:7b` | ~3.8 GB | Generación código, revisión, refactor | 8 GB |
| `embedding` | `nomic-embed-text` | ~274 MB | Embeddings para memoria semántica | 2 GB |

**Estado actual de esta máquina (Ryzen 5 3500U / 16GB)**:
- ✅ `llama3.2:3b` — **todos los roles apuntan aquí** (razonable en CPU; tarda ~2-5 min por tarea)
- ✅ `llama3:latest` (8B) — disponible como reasoning alternativo (más lento en CPU)
- ⏳ `codellama:7b` y `nomic-embed-text` — pendientes de descargar

**Descargar**:
```bash
ollama pull llama3.2:3b
ollama pull llama3:8b
ollama pull codellama:7b
ollama pull nomic-embed-text
```

> 💡 **Tip CPU**: con `llama3.2:3b` en CPU, cada llamada LLM puede tardar 1-5 min. Usa `--pipeline research_only` para pruebas rápidas y deja `CREW_POOL_MAX_CONCURRENT=1` si notas swapping.

**Verificar**:
```bash
ollama list
```

---

## ⚙️ Configuración Avanzada (settings.py)

### Clase Settings (Pydantic Settings)
```python
class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        case_sensitive=False,
        extra="ignore",
    )
    
    # Propiedades computadas (directorios auto-creados)
    @property
    def data_dir(self) -> Path:
        path = Path("./data")
        path.mkdir(parents=True, exist_ok=True)
        return path
    
    @property
    def outputs_dir(self) -> Path:
        path = Path("./outputs")
        path.mkdir(parents=True, exist_ok=True)
        return path
    
    @property
    def logs_dir(self) -> Path:
        path = Path("./logs")
        path.mkdir(parents=True, exist_ok=True)
        return path
```

### Validaciones Automáticas
```python
@field_validator("ollama_base_url")
def validate_ollama_url(cls, v: str) -> str:
    if not v.startswith(("http://", "https://")):
        raise ValueError("OLLAMA_BASE_URL debe empezar con http:// o https://")
    return v.rstrip("/")

@field_validator("database_url")
def validate_database_url(cls, v: str) -> str:
    if v.startswith("sqlite") and "///" in v:
        db_path = v.split("///")[1]
        Path(db_path).parent.mkdir(parents=True, exist_ok=True)
    return v
```

### Acceso en Código
```python
from src.config.settings import settings

# Acceso directo (singleton cached)
ollama_url = settings.ollama_base_url
fast_model = settings.ollama_fast_model
db_url = settings.database_url

# Directorios auto-creados
outputs = settings.outputs_dir  # Path("./outputs")
logs = settings.logs_dir        # Path("./logs")
```

**Directorios de datos de la UI**

| Ruta | Contenido |
|------|-----------|
| `data/sistema_agentes.db` | Ejecuciones, agentes, tools (SQLite) |
| `data/chat_memory.db` | Historial SQLite por agente (últimos 200 mensajes visibles + resumen) |
| `data/llm_config.json` | Perfiles LLM y API keys (local, no commitear) |
| `agents_custom/<slug>.md` | Configuración de agentes creados desde contexto (frontmatter YAML + secciones) |

---

## 🔄 ModelRouter Configuration

```python
# src/config/model_router.py
class ModelRouter:
    _TASK_TYPE_MAP = {
        TaskType.RESEARCH: "reasoning",
        TaskType.WRITING: "reasoning",
        TaskType.CODING: "code",
        TaskType.REVIEW: "code",
        TaskType.PLANNING: "reasoning",
        TaskType.EXTRACTION: "fast",
        TaskType.CLASSIFICATION: "fast",
        TaskType.SUMMARIZATION: "fast",
    }
    
    _COMPLEXITY_MAP = {
        TaskComplexity.SIMPLE: "fast",
        TaskComplexity.MODERATE: "reasoning",
        TaskComplexity.COMPLEX: "reasoning",
        TaskComplexity.CODING: "code",
    }
```

### Override Manual por Agente
```python
model_router.set_override("mi_agente", "fast")  # Forzar modelo
model_router.clear_override("mi_agente")        # Quitar override
```

---

## 🌍 Variables por Entorno

### Development (.env.development)
```bash
LOG_LEVEL=DEBUG
LOG_FORMAT=text
API_RELOAD=true
CREW_VERBOSE=true
CREW_MAX_RPM=20
```

### Production (.env.production)
```bash
LOG_LEVEL=INFO
LOG_FORMAT=json
API_RELOAD=false
CREW_VERBOSE=false
CREW_MAX_RPM=10
MCP_DOCKER_ENABLED=true
```

### Testing (.env.test)
```bash
LOG_LEVEL=WARNING
DATABASE_URL=sqlite+aiosqlite:///./data/test.db
OLLAMA_BASE_URL=http://mock-ollama:11434
CREW_MAX_RPM=100
```

---

## 🔒 Seguridad & Secrets

### Variables Sensibles (NO commitear)
```bash
# Si se usan APIs externas en futuro
OPENAI_API_KEY=sk-...
ANTHROPIC_API_KEY=sk-...
GITHUB_TOKEN=ghp_...
```

### Mejores Prácticas
1. **Nunca** commitear `.env` real
2. Usar `.env.example` como template
3. Rotar keys periódicamente
4. Usar vault/secret manager en producción
5. Auditoría: `git log --all --full-history -- .env`

---

## 🐳 Docker Compose (Referencia Futura)

```yaml
# docker-compose.yml (para producción)
version: '3.8'
services:
  ollama:
    image: ollama/ollama:latest
    ports: ["11434:11434"]
    volumes: [ollama_data:/root/.ollama]
    deploy:
      resources:
        reservations:
          devices:
            - driver: nvidia
              count: 1
              capabilities: [gpu]
  
  app:
    build: .
    ports: ["8000:8000"]
    environment:
      - OLLAMA_BASE_URL=http://ollama:11434
      - DATABASE_URL=postgresql+asyncpg://user:pass@db:5432/sistema_agentes
    depends_on: [ollama, db]
  
  db:
    image: postgres:16
    environment:
      POSTGRES_DB: sistema_agentes
      POSTGRES_USER: user
      POSTGRES_PASSWORD: pass
    volumes: [pg_data:/var/lib/postgresql/data]

volumes:
  ollama_data:
  pg_data:
```

---

## ✅ Checklist de Validación

Al cambiar configuración:
- [ ] `python main.py health` → Todo verde
- [ ] `python -c "from src.config.settings import settings; print(settings.ollama_base_url)"` → Sin errores
- [ ] `python -c "from src.config.llms import check_ollama_health; print(check_ollama_health())"` → Healthy
- [ ] Tests pasan: `pytest tests/test_llms.py -v`
- [ ] `python main.py run "Test" --pipeline research_only` → Completa

---

## 🔗 Referencias

- [Pydantic Settings Docs](https://docs.pydantic.dev/latest/concepts/pydantic_settings/)
- [Ollama Models](https://ollama.com/library)
- [SQLAlchemy Async](https://docs.sqlalchemy.org/en/20/orm/extensions/asyncio.html)