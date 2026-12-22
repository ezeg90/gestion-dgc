from typing import List
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import func
from sqlalchemy.orm import Session

from app.core.auditoria import registrar_evento, set_usuario_actual
from app.core.database import get_db
from app.core.dependencies import get_usuario_sesion, require_admin
from app.core.permisos import PERMISOS, ROLES
from app.core.security import (
    create_access_token, generar_password_temporal, hash_password, problema_password, verificar_o_simular,
)
from app.modules.usuarios import intentos
from app.modules.usuarios.model import Usuario
from app.modules.usuarios.schemas import (
    CambioPasswordRequest, LoginRequest, TokenResponse, UsuarioConClaveOut, UsuarioCreate, UsuarioOut, UsuarioUpdate,
)

router = APIRouter(prefix="/usuarios", tags=["Usuarios"])


def _por_email(db: Session, email: str):
    """Sin distinguir mayúsculas. Si hubiera dos altas viejas que solo difieren en eso, gana la exacta."""
    return (db.query(Usuario).filter(func.lower(Usuario.email) == email.lower())
            .order_by((Usuario.email == email).desc(), Usuario.created_at).first())


def _sesion(user: Usuario) -> dict:
    return {
        "access_token": create_access_token({"sub": str(user.id), "sv": user.sesion_version}),
        "usuario": user,
        "permisos": PERMISOS.get(user.rol, {}),
    }


def _exigir_no_bloqueado(db: Session, email: str) -> None:
    minutos = intentos.minutos_bloqueado(db, email)
    if minutos:
        raise HTTPException(
            status.HTTP_429_TOO_MANY_REQUESTS,
            f"Demasiados intentos fallidos. Probá de nuevo en {minutos} min",
            headers={"Retry-After": str(minutos * 60)},
        )


def _anotar_fallo(db: Session, email: str, user, motivo: str) -> None:
    registrar_evento(db, "usuario.login_fallido", "usuarios", user.id if user else None, motivo,
                     usuario_email=email)
    if intentos.registrar_fallo(db, email):
        registrar_evento(db, "usuario.bloqueo", "usuarios", user.id if user else None,
                         f"Ingreso bloqueado {intentos.MINUTOS_BLOQUEO} minutos por intentos fallidos",
                         usuario_email=email)
    db.commit()


@router.post("/login", response_model=TokenResponse)
def login(data: LoginRequest, db: Session = Depends(get_db)):
    _exigir_no_bloqueado(db, data.email)
    user = _por_email(db, data.email)

    if not verificar_o_simular(data.password, user.password_hash if user else None):
        _anotar_fallo(db, data.email, user, "Login fallido: email o contraseña incorrectos")
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Email o contraseña incorrectos")
    if not user.activo:
        registrar_evento(db, "usuario.login_fallido", "usuarios", user.id,
                         "Login rechazado: usuario inactivo", usuario_email=user.email)
        db.commit()
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Usuario inactivo")

    intentos.limpiar(db, data.email)
    set_usuario_actual(user)
    registrar_evento(db, "usuario.login", "usuarios", user.id, "Inicio de sesión")
    db.commit()
    return _sesion(user)


# ── Mi cuenta (funciona también con la contraseña temporal) ────────────────

@router.get("/me", response_model=UsuarioOut)
def get_me(current_user: Usuario = Depends(get_usuario_sesion)):
    return current_user


@router.post("/me/password", response_model=TokenResponse)
def cambiar_mi_password(
    data: CambioPasswordRequest, db: Session = Depends(get_db), user: Usuario = Depends(get_usuario_sesion),
):
    """Cambia la contraseña propia, cierra las demás sesiones y devuelve un token nuevo."""
    email = user.email.lower()
    _exigir_no_bloqueado(db, email)
    if not verificar_o_simular(data.actual, user.password_hash):
        _anotar_fallo(db, email, user, "Cambio de contraseña rechazado: la contraseña actual no coincide")
        raise HTTPException(422, "La contraseña actual no es correcta")
    if data.nueva == data.actual:
        raise HTTPException(422, "La contraseña nueva tiene que ser distinta de la actual")
    problema = problema_password(data.nueva, user.email)
    if problema:
        raise HTTPException(422, problema)
    user.password_hash = hash_password(data.nueva)
    user.clave_temporal = False
    user.sesion_version += 1
    intentos.limpiar(db, email)
    registrar_evento(db, "usuario.cambio_password", "usuarios", user.id, "Cambió su contraseña")
    db.commit()
    return _sesion(user)


@router.post("/me/cerrar-sesiones", status_code=status.HTTP_204_NO_CONTENT)
def cerrar_mis_sesiones(db: Session = Depends(get_db), user: Usuario = Depends(get_usuario_sesion)):
    user.sesion_version += 1
    registrar_evento(db, "usuario.cierre_sesiones", "usuarios", user.id, "Cerró su sesión en todos los equipos")
    db.commit()


# ── Administración de usuarios (solo admin) ────────────────────────────────

@router.get("/roles")
def listar_roles(_: Usuario = Depends(require_admin)):
    return [{"id": r, "nombre": n, "permisos": PERMISOS[r]} for r, n in ROLES.items()]


@router.get("/", response_model=List[UsuarioOut])
def listar_usuarios(db: Session = Depends(get_db), _: Usuario = Depends(require_admin)):
    return db.query(Usuario).order_by(Usuario.activo.desc(), Usuario.nombre).all()


@router.post("/", response_model=UsuarioConClaveOut, status_code=status.HTTP_201_CREATED)
def crear_usuario(data: UsuarioCreate, db: Session = Depends(get_db), _: Usuario = Depends(require_admin)):
    if _por_email(db, data.email):
        raise HTTPException(status_code=400, detail="El email ya está registrado")
    if data.password:
        problema = problema_password(data.password, data.email)
        if problema:
            raise HTTPException(422, problema)
    clave = data.password or generar_password_temporal()

    usuario = Usuario(nombre=data.nombre, email=data.email, password_hash=hash_password(clave),
                      rol=data.rol, clave_temporal=True)
    db.add(usuario)
    db.commit()
    db.refresh(usuario)
    out = UsuarioConClaveOut.model_validate(usuario)
    out.password_temporal = None if data.password else clave
    return out


def _obtener(db: Session, usuario_id: UUID) -> Usuario:
    usuario = db.query(Usuario).filter(Usuario.id == usuario_id).first()
    if not usuario:
        raise HTTPException(status_code=404, detail="Usuario no encontrado")
    return usuario


@router.patch("/{usuario_id}", response_model=UsuarioOut)
def actualizar_usuario(
    usuario_id: UUID, data: UsuarioUpdate, db: Session = Depends(get_db), admin: Usuario = Depends(require_admin),
):
    cambios = data.model_dump(exclude_unset=True, exclude_none=True)
    # Se bloquean los admins para que dos cambios a la vez no dejen al sistema sin ninguno
    admins = db.query(Usuario).filter(Usuario.rol == "admin", Usuario.activo == True).with_for_update().all()
    usuario = _obtener(db, usuario_id)

    if "email" in cambios:
        otro = _por_email(db, cambios["email"])
        if otro and otro.id != usuario.id:
            raise HTTPException(status_code=400, detail="El email ya está registrado")

    deja_de_ser_admin = cambios.get("rol", "admin") != "admin" or cambios.get("activo") is False
    if usuario.id in {a.id for a in admins} and deja_de_ser_admin:
        if usuario.id == admin.id:
            raise HTTPException(422, "No podés sacarte a vos mismo el rol de administrador ni desactivarte")
        if len(admins) == 1:
            raise HTTPException(422, "Tiene que quedar al menos un administrador activo")

    corta_sesion = any(k in cambios and cambios[k] != getattr(usuario, k) for k in ("rol", "activo"))
    for campo, valor in cambios.items():
        setattr(usuario, campo, valor)
    if corta_sesion:
        usuario.sesion_version += 1

    db.commit()
    db.refresh(usuario)
    return usuario


@router.post("/{usuario_id}/resetear-password", response_model=UsuarioConClaveOut)
def resetear_password(usuario_id: UUID, db: Session = Depends(get_db), admin: Usuario = Depends(require_admin)):
    """Pone una contraseña temporal (se muestra una sola vez), desbloquea y cierra las sesiones del usuario."""
    usuario = _obtener(db, usuario_id)
    if usuario.id == admin.id:
        raise HTTPException(422, "Para tu propio usuario usá \"Cambiar contraseña\"")
    clave = generar_password_temporal()
    usuario.password_hash = hash_password(clave)
    usuario.clave_temporal = True
    usuario.sesion_version += 1
    intentos.limpiar(db, usuario.email.lower())
    registrar_evento(db, "usuario.reseteo_password", "usuarios", usuario.id,
                     f"Contraseña temporal para {usuario.email}")
    db.commit()
    out = UsuarioConClaveOut.model_validate(usuario)
    out.password_temporal = clave
    return out
