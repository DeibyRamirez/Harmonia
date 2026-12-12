"""Capa de Persistencia - SQLite async para estado, memoria e historial.

Principios:
- Single Responsibility: Solo persistencia, sin lógica de negocio
- Interface Segregation: Métodos específicos por caso de uso
- Dependency Inversion: Capas superiores dependen de abstracción (protocolo)
"""
import json
import uuid
from contextlib import asynccontextmanager
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any, Dict, List, Optional, AsyncGenerator

from sqlalchemy import (
    Column, String, Text, DateTime, Integer, Index, select, func, delete
)
from sqlalchemy.ext.asyncio import (
    AsyncSession, AsyncEngine, create_async_engine, async_sessionmaker
)
from sqlalchemy.orm import DeclarativeBase, declared_attr
from loguru import logger

from src.config.settings import settings


# ============================================
# SQLAlchemy Models
# ============================================
class Base(DeclarativeBase):
    """Base declarativa con timestamp automático."""
    @declared_attr.directive
    def __tablename__(cls) -> str:
        return cls.__name__.lower()


class CrewExecution(Base):
    """Registro de ejecución de un crew completo."""
    id = Column(String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    crew_id = Column(String(36), unique=True, index=True, nullable=False)
    tema = Column(Text, nullable=False)
    config = Column(Text, nullable=True)  # JSON
    status = Column(String(20), nullable=False, default="pending")  # pending, running, completed, failed
    result = Column(Text, nullable=True)
    error = Column(Text, nullable=True)
    started_at = Column(DateTime, default=datetime.utcnow, nullable=False)
    completed_at = Column(DateTime, nullable=True)
    duration_seconds = Column(Integer, nullable=True)
    deleted_at = Column(DateTime, nullable=True)  # Soft delete

    __table_args__ = (
        Index("ix_crew_execution_status_started", "status", "started_at"),
    )


class AgentExecution(Base):
    """Registro de ejecución individual de un agente dentro de un crew."""
    id = Column(String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    crew_execution_id = Column(String(36), index=True, nullable=False)
    agent_name = Column(String(100), nullable=False)
    agent_role = Column(String(200), nullable=True)
    task_description = Column(Text, nullable=True)
    status = Column(String(20), nullable=False, default="pending")
    input_data = Column(Text, nullable=True)  # JSON
    output_data = Column(Text, nullable=True)  # JSON
    error = Column(Text, nullable=True)
    started_at = Column(DateTime, default=datetime.utcnow, nullable=False)
    completed_at = Column(DateTime, nullable=True)
    duration_seconds = Column(Integer, nullable=True)
    tokens_used = Column(Integer, nullable=True)
    model_used = Column(String(50), nullable=True)


class ToolExecution(Base):
    """Registro de uso de herramientas (para debugging y métricas)."""
    id = Column(String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    agent_execution_id = Column(String(36), index=True, nullable=False)
    tool_name = Column(String(100), nullable=False)
    tool_type = Column(String(50), nullable=True)  # local, mcp
    input_params = Column(Text, nullable=True)  # JSON
    output_result = Column(Text, nullable=True)  # JSON
    status = Column(String(20), nullable=False, default="success")
    error = Column(Text, nullable=True)
    executed_at = Column(DateTime, default=datetime.utcnow, nullable=False)
    duration_ms = Column(Integer, nullable=True)


class SystemEvent(Base):
    """Log de eventos del sistema (message bus, health checks, etc.)."""
    id = Column(String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    topic = Column(String(100), index=True, nullable=False)
    payload = Column(Text, nullable=True)  # JSON
    source = Column(String(100), nullable=True)
    correlation_id = Column(String(36), index=True, nullable=True)
    created_at = Column(DateTime, default=datetime.utcnow, nullable=False)

    __table_args__ = (
        Index("ix_system_event_topic_created", "topic", "created_at"),
    )


class AgentMemory(Base):
    """Memoria a largo plazo de agentes (key-value con embedding opcional)."""
    id = Column(String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    agent_name = Column(String(100), index=True, nullable=False)
    memory_key = Column(String(200), nullable=False)
    memory_value = Column(Text, nullable=False)  # JSON
    embedding = Column(Text, nullable=True)  # JSON array de floats
    created_at = Column(DateTime, default=datetime.utcnow, nullable=False)
    accessed_at = Column(DateTime, default=datetime.utcnow, nullable=False)
    access_count = Column(Integer, default=0)

    __table_args__ = (
        Index("ix_agent_memory_agent_key", "agent_name", "memory_key", unique=True),
    )


# ============================================
# Persistence Layer
# ============================================
class PersistenceLayer:
    """Capa de persistencia async - Singleton por engine."""

    _instance: Optional["PersistenceLayer"] = None
    _engine: Optional[AsyncEngine] = None
    _session_factory: Optional[async_sessionmaker[AsyncSession]] = None

    def __new__(cls) -> "PersistenceLayer":
        if cls._instance is None:
            cls._instance = super().__new__(cls)
        return cls._instance

    def __init__(self):
        if self._engine is not None:
            return  # Ya inicializado

        db_url = settings.database_url
        # Asegurar directorio para SQLite
        if db_url.startswith("sqlite"):
            db_path = db_url.split("///")[1]
            Path(db_path).parent.mkdir(parents=True, exist_ok=True)

        self._engine = create_async_engine(
            db_url,
            echo=settings.log_level == "DEBUG",
            pool_pre_ping=True,
        )
        self._session_factory = async_sessionmaker(
            self._engine,
            class_=AsyncSession,
            expire_on_commit=False,
        )
        logger.info(f"PersistenceLayer initialized: {db_url}")

    @asynccontextmanager
    async def session(self) -> AsyncGenerator[AsyncSession, None]:
        """Context manager para sesiones - Auto commit/rollback."""
        async with self._session_factory() as session:
            try:
                yield session
                await session.commit()
            except Exception:
                await session.rollback()
                raise

    async def init_db(self) -> None:
        """Crea todas las tablas (idempotente)."""
        async with self._engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)
        logger.info("Database tables created/verified")

    async def close(self) -> None:
        """Cierra conexiones del pool."""
        if self._engine:
            await self._engine.dispose()
            logger.info("PersistenceLayer closed")

    # ============================================
    # Crew Execution CRUD
    # ============================================
    async def create_crew_execution(
        self,
        crew_id: str,
        tema: str,
        config: Optional[Dict] = None,
    ) -> CrewExecution:
        """Crea registro de ejecución de crew."""
        async with self.session() as session:
            execution = CrewExecution(
                crew_id=crew_id,
                tema=tema,
                config=json.dumps(config) if config else None,
                status="pending",
            )
            session.add(execution)
            await session.flush()
            logger.debug(f"Created crew execution: {crew_id}")
            return execution

    async def update_crew_execution(
        self,
        crew_id: str,
        status: Optional[str] = None,
        result: Optional[str] = None,
        error: Optional[str] = None,
    ) -> Optional[CrewExecution]:
        """Actualiza estado de ejecución de crew."""
        async with self.session() as session:
            stmt = select(CrewExecution).where(CrewExecution.crew_id == crew_id)
            result_obj = await session.execute(stmt)
            execution = result_obj.scalar_one_or_none()

            if not execution:
                return None

            if status:
                execution.status = status
            if result is not None:
                execution.result = result
            if error is not None:
                execution.error = error
            if status in ("completed", "failed"):
                execution.completed_at = datetime.utcnow()
                if execution.started_at:
                    delta = execution.completed_at - execution.started_at
                    execution.duration_seconds = int(delta.total_seconds())

            await session.flush()
            return execution

    async def get_crew_execution(self, crew_id: str) -> Optional[CrewExecution]:
        """Obtiene ejecución por crew_id."""
        async with self.session() as session:
            stmt = select(CrewExecution).where(CrewExecution.crew_id == crew_id)
            result = await session.execute(stmt)
            return result.scalar_one_or_none()

    async def list_crew_executions(
        self,
        status: Optional[str] = None,
        limit: int = 50,
        offset: int = 0,
        include_deleted: bool = False,
    ) -> List[CrewExecution]:
        """Lista ejecuciones con filtros (excluye soft-deleted por default)."""
        async with self.session() as session:
            stmt = select(CrewExecution).order_by(CrewExecution.started_at.desc())
            if not include_deleted:
                stmt = stmt.where(CrewExecution.deleted_at.is_(None))
            if status:
                stmt = stmt.where(CrewExecution.status == status)
            stmt = stmt.limit(limit).offset(offset)
            result = await session.execute(stmt)
            return list(result.scalars().all())

    async def delete_crew_execution(self, crew_id: str, hard: bool = False) -> bool:
        """Soft delete (default) o hard delete de una ejecución."""
        async with self.session() as session:
            stmt = select(CrewExecution).where(CrewExecution.crew_id == crew_id)
            execution = (await session.execute(stmt)).scalar_one_or_none()
            if execution is None:
                return False

            if hard:
                await session.delete(execution)
            else:
                execution.deleted_at = datetime.utcnow()
            await session.flush()
            return True

    async def archive_executions(self, older_than_days: int = 30) -> Dict[str, Any]:
        """Archiva a JSONL las ejecuciones terminadas antiguas y las elimina.

        Escribe un fichero por ejecución con su árbol completo
        (crew + agents + tools) en `data/archive/crews_YYYYMMDD.jsonl`.
        """
        cutoff = datetime.utcnow() - timedelta(days=older_than_days)
        archive_dir = settings.data_dir / "archive"
        archive_dir.mkdir(parents=True, exist_ok=True)
        archive_path = archive_dir / f"crews_{datetime.utcnow():%Y%m%d}.jsonl"

        archived = 0
        async with self.session() as session:
            stmt = select(CrewExecution).where(
                CrewExecution.completed_at.is_not(None),
                CrewExecution.completed_at < cutoff,
            )
            executions = list((await session.execute(stmt)).scalars().all())

            for execution in executions:
                agents_stmt = select(AgentExecution).where(
                    AgentExecution.crew_execution_id == execution.id
                )
                agents = list((await session.execute(agents_stmt)).scalars().all())
                agent_ids = [a.id for a in agents]

                tools = []
                if agent_ids:
                    tools_stmt = select(ToolExecution).where(
                        ToolExecution.agent_execution_id.in_(agent_ids)
                    )
                    tools = list((await session.execute(tools_stmt)).scalars().all())

                def _row_dict(row) -> Dict[str, Any]:
                    return {
                        c.name: getattr(row, c.name)
                        for c in row.__table__.columns
                    }

                record = {
                    "crew": _row_dict(execution),
                    "agents": [_row_dict(a) for a in agents],
                    "tools": [_row_dict(t) for t in tools],
                }
                with archive_path.open("a", encoding="utf-8") as f:
                    f.write(json.dumps(record, default=str, ensure_ascii=False) + "\n")

                for tool in tools:
                    await session.delete(tool)
                for agent in agents:
                    await session.delete(agent)
                await session.delete(execution)
                archived += 1

            await session.flush()

        if archived:
            logger.info(f"Archived {archived} crew executions -> {archive_path}")
        return {"archived": archived, "file": str(archive_path)}

    async def cleanup_stale_executions(self) -> int:
        """Marca como 'failed' las ejecuciones pending/running huérfanas.

        Al arrancar un proceso nuevo ninguna ejecución previa sigue viva
        (los crews corren in-process), así que cualquier pending/running es
        residuo de un proceso que terminó abruptamente.
        """
        cleaned = 0
        for status in ("pending", "running"):
            executions = await self.list_crew_executions(status=status, limit=1000)
            for execution in executions:
                updated = await self.update_crew_execution(
                    execution.crew_id,
                    status="failed",
                    error="Ejecución huérfana: el proceso anterior terminó antes de completarla",
                )
                if updated is not None:
                    cleaned += 1

        if cleaned:
            logger.warning(f"Marked {cleaned} stale crew executions as failed")
        return cleaned

    # ============================================
    # Agent Execution CRUD
    # ============================================
    async def create_agent_execution(
        self,
        crew_execution_id: str,
        agent_name: str,
        agent_role: Optional[str] = None,
        task_description: Optional[str] = None,
        model_used: Optional[str] = None,
    ) -> AgentExecution:
        async with self.session() as session:
            execution = AgentExecution(
                crew_execution_id=crew_execution_id,
                agent_name=agent_name,
                agent_role=agent_role,
                task_description=task_description,
                model_used=model_used,
                status="running",
            )
            session.add(execution)
            await session.flush()
            return execution

    async def complete_agent_execution(
        self,
        execution_id: str,
        output_data: Optional[Dict] = None,
        error: Optional[str] = None,
        tokens_used: Optional[int] = None,
    ) -> Optional[AgentExecution]:
        async with self.session() as session:
            stmt = select(AgentExecution).where(AgentExecution.id == execution_id)
            result = await session.execute(stmt)
            execution = result.scalar_one_or_none()

            if not execution:
                return None

            execution.status = "failed" if error else "completed"
            execution.completed_at = datetime.utcnow()
            if execution.started_at:
                delta = execution.completed_at - execution.started_at
                execution.duration_seconds = int(delta.total_seconds())
            if output_data:
                execution.output_data = json.dumps(output_data)
            if error:
                execution.error = error
            if tokens_used:
                execution.tokens_used = tokens_used

            await session.flush()
            return execution

    async def get_agent_executions_for_crew(self, crew_execution_id: str) -> List[AgentExecution]:
        async with self.session() as session:
            stmt = (
                select(AgentExecution)
                .where(AgentExecution.crew_execution_id == crew_execution_id)
                .order_by(AgentExecution.started_at)
            )
            result = await session.execute(stmt)
            return list(result.scalars().all())

    # ============================================
    # Tool Execution Logging
    # ============================================
    async def log_tool_execution(
        self,
        agent_execution_id: str,
        tool_name: str,
        tool_type: str,
        input_params: Dict,
        output_result: Optional[Dict] = None,
        status: str = "success",
        error: Optional[str] = None,
        duration_ms: Optional[int] = None,
    ) -> ToolExecution:
        async with self.session() as session:
            execution = ToolExecution(
                agent_execution_id=agent_execution_id,
                tool_name=tool_name,
                tool_type=tool_type,
                input_params=json.dumps(input_params),
                output_result=json.dumps(output_result) if output_result else None,
                status=status,
                error=error,
                duration_ms=duration_ms,
            )
            session.add(execution)
            await session.flush()
            return execution

    # ============================================
    # System Events
    # ============================================
    async def log_event(
        self,
        topic: str,
        payload: Optional[Dict] = None,
        source: Optional[str] = None,
        correlation_id: Optional[str] = None,
    ) -> SystemEvent:
        async with self.session() as session:
            event = SystemEvent(
                topic=topic,
                payload=json.dumps(payload) if payload else None,
                source=source,
                correlation_id=correlation_id,
            )
            session.add(event)
            await session.flush()
            return event

    async def get_events(
        self,
        topic: Optional[str] = None,
        correlation_id: Optional[str] = None,
        limit: int = 100,
    ) -> List[SystemEvent]:
        async with self.session() as session:
            stmt = select(SystemEvent).order_by(SystemEvent.created_at.desc()).limit(limit)
            if topic:
                stmt = stmt.where(SystemEvent.topic == topic)
            if correlation_id:
                stmt = stmt.where(SystemEvent.correlation_id == correlation_id)
            result = await session.execute(stmt)
            return list(result.scalars().all())

    # ============================================
    # Agent Memory (Long-term)
    # ============================================
    async def set_memory(
        self,
        agent_name: str,
        key: str,
        value: Any,
        embedding: Optional[List[float]] = None,
    ) -> AgentMemory:
        """Guarda/actualiza memoria de agente (upsert)."""
        async with self.session() as session:
            stmt = select(AgentMemory).where(
                AgentMemory.agent_name == agent_name,
                AgentMemory.memory_key == key,
            )
            result = await session.execute(stmt)
            memory = result.scalar_one_or_none()

            if memory:
                memory.memory_value = json.dumps(value)
                memory.embedding = json.dumps(embedding) if embedding else None
                memory.accessed_at = datetime.utcnow()
                memory.access_count += 1
            else:
                memory = AgentMemory(
                    agent_name=agent_name,
                    memory_key=key,
                    memory_value=json.dumps(value),
                    embedding=json.dumps(embedding) if embedding else None,
                )
                session.add(memory)

            await session.flush()
            return memory

    async def get_memory(self, agent_name: str, key: str) -> Optional[Any]:
        """Obtiene valor de memoria."""
        async with self.session() as session:
            stmt = select(AgentMemory).where(
                AgentMemory.agent_name == agent_name,
                AgentMemory.memory_key == key,
            )
            result = await session.execute(stmt)
            memory = result.scalar_one_or_none()

            if memory:
                memory.accessed_at = datetime.utcnow()
                memory.access_count += 1
                await session.flush()
                return json.loads(memory.memory_value)
            return None

    async def search_memory(
        self,
        agent_name: str,
        query: str,
        limit: int = 10,
    ) -> List[AgentMemory]:
        """Búsqueda simple por texto en claves/valores (para embeddings usar vector DB)."""
        async with self.session() as session:
            stmt = (
                select(AgentMemory)
                .where(AgentMemory.agent_name == agent_name)
                .where(
                    (AgentMemory.memory_key.ilike(f"%{query}%")) |
                    (AgentMemory.memory_value.ilike(f"%{query}%"))
                )
                .order_by(AgentMemory.accessed_at.desc())
                .limit(limit)
            )
            result = await session.execute(stmt)
            return list(result.scalars().all())

    # ============================================
    # Analytics / Stats
    # ============================================
    async def get_stats(self) -> Dict[str, Any]:
        """Estadísticas generales del sistema."""
        async with self.session() as session:
            stats = {}

            # Crew executions
            stmt = select(func.count(CrewExecution.id))
            stats["total_crews"] = (await session.execute(stmt)).scalar()

            stmt = select(func.count(CrewExecution.id)).where(CrewExecution.status == "completed")
            stats["completed_crews"] = (await session.execute(stmt)).scalar()

            stmt = select(func.count(CrewExecution.id)).where(CrewExecution.status == "failed")
            stats["failed_crews"] = (await session.execute(stmt)).scalar()

            # Avg duration
            stmt = select(func.avg(CrewExecution.duration_seconds)).where(
                CrewExecution.duration_seconds.is_not(None)
            )
            stats["avg_duration_seconds"] = (await session.execute(stmt)).scalar()

            # Agent executions
            stmt = select(func.count(AgentExecution.id))
            stats["total_agent_executions"] = (await session.execute(stmt)).scalar()

            # Tool executions
            stmt = select(func.count(ToolExecution.id))
            stats["total_tool_calls"] = (await session.execute(stmt)).scalar()

            return stats


# ============================================
# Instancia global singleton
# ============================================
persistence = PersistenceLayer()


# ============================================
# Helpers de alto nivel (para uso en main.py, crews, etc.)
# ============================================
async def save_execution(data: Dict[str, Any]) -> str:
    """Helper simple: guarda o actualiza ejecución de crew. Retorna crew_id."""
    crew_id = data.get("crew_id") or str(uuid.uuid4())

    if data.get("status") == "running" and "tema" in data:
        # Crear nuevo
        await persistence.create_crew_execution(
            crew_id=crew_id,
            tema=data["tema"],
            config=data.get("config"),
        )
    else:
        # Actualizar existente
        await persistence.update_crew_execution(
            crew_id=crew_id,
            status=data.get("status"),
            result=data.get("result"),
            error=data.get("error"),
        )

    return crew_id


async def get_execution(crew_id: str) -> Optional[Dict[str, Any]]:
    """Helper: obtiene ejecución completa con agentes y herramientas."""
    crew = await persistence.get_crew_execution(crew_id)
    if not crew:
        return None

    agents = await persistence.get_agent_executions_for_crew(crew.id)

    return {
        "crew_id": crew.crew_id,
        "tema": crew.tema,
        "config": json.loads(crew.config) if crew.config else None,
        "status": crew.status,
        "result": crew.result,
        "error": crew.error,
        "started_at": crew.started_at.isoformat() if crew.started_at else None,
        "completed_at": crew.completed_at.isoformat() if crew.completed_at else None,
        "duration_seconds": crew.duration_seconds,
        "agents": [
            {
                "id": a.id,
                "name": a.agent_name,
                "role": a.agent_role,
                "task": a.task_description,
                "status": a.status,
                "input": json.loads(a.input_data) if a.input_data else None,
                "output": json.loads(a.output_data) if a.output_data else None,
                "error": a.error,
                "duration_seconds": a.duration_seconds,
                "tokens": a.tokens_used,
                "model": a.model_used,
            }
            for a in agents
        ],
    }