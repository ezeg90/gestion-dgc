from datetime import date, datetime
from decimal import Decimal
from typing import Literal, Optional
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field

EstadoChequeRecibido = Literal["en_cartera", "depositado", "acreditado", "rechazado", "endosado"]


class ChequeRecibidoDatos(BaseModel):
    """Datos del cheque que entrega el cliente al pagar."""
    tipo:          Literal["fisico", "echeq"] = "fisico"
    banco:         str = Field(min_length=1)
    sucursal:      Optional[str] = None
    numero:        str = Field(min_length=1)
    cuit_librador: Optional[str] = None
    librador:      Optional[str] = None
    monto:         Decimal = Field(gt=0)
    fecha_emision: Optional[date] = None
    fecha_pago:    date
    observaciones: Optional[str] = None


class CambioEstadoChequeRecibido(BaseModel):
    estado:         Literal["depositado", "acreditado", "rechazado", "endosado", "en_cartera"]
    fecha:          Optional[date] = None
    proveedor_id:   Optional[UUID] = None   # obligatorio para endosar
    observaciones:  Optional[str] = None


class ChequeRecibidoOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id:             UUID
    tipo:           str
    banco:          str
    sucursal:       Optional[str]
    numero:         str
    cuit_librador:  Optional[str]
    librador:       Optional[str]
    monto:          Decimal
    fecha_emision:  Optional[date]
    fecha_pago:     date
    fecha_limite_deposito: Optional[date]
    cliente_id:     UUID
    cobro_id:       Optional[UUID]
    estado:         EstadoChequeRecibido
    fecha_deposito: Optional[date]
    proveedor_id:   Optional[UUID]
    observaciones:  Optional[str]
    created_at:     datetime
