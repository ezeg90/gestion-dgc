"""Camino feliz de la plataforma: salud, panel, CORS, migraciones y arranque."""
from alembic import command
from alembic.config import Config
from fastapi.testclient import TestClient

from app.bootstrap import ALEMBIC_INI
from app.core.cliente_config import ClienteConfig
from app.core.config import Settings
from app.main import create_app


def test_health():
    r = TestClient(create_app(ClienteConfig(id="demo"))).get("/health")
    assert r.status_code == 200
    assert r.json() == {"status": "ok", "version": "dev", "cliente": "demo"}


def test_raiz_redirige_al_panel_y_el_panel_se_sirve():
    http = TestClient(create_app(ClienteConfig()))
    r = http.get("/", follow_redirects=False)
    assert r.status_code in (302, 307) and r.headers["location"] == "/panel/"
    r = http.get("/panel/")
    assert r.status_code == 200
    assert "aplicarConfigCliente" in r.text
    # Sin URL de un cliente fija: cada instancia usa su propio origen
    assert "gestion-dgc-api" not in r.text


def test_version_toma_el_commit_de_render_si_no_hay_imagen():
    base = dict(DATABASE_URL="postgresql://x", SECRET_KEY="x")
    assert Settings(**base, RENDER_GIT_COMMIT="3c690b0f619e47").version == "sha-3c690b0"
    assert Settings(**base, APP_VERSION="v1.2.0", RENDER_GIT_COMMIT="3c690b0").version == "v1.2.0"


def test_cors_por_variable_de_entorno(monkeypatch):
    s = Settings(DATABASE_URL="postgresql://x", SECRET_KEY="x",
                 CORS_ORIGINS="https://cliente.com/, https://otro.com")
    assert s.cors_origins_list == ["https://cliente.com", "https://otro.com"]


def test_cors_acepta_origen_del_yaml_y_rechaza_otros():
    http = TestClient(create_app(ClienteConfig(cors_origins=["https://gestion.cliente.com"])))
    preflight = {"Access-Control-Request-Method": "GET"}
    ok = http.options("/health", headers={"Origin": "https://gestion.cliente.com", **preflight})
    assert ok.headers.get("access-control-allow-origin") == "https://gestion.cliente.com"
    no = http.options("/health", headers={"Origin": "https://malicioso.com", **preflight})
    assert "access-control-allow-origin" not in no.headers


def test_migraciones_coinciden_con_los_modelos():
    # Falla si alguien cambió un modelo sin generar la migración
    command.check(Config(str(ALEMBIC_INI)))


def test_bootstrap_es_idempotente():
    from app import bootstrap
    bootstrap.main()  # segunda corrida: no migra de nuevo ni duplica el admin
    from app.core.database import SessionLocal
    from app.modules.usuarios.model import Usuario
    with SessionLocal() as db:
        assert db.query(Usuario).filter(Usuario.rol == "admin").count() == 1


def test_login_admin_inicial(crear_http):
    http = crear_http()
    r = http.get("/api/v1/usuarios/me")
    assert r.status_code == 200 and r.json()["rol"] == "admin"
