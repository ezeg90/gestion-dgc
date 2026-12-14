from datetime import date, datetime
from decimal import Decimal
from typing import Literal, Optional
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field

FormaCobro = Literal["efectivo", "transferencia", "cheque", "tarjeta", "otro"]


class CobroCreate(BaseModel):
    cliente_id:    Optional[UUID] = None   # obligatorio si no se indica pedido
    pedido_id:     Optional[UUID] = None
    monto:         Optional[Decimal] = Field(None, gt=0)  # con pedido: por defecto, lo que falta cobrar
    forma_pago:    FormaCobro
    observaciones: Optional[str] = None


class CobroOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id:            UUID
    cliente_id:    UUID
    pedido_id:     Optional[UUID]
    fecha:         date
    monto:         Decimal
    forma_pago:    FormaCobro
    observaciones: Optional[str]
    created_at:    datetime
