"""Tests para factories de agentes y tareas."""
import pytest
from crewai import Agent, Task
from src.agents.fabrica_agentes import (
    crear_investigador,
    crear_redactor,
    crear_revisor_codigo,
    AGENT_FACTORIES,
    get_agent_factory,
    list_agent_types,
)
from src.tasks.fabrica_tareas import (
    tarea_investigar,
    tarea_redactar_propuesta,
    tarea_revisar_codigo,
    PIPELINES,
    get_pipeline,
    list_pipelines,
)
from src.agents.registry import agent_registry
from src.tools.herramientas import get_available_tools


class TestAgentFactory:
    """Tests para factory de agentes."""

    def test_crear_investigador_returns_agent(self):
        agent = crear_investigador()
        assert isinstance(agent, Agent)
        assert agent.role == "Investigador Técnico Senior"
        assert agent.allow_delegation is False
        assert agent.max_iter == 5

    def test_crear_redactor_returns_agent(self):
        agent = crear_redactor()
        assert isinstance(agent, Agent)
        assert agent.role == "Arquitecto de Documentación Técnica"

    def test_crear_revisor_codigo_returns_agent(self):
        agent = crear_revisor_codigo()
        assert isinstance(agent, Agent)
        assert agent.role == "Senior Code Reviewer & Architect"
        # Check model via llm.model attribute
        assert hasattr(agent.llm, 'model')
        assert "codellama" in str(agent.llm.model).lower() or "llama3" in str(agent.llm.model).lower()

    def test_agent_model_override(self):
        """Test override de modelo."""
        agent = crear_investigador(modelo="fast")
        # Check model via llm.model attribute
        assert hasattr(agent.llm, 'model')
        # The model key "fast" maps to a specific model in settings
        model_str = str(agent.llm.model).lower()
        # Just verify it's a valid model string (the exact model depends on .env config)
        assert "ollama" in model_str or "llama" in model_str

    def test_agent_custom_tools(self):
        """Test inyección de tools personalizadas."""
        custom_tools = get_available_tools(["read_file", "write_file", "list_files"])
        agent = crear_investigador(herramientas=custom_tools)
        tool_names = [t.name for t in agent.tools]
        assert "read_file" in tool_names
        assert "write_file" in tool_names

    def test_agent_no_tools_allowed(self):
        """Test agente sin tools."""
        agent = crear_investigador(herramientas=[])
        assert len(agent.tools) == 0

    def test_AGENT_FACTORIES_registry(self):
        """Test que registry tiene todos los factories esperados."""
        expected = ["investigador", "redactor", "revisor_codigo", "planificador", "arquitecto", "tester"]
        for key in expected:
            assert key in AGENT_FACTORIES
            assert callable(AGENT_FACTORIES[key])

    def test_get_agent_factory(self):
        """Test get_agent_factory."""
        factory = get_agent_factory("investigador")
        assert callable(factory)
        agent = factory()
        assert isinstance(agent, Agent)

    def test_get_agent_factory_invalid_raises(self):
        """Test factory inválido lanza error."""
        from src.core.exceptions import AgentCreationError
        with pytest.raises(AgentCreationError):
            get_agent_factory("no_existe")

    def test_list_agent_types(self):
        """Test list_agent_types retorna metadata completa."""
        types = list_agent_types()
        assert "investigador" in types
        info = types["investigador"]
        assert "name" in info
        assert "role" in info
        assert "description" in info
        assert "tags" in info
        assert "default_model" in info
        assert "default_tools" in info


class TestTaskFactory:
    """Tests para factory de tareas."""

    def test_tarea_investigar_returns_task(self):
        agent = crear_investigador()
        task = tarea_investigar(agent)
        assert isinstance(task, Task)
        assert task.agent == agent
        assert "Analiza" in task.description or "requisitos" in task.description.lower()

    def test_tarea_redactar_propuesta_requires_context(self):
        """Test que redacción requiere tarea previa."""
        agent = crear_redactor()
        task_investigar = tarea_investigar(crear_investigador())
        task = tarea_redactar_propuesta(agent, task_investigar)
        assert isinstance(task, Task)
        assert task.context == [task_investigar]

    def test_tarea_revisar_codigo_requires_context(self):
        agent = crear_revisor_codigo()
        task_previa = tarea_redactar_propuesta(crear_redactor(), tarea_investigar(crear_investigador()))
        task = tarea_revisar_codigo(agent, task_previa)
        assert isinstance(task, Task)
        assert task.context == [task_previa]

    def test_task_output_file_set(self):
        """Test que output_file se configura."""
        agent = crear_investigador()
        task = tarea_investigar(agent)
        assert task.output_file is not None
        assert "outputs/investigacion_" in task.output_file

    def test_PIPELINES_registry(self):
        """Test que pipelines registry tiene los esperados."""
        expected = ["standard", "full", "code_review", "research_only"]
        for name in expected:
            assert name in PIPELINES
            steps = PIPELINES[name]
            assert len(steps) > 0
            for agent_key, task_factory in steps:
                assert agent_key in AGENT_FACTORIES
                assert callable(task_factory)

    def test_get_pipeline(self):
        """Test get_pipeline."""
        steps = get_pipeline("standard")
        assert len(steps) == 3
        assert steps[0][0] == "investigador"
        assert steps[1][0] == "redactor"
        assert steps[2][0] == "revisor_codigo"

    def test_get_pipeline_invalid_raises(self):
        """Test pipeline inválido lanza error."""
        from src.core.exceptions import TaskCreationError
        with pytest.raises(TaskCreationError):
            get_pipeline("no_existe")

    def test_list_pipelines(self):
        """Test list_pipelines retorna metadata."""
        pipelines = list_pipelines()
        assert "standard" in pipelines
        info = pipelines["standard"]
        assert "steps" in info
        assert "agents" in info
        assert "tasks" in info


class TestAgentRegistry:
    """Tests para AgentRegistry singleton."""

    def test_registry_singleton(self):
        """Test que registry es singleton."""
        from src.agents.registry import AgentRegistry
        reg1 = AgentRegistry()
        reg2 = AgentRegistry()
        assert reg1 is reg2

    def test_registry_has_builtin_agents(self):
        """Test que registry tiene agents built-in."""
        factories = agent_registry.list_factories()
        assert len(factories) >= 6
        keys = [f.key for f in factories]
        assert "investigador" in keys
        assert "redactor" in keys

    def test_create_agent_caches_instance(self):
        """Test que create_agent cachea instancia."""
        agent1 = agent_registry.create_agent("investigador", "test_1")
        agent2 = agent_registry.get_agent("test_1")
        assert agent1 is agent2

    def test_get_or_create_agent(self):
        """Test get_or_create_agent."""
        agent1 = agent_registry.get_or_create_agent("investigador", "test_2")
        agent2 = agent_registry.get_or_create_agent("investigador", "test_2")
        assert agent1 is agent2

    def test_find_by_tag(self):
        """Test búsqueda por tag."""
        results = agent_registry.find_by_tag("research")
        assert len(results) > 0
        assert any("investigador" in r.key for r in results)

    def test_find_by_role(self):
        """Test búsqueda por role."""
        results = agent_registry.find_by_role("investigador")
        assert len(results) > 0

    def test_activate_deactivate(self):
        """Test activación/desactivación."""
        agent_registry.deactivate("investigador")
        active = agent_registry.list_factories(active_only=True)
        assert not any(f.key == "investigador" for f in active)

        agent_registry.activate("investigador")
        active = agent_registry.list_factories(active_only=True)
        assert any(f.key == "investigador" for f in active)

    def test_get_stats(self):
        """Test estadísticas."""
        stats = agent_registry.get_stats()
        assert "total_factories" in stats
        assert "active_factories" in stats
        assert "cached_instances" in stats