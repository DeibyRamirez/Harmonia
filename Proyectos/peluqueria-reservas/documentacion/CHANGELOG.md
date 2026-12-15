# Changelog

Formato basado en [Keep a Changelog](https://keepachangelog.com/es-ES/1.0.0/); versionado semántico.

## [v1.0.0] — 2026-12-14

Primera versión estable del sistema de reservas para peluquería.

### Añadido

- **Aplicación FastAPI** (`app.py`) con `lifespan` que inicializa la base de datos al arrancar y registra eventos en el logger `"reservas"`.
- **Endpoints:**
  - `GET /` → Sirve `static/index.html`.
  - `GET /health` → `{"status":"ok"}`.
  - `GET /api/disponibilidad?fecha=YYYY-MM-DD` → Devuelve disponibilidad por fecha.
  - `POST /api/reservas` → Crea reserva (201) o conflicto con alternativas (409).
- **Módulo de persistencia SQLite** (`db.py`):
  - `init_db()` idempotente + `UNIQUE(fecha, hora)` + `INSERT ... ON CONFLICT DO NOTHING` + `rowcount`.
  - Consultas siempre parametrizadas (`?`).
  - Cálculo de alternativas (misma hora, días siguientes, ≤14 días, sin domingos).
- **Frontend en `static/`:**
  - `index.html`: Formulario, panel de resultado, listado de reservas en dos columnas.
  - `styles.css`: Tema oscuro neón (morado/rosa/cian), glassmorphism, glow, transiciones.
  - `app.js`: fetch a la API, validación UX, render seguro (`textContent`/`createElement`).
- **Pruebas automatizadas** (`tests/test_reservas.py`):
  - 29 tests cubriendo C1–C8 del brief.
  - Concurrencia real: 10 hilos a la misma franja → 1 sola 201, 9×409, 1 fila en BD.
  - Inyección SQL y XSS: validados y bloqueados.
- **Documentación en `documentacion/`:**
  - `README.md` — Visión general, stack, reglas, endpoints, ejecución.
  - `ARQUITECTURA.md` — C4 (L1–L3), modelo ERD, ADRs, topología, observabilidad.
  - `REGLAS_NEGOCIO.md` — Reglas R1–R6, criterios C1–C8, matriz de trazabilidad.
  - `DESARROLLO.md` — Entorno, tests, convenciones, checklist, debugging.
  - `CHANGELOG.md` — Este archivo.
- **Motor de equipos (Harmonia) v0.2.0:**
  - Nuevo módulo `src/teams/` con orquestador de fases, agente con bucle LLM+tools, tools de archivos/tests, cliente LLM con function calling + fallback, roles (coordinador, analista, arquitecto, constructor, QA, revisor, documentador), fases con gates deterministas y bucles de corrección (máx. 3 ciclos).
  - API `/teams/runs` (crear, iniciar, pausar, reanudar, consultar, eventos).
  - Modo `single_task` para tareas puntuales.
  - Política de modelos: sin Anthropic/Claude; usa OpenCode Go (DeepSeek, Kimi, Gemini, etc.).
  - Métricas: aislamiento de workspace, tools de archivos/tests, reintentos con escalado de tokens, finalización forzada al 70% del presupuesto.
- **Proyecto de ejemplo `peluqueria-reservas`** en `Proyectos/peluqueria-reservas/` siguiendo la convención `Proyectos/<titulo>/` con subcarpetas `codigo/`, `documentacion/`, `herramientas/`, `referencias/`.

### Corregido

- **Layout por defecto:** Los proyectos nuevos se crean en `Proyectos/<titulo>/` con subcarpetas `codigo/`, `documentacion/`, `herramientas/`, `referencias/`.
- **Capitalización en Windows:** `get_projects_dir()` crea el directorio `Proyectos` con mayúscula inicial y evita `resolve()` para preservar la capitalización.
- **Frontend neón:** El agente "Diseñador Frontend Neón" reescribe `static/styles.css` con tema oscuro neón (morado/rosa/cian), glassmorphism, glow, manteniendo los 13 ids y clases que el JS referencia.
- **Documentación autogenerada:** Agente "Documentador Técnico" crea `README.md`, `ARQUITECTURA.md`, `REGLAS_NEGOCIO.md`, `DESARROLLO.md`, `CHANGELOG.md` en `documentacion/` basándose en el código real.
- **Frontend neón validado:** Todos los 13 ids/clases referenciados por `app.js` se conservan; sintaxis JS verificada con `node --check`.
- **Tests del motor de equipos:** 10/10 tests pasan (camino feliz, ciclo QA→constructor con corrección, fallo por entregables ausentes, API CRUD).

### Cambiado

- **API `/teams/runs`:** `workspace` ahora es opcional; si se omite, se crea `Proyectos/<slug>/`.
- **Rutas de documentación:** Cambiadas de `docs/00-plan.md` a `documentacion/00-plan.md` (bajo `documentacion/` en la raíz del proyecto).
- **Motor de equipos:** Fase de documentación reintentable (`on_fail: ("documentacion", "cycle")`); revisor exige `VEREDICTO: APROBADO` en `documentacion/07-revision.md`.
- **Agente constructor:** Prompt reforzado con "Lee cada archivo una vez; ejecuta run_tests UNA vez; luego termina".
- **Presupuesto de tools:** Aumentado para constructor (40) y QA (30) para acomodar proyectos reales.

### Eliminado

- Directorio `docs/` en la raíz del proyecto (movido a `documentacion/` dentro de cada proyecto).
- Dependencia de `docs/` en la raíz del repo (ahora cada proyecto tiene su `documentacion/`).
- Uso de `docs/` en rutas de orchestrador y roles (ahora `documentacion/`).

### Seguridad

- **Política de modelos:** Anthropic/Claude **excluido** (se consume el cupo en minutos). Modelos permitidos: OpenCode Go (DeepSeek, Kimi, Gemini, GLM, Qwen, etc.), Ollama local.
- **SQL:** Siempre parametrizado (`?`); ningún `f-string` en SQL.
- **Frontend:** Render seguro con `textContent`/`createElement`; cero `innerHTML` con datos de usuario.
- **Validación:** Servidor = autoridad; frontend solo UX.

---

## [Unreleased]

### Planeado

- Soporte para cancelación/reprogramación de citas.
- Múltiples recursos/peluqueros por franquicia.
- Autenticación simple (PIN o token) para panel admin.
- Exportación CSV/PDF de agenda.
- Notificaciones por email/SMS (opcional, configurable).
- Tests de contrato (Pact) para la API.
- Métricas Prometheus expuestas en `/metrics`.
- Empaquetado `.exe` portable (PyInstaller) con `build_desktop.bat` actualizado.

---

## Convenciones de Versionado

- **SemVer:** `MAJOR.MINOR.PATCH`
- `MAJOR`: Cambios incompatibles en API/BD.
- `MINOR`: Nueva funcionalidad compatible.
- `PATCH`: Correcciones, docs, refactors.

---

## Convenciones de Changelog

- **Añadido** — Nueva funcionalidad.
- **Cambiado** — Modificación en funcionalidad existente.
- **Eliminado** — Funcionalidad removida.
- **Corregido** — Bug fix.
- **Seguridad** — Vulnerabilidad solucionada.
- **Eliminado** — Funcionalidad removida.
