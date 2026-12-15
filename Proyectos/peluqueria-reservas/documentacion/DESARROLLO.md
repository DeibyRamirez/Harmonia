# Guía de Desarrollo

**Entregable:** `documentacion/DESARROLLO.md`
**Versión:** v1.0.0 — 2026-12-14

---

## 1. Entorno de Desarrollo

### Requisitos Previos
- **Python 3.12+**
- **pip** / **venv**
- **Git**

### Configuración Inicial
```bash
# Clonar el repositorio
git clone <url-del-repo>
cd Proyectos/peluqueria-reservas/codigo

# Crear entorno virtual
python -m venv .venv
.\.venv\Scripts\Activate.ps1   # Windows PowerShell
# source .venv/bin/activate    # Linux/macOS

# Instalar dependencias
pip install -r requirements.txt

# Inicializar BD (idempotente)
python -c "import db; db.init_db()"
```

### Variables de Entorno
| Variable | Descripción | Por defecto |
|----------|-------------|-------------|
| `RESERVAS_DB` | Ruta absoluta al archivo SQLite | `codigo/data/reservas.db` (relativo a `db.py`) |

```powershell
# Windows PowerShell
$env:RESERVAS_DB="C:\ruta\personalizada\reservas.db"
# Linux/macOS
export RESERVAS_DB=/ruta/personalizada/reservas.db
```

---

## 2. Cómo Ejecutar

### Servidor de Desarrollo
```bash
cd codigo
python -m uvicorn app:app --host 127.0.0.1 --port 8010
```
- Formulario: http://127.0.0.1:8010/
- Health check: http://127.0.0.1:8010/health
- API docs (Swagger): http://127.0.0.1:8010/docs

### Variable de Entorno Opcional (BD personalizada)
```powershell
# Windows PowerShell
$env:RESERVAS_DB="C:\ruta\personalizada\reservas.db"
uvicorn app:app --host 127.0.0.1 --port 8010
```

---

## 3. Cómo Probar

### Tests Unitarios / Integración
```bash
cd codigo
python -m pytest -q
```
**Resultado esperado:** 29 tests pass (29 passed, 0 failed).

### Cobertura de Tests (C1–C8)
| Criterio | Tests |
|----------|-------|
| C1 Formulario + validación | `test_get_root_sirve_html`, `test_post_reserva_valida_201`, 8×validación 422 |
| C2 Unicidad + atomicidad | `test_post_misma_fecha_hora_409_conflicto`, `test_concurrencia_misma_franja_solo_una_201` (10 hilos) |
| C3 Conflicto 409 + alternativas | `test_post_misma_fecha_hora_409_conflicto` |
| C4 Éxito 201 + persistencia | `test_post_reserva_valida_201`, `test_listar_reservas` |
| C5 Rechazos 422 exhaustivos | 8 tests parametrizados |
| C6 Seguridad (SQLi + XSS) | `test_inyeccion_sql_no_rompe`, `test_texto_usuario_se_conserva_literal` |
| C7 Tests + concurrencia | Suite completa + `test_concurrencia_misma_franja_solo_una_201` |
| C8 Despliegue local | `uvicorn app:app --host 127.0.0.1 --port 8010` |

---

## 4. Estructura del Código

```
proyectos/peluqueria-reservas/
├── codigo/
│   ├── app.py              # FastAPI: rutas, validación, arranque
│   ├── db.py               # SQLite: init, consultas parametrizadas, UPSERT atómico, alternativas
│   ├── requirements.txt
│   ├── README.md
│   └── static/
│       ├── index.html      # Formulario + panel resultado + listado
│       ├── styles.css      # Tema oscuro neón
│       └── app.js          # fetch, validación UX, render seguro
├── tests/
│   └── test_reservas.py    # 29 tests (C1–C8 + concurrencia)
├── requirements.txt
└── README.md
```

### Responsabilidades por Archivo

| Archivo | Responsabilidad |
|---------|-----------------|
| `app.py` | FastAPI: rutas, validación autoritativa, mapeo 201/409/422, arranque |
| `db.py` | SQLite: init, consultas parametrizadas, UPSERT atómico, alternativas |
| `static/index.html` | Formulario + panel resultado + listado |
| `static/styles.css` | Tema oscuro neón, glassmorphism |
| `static/app.js` | fetch, validación UX, render seguro (textContent) |
| `tests/test_reservas.py` | 29 tests (C1–C8 + concurrencia) |

---

## 3. Convenciones de Código

### Python
- **Formato:** `black` (line-length 100)
- **Imports:** `isort` (perfil black)
- **Tipado:** `mypy --strict` (opcional)
- **Docstrings:** Google style (resumen + args + returns)

### JavaScript
- **ES6+** (sin transpilador)
- **ESLint** + **Prettier** (opcional)
- **Render seguro:** `textContent` / `createElement` / `appendChild` — **nunca** `innerHTML` con datos de usuario.

### Commits
- **Conventional Commits:** `feat:`, `fix:`, `refactor:`, `docs:`, `test:`, `chore:`
- Ejemplo: `feat: añadir endpoint de disponibilidad`

---

## 4. Checklist de Calidad (Pre-commit)

Antes de cada commit/push:

```bash
# Formato
black --check .
isort --check-only .

# Tipado (opcional)
mypy .

# Tests
python -m pytest -q

# Lint JS (opcional)
npx eslint static/app.js
npx prettier --check static/
```

---

## 5. Convenciones de Base de Datos

### Migraciones
- **Sin ORM ni herramienta de migraciones:** el esquema es simple y versionado en `db.py` (`init_db` idempotente).
- Cambios de esquema: editar `db.py` → `init_db()` recrea tablas si no existen.
- **Datos de producción:** no hay migraciones automáticas; cambios de esquema requieren migración manual o recreación de BD (proyecto monousuario local).

### Convenciones de Nombrado
- Tablas: `snake_case` plural (`reservaciones`)
- Columnas: `snake_case` (`creada_en`, `fecha`, `hora`)
- PK: `id INTEGER PRIMARY KEY AUTOINCREMENT`
- FK: `snake_case` + `_id` (no aplica hoy)
- Índices únicos: `ux_<tabla>_<columnas>` (ej. `ux_reservaciones_fecha_hora`)

---

## 5. Tests: Estructura y Convenciones

### Organización
```
tests/
├── test_reservas.py    # Tests de la app de reservas
├── conftest.py         # Fixtures compartidas (si crece)
```

### Nomenclatura
- Archivo: `test_<modulo>.py`
- Función: `test_<que_prueba>_<condicion>_<resultado_esperado>`
- Ejemplo: `test_post_misma_fecha_hora_409_conflicto`

### Fixtures
- `aislar_bd`: cada test usa BD temporal (`tmp_path` + `monkeypatch` + `importlib.reload(db_module)`)
- `client`: `TestClient(app)` global

### Patrones Comunes
```python
# Payload válido base
def reserva_valida(fecha=HOY, hora="10:00", **extra):
    base = {"nombre": "Juan Pérez", "fecha": fecha, "hora": hora, "servicio": "Corte"}
    base.update(extra)
    return base

# Parametrización
@pytest.mark.parametrize("hora", ["08:00", "18:00", "17:30"])
def test_hora_fuera_de_rango_422(hora):
    resp = client.post("/api/reservas", json=reserva_valida(hora=hora))
    assert resp.status_code == 422
```

---

## 6. Debugging Común

| Problema | Causa Probable | Solución |
|----------|----------------|----------|
| `sqlite3.OperationalError: database is locked` | Conexión no cerrada / transacción larga | Usar `_conn()` context manager; transacciones cortas |
| `UNIQUE constraint failed` | Doble reserva misma franja | Esperado: retorna 409, no es error |
| `pytest` no encuentra tests | `sys.path` no incluye raíz | `sys.path.insert(0, str(Path(__file__).resolve().parent.parent))` |
| `ModuleNotFoundError: db` | `sys.path` o `PYTHONPATH` | `cd codigo && python -m pytest` |
| `ModuleNotFoundError: fastapi` | Entorno virtual no activado | `.\.venv\Scripts\Activate.ps1` + `pip install -r requirements.txt` |

---

## 6. Convenciones de Commits y PRs

### Rama
- `main`: protegida, solo merges via PR
- `feat/<nombre>`, `fix/<nombre>`, `refactor/<nombre>`, `docs/<nombre>`

### PR Template
```markdown
## Qué cambia
- Breve descripción

## Cómo probar
- Pasos para verificar

## Checklist
- [ ] Tests pasan (`pytest -q`)
- [ ] Código formateado (`black`, `isort`)
- [ ] Docs actualizadas si aplica
- [ ] `CHANGELOG.md` actualizado
```

---

## 7. Checklist de Release

- [ ] Tests pasan (`pytest -q` → 29 passed)
- [ ] `black .` + `isort .` aplicados
- [ ] `CHANGELOG.md` actualizado (Keep a Changelog)
- [ ] `README.md` y docs sincronizadas
- [ ] Version bump en `pyproject.toml` / `setup.py` (si aplica)
- [ ] Tag `vX.Y.Z` en git
- [ ] Build de escritorio (si aplica): `.\build_desktop.bat`

---

## 8. Troubleshooting Rápido

| Síntoma | Acción |
|---------|--------|
| `database is locked` | Revisar conexiones abiertas; `_conn()` usa `with` |
| `UNIQUE constraint failed` | Esperado en conflicto → 409, no error |
| Tests lentos / flaky | Rate limit OpenCode (DeepSeek); reintentar o mockear LLM |
| Puerto 8010 ocupado | `Get-Process -Id (Get-NetTCPConnection -LocalPort 8010).OwningProcess | Stop-Process -Force` |
| `ModuleNotFoundError: fastapi` | Activar venv + `pip install -r requirements.txt` |
