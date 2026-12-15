# Brief cerrado — Sistema web de reservas para peluquería

> Documento de orquestación. Es la única fuente de requisitos para todos los agentes.
> Si una plantilla o contrato base pide algo fuera de este brief, se declara «no aplica»
> en una línea y se continúa. No se amplía el alcance.

## 1. Objetivo

Aplicación web local, monousuario, para que un cliente reserve una cita en una
peluquería. El cliente completa un formulario con nombre, fecha, hora y servicio
opcional. El backend valida los datos y consulta una base SQLite: si la franja
está libre, guarda la reserva y confirma; si está ocupada, rechaza la solicitud,
explica que debe elegir otro día u hora y sugiere hasta 3 alternativas libres.

## 2. Reglas de negocio (obligatorias)

- **R1. Una cita por franja:** como máximo una reserva por combinación `fecha` + `hora`.
- **R2. Horario:** lunes a sábado, franjas de una hora entre **09:00 y 17:00**
  (última cita 17:00, cierre 18:00). Domingo cerrado. Lista: 09, 10, 11, 12,
  13, 14, 15, 16 y 17 h.
- **R3. Fechas:** formato ISO `YYYY-MM-DD`; no se aceptan fechas pasadas.
- **R4. Campos:** `nombre` obligatorio (2–80 caracteres, sin espacios sobrantes),
  `fecha` obligatoria, `hora` obligatoria en formato 24 h `HH:MM` dentro de las
  franjas válidas, `servicio` opcional (texto de hasta 80 caracteres; si falta,
  cadena vacía).
- **R5. Conflicto:** si la franja está ocupada, responder 409 con un mensaje claro
  en español que indique que no hay disponibilidad y que debe elegir otro día u
  hora, más hasta 3 alternativas disponibles (preferentemente la misma hora en
  días abiertos siguientes, dentro de los próximos 14 días).
- **R6. Éxito:** si la franja está libre, responder 201 con la reserva creada.

## 3. Stack y restricciones técnicas (obligatorias)

- Python 3.12, **FastAPI 0.111**, Uvicorn 0.30, **SQLite con `sqlite3` estándar**,
  HTML/CSS/JS sin framework servido por FastAPI, **pytest + httpx/TestClient**.
- Prohibido: React, Node/npm, Docker, Kubernetes, Redis, ORM/SQLAlchemy, colas,
  autenticación, pagos, cancelaciones, notificaciones, APIs externas y cualquier
  servicio en la nube. No se instala ninguna dependencia nueva.
- Todo SQL debe ser **parametrizado** (`?`); prohibido interpolar valores del
  usuario en cadenas SQL.
- La restricción `UNIQUE(fecha, hora)` y la inserción deben ser atómicas para que
  dos solicitudes concurrentes a la misma franja dejen exactamente una reserva
  (por ejemplo `INSERT ... ON CONFLICT(fecha, hora) DO NOTHING` y revisar
  `rowcount`, o capturar `sqlite3.IntegrityError`).
- El backend es la autoridad de validación; el frontend valida también para UX.
- El frontend debe insertar texto del usuario con `textContent`/`createElement`,
  nunca con `innerHTML`.
- La app se ejecuta solo en `127.0.0.1`, puerto local **8010** durante la
  validación (no usar el 8000, ocupado por Harmonia).

## 4. Estructura y contratos

Carpeta de la app: `proyectos/peluqueria-reservas/`.

```text
proyectos/peluqueria-reservas/
├── app.py              # FastAPI: rutas, validación y arranque local
├── db.py               # SQLite: init, consultas parametrizadas, inserción atómica, alternativas
├── static/index.html   # Formulario, panel de resultado y lista de alternativas
├── static/styles.css   # Estilos sencillos y legibles
├── static/app.js       # fetch a la API, validación UX y render seguro
├── tests/test_reservas.py
├── requirements.txt    # fastapi, uvicorn, pytest, httpx (ya instalados)
└── README.md           # Cómo ejecutar, probar y decisión de diseño fecha+hora
```

- Base de datos: variable de entorno `RESERVAS_DB`; por defecto
  `data/reservas.db` dentro de la carpeta de la app (resuelta respecto a `app.py`).
  Debe crearse la carpeta y la tabla al iniciar.
- Tabla `reservaciones`: `id INTEGER PRIMARY KEY AUTOINCREMENT`, `nombre TEXT NOT NULL`,
  `fecha TEXT NOT NULL`, `hora TEXT NOT NULL`, `servicio TEXT NOT NULL DEFAULT ''`,
  `creada_en TEXT NOT NULL`, `UNIQUE(fecha, hora)`.

Endpoints mínimos:

| Método | Ruta | Éxito | Errores |
|---|---|---|---|
| GET | `/` | 200 HTML del formulario | — |
| GET | `/health` | 200 `{"status":"ok"}` | — |
| GET | `/api/disponibilidad?fecha=YYYY-MM-DD` | 200 `{"fecha","abierto":true,"horarios":[{"hora","disponible"}]}` | 422 fecha inválida/pasada/domingo |
| POST | `/api/reservas` | 201 `{"mensaje":"Reserva confirmada","reserva":{...}}` | 409 ocupada con `detail` y `alternativas`; 422 datos inválidos |

- La comprobación previa de disponibilidad es `SELECT 1 FROM reservaciones WHERE
  fecha = ? AND hora = ? LIMIT 1`; la escritura usa la restricción única para
  resolver carreras.
- `GET /api/disponibilidad` devuelve las 9 franjas en orden con `disponible` true/false.

## 5. Criterios de aceptación (C1–C8)

- **C1.** El formulario solicita nombre, fecha, hora y servicio opcional; valida en
  cliente y el servidor rechaza datos inválidos con mensaje comprensible.
- **C2.** Existe `UNIQUE(fecha, hora)` y una inserción atómica; nunca hay dos
  reservas en la misma franja.
- **C3.** Franja ocupada → 409, sin fila duplicada, mensaje que pide elegir otro
  día u hora y hasta 3 alternativas disponibles.
- **C4.** Franja libre → 201, fila persistida en SQLite y confirmación visible.
- **C5.** Se rechazan (422) fecha pasada, fecha inválida, domingo, hora fuera de
  horario o con formato inválido; lunes a sábado 09:00–17:00 son válidos.
- **C6.** SQL parametrizado (sin inyección) y render seguro de texto del usuario.
- **C7.** `pytest` pasa; incluye prueba de concurrencia (varias solicitudes
  simultáneas a la misma franja → exactamente una 201 y el resto 409) y prueba
  de disponibilidad.
- **C8.** La app corre en local con `uvicorn` en `127.0.0.1:8010`, sin servicios
  externos ni dependencias nuevas.

## 6. Entregables por rol en la fase base (docs)

Cada agente guarda su documento en `docs/casos-de-uso/peluqueria-reservas/raw/`
con `write_file`, en español, **máximo 600 palabras** (salvo indicación):

| Rol | Archivo | Contenido esperado |
|---|---|---|
| Investigador Técnico Senior | `01-investigacion.md` | Problema, usuarios, requisitos funcionales/no funcionales, riesgos, supuestos y C1–C8. |
| Software Architect | `02-arquitectura.md` | Vista C4-lite, stack, modelo de datos, contrato API, flujo de reserva y alternativas, estructura de archivos y 3–5 ADRs. |
| Arquitecto de Documentación Técnica | `03-propuesta.md` | Especificación consolidada para el desarrollador (máx. 700 palabras), sin repetir texto previo. |
| Technical Project Planner | `04-plan.md` | WBS de máximo 10 tareas, responsable (agente) y Definition of Done. |
| QA Engineer & Test Architect | `05-testing.md` | Matriz de pruebas concreta C1–C8, comandos y prueba de concurrencia; sin herramientas externas. |
| Senior Code Reviewer & Architect | `06-revision.md` | Revisión del diseño contra C1–C8, máximo 5 hallazgos priorizados y veredicto. No hay código aún. |

Reglas de comunicación para todos los agentes:

- No repitas el brief ni el documento anterior; aporta solo tu especialidad.
- No inventes URLs, librerías ni componentes fuera del stack.
- No propongas infraestructura enterprise (Docker, K8s, Redis, colas, microservicios).
- No escribas código de la app en esta fase; solo tu documento en `raw/`.
- No comentes sobre mecanismos de delegación ni pidas hablar con otros agentes.
- Cierra con una lista breve de decisiones o riesgos abiertos, si aplica.
