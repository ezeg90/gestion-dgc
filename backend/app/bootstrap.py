"""Prepara la base antes de levantar la API (lo corre el contenedor al arrancar).

1. Si la base ya tiene el esquema pero nunca usó Alembic (instancias creadas
   antes de las migraciones), la marca en la revisión inicial sin tocar datos.
2. Aplica las migraciones pendientes (alembic upgrade head).
3. Si no hay ningún usuario y están ADMIN_EMAIL y ADMIN_PASSWORD, crea el
   primer administrador.

Uso: python -m app.bootstrap
"""
import logging
from pathlib import Path

from alembic import command
from alembic.config import Config
from sqlalchemy import inspect

from app.core.config import settings
from app.core.database import SessionLocal, engine

log = logging.getLogger("bootstrap")
ALEMBIC_INI = Path(__file__).resolve().parents[1] / "alembic.ini"
REVISION_INICIAL = "0001_inicial"


def migrar() -> None:
    cfg = Config(str(ALEMBIC_INI))
    tablas = set(inspect(engine).get_table_names())
    if "alembic_version" not in tablas and "usuarios" in tablas:
        log.warning("Base existente sin Alembic: se marca en %s sin modificarla", REVISION_INICIAL)
        command.stamp(cfg, REVISION_INICIAL)
    command.upgrade(cfg, "head")


def crear_admin_inicial() -> None:
    if not (settings.ADMIN_EMAIL and settings.ADMIN_PASSWORD):
        return
    from app.core.security import hash_password
    import app.models  # noqa: F401
    from app.modules.usuarios.model import Usuario

    db = SessionLocal()
    try:
        if db.query(Usuario).count() > 0:
            return
        db.add(Usuario(
            nombre=settings.ADMIN_NOMBRE,
            email=settings.ADMIN_EMAIL,
            password_hash=hash_password(settings.ADMIN_PASSWORD),
            rol="admin",
            clave_temporal=True,  # ADMIN_PASSWORD queda a la vista en Render: se cambia al entrar
        ))
        db.commit()
        log.warning("Usuario administrador inicial creado: %s", settings.ADMIN_EMAIL)
    finally:
        db.close()


def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(levelname)s [%(name)s] %(message)s")
    if settings.es_produccion and settings.secret_key_debil:
        log.warning("SECRET_KEY es corta o es la del ejemplo: cambiala en Render por una aleatoria de 32+ caracteres")
    migrar()
    crear_admin_inicial()


if __name__ == "__main__":
    main()
