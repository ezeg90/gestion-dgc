"""Freno a la prueba de contraseñas: 5 fallos seguidos bloquean ese email 15 minutos.

Se usa SQL directo (no el ORM) para que contar sea atómico y para no llenar la
auditoría: los fallos y bloqueos ya se registran como eventos.
"""
import math
from typing import Optional

from sqlalchemy import text
from sqlalchemy.orm import Session

MAX_FALLOS = 5
MINUTOS_BLOQUEO = 15


def minutos_bloqueado(db: Session, email: str) -> Optional[int]:
    seg = db.execute(text(
        "SELECT extract(epoch FROM bloqueado_hasta - now()) FROM intentos_login "
        "WHERE email = :e AND bloqueado_hasta > now()"), {"e": email}).scalar()
    return math.ceil(float(seg) / 60) if seg is not None else None


def registrar_fallo(db: Session, email: str) -> bool:
    """Suma un fallo. Devuelve True si con este quedó bloqueado."""
    # Los fallos de hace más de 15 minutos no cuentan
    db.execute(text("DELETE FROM intentos_login WHERE ultimo_fallo < now() - make_interval(mins => :m)"),
               {"m": MINUTOS_BLOQUEO})
    return db.execute(text("""
        INSERT INTO intentos_login (email, fallos, ultimo_fallo) VALUES (:e, 1, now())
        ON CONFLICT (email) DO UPDATE SET
            fallos = intentos_login.fallos + 1,
            ultimo_fallo = now(),
            bloqueado_hasta = CASE WHEN intentos_login.fallos + 1 >= :max
                                   THEN now() + make_interval(mins => :m) END
        RETURNING bloqueado_hasta IS NOT NULL
    """), {"e": email, "max": MAX_FALLOS, "m": MINUTOS_BLOQUEO}).scalar()


def limpiar(db: Session, email: str) -> None:
    db.execute(text("DELETE FROM intentos_login WHERE email = :e"), {"e": email})
