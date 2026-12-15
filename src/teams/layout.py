"""Convención de directorios del motor de equipos.

Todo lo que crea Harmonia para un proyecto queda dentro de la carpeta
`Proyectos/<titulo-del-proyecto>/` (o en la ruta que el usuario indique),
con esta estructura estándar:

    Proyectos/<titulo>/
    ├── codigo/          # código fuente, tests y dependencias
    ├── documentacion/   # requisitos, arquitectura, QA, revisión, changelog
    ├── herramientas/    # notas sobre herramientas/scripts usados
    └── referencias/     # brief, decisiones y referencias externas
"""
from __future__ import annotations

import os
import re
import unicodedata
from pathlib import Path
from typing import List, Optional

_PROJECT_ROOT = Path(__file__).resolve().parents[2]

STANDARD_DIRS: List[str] = ["codigo", "documentacion", "herramientas", "referencias"]

# Ruta del directorio contenedor (configurable con TEAMS_PROJECTS_DIR).
PROJECTS_DIR = Path(
    os.getenv("TEAMS_PROJECTS_DIR") or str(_PROJECT_ROOT / "Proyectos")
).expanduser().resolve()


def get_projects_dir() -> Path:
    """Devuelve el directorio Proyectos (lee la variable en cada llamada)."""
    env = os.getenv("TEAMS_PROJECTS_DIR")
    if env:
        return Path(env).expanduser().resolve()
    # Forzar capitalización correcta en Windows sin normalize a minúsculas
    base = PROJECTS_DIR.parent
    target = base / "Proyectos"
    target.mkdir(parents=True, exist_ok=True)
    # No usar resolve() para preservar la capitalización en Windows
    return target


def slugify(name: str) -> str:
    """Convierte el título del proyecto en un slug seguro para directorio."""
    normalized = unicodedata.normalize("NFKD", str(name or "").strip())
    ascii_name = "".join(c for c in normalized if not unicodedata.combining(c))
    base = re.sub(r"[^\w\s-]", "", ascii_name, flags=re.UNICODE).lower()
    base = re.sub(r"[\s_]+", "-", base).strip("-")
    return base[:60] or "proyecto"


def resolve_workspace(title: str, workspace: Optional[str] = None) -> Path:
    """Resuelve la carpeta raíz de un proyecto.

    - Si `workspace` es una ruta absoluta (la indicó el usuario), se usa tal cual.
    - En caso contrario: `Proyectos/<slug del título>`.
    """
    if workspace and Path(workspace).expanduser().is_absolute():
        return Path(workspace).expanduser().resolve()
    # No usar resolve() para preservar la capitalización en Windows
    return get_projects_dir() / slugify(title)


def scaffold_project(root: Path) -> List[Path]:
    """Crea la estructura estándar del proyecto y devuelve los directorios."""
    created: List[Path] = []
    for name in STANDARD_DIRS:
        target = root / name
        target.mkdir(parents=True, exist_ok=True)
        created.append(target)
    return created
