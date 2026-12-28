from datetime import date, datetime, time, timedelta, timezone
from typing import List, Optional

from fastapi import APIRouter, Depends, Query
from sqlalchemy import func
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.dependencies import require_admin
from app.modules.auditoria.model import Auditoria
from app.modules.auditoria.schemas import AlertaOut, AuditoriaOut

router = APIRouter(prefix="/auditoria", tags=["Auditoría"])


@router.get("/", response_model=List[AuditoriaOut])
def listar_auditoria(
    desde: Optional[date] = Query(None, description="Fecha desde (inclusive)"),
    hasta: Optional[date] = Query(None, description="Fecha hasta (inclusive)"),
    usuario_id: Optional[str] = Query(None),
    tipo: Optional[str] = Query(None, description="abm | proceso"),
    accion: Optional[str] = Query(None, description="alta | modificacion | baja | código de proceso"),
    entidad: Optional[str] = Query(None, description="Tabla, por ejemplo pedidos"),
    entidad_id: Optional[str] = Query(None),
    request_id: Optional[str] = Query(None),
    limit: int = Query(100, ge=1, le=1000),
    offset: int = Query(0, ge=0),
    db: Session = Depends(get_db),
    _=Depends(require_admin),
):
    """Consulta del log de auditoría (solo admin). Solo lectura: no hay endpoints de alta, edición ni baja."""
    q = db.query(Auditoria)
    if desde:
        q = q.filter(Auditoria.fecha >= datetime.combine(desde, time.min))
    if hasta:
        q = q.filter(Auditoria.fecha < datetime.combine(hasta + timedelta(days=1), time.min))
    if usuario_id:
        q = q.filter(Auditoria.usuario_id == usuario_id)
    if tipo:
        q = q.filter(Auditoria.tipo == tipo)
    if accion:
        q = q.filter(Auditoria.accion == accion)
    if entidad:
        q = q.filter(Auditoria.entidad == entidad)
    if entidad_id:
        q = q.filter(Auditoria.entidad_id == entidad_id)
    if request_id:
        q = q.filter(Auditoria.request_id == request_id)
    return q.order_by(Auditoria.fecha.desc()).offset(offset).limit(limit).all()


# Qué se considera actividad a mirar: acción -> (nivel, desde cuántas veces, texto)
ALERTAS = {
    "usuario.bloqueo": ("alta", 1, "Ingreso bloqueado por contraseñas mal puestas"),
    "usuario.login_fallido": ("aviso", 10, "Muchos ingresos fallidos"),
    "usuario.reseteo_password": ("aviso", 1, "Contraseña temporal generada"),
    "respaldo.descarga": ("aviso", 1, "Copia completa de la base descargada"),
    "contabilidad.exportar_diario": ("aviso", 10, "Muchas exportaciones del libro diario"),
}


@router.get("/alertas", response_model=List[AlertaOut])
def alertas(
    dias: int = Query(7, ge=1, le=90), db: Session = Depends(get_db), _=Depends(require_admin),
):
    """Actividad que el administrador debería mirar, agrupada por tipo y usuario. Lo grave primero."""
    filas = (
        db.query(Auditoria.accion, Auditoria.usuario_email, func.count(), func.max(Auditoria.fecha))
        .filter(Auditoria.fecha >= datetime.now(timezone.utc) - timedelta(days=dias),
                Auditoria.accion.in_(ALERTAS))
        .group_by(Auditoria.accion, Auditoria.usuario_email).all()
    )
    out = []
    for accion, email, cantidad, ultima in filas:
        nivel, minimo, texto = ALERTAS[accion]
        if cantidad >= minimo:
            out.append(AlertaOut(nivel=nivel, accion=accion, cantidad=cantidad, ultima=ultima,
                                 texto=f"{texto} ({email})" if email else texto))
    return sorted(out, key=lambda a: (a.nivel != "alta", -a.ultima.timestamp()))
