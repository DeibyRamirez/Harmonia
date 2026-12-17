"""Bucle de ejecución de un agente del equipo: LLM + tools + presupuesto."""
from __future__ import annotations

import json
import os
import threading
import time
from dataclasses import dataclass, field
from typing import Any, Callable, Dict, List, Optional

from loguru import logger

from src.teams.llm import TeamLLM
from src.teams.roles import RoleSpec
from src.teams.tools import Workspace, execute_tool, openai_tool_schema

MAX_CONTINUE_PROMPTS = 3
TOOL_RESULT_MAX_CHARS = 4000
TOOL_WINDOW_GROUPS = 6
MAX_IDENTICAL_CALLS = 3
DEFAULT_FINALIZE_RATIO = 0.75
DEFAULT_HEARTBEAT_SECONDS = 15.0


def _heartbeat_interval() -> float:
    """Intervalo de latido mientras el LLM responde (0 lo desactiva)."""
    try:
        value = float(os.getenv("TEAMS_HEARTBEAT_SECONDS") or DEFAULT_HEARTBEAT_SECONDS)
    except ValueError:
        value = DEFAULT_HEARTBEAT_SECONDS
    return max(0.0, value)


def _finalize_threshold(max_tool_calls: int) -> int:
    """Nº de tool calls ejecutadas a partir del cual se fuerza el resumen final."""
    try:
        ratio = float(os.getenv("TEAMS_FINALIZE_RATIO") or DEFAULT_FINALIZE_RATIO)
    except ValueError:
        ratio = DEFAULT_FINALIZE_RATIO
    ratio = min(max(ratio, 0.1), 0.95)
    return max(1, int(max_tool_calls * ratio))


class PauseRequested(Exception):
    """El usuario pidió pausar el run."""


@dataclass
class AgentResult:
    final: str
    tool_calls: List[Dict[str, Any]] = field(default_factory=list)
    usage: Dict[str, int] = field(default_factory=dict)


EventFn = Callable[[str, Dict[str, Any]], None]


def run_agent(
    role: RoleSpec,
    task: str,
    context: str,
    workspace: Workspace,
    llm: TeamLLM,
    on_event: Optional[EventFn] = None,
    check_pause: Optional[Callable[[], None]] = None,
) -> AgentResult:
    """Ejecuta una tarea con un rol hasta finalizar o agotar el presupuesto."""
    emit = on_event or (lambda topic, payload: None)
    pause = check_pause or (lambda: None)

    tool_names = [t for t in role.tools if t in ("make_dir", "write_file", "apply_patch", "read_file", "list_files", "search_files", "run_tests")]
    tool_schemas = [openai_tool_schema(name) for name in tool_names]

    messages: List[Dict[str, Any]] = [
        {"role": "system", "content": role.system_prompt},
        {
            "role": "user",
            "content": (
                f"# Tarea\n{task}\n\n"
                f"# Contexto del proyecto\n{context or '(sin contexto previo)'}\n\n"
                "# Reglas\n"
                "- ANTES de usar herramientas, enumera en una línea los pasos que harás (máx. 6).\n"
                "- Usa las herramientas disponibles cuando las necesites y tacha cada paso al completarlo.\n"
                "- Completa TODOS los entregables de la tarea ANTES de dar tu resumen final.\n"
                "- Escribe cada archivo completo con una llamada write_file por archivo.\n"
                "- Divide archivos grandes: ningún archivo de código o CSS debe superar ~140 líneas; "
                "si necesitas más contenido, crea varios archivos pequeños en llamadas write_file separadas.\n"
                "- No repitas llamadas idénticas: cada lectura/búsqueda se hace una sola vez.\n"
                "- No preguntes al usuario: decide razonablemente y anótalo en tu resumen.\n"
                f"- {role.final_format}"
            ),
        },
    ]

    # Ventana deslizante: solo los últimos TOOL_WINDOW_GROUPS intercambios
    # assistant(tool_calls) + tool(resultados) se conservan en el contexto.
    window: List[Dict[str, Any]] = []
    seen_calls: Dict[str, int] = {}

    def _rebuild_messages(extra_tail: Optional[List[Dict[str, Any]]] = None) -> List[Dict[str, Any]]:
        return messages + window + (extra_tail or [])

    log: List[Dict[str, Any]] = []
    usage_total: Dict[str, int] = {}
    continue_prompts = 0
    executed_total = 0
    chat_rounds = 0
    consecutive_errors = 0
    final_demands = 0
    last_error = ""

    while chat_rounds < role.max_tool_calls:
        pause()
        chat_rounds += 1
        # Finalización forzada: pasado el umbral del presupuesto de tools, sin tools.
        must_finalize = executed_total >= _finalize_threshold(role.max_tool_calls)
        tools_for_call: List[Dict[str, Any]] = [] if must_finalize else tool_schemas
        tail: List[Dict[str, Any]] = []
        if must_finalize:
            tail.append(
                {
                    "role": "user",
                    "content": (
                        "Ya has ejecutado suficientes herramientas. Responde AHORA "
                        "únicamente con tu resumen final de la tarea. NO uses más "
                        "herramientas ni escribas llamadas a ellas."
                    ),
                }
            )
        emit("agent.llm.call", {"iteration": chat_rounds, "messages": len(window) + 2})
        # Latido de progreso mientras el modelo responde: permite distinguir
        # "sigue trabajando" de una llamada colgada sin gastar tokens extra.
        beat_interval = _heartbeat_interval()
        stop_beat = threading.Event()
        beat_started = time.monotonic()
        beat_thread: Optional[threading.Thread] = None
        if beat_interval > 0:
            def _beat() -> None:
                while not stop_beat.wait(beat_interval):
                    emit(
                        "agent.heartbeat",
                        {
                            "iteration": chat_rounds,
                            "elapsed_seconds": round(time.monotonic() - beat_started, 1),
                            "tools_executed": executed_total,
                        },
                    )

            beat_thread = threading.Thread(
                target=_beat, daemon=True, name=f"team-heartbeat-{role.key}"
            )
            beat_thread.start()
        try:
            resp = llm.chat(_rebuild_messages(tail), tools_for_call)
        finally:
            stop_beat.set()
            if beat_thread is not None:
                beat_thread.join(timeout=0.1)
        for k, v in resp.usage.items():
            usage_total[k] = usage_total.get(k, 0) + v

        if not resp.tool_calls:
            if resp.text:
                emit("agent.completed", {"final_chars": len(resp.text)})
                return AgentResult(final=resp.text, tool_calls=log, usage=usage_total)
            continue_prompts += 1
            if continue_prompts > MAX_CONTINUE_PROMPTS:
                raise RuntimeError("El agente no produjo salida ni usó herramientas repetidamente")
            window.append(
                {
                    "role": "user",
                    "content": (
                        "Tu última respuesta no incluyó ni herramientas ni texto. "
                        "Si terminaste, responde tu resumen final. Si aún debes "
                        "trabajar, usa las herramientas necesarias ahora."
                    ),
                }
            )
            continue

        # El modelo puede responder texto final y a la vez tool calls residuales:
        # si terminó de forma natural (finish_reason=stop), el texto es el final.
        if resp.text and resp.finish_reason == "stop":
            emit("agent.completed", {"final_chars": len(resp.text)})
            return AgentResult(final=resp.text, tool_calls=log, usage=usage_total)

        # Ejecutar las tool calls solicitadas (con detección de repetición idéntica)
        executed: List[tuple] = []
        skipped = 0
        for tc in resp.tool_calls:
            key = f"{tc.name}|{json.dumps(tc.arguments, sort_keys=True, ensure_ascii=False)}"
            seen_calls[key] = seen_calls.get(key, 0) + 1
            if seen_calls[key] > MAX_IDENTICAL_CALLS:
                skipped += 1
                continue
            result = execute_tool(workspace, tc.name, tc.arguments)
            entry = {"name": tc.name, "args": tc.arguments, "result": result[:TOOL_RESULT_MAX_CHARS]}
            executed.append((tc, entry))
            log.append(entry)
            emit("tool.executed", {"tool": tc.name, "result_preview": result[:200]})
            logger.info(
                f"TeamAgent[{role.key}]: {tc.name} "
                f"{tc.arguments.get('path') or tc.arguments.get('query') or json.dumps(tc.arguments)[:80]}"
            )
            executed_total += 1
            if result.startswith("ERROR"):
                consecutive_errors += 1
                last_error = result
            else:
                consecutive_errors = 0

        block: List[Dict[str, Any]] = []
        if executed:
            block.append(
                {
                    "role": "assistant",
                    "content": resp.text or None,
                    "tool_calls": [
                        {
                            "id": tc.id or f"call-{executed_total}-{i}",
                            "type": "function",
                            "function": {
                                "name": tc.name,
                                "arguments": json.dumps(tc.arguments, ensure_ascii=False),
                            },
                        }
                        for i, (tc, _entry) in enumerate(executed)
                    ],
                }
            )
            for tc, entry in executed:
                content = entry["result"]
                if content.startswith("ERROR"):
                    content += (
                        f"\n(argumentos recibidos: {json.dumps(entry['args'], ensure_ascii=False)[:300]})"
                        "\nAjusta los argumentos según el esquema de la herramienta y reintenta UNA vez. "
                        "Si el problema persiste, responde tu resumen final con los problemas encontrados."
                    )
                content += (
                    "\nSi con este resultado la tarea quedó completa, responde AHORA tu "
                    "resumen final SIN usar más herramientas."
                )
                block.append(
                    {
                        "role": "tool",
                        "tool_call_id": tc.id or f"call-{executed_total}-{tc.name}",
                        "name": tc.name,
                        "content": content,
                    }
                )
        if skipped:
            block.append(
                {
                    "role": "user",
                    "content": (
                        "Detecté llamadas idénticas que ya ejecutaste antes y NO las repetí. "
                        "No vuelvas a pedir esas mismas llamadas. Si la tarea está completa, "
                        "responde AHORA tu resumen final."
                    ),
                }
            )
        window.extend(block)

        # Ventana deslizante: conservar solo los últimos TOOL_WINDOW_GROUPS bloques.
        assistant_positions = [
            i for i, m in enumerate(window)
            if m.get("role") == "assistant" and m.get("tool_calls")
        ]
        if len(assistant_positions) > TOOL_WINDOW_GROUPS:
            drop_index = assistant_positions[len(assistant_positions) - TOOL_WINDOW_GROUPS]
            window = window[drop_index:]

        # Anti-bucle: demasiados errores consecutivos → exigir resumen final.
        if consecutive_errors >= 4:
            final_demands += 1
            consecutive_errors = 0
            if final_demands >= 2:
                raise RuntimeError(
                    f"El agente quedó en un bucle de llamadas fallidas. Último error: {last_error}"
                )
            window.append(
                {
                    "role": "user",
                    "content": (
                        "Estás repitiendo llamadas a herramientas que fallan. "
                        "NO reintentes la misma llamada. Responde AHORA tu resumen final "
                        "indicando qué entregables completaste y qué errores encontraste."
                    ),
                }
            )

    raise RuntimeError(
        f"Presupuesto de {role.max_tool_calls} llamadas agotado sin respuesta final "
        f"({executed_total} tools ejecutadas). Último error: {last_error or 'ninguno'}"
    )
