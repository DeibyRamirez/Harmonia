"""Cliente LLM del motor de equipos.

- Política de modelos: rechaza Anthropic/Claude (se consume el cupo en minutos).
- Tool calling: intenta function calling nativo (OpenAI-compatible) y, si el
  proveedor lo rechaza o devuelve vacío, usa un protocolo de texto JSON con
  reintentos y escalado de max_tokens.
"""
from __future__ import annotations

import json
import os
import re
import time
from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional

from loguru import logger

from src.config.llms import LLMConfig

BANNED_PROVIDERS = {"anthropic"}
BANNED_MODEL_FRAGMENTS = ("claude",)

MAX_ATTEMPTS = 3
MAX_TOKEN_CEILING = 8192


class TeamLLMError(RuntimeError):
    """Error irrecuperable del cliente LLM del equipo."""


class _NativeToolsUnsupported(Exception):
    """El proveedor no soporta function calling nativo en esta llamada."""


@dataclass
class ToolCall:
    id: str
    name: str
    arguments: Dict[str, Any]


@dataclass
class LLMResponse:
    text: str = ""
    tool_calls: List[ToolCall] = field(default_factory=list)
    finish_reason: str = ""
    usage: Dict[str, int] = field(default_factory=dict)


@dataclass
class TeamLLM:
    """Cliente único por agente (modelo + presupuesto)."""

    model: str = "reasoning"
    temperature: float = 0.2
    max_tokens: int = 4096
    timeout: int = 180
    # 0 = usar TEAMS_MAX_TOKEN_CEILING del entorno o el default histórico (8192)
    max_token_ceiling: int = 0

    _meta: Dict[str, Any] = field(default_factory=dict, init=False, repr=False)
    _params: Dict[str, Any] = field(default_factory=dict, init=False, repr=False)

    def __post_init__(self) -> None:
        ceiling = int(self.max_token_ceiling or 0)
        if ceiling <= 0:
            try:
                ceiling = int(os.getenv("TEAMS_MAX_TOKEN_CEILING") or MAX_TOKEN_CEILING)
            except ValueError:
                ceiling = MAX_TOKEN_CEILING
        self.max_token_ceiling = max(int(self.max_tokens), ceiling)
        resolved = LLMConfig.resolve_model(self.model)
        provider = str(resolved.get("provider") or "").lower()
        model_name = str(resolved.get("model") or "").lower()
        if provider in BANNED_PROVIDERS or any(
            frag in model_name for frag in BANNED_MODEL_FRAGMENTS
        ):
            raise ValueError(
                f"Modelo no permitido por la política del equipo: {model_name}. "
                "No se usan modelos Anthropic/Claude."
            )
        self._meta = {k: resolved.get(k) for k in ("selection", "slot", "provider", "model", "effective_model")}
        self._params = dict(resolved.get("params") or {})
        self._params.setdefault("temperature", self.temperature)
        self._params.setdefault("max_tokens", self.max_tokens)
        self._params.setdefault("timeout", self.timeout)
        self._params.setdefault("request_timeout", self.timeout)

    # ------------------------------------------------------------
    def chat(self, messages: List[Dict[str, Any]], tools: List[Dict[str, Any]]) -> LLMResponse:
        """Llama al modelo con reintentos; tools es lista de esquemas OpenAI."""
        last_err: Optional[Exception] = None
        for attempt in range(MAX_ATTEMPTS):
            try:
                return self._attempt(messages, tools, attempt)
            except _NativeToolsUnsupported:
                logger.warning("TeamLLM: fallback a protocolo de texto (tools no soportadas)")
                return self._attempt_text(messages, tools, attempt)
            except Exception as e:  # noqa: BLE001
                last_err = e
                logger.warning(f"TeamLLM: intento {attempt + 1} fallido: {type(e).__name__}: {e}")
        raise TeamLLMError(f"Sin respuesta tras {MAX_ATTEMPTS} intentos: {last_err}")

    # ------------------------------------------------------------
    def _attempt(
        self, messages: List[Dict[str, Any]], tools: List[Dict[str, Any]], attempt: int
    ) -> LLMResponse:
        from litellm import completion

        params = dict(self._params)
        params["max_tokens"] = self._escalate(self.max_tokens, attempt)
        started = time.time()
        if tools:
            params["tools"] = tools
            params["tool_choice"] = "auto"
        try:
            resp = completion(messages=messages, **params)
        except Exception as e:
            text = str(e).lower()
            if tools and any(
                frag in text
                for frag in ("tool", "function", "not support", "unsupported", "invalid parameter")
            ):
                raise _NativeToolsUnsupported(str(e)) from e
            raise
        logger.debug(f"TeamLLM: respuesta en {time.time() - started:.1f}s")
        parsed = self._parse_openai_response(resp)
        # El modelo devolvió tool calls sin argumentos: el function calling
        # nativo no está generando argumentos. Reintentar con protocolo de texto.
        if parsed.tool_calls and all(not tc.arguments for tc in parsed.tool_calls):
            raise _NativeToolsUnsupported("tool calls nativas sin argumentos")
        return parsed

    # ------------------------------------------------------------
    def _attempt_text(
        self, messages: List[Dict[str, Any]], tools: List[Dict[str, Any]], attempt: int
    ) -> LLMResponse:
        from litellm import completion

        params = dict(self._params)
        params["max_tokens"] = self._escalate(self.max_tokens, attempt)
        prompt_messages = list(messages)
        if tools:
            prompt_messages.append(
                {
                    "role": "user",
                    "content": _tool_protocol_instructions(tools),
                }
            )
        resp = completion(messages=prompt_messages, **params)
        parsed = self._parse_openai_response(resp)
        return self._parse_text_protocol(parsed)

    # ------------------------------------------------------------
    @staticmethod
    def _parse_openai_response(resp: Any) -> LLMResponse:
        choice = resp.choices[0] if resp.choices else None
        if choice is None:
            raise TeamLLMError("Respuesta vacía del proveedor (sin choices)")
        message = getattr(choice, "message", None) or choice
        text = str(getattr(message, "content", None) or "").strip()
        finish = str(getattr(choice, "finish_reason", "") or "")
        usage: Dict[str, int] = {}
        u = getattr(resp, "usage", None)
        if u is not None:
            usage = {
                "prompt_tokens": int(getattr(u, "prompt_tokens", 0) or 0),
                "completion_tokens": int(getattr(u, "completion_tokens", 0) or 0),
                "total_tokens": int(getattr(u, "total_tokens", 0) or 0),
            }
        calls: List[ToolCall] = []
        for tc in getattr(message, "tool_calls", None) or []:
            fn = getattr(tc, "function", None)
            if fn is None:
                continue
            name = str(getattr(fn, "name", "") or "").strip()
            raw_args = str(getattr(fn, "arguments", "") or "").strip()
            if not name:
                continue
            args: Dict[str, Any] = {}
            if raw_args:
                try:
                    parsed = json.loads(raw_args)
                    if isinstance(parsed, dict):
                        args = parsed
                except Exception:
                    args = _extract_first_json_object(raw_args)
            # Argumentos truncados por max_tokens: reintentar con más tokens.
            if not args and finish == "length":
                raise TeamLLMError(
                    "Llamada a herramienta truncada por max_tokens (finish_reason=length). "
                    "Reintentando con un límite mayor."
                )
            # El modelo pudo emitir los argumentos como JSON en el texto.
            if not args and text and name:
                candidate = _extract_first_json_object(text)
                if isinstance(candidate, dict) and candidate:
                    args = candidate
            calls.append(
                ToolCall(
                    id=str(getattr(tc, "id", "") or ""),
                    name=name,
                    arguments=args,
                )
            )
        if not text and not calls:
            if finish == "length":
                raise TeamLLMError("El modelo agotó max_tokens sin producir salida (finish_reason=length)")
            raise TeamLLMError("Respuesta vacía del modelo")
        return LLMResponse(text=text, tool_calls=calls, finish_reason=finish, usage=usage)

    # ------------------------------------------------------------
    @staticmethod
    def _parse_text_protocol(resp: LLMResponse) -> LLMResponse:
        """Extrae TOOL_CALL {...} / FINAL: ... del texto plano."""
        if resp.tool_calls or not resp.text:
            return resp
        text = resp.text
        calls: List[ToolCall] = []
        final_text = ""
        pattern = re.compile(r"TOOL_CALL:\s*(\{.*?\})\s*(?=\nTOOL_CALL:|\nFINAL:|$)", re.DOTALL)
        body = text
        for i, m in enumerate(pattern.finditer(body)):
            try:
                data = json.loads(m.group(1))
            except Exception:
                continue
            if isinstance(data, dict) and data.get("tool"):
                calls.append(
                    ToolCall(
                        id=f"text-{i}",
                        name=str(data["tool"]),
                        arguments=data.get("args") or {},
                    )
                )
        m_final = re.search(r"\nFINAL:\s*(.*)$", body, re.DOTALL)
        if m_final:
            final_text = m_final.group(1).strip()
        if calls:
            return LLMResponse(text=final_text, tool_calls=calls, finish_reason=resp.finish_reason, usage=resp.usage)
        return resp

    def _escalate(self, base: int, attempt: int) -> int:
        if attempt == 0:
            return base
        return min(self.max_token_ceiling, int(base * (1.5 ** attempt)))


# ============================================
# Helpers
# ============================================
def _tool_protocol_instructions(tools: List[Dict[str, Any]]) -> str:
    lines = [
        "Estás ejecutando una tarea con herramientas. Para usar una herramienta escribe EXACTAMENTE:",
        "",
        "TOOL_CALL: {\"tool\": \"<nombre>\", \"args\": {<argumentos JSON>}}",
        "",
        "Puedes emitir varias líneas TOOL_CALL (una por llamada). Después verás el resultado y podrás continuar.",
        "Cuando hayas terminado la tarea responde con:",
        "",
        "FINAL: <tu respuesta final>",
        "",
        "Herramientas disponibles:",
    ]
    for t in tools:
        fn = t.get("function", {})
        lines.append(f"- {fn.get('name')}: {fn.get('description', '')}")
    return "\n".join(lines)


def _extract_first_json_object(text: str) -> Dict[str, Any]:
    """Intenta recuperar un objeto JSON desde texto con basura alrededor."""
    start = text.find("{")
    end = text.rfind("}")
    if start == -1 or end <= start:
        return {}
    try:
        data = json.loads(text[start : end + 1])
        return data if isinstance(data, dict) else {}
    except Exception:
        return {}
