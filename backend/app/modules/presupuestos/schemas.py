from uuid import UUID
from typing import Optional, List, Literal
from pydantic import BaseModel, ConfigDict, model_validator
from decimal import Decimal
from datetime import date, datetime

from app.modules.pedidos.schemas import FormaPago, PedidoItemCreate

EstadoPresupuesto = Literal["borrador", "enviado", "aprobado", "rechazado"]
# "aprobado" no se setea por PATCH: se usa POST /{id}/aprobar, que genera el pedido
EstadoEditable = Literal["borrador", "enviado", "rechazado"]


class PresupuestoItemOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id:              UUID
    producto_id:     UUID
    cantidad:        Decimal
    precio_unitario: Decimal
    subtotal:        Decimal
    observacion:     Optional[str] = None


class PresupuestoCreate(BaseModel):
    cliente_id:    UUID
    valido_hasta:  Optional[date] = None
    observaciones: Optional[str] = None
    forma_pago:    FormaPago = "cuenta_corriente"
    items:         List[PedidoItemCreate]

    @model_validator(mode="after")
    def validar_items(self):
        if not self.items:
            raise ValueError("El presupuesto debe tener al menos un item")
        return self


class PresupuestoUpdate(BaseModel):
    estado:        Optional[EstadoEditable] = None
    valido_hasta:  Optional[date] = None
    observaciones: Optional[str] = None
    forma_pago:    Optional[FormaPago] = None


class AprobarPresupuesto(BaseModel):
    fecha_entrega: Optional[date] = None


class PresupuestoOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id:            UUID
    cliente_id:    UUID
    usuario_id:    Optional[UUID]
    estado:        EstadoPresupuesto
    fecha:         date
    valido_hasta:  Optional[date]
    forma_pago:    FormaPago
    observaciones: Optional[str]
    total:         Decimal
    pedido_id:     Optional[UUID]
    items:         List[PresupuestoItemOut] = []
    created_at:    datetime
