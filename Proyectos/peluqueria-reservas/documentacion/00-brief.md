# Brief Cerrado — Sistema Web de Reservas para Peluquería

> Documento de orquestación. Es la única fuente de requisitos para todos los agentes.
> Si una plantilla o contrato base pide algo fuera de este brief, se declara «no aplica»
> en una línea y se continúa. No se amplía el alcance.

## 1. Objetivo

Aplicación web local, monousuario, para que un cliente reserve una cita en una
peluquería. El cliente completa un formulario con nombre, fecha, hora y servicio
opcional. El backend valida los datos y consulta una base SQLite: si la franja
está libre, guarda la reserva y confirma; si está ocupada, rechaza la solicitud,
explica que debe elegir otro día u hora y sugiere hasta 3 alternativas libres.

## 2. Reglas de Negocio (Obligatorias)

- **R1. Una cita por franja:** Como máximo una reserva por combinación `fecha` + `hora`.
- **R2. Horario:** Lunes a sábado, franjas de una hora entre **09:00 y 17:00**
  (última cita 17:00, cierre 18:00). Domingo cerrado.
- **R3. Fechas:** Formato ISO `YYYY-MM-DD`; no se aceptan fechas pasadas.
- **R4. Campos:** `nombre` obligatorio (2–80 caracteres, sin espacios sobrantes),
  `fecha` obligatoria, `hora` obligatoria en formato 24h `HH:MM` dentro de las
  franjas válidas, `servicio` opcional (texto de hasta 80 caracteres; si falta,
  cadena vacía).
- **R5. Conflicto:** Si la franja está ocupada, responder **409** con un mensaje
  claro en español que indique que no hay disponibilidad y que debe elegir otro
  día u hora, más **hasta 3 alternativas** disponibles (preferentemente la misma
  hora en días abiertos siguientes, dentro de los próximos 14 días).
- **R6. Éxito:** Si la franja está libre, responder **201** con la reserva creada
  y confirmación visible.

## 3. Stack y Restricciones Técnicas (Obligatorias)

- Python 3.12, **FastAPI 0.111**, Uvicorn 0.30, **SQLite con `sqlite3` estándar**,
  HTML/CSS/JS sin framework servido por FastAPI, **pytest** + **httpx/TestClient**.
- **Prohibido:** React, Node/npm, Docker, Kubernetes, Redis, ORM/SQLAlchemy,
  colas, autenticación, pagos, cancelaciones, notificaciones, APIs externas y
  cualquier servicio en la nube. No se instala ninguna dependencia nueva.
- Todo SQL debe ser **parametrizado** (`?`); prohibido interpolar valores del
  usuario en cadenas SQL.
- El frontend debe insertar texto del usuario con `textContent`/`createElement`,
  **nunca** con `innerHTML`.
- La app se ejecuta solo en `127.0.0.1`, puerto local **8010** (no usar 8000,
  ocupado por Harmonia). Sin Docker, Redis, colas, autenticación, pagos,
  cancelaciones, notificaciones, APIs externas ni servicios en la nube.
- No se instala ninguna dependencia nueva.

## 4. Estructura y Contratos

Carpeta del proyecto: `Proyectos/peluqueria-reservas/`

```text
proyectos/peluqueria-reservas/
├── codigo/
│   ├── app.py              # FastAPI: rutas, validación, arranque
│   ├── db.py               # SQLite: init, consultas parametrizadas, UPSERT atómico, alternativas
│   ├── requirements.txt
│   ├── README.md
│   └── static/
│       ├── index.html      # Formulario + panel resultado + listado
│       ├── styles.css      # Tema neón oscuro
│       └── app.js          # fetch, validación UX, render seguro
├── tests/
│   └── test_reservas.py
├── requirements.txt
├── README.md
└── documentacion/
    ├── README.md
    ├── ARQUITECTURA.md
    ├── REGLAS_NEGOCIO.md
    ├── DESARROLLO.md
    └── CHANGELOG.md
```

### Endpoints Mínimos

| Método | Ruta | Éxito | Errores |
|---|---|---|---|
| GET | `/` | 200 HTML | — |
| GET | `/health` | 200 `{"status":"ok"}` | — |
| GET | `/api/disponibilidad?fecha=YYYY-MM-DD` | 200 `{fecha,abierta,horarios[]}` | 422 fecha inválida/pasada/domingo |
| POST | `/api/reservas` | 201 `{mensaje,reserva}` | 409 ocupada + `alternativas[]`; 422 inválido |

### Modelo de Datos
Tabla `reservaciones`:
- `id INTEGER PK AUTOINCREMENT`
- `nombre TEXT NOT NULL`
- `fecha TEXT NOT NULL` (ISO `YYYY-MM-DD`)
- `hora TEXT NOT NULL` (`HH:MM` 24h)
- `servicio TEXT NOT NULL DEFAULT ''`
- `creada_en TEXT NOT NULL` (ISO-8601)
- **`UNIQUE(fecha, hora)`** — clave natural

### Reglas de Negocio (Resumen)
| ID | Regla |
|----|-------|
| R1 | Una cita por franja (`UNIQUE(fecha,hora)` + `INSERT ... ON CONFLICT DO NOTHING`). |
| R2 | Lunes–sábado, franjas 1h: 09:00–17:00; domingo cerrado. |
| R3 | Fecha ISO `YYYY-MM-DD`, no pasadas. |
| R4 | `nombre` 2–80 chars; `fecha`/`hora` obligatorias; `servicio` opcional ≤80 chars. |
| R5 | Franja ocupada → 409 + mensaje en español + hasta 3 alternativas (misma hora, días siguientes ≤14 días, sin domingos). |
| R6 | Éxito → 201 con reserva creada y confirmación. |

## 5. Criterios de Aceptación (C1–C8)

| Criterio | Descripción |
|----------|-------------|
| **C1** | Formulario solicita nombre, fecha, hora, servicio opcional; valida en cliente y servidor rechaza inválidos con mensaje comprensible. |
| **C2** | `UNIQUE(fecha,hora)` + inserción atómica → nunca dos reservas en la misma franja. |
| **C3** | Franja ocupada → 409, sin fila duplicada, mensaje en español + hasta 3 alternativas. |
| **C4** | Franja libre → 201, fila persistida en SQLite, confirmación visible. |
| **C5** | 422 para fecha pasada/inválida, domingo, hora fuera de 09–17 o formato inválido. |
| **C6** | SQL parametrizado (sin inyección) + render seguro (`textContent`). |
| **C7** | `pytest` verde; prueba de concurrencia (10 hilos → 1 sola 201, resto 409, 1 fila BD). |
| **C8** | `uvicorn` en `127.0.0.1:8010`, sin servicios externos ni dependencias nuevas. |

## 6. Entregables por Rol (Fase Base)

| Rol | Archivo | Contenido Esperado |
|-----|---------|-------------------|
| Investigador | `documentacion/01-requisitos.md` | Problema, usuarios, requisitos, riesgos, supuestos, C1–C8. |
| Arquitecto | `documentacion/02-arquitectura.md` | C4-lite, stack, modelo de datos, contrato API, flujos, 3–5 ADRs. |
| Redactor | `documentacion/03-propuesta.md` | Especificación consolidada (máx. 700 palabras). |
| Planificador | `documentacion/04-plan.md` | WBS ≤10 tareas, responsable (agente), DoD. |
| QA | `documentacion/05-testing.md` | Matriz C1–C8, comandos, prueba de concurrencia. |
| Revisor | `documentacion/06-revision.md` | Revisión vs C1–C8, ≤5 hallazgos, veredicto. |

**Reglas de Comunicación:**
- No repetir el brief ni el documento anterior; aportar solo tu especialidad.
- No inventar URLs, librerías ni componentes fuera del stack.
- No proponer infraestructura enterprise (Docker, K8s, Redis, colas, microservicios).
- No escribir código de la app en esta fase; solo tu documento en `documentacion/`.
- No comentar sobre mecanismos de delegación ni pedir hablar con otros agentes.
- Cierra con lista breve de decisiones/riesgos abiertos.

---

## 7. Stack Permitido (Cerrado)

| Capa | Tecnología |
|------|------------|
| API | FastAPI 0.111 + Uvicorn 0.30 |
| BD | SQLite con `sqlite3` estándar |
| Frontend | HTML/CSS/JS vanilla (servido por FastAPI) |
| Tests | pytest + httpx/TestClient |
| Prohibido | React, Node/npm, Docker, K8s, Redis, ORM, auth, pagos, cancelaciones, notificaciones, APIs externas, servicios en la nube |

## 8. Decisiones de Diseño (Previas)

- **Fecha + hora** como clave natural (no UUID): sencillo, legible, evita IDs ocultos.
- **Inserción atómica** (`INSERT ... ON CONFLICT DO NOTHING` + `rowcount`) evita carrera sin locks app.
- **Validación en servidor = autoridad**; frontend solo UX.
- **SQL parametrizado (`?`)** siempre; nada de `f-string` en SQL.
- **Render seguro** (`textContent`/`createElement`); cero `innerHTML` con datos de usuario.
- **Sin deps externas**: Docker, Redis, colas, ORM, auth, pagos, nube.
- **Variable `RESERVAS_DB`** única config externa; resto por defecto.

---

> **Nota:** Este brief es **cerrado**. Cualquier ampliación requiere acuerdo explícito y actualización de este documento.