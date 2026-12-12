"""Tests para capa de persistencia."""
import pytest
import asyncio
import uuid
import aiosqlite
from src.core.persistence import (
    persistence,
    save_execution,
    get_execution,
    CrewExecution,
    AgentExecution,
    ToolExecution,
    SystemEvent,
    AgentMemory,
)


def unique_crew_id(prefix: str = "x") -> str:
    """Genera un crew_id único para tests (siempre con prefijo 'test_' para cleanup)."""
    return f"test_{prefix}_{uuid.uuid4().hex[:8]}"


async def cleanup_test_data():
    """Limpia datos de test de la base de datos."""
    async with aiosqlite.connect("./data/sistema_agentes.db") as db:
        await db.execute("DELETE FROM crewexecution WHERE crew_id LIKE 'test_%'")
        # agentexecution usa crew_execution_id, no crew_id - eliminamos por crew_execution_id de crews de test
        await db.execute("""
            DELETE FROM agentexecution 
            WHERE crew_execution_id IN (
                SELECT id FROM crewexecution WHERE crew_id LIKE 'test_%'
            )
        """)
        await db.execute("""
            DELETE FROM toolexecution 
            WHERE agent_execution_id IN (
                SELECT id FROM agentexecution 
                WHERE crew_execution_id IN (
                    SELECT id FROM crewexecution WHERE crew_id LIKE 'test_%'
                )
            )
        """)
        await db.commit()


class TestPersistenceLayer:
    """Tests para PersistenceLayer singleton."""

    def test_persistence_singleton(self):
        from src.core.persistence import PersistenceLayer
        p1 = PersistenceLayer()
        p2 = PersistenceLayer()
        assert p1 is p2

    @pytest.mark.asyncio
    async def test_init_db_creates_tables(self):
        await persistence.init_db()
        await cleanup_test_data()
        # Si no lanza excepción, las tablas se crearon

    @pytest.mark.asyncio
    async def test_create_and_get_crew_execution(self):
        await cleanup_test_data()
        crew_id = unique_crew_id("create_get")
        execution = await persistence.create_crew_execution(
            crew_id=crew_id,
            tema="Test tema",
            config={"pipeline": "standard"},
        )

        assert execution.crew_id == crew_id
        assert execution.tema == "Test tema"
        assert execution.status == "pending"

        # Obtener
        fetched = await persistence.get_crew_execution(crew_id)
        assert fetched is not None
        assert fetched.crew_id == crew_id
        assert fetched.tema == "Test tema"
        await cleanup_test_data()

    @pytest.mark.asyncio
    async def test_update_crew_execution(self):
        await cleanup_test_data()
        crew_id = unique_crew_id("update")
        await persistence.create_crew_execution(crew_id=crew_id, tema="Test")

        # Actualizar a completed
        updated = await persistence.update_crew_execution(
            crew_id=crew_id,
            status="completed",
            result="Test result",
        )

        assert updated is not None
        assert updated.status == "completed"
        assert updated.result == "Test result"
        assert updated.completed_at is not None
        assert updated.duration_seconds is not None
        await cleanup_test_data()

    @pytest.mark.asyncio
    async def test_list_crew_executions(self):
        await cleanup_test_data()
        # Crear varias
        for i in range(3):
            await persistence.create_crew_execution(
                crew_id=unique_crew_id(f"list_{i}"),
                tema=f"Tema {i}",
                config={},
            )

        executions = await persistence.list_crew_executions(limit=10)
        assert len(executions) >= 3

        # Filtrar por status
        pending = await persistence.list_crew_executions(status="pending", limit=10)
        assert all(e.status == "pending" for e in pending)
        await cleanup_test_data()

    @pytest.mark.asyncio
    async def test_agent_execution_lifecycle(self):
        await cleanup_test_data()
        crew_id = unique_crew_id("agent_lifecycle")
        crew_exec = await persistence.create_crew_execution(crew_id=crew_id, tema="Test")

        # Crear agent execution
        agent_exec = await persistence.create_agent_execution(
            crew_execution_id=crew_exec.id,
            agent_name="investigador",
            agent_role="Investigador Técnico",
            task_description="Investigar X",
            model_used="reasoning",
        )

        assert agent_exec.status == "running"

        # Completar
        completed = await persistence.complete_agent_execution(
            execution_id=agent_exec.id,
            output_data={"hallazgos": ["a", "b"]},
            tokens_used=150,
        )

        assert completed.status == "completed"
        assert completed.output_data is not None
        assert completed.tokens_used == 150
        assert completed.duration_seconds is not None

        # Listar por crew
        agents = await persistence.get_agent_executions_for_crew(crew_exec.id)
        assert len(agents) == 1
        assert agents[0].id == agent_exec.id
        await cleanup_test_data()

    @pytest.mark.asyncio
    async def test_tool_execution_logging(self):
        await cleanup_test_data()
        crew_id = unique_crew_id("tool_logging")
        crew_exec = await persistence.create_crew_execution(crew_id=crew_id, tema="Test")
        agent_exec = await persistence.create_agent_execution(
            crew_execution_id=crew_exec.id,
            agent_name="test_agent",
        )

        # Log tool execution
        tool_exec = await persistence.log_tool_execution(
            agent_execution_id=agent_exec.id,
            tool_name="read_file",
            tool_type="local",
            input_params={"path": "test.txt"},
            output_result={"content": "hello"},
            status="success",
            duration_ms=50,
        )

        assert tool_exec.tool_name == "read_file"
        assert tool_exec.status == "success"
        assert tool_exec.duration_ms == 50
        await cleanup_test_data()

    @pytest.mark.asyncio
    async def test_system_event_logging(self):
        await cleanup_test_data()
        event = await persistence.log_event(
            topic="test.topic",
            payload={"key": "value"},
            source="test",
            correlation_id="corr_123",
        )

        assert event.topic == "test.topic"
        assert event.correlation_id == "corr_123"

        # Obtener eventos
        events = await persistence.get_events(topic="test.topic", limit=10)
        assert len(events) >= 1
        assert events[0].topic == "test.topic"
        await cleanup_test_data()

    @pytest.mark.asyncio
    async def test_agent_memory_crud(self):
        await cleanup_test_data()
        # Set memory
        memory = await persistence.set_memory(
            agent_name="investigador",
            key="preferencia_estilo",
            value={"formato": "markdown", "idioma": "es"},
        )

        assert memory.agent_name == "investigador"
        assert memory.memory_key == "preferencia_estilo"

        # Get memory
        value = await persistence.get_memory("investigador", "preferencia_estilo")
        assert value == {"formato": "markdown", "idioma": "es"}

        # Update memory (upsert)
        memory2 = await persistence.set_memory(
            agent_name="investigador",
            key="preferencia_estilo",
            value={"formato": "markdown", "idioma": "en"},  # Cambio
        )
        assert memory2.access_count >= 1  # Incrementado

        # Search memory
        results = await persistence.search_memory("investigador", "markdown")
        assert len(results) >= 1
        await cleanup_test_data()

    @pytest.mark.asyncio
    async def test_get_stats(self):
        await cleanup_test_data()
        stats = await persistence.get_stats()
        assert "total_crews" in stats
        assert "completed_crews" in stats
        assert "failed_crews" in stats
        assert "avg_duration_seconds" in stats
        assert "total_agent_executions" in stats
        assert "total_tool_calls" in stats
        await cleanup_test_data()

    @pytest.mark.asyncio
    async def test_cleanup_stale_executions(self):
        await cleanup_test_data()
        crew_id = unique_crew_id("stale")
        await persistence.create_crew_execution(crew_id=crew_id, tema="Stale test")

        cleaned = await persistence.cleanup_stale_executions()
        assert cleaned >= 1

        fetched = await persistence.get_crew_execution(crew_id)
        assert fetched is not None
        assert fetched.status == "failed"
        assert "huérfana" in (fetched.error or "")
        await cleanup_test_data()

    @pytest.mark.asyncio
    async def test_soft_delete(self):
        await cleanup_test_data()
        crew_id = unique_crew_id("softdel")
        await persistence.create_crew_execution(crew_id=crew_id, tema="Soft delete")

        assert await persistence.delete_crew_execution(crew_id) is True

        fetched = await persistence.get_crew_execution(crew_id)
        assert fetched is not None
        assert fetched.deleted_at is not None

        listed = await persistence.list_crew_executions(limit=1000)
        assert all(e.crew_id != crew_id for e in listed)

        listed_all = await persistence.list_crew_executions(limit=1000, include_deleted=True)
        assert any(e.crew_id == crew_id for e in listed_all)

        assert await persistence.delete_crew_execution("no_existe_xyz") is False
        await cleanup_test_data()

    @pytest.mark.asyncio
    async def test_archive_executions(self):
        await cleanup_test_data()
        crew_id = unique_crew_id("archivable")
        await persistence.create_crew_execution(crew_id=crew_id, tema="Viejo")
        await persistence.update_crew_execution(crew_id, status="completed", result="ok")

        # Forzar completed_at antiguo directamente
        import aiosqlite

        async with aiosqlite.connect("./data/sistema_agentes.db") as db:
            await db.execute(
                "UPDATE crewexecution SET completed_at = ? WHERE crew_id = ?",
                ("2020-01-01 00:00:00", crew_id),
            )
            await db.commit()

        result = await persistence.archive_executions(older_than_days=30)
        assert result["archived"] >= 1
        assert (await persistence.get_crew_execution(crew_id)) is None
        await cleanup_test_data()


class TestHelpers:
    """Tests para helpers de alto nivel."""

    @pytest.mark.asyncio
    async def test_save_execution_creates_new(self):
        await cleanup_test_data()
        crew_id = unique_crew_id("helper_create")
        crew_id = await save_execution({
            "crew_id": crew_id,
            "tema": "Test helper",
            "config": {"pipeline": "standard"},
            "status": "running",
        })
        assert crew_id.startswith("test_helper_create_")

        exec_data = await get_execution(crew_id)
        assert exec_data is not None
        assert exec_data["tema"] == "Test helper"
        # Status is set to "pending" initially by create_crew_execution
        assert exec_data["status"] in ("pending", "running")
        await cleanup_test_data()

    @pytest.mark.asyncio
    async def test_save_execution_updates_existing(self):
        await cleanup_test_data()
        # Crear primero
        crew_id = unique_crew_id("helper_update")
        await save_execution({
            "crew_id": crew_id,
            "tema": "Test update",
            "status": "running",
        })

        # Actualizar
        crew_id = await save_execution({
            "crew_id": crew_id,
            "status": "completed",
            "result": "Done!",
        })

        exec_data = await get_execution(crew_id)
        assert exec_data["status"] == "completed"
        assert exec_data["result"] == "Done!"
        assert exec_data["completed_at"] is not None
        await cleanup_test_data()

    @pytest.mark.asyncio
    async def test_get_execution_returns_full_structure(self):
        await cleanup_test_data()
        crew_id = unique_crew_id("helper_full")
        await save_execution({
            "crew_id": crew_id,
            "tema": "Full test",
            "status": "running",
        })

        # Añadir agent execution manualmente para test completo
        crew_exec = await persistence.get_crew_execution(crew_id)
        await persistence.create_agent_execution(
            crew_execution_id=crew_exec.id,
            agent_name="investigador",
            agent_role="Investigador",
        )

        exec_data = await get_execution(crew_id)
        assert "agents" in exec_data
        assert len(exec_data["agents"]) == 1
        assert exec_data["agents"][0]["name"] == "investigador"
        await cleanup_test_data()