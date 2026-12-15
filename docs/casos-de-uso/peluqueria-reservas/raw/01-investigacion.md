# 01 — Investigación técnica: reservas para peluquería

## 1. Resumen ejecutivo
Sistema web local monousuario (Python 3.12 + FastAPI 0.111 + `sqlite3`, en 127.0.0.1:8010) para reservar citas de una hora, lunes a sábado 09:00–17:00. La integridad depende de `UNIQUE(fecha, hora)` más inserción atómica, que resuelven la carrera entre peticiones concurrentes. Fuera de alcance: auth, pagos, cancelaciones, notificaciones, APIs externas y dependencias nuevas.

## 2. Problema y usuarios
El cliente final necesita reservar sin ambigüedad de franjas; el backend es la autoridad de validación (el frontend valida solo para UX). Beneficiaria: la peluquería monousuario. Sin registro ni sesiones.

## 3. Componentes clave
| Componente | Descripción | Criticidad |
|---|---|---|
| `app.py` | Rutas `/`, `/health`, `/api/disponibilidad`, `/api/reservas`; validación y arranque | Alta |
| `db.py` | `init`, `SELECT 1 ... LIMIT 1`, inserción atómica, cálculo de alternativas | Crítica |
| `UNIQUE(fecha, hora)` | Última barrera contra duplicados | Crítica |
| `static/index.html`, `app.js`, `styles.css` | Formulario, fetch, render seguro con `textContent` | Alta |
| `tests/test_reservas.py` | Cobertura C1–C8, incluida concurrencia | Alta |
| `RESERVAS_DB` / `data/reservas.db` | Ruta configurable, creada al iniciar | Media |

## 4. Requisitos funcionales (C1–C8)
- C1 Formulario nombre/fecha/hora/servicio; validación en cliente y servidor.
- C2 `UNIQUE(fecha, hora)` + inserción atómica; nunca dos reservas iguales.
- C3 Ocupada → 409 con mensaje en español + hasta 3 alternativas libres (misma hora en días abiertos siguientes, 14 días).
- C4 Libre → 201 y fila persistida.
- C5 422 para fecha inválida/pasada, domingo, hora fuera de 09–17 o con formato incorrecto.
- C6 SQL parametrizado (`?`); render sin `innerHTML`.
- C7 `pytest` verde, con prueba de concurrencia (una 201, resto 409) y de disponibilidad.
- C8 `uvicorn` en `127.0.0.1:8010`, sin servicios externos.
- R2/R4: 9 franjas (09–17 h); nombre 2–80; servicio ≤80 o cadena vacía; fecha ISO.

## 5. Requisitos no funcionales
Local, sin red externa; el dato es el activo y manda la validación del servidor; errores en español y comprensibles; orden estable de franjas; coste de cómputo trivial; sin dependencias nuevas.

## 6. Riesgos técnicos
- **Crítico — doble reserva por condición de carrera (check-then-insert):** se mitiga con la restricción única + `INSERT ... ON CONFLICT DO NOTHING` y `rowcount`, o capturando `sqlite3.IntegrityError`; el `SELECT 1` previo es solo informativo.
- **Alto — inyección SQL** si se interpola texto: usar solo placeholders `?`.
- **Alto — XSS** al mostrar nombre/servicio: `textContent`/`createElement`.
- **Medio — `database is locked`** en escrituras concurrentes: transacción corta y `timeout` de conexión; SQLite serializa escrituras.
- **Medio — validación temporal inconsistente** (formatos, "hoy" ya pasada): parseo estricto ISO y hora desde lista cerrada.
- **Medio — alternativas vacías o mal filtradas** (domingos, pasadas, >14 días): reutilizar el mismo validador de franja.
- **Bajo — puerto 8000 ocupado:** usar 8010.
- **Bajo — ruta `RESERVAS_DB` relativa:** resolverla respecto a `app.py`.

## 7. Supuestos
"Hoy" = fecha local del servidor; un peluquero y una cita por franja; las alternativas no bloquean la franja hasta confirmarse; no hay cancelaciones que liberen huecos.

## 8. Puntos críticos (resumen)
1. Atomicidad y unicidad resueltas en la misma sentencia.
2. SQL parametrizado y render sin HTML inyectable.
3. Validación autoritativa de fecha/hora en servidor y alternativas coherentes con R2/R5.

## 9. Referencias
- FastAPI (docs y testing): https://fastapi.tiangolo.com/ · https://fastapi.tiangolo.com/tutorial/testing/
- `sqlite3` (Python 3.12): https://docs.python.org/3/library/sqlite3.html
- SQLite UPSERT: https://www.sqlite.org/lang_upsert.html · UNIQUE: https://www.sqlite.org/lang_createtable.html · WAL/concurrencia: https://www.sqlite.org/wal.html
- PEP 249 (paramstyle `qmark`): https://peps.python.org/pep-0249/#paramstyle
- OWASP SQLi / XSS: https://cheatsheetseries.owasp.org/cheatsheets/SQL_Injection_Prevention_Cheat_Sheet.html · https://cheatsheetseries.owasp.org/