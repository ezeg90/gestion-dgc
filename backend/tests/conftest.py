"""Fixtures de pruebas. Necesitan un Postgres real en DATABASE_URL (el CI levanta uno).

ATENCIÓN: al empezar se borra y recrea el esquema `public` de esa base.
"""
import os

os.environ.setdefault("SECRET_KEY", "clave_solo_para_tests")
os.environ.setdefault("ENVIRONMENT", "testing")
os.environ["ADMIN_EMAIL"] = "admin@sgc-pruebas.com"
os.environ["ADMIN_PASSWORD"] = "admin-pruebas-123"
os.environ["CLIENTE_ID"] = ""

import pytest  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402
from sqlalchemy import text  # noqa: E402

from app.core.cliente_config import ClienteConfig  # noqa: E402

ADMIN = {"email": os.environ["ADMIN_EMAIL"], "password": os.environ["ADMIN_PASSWORD"]}


@pytest.fixture(scope="session", autouse=True)
def base_de_datos():
    if "DATABASE_URL" not in os.environ:
        pytest.exit("Definí DATABASE_URL apuntando a un Postgres de pruebas", returncode=1)
    from app.core.database import engine
    from app import bootstrap

    with engine.begin() as conn:
        conn.execute(text("DROP SCHEMA public CASCADE; CREATE SCHEMA public;"))
    bootstrap.main()  # migraciones + admin inicial, igual que en producción
    with engine.begin() as conn:  # el admin nace con contraseña temporal (se prueba en test_seguridad)
        conn.execute(text("UPDATE usuarios SET clave_temporal = false"))
    yield


def _cliente_http(cliente: ClienteConfig) -> TestClient:
    from app.main import create_app
    return TestClient(create_app(cliente))


def _login(http: TestClient) -> TestClient:
    r = http.post("/api/v1/usuarios/login", json=ADMIN)
    assert r.status_code == 200, r.text
    http.headers["Authorization"] = f"Bearer {r.json()['access_token']}"
    return http


@pytest.fixture
def crear_http():
    """Fábrica: devuelve un TestClient logueado para la configuración de cliente dada."""
    def _crear(**config) -> TestClient:
        return _login(_cliente_http(ClienteConfig(**config)))
    return _crear


@pytest.fixture
def http(crear_http):
    """App con configuración por defecto (mixto) y presupuestos activos."""
    return crear_http(modulos={"presupuestos": True})
