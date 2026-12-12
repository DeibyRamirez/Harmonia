"""Comunicación directa entre agentes mediante menciones @.

El usuario menciona a otro asistente desde el chat. La llamada:
1. resuelve el agente destino (custom o builtin),
2. construye un contexto con los últimos mensajes del chat de origen,
3. invoca al agente destino con su propio system prompt + historial,
4. persiste la llamada en el historial del destino y la respuesta en el origen,
5. publica eventos `agent.call.*` en el MessageBus.

No es un bus request/response: el bus se usa para observabilidad y para que
la UI en vivo muestre las llamadas, mientras la ejecución sigue siendo directa
y secuencial para no saturar la CPU local.
"""
from __future__ import annotations

import re
import threading
import time
import uuid
from typing import Any, Dict, List, Optional

from loguru import logger

from src.agents.custom_agents import (
    chat_completion,
    list_custom_agents,
    record_activity,
    system_prompt_for,
)
from src.core.chat_store import (
    append_message,
    delete_messages_after,
    get_last_message_id,
    get_messages,
)
from src.core.message_bus import Topics, message_bus

# Evita dos llamadas simultáneas al mismo agente destino. Sin esto, dos
# mensajes seguidos pueden encolar dos respuestas y dejar una conversación
# aparentemente bloqueada.
_direct_locks: Dict[str, threading.Lock] = {}
_direct_locks_guard = threading.Lock()


def acquire_direct_lock(target_id: str) -> bool:
    with _direct_locks_guard:
        lock = _direct_locks.setdefault(target_id, threading.Lock())
    return lock.acquire(blocking=False)


def release_direct_lock(target_id: str) -> None:
    with _direct_locks_guard:
        lock = _direct_locks.get(target_id)
    if lock is not None and lock.locked():
        try:
            lock.release()
        except RuntimeError:
            pass


def _agent_entry(
    agent_id: str,
    name: str,
    role: str,
    slug: str,
    kind: str,
) -> Dict[str, str]:
    return {
        "id": agent_id,
        "name": name or slug,
        "role": role or "",
        "slug": slug,
        "kind": kind,
    }


def list_mentionable_agents() -> List[Dict[str, str]]:
    """Agentes custom + builtin que pueden recibir una llamada directa."""
    agents: List[Dict[str, str]] = []
    for agent in list_custom_agents():
        slug = str(agent.get("agent_id") or "").strip()
        if not slug:
            continue
        agents.append(
            _agent_entry(
                f"custom:{slug}",
                str(agent.get("name") or slug),
                str(agent.get("role") or ""),
                slug,
                "custom",
            )
        )

    from src.agents.fabrica_agentes import AGENT_TEMPLATES

    for key, template in AGENT_TEMPLATES.items():
        agents.append(
            _agent_entry(
                f"builtin:{key}",
                str(template.name or key),
                str(template.role or ""),
                key,
                "builtin",
            )
        )
    return sorted(agents, key=lambda item: item["name"].lower())


def _alias_match(message: str, alias: str) -> bool:
    alias = alias.strip()
    if not alias:
        return False
    pattern = rf"(?<![\w@])@{re.escape(alias)}(?![\w.-])"
    return re.search(pattern, message, flags=re.IGNORECASE) is not None


def resolve_mentions(
    message: str,
    requested_ids: Optional[List[str]] = None,
    exclude_id: Optional[str] = None,
) -> List[Dict[str, str]]:
    """Resuelve IDs explícitos o menciones `@Nombre`/`@slug` en el texto."""
    agents = list_mentionable_agents()
    by_id = {agent["id"]: agent for agent in agents}
    selected: List[Dict[str, str]] = []
    seen: set[str] = set()

    def add(agent: Dict[str, str]) -> None:
        if agent["id"] == exclude_id or agent["id"] in seen:
            return
        seen.add(agent["id"])
        selected.append(agent)

    if requested_ids:
        for agent_id in requested_ids:
            agent = by_id.get(str(agent_id))
            if agent:
                add(agent)
            else:
                logger.warning("Mención directa ignorada: agente '{}' no existe", agent_id)
        return selected

    # Fallback para menciones escritas a mano. Primero nombres completos
    # (los más largos primero); después slugs únicos para evitar ambigüedad
    # entre un agente custom y un builtin con el mismo slug.
    for agent in sorted(agents, key=lambda item: len(item["name"]), reverse=True):
        if _alias_match(message, agent["name"]):
            add(agent)

    slug_counts: Dict[str, int] = {}
    for agent in agents:
        slug_counts[agent["slug"]] = slug_counts.get(agent["slug"], 0) + 1
    for agent in sorted(agents, key=lambda item: len(item["slug"]), reverse=True):
        if slug_counts.get(agent["slug"], 0) == 1 and _alias_match(
            message, agent["slug"]
        ):
            add(agent)
    return selected


def _format_context(
    messages: List[Dict[str, Any]], source_name: str
) -> str:
    lines: List[str] = []
    for item in messages[-8:]:
        role = str(item.get("role") or "user")
        content = str(item.get("content") or "").strip()
        if not content or role == "system":
            continue
        # Los errores de llamadas anteriores no son contexto útil para el
        # siguiente destino y hacían que repitiera "los intentos fallaron".
        if content.startswith("No se pudo completar la llamada directa"):
            continue
        if len(content) > 1200:
            content = content[:1200].rsplit(" ", 1)[0] + " [… recortado]"
        if role == "user":
            speaker = "Usuario"
        else:
            speaker = str(item.get("agent_name") or source_name)
        lines.append(f"[{speaker}] {content}")
    return "\n".join(lines) if lines else "(sin contexto previo)"


def call_agent_direct(
    source_id: str,
    target_id: str,
    user_message: str,
    source_messages: List[Dict[str, Any]],
    model: Optional[str] = None,
    temperature: float = 0.5,
    max_tokens: int = 2500,
) -> Dict[str, Any]:
    """Llama directamente a otro agente pasándole el contexto del chat origen."""
    if source_id == target_id:
        raise ValueError("Un agente no puede llamarse a sí mismo")

    source = system_prompt_for(source_id)
    target = system_prompt_for(target_id)
    call_id = f"call-{uuid.uuid4().hex[:8]}"
    started = time.time()
    logger.info(
        "Llamada directa {} -> {} iniciada ({})",
        source_id,
        target_id,
        call_id,
    )

    message_bus.publish_sync(
        Topics.AGENT_CALL_STARTED,
        {
            "call_id": call_id,
            "from": source_id,
            "from_name": source["name"],
            "to": target_id,
            "to_name": target["name"],
        },
        correlation_id=call_id,
    )

    context = _format_context(source_messages, source["name"])
    prompt = (
        f"Llamada directa de {source['name']} ({source['role']}) a ti "
        f"({target['name']}).\n\n"
        "La aplicación ya procesó las menciones @ y te eligió como destinatario. "
        "No necesitas ni puedes llamar a otros agentes; no comentes sobre la "
        "mecánica de la llamada ni sobre fragmentos recortados. Si el pedido "
        "menciona a otros agentes o pide 'hablar con' ellos, esa parte ya está "
        "cumplida: ignora el enrutamiento y responde con tu aporte concreto.\n\n"
        f"Contexto previo del chat de origen (puede estar abreviado):\n{context}\n\n"
        f"Pedido del usuario para ti:\n{user_message}\n\n"
        f"Responde como {target['name']}, aportando tu especialidad. "
        "No repitas el contexto ni inventes información que no aparezca; "
        "si falta algo, pide una aclaración."
    )

    # El historial del destino da continuidad a llamadas anteriores.
    target_history = [
        {
            "role": str(item.get("role") or "user"),
            "content": str(item.get("content") or ""),
        }
        for item in get_messages(target_id)[-8:]
        if item.get("content")
    ]
    messages = target_history + [{"role": "user", "content": prompt}]

    # Se registra la llamada en el historial del destino antes de responder.
    history_before = get_last_message_id(target_id)
    append_message(
        target_id,
        "user",
        prompt,
        {
            "from_agent": source_id,
            "from_agent_name": source["name"],
            "channel": "mention",
            "call_id": call_id,
        },
    )

    try:
        result = chat_completion(
            target_id,
            messages,
            model_override=model,
            temperature=temperature,
            max_tokens=max_tokens,
        )
        reply = str(result.get("reply") or "").strip()
        content_blocks = result.get("content_blocks") or []
        if not reply and not content_blocks:
            raise RuntimeError("El agente destino devolvió una respuesta vacía")

        append_message(
            target_id,
            "assistant",
            reply,
            {
                "agent_id": target_id,
                "agent_name": target["name"],
                "direct_call": True,
                "call_id": call_id,
                "model": result.get("model"),
                "duration_seconds": result.get("duration_seconds"),
                "content_blocks": content_blocks,
            },
        )
        activity = record_activity(
            target_id,
            "mention",
            user_message,
            reply,
            True,
            result.get("model"),
            result.get("duration_seconds"),
        )
        payload = {
            "call_id": call_id,
            "from": source_id,
            "from_name": source["name"],
            "to": target_id,
            "to_name": target["name"],
            "reply_chars": len(reply),
            "duration_seconds": result.get("duration_seconds"),
        }
        message_bus.publish_sync(
            Topics.AGENT_CALL_COMPLETED, payload, correlation_id=call_id
        )
        logger.info(
            "Llamada directa {} -> {} completada en {}s",
            source_id,
            target_id,
            result.get("duration_seconds"),
        )
        return {
            **payload,
            "agent_id": target_id,
            "agent_name": target["name"],
            "reply": reply,
            "content_blocks": content_blocks,
            "modality": "multimodal" if content_blocks else "text",
            "model": result.get("model"),
            "model_selection": result.get("model_selection"),
            "due_for_learning": bool(activity.get("due_for_learning")),
        }
    except Exception as exc:
        # Un fallo no debe dejar un prompt huérfano en el historial del destino.
        try:
            delete_messages_after(target_id, history_before)
        except Exception:
            logger.exception("No se pudo limpiar el prompt fallido de %s", target_id)
        message_bus.publish_sync(
            Topics.AGENT_CALL_FAILED,
            {
                "call_id": call_id,
                "from": source_id,
                "from_name": source["name"],
                "to": target_id,
                "to_name": target["name"],
                "error": str(exc)[:500],
            },
            correlation_id=call_id,
        )
        logger.warning(
            "Llamada directa {} -> {} falló: {}", source_id, target_id, exc
        )
        raise
