"""API Routes - Agentes personalizados (.md) y chat con agentes."""
from __future__ import annotations

import asyncio
from typing import Any, Dict, List, Optional

from fastapi import APIRouter, BackgroundTasks, HTTPException
from pydantic import BaseModel, Field

from src.agents.agent_bus import (
    acquire_direct_lock,
    call_agent_direct,
    release_direct_lock,
    resolve_mentions,
)
from src.agents.custom_agents import (
    VALID_MODELS,
    chat_completion,
    consolidate_agent,
    create_custom_agent,
    delete_custom_agent,
    get_custom_agent,
    list_custom_agents,
    record_activity,
    save_custom_agent,
    system_prompt_for,
)
from src.config.llms import LLMConfig
from src.config.model_kinds import detect_model_kind, is_media_kind
from src.generation.media import generate_media
from src.core.chat_store import (
    append_message,
    clear_messages,
    get_messages,
    needs_summary,
)
from src.core import generation_monitor
from loguru import logger

router = APIRouter(prefix="/agents", tags=["custom-agents"])


# ============================================
# Models
# ============================================
class CustomAgentSummary(BaseModel):
    id: str
    agent_id: str
    kind: str = "custom"
    name: str
    role: str
    goal: str = ""
    model: str
    tools: List[str] = Field(default_factory=list)
    tags: List[str] = Field(default_factory=list)
    auto_learn: bool = True
    interactions: int = 0
    tasks_completed: int = 0
    last_used: Optional[str] = None
    last_channel: Optional[str] = None
    knowledge_updated_at: Optional[str] = None
    knowledge_count: int = 0
    updated_at: Optional[str] = None


class CustomAgentDetail(CustomAgentSummary):
    md: str
    body: str


class CustomAgentCreateRequest(BaseModel):
    name: str = Field(..., min_length=1, max_length=80)
    context: str = Field(..., min_length=3, max_length=8000)
    model: str = Field("reasoning", description="fast | reasoning | code")
    use_ai: bool = Field(
        True,
        description="Genera el rol/goal/backstory con el LLM local; si falla usa plantilla",
    )


class CustomAgentUpdateRequest(BaseModel):
    md: str = Field(..., min_length=20)


class ChatMessage(BaseModel):
    role: str
    content: str
    content_blocks: List[Dict[str, Any]] = Field(default_factory=list)
    modality: Optional[str] = None
    timestamp: Optional[str] = None
    model: Optional[str] = None
    duration_seconds: Optional[float] = None
    agent_id: Optional[str] = None
    agent_name: Optional[str] = None
    direct_call: bool = False
    from_agent: Optional[str] = None
    from_agent_name: Optional[str] = None
    channel: Optional[str] = None
    call_id: Optional[str] = None


class ChatRequest(BaseModel):
    agent_id: str = Field(..., description="custom:<slug> | builtin:<key>")
    message: str = Field(..., min_length=1, max_length=16000)
    model: Optional[str] = Field(
        None,
        description="Slot (`fast`/`reasoning`/`code`) o modelo (`opencode:kimi-k3`, `ollama:llama3.2:3b`)",
    )
    temperature: float = Field(0.5, ge=0.0, le=1.5)
    max_tokens: int = Field(2500, ge=64, le=8192)
    mentions: List[str] = Field(
        default_factory=list,
        description="IDs de agentes llamados directamente (@menciones)",
    )
    media_size: str = Field("1024x1024", description="Tamaño/aspecto para imagen")
    media_count: int = Field(1, ge=1, le=4, description="Imágenes a generar")
    media_duration: int = Field(5, ge=1, le=60, description="Duración de vídeo (s)")


class DirectReply(BaseModel):
    agent_id: str
    agent_name: str
    reply: str = ""
    content_blocks: List[Dict[str, Any]] = Field(default_factory=list)
    modality: Optional[str] = None
    model: Optional[str] = None
    model_selection: Optional[str] = None
    duration_seconds: Optional[float] = None
    error: Optional[str] = None
    call_id: Optional[str] = None


class ChatResponse(BaseModel):
    reply: str
    content_blocks: List[Dict[str, Any]] = Field(default_factory=list)
    modality: Optional[str] = None
    model: str
    model_selection: Optional[str] = None
    agent_id: str
    duration_seconds: float
    messages: List[ChatMessage]
    direct_replies: List[DirectReply] = Field(default_factory=list)
    activity_updated: bool = False


class ConsolidateRequest(BaseModel):
    model: Optional[str] = Field(
        None, description="Slot LLM a usar (por defecto el del agente)"
    )


# ============================================
# Agentes personalizados
# ============================================
@router.get("/custom", response_model=List[CustomAgentSummary])
def list_custom_agents_endpoint():
    """Lista agentes personalizados definidos en `agents_custom/*.md`."""
    return list_custom_agents()


@router.post("/custom", response_model=CustomAgentDetail, status_code=201)
async def create_custom_agent_endpoint(request: CustomAgentCreateRequest):
    """Crea un agente a partir de nombre + contexto.

    El LLM local diseña rol, goal, backstory e instrucciones y se guarda un
    `.md` en `agents_custom/`. Si el LLM falla, se usa una plantilla válida.
    """
    if request.model not in VALID_MODELS:
        raise HTTPException(400, f"Modelo inválido: {request.model}")

    try:
        data = await asyncio.to_thread(
            create_custom_agent,
            request.name,
            request.context,
            request.model,
            request.use_ai,
        )
    except ValueError as e:
        raise HTTPException(400, str(e))
    except Exception as e:
        raise HTTPException(500, f"Error creando agente: {e}")

    return data


@router.get("/custom/{agent_id}", response_model=CustomAgentDetail)
def get_custom_agent_endpoint(agent_id: str):
    """Detalle de un agente personalizado (incluye el .md completo)."""
    data = get_custom_agent(agent_id)
    if not data:
        raise HTTPException(404, f"Agente personalizado '{agent_id}' no encontrado")
    return data


@router.put("/custom/{agent_id}", response_model=CustomAgentDetail)
def update_custom_agent_endpoint(agent_id: str, request: CustomAgentUpdateRequest):
    """Guarda un .md editado (valida frontmatter YAML y secciones)."""
    if not get_custom_agent(agent_id):
        raise HTTPException(404, f"Agente personalizado '{agent_id}' no encontrado")
    try:
        return save_custom_agent(agent_id, request.md)
    except ValueError as e:
        raise HTTPException(400, f"Markdown inválido: {e}")


@router.delete("/custom/{agent_id}")
def delete_custom_agent_endpoint(agent_id: str):
    """Elimina el .md del agente y su conversación."""
    if not delete_custom_agent(agent_id):
        raise HTTPException(404, f"Agente personalizado '{agent_id}' no encontrado")
    clear_messages(f"custom:{agent_id}")
    return {"agent_id": agent_id, "status": "deleted"}


@router.post("/custom/{agent_id}/consolidate", response_model=CustomAgentDetail)
async def consolidate_custom_agent_endpoint(
    agent_id: str,
    request: ConsolidateRequest,
):
    """Destila la bitácora en `# Conocimiento` usando el LLM configurado."""
    if not get_custom_agent(agent_id):
        raise HTTPException(404, f"Agente personalizado '{agent_id}' no encontrado")
    if request.model and request.model not in VALID_MODELS:
        raise HTTPException(400, f"Modelo inválido: {request.model}")
    try:
        return await asyncio.to_thread(
            consolidate_agent, f"custom:{agent_id}", request.model
        )
    except ValueError as e:
        raise HTTPException(404, str(e))
    except Exception as e:
        raise HTTPException(502, f"El LLM no pudo consolidar el perfil: {e}")


# ============================================
# Chat
# ============================================
@router.get("/chat/progress/{agent_id}")
def chat_progress_endpoint(agent_id: str):
    """Progreso en vivo (sin gastar tokens) de la generación activa de un agente.

    La UI lo consulta periódicamente durante la espera para distinguir entre
    "está trabajando" y "quedó sin actividad / estancado".
    """
    return generation_monitor.snapshot(agent_id)


@router.get("/chat/{agent_id}", response_model=List[ChatMessage])
def get_chat_history(agent_id: str):
    """Historial persistido de la conversación con un agente."""
    return get_messages(agent_id)


@router.delete("/chat/{agent_id}")
def clear_chat_history(agent_id: str):
    """Borra el historial de conversación (no borra el agente)."""
    cleared = clear_messages(agent_id)
    return {"agent_id": agent_id, "cleared": cleared}


@router.post("/chat", response_model=ChatResponse)
async def chat_endpoint(request: ChatRequest, background_tasks: BackgroundTasks):
    """Envía un mensaje y obtiene la respuesta del agente.

    La llamada al LLM es bloqueante (CPU): se ejecuta en threadpool para no
    congelar el event loop de FastAPI. Tras responder, actualiza el perfil
    `.md` del agente (bitácora + contadores) y programa la consolidación de
    conocimiento si corresponde.
    """
    try:
        agent_info = system_prompt_for(request.agent_id)  # valida el agente
    except ValueError as e:
        raise HTTPException(404, str(e))

    message = request.message.strip()
    if not message:
        raise HTTPException(400, "El mensaje no puede estar vacío")

    mentioned = resolve_mentions(
        message,
        request.mentions,
        exclude_id=request.agent_id,
    )
    if request.mentions and not mentioned:
        raise HTTPException(
            404,
            "No se encontraron los asistentes mencionados (revisa que existan)",
        )

    # El contexto que reciben los destinos NO debe incluir el mensaje actual:
    # se pasa aparte como "pedido del usuario". Así el destino no confunde
    # "habla con @X" con una tarea que él mismo deba ejecutar.
    source_context = get_messages(request.agent_id)
    delivered_context = list(source_context)
    append_message(request.agent_id, "user", message)

    # Si hay menciones, el mensaje es una llamada directa: no responde el
    # agente actual, solo los asistentes mencionados.
    if mentioned:
        direct_replies: List[DirectReply] = []
        total_duration = 0.0
        for target in mentioned:
            if not acquire_direct_lock(target["id"]):
                error_text = (
                    f"{target['name']} ya está procesando otra llamada. "
                    "Espera a que termine e inténtalo de nuevo."
                )
                append_message(
                    request.agent_id,
                    "assistant",
                    error_text,
                    {
                        "agent_id": target["id"],
                        "agent_name": target["name"],
                        "direct_call": True,
                    },
                )
                direct_replies.append(
                    DirectReply(
                        agent_id=target["id"],
                        agent_name=target["name"],
                        error=error_text,
                    )
                )
                continue
            try:
                direct = await asyncio.to_thread(
                    call_agent_direct,
                    request.agent_id,
                    target["id"],
                    message,
                    delivered_context,
                    None,  # cada agente destino usa su propio modelo/slot
                    request.temperature,
                    request.max_tokens,
                )
                append_message(
                    request.agent_id,
                    "assistant",
                    str(direct.get("reply") or ""),
                    {
                        "agent_id": direct.get("agent_id"),
                        "agent_name": direct.get("agent_name"),
                        "direct_call": True,
                        "call_id": direct.get("call_id"),
                        "model": direct.get("model"),
                        "duration_seconds": direct.get("duration_seconds"),
                        "content_blocks": direct.get("content_blocks") or [],
                        "modality": direct.get("modality"),
                    },
                )
                direct_replies.append(
                    DirectReply(
                        agent_id=str(direct.get("agent_id") or target["id"]),
                        agent_name=str(
                            direct.get("agent_name") or target["name"]
                        ),
                        reply=str(direct.get("reply") or ""),
                        content_blocks=direct.get("content_blocks") or [],
                        modality=direct.get("modality"),
                        model=direct.get("model"),
                        model_selection=direct.get("model_selection"),
                        duration_seconds=direct.get("duration_seconds"),
                        call_id=direct.get("call_id"),
                    )
                )
                # Los siguientes destinos sí ven el aporte de los anteriores.
                delivered_context.append(
                    {
                        "role": "assistant",
                        "content": str(direct.get("reply") or ""),
                        "agent_id": direct.get("agent_id") or target["id"],
                        "agent_name": direct.get("agent_name")
                        or target["name"],
                    }
                )
                total_duration += float(
                    direct.get("duration_seconds") or 0
                )
                if direct.get("due_for_learning"):
                    background_tasks.add_task(
                        _background_consolidate, target["id"], None
                    )
            except Exception as e:
                logger.warning(
                    f"Llamada directa de {request.agent_id} a "
                    f"{target['id']} falló: {e}"
                )
                error_text = (
                    f"No se pudo completar la llamada directa con "
                    f"{target['name']}: {e}"
                )
                if "timeout" in str(e).lower():
                    error_text += (
                        " El modelo no terminó en el tiempo máximo. Si usas Ollama "
                        "local, prueba un modelo cloud o acorta la respuesta."
                    )
                append_message(
                    request.agent_id,
                    "assistant",
                    error_text,
                    {
                        "agent_id": target["id"],
                        "agent_name": target["name"],
                        "direct_call": True,
                    },
                )
                direct_replies.append(
                    DirectReply(
                        agent_id=target["id"],
                        agent_name=target["name"],
                        error=str(e),
                    )
                )
            finally:
                release_direct_lock(target["id"])

        summary_agents = {request.agent_id}
        summary_agents.update(target["id"] for target in mentioned)
        for agent_id in summary_agents:
            try:
                if needs_summary(agent_id):
                    background_tasks.add_task(_background_summarize, agent_id)
            except Exception:
                pass

        first = next(
            (item for item in direct_replies if not item.error),
            direct_replies[0] if direct_replies else None,
        )
        return ChatResponse(
            reply=first.reply if first and not first.error else "",
            content_blocks=first.content_blocks if first else [],
            modality=first.modality if first else None,
            model=str(
                first.model if first and first.model else request.model
                or "reasoning"
            ),
            model_selection=first.model_selection if first else None,
            agent_id=request.agent_id,
            duration_seconds=round(total_duration, 1),
            messages=get_messages(request.agent_id),
            direct_replies=direct_replies,
            activity_updated=False,
        )

    # Modelos que no son de chat: generación de imagen/vídeo.
    selection = request.model or str(agent_info["model"])
    try:
        resolved_media = LLMConfig.resolve_model(selection)
        media_kind = detect_model_kind(str(resolved_media.get("model") or ""))
    except ValueError as exc:
        raise HTTPException(400, str(exc))
    if is_media_kind(media_kind):
        prompt = (
            f"{message}\n\n"
            f"[Agente: {agent_info['name']} — {agent_info['role']}. "
            "Genera el resultado solicitado siguiendo ese rol.]"
        )
        try:
            media_result = await asyncio.to_thread(
                generate_media,
                selection,
                prompt,
                request.media_size,
                request.media_count,
                request.media_duration,
                300,
            )
        except Exception as exc:
            raise HTTPException(502, f"El modelo no generó el contenido: {exc}")

        media_reply = str(media_result.get("reply") or "").strip()
        blocks = media_result.get("content_blocks") or []
        append_message(
            request.agent_id,
            "assistant",
            media_reply,
            {
                "content_blocks": blocks,
                "modality": media_result.get("modality"),
                "model": media_result.get("model"),
                "duration_seconds": media_result.get("duration_seconds"),
            },
        )
        activity_updated = False
        try:
            activity = await asyncio.to_thread(
                record_activity,
                request.agent_id,
                str(media_result.get("modality") or "media"),
                message,
                media_reply,
                True,
                media_result.get("model"),
                media_result.get("duration_seconds"),
            )
            activity_updated = bool(activity.get("updated"))
            if activity.get("due_for_learning"):
                background_tasks.add_task(
                    _background_consolidate, request.agent_id, None
                )
        except Exception as exc:
            logger.warning(f"No se pudo actualizar el perfil de {request.agent_id}: {exc}")
        return ChatResponse(
            reply=media_reply,
            content_blocks=blocks,
            modality=media_result.get("modality"),
            model=str(media_result.get("model") or selection),
            model_selection=str(media_result.get("provider") or selection),
            agent_id=request.agent_id,
            duration_seconds=float(media_result.get("duration_seconds") or 0),
            messages=get_messages(request.agent_id),
            activity_updated=activity_updated,
        )

    history = get_messages(request.agent_id)
    try:
        result: Dict[str, Any] = await asyncio.to_thread(
            chat_completion,
            request.agent_id,
            history[-30:],
            request.model,
            request.temperature,
            request.max_tokens,
        )
    except Exception as e:
        raise HTTPException(502, f"El modelo no respondió: {e}")

    reply = str(result.get("reply") or "").strip()
    blocks = result.get("content_blocks") or []
    if not reply and not blocks:
        raise HTTPException(502, "El modelo devolvió una respuesta vacía")
    modality = result.get("modality")
    if not modality:
        modality = (
            "multimodal"
            if any(block.get("type") != "text" for block in blocks)
            else "text"
        )

    append_message(
        request.agent_id,
        "assistant",
        reply,
        {
            "content_blocks": blocks,
            "modality": modality,
            "model": result.get("model"),
            "duration_seconds": result.get("duration_seconds"),
        },
    )

    activity_updated = False
    try:
        activity = await asyncio.to_thread(
            record_activity,
            request.agent_id,
            "chat",
            message,
            reply,
            True,
            result.get("model"),
            result.get("duration_seconds"),
        )
        activity_updated = bool(activity.get("updated"))
        if activity.get("due_for_learning"):
            background_tasks.add_task(
                _background_consolidate, request.agent_id, request.model
            )
    except Exception as e:
        logger.warning(f"No se pudo actualizar el perfil de {request.agent_id}: {e}")

    try:
        if needs_summary(request.agent_id):
            background_tasks.add_task(_background_summarize, request.agent_id)
    except Exception:
        pass

    return ChatResponse(
        reply=reply,
        content_blocks=blocks,
        modality=modality,
        model=str(result.get("model") or request.model or "reasoning"),
        model_selection=result.get("model_selection"),
        agent_id=request.agent_id,
        duration_seconds=float(result.get("duration_seconds") or 0),
        messages=get_messages(request.agent_id),
        direct_replies=[],
        activity_updated=activity_updated,
    )


def _background_consolidate(agent_id: str, model_key: Optional[str]) -> None:
    """Consolidación en segundo plano; nunca debe tumbar la respuesta."""
    try:
        consolidate_agent(agent_id, model_key)
    except Exception as e:
        logger.warning(f"Consolidación de perfil falló para {agent_id}: {e}")


async def _background_summarize(agent_id: str) -> None:
    """Resume el historial del agente sin bloquear la respuesta HTTP."""
    try:
        from src.agents.custom_agents import summarize_conversation

        await asyncio.to_thread(summarize_conversation, agent_id, "fast")
    except Exception as e:
        logger.warning(f"Resumen de conversación falló para {agent_id}: {e}")
