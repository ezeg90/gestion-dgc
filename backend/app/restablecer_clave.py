"""Último recurso si el único administrador perdió su contraseña.

Uso (Shell del servicio en Render, o local con su DATABASE_URL):
    python -m app.restablecer_clave admin@cliente.com
"""
import sys

import app.models  # noqa: F401
from app.core.auditoria import registrar_evento
from app.core.database import SessionLocal
from app.core.security import generar_password_temporal, hash_password
from app.modules.usuarios import intentos
from app.modules.usuarios.router import _por_email


def main() -> None:
    if len(sys.argv) != 2:
        sys.exit(__doc__)
    with SessionLocal() as db:
        usuario = _por_email(db, sys.argv[1])
        if not usuario:
            sys.exit("No hay ningún usuario con ese email")
        clave = generar_password_temporal()
        usuario.password_hash = hash_password(clave)
        usuario.clave_temporal = True
        usuario.sesion_version += 1
        intentos.limpiar(db, usuario.email.lower())
        registrar_evento(db, "usuario.reseteo_password", "usuarios", usuario.id,
                         "Contraseña temporal generada desde el servidor")
        db.commit()
    print(f"Contraseña temporal de {sys.argv[1]}: {clave}\nSe pide cambiarla al ingresar.")


if __name__ == "__main__":
    main()
