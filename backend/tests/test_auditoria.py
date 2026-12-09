"""
Tests del log de auditoría (camino feliz + seguridad básica).

Necesitan Postgres en DATABASE_URL; el esquema lo crea conftest.py con las migraciones reales.
"""
import uuid

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import text

from app.core.cliente_config import ClienteConfig
from app.core.database import SessionLocal
from app.core.security import hash_password
from app.main import create_app
from app.modules.auditoria.model import Auditoria
from app.modules.usuarios.model import Usuario
from tests.conftest import ADMIN

PASSWORD = "Clave-de-prueba-123"


@pytest.fixture()
def db():
    s = SessionLocal()
    yield s
    s.close()


def _crear_usuario(rol: str) -> Usuario:
    s = SessionLocal()
    u = Usuario(nombre=f"Test {rol}", email=f"{rol}-{uuid.uuid4().hex[:8]}@ejemplo-dgc.com.ar",
                password_hash=hash_password(PASSWORD), rol=rol)
    s.add(u)
    s.commit()
    s.refresh(u)
    s.expunge(u)
    s.close()
    return u


def _login(client: TestClient, email: str) -> dict:
    r = client.post("/api/v1/usuarios/login", json={"email": email, "password": PASSWORD})
    assert r.status_code == 200, r.text
    return {"Authorization": f"Bearer {r.json()['access_token']}"}


@pytest.fixture()
def client():
    return TestClient(create_app(ClienteConfig(modulos={"remitos": True, "cuentas_corrientes": True})))


@pytest.fixture()
def admin(client):
    """Usa el admin inicial que crea bootstrap (conftest), así no se suman admins."""
    r = client.post("/api/v1/usuarios/login", json=ADMIN)
    assert r.status_code == 200, r.text
    s = SessionLocal()
    u = s.query(Usuario).filter(Usuario.email == ADMIN["email"]).one()
    s.expunge(u)
    s.close()
    return u, {"Authorization": f"Bearer {r.json()['access_token']}"}


def _eventos(db, **filtros):
    db.expire_all()
    return db.query(Auditoria).filter_by(**filtros).order_by(Auditoria.fecha).all()


def test_login_ok_y_fallido_quedan_registrados(client, db):
    u = _crear_usuario("operador")
    _login(client, u.email)
    ok = _eventos(db, accion="usuario.login", entidad_id=str(u.id))
    assert len(ok) == 1 and ok[0].usuario_email == u.email

    r = client.post("/api/v1/usuarios/login", json={"email": u.email, "password": "incorrecta"})
    assert r.status_code == 401
    fallidos = _eventos(db, accion="usuario.login_fallido", entidad_id=str(u.id))
    assert len(fallidos) == 1
    assert fallidos[0].usuario_email == u.email
    assert "incorrecta" not in str(fallidos[0].cambios)


def test_alta_y_modificacion_de_cliente(client, admin, db):
    usuario, headers = admin
    r = client.post("/api/v1/clientes/", json={"razon_social": "Cliente Auditado SA"}, headers=headers)
    assert r.status_code == 201, r.text
    cliente_id = r.json()["id"]
    assert r.headers.get("x-request-id")

    alta = _eventos(db, entidad="clientes", entidad_id=cliente_id, accion="alta")
    assert len(alta) == 1
    assert alta[0].tipo == "abm"
    assert alta[0].usuario_id == usuario.id
    assert alta[0].cambios["razon_social"] == "Cliente Auditado SA"
    assert alta[0].request_id == r.headers["x-request-id"]
    assert alta[0].metodo == "POST" and alta[0].ruta == "/api/v1/clientes/"

    r = client.patch(f"/api/v1/clientes/{cliente_id}", json={"telefono": "351-555-0000"}, headers=headers)
    assert r.status_code == 200, r.text
    mod = _eventos(db, entidad="clientes", entidad_id=cliente_id, accion="modificacion")
    assert len(mod) == 1
    # Solo los campos que cambiaron, con antes y después
    assert mod[0].cambios == {"telefono": {"antes": None, "despues": "351-555-0000"}}


def test_alta_de_pedido_registra_proceso_y_abm_enlazados(client, admin, db):
    _, headers = admin
    cliente_id = client.post("/api/v1/clientes/", json={"razon_social": "Cliente Pedido"},
                             headers=headers).json()["id"]
    producto_id = client.post("/api/v1/productos/", json={"nombre": f"Prod {uuid.uuid4().hex[:6]}"},
                              headers=headers).json()["id"]

    r = client.post("/api/v1/pedidos/", headers=headers, json={
        "cliente_id": cliente_id,
        "items": [{"producto_id": producto_id, "cantidad": "2", "precio_unitario": "150.50"}],
    })
    assert r.status_code == 201, r.text
    pedido_id = r.json()["id"]

    proceso = _eventos(db, accion="pedido.alta", entidad_id=pedido_id)
    assert len(proceso) == 1
    assert proceso[0].tipo == "proceso"
    assert proceso[0].cambios["total"] == "301.00"

    mismo_request = _eventos(db, request_id=proceso[0].request_id)
    entidades = {(e.entidad, e.accion) for e in mismo_request}
    assert ("pedidos", "alta") in entidades
    assert ("pedido_items", "alta") in entidades


def test_operacion_fallida_no_deja_registros(client, admin, db):
    _, headers = admin
    cliente_id = client.post("/api/v1/clientes/", json={"razon_social": "Sin lista"},
                             headers=headers).json()["id"]
    producto_id = client.post("/api/v1/productos/", json={"nombre": f"Prod {uuid.uuid4().hex[:6]}"},
                              headers=headers).json()["id"]
    antes = db.execute(text("select count(*) from auditoria")).scalar()
    # Sin precio manual ni lista de precios: el endpoint rechaza con 422
    r = client.post("/api/v1/pedidos/", headers=headers, json={
        "cliente_id": cliente_id, "items": [{"producto_id": producto_id, "cantidad": "1"}],
    })
    assert r.status_code == 422
    assert db.execute(text("select count(*) from auditoria")).scalar() == antes


def test_password_nunca_se_guarda(client, admin, db):
    _, headers = admin
    email = f"nuevo-{uuid.uuid4().hex[:8]}@ejemplo-dgc.com.ar"
    r = client.post("/api/v1/usuarios/", headers=headers,
                    json={"nombre": "Nuevo", "email": email, "password": PASSWORD, "rol": "operador"})
    assert r.status_code == 201, r.text
    alta = _eventos(db, entidad="usuarios", entidad_id=r.json()["id"], accion="alta")
    assert alta[0].cambios["password_hash"] == "***"


def test_consulta_solo_admin(client, admin):
    _, headers = admin
    r = client.get("/api/v1/auditoria/", params={"entidad": "clientes"}, headers=headers)
    assert r.status_code == 200
    assert all(e["entidad"] == "clientes" for e in r.json())

    operador = _crear_usuario("operador")
    r = client.get("/api/v1/auditoria/", headers=_login(client, operador.email))
    assert r.status_code == 403


def test_emision_y_anulacion_de_remito(client, admin, db):
    _, headers = admin
    cliente_id = client.post("/api/v1/clientes/", json={"razon_social": "Cliente Remito"},
                             headers=headers).json()["id"]
    producto_id = client.post("/api/v1/productos/", json={"nombre": f"Prod {uuid.uuid4().hex[:6]}"},
                              headers=headers).json()["id"]
    pedido_id = client.post("/api/v1/pedidos/", headers=headers, json={
        "cliente_id": cliente_id,
        "items": [{"producto_id": producto_id, "cantidad": "1", "precio_unitario": "100"}],
    }).json()["id"]

    r = client.post("/api/v1/remitos/", json={"pedido_ids": [pedido_id]}, headers=headers)
    assert r.status_code == 201, r.text
    remito_id = r.json()["id"]
    request_id = r.headers["x-request-id"]
    acciones = {e.accion for e in _eventos(db, request_id=request_id)}
    assert {"remito.emision", "cuenta_corriente.debito_remito"} <= acciones

    r = client.patch(f"/api/v1/remitos/{remito_id}", json={"estado": "anulado"}, headers=headers)
    assert r.status_code == 200, r.text
    anulacion = _eventos(db, accion="remito.anulacion", entidad_id=remito_id)
    assert len(anulacion) == 1
    assert anulacion[0].cambios == {"antes": "emitido", "despues": "anulado"}
