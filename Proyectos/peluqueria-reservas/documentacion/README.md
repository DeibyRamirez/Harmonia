# Sistema de Reservas para Peluquería

Aplicación web **local y monousuario** para gestionar citas de una peluquería.

## Stack

- **Python 3.12**
- **FastAPI 0.111** + **Uvicorn 0.30**
- **SQLite** con `sqlite3` estándar (sin ORM)
- **HTML/CSS/JS** sin framework (servidos por FastAPI)
- **pytest** + **httpx** para pruebas

## Reglas de negocio

| Regla | Descripción |
|-------|-------------|
| **Una cita por franja** | `UNIQUE(fecha, hora)` en la tabla + inserción atómica |
| **Horario** | Lunes a sábado, franjas de 1h: 09:00, 10:00, …, 17:00 |
| **Domingo** | Cerrado (422 si se intenta) |
| **Fecha** | ISO `YYYY-MM-DD`, no se aceptan fechas pasadas |
| **Nombre** | 2–80 caracteres, obligatorio |
| **Servicio** | Opcional, máx. 80 caracteres |
| **Conflicto** | 409 + mensaje en español + hasta 3 alternativas (misma hora en días siguientes, ≤14 días) |

## Estructura

```
proyectos/peluqueria-reservas/
├── codigo/
│   ├── app.py              # FastAPI: rutas, validación, arranque
│   ├── db.py               # SQLite: init, consultas parametrizadas, UPSERT atómico, alternativas
│   ├── requirements.txt
│   ├── README.md           # (este archivo)
│   └── static/
│       ├── index.html      # Formulario + panel resultado + listado reservas
│       ├── styles.css      # Tema oscuro neón (morado/rosa/cian), glassmorphism
│       └── app.js          # fetch a la API, validación UX, render seguro (textContent)
├── documentacion/
│   ├── README.md           # (este archivo)
│   ├── ARQUITECTURA.md
│   ├── REGLAS_NEGOCIO.md
│   ├── DESARROLLO.md
│   └── CHANGELOG.md
├── herramientas/
└── referencias/
```

## Endpoints

| Método | Ruta | Éxito | Errores |
|--------|------|-------|---------|
| GET | `/` | 200 HTML | — |
| GET | `/health` | 200 `{"status":"ok"}` | — |
| GET | `/api/disponibilidad?fecha=YYYY-MM-DD` | 200 `{fecha, abierta, horarios[]}` | 422 fecha inválida/pasada/domingo |
| POST | `/api/reservas` | 201 `{mensaje, reserva}` | 409 ocupada + `alternativas[]`; 422 inválido |

## Cómo ejecutar

```bash
cd codigo
python -m uvicorn app:app --host 127.0.0.1 --port 8010
```

Abre http://127.0.0.1:8010 en el navegador.

### Variable de entorno opcional

```bash
set RESERVAS_DB=C:\ruta\personalizada\reservas.db   # Windows PowerShell
# o
export RESERVAS_DB=/ruta/personalizada/reservas.db  # Linux/macOS
```

Si no se define, se crea `data/reservas.db` dentro de la carpeta del proyecto.

## Cómo probar

```bash
cd codigo
python -m pytest -q
```

Incluye:
- Validación de campos y códigos HTTP
- Inserción atómica y unicidad (`UNIQUE` + `ON CONFLICT`)
- Conflicto 409 con alternativas coherentes
- Rechazos 422 (fecha pasada, domingo, hora fuera de rango, etc.)
- Seguridad: inyección SQL y XSS (render con `textContent`)
- **Concurrencia**: 10 peticiones simultáneas a la misma franja → exactamente una 201, resto 409, una sola fila en BD

## Decisiones de diseño

- **Fecha + hora** como clave natural: sencillo, legible y evita IDs ocultos.
- **Inserción atómica** (`INSERT ... ON CONFLICT DO NOTHING` + `rowcount`) evita condiciones de carrera sin locks aplicación.
- **Validación en servidor** es la autoridad; el frontend valida solo para UX.
- **Render seguro**: el frontend usa `textContent`/`createElement`, nunca `innerHTML` con datos de usuario.
- **Sin dependencias externas**: todo corre en local, sin Docker, Redis, colas ni nube.

## Licencia

MIT