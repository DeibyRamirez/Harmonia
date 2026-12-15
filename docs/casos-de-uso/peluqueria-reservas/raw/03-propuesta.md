# 03 — Propuesta técnica consolidada: reservas peluquería

**Ruta:** `docs/casos-de-uso/peluqueria-reservas/raw/03-propuesta.md` · **Fuentes:** `00-brief.md`, `01-investigacion.md`, `02-arquitectura.md`.
**Uso:** especificación de implementación para el desarrollador; no repite lo ya escrito.

## 1. Resumen Ejecutivo
Monolito local monousuario: un proceso Uvicorn en `127.0.0.1:8010`, un archivo SQLite, cuatro rutas, dos módulos (`app.py`, `db.py`) y tres estáticos. La única garantía de unicidad es SQL: `UNIQUE(fecha,hora)` más `INSERT ... ON CONFLICT(fecha,hora) DO NOTHING` con `rowcount`. Todo lo demás —front, validación UX, alternativas— es prescindible para la integridad y por tanto degradable sin romper C2.

## 2. Arquitectura
```mermaid
C4Container
  person Cliente as "Cliente (navegador local)"
  container_boundary SYS "127.0.0.1:8010" {
    container Front "static/ [HTML/CSS/JS]"
    container API "app.py [FastAPI 0.111]"
    container_db DB "db.py -> data/reservas.db [SQLite]"
  }
  Rel(Cliente, Front, "GET /", "HTTP")
  Rel(Front, API, "fetch JSON", "HTTP")
  Rel(API, DB, "SQL con ?", "sqlite3")
```
Dependencia unidireccional `app.py -> db.py`; `db.py` no conoce FastAPI ni HTTP. Docker, K8s, Redis, colas y microservicios: **no aplica**.

## 3. Stack Tecnológico
| Pieza | Elección | Justificación |
|---|---|---|
| Lenguaje | Python 3.12 | Fijado por el brief; `datetime`/`sqlite3` en stdlib |
| Web | FastAPI 0.111 + Uvicorn 0.30 | Rutas y validación; `TestClient` para C7 |
| Persistencia | `sqlite3` estándar, placeholders `?` | Sin ORM; UPSERT y `UNIQUE` resuelven C2 |
| Front | HTML/CSS/JS sin framework | Servido por `StaticFiles`; render con `textContent` |
| Pruebas | pytest + httpx/TestClient | Ya instalados; concurrencia con hilos |
| Config | `RESERVAS_DB` | Única variable; resuelta respecto a `app.py` |

Sin dependencias nuevas (C8).

## 4. Diseño de APIs
```yaml
GET  /health -> 200 {"status":"ok"}
GET  /api/disponibilidad?fecha=YYYY-MM-DD -> 200 {fecha, abierto:true,
     horarios:[{hora,disponible} x9]} | 422
POST /api/reservas {nombre, fecha, hora, servicio?} ->
     201 {mensaje:"Reserva confirmada", reserva:{id,nombre,fecha,hora,servicio,creada_en}}
   | 409 {detail, alternativas:[{fecha,hora} <=3]} | 422
```
Reglas de contrato: el 409 va plano en la raíz (no anidado); el 422 lleva un único `detail` legible en español, sin `loc`/`msg` en inglés (**cierra el punto abierto 2 de `02`**); `alternativas` es `[]` si no hay; `horarios` siempre en orden 09:00→17:00. Ningún error de negocio puede convertirse en 500.

## 5. Modelo de Datos
```mermaid
erDiagram
  RESERVACIONES {
    INTEGER id PK
    TEXT nombre
    TEXT fecha
    TEXT hora
    TEXT servicio
    TEXT creada_en
  }
```
`UNIQUE(fecha,hora)` como clave natural; `fecha`/`hora` TEXT normalizados. Sin tablas de cliente, servicio ni peluquero.

## 6. Plan de Despliegue
`uvicorn app:app --host 127.0.0.1 --port 8010`, 1 worker. Docker/Kubernetes: **no aplica** (prohibidos y sin propósito en local monousuario). Arranque: `db.init()` idempotente (crea carpeta y tabla) y, si falla, *fail-fast* sin servir tráfico. Conexión SQLite por petición, cerrada al final, `busy_timeout` ~5 s; ante `database is locked`, un reintento y luego 503.

## 7. Testing Strategy
`pytest` sobre `TestClient` con `RESERVAS_DB` apuntando a un temporal por test. Matriz mínima: **C1** validación en cliente y servidor; **C2** `UNIQUE` presente en el esquema; **C3** 409 con ≤3 alternativas válidas (no domingo, no pasada, ≤14 días); **C4** 201 y fila contada en SQLite; **C5** tabla paramétrica de 422 (fecha pasada, formato inválido, domingo, hora 08:00/17:30/18:00, nombre de 1 y de 81 caracteres); **C6** intento de inyección en `nombre`/`servicio` sin efecto; **C7** concurrencia: N hilos sobre la misma franja → exactamente una 201, resto 409, `COUNT(*)=1`; **C8** arranque real en 8010.

## 8. Consideraciones de Seguridad
Solo loopback `127.0.0.1`, sin exposición de red; sin autenticación porque no hay usuarios ni datos sensibles. SQL 100 % parametrizado; prohibida la interpolación. Salida al DOM con `textContent`/`createElement`, jamás `innerHTML`. Sin secretos; los logs no registran `nombre` ni `servicio`. La validación autoritativa es la del servidor.

## 9. Próximos Pasos
1. Desarrollador: `db.py` → `app.py` → `static/` → `tests/`, en ese orden.
2. QA: matriz C1–C7 y concurrencia; confirmar el reintento ante `database is locked` (**punto abierto 1 de `02`**).
3. Reviewer: verificar SQL parametrizado y render seguro antes de cerrar C6.

**Riesgos abiertos:** comportamiento exacto de `busy_timeout` bajo concurrencia real; las alternativas pueden ocuparse antes de confirmar (nuevo 409, aceptado por ADR-06).
