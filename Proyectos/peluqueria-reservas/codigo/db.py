"""Módulo de persistencia SQLite para reservas de peluquería.

Toda la SQL usa placeholders parametrizados (?). La integridad de franja
se garantiza con UNIQUE(fecha, hora) + INSERT ON CONFLICT DO NOTHING.
"""
import os
import sqlite3
from contextlib import contextmanager
from datetime import date, datetime
from pathlib import Path
from typing import Optional, List, Tuple, Dict, Any


# Franjas válidas: lunes a sábado, 09:00 a 17:00
FRANJAS_HORAS = [f"{h:02d}:00" for h in range(9, 18)]  # 09:00 .. 17:00
DIAS_ABIERTOS = {0, 1, 2, 3, 4, 5}  # lunes(0) a sábado(5)


def _resolve_db_path() -> Path:
    """Resuelve la ruta de la BD desde RESERVAS_DB o por defecto."""
    env = os.getenv("RESERVAS_DB")
    if env:
        return Path(env).expanduser().resolve()
    # Por defecto: data/reservas.db dentro de la carpeta del proyecto (donde está db.py)
    base = Path(__file__).resolve().parent
    return (base / "data" / "reservas.db").resolve()


DB_PATH = _resolve_db_path()


@contextmanager
def _conn():
    """Conexión corta con busy_timeout para evitar locks prolongados."""
    DB_PATH.parent.mkdir(parents=True, exist_ok=True)
    con = sqlite3.connect(DB_PATH, timeout=5.0)
    con.execute("PRAGMA busy_timeout = 5000")
    con.execute("PRAGMA foreign_keys = ON")
    try:
        yield con
    finally:
        con.close()


def init_db() -> None:
    """Crea la tabla si no existe (idempotente)."""
    with _conn() as con:
        con.executescript(
            """
            CREATE TABLE IF NOT EXISTS reservaciones (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                nombre TEXT NOT NULL,
                fecha TEXT NOT NULL,
                hora TEXT NOT NULL,
                servicio TEXT NOT NULL DEFAULT '',
                creada_en TEXT NOT NULL
            )
        """
        )
        con.execute("""
            CREATE UNIQUE INDEX IF NOT EXISTS ux_reservaciones_fecha_hora
            ON reservaciones(fecha, hora)
        """)
        con.commit()


def _validar_fecha(fecha_str: str) -> date:
    """Valida formato ISO YYYY-MM-DD y que no sea pasada."""
    try:
        d = date.fromisoformat(fecha_str)
    except ValueError:
        raise ValueError("Formato de fecha inválido. Use YYYY-MM-DD.")
    if d < date.today():
        raise ValueError("No se permiten fechas pasadas.")
    if d.weekday() not in DIAS_ABIERTOS:
        raise ValueError("La peluquería cierra los domingos. Elija lunes a sábado.")
    return d


def _validar_hora(hora_str: str) -> str:
    """Valida que la hora esté en la lista de franjas permitidas."""
    if hora_str not in FRANJAS_HORAS:
        raise ValueError(
            f"Hora inválida. Franjas permitidas: {', '.join(FRANJAS_HORAS)}"
        )
    return hora_str


def _validar_nombre(nombre: str) -> str:
    n = nombre.strip()
    if not (2 <= len(n) <= 80):
        raise ValueError("El nombre debe tener entre 2 y 80 caracteres.")
    return n


def _validar_servicio(servicio: Optional[str]) -> str:
    if servicio is None:
        return ""
    s = servicio.strip()
    if len(s) > 80:
        raise ValueError("El servicio no puede exceder 80 caracteres.")
    return s


def franja_ocupada(fecha: str, hora: str) -> bool:
    """Consulta rápida: ¿hay reserva para esta fecha y hora?"""
    with _conn() as con:
        cur = con.execute(
            "SELECT 1 FROM reservaciones WHERE fecha = ? AND hora = ? LIMIT 1",
            (fecha, hora),
        )
        return cur.fetchone() is not None


def crear_reserva(
    nombre: str, fecha: str, hora: str, servicio: Optional[str] = None
) -> Tuple[bool, Optional[Dict[str, Any]], Optional[List[Dict[str, str]]]]:
    """
    Intenta insertar la reserva.

    Returns:
        (exito, reserva_dict, alternativas)
        - exito=True  -> reserva creada, reserva_dict con datos, alternativas=None
        - exito=False -> conflicto, reserva_dict=None, alternativas=lista (0-3)
    """
    nombre = _validar_nombre(nombre)
    fecha = _validar_fecha(fecha).isoformat()
    hora = _validar_hora(hora)
    servicio = _validar_servicio(servicio)
    creada_en = datetime.now().isoformat(timespec="seconds")

    with _conn() as con:
        cur = con.execute(
            """
            INSERT INTO reservaciones (nombre, fecha, hora, servicio, creada_en)
            VALUES (?, ?, ?, ?, ?)
            ON CONFLICT(fecha, hora) DO NOTHING
            """,
            (nombre, fecha, hora, servicio, creada_en),
        )
        con.commit()
        if cur.rowcount == 1:
            return (
                True,
                {
                    "id": cur.lastrowid,
                    "nombre": nombre,
                    "fecha": fecha,
                    "hora": hora,
                    "servicio": servicio,
                    "creada_en": creada_en,
                },
                None,
            )

    # Conflicto: franja ocupada -> calcular alternativas
    alternativas = _buscar_alternativas(fecha, hora)
    return False, None, alternativas


def _buscar_alternativas(fecha_conflicto: str, hora: str, max_alt: int = 3) -> List[Dict[str, str]]:
    """Busca hasta max_alt franjas libres en los próximos 14 días (misma hora preferente)."""
    from datetime import timedelta

    base = date.fromisoformat(fecha_conflicto)
    alternativas = []
    for i in range(1, 15):  # próximos 14 días
        d = base + timedelta(days=i)
        if d.weekday() not in DIAS_ABIERTOS:
            continue
        fecha_str = d.isoformat()
        if not franja_ocupada(fecha_str, hora):
            alternativas.append({"fecha": fecha_str, "hora": hora})
            if len(alternativas) >= max_alt:
                break
    return alternativas


def disponibilidad_fecha(fecha_str: str) -> Dict[str, Any]:
    """Devuelve estado de todas las franjas para una fecha."""
    try:
        d = date.fromisoformat(fecha_str)
    except ValueError:
        raise ValueError("Formato de fecha inválido. Use YYYY-MM-DD.")

    abierta = d.weekday() in DIAS_ABIERTOS
    horarios = []
    if abierta:
        with _conn() as con:
            placeholders = ",".join("?" for _ in FRANJAS_HORAS)
            cur = con.execute(
                f"SELECT hora FROM reservaciones WHERE fecha = ? AND hora IN ({placeholders})",
                (fecha_str, *FRANJAS_HORAS),
            )
            ocupadas = {row[0] for row in cur.fetchall()}
        for h in FRANJAS_HORAS:
            horarios.append({"hora": h, "disponible": h not in ocupadas})
    return {"fecha": fecha_str, "abierta": abierta, "horarios": horarios}


def listar_reservas() -> List[Dict[str, Any]]:
    """Lista todas las reservas (para debugging/admin)."""
    with _conn() as con:
        cur = con.execute(
            "SELECT id, nombre, fecha, hora, servicio, creada_en FROM reservaciones ORDER BY fecha, hora"
        )
        return [
            {"id": r[0], "nombre": r[1], "fecha": r[2], "hora": r[3], "servicio": r[4], "creada_en": r[5]}
            for r in cur.fetchall()
        ]


if __name__ == "__main__":
    # Auto-test rápido
    init_db()
    print("DB:", DB_PATH)
    ok, reserva, alts = crear_reserva("Test User", date.today().isoformat(), "10:00", "Corte")
    print("Crear:", ok, reserva, alts)
    print("Disponibilidad:", disponibilidad_fecha(date.today().isoformat()))
    print("Listar:", listar_reservas())
