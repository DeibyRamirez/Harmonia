"""FastAPI Application - Punto de entrada API REST + WebSocket + UI."""
import asyncio
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse, RedirectResponse, Response
from fastapi.staticfiles import StaticFiles
from loguru import logger

from src.api.routes import (
    agents,
    chat,
    connections,
    crews,
    llm,
    mcp,
    pool,
    schedules,
    tasks,
    teams,
)
from src.api.websocket import router as ws_router
from src.config.settings import settings
from src.core.crew_pool import crew_pool
from src.core.logging import setup_logging
from src.core.message_bus import message_bus
from src.core.metrics import metrics_collector
from src.core.persistence import persistence
from src.core.scheduler import crew_scheduler
from src.tools.mcp_client import check_mcp_servers, mcp_client


# ============================================
# Lifecycle
# ============================================
@asynccontextmanager
async def lifespan(app: FastAPI):
    """Gestión de lifecycle: startup y shutdown."""
    # Startup
    logger_info = "Starting Harmonia API..."
    print(logger_info)

    # Inicializar BD
    await persistence.init_db()

    # Limpiar ejecuciones huérfanas de procesos anteriores
    await persistence.cleanup_stale_executions()

    # Iniciar Message Bus
    await message_bus.start()

    # Métricas: suscribir a eventos del bus
    metrics_collector.setup_subscriptions()

    # Scheduler de crews (Fase 2)
    if settings.scheduler_enabled:
        crew_scheduler.start()

    # Iniciar servidores MCP: los creados desde la UI respetan su propio
    # auto_start; los que vienen de .env quedan tras MCP_AUTO_START.
    for name, config in mcp_client._servers.items():
        if not (config.enabled and config.auto_start):
            continue
        if not (settings.mcp_auto_start or mcp_client.is_persisted(name)):
            continue
        try:
            mcp_client.start_server(name)
        except Exception as e:
            print(f"Warning: Failed to start MCP server {name}: {e}")

    yield

    # Shutdown
    print("Shutting down Harmonia API...")
    await crew_scheduler.stop()
    await crew_pool.shutdown()
    # Cierra también los servidores iniciados manualmente desde la UI.
    mcp_client.stop_all()
    await message_bus.stop()
    await persistence.close()


# ============================================
# App Creation
# ============================================
def create_app() -> FastAPI:
    """Crea y configura la aplicación FastAPI."""
    setup_logging()

    app = FastAPI(
        title="Harmonia API (Sistema Agentes)",
        description="API REST + WebSocket de Harmonia para agentes CrewAI, MCP e integraciones",
        version="0.1.0",
        lifespan=lifespan,
        docs_url="/docs",
        redoc_url="/redoc",
        openapi_url="/openapi.json",
    )

    # CORS: la UI de producción se sirve desde el mismo origen y no necesita
    # CORS. Solo permitimos el dev server de Vite/preview para desarrollo.
    dev_origins = [
        "http://localhost:5173",
        "http://127.0.0.1:5173",
        "http://localhost:4173",
        "http://127.0.0.1:4173",
    ]
    app.add_middleware(
        CORSMiddleware,
        allow_origins=dev_origins,
        allow_credentials=False,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    # Exception Handlers
    @app.exception_handler(Exception)
    async def global_exception_handler(request, exc):
        # El detalle interno (rutas, SQL, claves) solo va al log, no al cliente.
        logger.opt(exception=exc).error(
            "Unhandled API error on {} {}", request.method, request.url.path
        )
        return JSONResponse(
            status_code=500,
            content={"detail": "Internal server error"},
        )

    # ============================================
    # Routes
    # ============================================
    app.include_router(crews.router)
    app.include_router(pool.router)
    app.include_router(schedules.router)
    app.include_router(agents.router)
    app.include_router(chat.router)
    app.include_router(llm.router)
    app.include_router(tasks.router)
    app.include_router(mcp.router)
    app.include_router(connections.router)
    app.include_router(teams.router)
    app.include_router(ws_router)

    # ============================================
    # Tools catalog (para UI / Agent Builder)
    # ============================================
    @app.get("/tools")
    async def list_tools(category: str = ""):
        """Catálogo de tools locales (registry)."""
        from src.tools.herramientas import list_available_tools

        return list_available_tools(category or None)

    # ============================================
    # Media local (imágenes/vídeos generados)
    # ============================================
    from src.generation.media_store import media_root

    app.mount(
        "/media",
        StaticFiles(directory=str(media_root())),
        name="media",
    )

    # ============================================
    # Web UI (React build) - sirve frontend/dist en /ui
    # ============================================
    ui_dir = Path(__file__).resolve().parents[2] / "frontend" / "dist"
    if ui_dir.is_dir():
        app.mount("/ui", StaticFiles(directory=str(ui_dir), html=True), name="ui")

        @app.get("/app", include_in_schema=False)
        async def app_redirect():
            return RedirectResponse(url="/ui/")
    else:

        @app.get("/ui", include_in_schema=False)
        async def ui_missing():
            return JSONResponse(
                status_code=503,
                content={
                    "detail": "UI no compilada. Ejecuta: cd frontend && npm install && npm run build"
                },
            )

    # ============================================
    # Metrics (Prometheus)
    # ============================================
    @app.get("/metrics", include_in_schema=False)
    async def prometheus_metrics():
        """Métricas en formato Prometheus text exposition."""
        return Response(
            content=metrics_collector.render(),
            media_type=metrics_collector.content_type,
        )

    # ============================================
    # Health & Root Endpoints
    # ============================================
    @app.get("/")
    async def root():
        return {
            "name": "Harmonia · Sistema Agentes",
            "version": "0.1.0",
            "status": "running",
            "docs": "/docs",
            "websocket": "/ws/{client_id}",
        }

    @app.get("/health")
    async def health_check():
        """Health check completo del sistema.

        IMPORTANTE: la comprobación de LLMs y MCP es bloqueante (HTTP/subprocess).
        Se ejecuta en threadpool con `asyncio.to_thread` para NO congelar el
        event loop (bug detectado con py-spy durante crews).
        """
        from src.config.llms import check_llm_health

        llm_health = await asyncio.to_thread(check_llm_health)
        mcp_health = await asyncio.to_thread(check_mcp_servers)
        db_stats = await persistence.get_stats()

        all_healthy = all(s["status"] == "healthy" for s in llm_health.values())

        return {
            "status": "healthy" if all_healthy else "degraded",
            "llm": llm_health,
            "ollama": {
                k: v
                for k, v in llm_health.items()
                if v.get("provider", "ollama") == "ollama"
            },
            "mcp": mcp_health,
            "database": db_stats,
            "version": "0.1.0",
        }

    @app.get("/health/ollama")
    async def health_ollama():
        """Health check específico de los slots locales Ollama."""
        from src.config.llms import check_ollama_health

        return await asyncio.to_thread(check_ollama_health)

    @app.get("/health/mcp")
    async def health_mcp():
        """Health check de servidores MCP (no bloquea el event loop)."""
        return await asyncio.to_thread(check_mcp_servers)

    @app.get("/stats")
    async def system_stats():
        """Estadísticas generales del sistema."""
        stats = await persistence.get_stats()
        stats.update({
            "mcp_servers": len(mcp_client._servers),
            "mcp_connected": sum(1 for v in mcp_client._connected.values() if v),
            "registered_agents": len(agent_registry._factories) if 'agent_registry' in globals() else 0,
            "cached_instances": len(agent_registry._instances) if 'agent_registry' in globals() else 0,
            "pool": crew_pool.stats(),
            "scheduler_running": crew_scheduler.running,
            "scheduled_jobs": len(crew_scheduler.list_scheduled()),
            "live": metrics_collector.snapshot(),
        })
        return stats

    return app


# ============================================
# Import tardío para evitar circular imports
# ============================================
from src.agents.registry import agent_registry