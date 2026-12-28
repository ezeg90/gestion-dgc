"""Restaura una copia de seguridad en una base vacía.

Uso (desde backend/, con DATABASE_URL apuntando a la base NUEVA):
    python -m app.restaurar copia-dgc-2026-12-22.zip
"""
import sys

from alembic.config import Config

from app.bootstrap import ALEMBIC_INI
from app.core.database import engine
from app.modules.respaldo.servicio import restaurar


def main() -> None:
    if len(sys.argv) != 2:
        sys.exit(__doc__)
    try:
        m = restaurar(engine, sys.argv[1], Config(str(ALEMBIC_INI)))
    except RuntimeError as e:
        sys.exit(f"No se restauró: {e}")
    print(f"Copia de '{m['cliente']}' del {m['fecha'][:16]} restaurada: "
          f"{sum(t['filas'] for t in m['tablas'])} filas en {len(m['tablas'])} tablas.")


if __name__ == "__main__":
    main()
