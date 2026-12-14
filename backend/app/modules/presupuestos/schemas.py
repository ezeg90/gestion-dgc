from uuid import UUID
from typing import Optional, List, Literal
from pydantic import BaseModel, ConfigDict, model_validator
from decimal import Decimal
from datetime import date, datetime

from app.modules.pedidos.schemas import FormaPago

EstadoPresupuesto = Literal["borrador", "enviado", "aprobado", "rechazado", "reemplazado"]
# "aprobado" no se setea por PATCH: se usa POST /{id}/aprobar, que genera el pedido.
# "reemplazado" tampoco: lo pone POST /{id}/nueva-version.
EstadoEditable = Literal["borrador", "enviado", "rechazado"]


class PresupuestoItemIn(BaseModel):
    producto_id:     UUID
    cantidad:        Decimal
    # Si no se manda, se toma de la lista de precios del cliente final.
    # Si se manda, es el precio que decidió el vendedor para este cliente.
    precio_unitario: Optional[Decimal] = None
    observacion:     Optional[str] = None


class PresupuestoItemOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id:              UUID
    producto_id:     UUID
    cantidad:        Decimal
    precio_unitario: Decimal
    subtotal:        Decimal
    observacion:     Optional[str] = None


class _ConItems(BaseModel):
    valido_hasta:  Optional[date] = None
    observaciones: Optional[str] = None
    forma_pago:    FormaPago = "cuenta_corriente"
    items:         List[PresupuestoItemIn]

    @model_validator(mode="after")
    def validar_items(self):
        if not self.items:
            raise ValueError("El presupuesto debe tener al menos un item")
        return self


class PresupuestoCreate(_ConItems):
    cliente_id: UUID


class PresupuestoEditar(_ConItems):
    """Contenido completo de un presupuesto: para editar un borrador o crear una versión nueva."""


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
    numero:        int
    version:       int
    presupuesto_anterior_id: Optional[UUID] = None
    cliente_id:    UUID
    usuario_id:    Optional[UUID]
    estado:        EstadoPresupuesto
    vencido:       bool = False
    fecha:         date
    valido_hasta:  Optional[date]
    forma_pago:    FormaPago
    observaciones: Optional[str]
    total:         Decimal
    pedido_id:     Optional[UUID]
    items:         List[PresupuestoItemOut] = []
    created_at:    datetime
