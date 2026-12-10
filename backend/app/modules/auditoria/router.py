from datetime import date, datetime, time, timedelta
from typing import List, Optional

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.dependencies import require_admin
from app.modules.auditoria.model import Auditoria
from app.modules.auditoria.schemas import AuditoriaOut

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
