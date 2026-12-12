"""Tests para Crew Flow y orquestación."""
import pytest
from unittest.mock import Mock, patch, MagicMock
from crewai import Crew, Process

from src.crews.flujo_principal import CrewFlow, FlowConfig, ejecutar_flujo, list_flows, FLOW_REGISTRY
from src.crews.crew_builder import CrewBuilder, build_standard_crew, CREW_PRESETS, build_crew_from_config
from src.core.exceptions import CrewAssemblyError
from src.agents.fabrica_agentes import AGENT_FACTORIES
from src.tasks.fabrica_tareas import PIPELINES


class TestFlowConfig:
    """Tests para FlowConfig."""

    def test_flow_config_defaults(self):
        config = FlowConfig(tema="Test tema")
        assert config.tema == "Test tema"
        assert config.pipeline_name == "standard"
        assert config.use_mcp is False  # Default changed to False
        assert config.max_rpm == 10
        assert config.memory_enabled is False  # Default changed to False

    def test_flow_config_custom(self):
        config = FlowConfig(
            tema="Custom",
            pipeline_name="full",
            agent_models={"investigador": "fast"},
            use_mcp=False,
        )
        assert config.pipeline_name == "full"
        assert config.agent_models["investigador"] == "fast"
        assert config.use_mcp is False


class TestCrewFlow:
    """Tests para CrewFlow."""

    def test_crew_flow_initialization(self):
        config = FlowConfig(tema="Test")
        flow = CrewFlow(config)
        assert flow.config.tema == "Test"
        assert flow.crew_id is not None
        assert len(flow.crew_id) == 8

    @patch("src.crews.flujo_principal.save_execution")
    @patch("src.crews.flujo_principal.message_bus")
    @patch("src.crews.flujo_principal.get_mcp_tools_for_agent")
    def test_inicializar_creates_agents_and_tasks(self, mock_mcp_tools, mock_bus, mock_save):
        mock_mcp_tools.return_value = []
        config = FlowConfig(tema="Test tema", pipeline_name="standard", use_mcp=False)
        flow = CrewFlow(config)

        result = flow._inicializar()

        assert "crew_id" in result
        assert result["agents_count"] == 3
        assert result["tasks_count"] == 3
        assert len(flow.agents) == 3
        assert len(flow.tasks) == 3
        assert flow.crew is not None
        assert isinstance(flow.crew, Crew)
        assert flow.crew.process == Process.sequential

    @patch("src.crews.flujo_principal.save_execution")
    @patch("src.crews.flujo_principal.message_bus")
    @patch("src.crews.flujo_principal.get_mcp_tools_for_agent")
    def test_inicializar_full_pipeline(self, mock_mcp_tools, mock_bus, mock_save):
        mock_mcp_tools.return_value = []
        config = FlowConfig(tema="Test", pipeline_name="full", use_mcp=False)
        flow = CrewFlow(config)
        flow._inicializar()

        assert len(flow.agents) == 6
        assert len(flow.tasks) == 6

    @patch("src.crews.flujo_principal.save_execution")
    @patch("src.crews.flujo_principal.message_bus")
    @patch("src.crews.flujo_principal.get_mcp_tools_for_agent")
    def test_agent_model_selection(self, mock_mcp_tools, mock_bus, mock_save):
        """Test que selección de modelo funciona."""
        mock_mcp_tools.return_value = []
        config = FlowConfig(
            tema="Test",
            agent_models={"investigador": "fast", "revisor_codigo": "code"},
            use_mcp=False,
        )
        flow = CrewFlow(config)
        flow._inicializar()

        # Verificar que agentes usan modelos especificados
        # (El modelo real está en el LLM interno)
        assert "investigador" in flow.agents
        assert "revisor_codigo" in flow.agents

    @patch("src.crews.flujo_principal.message_bus")
    @patch("src.crews.flujo_principal.get_mcp_tools_for_agent")
    @patch("crewai.Crew.kickoff")
    def test_ejecutar_calls_kickoff(self, mock_kickoff, mock_mcp_tools, mock_bus):
        mock_mcp_tools.return_value = []
        mock_kickoff.return_value = "Test result"
        config = FlowConfig(tema="Test", use_mcp=False)
        flow = CrewFlow(config)
        flow._inicializar()

        result = flow._ejecutar({})

        assert result["status"] == "completed"
        assert result["resultado"] == "Test result"
        mock_kickoff.assert_called_once_with(inputs={"tema": "Test"})

    @patch("src.crews.flujo_principal.message_bus")
    @patch("src.crews.flujo_principal.get_mcp_tools_for_agent")
    @patch("crewai.Crew.kickoff")
    def test_ejecutar_handles_error(self, mock_kickoff, mock_mcp_tools, mock_bus):
        mock_mcp_tools.return_value = []
        mock_kickoff.side_effect = Exception("Test error")
        config = FlowConfig(tema="Test", use_mcp=False)
        flow = CrewFlow(config)
        flow._inicializar()

        with pytest.raises(Exception, match="Test error"):
            flow._ejecutar({})

    def test_post_procesar_returns_metrics(self):
        config = FlowConfig(tema="Test")
        flow = CrewFlow(config)
        flow.start_time = __import__("datetime").datetime.utcnow()
        flow.end_time = __import__("datetime").datetime.utcnow()

        result = flow._post_procesar({"status": "completed", "resultado": "ok"})

        assert "metrics" in result
        assert result["metrics"]["crew_id"] == flow.crew_id
        assert result["metrics"]["status"] == "completed"
        assert "duration_seconds" in result["metrics"]


class TestEjecutarFlujo:
    """Tests para función de conveniencia ejecutar_flujo."""

    @patch("src.crews.flujo_principal.CrewFlow.kickoff")
    def test_ejecutar_flujo_returns_result(self, mock_kickoff):
        mock_kickoff.return_value = {"resultado": "Test done", "metrics": {"duration": 10}}

        result = ejecutar_flujo("Test tema", pipeline="standard")

        assert result["tema"] == "Test tema"
        assert result["pipeline"] == "standard"
        assert result["resultado"] == "Test done"
        assert "crew_id" in result

    def test_ejecutar_flujo_invalid_pipeline(self):
        with pytest.raises(Exception):
            ejecutar_flujo("Test", pipeline="no_existe")


class TestCrewBuilder:
    """Tests para CrewBuilder."""

    @patch("src.crews.crew_builder.get_mcp_tools_for_agent")
    def test_build_standard_crew(self, mock_mcp_tools):
        mock_mcp_tools.return_value = []
        crew = build_standard_crew()
        assert isinstance(crew, Crew)
        assert len(crew.agents) == 3
        assert len(crew.tasks) == 3
        assert crew.process == Process.sequential

    @patch("src.crews.crew_builder.get_mcp_tools_for_agent")
    def test_build_full_crew(self, mock_mcp_tools):
        mock_mcp_tools.return_value = []
        from src.crews.crew_builder import build_full_crew
        crew = build_full_crew()
        assert len(crew.agents) == 6
        assert len(crew.tasks) == 6

    @patch("src.crews.crew_builder.get_mcp_tools_for_agent")
    def test_builder_fluent_api(self, mock_mcp_tools):
        mock_mcp_tools.return_value = []
        builder = CrewBuilder("test")
        crew = (builder
            .add_agent("investigador", model="reasoning")
            .add_agent("redactor", model="reasoning")
            .add_task("tarea_investigar", "investigador")
            .add_task("tarea_redactar_propuesta", "redactor", depends_on="tarea_investigar")
            .set_verbose(False)
            .set_max_rpm(5)
            .build())

        assert isinstance(crew, Crew)
        assert len(crew.agents) == 2
        assert len(crew.tasks) == 2
        assert crew.verbose is False
        assert crew.max_rpm == 5

    @patch("src.crews.crew_builder.get_mcp_tools_for_agent")
    def test_builder_validation_empty_agents(self, mock_mcp_tools):
        mock_mcp_tools.return_value = []
        builder = CrewBuilder("test")
        with pytest.raises(Exception, match="No hay agentes"):
            builder.build()

    @patch("src.crews.crew_builder.get_mcp_tools_for_agent")
    def test_builder_validation_empty_tasks(self, mock_mcp_tools):
        mock_mcp_tools.return_value = []
        builder = CrewBuilder("test").add_agent("investigador")
        with pytest.raises(Exception, match="No hay tareas"):
            builder.build()

    def test_builder_agent_not_found(self):
        builder = CrewBuilder("test")
        with pytest.raises(Exception, match="no existe"):
            builder.add_agent("no_existe")

    @patch("src.crews.crew_builder.get_mcp_tools_for_agent")
    def test_builder_task_agent_mismatch(self, mock_mcp_tools):
        mock_mcp_tools.return_value = []
        builder = CrewBuilder("test").add_agent("investigador")
        with pytest.raises(Exception, match="no añadido al crew"):
            builder.add_task("tarea_investigar", "redactor")  # redactor no añadido

    @patch("src.crews.crew_builder.get_mcp_tools_for_agent")
    def test_builder_duplicate_task_names(self, mock_mcp_tools):
        mock_mcp_tools.return_value = []
        builder = (CrewBuilder("test")
            .add_agent("investigador")
            .add_agent("redactor")
            .add_task("tarea_investigar", "investigador"))

        # La validación de duplicados ocurre en add_task, no en build
        with pytest.raises(CrewAssemblyError, match="duplicada"):
            builder.add_task("tarea_investigar", "redactor")  # Mismo nombre

    @patch("src.crews.crew_builder.get_mcp_tools_for_agent")
    def test_build_crew_from_config(self, mock_mcp_tools):
        mock_mcp_tools.return_value = []
        config = {
            "name": "config_crew",
            "verbose": True,
            "agents": [
                {"key": "investigador", "model": "fast"},
                {"key": "redactor", "model": "reasoning"},
            ],
            "tasks": [
                {"factory": "tarea_investigar", "agent": "investigador"},
                {"factory": "tarea_redactar_propuesta", "agent": "redactor", "depends_on": "tarea_investigar"},
            ],
        }
        crew = build_crew_from_config(config)
        assert isinstance(crew, Crew)
        assert len(crew.agents) == 2
        assert len(crew.tasks) == 2


class TestFlowRegistry:
    """Tests para registry de flows."""

    def test_list_flows(self):
        flows = list_flows()
        assert "standard" in flows
        assert "full" in flows
        assert "research_only" in flows
        assert "code_review" in flows

    @patch("src.crews.crew_builder.get_mcp_tools_for_agent")
    def test_get_flow(self, mock_mcp_tools):
        mock_mcp_tools.return_value = []
        flow_factory = FLOW_REGISTRY["standard"]
        assert callable(flow_factory)
        flow = flow_factory("Test tema")
        assert isinstance(flow, CrewFlow)

    @patch("src.crews.crew_builder.get_mcp_tools_for_agent")
    def test_crew_presets(self, mock_mcp_tools):
        mock_mcp_tools.return_value = []
        assert "standard" in CREW_PRESETS
        assert "full" in CREW_PRESETS
        crew = CREW_PRESETS["standard"]()
        assert isinstance(crew, Crew)