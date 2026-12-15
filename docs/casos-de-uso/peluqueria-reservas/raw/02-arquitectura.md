# 02 — Arquitectura: Sistema web local de reservas para peluquería

**Ruta:** `docs/casos-de-uso/peluqueria-reservas/raw/02-arquitectura.md` · **Fuente:** `00-brief.md` (cerrado)
**Alcance:** monolito local monousuario, 1 proceso, 1 archivo SQLite, `127.0.0.1:8010`. Docker, K8s, Redis, colas, ORM, auth, pagos, notificaciones y APIs externas: **no aplica**.

## 0. Decisión y estructura

Uvicorn sirve API FastAPI + estáticos. Dos módulos: `app.py` (transporte + validación) y `db.py` (persistencia). Integridad de franja = `UNIQUE(fecha,hora)` **y** `INSERT ... ON CONFLICT(fecha,hora) DO NOTHING` + `rowcount`; el `SELECT` previo solo informa.

```text
proyectos/peluqueria-reservas/
├── app.py     # rutas, validación autoritativa, 201/409/422, arranque 127.0.0.1:8010
├── db.py      # init carpeta+tabla, SQL '?', UPSERT atómico, alternativas
├── static/{index.html, styles.css, app.js}   # fetch + textContent/createElement
├── tests/test_reservas.py
├── requirements.txt  # fastapi, uvicorn, pytest, httpx (ya instalados)
└── README.md
```

## 1. Contexto (C4 Nivel 1)

Actor único (cliente, navegador local); cero sistemas externos. Frontera: nada sale de `127.0.0.1`; el backend es autoridad de validación.

```mermaid
C4Context
  title C4 L1 - Contexto: reservas peluqueria local
  actor Cliente as "Cliente humano<br/>[navegador local]"
  system Reservas as "Sistema de Reservas Peluqueria<br/>[FastAPI + SQLite, 127.0.0.1:8010]"
  system Almacen as "Almacen SQLite<br/>[data/reservas.db]"
  Rel(Cliente, Reservas, "201 o 409 con alternativas", "HTTP/JSON + HTML")
  Rel(Reservas, Almacen, "Lee disponibilidad, inserta", "SQL parametrizado qmark")
```

## 2. Contenedores (C4 Nivel 2)

```mermaid
C4Container
  title C4 L2 - Contenedores
  person Cliente as "Cliente"
  container_boundary SYS as "Reservas Peluqueria (127.0.0.1:8010)" {
    container Front as "Frontend estatico<br/>[HTML/CSS/JS sin framework]"
    container API as "API Reservas<br/>[FastAPI 0.111 + Uvicorn 0.30 / Py 3.12]"
    container_db DB as "Base de datos<br/>[SQLite 3 archivo]"
  }
  Rel(Cliente, Front, "GET /", "HTTP")
  Rel(Front, API, "fetch disponibilidad y reservas", "JSON sobre HTTP")
  Rel(API, DB, "SELECT / INSERT atomico", "sqlite3, conexion corta")
```

| Contenedor | Responsabilidad | Contrato |
|---|---|---|
| Frontend estático | Formulario, validación UX, render seguro | `GET /` + JSON |
| API Reservas | R1–R6, validación autoritativa, 201/409/422 | HTTP JSON `127.0.0.1:8010` |
| SQLite `data/reservas.db` | Persistencia e integridad (`UNIQUE`) | SQL con `?` |

## 3. Componentes (C4 Nivel 3, contenedor API)

```mermaid
C4Component
  title C4 L3 - Componentes de la API
  container API as "API Reservas" {
    component Router as "Router HTTP [FastAPI]"
    component Validador as "Validador de dominio [puro]"
    component Servicio as "Servicio de Reservas [casos de uso]"
    component Repo as "Repositorio SQLite [sqlite3]"
    component AltGen as "Generador de Alternativas<br/>[max 3 / 14 dias]"
    component Obs as "Observabilidad [logging + contadores]"
  }
  container_db DB as "SQLite"
  Rel(Router, Validador, "valida cuerpo/query")
  Rel(Router, Servicio, "invoca caso de uso")
  Rel(Servicio, Repo, "persiste/consulta")
  Rel(Servicio, AltGen, "alternativas si conflicto")
  Rel(AltGen, Repo, "verifica candidata libre")
  Rel(Repo, DB, "SQL con '?'", "sqlite3")
  Rel(Router, Obs, "registra resultado")
```

**Regla de dependencia (Hexagonal/Clean):** `app.py → db.py` solamente. `db.py` no importa FastAPI ni lanza `HTTPException`; devuelve datos o resultado de conflicto. Validador y política de alternativas son funciones puras; todo el SQL vive en `db.py`.

## 4. ADRs

| ID | Decisión | Contexto | Consecuencias |
|---|---|---|---|
| ADR-01 | Monolito en 2 módulos; sin capas extra ni microservicios | 1 usuario, 4 endpoints | (+) simple, testeable con `TestClient`; (−) disciplina: nada de SQL en `app.py` |
| ADR-02 | Unicidad atómica: `ON CONFLICT(fecha,hora) DO NOTHING` + `rowcount==0` → 409 | Carrera check-then-insert (C2/C3/C7) | (+) cero duplicados, 1×201 en concurrencia; (−) exige SQLite ≥ 3.24 |
| ADR-03 | `fecha`/`hora` TEXT canónico, no `datetime` | R3/R4 exigen ISO y `HH:MM` | (+) igualdad y orden lexicográfico; (−) normalización obligatoria |
| ADR-04 | 409 plano `{detail, alternativas}`; 422 estándar FastAPI | `HTTPException` anida en `detail` y el brief exige la raíz | (+) contrato explícito; (−) dos formatos, ambos en español |
| ADR-05 | Observabilidad mínima: logging + `/health` + contadores en memoria | Prohibido Prometheus/Grafana/APM | (+) cero dependencias; (−) sin retención |
| ADR-06 | Alternativas en lectura, sin reservar ni bloquear | R5 pide «hasta 3 disponibles» | (+) sin estado; (−) pueden ocuparse antes de confirmar (nuevo 409) |

## 5. Bounded Contexts (DDD)

Un solo Bounded Context: **Reservas**. Módulos internos: **Agenda** (Core; R1–R2), **Reserva** (Core; R3–R6), **Sugerencia** (Supporting; R5).

**Lenguaje ubicuo:** `Franja` (VO `(fecha,hora)`, lista cerrada 09:00–17:00, lunes–sábado); `Franja ocupada`; `Abierto`; `Alternativa` (VO `{fecha,hora}` libre, ≤14 días); `Reserva` (agregado raíz `{id,nombre,fecha,hora,servicio,creada_en}`).
**Invariante:** no existe más de una `Reserva` por `Franja`, garantizada por `ON CONFLICT` + `UNIQUE`, nunca por el `SELECT 1 ... LIMIT 1`.
**Eventos in-process (sin cola):** `ReservaCreada`, `ReservaRechazada(franja, alternativas)` → log y contadores.
**Fuera del modelo:** cancelación, pago, notificación, peluquero como recurso, cliente como entidad.

## 6. Flujo de datos

```mermaid
sequenceDiagram
  participant F as Frontend
  participant A as API (app.py)
  participant R as db.py
  participant S as SQLite
  F->>A: POST /api/reservas
  A->>A: validacion autoritativa (R2,R3,R4)
  A->>R: crear_reserva(...)
  R->>S: INSERT ... ON CONFLICT(fecha,hora) DO NOTHING
  alt rowcount = 1
    S-->>R: fila creada
    R-->>A: reserva
    A-->>F: 201 {mensaje, reserva}
  else rowcount = 0
    S-->>R: 0 filas
    R-->>A: conflicto
    A->>R: alternativas(fecha, hora, max=3, <=14 dias)
    R->>S: SELECT 1 ... WHERE fecha=? AND hora=? LIMIT 1
    S-->>R: libre / ocupada
    R-->>A: lista de 0..3
    A-->>F: 409 {detail, alternativas}
  end
  F->>F: render seguro (textContent/createElement)
```

**Alternativas (R5):** misma hora en días abiertos siguientes primero, luego otras horas; se filtran domingos, fechas pasadas y horas fuera de 09:00–17:00 con el mismo validador; máximo 3, orden ascendente; `[]` si no hay.

## 7. Contratos de API (OpenAPI 3.1, extracto)

```yaml
openapi: 3.1.0
info: { title: API Reservas Peluqueria, version: 1.0.0 }
servers: [{ url: 'http://127.0.0.1:8010' }]
paths:
  /health:
    get:
      responses: { '200': { description: ok, content: { application/json: { schema: { type: object, properties: { status: { const: ok } } } } } } }
  /api/disponibilidad:
    get:
      parameters: [{ name: fecha, in: query, required: true, schema: { type: string, format: date } }]
      responses:
        '200': { description: 9 franjas en orden, content: { application/json: { schema: { type: object, required: [fecha, abierto, horarios], properties: { fecha: { type: string, format: date }, abierto: { type: boolean }, horarios: { type: array, minItems: 9, maxItems: 9, items: { type: object, properties: { hora: { type: string }, disponible: { type: boolean } } } } } } } } }
        '422': { description: fecha invalida, pasada o domingo }
  /api/reservas:
    post:
      requestBody: { required: true, content: { application/json: { schema: { type: object, required: [nombre, fecha, hora], properties: { nombre: { type: string, minLength: 2, maxLength: 80 }, fecha: { type: string, format: date }, hora: { type: string, example: '10:00' }, servicio: { type: string, maxLength: 80, default: '' } } } } } }
      responses:
        '201': { description: Reserva confirmada, content: { application/json: { schema: { type: object, properties: { mensaje: { const: Reserva confirmada }, reserva: { $ref: '#/components/schemas/Reserva' } } } } } }
        '409': { description: Franja ocupada, content: { application/json: { schema: { type: object, required: [detail, alternativas], properties: { detail: { type: string }, alternativas: { type: array, maxItems: 3, items: { $ref: '#/components/schemas/Alternativa' } } } } } } }
        '422': { description: Datos invalidos, mensaje en espanol }
components:
  schemas:
    Reserva: { type: object, properties: { id: { type: integer }, nombre: { type: string }, fecha: { type: string }, hora: { type: string }, servicio: { type: string }, creada_en: { type: string } } }
    Alternativa: { type: object, properties: { fecha: { type: string, format: date }, hora: { type: string } } }
```

## 8. Modelo de datos (ERD)

```mermaid
erDiagram
  RESERVACIONES {
    INTEGER id PK "AUTOINCREMENT"
    TEXT nombre "NOT NULL; 2-80 tras strip"
    TEXT fecha "NOT NULL; ISO YYYY-MM-DD"
    TEXT hora "NOT NULL; HH:MM 09:00-17:00"
    TEXT servicio "NOT NULL DEFAULT ''; <=80"
    TEXT creada_en "NOT NULL; ISO-8601"
  }
```

`UNIQUE(fecha,hora)` es la clave natural (segunda clave lógica). Sin tablas de cliente, servicio ni peluquero. `db.init()` crea `data/` (o el directorio de `RESERVAS_DB`) y la tabla: arranque idempotente; ruta resuelta respecto a `app.py`.

## 9. Topología de despliegue

```mermaid
flowchart LR
  subgraph LOCAL["Maquina local - loopback 127.0.0.1"]
    B["Navegador http://127.0.0.1:8010"] -->|HTTP| U["Uvicorn 0.30 - 1 worker, 1 proceso"]
    U --> A["FastAPI 0.111 - app.py + db.py"]
    A -->|sqlite3, conexion corta| D[("data/reservas.db o $RESERVAS_DB")]
  end
  N["Servicios externos / nube: NO APLICA"] --- LOCAL
```

- **Unidad de despliegue:** `uvicorn app:app --host 127.0.0.1 --port 8010`; 1 worker (SQLite serializa escrituras; brief monousuario).
- **Arranque:** `db.init()` idempotente + `StaticFiles` montado en `static/`. **Configuración:** sólo `RESERVAS_DB`. Sin secretos ni orquestación.

## 10. Observabilidad y patrones de resiliencia

| Señal / patrón | Implementación (stdlib, sin infra) | Motivo |
|---|---|---|
| Logging | `logging` a stdout: método, ruta, status, duración ms; sin datos personales | Diagnóstico local |
| Health check | `GET /health` → `{status: ok}` | Sondeo de arranque |
| Métricas | Contadores en memoria: `peticiones`, `201`, `409`, `422`, `500`, `db_locked` | Tasa de conflicto real |
| Circuit breaker | **No aplica** (sin dependencias remotas). Equivalente: *fail-fast* si `db.init()` falla, sin servir tráfico | Evitar 500 tardíos |
| Retry | **No aplica** en cliente/servidor. Alternativa acotada: `timeout` de conexión SQLite y 1 reintento ante `database is locked`, luego 503 | Lock transitorio |
| Bulkhead | **No aplica** (1 worker, 1 usuario). Equivalente: conexión SQLite por petición y cerrada al final; transacciones cortas | Aislar el lock |
| Timeout | `busy_timeout` ~5 s en la conexión | No bloquear la petición |
| Idempotencia | `POST`