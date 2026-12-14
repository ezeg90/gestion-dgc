"""Cartera de cheques recibidos (módulo cheques).

Un cheque entra a la cartera al registrar un cobro con forma de pago cheque.
Estados: en_cartera -> depositado -> acreditado | rechazado; en_cartera -> endosado.
Un cheque rechazado vuelve a generar la deuda en la cuenta del cliente.
"""
from datetime import date, timedelta
from typing import List, Optional

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.orm import Session

from app.core.auditoria import registrar_evento
from app.core.database import get_db
from app.core.dependencies import get_current_user
from app.modules.cheques.recibidos_model import ChequeRecibido
from app.modules.cheques.recibidos_schemas import CambioEstadoChequeRecibido, ChequeRecibidoOut
from app.modules.usuarios.model import Usuario

router = APIRouter(prefix="/cheques-recibidos", tags=["Cheques recibidos"])

TRANSICIONES = {
    "en_cartera": {"depositado", "endosado"},
    "depositado": {"acreditado", "rechazado", "en_cartera"},
    "endosado":   {"rechazado", "en_cartera"},
    "rechazado":  set(),
    "acreditado": set(),
}


@router.get("/", response_model=List[ChequeRecibidoOut])
def listar(
    estado: Optional[str] = Query(None),
    cliente_id: Optional[str] = Query(None),
    db: Session = Depends(get_db),
    _: Usuario = Depends(get_current_user),
):
    q = db.query(ChequeRecibido)
    if estado:
        q = q.filter(ChequeRecibido.estado == estado)
    if cliente_id:
        q = q.filter(ChequeRecibido.cliente_id == cliente_id)
    return q.order_by(ChequeRecibido.fecha_pago).all()


@router.get("/alertas")
def alertas(
    dias: int = Query(7, ge=1, le=60),
    db: Session = Depends(get_db),
    _: Usuario = Depends(get_current_user),
):
    """Cheques en cartera para depositar en los próximos días y los que se acercan al límite de 30 días."""
    hoy = date.today()
    en_cartera = db.query(ChequeRecibido).filter(ChequeRecibido.estado == "en_cartera").all()
    para_depositar = [c for c in en_cartera if c.fecha_pago <= hoy + timedelta(days=dias)]
    por_vencer = [c for c in en_cartera if c.fecha_limite_deposito <= hoy + timedelta(days=dias)]
    vencidos = [c for c in en_cartera if c.fecha_limite_deposito < hoy]
    out = lambda lst: [ChequeRecibidoOut.model_validate(c).model_dump(mode="json") for c in lst]  # noqa: E731
    return {
        "para_depositar": out(para_depositar),
        "por_vencer_plazo": out([c for c in por_vencer if c not in vencidos]),
        "plazo_vencido": out(vencidos),
    }


@router.get("/{cheque_id}", response_model=ChequeRecibidoOut)
def obtener(cheque_id: str, db: Session = Depends(get_db), _: Usuario = Depends(get_current_user)):
    cheque = db.query(ChequeRecibido).filter(ChequeRecibido.id == cheque_id).first()
    if not cheque:
        raise HTTPException(status_code=404, detail="Cheque no encontrado")
    return cheque


@router.patch("/{cheque_id}/estado", response_model=ChequeRecibidoOut)
def cambiar_estado(
    cheque_id: str,
    data: CambioEstadoChequeRecibido,
    db: Session = Depends(get_db),
    current_user: Usuario = Depends(get_current_user),
):
    cheque = db.query(ChequeRecibido).filter(ChequeRecibido.id == cheque_id).first()
    if not cheque:
        raise HTTPException(status_code=404, detail="Cheque no encontrado")
    if data.estado not in TRANSICIONES.get(cheque.estado, set()):
        raise HTTPException(
            status_code=400,
            detail=f"Un cheque '{cheque.estado}' no puede pasar a '{data.estado}'",
        )
    anterior = cheque.estado
    if data.estado == "endosado":
        if not data.proveedor_id:
            raise HTTPException(status_code=422, detail="Para endosar indicá el proveedor")
        cheque.proveedor_id = data.proveedor_id
    if data.estado == "depositado":
        cheque.fecha_deposito = data.fecha or date.today()
    if data.estado == "en_cartera":
        cheque.fecha_deposito = None
        cheque.proveedor_id = None
    if data.observaciones:
        cheque.observaciones = ((cheque.observaciones or "") + "\n" + data.observaciones).strip()
    cheque.estado = data.estado

    if data.estado == "rechazado":
        # El cliente vuelve a deber lo que pagó con este cheque
        from app.modules.cobros.servicio import _movimiento
        _movimiento(
            db, cheque.cliente_id, "debito", cheque.monto, "cheque_rechazado", cheque.id,
            f"Cheque rechazado N° {cheque.numero} ({cheque.banco})", current_user.id,
        )

    from app.modules.contabilidad.servicio import asiento_cheque_recibido
    asiento_cheque_recibido(db, cheque, cheque.estado, anterior)
    registrar_evento(
        db, "cheque_recibido.cambio_estado", "cheques_recibidos", cheque.id,
        f"Cheque N° {cheque.numero}: '{anterior}' → '{cheque.estado}'",
        {"antes": anterior, "despues": cheque.estado, "proveedor_id": cheque.proveedor_id},
    )
    db.commit()
    db.refresh(cheque)
    return cheque
