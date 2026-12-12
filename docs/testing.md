# Testing.md - Estrategia de Testing

> **Filosofía**: Testing Pyramid + Contract Tests + Property-based
> **Comando**: `pytest tests/ -v --cov=src --cov-report=html`

---

## 🏗️ Testing Pyramid

```
                    ┌─────────────┐
                    │   E2E (5%)  │  Crew real + Ollama real
                    ├─────────────┤
                ┌───│ Integration │───┐  API + DB + MCP + Tools
                │   │  (20%)      │   │
                │   └─────────────┘   │
            ┌───┴───────────────────┴───┐
            │        Unit (75%)         │  Factories, Router, Persistence, Bus
            └───────────────────────────┘
```

---

## 📁 Estructura de Tests

```
tests/
├── __init__.py
├── test_llms.py             # LLMConfig, ModelRouter, health check (integration)
├── test_factories.py        # Agent/Task factories, Registry
├── test_crew_flow.py        # CrewFlow, CrewBuilder, FlowRegistry
├── test_persistence.py      # PersistenceLayer, helpers
├── test_message_bus.py      # MessageBus pub/sub/history/lifecycle
├── test_custom_agents.py    # Agentes .md, perfil vivo y conversaciones
├── test_llm_providers.py    # Slots LLM, claves, proveedores cloud y API
├── test_mcp.py              # Persistencia MCP, enmascarado, stdio y HTTP
├── test_service_connections.py # Drive/Figma/Canva/custom, tokens y tools
├── test_custom_pipeline.py  # Pipeline multi-agente .md (validación y contexto)
├── test_agent_bus.py        # Menciones @, contexto y llamadas directas
├── test_media_generation.py # Modalidades, bloques y generación imagen/vídeo
└── test_api_ui.py           # UI estática + endpoints de UI
```

**Estado actual: 249/249 tests passing** (1 integración excluida por default; requiere Ollama).

| Archivo | Tests | Cobertura |
|---------|-------|-----------|
| `test_factories.py` | 26 | Agent/Task factories, Registry |
| `test_crew_flow.py` | 23 | CrewFlow, CrewBuilder, FlowRegistry |
| `test_message_bus.py` | 18 | Pub/Sub, history, lifecycle (wiring persiste), dispatch async desde threads |
| `test_persistence.py` | 16 | CRUD crews/agentes/tools, memoria, stale cleanup, soft delete, archive |
| `test_llms.py` | 17 (1 integración) | LLMConfig cache, ModelRouter, health por /api/tags |
| `test_pool_scheduler.py` | 29 | CrewPool (prioridad por orden real), Scheduler (cron/retry), Metrics (tokens/MCP) |
| `test_crewai_compat.py` | 8 | Parser tolerante Action Input + límite ReAct |
| `test_tools_schema.py` | 9 | Defaults preservados en schemas de tools |
| `test_tools_runtime.py` | 7 | Ejecución REAL de tools + ObservedTool (métricas) |
| `test_logging.py` | 6 | correlation_id, setup JSON/text |
| `test_api_ui.py` | 7 | `/tools`, `/agents/types`, UI `/ui/` (SPA+assets+redirect) |
| `test_custom_agents.py` | 23 | Parseo/serialización `.md`, CRUD API, chat con LLM mockeado, perfil vivo (bitácora, consolidación, límites), integración con crews (Agent/Task, validación `custom_agent`), historial |
| `test_llm_providers.py` | 13 | Defaults Ollama, guardar/borrar keys, prefijos LiteLLM, cambio de proveedor, cabecera OpenCode, conexiones de proveedor, modelo `provider:model`, API `/llm/config`, `/llm/test` |
| `test_mcp.py` | 6 | Persistencia `data/mcp_servers.json`, enmascarado/merge de secretos, transportes stdio, Streamable HTTP con sesión y SSE |
| `test_service_connections.py` | 4 | Conexiones Drive/Figma/Canva/custom, tokens enmascarados, cabecera Figma, tool `service_request` y API `/connections` |
| `test_custom_pipeline.py` | 3 | Validación `custom_pipeline`, construcción de agentes/tareas encadenadas y contexto entre pasos |
| `test_agent_bus.py` | 5 | Resolución de `@Nombre`/`@slug`, contexto entre chats, persistencia en destino e integración API `mentions` |
| `test_media_generation.py` | 5 | Detección de modalidades, extracción multimodal, imagen base64, vídeo con polling y respuesta API con bloques |
| `test_desktop_launcher.py` | 3 | Layout portable, puerto libre, tamaño de ventana y semilla de agentes |
| `test_chat_store.py` | 8 | SQLite por agente, migración JSON, aislamiento, resumen/fallback, límites local/cloud y limpieza de prompts fallidos |
| `test_security_hardening.py` | 13 | CORS, Origin de WebSocket, host local, LAN same-origin y allowlist de shell |

## Validación E2E real (2026-12-10/11, CPU)

| Escenario | Resultado |
|-----------|-----------|
| CLI directo `research_only` | ✅ completed en 248.7s |
| API + CrewPool `research_only` (sin tools) | ✅ completed en **245.4s**, 895 prompt + 1155 completion tokens |
| **Cron → crew `standard`** (3 agentes, sin tools) | ✅ cron disparó en 65s; crew completed en **1415.4s**; 3 tareas/agentes en orden |
| WebSocket en vivo | ✅ `crew.started/running/completed`, `task.completed`, `agent.completed` con `correlation_id` |
| API durante crew | ✅ `/health` 4.2s, `/pool/stats` 2.1s (sin bloqueos) |
| **Chat con agente `.md`** (2026-12-11, `fast`) | ✅ POST `/agents/chat` 200 en **25.4s**; `activity_updated: true`; `.md` pasó de 0 a 1 interacción + entrada de bitácora |
| **Creación de agente con IA** (2026-12-11, `fast`) | ✅ POST `/agents/custom` 201 en **53.1s**; `.md` con role/goal/backstory/instrucciones generado por el LLM |
| **Consolidación de perfil** (2026-12-11, `fast`) | ✅ POST `/agents/custom/{id}/consolidate` 200 en **53.0s**; `knowledge_count=7` y `knowledge_updated_at` en el `.md` |
| **Agente `.md` como crew** (2026-12-11, `fast`) | ✅ POST `/pool/submit` (`custom_agent`) → job completed en **84.0s** (validación final; corrida previa 88.8s); `.md` actualizado: `last_channel=crew`, bitácora con 4 entradas |
| **Validación final del sistema** (2026-12-11) | ✅ `/health` healthy (3 slots), UI 200, `/llm/test` 200 en 16.0s, chat 200 en 49.5s (`activity_updated=true`), crew custom 84.0s completed |
| **Proveedores LLM** | ✅ `/llm/config` lista 6 presets; `/llm/test` con Ollama 200 en **11.5s** (`reply: OK`); API keys enmascaradas |
| **Tema UI** | ✅ Tema oscuro único de `referencias/2.png`; sidebar/marco/composer validados con screenshots en Chat y Configuración |
| **Navegación/avatares** | ✅ Menú de perfil con opciones del sistema; avatares de iniciales (`react-avatar`); panel derecho colapsable validado con screenshots |
| **Catálogo de modelos + respuesta vacía** | ✅ `/llm/models`: 3 slots, 2 modelos Ollama y 32 modelos OpenCode; chat `opencode:deepseek-v4.1-flash` con `max_tokens=900` devolvió 1,464 caracteres tras reintento automático (antes: vacío por razonamiento) |
| **MCP Manager** | ✅ UI con runtime Node 26, servidor de prueba stdio, 1 tool, test call y persistencia validados; transportes HTTP (con `Mcp-Session-Id`) y SSE verificados con servidores falsos |
| **Servicios externos** | ✅ 4 tarjetas Drive/Figma/Canva/custom; guardado enmascarado y prueba real contra servidor HTTP local (auth Bearer, latencia 0.32s) |
| **Pipeline multi-agente** | ✅ `custom_pipeline` con `jefe-de-gabinete → redactor-de-actas` completado en 160.9s; ambas bitácoras actualizadas |
| **Menciones @** | ✅ UI muestra asistentes al escribir `@`; selección inserta mención y chip; llamada directa real `Jefe → Redactor` devolvió `BUS` en 1.4s; eventos `agent.call.started/completed` verificados por WebSocket; respuesta visible como burbuja del agente destino |
| Métricas Prometheus | ✅ 2 crews, 11,630 tokens, 4 ejecuciones de agentes, histograma de duración |
| Soft delete API | ✅ DELETE 200 → GET 404 → excluida de la lista |
| Persistencia | ✅ duraciones y resultados en SQLite; huérfanas marcadas `failed` al arrancar |
| **UI referencia 2.png** | ✅ Tema oscuro, sidebar 292px, marco elevado, rail colapsado, composer amarillo y fuentes locales; validado con screenshot |
| **Markdown** | ✅ Tablas, negrita, listas, blockquotes, código con copiar y KaTeX renderizados en burbuja real |
| **Media** | ✅ Imagen y vídeo renderizados desde `/media`; 1 `<img>` + 1 `<video>` + descargas en prueba visual |
| **Total** | ✅ **249/249 tests** (1 integración excluida) |

---

## 🛠️ Patrón de Cleanup en Tests DB

`pytest-asyncio 0.21` **no soporta** fixtures async con `autouse` (`AttributeError: 'FixtureDef' object has no attribute 'unittest'`). El patrón usado es helper explícito por test:

```python
# tests/test_persistence.py
import uuid
import aiosqlite

def unique_crew_id(prefix: str = "test") -> str:
    """Genera un crew_id único para tests (evita UNIQUE constraint)."""
    return f"{prefix}_{uuid.uuid4().hex[:8]}"

async def cleanup_test_data():
    """Limpia datos de test (orden: hijos → padres por FK lógica)."""
    async with aiosqlite.connect("./data/sistema_agentes.db") as db:
        await db.execute("""
            DELETE FROM toolexecution
            WHERE agent_execution_id IN (
                SELECT id FROM agentexecution
                WHERE crew_execution_id IN (
                    SELECT id FROM crewexecution WHERE crew_id LIKE 'test_%'
                )
            )
        """)
        await db.execute("""
            DELETE FROM agentexecution
            WHERE crew_execution_id IN (
                SELECT id FROM crewexecution WHERE crew_id LIKE 'test_%'
            )
        """)
        await db.execute("DELETE FROM crewexecution WHERE crew_id LIKE 'test_%'")
        await db.commit()

# Uso en cada test:
@pytest.mark.asyncio
async def test_algo(self):
    await cleanup_test_data()
    ...
    await cleanup_test_data()
```

**Nombres de tabla**: SQLAlchemy los genera en minúsculas sin underscore (`CrewExecution` → `crewexecution`).

---

## 🏷️ Markers

```bash
# Tests rápidos (default; excluye integración con Ollama real)
pytest tests/ -q            # ~25s

# Incluir integración (requiere Ollama corriendo; ~8 min con llama3.2:3b en CPU)
pytest tests/ -m integration
pytest tests/ -m "not integration"
```

Registrados en `pyproject.toml` → `[tool.pytest.ini_options] markers`.

## 🧪 Mocks Clave

| Dependencia | Cómo se mockea |
|-------------|----------------|
| MCP tools | `@patch("src.crews.flujo_principal.get_mcp_tools_for_agent")` → `return_value=[]` |
| Crew kickoff | `@patch("crewai.Crew.kickoff")` (Crew es Pydantic; no admite setattr directo) |
| Persistencia | `@patch("src.crews.flujo_principal.save_execution")` (AsyncMock automático) |
| MessageBus | `@patch("src.crews.flujo_principal.message_bus")` |
    for topic in list(message_bus._async_subscribers.keys()):
        message_bus.clear_topic(topic)
    yield

@pytest.fixture
def sample_crew_config():
    return {
        "tema": "Test Topic",
        "pipeline": "standard",
        "agent_models": {"investigador": "fast"},
    }
```

---

## 🧪 Unit Tests (75%)

### Test LLM Config (`test_llms.py`)
```python
class TestLLMConfig:
    def test_get_llm_returns_cached_instance(self):
        llm1 = LLMConfig.get_llm("fast")
        llm2 = LLMConfig.get_llm("fast")
        assert llm1 is llm2  # Singleton LRU
    
    def test_get_llm_different_keys_different_instances(self):
        assert LLMConfig.get_llm("fast") is not LLMConfig.get_llm("reasoning")
    
    def test_list_models_returns_all(self):
        models = LLMConfig.list_models()
        assert set(models.keys()) == {"fast", "reasoning", "code", "embedding"}

class TestModelRouter:
    def test_route_coding_uses_code_model(self):
        route = model_router.route(TaskType.CODING)
        assert route.model_key == "code"
    
    def test_override_priority(self):
        model_router.set_override("test_agent", "fast")
        route = model_router.route(TaskType.CODING, agent_name="test_agent")
        assert route.model_key == "fast"
```

### Test Factories (`test_factories.py`)
```python
class TestAgentFactory:
    def test_crear_investigador_returns_agent(self):
        agent = crear_investigador()
        assert isinstance(agent, Agent)
        assert agent.role == "Investigador Técnico Senior"
        assert agent.allow_delegation is False
    
    def test_agent_model_override(self):
        agent = crear_investigador(modelo="fast")
        assert hasattr(agent.llm, 'model')
    
    def test_agent_custom_tools(self):
        tools = get_available_tools(["read_file", "write_file"])
        agent = crear_investigador(herramientas=tools)
        tool_names = [t.name for t in agent.tools]
        assert "read_file" in tool_names

class TestTaskFactory:
    def test_tarea_investigar_returns_task(self):
        agent = crear_investigador()
        task = tarea_investigar(agent)
        assert isinstance(task, Task)
        assert task.agent == agent

class TestAgentRegistry:
    def test_registry_singleton(self):
        assert AgentRegistry() is AgentRegistry()
    
    def test_create_agent_caches_instance(self):
        agent1 = agent_registry.create_agent("investigador", "test_1")
        agent2 = agent_registry.get_agent("test_1")
        assert agent1 is agent2
```

### Test Persistence (`test_persistence.py`)
```python
class TestPersistenceLayer:
    @pytest.mark.asyncio
    async def test_create_and_get_crew_execution(self):
        exec = await persistence.create_crew_execution(
            crew_id="test_123", tema="Test", config={}
        )
        assert exec.crew_id == "test_123"
        
        fetched = await persistence.get_crew_execution("test_123")
        assert fetched.tema == "Test"
    
    @pytest.mark.asyncio
    async def test_agent_memory_crud(self):
        await persistence.set_memory("agent", "key", {"value": 1})
        value = await persistence.get_memory("agent", "key")
        assert value == {"value": 1}
```

### Test Message Bus (`test_message_bus.py`)
```python
class TestSubscription:
    def test_subscribe_sync(self):
        received = []
        def handler(event): received.append(event)
        
        message_bus.subscribe("test.topic", handler)
        message_bus.publish_sync("test.topic", {"data": "hello"})
        
        assert len(received) == 1
        assert received[0].payload == {"data": "hello"}

    @pytest.mark.asyncio
    async def test_publish_mixed_sync_async(self):
        sync_rcv = []
        async_rcv = []
        
        def sync_h(e): sync_rcv.append(e)
        async def async_h(e): async_rcv.append(e)
        
        message_bus.subscribe("test", sync_h)
        message_bus.subscribe_async("test", async_h)
        
        results = await message_bus.publish("test", {"mixed": True})
        
        assert len(sync_rcv) == 1
        assert len(async_rcv) == 1
        assert len(results) == 2
```

---

## 🔗 Integration Tests (20%)

### Marcador pytest
```python
# pytest.ini o pyproject.toml
[pytest.ini_options]
markers =
    integration: "Tests que requieren Ollama/MCP reales"
    slow: "Tests lentos (>5s)"
```

```python
# test_integration/test_ollama_real.py
@pytest.mark.integration
class TestOllamaReal:
    def test_llm_call_returns_string(self):
        from src.config.llms import llm_fast
        resp = llm_fast.call("Responde solo OK")
        assert isinstance(resp, str)
        assert len(resp) > 0
    
    def test_health_check_structure(self):
        health = check_ollama_health()
        for model in ["fast", "reasoning", "code"]:
            assert model in health
            assert health[model]["status"] in ("healthy", "unhealthy")
```

### MCP Real (requiere Node.js + npx)
```python
# test_integration/test_mcp_real.py
@pytest.mark.integration
class TestMCPReal:
    def test_filesystem_server_starts(self):
        mcp_client.start_server("filesystem")
        assert mcp_client.is_connected("filesystem")
        tools = mcp_client.discover_tools("filesystem")
        assert len(tools) > 0
        # Verificar tools esperadas
        tool_names = {t.name for t in tools}
        assert "read_file" in tool_names
```

---

## 🎭 E2E Tests (5%)

```python
# test_integration/test_crew_e2e.py
@pytest.mark.integration
@pytest.mark.slow
class TestCrewE2E:
    def test_standard_pipeline_completes(self):
        result = ejecutar_flujo(
            tema="Sistema de login simple",
            pipeline="standard",
            config={"use_mcp": False}  # Sin MCP para velocidad
        )
        
        assert result["status"] == "completed"
        assert result["resultado"] is not None
        assert len(result["resultado"]) > 100
        assert result["crew_id"] is not None
        
        # Verificar archivos generados
        from pathlib import Path
        assert Path("outputs/investigacion_Sistema de login simple.md").exists()
        assert Path("outputs/propuesta_tecnica_Sistema de login simple.md").exists()
```

---

## 🏃 Comandos de Ejecución

```bash
# Todos los tests
pytest tests/ -v

# Solo unitarios (rápido, sin Ollama/MCP)
pytest tests/ -v -m "not integration"

# Solo integración (requiere Ollama corriendo)
pytest tests/ -v -m "integration"

# Con coverage
pytest tests/ -v --cov=src --cov-report=html --cov-report=term

# Solo tests específicos
pytest tests/test_factories.py::TestAgentFactory::test_crear_investigador_returns_agent -v

# Paralelo (requiere pytest-xdist)
pytest tests/ -v -n auto

# Con reporte JUnit (CI)
pytest tests/ -v --junitxml=reports/junit.xml
```

---

## 📊 Coverage Goals

| Módulo | Objetivo | Actual |
|--------|----------|--------|
| `src/config/` | 95% | ~85% |
| `src/core/` | 90% | ~80% |
| `src/agents/` | 90% | ~85% |
| `src/tasks/` | 90% | ~75% |
| `src/tools/` | 80% | ~60% |
| `src/crews/` | 85% | ~70% |
| `src/api/` | 80% | ~50% |
| **Global** | **85%** | **~70%** |

---

## 🧰 Herramientas de Testing

| Herramienta | Propósito |
|-------------|-----------|
| `pytest` | Framework principal |
| `pytest-asyncio` | Tests async |
| `pytest-cov` | Coverage |
| `pytest-mock` | Mocking (incluido en pytest) |
| `hypothesis` | Property-based testing (futuro) |
| `httpx` | Test API client |
| `pytest-asyncio<0.22` | Compatibilidad pytest 8.x |

---

## 🔧 Mocking Patterns

### Mock Ollama LLM
```python
@pytest.fixture
def mock_llm(monkeypatch):
    from unittest.mock import Mock
    from src.config.llms import LLMConfig
    
    mock_llm = Mock()
    mock_llm.call.return_value = "Respuesta mock"
    mock_llm.model = "ollama/test-model"
    
    monkeypatch.setattr(LLMConfig, "get_llm", lambda key: mock_llm)
    return mock_llm
```

### Mock MCP Client
```python
@pytest.fixture
def mock_mcp_client(monkeypatch):
    from unittest.mock import AsyncMock, MagicMock
    from src.tools.mcp_client import mcp_client
    
    mock = MagicMock()
    mock.is_connected.return_value = True
    mock.discover_tools.return_value = [
        MCPToolSpec(name="read_file", description="...", input_schema={}, 
                    server_name="fs", server_command="npx")
    ]
    mock.call_tool.return_value = {"content": "mock"}
    
    monkeypatch.setattr("src.tools.mcp_client.mcp_client", mock)
    return mock
```

---

## 📋 Checklist Pre-Commit

```bash
# Ejecutar antes de commit
pytest tests/ -v -m "not integration" --tb=short
ruff check src/
ruff format src/
mypy src/
```

---

## 🔗 CI/CD Pipeline (GitHub Actions)

```yaml
# .github/workflows/test.yml
name: Tests
on: [push, pull_request]
jobs:
  test:
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@v4
      - uses: actions/setup-python@v5
        with: {python-version: '3.12'}
      - run: pip install -r requirements.txt
      - run: pytest tests/ -v -m "not integration" --cov=src --cov-fail-under=80
      - uses: codecov/codecov-action@v3
```

---

## 📋 Test Data Management

| Tipo | Estrategia |
|------|------------|
| Unit tests | Fixtures inline, datos sintéticos |
| Integration | BD temporal (SQLite en memoria) |
| E2E | Datos reales controlados, cleanup automático |
| Property-based | `hypothesis` para generar inputs válidos |

---

> **Regla de Oro**: Tests unitarios rápidos (<100ms), integración medianos (<5s), E2E lentos (>10s). Ejecutar unidad en pre-commit, integración en CI, E2E en release.