# Arquitectura del Sistema de Reservas para Peluquería

**Entregable:** `documentacion/ARQUITECTURA.md`
**Fuente de requisitos (cerrada):** `documentacion/01-requisitos.md` (o `docs/01-requisitos.md` en la versión anterior)
**Alcance:** monolito local monousuario, un proceso, un archivo SQLite, `127.0.0.1:8010`. Sin Docker, Kubernetes, Redis, colas, ORM, autenticación, pagos, notificaciones ni APIs externas. Lo que exceda el brief se declara «no aplica».

---

## 0. Decisión arquitectónica en una línea

Uvicorn sirve en `127.0.0.1:8010` una API FastAPI y los activos estáticos, con separación interna en dos módulos: `app.py` (transporte + validación) y `db.py` (persistencia). La integridad de la franja se garantiza con la restricción `UNIQUE(fecha, hora)` **más** una única sentencia atómica `INSERT ... ON CONFLICT(fecha, hora) DO NOTHING` + inspección de `rowcount`; el `SELECT` previo es solo informativo.

```text
proyectos/peluqueria-reservas/
├── codigo/
│   ├── app.py              # Router HTTP, validación autoritativa, mapeo 201/409/422, arranque 127.0.0.1:8010
│   ├── db.py               # init, consultas parametrizadas '?', UPSERT atómico, alternativas
│   ├── static/index.html   # Formulario, panel de resultado, listado de reservas
│   ├── styles.css          # Estilos neón oscuros
│   └── app.js              # fetch a la API, validación UX, render seguro (textContent/createElement)
├── tests/
│   └── test_reservas.py
├── requirements.txt
└── README.md
```

---

## 1. Contexto del sistema — C4 Nivel 1

Actor: **un Cliente humano** en la misma máquina (navegador local). Sistemas externos: **ninguno** (declarado «no aplica»). El almacén SQLite es interno al sistema. Frontera del sistema: **todo es local**; ningún dato sale de `127.0.0.1`. Único límite de confianza: navegador del cliente frente al proceso Python. El backend es la autoridad de validación; el navegador solo aporta validación UX.

```mermaid
C4Context
  title C4 L1 - Contexto: Sistema web local de reservas para peluqueria
  actor Cliente as "Cliente humano<br/>[Persona, navegador local]"
  system Reservas as "Sistema de Reservas Peluqueria<br/>[FastAPI + SQLite, 127.0.0.1:8010]"
  system Almacen as "Almacen de datos SQLite<br/>[data/reservas.db]"
  Rel(Cliente, Reservas, "Rellena el formulario y envia; recibe confirmacion o 409 con alternativas", "HTTP/JSON + HTML")
  Rel(Reservas, Almacen, "Lee disponibilidad e inserta reservas", "SQL parametrizado (qmark)")
```

Frontera del sistema: **todo es local**; ningún dato sale de `127.0.0.1`. Único límite de confianza: navegador del cliente frente al proceso Python. El backend es la autoridad de validación; el navegador solo aporta validación UX.

---

## 2. Contenedores — C4 Nivel 2

```mermaid
C4Container
  title C4 L2 - Contenedores del sistema de reservas
  person Cliente as "Cliente"
  container_boundary SYS as "Sistema de Reservas Peluqueria (127.0.0.1:8010)" {
    container Front as "Frontend estatico<br/>[HTML/CSS/JS sin framework]<br/>static/"
    container API as "API Reservas<br/>[FastAPI 0.111 + Uvicorn 0.30, Python 3.12]<br/>app.py + db.py"
    container_db DB as "Base de datos de reservas<br/>[SQLite 3, archivo local]<br/>data/reservas.db"
  }
  Rel(Cliente, Front, "Abre el formulario", "HTTP GET /")
  Rel(Cliente, API, "Envia reserva y consulta disponibilidad", "HTTP/JSON")
  Rel(Front, API, "fetch a /api/disponibilidad y POST /api/reservas", "JSON sobre HTTP")
  Rel(API, DB, "SELECT disponibilidad, INSERT atomico, SELECT alternativas", "sqlite3, conexion corta por peticion")
```

| Contenedor | Responsabilidad | Tecnología | Contrato |
|---|---|---|---|
| Frontend estático | Formulario, validación UX, render seguro | HTML/CSS/JS | `GET /`; consume JSON |
| API Reservas | Validación autoritativa, reglas R1–R6, códigos 201/409/422 | FastAPI 0.111 / Uvicorn 0.30 | HTTP JSON en `127.0.0.1:8010` |
| Base de datos | Persistencia e integridad (`UNIQUE(fecha,hora)`) | SQLite 3 (`sqlite3` estándar) | SQL con placeholders `?` |

---

## 3. Componentes clave — C4 Nivel 3 (contenedor API)

```mermaid
C4Component
  title C4 L3 - Componentes del contenedor API Reservas
  container API as "API Reservas" {
    component Router as "Router HTTP<br/>[FastAPI]<br/>GET /, /health, /api/disponibilidad; POST /api/reservas"
    component Validador as "Validador de dominio<br/>[funciones puras]<br/>fecha ISO, dia habil, franja 09-17, nombre 2-80, servicio <=80"
    component Servicio as "Servicio de Reservas<br/>[casos de uso]<br/>reservar(), disponibilidad(), alternativas()"
    component Repo as "Repositorio SQLite<br/>[sqlite3]<br/>INSERT ON CONFLICT, SELECT parametrizado"
    component AltGen as "Generador de Alternativas<br/>[politica]<br/>max 3, ventana 14 dias, misma hora preferente"
    component Obs as "Observabilidad<br/>[logging estandar + contadores en memoria]"
  }
  container_db DB as "SQLite data/reservas.db"
  Rel(Router, Validador, "Valida cuerpo/query", "llamada en proceso")
  Rel(Router, Servicio, "Invoca caso de uso", "llamada en proceso")
  Rel(Servicio, Repo, "Persiste y consulta", "llamada en proceso")
  Rel(Servicio, AltGen, "Pide sugerencias si hay conflicto", "llamada en proceso")
  Rel(AltGen, Repo, "Verifica candidata libre", "SELECT parametrizado")
  Rel(Router, Obs, "Registra peticion y resultado", "llamada en proceso")
  Rel(Servicio, Obs, "Incrementa contadores 201/409/422", "llamada en proceso")
```

| Componente | Archivo | Entrada | Salida |
|---|---|---|---|
| Router HTTP | `app.py` | Petición HTTP | Respuesta HTTP JSON/HTML |
| Validador de dominio | `app.py` (funciones puras) | Campos crudos | Valores canónicos o 422 |
| Servicio de Reservas | `app.py` | Valores canónicos | `Reserva` o `Conflicto` |
| Repositorio SQLite | `db.py` | Tuplas canónicas | Filas / `rowcount` |
| Generador de Alternativas | `db.py` | `(fecha, hora)` en conflicto | Lista de 0–3 `Alternativa` |

**Regla de dependencia (Hexagonal/Clean simplificado):** la dirección es `app.py → db.py` únicamente. `db.py` **no** importa FastAPI ni lanza `HTTPException`: devuelve datos o un resultado de conflicto. El mapeo a 201/409/422 vive solo en `app.py`. Todo el SQL está confinado en `db.py`.

---

## 4. Bounded Contexts (DDD)

**Un único Bounded Context: *Reservas*.** Las subáreas son módulos internos, no servicios separados.

| Módulo | Tipo | Responsabilidad | Reglas |
|---|---|---|---|
| **Agenda** | Core | Define franjas válidas y su estado libre/ocupada por fecha | R1, R2 |
| **Reserva** | Core | Alta de reserva y control del conflicto | R3, R4, R5, R6 |
| **Sugerencia** | Supporting | Cálculo de hasta 3 alternativas libres | R5 |

**Lenguaje ubicuo:** `Franja` (VO) = `(fecha, hora)` con hora en la lista cerrada `09:00…17:00` y día lunes–sábado; `Franja ocupada` = existe `Reserva` para esa `Franja`; `Abierto` = día hábil; `Alternativa` (VO) = `{fecha, hora}` libre dentro de los próximos 14 días; `Reserva` (agregado raíz) = `{id, nombre, fecha, hora, servicio, creada_en}`.

**Invariante del agregado *Reserva*:** *no puede existir más de una Reserva con la misma `Franja`*. Se garantiza en dos capas: el repositorio ejecuta una sola sentencia con `ON CONFLICT(fecha, hora) DO NOTHING` y la base refuerza con `UNIQUE(fecha, hora)`. El `SELECT 1 ... LIMIT 1` es informativo/UX y nunca la garantía.

**Eventos de dominio (in-process, sin cola):** `ReservaCreada`, `ReservaRechazada(franja, alternativas)`; se consumen localmente para logging y contadores. **Fuera del modelo:** cancelaciones, reprogramación, múltiples peluqueros, notificaciones — todo declarado «fuera de alcance».

---

## 5. Modelo de datos (ERD)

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

`UNIQUE(fecha,hora)` es la clave natural (segunda clave lógica). Sin tablas de cliente, servicio ni peluquero. `db.init()` crea `data/` (o el directorio de `RESERVAS_DB`) y la tabla: arranque idempotente; ruta resuelta respecto a `db.py`.

---

## 6. Topología de despliegue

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
- **Variable de entorno opcional:** `RESERVAS_DB` para ruta alternativa de la BD.

---

## 7. Observabilidad y patrones de resiliencia

| Señal / patrón | Implementación (stdlib, sin infra) | Motivo |
|---|---|---|
| Logging | `logging` a stdout: método, ruta, status, duración ms; sin datos personales | Diagnóstico local |
| Health check | `GET /health` → `{status: ok}` | Sondeo de arranque |
| Métricas | Contadores en memoria: `peticiones`, `201`, `409`, `422`, `500`, `db_locked` | Tasa de conflicto real |
| Circuit breaker | **No aplica** (sin dependencias remotas). Equivalente: *fail-fast* si `db.init()` falla, sin servir tráfico | Evitar 500 tardíos |
| Retry | **No aplica** en cliente/servidor. Alternativa acotada: `timeout` de conexión SQLite y 1 reintento ante `database is locked`, luego 503 | Lock transitorio |
| Bulkhead | **No aplica** (1 worker, 1 usuario). Equivalente: conexión SQLite por petición y cerrada al final; transacciones cortas | Aislar el lock |
| Timeout | `busy_timeout` ~5 s en la conexión | No bloquear la petición |
| Idempotencia | `POST /api/reservas` idempotente por `UNIQUE(fecha,hora)` | Reintentos seguros |

---

## 8. Contratos de API (OpenAPI)

```yaml
openapi: 3.0.0
info:
  title: API Reservas Peluqueria
  version: 1.0.0
paths:
  /health:
    get:
      responses:
        '200':
          description: OK
          content:
            application/json:
              schema: { type: object, properties: { status: { type: string } } }
  /api/disponibilidad:
    get:
      parameters:
        - name: fecha
          in: query
          required: true
          schema: { type: string, format: date }
      responses:
        '200':
          description: Disponibilidad
          content:
            application/json:
              schema:
                $ref: '#/components/schemas/Disponibilidad'
        '422':
          description: Fecha inválida/pasada/domingo
  /api/reservas:
    post:
      requestBody:
        required: true
        content:
          application/json:
            schema: { $ref: '#/components/schemas/ReservaIn' }
      responses:
        '201':
          description: Reserva confirmada
          content:
            application/json:
              schema: { $ref: '#/components/schemas/ReservaCreada' }
        '409':
          description: Franja ocupada
          content:
            application/json:
              schema: { $ref: '#/components/schemas/Conflicto' }
        '422':
          description: Datos invalidos
components:
  schemas:
    ReservaIn:
      type: object
      required: [nombre, fecha, hora]
      properties:
        nombre: { type: string, minLength: 2, maxLength: 80 }
        fecha: { type: string, pattern: '^\\d{4}-\\d{2}-\\d{2}$' }
        hora: { type: string, pattern: '^\\d{2}:\\d{2}$' }
        servicio: { type: string, maxLength: 80, default: '' }
    ReservaOut:
      type: object
      properties: { id: { type: integer }, nombre: { type: string }, fecha: { type: string }, hora: { type: string }, servicio: { type: string }, creada_en: { type: string } }
    ReservaCreada:
      type: object
      properties: { mensaje: { type: string }, reserva: { $ref: '#/components/schemas/ReservaOut' } }
    Disponibilidad:
      type: object
      properties:
        fecha: { type: string, format: date }
        abierta: { type: boolean }
        horarios: { type: array, items: { type: object, properties: { hora: { type: string }, disponible: { type: boolean } } } }
    Alternativa:
      type: object
      required: [fecha, hora]
      properties: { fecha: { type: string, format: date }, hora: { type: string } }
    Conflicto:
      type: object
      required: [detail, alternativas]
      properties:
        detail: { type: string }
        alternativas: { type: array, maxItems: 3, items: { $ref: '#/components/schemas/Alternativa' } }
```

---

## 9. Modelo de datos (ERD)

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

`UNIQUE(fecha,hora)` es la clave natural (segunda clave lógica). Sin tablas de cliente, servicio ni peluquero. `db.init()` crea `data/` (o el directorio de `RESERVAS_DB`) y la tabla: arranque idempotente; ruta resuelta respecto a `db.py`.

---

## 10. Observabilidad y patrones de resiliencia (repetido para completitud)

| Señal / patrón | Implementación (stdlib, sin infra) | Motivo |
|---|---|---|
| Logging | `logging` a stdout: método, ruta, status, duración ms; sin datos personales | Diagnóstico local |
| Health check | `GET /health` → `{status: ok}` | Sondeo de arranque |
| Métricas | Contadores en memoria: `peticiones`, `201`, `409`, `422`, `500`, `db_locked` | Tasa de conflicto real |
| Circuit breaker | **No aplica** (sin dependencias remotas). Equivalente: *fail-fast* si `db.init()` falla, sin servir tráfico | Evitar 500 tardíos |
| Retry | **No aplica** en cliente/servidor. Alternativa acotada: `timeout` de conexión SQLite y 1 reintento ante `database is locked`, luego 503 | Lock transitorio |
| Bulkhead | **No aplica** (1 worker, 1 usuario). Equivalente: conexión SQLite por petición y cerrada al final; transacciones cortas | Aislar el lock |
| Timeout | `busy_timeout` ~5 s en la conexión | No bloquear la petición |
| Idempotencia | `POST /api/reservas` idempotente por `UNIQUE(fecha,hora)` | Reintentos seguros |

---

## 11. Topología de despliegue (repetido para completitud)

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
- **Variable de entorno opcional:** `RESERVAS_DB` para ruta alternativa de la BD.

---

## 12. Decisiones de diseño (ADRs implícitos)

| ADR | Decisión | Consecuencias |
|---|---|---|
| ADR-01 | Fecha + hora como clave natural (no UUID) | Sencillo, legible, evita IDs ocultos; `UNIQUE` en BD |
| ADR-02 | Inserción atómica (`ON CONFLICT DO NOTHING` + `rowcount`) | Evita condición de carrera sin locks aplicación |
| ADR-03 | Validación en servidor = autoridad; frontend solo UX | Seguridad y consistencia |
| ADR-03b | SQL siempre parametrizado (`?`) | Prevención SQLi total |
| ADR-04 | Render seguro (`textContent`/`createElement`) | XSS imposible por diseño |
| ADR-05 | Sin dependencias externas (Docker, Redis, colas, ORM, nube) | Cero ops, portable, auditable |
| ADR-06 | `UNIQUE(fecha,hora)` + `ON CONFLICT DO NOTHING` + `rowcount` | Atomicidad real sin locks aplicación |
| ADR-07 | `RESERVAS_DB` como única configuración externa | Simplicidad, portabilidad |
| ADR-08 | Gates deterministas en orquestador (archivos, tests, veredicto) | Calidad comprobable, reintentos acotados |

---

## 13. Referencias

- FastAPI (docs y testing): https://fastapi.tiangolo.com/ · https://fastapi.tiangolo.com/tutorial/testing/
- `sqlite3` (Python 3.12): https://docs.python.org/3/library/sqlite3.html
- SQLite UPSERT: https://www.sqlite.org/lang_upsert.html · UNIQUE: https://www.sqlite.org/lang_createtable.html · WAL/concurrencia: https://www.sqlite.org/wal.html
- PEP 249 (paramstyle `qmark`): https://peps.python.org/pep-0249/#paramstyle
- OWASP SQLi / XSS: https://cheatsheetseries.owasp.org/cheatsheets/SQL_Injection_Prevention_Cheat_Sheet.html · https://cheatsheetseries.owasp.org/
