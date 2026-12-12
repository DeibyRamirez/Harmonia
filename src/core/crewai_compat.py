"""Parches de compatibilidad para CrewAI 0.80 con modelos Ollama pequeños.

PROBLEMA:
    Los modelos pequeños (llama3.2:3b) a veces emiten el `Action Input` como
    JSON *entre comillas* (double-encoded): `"{\\"query\\": \\"SELECT ...\\"}"`.
    El parser de CrewAI 0.80 (`ToolUsage._validate_tool_input`) hace
    `ast.literal_eval`, obtiene un `str` (no un dict) y NO intenta decodificarlo
    de nuevo -> el agente recibe "the Action Input is not a valid key, value
    dictionary" y entra en un bucle de reintentos de minutos/horas.

SOLUCIÓN:
    Monkeypatch de `ToolUsage._original_tool_calling` con un parser tolerante:
    - JSON normal: {"query": "..."}
    - JSON entre comillas: "{\\"query\\": \\"...\\"}"
    - JSON con escapes: {\\"query\\": \\"...\\"}
    - Python literal: {'query': '...'}
    - JSON parcial sin llaves externas (fallback del parser original)

Uso: importar el módulo una vez al inicio del proceso (idempotente).
"""
from __future__ import annotations

import ast
import json
from typing import Any, Dict, Optional

from loguru import logger

_PATCH_APPLIED = False


def _parse_action_input(raw: Optional[str]) -> Optional[Dict[str, Any]]:
    """Parsea el Action Input del LLM de forma tolerante. Retorna dict o None."""
    if raw is None:
        return None

    s = raw.strip()
    if not s:
        return None

    candidates = [s]

    # Quitar comillas externas (string JSON)
    if len(s) >= 2 and s[0] == s[-1] and s[0] in "\"'":
        stripped = s[1:-1]
        candidates.append(stripped)
        # Además desescapar \" dentro del string
        candidates.append(stripped.replace('\\"', '"'))

    # Desescapar \" sin comillas externas
    candidates.append(s.replace('\\"', '"'))

    for candidate in candidates:
        for loader in (json.loads, ast.literal_eval):
            try:
                value = loader(candidate)
            except Exception:
                continue

            # Double-encoding: string que contiene JSON
            if isinstance(value, str):
                inner = value.strip()
                try:
                    decoded = json.loads(inner)
                except Exception:
                    try:
                        decoded = ast.literal_eval(inner)
                    except Exception:
                        decoded = None
                if isinstance(decoded, dict):
                    return decoded
                continue

            if isinstance(value, dict):
                return value

    return None


def apply_crewai_compat_patches() -> None:
    """Aplica los parches (idempotente)."""
    global _PATCH_APPLIED
    if _PATCH_APPLIED:
        return

    try:
        from crewai.tools.tool_usage import ToolCalling, ToolUsage, ToolUsageErrorException
    except ImportError as e:  # pragma: no cover
        logger.warning(f"CrewAI compat: no se pudieron aplicar parches: {e}")
        return

    def _original_tool_calling(self, tool_string: str, raise_error: bool = False):
        """Parser tolerante que reemplaza al original de CrewAI 0.80."""
        tool_name = self.action.tool
        tool = self._select_tool(tool_name)

        arguments = _parse_action_input(self.action.tool_input)

        if arguments is None:
            # Fallback: usar el parser original (formato key: value sin llaves)
            try:
                return _ORIGINAL_TOOL_CALLING(self, tool_string, raise_error=False)
            except Exception:
                pass
            if raise_error:
                raise ValueError(
                    f"Action Input no parseable como dict: {self.action.tool_input!r}"
                )
            return ToolUsageErrorException(
                'the Action Input is not a valid key, value dictionary.'
            )

        # Filtrar claves no aceptadas por el schema de la tool (tolerante)
        try:
            acceptable_args = list(tool.args_schema.schema()["properties"].keys())
            filtered = {k: v for k, v in arguments.items() if k in acceptable_args}
            if filtered:
                arguments = filtered
        except Exception:
            pass

        return ToolCalling(
            tool_name=tool.name,
            arguments=arguments,
            log=tool_string,
        )

    _ORIGINAL_TOOL_CALLING = ToolUsage._original_tool_calling  # noqa: N806
    ToolUsage._original_tool_calling = _original_tool_calling

    # ------------------------------------------------------------
    # Patch 2: límite duro de intentos en el loop ReAct
    # ------------------------------------------------------------
    # CrewAgentExecutor._invoke_loop recursa en OutputParserException SIN
    # incrementar `self.iterations`, por lo que `max_iter` nunca se alcanza y
    # un modelo pequeño (llama3.2:3b) puede quedar horas reintentando formato.
    from crewai.agents.crew_agent_executor import CrewAgentExecutor
    from crewai.agents.parser import AgentFinish

    _ORIGINAL_INVOKE_LOOP = CrewAgentExecutor._invoke_loop  # noqa: N806

    def _invoke_loop_limited(self, formatted_answer=None):
        max_iter = getattr(getattr(self, "agent", None), "max_iter", 5) or 5
        hard_limit = max(4, int(max_iter) + 2)

        invocations = getattr(self, "_compat_invocations", 0) + 1
        self._compat_invocations = invocations

        if invocations > hard_limit:
            logger.warning(
                f"CrewAI compat: límite duro de {hard_limit} intentos alcanzado "
                f"para agente '{getattr(getattr(self, 'agent', None), 'role', '?')}'. "
                "Se fuerza respuesta final."
            )
            note = (
                "No se pudo completar el formato ReAct tras "
                f"{hard_limit} intentos. Se devuelve una respuesta parcial. "
                "Sugerencia: usa un modelo más grande (llama3:8b) o configura "
                "agent_tools=[] para tareas conceptuales."
            )
            return AgentFinish(thought="", output=note, text=note)

        return _ORIGINAL_INVOKE_LOOP(self, formatted_answer)

    CrewAgentExecutor._invoke_loop = _invoke_loop_limited

    _PATCH_APPLIED = True
    logger.debug(
        "CrewAI compat patches aplicados (Action Input tolerante + límite ReAct)"
    )
