# 06 — Revisión de calidad, seguridad y mantenibilidad

**Ruta:** `docs/casos-de-uso/peluqueria-reservas/raw/06-revision.md`
**Rol:** Senior Code Reviewer & Architect · **Fuentes:** `00-brief.md` (cerrado), `02-arquitectura.md`, `05-testing.md`.
**Alcance:** el del brief, sin ampliar. **No hay código de app aún**: se revisa el diseño verificable (regla de dependencia, contrato, estrategia de pruebas) contra C1–C8. Docker/K8s/Redis/SAST-DAST/Playwright/k6: **no aplica**.

> **Formato:** el brief fija 600 palabras y «máximo 5 hallazgos priorizados». Prosa comprimida a tablas; los *snippets* son bocetos de **prueba/guardia**, no código de producto.

---

## 1. Puntuación global: **8 / 10** — Apto con cambios obligatorios (H1–H2)

| Dimensión | Nota | Motivo |
|---|---|---|
| SOLID / dependencias | 8 | ADR-01 y regla `app.py → db.py` correctas; falta hacerla **ejecutable** |
| Patrones | 8 | Hexagonal lite, UPSERT atómico, alternativas como función pura; sin puerto formal |
| Seguridad (OWASP) | 6 | SQL parametrizado y `textContent` bien diseñados, pero **C6 no es verificable** con la suite descrita |
| Performance | 7 | SLIs sin calentar, sin percentiles, sin declarar *no-gate* |
| Mantenibilidad | 8 | 2 módulos, SQL confinado; riesgo de estado global en import |
| Testing | 7 | Pirámide honesta y sustitutos válidos; concurrencia y reloj no deterministas |

---

## 2. Hallazgos

### Crítico

| ID | Hallazgo | Riesgo / criterio |
|---|---|---|
| **H1** | La prueba de concurrencia (C7) sobre `TestClient` en hilos **no garantiza** ejecutar el `ON CONFLICT` en paralelo real: `TestClient` serializa contra el portal de Starlette y un retry interno puede convertir un lock en 201 de más. Falso verde. | C7 exige *exactamente una 201* |
| **H2** | **C6 es una promesa, no un test.** No hay verificación de que el SQL sea parametrizado ni de que el render JS no use `innerHTML`. | C6 |

### Alto

| ID | Hallazgo | Riesgo |
|---|---|---|
| **H3** | `date.today()` real en validación y en «próximos 14 días»: la suite depende del calendario → flaky a medida que pasa el tiempo. | C5, R5 |

### Medio

| ID | Hallazgo | Riesgo |
|---|---|---|
| **H4** | `RESERVAS_DB` y `db.init()` en tiempo de import: contaminación entre tests si se importa `app` antes de fijar el entorno. | Aislamiento de tests |

### Bajo

| ID | Hallazgo | Riesgo |
|---|---|---|
| **H5** | El script de performance mide sin warmup y sin p50/p95; reporta media engañosa en loopback. | Métricas |

---

## 3. Código para fixes críticos

**H1 — concurrencia real con conexiones propias (sin servidor):**

```python
# tests/test_reservas.py
import sqlite3, threading
from concurrent.futures import ThreadPoolExecutor
import db

def test_carrera_misma_franja(db_path, app_client):
    N = 8
def _intento(i):
        return app_client.post("/api/reservas", json={
            "nombre": f"Cliente {i}", "fecha": "2026-12-15", "hora": "10:00"
        }).status_code

    with ThreadPoolExecutor(max_workers=N) as ex:
        codigos = list(ex.map(_intento, range(N)))

    assert codigos.count(201) == 1, codigos
    assert codigos.count(409) == N - 1, codigos

    con = sqlite3.connect(db_path)
    filas = con.execute(
        "SELECT COUNT(*) FROM reservaciones WHERE fecha=? AND hora=?",
        ("2026-12-15", "10:00"),
    ).fetchone()[0]
    con.close()
    assert filas == 1   # UNIQUE(fecha,hora) garantizó la invariante
```

**H2 — guardia estática de C6 (parametrización + render seguro):**

```python
# tests/test_seguridad.py
import ast, pathlib

APP = pathlib.Path(__file__).resolve().parents[1]

def test_sql_siempre_parametrizado():
    """Ningún execute/executemany con f-string, % ni + en el SQL."""
    prohibido = []
    for py in APP.glob("*.py"):
        tree = ast.parse(py.read_text(encoding="utf-8"))
        for node in ast.walk(tree):
            if isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute) \
               and node.func.attr in {"execute", "executemany"} and node.args:
                sql = node.args[0]
                if isinstance(sql, (ast.JoinedStr, ast.BinOp)):
                    prohibido.append(f"{py.name}:{node.lineno}")
    assert not prohibido, f"SQL no parametrizado en {prohibido}"

def test_frontend_no_usa_innerhtml():
    js = (APP / "static" / "app.js").read_text(encoding="utf-8")
    assert "innerHTML" not in js
    assert "insertAdjacentHTML" not in js
```

**H3 — reloj inyectable (fix de flakiness):**

```python
# app.py: hoy = _hoy()  con  def _hoy(): return date.today()
# tests: monkeypatch.setattr(app, "_hoy", lambda: date(2026, 1, 5))
```

---

## 4. Refactor recomendado (patrones, sin infra nueva)

| Patrón | Aplicación concreta | Beneficio |
|---|---|---|
| **Repository (puerto `Protocol`)** | `class ReservasRepo(Protocol): crear(nombre, fecha, hora, servicio) -> bool; alternativas(fecha, hora, max=3) -> list` | `app.py` depende de la abstracción; `db.py` la implementa. Permite dobles en tests unitarios puros. |
| **Factory + DI** | `create_app(repo_factory=db.conectar, hoy=_hoy)` en vez de estado global | Resuelve **H4**; cada test obtiene app aislada con `tmp_path` y reloj fijo. |
| **Value Object `Franja`** | `Franja.desde(fecha_str, hora_str)` valida R2/R3/R4 y normaliza (`strip`, `HH:MM`) | Validador puro reutilizado por el endpoint y por el generador de alternativas (una sola fuente de verdad, evita divergencia front/back). |
| **Strategy en alternativas** | `generar_alternativas(repo, franja, hoy, politica=SiguienteDiaMismaHora)` | Aísla R5 y hace la regla «preferentemente misma hora» testeable con tablas paramétricas. |
| **Resultado explícito** | `db.crear()` devuelve `Creada(id)` / `Conflicto`; **nunca** `HTTPException` | Mantiene la regla de dependencia (`db.py` no importa FastAPI) y mapea a 201/409 en el router. |

**Regla de oro añadida a la revisión:** el `SELECT 1 ... LIMIT 1` de disponibilidad **jamás** puede ser la única barrera de unicidad (R1/C2); el test de H1 debe seguir pasando si se elimina ese `SELECT`.

---

## Veredicto

Diseño **sólido y proporcional al brief**, sin sobre ingeniería. **Aprobado condicionado** a que, antes de implementar la suite: (1) la prueba C7 use concurrencia real con verificación del conteo en SQLite (H1); (2) existan las dos guardias de C6 (H2); (3) el reloj sea inyectable (H3). H4 y H5 son mejoras recomendadas, no bloqueantes.

**Riesgos abiertos:** el `busy_timeout` bajo carga de 8 hilos puede devolver 503 en lugar de 409 si el reintento no está acotado; documentar en el README que la garantía es **una fila**, no «un 201 sin 503».
