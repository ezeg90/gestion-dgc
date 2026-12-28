from datetime import datetime
from typing import Any, Optional
from uuid import UUID

from pydantic import BaseModel


class AuditoriaOut(BaseModel):
    id: UUID
    fecha: datetime
    usuario_id: Optional[UUID] = None
    usuario_email: Optional[str] = None
    tipo: str
    accion: str
    entidad: str
    entidad_id: Optional[str] = None
    descripcion: Optional[str] = None
    cambios: Optional[Any] = None
    request_id: Optional[str] = None
    ip: Optional[str] = None
    metodo: Optional[str] = None
    ruta: Optional[str] = None

    model_config = {"from_attributes": True}


class AlertaOut(BaseModel):
    nivel: str  # "alta": conviene mirarla ya · "aviso": conviene saberlo
    accion: str
    texto: str
    cantidad: int
    ultima: datetime
