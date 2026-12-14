"""Presupuestos (módulo opcional por cliente).

Flujo acordado con Eze (Etapa 1):
- Se crea en "borrador". Cada ítem trae el precio de la lista de precios del
  cliente final, y el vendedor lo puede cambiar.
- La validez (valido_hasta) sale de config_negocio.validez_presupuesto_dias
  (15 días por defecto) y se imprime al pie.
- Mientras está en borrador se edita en el lugar (PUT). Después de enviado,
  cada cambio es una versión nueva (POST /{id}/nueva-version): la anterior
  queda "reemplazado" y se puede consultar.
- La aprobación es siempre total, sobre la última versión, y genera el pedido
  con los mismos ítems y precios. No hay aprobación parcial.
- Pasada la fecha de validez queda vencido: no se aprueba; se hace una versión
  nueva con los precios del día.
"""
from datetime import date, timedelta
from decimal import Decimal
from typing import List, Optional

from fastapi import APIRouter, Body, Depends, HTTPException, Query, status
from sqlalchemy import func
from sqlalchemy.orm import Session

from app.core.auditoria import registrar_evento
from app.core.cliente_config import ClienteConfig, get_cliente
from app.core.database import get_db
from app.core.dependencies import get_current_user
from app.modules.clientes.model import Cliente
from app.modules.config_negocio.model import ConfigNegocio
from app.modules.pedidos.model import Pedido, PedidoItem
from app.modules.pedidos.router import resolver_precio
from app.modules.presupuestos.model import Presupuesto, PresupuestoItem
from app.modules.presupuestos.schemas import (
    AprobarPresupuesto, PresupuestoCreate, PresupuestoEditar, PresupuestoItemIn,
    PresupuestoOut, PresupuestoUpdate,
)
from app.modules.productos.model import Producto
from app.modules.productos.router import _validar_tipo_permitido
from app.modules.usuarios.model import Usuario

router = APIRouter(prefix="/presupuestos", tags=["Presupuestos"])

VALIDEZ_POR_DEFECTO = 15


def _obtener(db: Session, presupuesto_id: str) -> Presupuesto:
    presupuesto = db.query(Presupuesto).filter(Presupuesto.id == presupuesto_id).first()
    if not presupuesto:
        raise HTTPException(status_code=404, detail="Presupuesto no encontrado")
    return presupuesto


def _validez_dias(db: Session) -> int:
    config = db.query(ConfigNegocio).filter(ConfigNegocio.id == 1).first()
    return (config.validez_presupuesto_dias if config else None) or VALIDEZ_POR_DEFECTO


def _armar_items(
    db: Session, cliente: Cliente, items_in: List[PresupuestoItemIn], cfg: ClienteConfig,
):
    """Resuelve el precio de cada ítem (manual o de la lista del cliente) y calcula el total."""
    items, total = [], Decimal("0")
    for item in items_in:
        producto = db.query(Producto).filter(
            Producto.id == str(item.producto_id), Producto.activo == True,  # noqa: E712
        ).first()
        if not producto:
            raise HTTPException(status_code=404, detail=f"Producto {item.producto_id} no encontrado o inactivo")
        _validar_tipo_permitido(producto.tipo, cfg)
        if item.cantidad <= 0:
            raise HTTPException(status_code=422, detail="La cantidad debe ser mayor a cero")
        if item.precio_unitario is not None and item.precio_unitario < 0:
            raise HTTPException(status_code=422, detail="El precio no puede ser negativo")
        precio = resolver_precio(
            producto_id=str(item.producto_id),
            lista_precios_id=str(cliente.lista_precios_id) if cliente.lista_precios_id else None,
            precio_manual=item.precio_unitario,
            db=db,
        )
        total += Decimal(str(item.cantidad)) * Decimal(str(precio))
        items.append(PresupuestoItem(
            producto_id=str(item.producto_id), cantidad=item.cantidad,
            precio_unitario=precio, observacion=item.observacion,
        ))
    return items, total


def _cliente_activo(db: Session, cliente_id) -> Cliente:
    cliente = db.query(Cliente).filter(
        Cliente.id == str(cliente_id), Cliente.estado == "activo",
    ).first()
    if not cliente:
        raise HTTPException(status_code=404, detail="Cliente no encontrado o inactivo")
    return cliente


@router.get("/", response_model=List[PresupuestoOut])
def listar_presupuestos(
    cliente_id: Optional[str] = Query(None),
    estado: Optional[str] = Query(None),
    todas_las_versiones: bool = Query(False, description="Incluir versiones reemplazadas"),
    db: Session = Depends(get_db),
    _: Usuario = Depends(get_current_user),
):
    query = db.query(Presupuesto)
    if cliente_id:
        query = query.filter(Presupuesto.cliente_id == cliente_id)
    if estado:
        query = query.filter(Presupuesto.estado == estado)
    elif not todas_las_versiones:
        query = query.filter(Presupuesto.estado != "reemplazado")
    return query.order_by(Presupuesto.numero.desc(), Presupuesto.version.desc()).all()


@router.get("/{presupuesto_id}", response_model=PresupuestoOut)
def obtener_presupuesto(
    presupuesto_id: str,
    db: Session = Depends(get_db),
    _: Usuario = Depends(get_current_user),
):
    return _obtener(db, presupuesto_id)


@router.get("/{presupuesto_id}/versiones", response_model=List[PresupuestoOut])
def listar_versiones(
    presupuesto_id: str,
    db: Session = Depends(get_db),
    _: Usuario = Depends(get_current_user),
):
    """Todas las versiones del mismo presupuesto, de la primera a la última."""
    presupuesto = _obtener(db, presupuesto_id)
    return (
        db.query(Presupuesto)
        .filter(Presupuesto.numero == presupuesto.numero)
        .order_by(Presupuesto.version)
        .all()
    )


@router.post("/", response_model=PresupuestoOut, status_code=status.HTTP_201_CREATED)
def crear_presupuesto(
    data: PresupuestoCreate,
    db: Session = Depends(get_db),
    current_user: Usuario = Depends(get_current_user),
    cfg: ClienteConfig = Depends(get_cliente),
):
    cliente = _cliente_activo(db, data.cliente_id)
    items, total = _armar_items(db, cliente, data.items, cfg)
    numero = (db.query(func.max(Presupuesto.numero)).scalar() or 0) + 1

    presupuesto = Presupuesto(
        numero=numero,
        version=1,
        cliente_id=str(data.cliente_id),
        usuario_id=str(current_user.id),
        valido_hasta=data.valido_hasta or date.today() + timedelta(days=_validez_dias(db)),
        forma_pago=data.forma_pago,
        observaciones=data.observaciones,
        total=total,
        items=items,
    )
    db.add(presupuesto)
    db.commit()
    db.refresh(presupuesto)
    return presupuesto


@router.put("/{presupuesto_id}", response_model=PresupuestoOut)
def editar_borrador(
    presupuesto_id: str,
    data: PresupuestoEditar,
    db: Session = Depends(get_db),
    _: Usuario = Depends(get_current_user),
    cfg: ClienteConfig = Depends(get_cliente),
):
    """Reemplaza ítems y datos de un presupuesto en borrador (todavía no se mandó)."""
    presupuesto = _obtener(db, presupuesto_id)
    if presupuesto.estado != "borrador":
        raise HTTPException(
            status_code=400,
            detail="Solo se edita en el lugar un borrador. Para cambiar uno enviado, creá una versión nueva.",
        )
    cliente = _cliente_activo(db, presupuesto.cliente_id)
    items, total = _armar_items(db, cliente, data.items, cfg)
    presupuesto.items = items
    presupuesto.total = total
    presupuesto.forma_pago = data.forma_pago
    presupuesto.observaciones = data.observaciones
    if data.valido_hasta:
        presupuesto.valido_hasta = data.valido_hasta
    db.commit()
    db.refresh(presupuesto)
    return presupuesto


@router.post("/{presupuesto_id}/nueva-version", response_model=PresupuestoOut,
             status_code=status.HTTP_201_CREATED)
def nueva_version(
    presupuesto_id: str,
    data: PresupuestoEditar,
    db: Session = Depends(get_db),
    current_user: Usuario = Depends(get_current_user),
    cfg: ClienteConfig = Depends(get_cliente),
):
    """Crea la versión siguiente con los cambios; la actual queda como "reemplazado"."""
    anterior = _obtener(db, presupuesto_id)
    if anterior.estado not in ("borrador", "enviado", "rechazado"):
        raise HTTPException(
            status_code=400,
            detail=f"No se puede versionar un presupuesto en estado '{anterior.estado}'",
        )
    cliente = _cliente_activo(db, anterior.cliente_id)
    items, total = _armar_items(db, cliente, data.items, cfg)
    ultima = db.query(func.max(Presupuesto.version)).filter(
        Presupuesto.numero == anterior.numero,
    ).scalar() or anterior.version

    nueva = Presupuesto(
        numero=anterior.numero,
        version=ultima + 1,
        presupuesto_anterior_id=anterior.id,
        cliente_id=anterior.cliente_id,
        usuario_id=str(current_user.id),
        valido_hasta=data.valido_hasta or date.today() + timedelta(days=_validez_dias(db)),
        forma_pago=data.forma_pago,
        observaciones=data.observaciones,
        total=total,
        items=items,
    )
    anterior.estado = "reemplazado"
    db.add(nueva)
    db.flush()
    registrar_evento(
        db, "presupuesto.nueva_version", "presupuestos", nueva.id,
        f"Presupuesto N° {nueva.numero}: versión {nueva.version}",
        {"numero": nueva.numero, "version": nueva.version, "anterior_id": anterior.id},
    )
    db.commit()
    db.refresh(nueva)
    return nueva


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
    if presupuesto.estado == "reemplazado":
        raise HTTPException(status_code=400, detail="Esta versión fue reemplazada por una más nueva")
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
    """Aprueba el presupuesto completo y genera el pedido con los mismos ítems y precios."""
    presupuesto = _obtener(db, presupuesto_id)
    if presupuesto.estado not in ("borrador", "enviado"):
        raise HTTPException(
            status_code=400,
            detail=f"Solo se aprueban presupuestos en borrador o enviados. Estado actual: '{presupuesto.estado}'",
        )
    if presupuesto.vencido:
        raise HTTPException(
            status_code=400,
            detail="El presupuesto está vencido. Creá una versión nueva con los precios del día.",
        )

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
    registrar_evento(
        db, "presupuesto.aprobacion", "presupuestos", presupuesto.id,
        f"Presupuesto N° {presupuesto.numero} v{presupuesto.version} aprobado: genera pedido",
        {"pedido_id": pedido.id, "total": presupuesto.total},
    )
    db.commit()
    db.refresh(presupuesto)
    return presupuesto
