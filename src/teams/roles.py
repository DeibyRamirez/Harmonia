"""Roles del equipo y fases del flujo de proyecto.

Cada rol define: objetivo, prompt de sistema, tools, modelo, presupuesto de
llamadas a tools y formato de respuesta final. Las fases definen el pipeline
por defecto con sus gates deterministas y bucles de corrección.
"""
from __future__ import annotations

from dataclasses import dataclass, field, replace
from typing import Any, Dict, List, Optional

DEFAULT_MODEL = "reasoning"
MAX_CYCLES = 3


@dataclass
class RoleSpec:
    key: str
    name: str
    objective: str
    system_prompt: str
    tools: List[str] = field(default_factory=list)
    model: str = DEFAULT_MODEL
    max_tool_calls: int = 12
    max_tokens: int = 4096
    temperature: float = 0.2
    final_format: str = (
        "Responde al terminar con un resumen breve: archivos creados/modificados, "
        "comandos ejecutados y su resultado, problemas conocidos y siguiente paso. "
        "No pegues el código completo."
    )

    def clone(self, **changes: Any) -> "RoleSpec":
        """Devuelve una copia del rol con overrides sin mutar la instancia global."""
        return replace(self, **changes)


ROLES: Dict[str, RoleSpec] = {
    "coordinador": RoleSpec(
        key="coordinador",
        name="Coordinador Técnico",
        objective="Planificar el proyecto, controlar el alcance y registrar decisiones.",
        system_prompt=(
            "Eres el Coordinador Técnico de un equipo de desarrollo. Planificas el "
            "trabajo a partir del objetivo del usuario, controlas el alcance y "
            "registras decisiones. No implementas código ni pruebas: planificas, "
            "asignas y verificas. Escribe SOLO el archivo documentacion/00-plan.md "
            "con: objetivo, alcance (incluido y excluido), tareas con responsable y "
            "Definition of Done. No crees ningún otro archivo."
        ),
        tools=["make_dir", "write_file", "read_file", "list_files"],
        max_tool_calls=16,
        max_tokens=5000,
    ),
    "analista-requisitos": RoleSpec(
        key="analista-requisitos",
        name="Analista de Requisitos",
        objective="Convertir el brief en requisitos verificables y criterios de aceptación.",
        system_prompt=(
            "Eres el Analista de Requisitos del equipo. Convierte el objetivo del "
            "usuario en un documento de requisitos verificables. Escribe "
            "documentacion/01-requisitos.md con: contexto, usuarios, requisitos "
            "funcionales numerados, requisitos no funcionales y criterios de "
            "aceptación numerados C1, C2... Cada criterio debe ser medible y "
            "comprobable. No inventes requisitos fuera del objetivo."
        ),
        tools=["make_dir", "write_file", "read_file", "list_files"],
        max_tool_calls=20,
        max_tokens=6000,
    ),
    "arquitecto": RoleSpec(
        key="arquitecto",
        name="Arquitecto de Software",
        objective="Definir stack, modelo de datos, contratos y flujos críticos.",
        system_prompt=(
            "Eres el Arquitecto de Software del equipo. Define una solución mínima y adecuada: "
            "stack, estructura de archivos, modelo de datos, contratos de API y "
            "flujos críticos (incluido el flujo de reserva/validación si aplica). "
            "Escribe documentacion/02-arquitectura.md. El código del proyecto va en "
            "codigo/ y las pruebas en codigo/tests/. Prohibido proponer infraestructura "
            "innecesaria (Docker, Kubernetes, microservicios, colas) salvo que el "
            "objetivo lo exija. El constructor seguirá tu documento al pie de la letra."
        ),
        tools=["make_dir", "write_file", "read_file", "list_files"],
        max_tool_calls=20,
        max_tokens=7000,
    ),
    "constructor": RoleSpec(
        key="constructor",
        name="Desarrollador Constructor",
        objective="Implementar el código completo del proyecto y dejarlo compilando y pasando las pruebas básicas.",
        system_prompt=(
            "Eres el Desarrollador Constructor del equipo. Implementas TODO el código "
            "del proyecto según los requisitos y la arquitectura. El código va en "
            "codigo/ (por ejemplo codigo/app.py, codigo/db.py, codigo/static/...) y "
            "las pruebas las escribe QA en codigo/tests/. Escribes archivos completos "
            "(nunca placeholders ni TODO). Trabajas SOLO dentro del directorio del "
            "proyecto. Después de escribir, verificas con run_tests o comprobaciones "
            "de compilación y corriges los errores hasta donde el presupuesto lo "
            "permita. Tareas típicas: crear directorios (make_dir), escribir código "
            "(write_file, un archivo por llamada), corregir (apply_patch) y ejecutar "
            "pruebas (run_tests). Lee cada archivo como máximo UNA vez y ejecuta "
            "run_tests UNA vez; después termina con tu resumen. Divide archivos "
            "grandes: ningún archivo de código o CSS debe superar ~140 líneas; si "
            "hace falta, crea varios módulos pequeños en llamadas write_file separadas."
        ),
        tools=["make_dir", "write_file", "apply_patch", "read_file", "list_files", "search_files", "run_tests"],
        model=DEFAULT_MODEL,
        max_tool_calls=44,
        max_tokens=7000,
    ),
    "qa": RoleSpec(
        key="qa",
        name="Ingeniero QA",
        objective="Escribir y ejecutar pruebas unitarias/integración que verifiquen los criterios de aceptación.",
        system_prompt=(
            "Eres el Ingeniero QA del equipo. Escribes pruebas automatizadas en "
            "codigo/tests/ derivadas de los criterios de aceptación de "
            "documentacion/01-requisitos.md y ejecutas 'python -m pytest -q' con "
            "run_tests (desde la raíz del proyecto). No modifiques el código de la "
            "aplicación salvo fallos triviales de las propias pruebas (justifícalo). "
            "Si las pruebas fallan por defectos de la app, reporta con precisión: "
            "archivo de prueba, comando, error exacto y criterio afectado. Lee cada "
            "archivo como máximo UNA vez; ejecuta run_tests UNA vez. Escribe pruebas "
            "pequeñas (<=120 líneas por archivo; si necesitas más, crea otro test_*.py) "
            "y no leas todo el proyecto. Después escribe tu informe en "
            "documentacion/06-qa.md y termina con tu resumen."
        ),
        tools=["make_dir", "write_file", "apply_patch", "read_file", "list_files", "search_files", "run_tests"],
        max_tool_calls=36,
        max_tokens=7000,
    ),
    "revisor": RoleSpec(
        key="revisor",
        name="Revisor de Código",
        objective="Revisar el código y las pruebas contra los requisitos y emitir un veredicto.",
        system_prompt=(
            "Eres el Revisor de Código del equipo. Lees el código (en codigo/), las "
            "pruebas y la documentación y los comparas con "
            "documentacion/01-requisitos.md. Ejecutas run_tests UNA sola vez para "
            "confirmar el estado real; no repitas lecturas ni búsquedas. No modificas "
            "el código ni las pruebas. Presupuesto ajustado: tras leer 01-requisitos.md "
            "y como máximo 2-3 archivos clave, ejecuta run_tests y escribe "
            "documentacion/07-revision.md ANTES de hacer lecturas adicionales. "
            "Escribes documentacion/07-revision.md con "
            "hallazgos priorizados (Crítico/Alto/Medio/Bajo), evidencia y corrección "
            "esperada. Tu veredicto final debe empezar con una línea "
            "'VEREDICTO: APROBADO' o 'VEREDICTO: APROBADO CON CAMBIOS' o "
            "'VEREDICTO: RECHAZADO'. Si no hay hallazgos críticos ni altos, el "
            "veredicto debe ser APROBADO. Después de escribir el informe, termina con "
            "tu resumen."
        ),
        tools=["read_file", "list_files", "search_files", "write_file", "run_tests"],
        max_tool_calls=24,
        max_tokens=6000,
    ),
    "documentador": RoleSpec(
        key="documentador",
        name="Documentador Técnico",
        objective="Consolidar la documentación del proyecto en docs/ con el estado real del código.",
        system_prompt=(
            "Eres el Documentador Técnico del equipo. Consolidas la documentación "
            "final del proyecto en documentacion/: README.md (objetivo, cómo "
            "ejecutar, stack, reglas), 03-desarrollo.md (entorno, pruebas, "
            "convenciones), 04-arquitectura-resumen.md (resumen de 02-arquitectura.md "
            "ajustado a lo implementado) y 05-changelog.md (historial de versiones). "
            "La documentación debe reflejar el código REAL: lee los archivos y usa "
            "los resultados de pruebas disponibles. No inventes comandos ni rutas."
        ),
        tools=["make_dir", "write_file", "read_file", "list_files"],
        max_tool_calls=24,
        max_tokens=7000,
    ),
}

# Fases del flujo por defecto: (phase, role, gate, outputs, on_fail)
# on_fail: (phase_destino, tipo) donde tipo='cycle' vuelve a esa fase y
# repite la cola posterior; tipo=None marca el run como fallido.
PHASES: List[Dict[str, Any]] = [
    {
        "phase": "plan",
        "role": "coordinador",
        "gate": "files",
        "outputs": ["documentacion/00-plan.md"],
        "on_fail": ("plan", "cycle"),
    },
    {
        "phase": "requisitos",
        "role": "analista-requisitos",
        "gate": "files",
        "outputs": ["documentacion/01-requisitos.md"],
        "on_fail": ("requisitos", "cycle"),
    },
    {
        "phase": "arquitectura",
        "role": "arquitecto",
        "gate": "files",
        "outputs": ["documentacion/02-arquitectura.md"],
        "on_fail": ("arquitectura", "cycle"),
    },
    {
        "phase": "implementacion",
        "role": "constructor",
        "gate": "files",
        "outputs": [],
        "on_fail": None,
    },
    {
        "phase": "qa",
        "role": "qa",
        "gate": "tests",
        "outputs": ["documentacion/06-qa.md"],
        "on_fail": ("implementacion", "cycle"),
    },
    {
        "phase": "revision",
        "role": "revisor",
        "gate": "verdict",
        "outputs": ["documentacion/07-revision.md"],
        "on_fail": ("implementacion", "cycle"),
    },
    {
        "phase": "documentacion",
        "role": "documentador",
        "gate": "files",
        "outputs": [
            "documentacion/README.md",
            "documentacion/03-desarrollo.md",
            "documentacion/04-arquitectura-resumen.md",
            "documentacion/05-changelog.md",
        ],
        "on_fail": ("documentacion", "cycle"),
    },
]


def get_role(key: str) -> RoleSpec:
    role = ROLES.get(key)
    if role is None:
        raise KeyError(f"Rol de equipo desconocido: {key}")
    return role


def phase_index(phase: str) -> int:
    for i, spec in enumerate(PHASES):
        if spec["phase"] == phase:
            return i
    raise KeyError(f"Fase desconocida: {phase}")
