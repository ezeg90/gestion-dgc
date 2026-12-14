"""Cobros (núcleo: siempre activo, haya o no cuenta corriente)."""
from decimal import Decimal
from typing import List, Optional

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy.orm import Session

from app.core.cliente_config import ClienteConfig, get_cliente
from app.core.database import get_db
from app.core.dependencies import get_current_user
from app.modules.clientes.model import Cliente
from app.modules.cobros.model import Cobro
from app.modules.cobros.schemas import CobroCreate, CobroOut
from app.modules.cobros.servicio import registrar_cobro, total_pedido, validar_cheque
from app.modules.pedidos.model import Pedido
from app.modules.usuarios.model import Usuario

router = APIRouter(prefix="/cobros", tags=["Cobros"])


@router.get("/", response_model=List[CobroOut])
def listar_cobros(
    cliente_id: Optional[str] = Query(None),
    pedido_id: Optional[str] = Query(None),
    db: Session = Depends(get_db),
    _: Usuario = Depends(get_current_user),
):
    q = db.query(Cobro)
    if cliente_id:
        q = q.filter(Cobro.cliente_id == cliente_id)
    if pedido_id:
        q = q.filter(Cobro.pedido_id == pedido_id)
    return q.order_by(Cobro.created_at.desc()).all()


@router.post("/", response_model=CobroOut, status_code=status.HTTP_201_CREATED)
def crear_cobro(
    data: CobroCreate,
    db: Session = Depends(get_db),
    current_user: Usuario = Depends(get_current_user),
    cfg: ClienteConfig = Depends(get_cliente),
):
    cartera = validar_cheque(data.forma_pago, data.cheque, cfg)
    if cartera and data.monto is None:
        data.monto = data.cheque.monto
    if cartera and data.monto != data.cheque.monto:
        raise HTTPException(status_code=422, detail="El monto del cobro debe ser igual al del cheque")
    pedido = None
    if data.pedido_id:
        pedido = db.query(Pedido).filter(Pedido.id == str(data.pedido_id)).first()
        if not pedido:
            raise HTTPException(status_code=404, detail="Pedido no encontrado")
        if pedido.estado in ("cancelado", "no_entregado"):
            raise HTTPException(status_code=400, detail=f"No se cobra un pedido '{pedido.estado}'")
        if data.cliente_id and str(data.cliente_id) != str(pedido.cliente_id):
            raise HTTPException(status_code=400, detail="El pedido es de otro cliente")
        cliente_id = pedido.cliente_id
        falta = total_pedido(pedido) - pedido.cobrado
        monto = data.monto if data.monto is not None else falta
        if monto <= 0:
            raise HTTPException(status_code=400, detail="El pedido ya está cobrado")
        if monto > falta:
            raise HTTPException(status_code=400, detail=f"El cobro supera lo que falta cobrar del pedido (${falta:,.2f})")
    else:
        if not data.cliente_id or data.monto is None:
            raise HTTPException(status_code=422, detail="Indicá el pedido, o el cliente y el monto")
        if not db.query(Cliente).filter(Cliente.id == str(data.cliente_id)).first():
            raise HTTPException(status_code=404, detail="Cliente no encontrado")
        cliente_id, monto = data.cliente_id, data.monto

    cobro = registrar_cobro(
        db, cliente_id, Decimal(str(monto)), data.forma_pago,
        usuario_id=current_user.id, pedido=pedido, observaciones=data.observaciones,
        cheque=data.cheque if cartera else None,
    )
    db.commit()
    db.refresh(cobro)
    return cobro
