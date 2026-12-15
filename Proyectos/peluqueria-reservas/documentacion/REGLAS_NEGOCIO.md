# Reglas de Negocio y Criterios de Aceptación

**Entregable:** `documentacion/REGLAS_NEGOCIO.md`
**Fuente:** `documentacion/01-requisitos.md` (brief cerrado)
**Versión:** v1.0.0 — 2026-12-14

---

## Resumen de Reglas (R1–R6)

| ID | Regla | Descripción |
|----|-------|-------------|
| **R1** | **Una cita por franja** | Como máximo una reserva por combinación `fecha` + `hora`. Garantizado por `UNIQUE(fecha, hora)` + `INSERT ... ON CONFLICT DO NOTHING` + `rowcount`. |
| **R2** | **Horario** | Atención de lunes a sábado, franjas de 1 hora entre **09:00 y 17:00** (última cita 17:00, cierre 18:00). Lista: 09, 10, 11, 12, 13, 14, 15, 16, 17 h. Domingo cerrado. |
| **R3** | **Fechas** | Formato ISO `YYYY-MM-DD`; no se aceptan fechas pasadas. |
| **R4** | **Campos** | `nombre` obligatorio (2–80 caracteres, sin espacios sobrantes); `fecha` obligatoria; `hora` obligatoria en formato 24h `HH:MM` dentro de las franjas válidas; `servicio` opcional (texto de hasta 80 caracteres; si falta, cadena vacía). |
| **R5** | **Conflicto** | Si la franja está ocupada, responder **409** con un mensaje claro en español que indique que no hay disponibilidad y que debe elegir otro día u hora, más **hasta 3 alternativas** disponibles (preferentemente la misma hora en días abiertos siguientes, dentro de los próximos 14 días). |
| **R6** | **Éxito** | Si la franja está libre, responder **201** con la reserva creada y confirmación visible. |

---

## Criterios de Aceptación (C1–C8)

| Criterio | Descripción | Verificación |
|----------|-------------|--------------|
| **C1** | El formulario solicita nombre, fecha, hora y servicio opcional; valida en cliente y el servidor rechaza datos inválidos con mensaje comprensible. | `test_get_root_sirve_html`, `test_post_reserva_valida_201`, tests de validación 422 |
| **C2** | Existe `UNIQUE(fecha, hora)` y una inserción atómica; nunca hay dos reservas en la misma franja. | `test_post_misma_fecha_hora_409_conflicto`, `test_concurrencia_misma_franja_solo_una_201` (10 hilos) |
| **C3** | Franja ocupada → 409, sin fila duplicada, mensaje en español que pide elegir otro día u hora y **1–3 alternativas** disponibles. | `test_post_misma_fecha_hora_409_conflicto` |
| **C4** | Franja libre → 201, fila persistida en SQLite y confirmación visible. | `test_post_reserva_valida_201` |
| **C5** | Se rechazan (422) fecha pasada, fecha inválida, domingo, hora fuera de 09–17 o con formato inválido; lunes a sábado 09:00–17:00 son válidos. | 8 tests parametrizados de validación 422 |
| **C6** | SQL parametrizado (sin inyección) y render seguro de texto de usuario (`textContent`/`createElement`, nunca `innerHTML`). | `test_inyeccion_sql_no_rompe`, `test_texto_usuario_se_conserva_literal` |
| **C7** | `pytest` verde; incluye prueba de concurrencia (varias peticiones simultáneas a la misma franja → exactamente una 201, resto 409, una sola fila en BD) y prueba de disponibilidad. | `test_concurrencia_misma_franja_solo_una_201`, tests de disponibilidad |
| **C8** | La app corre en local con `uvicorn` en `127.0.0.1:8010`, sin servicios externos ni dependencias nuevas. | Arranque manual + `pytest -q` |

---

## Matriz de Trazabilidad (Regla ↔ Criterio ↔ Test)

| Regla | Criterio(s) | Test(s) |
|-------|-------------|---------|
| R1 | C2 | `test_post_misma_fecha_hora_409_conflicto`, `test_concurrencia_misma_franja_solo_una_201` |
| R2 | C5 | `test_domingo_cerrado_422`, `test_hora_fuera_de_rango_422` |
| R3 | C5 | `test_fecha_invalida_o_pasada_422` |
| R4 | C1, C5 | `test_post_reserva_valida_201`, `test_nombre_invalido_422`, `test_servicio_demasiado_largo_422` |
| R5 | C3 | `test_post_misma_fecha_hora_409_conflicto` (verifica alternativas 1–3) |
| R6 | C4, C6 | `test_post_reserva_valida_201`, `test_texto_usuario_se_conserva_literal` |
| — | C7 | `test_concurrencia_misma_franja_solo_una_201`, tests de disponibilidad |
| — | C8 | Arranque manual + `pytest -q` |

---

## Detalle de Validaciones (Backend)

| Campo | Validación | Código HTTP | Mensaje (ejemplo) |
|-------|------------|-------------|-------------------|
| `nombre` | 2–80 chars, no solo espacios | 422 | "El nombre debe tener entre 2 y 80 caracteres." |
| `fecha` | ISO `YYYY-MM-DD`, no pasada, no domingo | 422 | "No se permiten fechas pasadas." / "La peluquería cierra los domingos." |
| `hora` | `HH:MM` en lista `09:00`–`17:00` | 422 | "Hora inválida. Franjas permitidas: 09:00, 10:00, …, 17:00" |
| `servicio` | ≤ 80 chars (opcional) | 422 | "El servicio no puede exceder 80 caracteres." |
| `franja ocupada` | `UNIQUE(fecha,hora)` + `ON CONFLICT` | 409 | "Esa franja ya está reservada. Elija otro día u hora." + alternativas |

---

## Alternativas (Regla R5)

- **Máximo 3** alternativas.
- Mismas **hora** en días **abiertos** (lunes–sábado) **siguientes**, dentro de **14 días**.
- Filtradas: no domingos, no fechas pasadas, no franjas ya ocupadas.
- Devueltas en el JSON del 409 bajo `alternativas[]` con `{fecha, hora}`.

---

## Matriz de Cobertura de Tests (C1–C8)

| Criterio | Tests que lo cubren | Estado |
|----------|---------------------|--------|
| C1 | `test_get_root_sirve_html`, `test_post_reserva_valida_201`, 8×validación 422 | ✅ |
| C2 | `test_post_misma_fecha_hora_409_conflicto`, `test_concurrencia_misma_franja_solo_una_201` | ✅ |
| C3 | `test_post_misma_fecha_hora_409_conflicto` (verifica `alternativas[]`) | ✅ |
| C4 | `test_post_reserva_valida_201`, `test_listar_reservas` | ✅ |
| C5 | 8 tests parametrizados (fecha pasada/inválida, domingo, hora fuera de rango/formato, nombre vacío/largo, servicio largo) | ✅ |
| C6 | `test_inyeccion_sql_no_rompe`, `test_texto_usuario_se_conserva_literal` | ✅ |
| C7 | `test_concurrencia_misma_franja_solo_una_201` (10 hilos), tests de disponibilidad | ✅ |
| C8 | Arranque manual `uvicorn app:app --host 127.0.0.1 --port 8010` + `pytest -q` | ✅ |

---

## Decisiones de Diseño Relacionadas

| Decisión | Justificación |
|----------|---------------|
| `UNIQUE(fecha,hora)` + `ON CONFLICT DO NOTHING` + `rowcount` | Atomicidad real sin locks de aplicación; evita carrera check-then-insert. |
| `INSERT ... ON CONFLICT DO NOTHING` + `rowcount` | La BD es la autoridad final; el `SELECT` previo es solo UX. |
| Validación en servidor = autoridad | El frontend valida solo para UX; el backend es la autoridad. |
| SQL parametrizado (`?`) | Prevención total de inyección SQL. |
| `textContent` / `createElement` | Render seguro sin XSS; nunca `innerHTML` con datos de usuario. |
| Sin dependencias externas | Cero ops, portable, auditable; no Docker, Redis, colas, nube. |
| `RESERVAS_DB` como única config externa | Simplicidad, portabilidad, sin secretos. |

---

## Fuera de Alcance (Explícito)

- Autenticación/autorización, pagos, cancelaciones, notificaciones, reprogramación.
- Múltiples peluqueros/recursos, servicios con duración variable.
- APIs externas, notificaciones push/email/SMS, calendario externo.
- Despliegue en la nube, Docker, Kubernetes, balanceo, replicación.
- Autenticación de usuarios, roles, permisos.
- Cancelaciones que liberen huecos (no hay entidad «cancelación» en el modelo).
- Internacionalización (solo español).
