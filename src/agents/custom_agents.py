"""Agentes personalizados basados en archivos Markdown (.md).

Cada agente se define en `agents_custom/<slug>.md` con frontmatter YAML:

---
name: analista_datos
role: Analista de Datos Senior
model: reasoning
tools: [read_file, sqlite_query]
tags: [data, analytics]
version: 1
---

# Goal
...

# Backstory
...

# Operating Instructions
- ...

El usuario aporta nombre + contexto y el sistema "idea" el rol y el .md
(generación con el LLM local + plantilla de respaldo determinista).
"""
from __future__ import annotations

import os
import re
import threading
import unicodedata
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional

import yaml
from loguru import logger

from src.config.llms import LLMConfig
from src.tools.herramientas import TOOL_FUNCTIONS, get_available_tools

# Raíz del proyecto (src/agents/custom_agents.py -> parents[2]).
# El ejecutable de escritorio define AGENTS_CUSTOM_DIR junto al .exe.
AGENTS_DIR = Path(
    os.getenv("AGENTS_CUSTOM_DIR")
    or (Path(__file__).resolve().parents[2] / "agents_custom")
)

FRONTMATTER_RE = re.compile(r"^\s*---\s*\n(.*?)\n---\s*\n?(.*)$", re.DOTALL)
VALID_MODELS = {"fast", "reasoning", "code"}

# Secciones del perfil vivo
SECTION_CAPABILITIES = "Capacidades y conexiones"
SECTION_WORKFLOW = "Flujo de trabajo"
SECTION_KNOWLEDGE = "Conocimiento"
SECTION_LOG = "Bitácora"
MAX_LOG_ENTRIES = 12
MAX_KNOWLEDGE_BULLETS = 30
LEARN_EVERY_N_INTERACTIONS = 5

_activity_lock = threading.RLock()

CHAT_RULES = (
    "\n\n## Reglas de conversación\n"
    "- Responde en el mismo idioma del usuario (por defecto español).\n"
    "- Sé claro y directo; usa listas solo si aportan claridad.\n"
    "- Si falta información para responder bien, pregunta antes de asumir.\n"
    "- No inventes datos, URLs ni fuentes.\n"
    "- Las llamadas a otros agentes las gestiona la aplicación cuando el usuario "
    "usa @; tú no puedes iniciarlas ni enviar mensajes por tu cuenta.\n"
)


# ============================================
# Helpers de Markdown
# ============================================
def slugify(name: str) -> str:
    """Convierte un nombre a slug seguro para archivo (sin acentos)."""
    normalized = unicodedata.normalize("NFKD", name.strip().lower())
    ascii_name = "".join(c for c in normalized if not unicodedata.combining(c))
    base = re.sub(r"[^\w\s-]", "", ascii_name, flags=re.UNICODE)
    base = re.sub(r"[\s_]+", "-", base).strip("-")
    return base[:60] or "agente"


def parse_md(content: str) -> Dict[str, Any]:
    """Parsea un .md de agente. Retorna {meta, body, md}."""
    match = FRONTMATTER_RE.match(content.strip())
    if not match:
        raise ValueError("El .md no tiene frontmatter YAML (--- ... ---)")

    try:
        meta = yaml.safe_load(match.group(1)) or {}
    except yaml.YAMLError as e:
        raise ValueError(f"Frontmatter YAML inválido: {e}") from e

    if not isinstance(meta, dict):
        raise ValueError("El frontmatter debe ser un objeto YAML")

    body = match.group(2).strip()
    return {"meta": _normalize_meta(meta), "body": body}


def _as_bool(value: Any, default: bool = False) -> bool:
    if isinstance(value, bool):
        return value
    if value is None:
        return default
    return str(value).strip().lower() in {"1", "true", "yes", "si", "sí", "on"}


def _as_int(value: Any, default: int = 0) -> int:
    try:
        return max(0, int(value))
    except (TypeError, ValueError):
        return default


def _section_pattern(title: str) -> re.Pattern[str]:
    return re.compile(rf"^#\s+{re.escape(title)}\s*$", re.IGNORECASE | re.MULTILINE)


def get_section(body: str, title: str) -> str:
    """Devuelve el contenido de una sección `# Title` (hasta el siguiente #)."""
    match = _section_pattern(title).search(body)
    if not match:
        return ""
    after = match.end()
    nxt = re.search(r"^#\s+\S", body[after:], re.MULTILINE)
    end = after + nxt.start() if nxt else len(body)
    return body[after:end].strip()


def has_section(body: str, title: str) -> bool:
    return _section_pattern(title).search(body) is not None


def set_section(body: str, title: str, content: str) -> str:
    """Inserta o reemplaza una sección de nivel 1 conservando el resto."""
    content = content.strip()
    block = f"# {title}\n\n{content}\n" if content else f"# {title}\n"
    match = _section_pattern(title).search(body)

    if match:
        after = match.end()
        nxt = re.search(r"^#\s+\S", body[after:], re.MULTILINE)
        end = after + nxt.start() if nxt else len(body)
        head = body[: match.start()].rstrip()
        tail = body[end:].strip("\n")
        result = (head + "\n\n" if head else "") + block.rstrip("\n")
        if tail:
            result += "\n\n" + tail
        return result.strip() + "\n"

    base = body.rstrip()
    return (base + "\n\n" if base else "") + block


def ensure_profile_sections(body: str, meta: Dict[str, Any]) -> str:
    """Asegura las secciones del perfil vivo (capacidades/flujo/conocimiento/bitácora)."""
    if not has_section(body, SECTION_CAPABILITIES):
        tools = ", ".join(meta.get("tools") or []) or "ninguna"
        body = set_section(
            body,
            SECTION_CAPABILITIES,
            f"- Modelo base: {meta.get('model', 'reasoning')}\n"
            f"- Herramientas: {tools}\n"
            "- Canales: chat local (historial persistido)",
        )
    if not has_section(body, SECTION_WORKFLOW):
        body = set_section(
            body,
            SECTION_WORKFLOW,
            "- Recibe la tarea o pregunta del usuario.\n"
            "- Aplica su rol, objetivos e instrucciones.\n"
            "- Entrega una respuesta concreta y verificable.\n"
            "- Registra el resultado en su bitácora para aprender.",
        )
    if not has_section(body, SECTION_KNOWLEDGE):
        body = set_section(body, SECTION_KNOWLEDGE, "_Sin conocimiento consolidado todavía._")
    if not has_section(body, SECTION_LOG):
        body = set_section(body, SECTION_LOG, "_Sin actividad registrada todavía._")
    return body


def _normalize_meta(meta: Dict[str, Any]) -> Dict[str, Any]:
    tags = meta.get("tags") or []
    if isinstance(tags, str):
        tags = [t.strip() for t in tags.split(",") if t.strip()]
    clean_tags = [str(t).strip() for t in tags if str(t).strip()]

    tools = meta.get("tools") or []
    if isinstance(tools, str):
        tools = [t.strip() for t in tools.split(",") if t.strip()]
    clean_tools = [str(t) for t in tools if str(t) in TOOL_FUNCTIONS]

    model = str(meta.get("model") or "reasoning")
    if model not in VALID_MODELS:
        model = "reasoning"

    return {
        "name": slugify(str(meta.get("name") or "agente")),
        "display_name": str(meta.get("display_name") or "").strip(),
        "role": str(meta.get("role") or "").strip(),
        "model": model,
        "tools": clean_tools,
        "tags": clean_tags,
        "version": str(meta.get("version") or "1"),
        "auto_learn": _as_bool(meta.get("auto_learn"), True),
        "interactions": _as_int(meta.get("interactions"), 0),
        "tasks_completed": _as_int(meta.get("tasks_completed"), 0),
        "last_used": str(meta.get("last_used") or "").strip(),
        "last_channel": str(meta.get("last_channel") or "").strip(),
        "knowledge_updated_at": str(meta.get("knowledge_updated_at") or "").strip(),
    }


def build_md(meta: Dict[str, Any], body: str) -> str:
    """Serializa meta + body a Markdown con frontmatter."""
    normalized = _normalize_meta(meta)
    front_data: Dict[str, Any] = {
        "name": normalized["name"],
        "role": normalized["role"],
        "model": normalized["model"],
        "tools": normalized["tools"],
        "tags": normalized["tags"],
        "version": normalized["version"],
        "auto_learn": normalized["auto_learn"],
    }
    if normalized["display_name"]:
        front_data["display_name"] = normalized["display_name"]
    if normalized["interactions"]:
        front_data["interactions"] = normalized["interactions"]
    if normalized["tasks_completed"]:
        front_data["tasks_completed"] = normalized["tasks_completed"]
    if normalized["last_used"]:
        front_data["last_used"] = normalized["last_used"]
    if normalized["last_channel"]:
        front_data["last_channel"] = normalized["last_channel"]
    if normalized["knowledge_updated_at"]:
        front_data["knowledge_updated_at"] = normalized["knowledge_updated_at"]

    front = yaml.safe_dump(
        front_data,
        sort_keys=False,
        allow_unicode=True,
    ).strip()
    return f"---\n{front}\n---\n\n{body.strip()}\n"


# ============================================
# Store en disco
# ============================================
def _ensure_dir() -> Path:
    AGENTS_DIR.mkdir(parents=True, exist_ok=True)
    return AGENTS_DIR


def _agent_path(agent_id: str) -> Path:
    safe = slugify(agent_id)
    return AGENTS_DIR / f"{safe}.md"


def _unique_slug(name: str) -> str:
    base = slugify(name)
    slug = base
    i = 2
    while _agent_path(slug).exists():
        slug = f"{base}-{i}"
        i += 1
    return slug


def _summary_from_md(agent_id: str, parsed: Dict[str, Any]) -> Dict[str, Any]:
    meta = parsed["meta"]
    body = parsed["body"]
    goal = ""
    m = re.search(r"#\s*Goal\s*\n+(.+?)(?:\n#|\Z)", body, re.DOTALL | re.IGNORECASE)
    if m:
        goal = m.group(1).strip()
    path = _agent_path(agent_id)
    return {
        "id": f"custom:{agent_id}",
        "agent_id": agent_id,
        "kind": "custom",
        "name": meta.get("display_name")
        or meta["name"].replace("-", " ").title(),
        "role": meta["role"] or meta["name"].replace("-", " ").title(),
        "goal": goal,
        "model": meta["model"],
        "tools": meta["tools"],
        "tags": meta["tags"],
        "auto_learn": meta.get("auto_learn", True),
        "interactions": meta.get("interactions", 0),
        "tasks_completed": meta.get("tasks_completed", 0),
        "last_used": meta.get("last_used") or None,
        "last_channel": meta.get("last_channel") or None,
        "knowledge_updated_at": meta.get("knowledge_updated_at") or None,
        "knowledge_count": len(_parse_bullets(get_section(body, SECTION_KNOWLEDGE))),
        "updated_at": datetime.fromtimestamp(path.stat().st_mtime).isoformat()
        if path.exists()
        else None,
    }


def list_custom_agents() -> List[Dict[str, Any]]:
    """Lista resúmenes de agentes personalizados."""
    if not AGENTS_DIR.is_dir():
        return []

    agents = []
    for path in sorted(AGENTS_DIR.glob("*.md")):
        try:
            parsed = parse_md(path.read_text(encoding="utf-8"))
            agents.append(_summary_from_md(path.stem, parsed))
        except Exception as e:
            logger.warning(f"Agente .md inválido {path.name}: {e}")
    return agents


def get_custom_agent(agent_id: str) -> Optional[Dict[str, Any]]:
    path = _agent_path(agent_id)
    if not path.exists():
        return None
    raw = path.read_text(encoding="utf-8")
    parsed = parse_md(raw)
    return {**_summary_from_md(path.stem, parsed), "md": raw, "body": parsed["body"]}


def delete_custom_agent(agent_id: str) -> bool:
    path = _agent_path(agent_id)
    if path.exists():
        path.unlink()
        return True
    return False


def save_custom_agent(agent_id: str, content: str) -> Dict[str, Any]:
    """Guarda/actualiza un .md validando el formato y las secciones del perfil."""
    parsed = parse_md(content)
    slug = slugify(agent_id)
    body = ensure_profile_sections(parsed["body"], parsed["meta"])
    content = build_md({**parsed["meta"], "name": slug}, body)
    _ensure_dir()
    _agent_path(slug).write_text(content, encoding="utf-8")
    return get_custom_agent(slug) or {}


# ============================================
# Generación del .md con el LLM local
# ============================================
_GENERATION_PROMPT = """Eres un arquitecto de agentes de IA. A partir del NOMBRE y CONTEXTO del usuario, diseña un agente especializado.

NOMBRE: {name}
CONTEXTO DEL USUARIO:
{context}

Devuelve SOLO un documento Markdown, sin explicaciones antes ni después, con este formato EXACTO:

---
name: {slug}
role: <rol profesional en español, específico>
model: reasoning
tools: []
tags: [<tag1>, <tag2>, <tag3>]
version: "1.0"
---

# Goal
<objetivo concreto y medible del agente (2-4 frases)>

# Backstory
<historia y expertise del agente, en segunda persona, 3-5 frases>

# Operating Instructions
- <instrucción operativa concreta 1>
- <instrucción operativa concreta 2>
- <instrucción operativa concreta 3>
- <instrucción operativa concreta 4>
"""


# Un modelo local en CPU puede generar a ~2-3 tokens/s. Con el límite fijo de
# 300 s fallaba siempre antes de terminar; estos valores dejan margen real sin
# permitir esperas indefinidas.
LOCAL_OLLAMA_MAX_TOKENS = 900
LOCAL_OLLAMA_TIMEOUT = 900


def _effective_limits(
    resolved: Dict[str, Any],
    max_tokens: int,
    timeout: Optional[int] = None,
) -> tuple[int, int]:
    """Ajusta tokens/tiempo según proveedor, sin ignorar el perfil guardado."""
    budget = max(64, min(int(max_tokens), 32000))
    limit = int(timeout or resolved.get("timeout") or 300)
    if str(resolved.get("provider") or "") == "ollama":
        budget = min(budget, LOCAL_OLLAMA_MAX_TOKENS)
        limit = max(limit, LOCAL_OLLAMA_TIMEOUT)
    return budget, max(30, min(limit, 1800))


def _call_llm(prompt: str, model_key: str = "reasoning", max_tokens: int = 900) -> str:
    """Llamada bloqueante al LLM configurado (local o cloud). Lanza en fallo."""
    resolved = LLMConfig.resolve_model(model_key)
    budget, timeout = _effective_limits(resolved, max_tokens)
    result = _completion_text(
        [{"role": "user", "content": prompt}],
        resolved["params"],
        temperature=0.4,
        max_tokens=budget,
        timeout=timeout,
    )
    return result["text"]


def _fallback_md(name: str, context: str, model_key: str = "reasoning") -> str:
    """Configuración determinista si el LLM falla (siempre usable)."""
    slug = slugify(name)
    role = name.strip()
    goal = (
        f"Ayudar al usuario de forma experta y práctica en todo lo relacionado con "
        f"{context.strip()[:400]}"
    )
    backstory = (
        f"Eres {role}, un agente especializado creado a medida. "
        f"Tu experiencia se centra en: {context.strip()[:400]}. "
        "Trabajas con rigor, haces preguntas cuando falta contexto y entregas "
        "resultados concretos y accionables."
    )
    body = (
        f"# Goal\n{goal}\n\n"
        f"# Backstory\n{backstory}\n\n"
        "# Operating Instructions\n"
        "- Pide aclaraciones si el objetivo no está claro.\n"
        "- Estructura tus respuestas de forma accionable.\n"
        "- No inventes datos ni fuentes.\n"
    )
    meta = {
        "name": slug,
        "display_name": name.strip(),
        "role": role,
        "model": model_key if model_key in VALID_MODELS else "reasoning",
        "tools": [],
        "tags": [],
        "version": "1",
        "auto_learn": True,
    }
    body = ensure_profile_sections(body, meta)
    return build_md(meta, body)


def _sanitize_generated(
    raw: str,
    name: str,
    context: str,
    model_key: str = "reasoning",
) -> str:
    """Extrae/valida el .md generado por el LLM; fallback si está roto."""
    text = raw.strip()

    # Quitar fences ```markdown ... ```
    if text.startswith("```"):
        text = re.sub(r"^```[a-zA-Z]*\s*\n?", "", text)
        text = re.sub(r"\n?```\s*$", "", text).strip()

    # Recortar a partir del primer frontmatter si hay prefijo
    idx = text.find("---")
    if idx > 0:
        text = text[idx:].strip()

    try:
        parsed = parse_md(text)
    except Exception:
        return _fallback_md(name, context, model_key)

    meta = {
        **parsed["meta"],
        "name": slugify(name),
        "display_name": name.strip(),
        "model": model_key if model_key in VALID_MODELS else "reasoning",
    }
    body = parsed["body"]

    # Asegurar secciones mínimas
    if "# Goal" not in body and "# goal" not in body.lower():
        body = f"# Goal\nAyudar al usuario en: {context.strip()[:400]}\n\n{body}"
    if "# Backstory" not in body and "# backstory" not in body.lower():
        body += f"\n\n# Backstory\nEres {meta['role'] or name}, experto en: {context.strip()[:400]}."
    if "# Operating Instructions" not in body:
        body += (
            "\n\n# Operating Instructions\n"
            "- Pide aclaraciones si falta contexto.\n"
            "- Sé concreto y accionable.\n"
        )

    if not meta["role"]:
        meta["role"] = name.strip().title()

    meta.setdefault("auto_learn", True)
    body = ensure_profile_sections(body, meta)
    return build_md(meta, body)


def create_custom_agent(
    name: str,
    context: str,
    model_key: str = "reasoning",
    use_ai: bool = True,
) -> Dict[str, Any]:
    """Crea un agente personalizado: genera el .md y lo guarda."""
    name = name.strip()
    context = context.strip()
    if not name or not context:
        raise ValueError("Nombre y contexto son obligatorios")

    if model_key not in VALID_MODELS:
        model_key = "reasoning"

    slug = _unique_slug(name)
    md: Optional[str] = None

    if use_ai:
        try:
            prompt = _GENERATION_PROMPT.format(name=name, context=context, slug=slug)
            raw = _call_llm(prompt, model_key=model_key, max_tokens=900)
            md = _sanitize_generated(raw, name, context, model_key)
            logger.info(f"Agente '{slug}' generado con LLM")
        except Exception as e:
            logger.warning(f"Generación LLM falló para '{name}', uso plantilla: {e}")

    if md is None:
        md = _fallback_md(name, context, model_key)

    _ensure_dir()
    _agent_path(slug).write_text(md, encoding="utf-8")
    return get_custom_agent(slug) or {}


# ============================================
# Perfil vivo: bitácora + conocimiento
# ============================================
def _clean_text(value: Any, limit: int) -> str:
    text = re.sub(r"\s+", " ", str(value or "")).strip()
    if len(text) > limit:
        text = text[: limit - 1].rstrip() + "…"
    return text


def _activity_entry(
    channel: str,
    task: str,
    output: str,
    model: Optional[str],
    duration_seconds: Optional[float],
) -> str:
    ts = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    meta = f" · {channel}"
    if model:
        meta += f" [{model}]"
    entry = (
        f"- {ts}{meta} · Tarea: «{_clean_text(task, 180)}» "
        f"→ Resultado: «{_clean_text(output, 220)}»"
    )
    if duration_seconds:
        entry += f" ({float(duration_seconds):.1f}s)"
    return entry


def _parse_bullets(text: str) -> List[str]:
    bullets: List[str] = []
    for line in str(text or "").splitlines():
        match = re.match(r"^\s*[-*•]\s+(.+)$", line)
        if not match:
            continue
        item = re.sub(r"\s+", " ", match.group(1)).strip()
        # Quitar prefijos que el LLM añade a veces
        item = re.sub(
            r"^(aprendizaje|conocimiento|lección|leccion)\s*:\s*",
            "",
            item,
            flags=re.IGNORECASE,
        ).strip()
        if item and len(item) <= 300:
            bullets.append(item)
    return bullets


def record_activity(
    agent_id: str,
    channel: str,
    task: str,
    output: str,
    success: bool = True,
    model: Optional[str] = None,
    duration_seconds: Optional[float] = None,
) -> Dict[str, Any]:
    """Registra una interacción en el `.md` del agente (perfil vivo).

    Actualiza contadores (`interactions`, `tasks_completed`, `last_used`) y
    añade una entrada a `# Bitácora` (máx. 12). No llama al LLM.
    """
    kind, _, raw_id = agent_id.partition(":")
    if kind != "custom":
        return {"updated": False, "reason": "builtin"}

    with _activity_lock:
        data = get_custom_agent(raw_id)
        if not data:
            return {"updated": False, "reason": "not_found"}

        parsed = parse_md(data["md"])
        meta = parsed["meta"]
        body = parsed["body"]

        meta["interactions"] = int(meta.get("interactions", 0)) + 1
        if success:
            meta["tasks_completed"] = int(meta.get("tasks_completed", 0)) + 1
        meta["last_used"] = datetime.now(timezone.utc).isoformat()
        meta["last_channel"] = channel

        body = ensure_profile_sections(body, meta)
        existing = get_section(body, SECTION_LOG)
        lines = [
            line
            for line in existing.splitlines()
            if line.strip().startswith("- ")
        ]
        lines.append(_activity_entry(channel, task, output, model, duration_seconds))
        lines = lines[-MAX_LOG_ENTRIES:]
        body = set_section(body, SECTION_LOG, "\n".join(lines))
        body = ensure_profile_sections(body, meta)

        _ensure_dir()
        _agent_path(raw_id).write_text(
            build_md({**meta, "name": raw_id}, body), encoding="utf-8"
        )

        due = bool(meta.get("auto_learn")) and (
            meta["interactions"] % LEARN_EVERY_N_INTERACTIONS == 0
        )
        return {
            "updated": True,
            "interactions": meta["interactions"],
            "tasks_completed": meta["tasks_completed"],
            "due_for_learning": due,
            "auto_learn": bool(meta.get("auto_learn")),
        }


_CURATOR_PROMPT = """Eres el curador del perfil de un agente de IA.

PERFIL ACTUAL DE {name} ({role}):
{profile}

BITÁCORA RECIENTE (única fuente de aprendizaje):
{log}

Analiza SOLO la bitácora. Extrae conocimiento duradero y NUEVO:
preferencias del usuario, decisiones tomadas, datos validados, convenciones,
tareas recurrentes y lecciones aprendidas.

Reglas estrictas:
- NO repitas el rol, goal, backstory ni las instrucciones existentes.
- NO inventes datos ni incluyas detalles efímeros.
- Si la bitácora no aporta nada nuevo, responde exactamente: SIN_APRENDIZAJES
- Si hay aprendizajes, devuelve solo una lista de viñetas Markdown (máximo 8),
  una por aprendizaje, sin encabezados ni explicaciones.
"""


def consolidate_agent(
    agent_id: str,
    model_key: Optional[str] = None,
) -> Dict[str, Any]:
    """Destila la bitácora en `# Conocimiento` usando el LLM configurado.

    Bloqueante: llamar desde FastAPI con `asyncio.to_thread`.
    """
    kind, _, raw_id = agent_id.partition(":")
    if kind != "custom":
        raise ValueError("Solo los agentes personalizados tienen perfil .md")

    with _activity_lock:
        data = get_custom_agent(raw_id)
        if not data:
            raise ValueError(f"Agente personalizado '{raw_id}' no encontrado")

        parsed = parse_md(data["md"])
        meta = parsed["meta"]
        body = parsed["body"]

        log = get_section(body, SECTION_LOG)
        current_knowledge = get_section(body, SECTION_KNOWLEDGE)
        profile = body[:6000]

        prompt = _CURATOR_PROMPT.format(
            name=data["name"],
            role=data["role"],
            profile=profile,
            log=log[:3000] or "(sin actividad)",
        )
        raw = _call_llm(
            prompt,
            model_key=model_key or str(meta.get("model", "reasoning")),
            max_tokens=700,
        )
        new_bullets = _parse_bullets(raw)
        if not new_bullets or "SIN_APRENDIZAJES" in raw.upper():
            # Nada nuevo que consolidar: no modificamos el perfil.
            return data

        existing = _parse_bullets(current_knowledge)
        merged: List[str] = []
        seen: set[str] = set()
        for bullet in existing + new_bullets:
            key = bullet.lower()
            if key not in seen:
                seen.add(key)
                merged.append(bullet)
        merged = merged[-MAX_KNOWLEDGE_BULLETS:]

        if merged:
            body = set_section(
                body,
                SECTION_KNOWLEDGE,
                "\n".join(f"- {item}" for item in merged),
            )
        meta["knowledge_updated_at"] = datetime.now(timezone.utc).isoformat()

        _ensure_dir()
        _agent_path(raw_id).write_text(
            build_md({**meta, "name": raw_id}, body), encoding="utf-8"
        )
        return get_custom_agent(raw_id) or {}


# ============================================
# Integración con crews (CrewAI)
# ============================================
def build_custom_crew_agent(
    agent_id: str,
    model_key: Optional[str] = None,
    tools: Optional[List[str]] = None,
    verbose: bool = False,
    max_iter: int = 5,
    max_rpm: int = 10,
) -> Any:
    """Construye un Agent CrewAI a partir del `.md` de un agente custom.

    - `tools=None` usa las tools definidas en el frontmatter.
    - `tools=[]` fuerza un agente sin tools (útil con modelos 3B).
    """
    from crewai import Agent

    _, _, raw_id = agent_id.partition(":")
    raw_id = raw_id or agent_id
    data = get_custom_agent(raw_id)
    if not data:
        raise ValueError(f"Agente personalizado '{raw_id}' no encontrado")

    meta = parse_md(data["md"])["meta"]
    effective_model = model_key if model_key in VALID_MODELS else meta["model"]
    tool_names = meta.get("tools", []) if tools is None else tools
    goal = data.get("goal") or f"Cumplir las tareas asignadas como {data['role']}"

    return Agent(
        role=data["role"],
        goal=goal,
        backstory=data["body"],
        llm=LLMConfig.get_llm(effective_model),  # type: ignore[arg-type]
        tools=get_available_tools(tool_names),
        verbose=verbose,
        allow_delegation=False,
        max_iter=max_iter,
        max_rpm=max_rpm,
    )


def build_custom_crew_task(
    agent: Any,
    tema: str,
    context: Optional[List[Any]] = None,
) -> Any:
    """Crea una Task CrewAI para un agente custom y el tema indicado.

    `context` permite encadenar la salida de tareas anteriores en un
    pipeline multi-agente.
    """
    from crewai import Task

    return Task(
        description=tema,
        expected_output=(
            "Resultado completo, estructurado y accionable, aplicando el rol, "
            "objetivos, flujo de trabajo y conocimiento del agente."
        ),
        agent=agent,
        context=context or [],
    )


# ============================================
# Prompt de sistema para chat (custom + builtin)
# ============================================
def system_prompt_for(agent_id: str) -> Dict[str, Any]:
    """Construye system prompt + info para chatear con un agente.

    agent_id: "custom:<slug>" | "builtin:<key>"
    """
    kind, _, raw_id = agent_id.partition(":")

    if kind == "custom":
        data = get_custom_agent(raw_id)
        if not data:
            raise ValueError(f"Agente personalizado no encontrado: {raw_id}")
        system = (
            f"Eres {data['role']}.\n\n"
            f"{data['body']}\n"
            f"{CHAT_RULES}"
        )
        return {
            "system": system,
            "name": data["name"],
            "role": data["role"],
            "model": data["model"],
        }

    from src.agents.fabrica_agentes import AGENT_TEMPLATES

    template = AGENT_TEMPLATES.get(raw_id)
    if template is None:
        raise ValueError(f"Agente de sistema no encontrado: {raw_id}")

    system = (
        f"Eres {template.role}.\n\n"
        f"## Goal\n{template.goal}\n\n"
        f"## Backstory\n{template.backstory}\n"
        f"{CHAT_RULES}"
    )
    return {
        "system": system,
        "name": template.name or raw_id,
        "role": template.role,
        "model": template.model_key,
    }


def _extract_content_blocks(message: Any) -> List[Dict[str, Any]]:
    """Normaliza el contenido multimodal del mensaje del proveedor."""
    blocks: List[Dict[str, Any]] = []
    content = getattr(message, "content", None)

    def add_text(value: Any) -> None:
        text = str(value or "").strip()
        if text:
            blocks.append({"type": "text", "text": text})

    def add_media(kind: str, value: Any) -> None:
        if isinstance(value, dict):
            url = value.get("url") or value.get("data") or value.get("b64_json")
            mime = value.get("mime_type") or value.get("mime") or ""
        else:
            url = value
            mime = ""
        if not url:
            return
        block: Dict[str, Any] = {"type": kind, "url": str(url)}
        if mime:
            block["mime"] = str(mime)
        blocks.append(block)

    if isinstance(content, str):
        add_text(content)
    elif isinstance(content, list):
        for block in content:
            if isinstance(block, str):
                add_text(block)
                continue
            if not isinstance(block, dict):
                continue
            block_type = str(block.get("type") or "").lower()
            if block_type in ("text", "input_text", "output_text"):
                add_text(block.get("text") or block.get("content"))
            elif block_type in ("image_url", "output_image", "image"):
                add_media("image", block.get("image_url") or block.get("image") or block)
            elif block_type in ("video_url", "output_video", "video"):
                add_media("video", block.get("video_url") or block.get("video") or block)
    elif content:
        add_text(content)

    # Algunos proveedores devuelven los adjuntos fuera de content.
    for attr, kind in (("images", "image"), ("videos", "video")):
        value = getattr(message, attr, None)
        if isinstance(value, list):
            for item in value:
                add_media(kind, item)
        elif value:
            add_media(kind, value)

    return blocks


def _extract_message_text(message: Any) -> str:
    """Extrae solo el texto de un mensaje (compatibilidad)."""
    blocks = _extract_content_blocks(message)
    return "\n\n".join(
        str(block.get("text") or "")
        for block in blocks
        if block.get("type") == "text"
    ).strip()


def _completion_text(
    messages: List[Dict[str, str]],
    params: Dict[str, Any],
    temperature: float,
    max_tokens: int,
    timeout: int = 300,
) -> Dict[str, Any]:
    """Llama al LLM y evita respuestas vacías por modelos razonadores.

    Si el modelo gasta todo `max_tokens` en `reasoning_content` y devuelve
    `finish_reason=length` con content vacío, reintenta con 4096 tokens.
    """
    from litellm import completion

    budget = max(64, min(int(max_tokens), 4096))

    def _once(tokens: int):
        response = completion(
            messages=messages,
            temperature=max(0.0, min(float(temperature), 1.5)),
            max_tokens=tokens,
            timeout=timeout,
            **params,
        )
        choice = response.choices[0] if response.choices else None
        if choice is None:
            return response, "", None, 0, []
        blocks = _extract_content_blocks(choice.message)
        text = "\n\n".join(
            str(block.get("text") or "")
            for block in blocks
            if block.get("type") == "text"
        ).strip()
        reasoning = getattr(choice.message, "reasoning_content", None)
        reasoning_chars = len(str(reasoning or ""))
        return (
            response,
            text,
            getattr(choice, "finish_reason", None),
            reasoning_chars,
            blocks,
        )

    response, text, finish_reason, reasoning_chars, blocks = _once(budget)
    if not text and not blocks and (finish_reason == "length" or reasoning_chars):
        retry_budget = min(4096, max(2500, budget * 2))
        if retry_budget > budget:
            logger.info(
                f"Respuesta vacía (finish={finish_reason}, reasoning={reasoning_chars} chars); "
                f"reintentando con max_tokens={retry_budget}"
            )
            (
                response,
                text,
                finish_reason,
                reasoning_chars,
                blocks,
            ) = _once(retry_budget)

    if not text and not blocks:
        if finish_reason == "length" or reasoning_chars:
            raise RuntimeError(
                "El modelo no devolvió texto porque agotó max_tokens razonando "
                f"(finish_reason={finish_reason}). Selecciona 'Detallada' (4096 tokens) "
                "en el chat o usa un modelo no razonador."
            )
        raise RuntimeError(
            f"El modelo devolvió una respuesta vacía (finish_reason={finish_reason})."
        )

    usage = getattr(response, "usage", None)
    return {
        "text": text,
        "finish_reason": finish_reason,
        "reasoning_chars": reasoning_chars,
        "usage": usage,
        "content_blocks": blocks,
    }


def chat_completion(
    agent_id: str,
    messages: List[Dict[str, str]],
    model_override: Optional[str] = None,
    temperature: float = 0.5,
    max_tokens: int = 2500,
) -> Dict[str, Any]:
    """Genera la respuesta del agente en una conversación.

    Bloqueante: llamar desde FastAPI con asyncio.to_thread.
    `model_override` acepta slot (`reasoning`) o modelo (`opencode:kimi-k3`).
    """
    import time as _time

    info = system_prompt_for(agent_id)
    resolved = LLMConfig.resolve_model(model_override or str(info["model"]))
    params = resolved["params"]
    budget, timeout = _effective_limits(resolved, max_tokens)

    system = info["system"]
    try:
        from src.core.chat_store import get_summary

        summary = get_summary(agent_id)
        if summary:
            system += (
                "\n\n## Memoria resumida de esta conversación\n"
                "Usa estos antecedentes para mantener continuidad; no los repitas "
                "literalmente salvo que aporten a la respuesta.\n"
                f"{summary}"
            )
    except Exception:
        pass

    history = [
        {"role": m.get("role", "user"), "content": str(m.get("content", ""))}
        for m in messages[-30:]
        if m.get("content")
    ]
    payload = [{"role": "system", "content": system}] + history

    started = _time.time()
    result = _completion_text(
        payload,
        params,
        temperature=temperature,
        max_tokens=budget,
        timeout=timeout,
    )
    return {
        "reply": result["text"],
        "content_blocks": result.get("content_blocks", []),
        "model": resolved["effective_model"],
        "model_selection": resolved["selection"],
        "agent_id": agent_id,
        "duration_seconds": round(_time.time() - started, 1),
        "finish_reason": result["finish_reason"],
    }


_SUMMARY_PROMPT = """Eres el archivista de una conversación entre un usuario y un \
asistente. Resume la conversación para que el mismo asistente pueda recordar el \
contexto en turnos futuros.

Reglas:
- Devuelve 8-12 viñetas Markdown concisas.
- Incluye temas, decisiones, hechos, preferencias del usuario y pendientes.
- No inventes información ni repitas saludos o texto de relleno.
- Si ya hay un resumen previo, intégralo y actualízalo.

RESUMEN PREVIO:
{previous}

CONVERSACIÓN:
{transcript}
"""


def summarize_conversation(
    agent_id: str,
    model_key: str = "fast",
    max_messages: int = 80,
) -> Optional[str]:
    """Genera y guarda un resumen local del historial de UN agente.

    Se ejecuta en segundo plano para no bloquear la respuesta al usuario.
    Si el LLM falla, guarda un resumen extractivo de respaldo.
    """
    from src.core.chat_store import get_summary, get_transcript, set_summary

    rows = get_transcript(agent_id, max_messages)
    if len(rows) < 8:
        return get_summary(agent_id)
    covered_message_id = int(rows[-1].get("id") or 0)

    selected = [row for row in rows if str(row.get("content") or "").strip()]
    previous = get_summary(agent_id) or "(sin resumen previo)"
    lines: List[str] = []
    for row in selected[-max_messages:]:
        speaker = (
            "Usuario"
            if row.get("role") == "user"
            else str(row.get("agent_name") or "Asistente")
        )
        content = str(row.get("content") or "").strip()
        if content:
            lines.append(f"[{speaker}] {content[:1200]}")
    transcript = "\n".join(lines)[-14000:]
    if not transcript:
        return previous if previous != "(sin resumen previo)" else None

    summary: Optional[str] = None
    try:
        raw = _call_llm(
            _SUMMARY_PROMPT.format(previous=previous, transcript=transcript),
            model_key=model_key,
            max_tokens=700,
        )
        raw = raw.strip()
        if raw.startswith("```"):
            raw = re.sub(r"^```[a-zA-Z]*\s*", "", raw)
            raw = re.sub(r"\s*```$", "", raw)
        if len(raw) >= 40:
            summary = raw
    except Exception as exc:
        logger.warning("Resumen de conversación falló para {}: {}", agent_id, exc)

    if not summary:
        # Fallback local determinista: conserva los temas recientes.
        summary = "\n".join(
            f"- {line[:260]}" for line in lines[-10:] if line
        ).strip()
    if not summary:
        return None

    set_summary(agent_id, summary, covered_message_id)
    return summary
