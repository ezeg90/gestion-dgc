"""Presupuestos (módulo opcional por cliente).

Flujo: se crea en "borrador", se puede pasar a "enviado" o "rechazado", y al
aprobarlo (POST /{id}/aprobar) se genera el pedido con los mismos ítems y
precios. Un presupuesto aprobado no se puede modificar.
"""
from datetime import date
from decimal import Decimal
from typing import List, Optional

from fastapi import APIRouter, Body, Depends, HTTPException, Query, status
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.dependencies import get_current_user
from app.modules.clientes.model import Cliente
from app.modules.pedidos.model import Pedido, PedidoItem
from app.modules.pedidos.router import resolver_precio
from app.modules.presupuestos.model import Presupuesto, PresupuestoItem
from app.modules.presupuestos.schemas import (
    AprobarPresupuesto, PresupuestoCreate, PresupuestoOut, PresupuestoUpdate,
)
from app.modules.productos.model import Producto
from app.modules.usuarios.model import Usuario

router = APIRouter(prefix="/presupuestos", tags=["Presupuestos"])


def _obtener(db: Session, presupuesto_id: str) -> Presupuesto:
    presupuesto = db.query(Presupuesto).filter(Presupuesto.id == presupuesto_id).first()
    if not presupuesto:
        raise HTTPException(status_code=404, detail="Presupuesto no encontrado")
    return presupuesto


@router.get("/", response_model=List[PresupuestoOut])
def listar_presupuestos(
    cliente_id: Optional[str] = Query(None),
    estado: Optional[str] = Query(None),
    db: Session = Depends(get_db),
    _: Usuario = Depends(get_current_user),
):
    query = db.query(Presupuesto)
    if cliente_id:
        query = query.filter(Presupuesto.cliente_id == cliente_id)
    if estado:
        query = query.filter(Presupuesto.estado == estado)
    return query.order_by(Presupuesto.created_at.desc()).all()


@router.get("/{presupuesto_id}", response_model=PresupuestoOut)
def obtener_presupuesto(
    presupuesto_id: str,
    db: Session = Depends(get_db),
    _: Usuario = Depends(get_current_user),
):
    return _obtener(db, presupuesto_id)


@router.post("/", response_model=PresupuestoOut, status_code=status.HTTP_201_CREATED)
def crear_presupuesto(
    data: PresupuestoCreate,
    db: Session = Depends(get_db),
    current_user: Usuario = Depends(get_current_user),
):
    cliente = db.query(Cliente).filter(
        Cliente.id == str(data.cliente_id), Cliente.estado == "activo",
    ).first()
    if not cliente:
        raise HTTPException(status_code=404, detail="Cliente no encontrado o inactivo")

    items, total = [], Decimal("0")
    for item in data.items:
        producto = db.query(Producto).filter(
            Producto.id == str(item.producto_id), Producto.activo == True,  # noqa: E712
        ).first()
        if not producto:
            raise HTTPException(status_code=404, detail=f"Producto {item.producto_id} no encontrado o inactivo")
        precio = resolver_precio(
            producto_id=str(item.producto_id),
            lista_precios_id=str(cliente.lista_precios_id) if cliente.lista_precios_id else None,
            precio_manual=item.precio_unitario,
            db=db,
        )
        total += Decimal(str(item.cantidad)) * precio
        items.append(PresupuestoItem(
            producto_id=str(item.producto_id), cantidad=item.cantidad, precio_unitario=precio,
        ))

    presupuesto = Presupuesto(
        cliente_id=str(data.cliente_id),
        usuario_id=str(current_user.id),
        valido_hasta=data.valido_hasta,
        forma_pago=data.forma_pago,
        observaciones=data.observaciones,
        total=total,
        items=items,
    )
    db.add(presupuesto)
    db.commit()
    db.refresh(presupuesto)
    return presupuesto


@router.patch("/{presupuesto_id}", response_model=PresupuestoOut)
def actualizar_presupuesto(
    presupuesto_id: str,
    data: PresupuestoUpdate,
    db: Session = Depends(get_db),
    _: Usuario = Depends(get_current_user),
):
    presupuesto = _obtener(db, presupuesto_id)
    if presupuesto.estado == "aprobado":
        raise HTTPException(status_code=400, detail="Un presupuesto aprobado no se puede modificar")
    for field, value in data.model_dump(exclude_unset=True).items():
        setattr(presupuesto, field, value)
    db.commit()
    db.refresh(presupuesto)
    return presupuesto


@router.post("/{presupuesto_id}/aprobar", response_model=PresupuestoOut)
def aprobar_presupuesto(
    presupuesto_id: str,
    data: AprobarPresupuesto = Body(default_factory=AprobarPresupuesto),
    db: Session = Depends(get_db),
    current_user: Usuario = Depends(get_current_user),
):
    """Aprueba el presupuesto y genera el pedido con los mismos ítems y precios."""
    presupuesto = _obtener(db, presupuesto_id)
    if presupuesto.estado not in ("borrador", "enviado"):
        raise HTTPException(
            status_code=400,
            detail=f"Solo se aprueban presupuestos en borrador o enviados. Estado actual: '{presupuesto.estado}'",
        )
    if presupuesto.valido_hasta and presupuesto.valido_hasta < date.today():
        raise HTTPException(status_code=400, detail="El presupuesto está vencido")

    pedido_items = []
    for item in presupuesto.items:
        producto = db.query(Producto).filter(Producto.id == item.producto_id).first()
        pedido_items.append(PedidoItem(
            producto_id=item.producto_id,
            cantidad=item.cantidad,
            precio_unitario=item.precio_unitario,
            costo_unitario=(producto.costo_unitario if producto else None) or Decimal("0"),
            observacion=item.observacion,
        ))

    pedido = Pedido(
        cliente_id=presupuesto.cliente_id,
        usuario_id=current_user.id,
        forma_pago=presupuesto.forma_pago,
        fecha_entrega=data.fecha_entrega,
        observaciones=presupuesto.observaciones,
        total=presupuesto.total,
        items=pedido_items,
    )
    db.add(pedido)
    db.flush()
    presupuesto.estado = "aprobado"
    presupuesto.pedido_id = pedido.id
    db.commit()
    db.refresh(presupuesto)
    return presupuesto
