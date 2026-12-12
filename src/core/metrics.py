"""Métricas Prometheus - Observabilidad del sistema.

Principios:
- Single Responsibility: Solo recolecta y expone métricas
- Open/Closed: Nuevas métricas = nuevas definiciones, sin tocar consumidores
- Dependency Inversion: Se alimenta de eventos del MessageBus, no de los componentes
- Singleton: Una sola instancia global (registro Prometheus único)
"""
from typing import Any, Dict, Optional

from prometheus_client import (
    CONTENT_TYPE_LATEST,
    Counter,
    Gauge,
    Histogram,
    generate_latest,
)
from loguru import logger

from src.core.message_bus import Event, Topics, message_bus


# Buckets pensados para crews locales en CPU (segundos)
_CREW_BUCKETS = (10, 30, 60, 120, 300, 600, 1200, 1800, 3600)
_AGENT_BUCKETS = (5, 15, 30, 60, 120, 300, 600, 1200)


class MetricsCollector:
    """Colector de métricas Prometheus - Singleton.

    Se suscribe a los eventos del MessageBus y traduce payloads a métricas.
    Uso:
        metrics = MetricsCollector()
        metrics.setup_subscriptions()          # una vez al arrancar
        body = metrics.render()                # endpoint /metrics
    """

    _instance: Optional["MetricsCollector"] = None
    _initialized: bool = False

    def __new__(cls) -> "MetricsCollector":
        if cls._instance is None:
            cls._instance = super().__new__(cls)
        return cls._instance

    def __init__(self):
        if self._initialized:
            return

        # ---- Counters ----
        self.crews_total = Counter(
            "sistema_crews_total",
            "Total de crews ejecutados por estado final",
            ["status"],
        )
        self.agent_executions_total = Counter(
            "sistema_agent_executions_total",
            "Total de ejecuciones de agentes por agente y estado",
            ["agent", "status"],
        )
        self.tool_calls_total = Counter(
            "sistema_tool_calls_total",
            "Total de llamadas a tools por tool y estado",
            ["tool", "status"],
        )
        self.llm_tokens_total = Counter(
            "sistema_llm_tokens_total",
            "Tokens consumidos por tipo (prompt/completion/total)",
            ["kind"],
        )
        self.mcp_calls_total = Counter(
            "sistema_mcp_calls_total",
            "Llamadas a tools MCP por servidor y estado",
            ["server", "status"],
        )

        # ---- Histograms ----
        self.crew_duration_seconds = Histogram(
            "sistema_crew_duration_seconds",
            "Duración de crews completados (segundos)",
            buckets=_CREW_BUCKETS,
        )
        self.agent_duration_seconds = Histogram(
            "sistema_agent_duration_seconds",
            "Duración de ejecuciones de agentes (segundos)",
            ["agent"],
            buckets=_AGENT_BUCKETS,
        )

        # ---- Gauges ----
        self.crews_active = Gauge(
            "sistema_crews_active",
            "Crews ejecutándose actualmente",
        )
        self.agents_active = Gauge(
            "sistema_agents_active",
            "Agentes ejecutándose actualmente",
        )

        self._subscribed = False
        MetricsCollector._initialized = True
        logger.info("MetricsCollector initialized")

    # ============================================
    # MessageBus Integration
    # ============================================
    def setup_subscriptions(self) -> None:
        """Suscribe handlers a eventos del MessageBus (idempotente)."""
        if self._subscribed:
            return

        # Crew lifecycle
        message_bus.subscribe(Topics.CREW_STARTED, self._on_crew_started)
        message_bus.subscribe(Topics.CREW_COMPLETED, self._on_crew_completed)
        message_bus.subscribe(Topics.CREW_FAILED, self._on_crew_failed)

        # Agent lifecycle
        message_bus.subscribe(Topics.AGENT_STARTED, self._on_agent_started)
        message_bus.subscribe(Topics.AGENT_COMPLETED, self._on_agent_completed)
        message_bus.subscribe(Topics.AGENT_ERROR, self._on_agent_error)

        # Tool lifecycle
        message_bus.subscribe(Topics.TOOL_COMPLETED, self._on_tool_completed)
        message_bus.subscribe(Topics.TOOL_ERROR, self._on_tool_error)

        # LLM usage
        message_bus.subscribe(Topics.LLM_TOKENS_USED, self._on_tokens_used)

        # MCP calls
        message_bus.subscribe(Topics.MCP_TOOL_CALLED, self._on_mcp_tool_called)

        self._subscribed = True
        logger.debug("MetricsCollector subscribed to MessageBus events")

    # ============================================
    # Handlers (Event -> Metric)
    # ============================================
    def _on_crew_started(self, event: Event) -> None:
        self.crews_active.inc()

    def _on_crew_completed(self, event: Event) -> None:
        self.crews_total.labels(status="completed").inc()
        self._observe_crew_duration(event.payload.get("duration_seconds"))
        self._dec_active(self.crews_active)

    def _on_crew_failed(self, event: Event) -> None:
        self.crews_total.labels(status="failed").inc()
        self._dec_active(self.crews_active)

    def _on_agent_started(self, event: Event) -> None:
        self.agents_active.inc()

    def _on_agent_completed(self, event: Event) -> None:
        agent = event.payload.get("agent", "unknown")
        self.agent_executions_total.labels(agent=agent, status="completed").inc()
        duration = event.payload.get("duration_seconds")
        if isinstance(duration, (int, float)) and duration >= 0:
            self.agent_duration_seconds.labels(agent=agent).observe(duration)
        self._dec_active(self.agents_active)

    def _on_agent_error(self, event: Event) -> None:
        agent = event.payload.get("agent", "unknown")
        self.agent_executions_total.labels(agent=agent, status="error").inc()
        self._dec_active(self.agents_active)

    def _on_tool_completed(self, event: Event) -> None:
        tool = event.payload.get("tool", "unknown")
        self.tool_calls_total.labels(tool=tool, status="success").inc()

    def _on_tool_error(self, event: Event) -> None:
        tool = event.payload.get("tool", "unknown")
        self.tool_calls_total.labels(tool=tool, status="error").inc()

    def _on_tokens_used(self, event: Event) -> None:
        prompt = event.payload.get("prompt_tokens") or 0
        completion = event.payload.get("completion_tokens") or 0
        total = event.payload.get("total_tokens")
        if total is None:
            total = prompt + completion
        try:
            if prompt:
                self.llm_tokens_total.labels(kind="prompt").inc(int(prompt))
            if completion:
                self.llm_tokens_total.labels(kind="completion").inc(int(completion))
            if total:
                self.llm_tokens_total.labels(kind="total").inc(int(total))
        except (TypeError, ValueError):
            logger.debug(f"MetricsCollector: tokens inválidos en payload: {event.payload}")

    def _on_mcp_tool_called(self, event: Event) -> None:
        server = event.payload.get("server", "unknown")
        status = event.payload.get("status", "success")
        self.mcp_calls_total.labels(server=server, status=status).inc()

    # ============================================
    # Helpers
    # ============================================
    @staticmethod
    def _dec_active(gauge: Gauge) -> None:
        """Decrementa gauge sin bajar de 0 (eventos pueden llegar desordenados)."""
        try:
            current = gauge._value.get()  # type: ignore[attr-defined]
            if current <= 0:
                return
        except Exception:
            pass
        gauge.dec()

    def _observe_crew_duration(self, duration: Any) -> None:
        if isinstance(duration, (int, float)) and duration >= 0:
            self.crew_duration_seconds.observe(float(duration))

    # ============================================
    # Export
    # ============================================
    def render(self) -> bytes:
        """Retorna métricas en formato Prometheus text exposition."""
        return generate_latest()

    @property
    def content_type(self) -> str:
        return CONTENT_TYPE_LATEST

    def reset(self) -> None:
        """Resetea gauges (útil en tests). No resetea counters/histograms (Prometheus no lo permite)."""
        self.crews_active.set(0)
        self.agents_active.set(0)

    def snapshot(self) -> Dict[str, Any]:
        """Snapshot rápido para /stats (no requiere parsear texto Prometheus)."""
        return {
            "crews_active": self.crews_active._value.get(),  # type: ignore[attr-defined]
            "agents_active": self.agents_active._value.get(),  # type: ignore[attr-defined]
        }


# ============================================
# Instancia global singleton
# ============================================
metrics_collector = MetricsCollector()
