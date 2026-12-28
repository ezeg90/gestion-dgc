from fastapi import Depends, HTTPException, status
from fastapi.security import HTTPBearer, HTTPAuthorizationCredentials
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.security import decode_access_token
from app.core.auditoria import set_usuario_actual

bearer_scheme = HTTPBearer()


def get_usuario_sesion(
    credentials: HTTPAuthorizationCredentials = Depends(bearer_scheme),
    db: Session = Depends(get_db),
):
    """Usuario del token, aunque todavía deba cambiar su contraseña temporal."""
    token = credentials.credentials
    payload = decode_access_token(token)

    if payload is None:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Token inválido o expirado",
        )

    # Importación diferida para evitar circular imports
    from app.modules.usuarios.model import Usuario

    user_id = payload.get("sub")
    user = db.query(Usuario).filter(Usuario.id == user_id, Usuario.activo == True).first()

    if not user:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Usuario no encontrado o inactivo",
        )
    # Cambiar la contraseña, el rol o desactivar al usuario sube sesion_version
    # y deja sin efecto los tokens anteriores. (Tokens viejos sin "sv" = 0.)
    if payload.get("sv", 0) != user.sesion_version:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="La sesión se cerró. Volvé a ingresar",
        )

    set_usuario_actual(user)
    return user


def get_current_user(usuario=Depends(get_usuario_sesion)):
    if usuario.clave_temporal:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Tenés que cambiar la contraseña temporal antes de seguir",
        )
    return usuario


def require_admin(current_user=Depends(get_current_user)):
    if current_user.rol != "admin":
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Se requiere rol administrador",
        )
    return current_user
