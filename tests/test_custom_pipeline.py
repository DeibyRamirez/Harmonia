"""Tests del pipeline multi-agente basado en perfiles `.md`."""
from __future__ import annotations

from unittest.mock import Mock, patch

import pytest

from src.crews import flujo_principal
from src.crews.flujo_principal import CrewFlow, FlowConfig, validate_pipeline_config


def test_validate_custom_pipeline(monkeypatch):
    monkeypatch.setattr(
        "src.agents.custom_agents.get_custom_agent",
        lambda agent_id: {"agent_id": agent_id, "name": agent_id, "role": "Rol"},
    )
    validate_pipeline_config(
        "custom_pipeline",
        {
            "custom_pipeline": [
                {"agent_id": "custom:analista", "task": "Analiza"},
                {"agent_id": "redactor", "task": "Redacta"},
            ]
        },
    )

    with pytest.raises(ValueError):
        validate_pipeline_config("custom_pipeline", {"custom_pipeline": []})
    with pytest.raises(ValueError):
        validate_pipeline_config(
            "custom_pipeline", {"custom_pipeline": [{"task": "sin agente"}]}
        )


def test_custom_pipeline_builds_chained_tasks():
    config = FlowConfig(
        tema="Tema general",
        pipeline_name="custom_pipeline",
        custom_pipeline=[
            {"agent_id": "custom:analista", "task": "Analiza el tema"},
            {
                "agent_id": "custom:redactor",
                "task": "Redacta el resultado",
                "max_iter": 12,
            },
        ],
        verbose=False,
    )
    flow = CrewFlow(config)

    agents = []
    tasks = []
    agent_kwargs = []

    def fake_agent(agent_id, **kwargs):
        agent = Mock()
        agent.role = f"role-{agent_id}-{len(agents)}"
        agent.id = agent_id
        agents.append(agent)
        agent_kwargs.append({"agent_id": agent_id, **kwargs})
        return agent

    def fake_task(agent, text, context=None):
        task = Mock()
        task.agent = agent
        task.description = text
        task.context = list(context or [])
        tasks.append(task)
        return task

    with patch(
        "src.agents.custom_agents.build_custom_crew_agent", side_effect=fake_agent
    ), patch(
        "src.agents.custom_agents.build_custom_crew_task", side_effect=fake_task
    ), patch.object(
        flujo_principal, "_save_execution_sync"
    ), patch.object(
        flujo_principal, "Crew"
    ) as crew_cls:
        crew_cls.return_value = Mock()
        result = flow._inicializar()

    assert result["agents_count"] == 2
    assert result["tasks_count"] == 2
    assert [task.description for task in tasks] == [
        "Analiza el tema",
        "Redacta el resultado",
    ]
    assert tasks[0].context == []
    assert tasks[1].context == [tasks[0]]
    assert [agent.id for agent in agents] == [
        "custom:analista",
        "custom:redactor",
    ]
    # Cada paso puede ampliar su presupuesto de iteraciones para tareas con tools
    # (p. ej. un agente que escribe varios archivos y ejecuta pruebas).
    assert [item["max_iter"] for item in agent_kwargs] == [5, 12]


def test_custom_pipeline_default_is_none():
    assert FlowConfig(tema="x").custom_pipeline is None
