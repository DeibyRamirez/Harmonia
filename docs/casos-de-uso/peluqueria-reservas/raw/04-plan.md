# 04 — Plan de implementación: reservas peluquería

**Fuentes:** `00-brief.md` (cerrado), `02-arquitectura.md`, `03-propuesta.md`. **Alcance:** el del brief; Docker, K8s, Redis, colas, ORM, auth, pagos, notificaciones y nube **no aplica**; sin dependencias nuevas. **Supuestos:** 1 desarrollador al 100 %, QA y Reviewer por hito; D1–D10; SP 1/2/3/5/8; orden `db.py`→`app.py`→`static/`→`tests/`.

## 1. WBS (Épicas → Historias → Tareas)

```text
E1 Persistencia · db.py [8 SP]
└─S1 Integridad de franja por SQL (C2)
  ├─T-01 db.init() idempotente: carpeta+tabla, RESERVAS_DB respecto a app.py,
  │      UNIQUE(fecha,hora), conexión por petición, busy_timeout ~5 s   [3 SP]
  └─T-02 ON CONFLICT(fecha,hora) DO NOTHING + rowcount (1/0); disponibilidad
         (fecha) 9 franjas 09:00→17:00; alternativas ≤3, ≤14 días, sin
         domingos ni pasadas; todo el SQL aquí, 100 % con ?              [5 SP]
E2 API · app.py [12 SP]
├─S2 Validación autoritativa (C1,C5)
│ ├─T-03 validador puro: nombre 2–80 con strip, fecha ISO no pasada, no
│ │      domingo, hora 09..17:00, servicio ≤80; 422 con un único detail [3 SP]
│ └─T-04 GET /health, GET /, GET /api/disponibilidad {fecha,abierto,
│        horarios[×9]}                                                   [2 SP]
├─S3 Reserva y conflicto (C3,C4)
│ └─T-05 POST /api/reservas: 201 {mensaje,reserva}; 409 plano raíz {detail,
│        alternativas[]}; ningún error de negocio en 500                 [5 SP]
└─S4 Arranque local (C8)
  └─T-06 Uvicorn 127.0.0.1:8010, 1 worker, db.init() fail-fast, logging sin
         datos personales, contadores, 1 reintento ante lock → 503        [2 SP]
E3 Frontend · static/ [7 SP]
└─S5 UX y render seguro (C1,C6)
  ├─T-07 index.html + styles.css: 4 campos, panel y alternativas        [2 SP]
  └─T-08 app.js: fetch, validación espejo, textContent/createElement
         (jamás innerHTML), estados 201/409/422                          [5 SP]
E4 Pruebas y cierre [7 SP]
├─S6 Suite C1–C7 · tests/test_reservas.py
│ └─T-09 pytest con RESERVAS_DB temporal por test: C1–C6 + C7 concurrencia
│        (N hilos → exactamente una 201, resto 409, COUNT(*)=1)         [5 SP]
└─S7 Cierre
  └─T-10 README, QA de la matriz C1–C7, arranque real en 8010           [2 SP]
```

**Total 34 SP** (4 épicas, 7 historias, 10 tareas). Trazabilidad: C1→T-03/07/08 · C2→T-01/02/09 · C3→T-02/05/08/09 · C4→T-05/08/09 · C5→T-03/09 · C6→T-02/08/09 · C7→T-09 · C8→T-06/10.

## 2. Cronograma con hitos

```mermaid
gantt
    dateFormat YYYY-MM-DD
    axisFormat %d-%b
    title Reservas peluqueria - D1 a D10
    section E1 db.py
    T-01 init y UNIQUE             :t1, 2025-01-06, 2d
    T-02 UPSERT + disp + alt       :t2, after t1, 2d
    section E2 app.py
    T-03 validador                 :t3, after t2, 1d
    T-04 health, /