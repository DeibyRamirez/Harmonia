"""FastAPI app para el sistema de reservas de peluquería.

Endpoints:
- GET  /                -> Sirve static/index.html
- GET  /health          -> {"status": "ok"}
- GET  /api/disponibilidad?fecha=YYYY-MM-DD
- POST /api/reservas    -> Crea reserva (201) o conflicto con alternativas (409)

Arranque local: `python -m uvicorn app:app --host 127.0.0.1 --port 8010`
"""
import logging
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import FileResponse, HTMLResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field, field_validator

from db import (
    init_db,
    disponibilidad_fecha,
    crear_reserva,
    listar_reservas,
)

# Logging simple a stdout
logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
log = logging.getLogger("reservas")


@asynccontextmanager
async def lifespan(app: FastAPI):
    init_db()
    log.info("BD inicializada")
    yield
    log.info("Apagado")


app = FastAPI(title="Reservas Peluquería", lifespan=lifespan)

# Estáticos
STATIC_DIR = Path(__file__).resolve().parent / "static"
app.mount("/static", StaticFiles(directory=STATIC_DIR), name="static")


# ---------- Modelos de request/response ----------
class ReservaIn(BaseModel):
    nombre: str = Field(..., min_length=2, max_length=80)
    fecha: str = Field(..., pattern=r"^\d{4}-\d{2}-\d{2}$")
    hora: str = Field(..., pattern=r"^\d{2}:\d{2}$")
    servicio: str = Field(default="", max_length=80)

    @field_validator("nombre")
    @classmethod
    def nombre_no_vacio(cls, v: str) -> str:
        if not v.strip():
            raise ValueError("El nombre no puede estar vacío")
        return v.strip()

    @field_validator("servicio")
    @classmethod
    def servicio_trim(cls, v: str) -> str:
        return v.strip()


class ReservaOut(BaseModel):
    id: int
    nombre: str
    fecha: str
    hora: str
    servicio: str
    creada_en: str


class ReservaCreadaOut(BaseModel):
    mensaje: str
    reserva: ReservaOut


class DisponibilidadOut(BaseModel):
    fecha: str
    abierta: bool
    horarios: list[dict]


class Alternativa(BaseModel):
    fecha: str
    hora: str


class ConflictoOut(BaseModel):
    detail: str
    alternativas: list[Alternativa]


# ---------- Endpoints ----------
@app.get("/", response_class=HTMLResponse)
async def root():
    return FileResponse(STATIC_DIR / "index.html")


@app.get("/health")
async def health():
    return {"status": "ok"}


@app.get("/api/disponibilidad", response_model=DisponibilidadOut)
async def api_disponibilidad(fecha: str):
    """Devuelve disponibilidad de franjas para una fecha."""
    try:
        data = disponibilidad_fecha(fecha)
        return data
    except ValueError as e:
        raise HTTPException(status_code=422, detail=str(e))


@app.post("/api/reservas", response_model=ReservaCreadaOut, status_code=201)
async def api_crear_reserva(payload: ReservaIn, request: Request):
    """Crea una reserva. 201 si éxito, 409 si franja ocupada, 422 si datos inválidos."""
    try:
        ok, reserva, alternativas = crear_reserva(
            nombre=payload.nombre,
            fecha=payload.fecha,
            hora=payload.hora,
            servicio=payload.servicio or None,
        )
    except ValueError as e:
        raise HTTPException(status_code=422, detail=str(e))

    if ok:
        log.info("Reserva creada: %s %s %s", reserva["fecha"], reserva["hora"], reserva["nombre"])
        return ReservaCreadaOut(mensaje="Reserva confirmada", reserva=reserva)

    # Conflicto 409 con alternativas
    alt_models = [Alternativa(**a) for a in (alternativas or [])]
    raise HTTPException(
        status_code=409,
        detail={
            "detail": "Esa franja ya está reservada. Elija otro día u hora.",
            "alternativas": [a.model_dump() for a in alt_models],
        },
    )


@app.get("/api/reservas", response_model=list[ReservaOut])
async def api_listar_reservas():
    """Lista todas las reservas (para debugging/admin)."""
    return listar_reservas()


if __name__ == "__main__":
    import uvicorn
    uvicorn.run("app:app", host="127.0.0.1", port=8010, reload=False)
