"""Pruebas automatizadas del sistema de reservas (C1–C8 del brief)."""
import os
import json
import tempfile
import threading
import time
from pathlib import Path
from datetime import date, timedelta

import pytest
from fastapi.testclient import TestClient

# Asegurar que el módulo db use una BD temporal para cada test
os.environ["RESERVAS_DB"] = ""

# Importar después de configurar la variable de entorno
import sys
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app import app
import db as db_module


@pytest.fixture(autouse=True)
def aislar_bd(monkeypatch, tmp_path):
    """Cada test usa su propia BD SQLite temporal."""
    db_file = tmp_path / "test_reservas.db"
    monkeypatch.setenv("RESERVAS_DB", str(db_file))
    # Forzar recarga del módulo db para que use la nueva BD
    import importlib
    importlib.reload(db_module)
    db_module.init_db()
    yield
    # Limpieza automática por tmp_path


client = TestClient(app)


# ---------- Helpers ----------
FRANJAS = [f"{h:02d}:00" for h in range(9, 18)]  # 09:00 .. 17:00
HOY = date.today().isoformat()
MANANA = (date.today() + timedelta(days=1)).isoformat()


def reserva_valida(fecha=date.today().isoformat(), hora="10:00", **extra):
    base = {"nombre": "Juan Pérez", "fecha": fecha, "hora": hora, "servicio": "Corte"}
    base.update(extra)
    return base


# ---------- Tests C1: Formulario y validación ----------
def test_get_root_sirve_html():
    resp = client.get("/")
    assert resp.status_code == 200
    assert "text/html" in resp.headers.get("content-type", "")
    assert "Reserva tu cita" in resp.text


def test_get_health():
    resp = client.get("/health")
    assert resp.status_code == 200
    assert resp.json() == {"status": "ok"}


def test_post_reserva_valida_201():
    payload = reserva_valida()
    resp = client.post("/api/reservas", json=payload)
    assert resp.status_code == 201, resp.text
    data = resp.json()
    assert "mensaje" in data
    assert "reserva" in data
    r = data["reserva"]
    assert r["nombre"] == "Juan Pérez"
    assert r["fecha"] == date.today().isoformat()
    assert r["hora"] == "10:00"
    assert r["servicio"] == "Corte"
    assert "id" in r and isinstance(r["id"], int)
    assert "creada_en" in r


def test_post_misma_fecha_hora_409_conflicto():
    payload = reserva_valida()
    r1 = client.post("/api/reservas", json=payload)
    assert r1.status_code == 201
    r2 = client.post("/api/reservas", json=payload)
    assert r2.status_code == 409, r2.text
    data = r2.json()
    assert "detail" in data
    assert "alternativas" in data
    assert isinstance(data["alternativas"], list)
    assert 1 <= len(data["alternativas"]) <= 3
    for alt in data["alternativas"]:
        assert "fecha" in alt and "hora" in alt
        assert not db_module.franja_ocupada(alt["fecha"], alt["hora"])


def test_post_misma_fecha_otra_hora_201():
    r1 = client.post("/api/reservas", json=reserva_valida(hora="10:00"))
    assert r1.status_code == 201
    r2 = client.post("/api/reservas", json=reserva_valida(hora="11:00"))
    assert r2.status_code == 201
    assert r2.json()["reserva"]["hora"] == "11:00"


def test_post_misma_hora_otro_dia_abierto_201():
    r1 = client.post("/api/reservas", json=reserva_valida(fecha=date.today().isoformat(), hora="10:00"))
    assert r1.status_code == 201
    d = date.today() + timedelta(days=1)
    while d.weekday() == 6:  # domingo
        d += timedelta(days=1)
    fecha_sig = d.isoformat()
    r2 = client.post("/api/reservas", json=reserva_valida(fecha=fecha_sig, hora="10:00"))
    assert r2.status_code == 201
    assert r2.json()["reserva"]["fecha"] == fecha_sig


# ---------- Tests C5: Rechazos 422 ----------
@pytest.mark.parametrize("fecha,esperado", [
    (date.today() - timedelta(days=1), "pasada"),
    ("2025-02-30", "inválida"),
    ("no-una-fecha", "inválida"),
])
def test_fecha_invalida_o_pasada_422(fecha, esperado):
    payload = reserva_valida(fecha=str(fecha))
    resp = client.post("/api/reservas", json=payload)
    assert resp.status_code == 422, f"Fecha {fecha}: {resp.text}"


def test_domingo_cerrado_422():
    d = date.today()
    while d.weekday() != 6:
        d += timedelta(days=1)
    domingo = d.isoformat()
    payload = reserva_valida(fecha=domingo)
    resp = client.post("/api/reservas", json=payload)
    assert resp.status_code == 422, resp.text
    assert "domingo" in resp.json().get("detail", "").lower()


@pytest.mark.parametrize("hora", ["08:00", "18:00", "17:30", "09:30", "25:00"])
def test_hora_fuera_de_rango_422(hora):
    payload = reserva_valida(hora=hora)
    resp = client.post("/api/reservas", json=payload)
    assert resp.status_code == 422, f"Hora {hora}: {resp.text}"


@pytest.mark.parametrize("nombre", ["", "A", "X" * 81])
def test_nombre_invalido_422(nombre):
    payload = reserva_valida(nombre=nombre)
    resp = client.post("/api/reservas", json=payload)
    assert resp.status_code == 422, f"Nombre '{nombre}': {resp.text}"


def test_servicio_demasiado_largo_422():
    payload = reserva_valida(servicio="X" * 81)
    resp = client.post("/api/reservas", json=payload)
    assert resp.status_code == 422, resp.text


# ---------- Tests GET /api/disponibilidad ----------
def test_disponibilidad_fecha_valida_200():
    resp = client.get(f"/api/disponibilidad?fecha={date.today().isoformat()}")
    assert resp.status_code == 200
    data = resp.json()
    assert data["fecha"] == date.today().isoformat()
    assert data["abierta"] is True
    assert isinstance(data["horarios"], list)
    assert len(data["horarios"]) == len(FRANJAS)
    assert all(h["disponible"] for h in data["horarios"])


def test_disponibilidad_marca_ocupadas():
    client.post("/api/reservas", json=reserva_valida(hora="10:00"))
    client.post("/api/reservas", json=reserva_valida(hora="12:00"))
    resp = client.get(f"/api/disponibilidad?fecha={date.today().isoformat()}")
    assert resp.status_code == 200
    data = resp.json()
    ocupadas = {h["hora"] for h in data["horarios"] if not h["disponible"]}
    assert "10:00" in ocupadas
    assert "12:00" in ocupadas
    assert len(ocupadas) == 2


@pytest.mark.parametrize("fecha", [date.today() - timedelta(days=1), "no-una-fecha"])
def test_disponibilidad_fecha_invalida_422(fecha):
    resp = client.get(f"/api/disponibilidad?fecha={fecha}")
    assert resp.status_code == 422


def test_disponibilidad_domingo_abierta_false():
    d = date.today()
    while d.weekday() != 6:
        d += timedelta(days=1)
    domingo = d.isoformat()
    resp = client.get(f"/api/disponibilidad?fecha={domingo}")
    assert resp.status_code == 200
    data = resp.json()
    assert data["abierta"] is False
    assert data["horarios"] == []


# ---------- Tests Seguridad ----------
def test_inyeccion_sql_no_rompe():
    payload = reserva_valida(nombre="Juan'; DROP TABLE reservaciones;--", fecha=date.today().isoformat(), hora="15:00")
    resp = client.post("/api/reservas", json=payload)
    assert resp.status_code in (201, 422)
    r2 = client.post("/api/reservas", json=reserva_valida(nombre="Test Seguro", fecha=date.today().isoformat(), hora="16:00"))
    assert r2.status_code == 201


def test_texto_usuario_se_conserva_literal():
    payload = reserva_valida(nombre='<script>alert(1)</script>', servicio='<img src=x onerror=alert(1)>')
    resp = client.post("/api/reservas", json=payload)
    assert resp.status_code == 201
    data = resp.json()
    assert data["reserva"]["nombre"] == '<script>alert(1)</script>'
    assert data["reserva"]["servicio"] == '<img src=x onerror=alert(1)>'


# ---------- Tests Concurrencia ----------
def test_concurrencia_misma_franja_solo_una_201():
    """10 hilos simultáneos a la misma franja -> exactamente una 201, resto 409, 1 fila en BD."""
    import threading

    payload = reserva_valida(fecha=date.today().isoformat(), hora="14:00")
    resultados = []
    errores = []

    def worker():
        try:
            with TestClient(app) as c:
                r = c.post("/api/reservas", json=payload)
                resultados.append(r.status_code)
        except Exception as e:
            errores.append(str(e))

    hilos = [threading.Thread(target=worker) for _ in range(10)]
    for h in hilos:
        h.start()
    for h in hilos:
        h.join(timeout=10)

    assert not errores, f"Errores en hilos: {errores}"
    codigos = sorted(resultados)
    assert codigos.count(201) == 1, f"Esperaba 1 código 201, got {codigos.count(201)}: {codigos}"
    assert codigos.count(409) == 9, f"Esperaba 9 códigos 409, got {codigos.count(409)}: {codigos}"

    with db_module._conn() as con:
        cur = con.execute(
            "SELECT COUNT(*) FROM reservaciones WHERE fecha = ? AND hora = ?",
            (date.today().isoformat(), "14:00")
        )
        count = cur.fetchone()[0]
    assert count == 1, f"BD tiene {count} filas para la franja, esperaba 1"


# ---------- Test Aislamiento: cada test usa BD temporal ----------
def test_aislamiento_bd_entre_tests():
    """Este test pasa si la fixture aislar_bd funciona (cada test BD limpia)."""
    assert client.get("/api/reservas").json() == []


# ---------- Test listar reservas ----------
def test_listar_reservas():
    client.post("/api/reservas", json=reserva_valida(hora="10:00"))
    client.post("/api/reservas", json=reserva_valida(fecha=date.today().isoformat(), hora="11:00"))
    resp = client.get("/api/reservas")
    assert resp.status_code == 200
    data = resp.json()
    assert len(data) == 2
    assert data[0]["hora"] == "10:00"
    assert data[1]["hora"] == "11:00"
