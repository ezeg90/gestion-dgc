"""Roles, contraseñas, sesiones, freno al login, cabeceras y copia de seguridad."""
import io
import uuid
import zipfile

import pytest
from alembic.config import Config
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, text
from sqlalchemy.engine import make_url

from app.bootstrap import ALEMBIC_INI
from app.core.cliente_config import ClienteConfig
from app.core.config import settings
from app.core.database import SessionLocal, engine
from app.core.permisos import MODULOS, PERMISOS, ROLES, puede
from app.core.security import create_access_token, hash_password, problema_password
from app.main import create_app
from app.modules.auditoria.model import Auditoria
from app.modules.usuarios.model import Usuario
from tests.conftest import ADMIN

CLAVE = "una frase bien larga"
API = "/api/v1"


@pytest.fixture  # una app por test: el límite de peticiones cuenta por app
def app_completa():
    return create_app(ClienteConfig(modulos={"presupuestos": True}))


def _usuario(rol="ventas", **extra) -> Usuario:
    with SessionLocal() as s:
        u = Usuario(nombre=f"Test {rol}", email=f"{rol}-{uuid.uuid4().hex[:8]}@ejemplo.com.ar",
                    password_hash=hash_password(CLAVE), rol=rol, **extra)
        s.add(u)
        s.commit()
        s.refresh(u)
        s.expunge(u)
        return u


def _entrar(app, email, clave=CLAVE) -> TestClient:
    http = TestClient(app)
    r = http.post(f"{API}/usuarios/login", json={"email": email, "password": clave})
    assert r.status_code == 200, r.text
    http.headers["Authorization"] = f"Bearer {r.json()['access_token']}"
    return http


@pytest.fixture
def como(app_completa):
    return lambda rol: _entrar(app_completa, _usuario(rol).email)


@pytest.fixture
def admin(app_completa):
    return _entrar(app_completa, ADMIN["email"], ADMIN["password"])


# ── Roles ──────────────────────────────────────────────────────────────────

# Rutas sin login a propósito. Cualquier otra que responda sin token es un agujero.
PUBLICAS = {("POST", f"{API}/usuarios/login"), ("GET", f"{API}/config-cliente/"), ("GET", f"{API}/config-cliente/logo")}
# Las que puede usar cualquier usuario logueado, sea cual sea su rol
DE_TODOS = {
    ("GET", f"{API}/usuarios/me"), ("POST", f"{API}/usuarios/me/password"),
    ("POST", f"{API}/usuarios/me/cerrar-sesiones"), ("GET", f"{API}/config-negocio/"),
}


def _rutas(app):
    for ruta, metodos in app.openapi()["paths"].items():
        if ruta.startswith(API):
            for metodo in metodos:
                yield metodo.upper(), ruta


def test_ninguna_ruta_de_la_api_responde_sin_login(app_completa):
    http = TestClient(app_completa)
    rutas = [r for r in _rutas(app_completa) if r not in PUBLICAS]
    assert len(rutas) > 60
    for metodo, ruta in rutas:
        r = http.request(metodo, ruta.replace("{", "").replace("}", ""))
        assert r.status_code == 401, f"{metodo} {ruta} -> {r.status_code}"


def test_un_rol_sin_permisos_no_entra_a_ningun_modulo(app_completa, monkeypatch):
    """Detecta un router nuevo registrado sin permiso."""
    monkeypatch.setitem(PERMISOS, "consulta", {})
    http = _entrar(app_completa, _usuario("consulta").email)
    for metodo, ruta in _rutas(app_completa):
        if (metodo, ruta) in PUBLICAS | DE_TODOS:
            continue
        r = http.request(metodo, ruta.replace("{", "").replace("}", ""))
        assert r.status_code == 403, f"{metodo} {ruta} -> {r.status_code}"


def test_todos_los_roles_tienen_tabla_de_permisos():
    assert set(PERMISOS) == set(ROLES)
    assert all(set(p) <= set(MODULOS) for p in PERMISOS.values())
    assert not puede("rol-inventado", "clientes")


def test_ventas_vende_y_cobra_pero_no_ve_finanzas(como):
    http = como("ventas")
    cli = http.post(f"{API}/clientes/", json={"razon_social": "Cliente de ventas"})
    assert cli.status_code == 201
    for ruta in ("productos/", "precios/", "pedidos/", "remitos/", "cuentas-corrientes/", "config-negocio/"):
        assert http.get(f"{API}/{ruta}").status_code == 200, ruta
    for ruta in ("gastos/", "proveedores/", "cheques-emitidos/", "contabilidad/diario",
                 "reportes/estado-resultados", "auditoria/", "usuarios/", "respaldo/"):
        assert http.get(f"{API}/{ruta}").status_code == 403, ruta
    assert http.post(f"{API}/productos/", json={"nombre": "x"}).status_code == 403
    cuentas = http.get(f"{API}/cuentas-corrientes/cliente/{cli.json()['id']}")
    if cuentas.status_code == 200:
        cc = cuentas.json()["id"]
        r = http.post(f"{API}/cuentas-corrientes/{cc}/ajuste",
                      json={"tipo": "credito", "monto": "10", "descripcion": "x"})
        assert r.status_code == 403
        assert http.patch(f"{API}/cuentas-corrientes/{cc}", json={"limite_credito": "9"}).status_code == 403


def test_ventas_no_recibe_costos(como, admin):
    p = admin.post(f"{API}/productos/", json={"nombre": f"P {uuid.uuid4().hex[:6]}", "costo_unitario": "55"}).json()
    ventas = como("ventas")
    assert ventas.get(f"{API}/productos/{p['id']}").json()["costo_unitario"] is None
    assert all(x["costo_unitario"] is None for x in ventas.get(f"{API}/productos/").json())
    assert float(admin.get(f"{API}/productos/{p['id']}").json()["costo_unitario"]) == 55


def test_consulta_lee_todo_y_no_modifica(como):
    http = como("consulta")
    for ruta in ("clientes/", "gastos/", "contabilidad/diario", "cheques-emitidos/"):
        assert http.get(f"{API}/{ruta}").status_code == 200, ruta
    assert http.post(f"{API}/clientes/", json={"razon_social": "No"}).status_code == 403
    assert http.get(f"{API}/auditoria/").status_code == 403


def test_configuracion_del_negocio_solo_admin(como, admin):
    for rol in ("administracion", "ventas", "consulta"):
        assert como(rol).patch(f"{API}/config-negocio/", json={"validez_presupuesto_dias": 3}).status_code == 403
    assert admin.patch(f"{API}/config-negocio/", json={"validez_presupuesto_dias": 15}).status_code == 200


# ── Administración de usuarios ─────────────────────────────────────────────

def test_alta_con_clave_temporal_y_primer_ingreso(app_completa, admin):
    email = f"Nuevo-{uuid.uuid4().hex[:6]}@Ejemplo.com.ar"
    r = admin.post(f"{API}/usuarios/", json={"nombre": "Nuevo", "email": email, "rol": "ventas"})
    assert r.status_code == 201
    temporal = r.json()["password_temporal"]
    assert r.json()["email"] == email.lower() and r.json()["clave_temporal"]
    assert admin.post(f"{API}/usuarios/", json={"nombre": "Otro", "email": email.upper()}).status_code == 400

    http = _entrar(app_completa, email, temporal)  # sin importar mayúsculas
    r = http.get(f"{API}/clientes/")
    assert r.status_code == 403 and "temporal" in r.json()["detail"]
    r = http.post(f"{API}/usuarios/me/password", json={"actual": temporal, "nueva": "corta"})
    assert r.status_code == 422
    r = http.post(f"{API}/usuarios/me/password", json={"actual": temporal, "nueva": CLAVE})
    assert r.status_code == 200 and not r.json()["usuario"]["clave_temporal"]
    assert http.get(f"{API}/usuarios/me").status_code == 401  # el token anterior dejó de servir
    http.headers["Authorization"] = f"Bearer {r.json()['access_token']}"
    assert http.get(f"{API}/clientes/").status_code == 200


def test_rol_invalido_y_solo_admin_administra(admin, como):
    datos = {"nombre": "X", "email": f"{uuid.uuid4().hex[:8]}@ejemplo.com.ar", "rol": "superusuario"}
    assert admin.post(f"{API}/usuarios/", json=datos).status_code == 422
    assert como("administracion").post(f"{API}/usuarios/", json={**datos, "rol": "admin"}).status_code == 403


def test_no_se_puede_quedar_sin_administrador(admin):
    yo = admin.get(f"{API}/usuarios/me").json()["id"]
    assert admin.patch(f"{API}/usuarios/{yo}", json={"rol": "ventas"}).status_code == 422
    assert admin.patch(f"{API}/usuarios/{yo}", json={"activo": False}).status_code == 422


@pytest.mark.parametrize("cambio", [{"rol": "consulta"}, {"activo": False}])
def test_cambiar_rol_o_desactivar_corta_la_sesion(app_completa, admin, cambio):
    u = _usuario("ventas")
    http = _entrar(app_completa, u.email)
    assert admin.patch(f"{API}/usuarios/{u.id}", json=cambio).status_code == 200
    assert http.get(f"{API}/clientes/").status_code == 401


def test_reseteo_y_cierre_de_sesiones(app_completa, admin):
    u = _usuario("ventas")
    http = _entrar(app_completa, u.email)
    r = admin.post(f"{API}/usuarios/{u.id}/resetear-password")
    assert r.status_code == 200
    assert http.get(f"{API}/usuarios/me").status_code == 401
    http = _entrar(app_completa, u.email, r.json()["password_temporal"])
    assert http.post(f"{API}/usuarios/me/cerrar-sesiones").status_code == 204
    assert http.get(f"{API}/usuarios/me").status_code == 401


# ── Login y sesión ─────────────────────────────────────────────────────────

def test_bloqueo_por_intentos_fallidos(app_completa):
    http = TestClient(app_completa)
    u = _usuario()
    for email in (u.email, f"no-existe-{uuid.uuid4().hex[:6]}@ejemplo.com.ar"):  # misma respuesta exista o no
        for _ in range(5):
            r = http.post(f"{API}/usuarios/login", json={"email": email, "password": "mala"})
            assert r.status_code == 401
        r = http.post(f"{API}/usuarios/login", json={"email": email.upper(), "password": CLAVE})
        assert r.status_code == 429 and int(r.headers["retry-after"]) > 0
    with SessionLocal() as s:
        assert s.query(Auditoria).filter_by(accion="usuario.bloqueo", usuario_email=u.email).count() == 1
        s.execute(text("UPDATE intentos_login SET bloqueado_hasta = now() - interval '1 second', "
                       "ultimo_fallo = now() - interval '16 minutes'"))
        s.commit()
    _entrar(app_completa, u.email)


def test_tokens_adulterados_no_sirven(app_completa):
    import jwt
    u = _usuario("admin")
    http = TestClient(app_completa)
    claims = {"sub": str(u.id), "sv": 0}
    malos = [
        jwt.encode(claims, "otra-clave-cualquiera-de-largo-suficiente", algorithm="HS256"),
        jwt.encode(claims, None, algorithm="none"),
        create_access_token({"sub": str(u.id), "sv": 7}),
        "basura",
    ]
    for t in malos:
        assert http.get(f"{API}/usuarios/me", headers={"Authorization": f"Bearer {t}"}).status_code == 401
    # Los tokens emitidos antes de esta versión no traen "sv" y siguen valiendo hasta vencer
    viejo = create_access_token({"sub": str(u.id), "rol": "admin"})
    assert http.get(f"{API}/usuarios/me", headers={"Authorization": f"Bearer {viejo}"}).status_code == 200
    with SessionLocal() as s:  # no dejar un segundo admin para los demás tests
        s.execute(text("UPDATE usuarios SET rol = 'consulta' WHERE id = :i"), {"i": u.id})
        s.commit()


@pytest.mark.parametrize("clave,ok", [
    ("corta", False), ("1234567890", False), ("aaaaaaaaaaaa", False), ("ezequiel2026", False),
    ("ñ" * 40, False), ("caballo grapa bateria", True), ("tres-palabras-largas", True),
])
def test_politica_de_contrasenas(clave, ok):
    assert (problema_password(clave, "ezequiel@ejemplo.com") is None) is ok


# ── Cabeceras y producción ─────────────────────────────────────────────────

def test_cabeceras_y_documentacion_cerrada_en_produccion(monkeypatch):
    monkeypatch.setattr(settings, "RENDER", True)
    http = TestClient(create_app(ClienteConfig()))
    r = http.get("/panel/")
    assert "frame-ancestors 'none'" in r.headers["content-security-policy"]
    assert r.headers["x-content-type-options"] == "nosniff"
    assert "max-age" in r.headers["strict-transport-security"]
    assert http.get(f"{API}/config-cliente/").headers["cache-control"] == "no-store"
    for ruta in ("/docs", "/redoc", "/openapi.json"):
        assert http.get(ruta).status_code == 404


# ── Copia de seguridad ─────────────────────────────────────────────────────

def test_copia_pide_contrasena_y_se_restaura_completa(admin, como):
    admin.post(f"{API}/clientes/", json={"razon_social": 'Con "comillas", ñ y\nsalto', "telefono": ""})
    assert como("administracion").post(f"{API}/respaldo/", json={"password": CLAVE}).status_code == 403
    assert admin.post(f"{API}/respaldo/", json={"password": "no es"}).status_code == 422
    r = admin.post(f"{API}/respaldo/", json={"password": ADMIN["password"]})
    assert r.status_code == 200
    assert admin.get(f"{API}/respaldo/").json()["dias"] == 0
    assert "tablas/clientes.csv" in zipfile.ZipFile(io.BytesIO(r.content)).namelist()

    from app.modules.respaldo.servicio import TABLAS_EXCLUIDAS, restaurar
    cfg = Config(str(ALEMBIC_INI))
    with pytest.raises(RuntimeError, match="no está vacía"):
        restaurar(engine, io.BytesIO(r.content), cfg)

    base = f"restaura_{uuid.uuid4().hex[:8]}"
    url = make_url(settings.DATABASE_URL).set(database=base)
    raiz = engine.execution_options(isolation_level="AUTOCOMMIT")
    with raiz.connect() as c:
        c.execute(text(f"CREATE DATABASE {base}"))
    original = settings.DATABASE_URL
    destino = create_engine(url)
    try:
        settings.DATABASE_URL = url.render_as_string(hide_password=False)  # lo lee alembic/env.py
        m = restaurar(destino, io.BytesIO(r.content), cfg)
        assert "clientes" in {t["tabla"] for t in m["tablas"]}
        with destino.connect() as d, engine.connect() as o:
            for t in m["tablas"]:
                assert t["tabla"] not in TABLAS_EXCLUIDAS
                q = text(f"SELECT md5(coalesce(string_agg(x::text, '|' ORDER BY x::text), '')) FROM {t['tabla']} x")
                if t["tabla"] != "auditoria":  # la descarga misma agrega una fila al original
                    assert d.execute(q).scalar() == o.execute(q).scalar(), t["tabla"]
            with pytest.raises(Exception, match="solo inserción"):
                d.execute(text("DELETE FROM auditoria"))
    finally:
        settings.DATABASE_URL = original
        destino.dispose()
        with raiz.connect() as c:
            c.execute(text(f"DROP DATABASE {base}"))


# ── Límite de peticiones, alertas y datos inválidos ────────────────────────

def test_limite_de_peticiones_por_ip(monkeypatch):
    from app.core import limites
    monkeypatch.setattr(limites.time, "time", lambda: 1_000_000.0)  # sin cambio de minuto en el medio
    http = TestClient(create_app(ClienteConfig()))
    a, b = {"cf-connecting-ip": "1.1.1.1"}, {"cf-connecting-ip": "2.2.2.2"}
    # Cambiar x-forwarded-for no alcanza para esquivarlo
    codigos = [http.get("/c/inventado", headers={**a, "x-forwarded-for": f"9.9.9.{i}"}).status_code
               for i in range(61)]
    assert codigos[:60] == [404] * 60 and codigos[60] == 429
    r = http.get("/c/inventado", headers=a)
    assert int(r.headers["retry-after"]) > 0 and r.headers["x-content-type-options"] == "nosniff"
    assert http.get("/c/inventado", headers=b).status_code == 404
    assert http.get("/health", headers=a).status_code == 200


def test_alertas_para_el_admin(app_completa, admin, como):
    u = _usuario()
    http = TestClient(app_completa)
    for _ in range(5):
        http.post(f"{API}/usuarios/login", json={"email": u.email, "password": "mala"})
    r = admin.get(f"{API}/auditoria/alertas")
    assert r.status_code == 200
    assert r.json()[0]["nivel"] == "alta"
    assert any(u.email in a["texto"] for a in r.json() if a["accion"] == "usuario.bloqueo")
    assert como("administracion").get(f"{API}/auditoria/alertas").status_code == 403


def test_dato_invalido_no_rompe_el_servidor(app_completa, admin):
    http = TestClient(app_completa, raise_server_exceptions=False)
    http.headers["Authorization"] = admin.headers["Authorization"]
    assert http.get(f"{API}/clientes/esto-no-es-un-id").status_code == 422
    assert http.get(f"{API}/clientes/1' OR '1'='1").status_code == 422
    assert http.post(f"{API}/clientes/", json={"razon_social": "x" * 5000}).status_code == 422
    assert http.get(f"{API}/clientes/").status_code == 200


def test_excel_que_se_infla_se_rechaza(admin):
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        with z.open("xl/worksheets/sheet1.xml", "w") as f:
            for _ in range(101):
                f.write(b"0" * 1024 * 1024)
    assert len(buf.getvalue()) < 5 * 1024 * 1024
    r = admin.post(f"{API}/importacion/productos", files={"archivo": ("bomba.xlsx", buf.getvalue())})
    assert r.status_code == 422 and "demasiado grande" in r.json()["detail"]


def test_localhost_no_entra_por_cors_en_produccion(monkeypatch):
    monkeypatch.setattr(settings, "RENDER", True)
    assert not [o for o in settings.cors_origins_list if "localhost" in o]
