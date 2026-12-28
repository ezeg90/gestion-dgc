from datetime import date, datetime, timezone
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.core.auditoria import registrar_evento
from app.core.cliente_config import ClienteConfig, get_cliente
from app.core.config import settings
from app.core.database import engine, get_db
from app.core.dependencies import require_admin
from app.core.security import verificar_o_simular
from app.modules.auditoria.model import Auditoria
from app.modules.respaldo.servicio import generar
from app.modules.usuarios.model import Usuario
from app.modules.usuarios.router import _anotar_fallo, _exigir_no_bloqueado

router = APIRouter(prefix="/respaldo", tags=["Copia de seguridad"])


class RespaldoRequest(BaseModel):
    password: str = Field(max_length=200)


class EstadoRespaldoOut(BaseModel):
    ultima: Optional[datetime] = None
    ultima_por: Optional[str] = None
    dias: Optional[int] = None


@router.get("/", response_model=EstadoRespaldoOut)
def estado(db: Session = Depends(get_db), _: Usuario = Depends(require_admin)):
    """Cuándo se bajó la última copia (sale de la auditoría)."""
    ult = (db.query(Auditoria).filter(Auditoria.accion == "respaldo.descarga")
           .order_by(Auditoria.fecha.desc()).first())
    if not ult:
        return EstadoRespaldoOut()
    return EstadoRespaldoOut(ultima=ult.fecha, ultima_por=ult.usuario_email,
                             dias=(datetime.now(timezone.utc) - ult.fecha).days)


@router.post("/")
def descargar(
    data: RespaldoRequest, db: Session = Depends(get_db),
    admin: Usuario = Depends(require_admin), cfg: ClienteConfig = Depends(get_cliente),
):
    """Baja toda la base en un zip. Pide de nuevo la contraseña porque el archivo
    contiene todos los datos del negocio."""
    email = admin.email.lower()
    _exigir_no_bloqueado(db, email)
    if not verificar_o_simular(data.password, admin.password_hash):
        _anotar_fallo(db, email, admin, "Copia de seguridad rechazada: contraseña incorrecta")
        raise HTTPException(422, "La contraseña no es correcta")
    zip_ = generar(engine, cfg.id, settings.version)
    registrar_evento(db, "respaldo.descarga", "respaldo", None, "Descarga de una copia completa de la base")
    db.commit()

    def bloques():
        with zip_:
            while b := zip_.read(1024 * 256):
                yield b

    return StreamingResponse(bloques(), media_type="application/zip", headers={
        "Content-Disposition": f'attachment; filename="copia-{cfg.id}-{date.today()}.zip"'})
