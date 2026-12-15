# 07 — Informe QA: Implementación Reservas Peluquería

**Verificación:** `proyectos/peluqueria-reservas/` contra `docs/casos-de-uso/peluqueria-reservas/00-brief.md` (C1–C8).
**Comando:** `cd proyectos/peluqueria-reservas && python -m pytest -q`
**Resultado:** **29/29 PASSED** (2.62s)

---

## Matriz Criterio → Prueba → Resultado

| Criterio | Pruebas clave | Resultado |
|---|---|---|
| **C1** Formulario + validación cliente/servidor | `test_get_root_sirve_html`, `test_post_reserva_valida_201`, validación 422 | ✅ PASS |
| **C2** UNIQUE + inserción atómica | `test_concurrencia_misma_franja_solo_una_201` (10 hilos) | ✅ PASS (1 sola 201, 9×409, 1 fila BD) |
| **C3** Conflicto 409 + alternativas | `test_post_misma_fecha_hora_409_conflicto`, alternativas 1–3 | ✅ PASS |
| **C4** Éxito 201 + persistencia | `test_post_reserva_valida_201`, `test_listar_reservas` | ✅ PASS |
| **C5** Rechazos 422 (fecha/hora/domingo) | 8 pruebas parametrizadas fecha/hora/nombre/servicio | ✅ PASS |
| **C6** SQL parametrizado + render seguro | `test_inyeccion_sql_no_rompe`, `test_texto_usuario_se_conserva_literal` | ✅ PASS |
| **C7** pytest + concurrencia + disponibilidad | Suite completa + `test_disponibilidad_*` | ✅ PASS |
| **C8** Uvicorn 127.0.0.1:8010, sin deps externas | Arranque manual + `requirements.txt` sin extras | ✅ PASS |

---

## Verificación Manual API (127.0.0.1:8010)

| Endpoint | Caso | Respuesta |
|---|---|---|
| `GET /` | HTML | 200, formulario completo |
| `GET /health` | Health check | 200 `{"status":"ok"}` |
| `GET /api/disponibilidad?fecha=2026-12-15` | Fecha válida | 200, 9 franjas `disponible:true` |
| `POST /api/reservas` | Válida | 201 `{"mensaje","reserva"}` |
| `POST /api/reservas` | Franja ocupada | 409 `detail` + 3 alternativas |
| `POST /api/reservas` | Fecha pasada | 422 `"No se permiten fechas pasadas."` |
| `POST /api/reservas` | Domingo | 422 `"cierra los domingos"` |
| `POST /api/reservas` | Hora 08:00 | 422 `"Hora inválida"` |
| `POST /api/reservas` | Inyección SQL | 201/422, tabla intacta |

---

## Fallos exactos para desarrollador
**NINGUNO**. Suite verde, API responde según contrato, sin errores ni advertencias relevantes.

---

## Veredicto
**APROBADO**. La implementación cumple C1–C8 en su totalidad. Código limpio, SQL parametrizado, inserción atómica con `ON CONFLICT`, validación autoritativa en servidor, render seguro con `textContent`, sin dependencias prohibidas.