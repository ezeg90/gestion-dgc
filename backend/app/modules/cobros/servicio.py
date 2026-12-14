"""Deuda y cobros de clientes finales: un solo lugar para mover la cuenta corriente.

Reglas del MVP (Etapa 1):
- La deuda de un pedido nace una sola vez (pedidos.deuda_registrada):
  * al emitir su remito, si el cliente usa remitos;
  * al marcarlo entregado, si no usa remitos (servicios);
  * al cobrarlo, si se cobra antes (venta de contado).
- Todo cobro registra su forma de pago y baja la deuda del cliente.
- La cuenta corriente existe siempre por dentro; el módulo cuentas_corrientes
  solo agrega sus pantallas (saldos, límite de crédito, deudores).
"""
from decimal import Decimal
from typing import Iterable, Optional

from sqlalchemy.orm import Session

from app.core.auditoria import registrar_evento
from app.modules.cobros.model import Cobro
from app.modules.cuentas_corrientes.model import CuentaCorriente, MovimientoCuentaCorriente


def cuenta_de(db: Session, cliente_id) -> CuentaCorriente:
    cc = db.query(CuentaCorriente).filter(CuentaCorriente.cliente_id == str(cliente_id)).first()
    if not cc:
        cc = CuentaCorriente(cliente_id=str(cliente_id))
        db.add(cc)
        db.flush()
    return cc


def recalcular_saldo(cuenta: CuentaCorriente, db: Session) -> None:
    db.flush()
    movs = db.query(MovimientoCuentaCorriente).filter(
        MovimientoCuentaCorriente.cuenta_corriente_id == cuenta.id
    ).all()
    cuenta.saldo_actual = sum(
        (Decimal(str(m.monto)) if m.tipo == "debito" else -Decimal(str(m.monto)) for m in movs),
        Decimal("0"),
    )
    db.add(cuenta)


def _movimiento(db, cliente_id, tipo, monto, referencia_tipo, referencia_id, descripcion, usuario_id):
    cc = cuenta_de(db, cliente_id)
    mov = MovimientoCuentaCorriente(
        cuenta_corriente_id=cc.id, tipo=tipo, monto=monto,
        referencia_tipo=referencia_tipo, referencia_id=referencia_id,
        descripcion=descripcion, usuario_id=str(usuario_id) if usuario_id else None,
    )
    db.add(mov)
    db.flush()
    recalcular_saldo(cc, db)
    return cc, mov


def total_pedido(pedido) -> Decimal:
    return sum((Decimal(str(i.cantidad)) * Decimal(str(i.precio_unitario)) for i in pedido.items), Decimal("0"))


def registrar_deuda_de_pedidos(
    db: Session, pedidos: Iterable, referencia_tipo: str, referencia_id, descripcion: str, usuario_id=None,
) -> Optional[MovimientoCuentaCorriente]:
    """Débito por los pedidos que todavía no generaron deuda. Devuelve el movimiento o None."""
    pendientes = [p for p in pedidos if not p.deuda_registrada]
    if not pendientes:
        return None
    total = sum((total_pedido(p) for p in pendientes), Decimal("0"))
    for p in pendientes:
        p.deuda_registrada = True
    if total <= 0:
        return None
    cliente_id = pendientes[0].cliente_id
    cc, mov = _movimiento(db, cliente_id, "debito", total, referencia_tipo, referencia_id, descripcion, usuario_id)
    from app.modules.contabilidad.servicio import asiento_venta
    asiento_venta(db, pendientes, descripcion, referencia_tipo, referencia_id)
    registrar_evento(
        db, f"cuenta_corriente.debito_{referencia_tipo}", "cuentas_corrientes", cc.id,
        f"{descripcion}: ${total:,.2f}",
        {"referencia_tipo": referencia_tipo, "referencia_id": referencia_id,
         "pedido_ids": [p.id for p in pendientes], "monto": total},
    )
    return mov


def revertir_deuda(db: Session, pedidos: Iterable, referencia_tipo: str, referencia_id, descripcion: str, usuario_id=None):
    """Anula la deuda de un comprobante (p. ej. remito anulado) y libera sus pedidos."""
    debitos = db.query(MovimientoCuentaCorriente).filter(
        MovimientoCuentaCorriente.referencia_tipo == referencia_tipo,
        MovimientoCuentaCorriente.referencia_id == str(referencia_id),
        MovimientoCuentaCorriente.tipo == "debito",
    ).all()
    monto = sum((Decimal(str(m.monto)) for m in debitos), Decimal("0"))
    for p in pedidos:
        p.deuda_registrada = False
    if monto > 0:
        cliente_id = next(iter(pedidos)).cliente_id
        _movimiento(db, cliente_id, "credito", monto, "anulacion", referencia_id, descripcion, usuario_id)
        from app.modules.contabilidad.servicio import contraasiento
        contraasiento(db, referencia_tipo, referencia_id, descripcion)


def validar_cheque(forma_pago: str, cheque, cfg) -> bool:
    """True si el cobro lleva cheque a la cartera (forma cheque y módulo cheques activo)."""
    from fastapi import HTTPException
    cartera = forma_pago == "cheque" and cfg.modulo_activo("cheques")
    if cartera and cheque is None:
        raise HTTPException(status_code=422, detail="Cargá los datos del cheque: entra a la cartera de cheques")
    if not cartera and cheque is not None:
        raise HTTPException(status_code=422, detail="Los datos de cheque van solo con forma de pago cheque")
    return cartera


def registrar_cobro(
    db: Session, cliente_id, monto: Decimal, forma_pago: str, usuario_id=None,
    pedido=None, observaciones: Optional[str] = None, cheque=None,
) -> Cobro:
    """Registra el cobro y baja la deuda. Si es de un pedido sin deuda todavía, la genera primero."""
    if pedido is not None and not pedido.deuda_registrada:
        registrar_deuda_de_pedidos(
            db, [pedido], "pedido", pedido.id, "Venta de contado", usuario_id,
        )
    descripcion = f"Cobro en {forma_pago}" + (f" — {observaciones}" if observaciones else "")
    cc, mov = _movimiento(db, cliente_id, "credito", monto, "cobro", None, descripcion, usuario_id)
    cobro = Cobro(
        cliente_id=str(cliente_id), pedido_id=pedido.id if pedido is not None else None,
        monto=monto, forma_pago=forma_pago, observaciones=observaciones,
        movimiento_id=mov.id, usuario_id=str(usuario_id) if usuario_id else None,
    )
    db.add(cobro)
    db.flush()
    mov.referencia_id = cobro.id
    from app.modules.contabilidad.servicio import asiento_cobro
    asiento_cobro(db, cobro)
    registrar_evento(
        db, "cobro.alta", "cobros", cobro.id,
        f"Cobro de ${monto:,.2f} en {forma_pago}",
        {"cliente_id": cliente_id, "pedido_id": cobro.pedido_id, "monto": monto, "forma_pago": forma_pago},
    )
    if cheque is not None:
        from app.modules.cheques.recibidos_model import ChequeRecibido
        ch = ChequeRecibido(**cheque.model_dump(), cliente_id=str(cliente_id), cobro_id=cobro.id)
        db.add(ch)
        db.flush()
        registrar_evento(
            db, "cheque_recibido.alta", "cheques_recibidos", ch.id,
            f"Cheque N° {ch.numero} ({ch.banco}) en cartera por ${ch.monto:,.2f}",
            {"cobro_id": cobro.id, "cliente_id": cliente_id},
        )
    return cobro
