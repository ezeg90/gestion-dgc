"""Copia de seguridad completa de la base en un .zip, y su restauración.

El zip trae un manifest.json y un CSV por tabla. Se arma con COPY (sin pg_dump),
así funciona igual en la imagen Docker y en servicios creados desde el repo, y
el dueño de los datos puede abrirlos con cualquier planilla.
"""
import io
import json
import tempfile
import zipfile
from datetime import datetime, timezone
from typing import BinaryIO

from alembic import command
from alembic.config import Config
from sqlalchemy import inspect, text
from sqlalchemy.engine import Engine

import app.models  # noqa: F401
from app.core.database import Base

FORMATO = 1
# No es información del negocio: contador temporal de ingresos fallidos
TABLAS_EXCLUIDAS = {"intentos_login"}


def _q(nombre: str) -> str:
    return '"' + nombre.replace('"', '""') + '"'


def generar(engine: Engine, cliente_id: str, version: str) -> BinaryIO:
    """Devuelve el zip ya posicionado al inicio. Lee todo en una sola transacción:
    la copia es una foto coherente aunque se esté usando el sistema."""
    salida = tempfile.SpooledTemporaryFile(max_size=20 * 1024 * 1024)
    with engine.connect().execution_options(isolation_level="REPEATABLE READ") as conn, \
            zipfile.ZipFile(salida, "w", zipfile.ZIP_DEFLATED) as z:
        cursor = conn.connection.cursor()
        tablas = []
        # sorted_tables: primero las referenciadas, para poder restaurar en el mismo orden
        for t in Base.metadata.sorted_tables:
            if t.name in TABLAS_EXCLUIDAS:
                continue
            columnas = [c.name for c in t.columns if c.computed is None]
            lista = ", ".join(_q(c) for c in columnas)
            with tempfile.TemporaryFile() as tmp:
                cursor.copy_expert(f"COPY {_q(t.name)} ({lista}) TO STDOUT WITH (FORMAT csv, HEADER)", tmp)
                filas = cursor.rowcount
                tmp.seek(0)
                with z.open(f"tablas/{t.name}.csv", "w") as destino:
                    while bloque := tmp.read(1024 * 1024):
                        destino.write(bloque)
            tablas.append({"tabla": t.name, "columnas": columnas, "filas": filas})
        z.writestr("manifest.json", json.dumps({
            "formato": FORMATO,
            "cliente": cliente_id,
            "version": version,
            "revision": conn.execute(text("SELECT version_num FROM alembic_version")).scalar(),
            "fecha": datetime.now(timezone.utc).isoformat(),
            "tablas": tablas,
        }, ensure_ascii=False, indent=2))
    salida.seek(0)
    return salida


def restaurar(engine: Engine, archivo, alembic_cfg: Config) -> dict:
    """Carga una copia en una base VACÍA (sin tablas). Nunca pisa una base con datos.

    Crea el esquema con la versión que tenía la copia, carga las filas y recién
    ahí aplica las migraciones posteriores.
    """
    if inspect(engine).get_table_names():
        raise RuntimeError("La base de destino no está vacía. Creá una base nueva y apuntá DATABASE_URL ahí.")
    with zipfile.ZipFile(archivo) as z:
        manifest = json.loads(z.read("manifest.json"))
        if manifest.get("formato") != FORMATO:
            raise RuntimeError(f"Formato de copia desconocido: {manifest.get('formato')}")
        command.upgrade(alembic_cfg, manifest["revision"])

        existentes = set(inspect(engine).get_table_names())
        tablas = manifest["tablas"]
        desconocidas = {t["tabla"] for t in tablas} - existentes
        if desconocidas:
            raise RuntimeError(f"La copia tiene tablas desconocidas: {sorted(desconocidas)}")
        with engine.begin() as conn:
            # Las migraciones precargan algunas filas (plan de cuentas, configuración)
            conn.execute(text("TRUNCATE " + ", ".join(_q(t["tabla"]) for t in tablas) + " CASCADE"))
            cursor = conn.connection.cursor()
            for t in tablas:
                lista = ", ".join(_q(c) for c in t["columnas"])
                with z.open(f"tablas/{t['tabla']}.csv") as f:
                    cursor.copy_expert(f"COPY {_q(t['tabla'])} ({lista}) FROM STDIN WITH (FORMAT csv, HEADER)",
                                       io.BufferedReader(f))
                if cursor.rowcount != t["filas"]:
                    raise RuntimeError(f"{t['tabla']}: se esperaban {t['filas']} filas y entraron {cursor.rowcount}")
        command.upgrade(alembic_cfg, "head")
    return manifest
