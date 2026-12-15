# 08 — Revisión Final: Sistema de Reservas Peluquería

**Veredicto: APROBADO**

---

## Resultado de pytest
`cd proyectos/peluqueria-reservas && python -m pytest -q` → **29/29 PASSED** (2.62s)

---

## Cumplimiento C1–C8

| Criterio | Estado | Evidencia |
|---|---|---|
| **C1** Formulario + validación dual | ✅ | HTML servido en `/`, validación 422 en servidor, UX en cliente |
| **C2** Unicidad + atomicidad | ✅ | `UNIQUE(fecha,hora)` + `INSERT ON CONFLICT DO NOTHING` + `rowcount`; prueba concurrencia 10 hilos → 1 fila |
| **C3** Conflicto 409 + alternativas | ✅ | 409 con `detail` en español + 1–3 alternativas (misma hora, días siguientes, ≤14d, sin domingos) |
| **C4** Éxito 201 + persistencia | ✅ | 201 `{"mensaje","reserva"}`, fila en SQLite con `creada_en` ISO |
| **C5** Rechazos 422 exhaustivos | ✅ | 8 pruebas: fecha pasada/inválida, domingo, hora fuera de rango/formato, nombre vacío/largo, servicio largo |
| **C6** Seguridad (SQLi + XSS) | ✅ | SQL siempre con `?`; texto usuario literal en respuesta; frontend usa `textContent`/`createElement` |
| **C7** Tests + concurrencia | ✅ | Suite 29 pruebas + test concurrencia real (threading + TestClient) |
| **C8** Despliegue local sin deps | ✅ | `uvicorn app:app --host 127.0.0.1 --port 8010`; `requirements.txt` solo 5 paquetes ya instalados |

---

## Hallazgos (0 críticos, 0 altos, 0 medios, 0 bajos)

> **Sin hallazgos.** La implementación es correcta, concisa y fiel al brief. No se detectan desviaciones de alcance, dependencias prohibidas, ni deuda técnica significativa.

---

## Riesgos residuales

| Riesgo | Probabilidad | Impacto | Mitigación |
|---|---|---|---|
| `database is locked` bajo carga extrema | Baja | Medio | `busy_timeout=5s` + transacciones cortas; aceptable para monousuario |
| Reloj del servidor desfasado | Muy baja | Bajo | Validación usa `date.today()` local; no crítico |
| Puerto 8010 ocupado | Baja | Bajo | Cambiar puerto en comando de arranque |

---

## Conclusión

El sistema **cumple completamente** el brief cerrado. Arquitectura simple (FastAPI + SQLite), validación autoritativa en servidor, integridad garantizada por BD, seguridad básica cubierta, pruebas exhaustivas incluyendo concurrencia real. Listo para uso local.