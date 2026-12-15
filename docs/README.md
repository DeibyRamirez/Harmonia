# Sistema de Reservas para Peluquería

> Documentación oficial del proyecto · Versión 1.0.0 · 2026-12-14

## 1. Visión general

Aplicación web **local y monousuario** para reservar citas de una hora en una peluquería. El cliente entra desde el navegador, elige día y franja, y el servidor es la **autoridad de validación**: nunca pueden existir dos reservas para la misma franja `(fecha, hora)`.

- **Ámbito:** una peluquería, un peluquero, una cita por franja.
- **Red:** solo `127.0.0.1:8010` (loopback). Nada sale a Internet.
- **Fuera de alcance:** autenticación, pagos, cancelaciones, notificaciones, APIs externas, Docker, ORM.

## 2. Stack

| Capa | Tecnología | Versión / nota |
|---|---|---|
| Lenguaje | Python | 3.12 |
| API | FastAPI | 0.111 |
| Servidor | Uvicorn | 0.30, 1 worker, 1 proceso |
| Persistencia | SQLite (`sqlite3` stdlib) | archivo `data/reservas.db` |
| Frontend | HTML + CSS + JS vanilla | `static/`, sin framework |
| Tests | pytest + httpx (`TestClient`) | Cobertura C1–C8 |
| Config | Variable `RESERVAS_DB` | ruta opcional de la BD |

Sin dependencias nuevas: `fastapi`, `uvicorn`, `pytest`, `httpx` ya están instalados.

## 3. Cómo ejecutar

```bash
# 1) Desde la raíz del proyecto
python -m venv .venv && .venv\Scripts\activate   # Windows
# source .venv/bin/activate                        # Linux/macOS
pip install -r requirements.txt

# 2) Arrancar el servidor local
uvicorn app:app --host 127.0.0.1 --port 8010
```

Abrir `http://127.0.0.1:8010/` en el navegador. La base de datos y la carpeta `data/` se crean automáticamente al iniciar (`db.init()` es idempotente).

```bash
# Tests
pytest -q

# Health check
curl http://127.0.0.1:8010/health
```

**Configuración opcional:**

```powershell
$env:RESERVAS_DB = "D:\datos\reservas.db"; uvicorn app:app --port 8010
```

Si `RESERVAS_DB` es relativa, se resuelve respecto a `app.py`.

## 4. Estructura del repositorio

```text
peluqueria-reservas/
├── app.py                 # Rutas, validación autoritativa, 201/409/422, arranque
├── db.py                  # init, SQL parametrizado, UPSERT atómico, alternativas
├── static/
│   ├── index.html         # Formulario de reserva
│   ├── app.js             # fetch + render seguro (textContent/createElement)
│   └── styles.css
├── tests/
│   └── test_reservas.py   # C1–C8, incluida prueba de concurrencia
├── data/reservas.db       # Generado al iniciar
├── requirements.txt
└── docs/                  # Esta documentación
```

## 5. Reglas de negocio (resumen)

| Código | Regla |
|---|---|
| C1 | Formulario con nombre, fecha, hora y servicio; validación en cliente y servidor |
| C2 | `UNIQUE(fecha, hora)` + inserción atómica: nunca dos reservas iguales |
| C3 | Franja ocupada → HTTP **409** con mensaje en español y hasta **3 alternativas** libres |
| C4 | Franja libre → HTTP **201** y fila persistida |
| C5 | Datos inválidos → HTTP **422** (fecha inválida/pasada, domingo, hora fuera de rango o formato incorrecto) |
| C6 | SQL parametrizado (`?`) y render sin `innerHTML` |
| C7 | `pytest` en verde, con prueba de concurrencia (una 201, resto 409) y de disponibilidad |
| C8 | `uvicorn` en `127.0.0.1:8010`, sin servicios externos |

Reglas operativas del dominio:

- **Horario:** 9 franjas de una hora, de **09:00 a 17:00**, de **lunes a sábado** (domingo cerrado).
- **Nombre:** 2–80 caracteres tras `strip`.
- **Servicio:** opcional, hasta 80 caracteres (cadena vacía si no se indica).
- **Fecha:** ISO `YYYY-MM-DD`; no se admiten fechas pasadas.
- **Hora:** `HH:MM` tomada de la lista cerrada `09:00 … 17:00`.
- **Alternativas:** misma hora en días abiertos siguientes (hasta 14 días) primero, luego otras horas libres; máximo 3, orden ascendente; `[]` si no hay.

Detalle completo en [REGLAS_NEGOCIO.md](REGLAS_NEGOCIO.md).

## 6. Endpoints

| Método | Ruta | Descripción |
|---|---|---|
| GET | `/` | Frontend estático |
| GET | `/health` | `{status: "ok"}` |
| GET | `/api/disponibilidad?fecha=YYYY-MM-DD` | 9 franjas con `disponible: bool`; 422 si fecha inválida/pasada/domingo |
| POST | `/api/reservas` | 201 con reserva · 409 con `alternativas` · 422 datos inválidos |

Contratos OpenAPI y diagramas en [ARQUITECTURA.md](ARQUITECTURA.md).

## 7. Documentación

| Documento | Contenido |
|---|---|
| [README.md](README.md) | Este documento |
| [ARQUITECTURA.md](ARQUITECTURA.md) | C4 simplificado, modelo de datos, endpoints, ADRs |
| [REGLAS_NEGOCIO.md](REGLAS_NEGOCIO.md) | Reglas C1–C8 y criterios de aceptación |
| [DESARROLLO.md](DESARROLLO.md) | Entorno, tests, convenciones, checklist |
| [CHANGELOG.md](CHANGELOG.md) | Historial de versiones |

## 8. Seguridad (mínimos obligatorios)

- **SQL:** solo placeholders `?`; prohibida la interpolación de texto en sentencias.
- **XSS:** render del nombre/servicio con `textContent` o `createElement`; prohibido `innerHTML` con datos del usuario.
- **Concurrencia:** la unicidad la garantiza SQLite (`UNIQUE` + `ON CONFLICT DO NOTHING`), no el `SELECT` previo.
- **Errores:** mensajes en español, comprensibles y sin trazas internas hacia el cliente.

## 9. Licencia / uso

Uso interno de la peluquería. Sin distribución pública ni servicios de terceros.
