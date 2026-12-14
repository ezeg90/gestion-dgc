from fastapi import APIRouter, Depends, HTTPException, status, Query
from sqlalchemy.orm import Session
from typing import List, Optional
from decimal import Decimal

from app.core.cliente_config import ClienteConfig, get_cliente
from app.core.database import get_db
from app.core.dependencies import get_current_user
from app.core.auditoria import registrar_evento
from app.modules.pedidos.model import Pedido, PedidoItem
from app.modules.pedidos.schemas import PedidoCreate, PedidoUpdate, PedidoOut, PedidoListOut
from app.modules.clientes.model import Cliente
from app.modules.productos.model import Producto
from app.modules.precios.model import ListaPreciosItem
from app.modules.usuarios.model import Usuario

router = APIRouter(prefix="/pedidos", tags=["Pedidos"])


def resolver_precio(producto_id, lista_precios_id, precio_manual, db):
    """
    Cascada de resolución de precio:
    1. Precio manual enviado en el item
    2. Precio de la lista del cliente
    3. Error si no hay precio disponible
    """
    if precio_manual is not None:
        return precio_manual

    if lista_precios_id:
        item = db.query(ListaPreciosItem).filter(
            ListaPreciosItem.lista_precios_id == lista_precios_id,
            ListaPreciosItem.producto_id == producto_id,
        ).first()
        if item:
            return Decimal(str(item.precio))

    raise HTTPException(
        status_code=422,
        detail=f"No hay precio para el producto {producto_id}. "
               "Asigná una lista de precios al cliente o ingresá el precio manualmente."
    )


@router.get("/", response_model=List[PedidoListOut])
def listar_pedidos(
    cliente_id: Optional[str] = Query(None),
    estado: Optional[str] = Query(None),
    fecha_desde: Optional[str] = Query(None),
    fecha_hasta: Optional[str] = Query(None),
    db: Session = Depends(get_db),
    _: Usuario = Depends(get_current_user),
):
    query = db.query(Pedido)
    if cliente_id:
        query = query.filter(Pedido.cliente_id == cliente_id)
    if estado:
        query = query.filter(Pedido.estado == estado)
    if fecha_desde:
        query = query.filter(Pedido.fecha_pedido >= fecha_desde)
    if fecha_hasta:
        query = query.filter(Pedido.fecha_pedido <= fecha_hasta)
    return query.order_by(Pedido.created_at.desc()).all()


@router.get("/{pedido_id}", response_model=PedidoOut)
def obtener_pedido(
    pedido_id: str,
    db: Session = Depends(get_db),
    _: Usuario = Depends(get_current_user),
):
    pedido = db.query(Pedido).filter(Pedido.id == pedido_id).first()
    if not pedido:
        raise HTTPException(status_code=404, detail="Pedido no encontrado")
    return pedido


@router.post("/", response_model=PedidoOut, status_code=status.HTTP_201_CREATED)
def crear_pedido(
    data: PedidoCreate,
    db: Session = Depends(get_db),
    current_user: Usuario = Depends(get_current_user),
    cfg: ClienteConfig = Depends(get_cliente),
):
    cliente = db.query(Cliente).filter(
        Cliente.id == str(data.cliente_id),
        Cliente.estado == "activo",
    ).first()
    if not cliente:
        raise HTTPException(status_code=404, detail="Cliente no encontrado o inactivo")

    pedido_items = []
    total = Decimal("0")

    for item_data in data.items:
        producto = db.query(Producto).filter(
            Producto.id == str(item_data.producto_id),
            Producto.activo == True,
        ).first()
        if not producto:
            raise HTTPException(
                status_code=404,
                detail=f"Producto {item_data.producto_id} no encontrado o inactivo"
            )
        if producto.tipo not in cfg.tipos_permitidos:
            raise HTTPException(
                status_code=422,
                detail=f"Este sistema vende {cfg.modo_venta}: '{producto.nombre}' no se puede vender",
            )

        precio = resolver_precio(
            producto_id=str(item_data.producto_id),
            lista_precios_id=str(cliente.lista_precios_id) if cliente.lista_precios_id else None,
            precio_manual=item_data.precio_unitario,
            db=db,
        )

        subtotal = Decimal(str(item_data.cantidad)) * precio
        total += subtotal

        # NO pasamos subtotal/subtotal_costo — PostgreSQL los calcula como columnas generadas
        pedido_items.append(PedidoItem(
            producto_id=str(item_data.producto_id),
            cantidad=item_data.cantidad,
            precio_unitario=precio,
            costo_unitario=producto.costo_unitario or Decimal("0"),
            observacion=None,
        ))

    pedido = Pedido(
        cliente_id=str(data.cliente_id),
        usuario_id=str(current_user.id),
        fecha_entrega=data.fecha_entrega,
        observaciones=data.observaciones,
        total=total,
        items=pedido_items,
    )
    db.add(pedido)
    db.flush()
    registrar_evento(
        db, "pedido.alta", "pedidos", pedido.id,
        f"Alta de pedido para {cliente.razon_social} por ${total:,.2f}",
        {"cliente_id": cliente.id, "total": total, "items": len(pedido_items)},
    )
    db.commit()
    db.refresh(pedido)
    return pedido


@router.patch("/{pedido_id}", response_model=PedidoOut)
def actualizar_pedido(
    pedido_id: str,
    data: PedidoUpdate,
    db: Session = Depends(get_db),
    current_user: Usuario = Depends(get_current_user),
    cfg: ClienteConfig = Depends(get_cliente),
):
    pedido = db.query(Pedido).filter(Pedido.id == pedido_id).first()
    if not pedido:
        raise HTTPException(status_code=404, detail="Pedido no encontrado")

    if pedido.estado in ("entregado", "cancelado"):
        raise HTTPException(
            status_code=400,
            detail=f"No se puede modificar un pedido en estado '{pedido.estado}'"
        )

    estado_anterior = pedido.estado
    for field, value in data.model_dump(exclude_unset=True).items():
        setattr(pedido, field, value)

    if pedido.estado != estado_anterior:
        registrar_evento(
            db, "pedido.cambio_estado", "pedidos", pedido.id,
            f"Pedido pasa de '{estado_anterior}' a '{pedido.estado}'",
            {"antes": estado_anterior, "despues": pedido.estado},
        )
        # Sin remitos (por ejemplo, servicios), la deuda nace al entregar o realizar el pedido
        if pedido.estado == "entregado" and not cfg.modulo_activo("remitos"):
            from app.modules.cobros.servicio import registrar_deuda_de_pedidos
            registrar_deuda_de_pedidos(
                db, [pedido], "pedido", pedido.id, "Pedido entregado", current_user.id,
            )
    db.commit()
    db.refresh(pedido)
    return pedido


@router.delete("/{pedido_id}", status_code=status.HTTP_204_NO_CONTENT)
def cancelar_pedido(
    pedido_id: str,
    db: Session = Depends(get_db),
    _: Usuario = Depends(get_current_user),
):
    pedido = db.query(Pedido).filter(Pedido.id == pedido_id).first()
    if not pedido:
        raise HTTPException(status_code=404, detail="Pedido no encontrado")

    if pedido.estado != "pendiente":
        raise HTTPException(
            status_code=400,
            detail=f"Solo se pueden cancelar pedidos pendientes. Estado actual: '{pedido.estado}'"
        )

    pedido.estado = "cancelado"
    registrar_evento(db, "pedido.cancelacion", "pedidos", pedido.id, "Pedido cancelado")
    db.commit()