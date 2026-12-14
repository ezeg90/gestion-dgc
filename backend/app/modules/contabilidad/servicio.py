"""Asientos automáticos. Toda operación que mueve plata o deuda deja su asiento en el libro diario.

Las funciones se llaman dentro de la misma transacción que la operación de origen.
"""
from collections import defaultdict
from datetime import date
from decimal import Decimal
from typing import Iterable, List, Optional, Tuple

from sqlalchemy import func
from sqlalchemy.orm import Session

from app.modules.contabilidad import plan
from app.modules.contabilidad.model import Asiento, AsientoLinea

Linea = Tuple[str, Decimal, Decimal]   # (cuenta, debe, haber)
CERO = Decimal("0")


def _d(v) -> Decimal:
    return Decimal(str(v)).quantize(Decimal("0.01"))


def asentar(db: Session, descripcion: str, lineas: List[Linea], origen_tipo: Optional[str] = None,
            origen_id=None, fecha: Optional[date] = None) -> Optional[Asiento]:
    lineas = [(c, _d(d), _d(h)) for c, d, h in lineas if _d(d) > 0 or _d(h) > 0]
    if not lineas:
        return None
    debe = sum((d for _, d, _ in lineas), CERO)
    haber = sum((h for _, _, h in lineas), CERO)
    if debe != haber:
        raise ValueError(f"Asiento desbalanceado: debe {debe} ≠ haber {haber} ({descripcion})")
    numero = (db.query(func.max(Asiento.numero)).scalar() or 0) + 1
    asiento = Asiento(
        numero=numero, fecha=fecha or date.today(), descripcion=descripcion,
        origen_tipo=origen_tipo, origen_id=origen_id,
        lineas=[AsientoLinea(cuenta_codigo=c, debe=d, haber=h, orden=i) for i, (c, d, h) in enumerate(lineas)],
    )
    db.add(asiento)
    db.flush()
    return asiento


def contraasiento(db: Session, origen_tipo: str, origen_id, descripcion: str) -> None:
    """Revierte (debe ↔ haber) los asientos de un origen, p. ej. un gasto o un remito anulado."""
    asientos = db.query(Asiento).filter(
        Asiento.origen_tipo == origen_tipo, Asiento.origen_id == origen_id,
    ).all()
    for a in asientos:
        asentar(db, descripcion, [(l.cuenta_codigo, l.haber, l.debe) for l in a.lineas],
                f"{origen_tipo}_reverso", origen_id)


# ── Ventas y cobros ─────────────────────────────────────────────

def asiento_venta(db: Session, pedidos: Iterable, descripcion: str, origen_tipo: str, origen_id) -> None:
    """Deudores por ventas a Ventas de productos / Ventas de servicios, según el tipo de cada artículo."""
    from app.modules.productos.model import Producto
    por_cuenta = defaultdict(lambda: CERO)
    for p in pedidos:
        for i in p.items:
            prod = db.query(Producto).filter(Producto.id == i.producto_id).first()
            cuenta = plan.VENTAS_SERVICIOS if prod and prod.tipo == "servicio" else plan.VENTAS_PRODUCTOS
            por_cuenta[cuenta] += _d(Decimal(str(i.cantidad)) * Decimal(str(i.precio_unitario)))
    total = sum(por_cuenta.values(), CERO)
    asentar(db, descripcion,
            [(plan.DEUDORES, total, CERO)] + [(c, CERO, v) for c, v in sorted(por_cuenta.items())],
            origen_tipo, origen_id)


def asiento_cobro(db: Session, cobro) -> None:
    cuenta = plan.CUENTA_COBRO.get(cobro.forma_pago, plan.CAJA)
    asentar(db, f"Cobro en {cobro.forma_pago}",
            [(cuenta, cobro.monto, CERO), (plan.DEUDORES, CERO, cobro.monto)], "cobro", cobro.id)


def asiento_cheque_recibido(db: Session, cheque, estado: str, anterior: str) -> None:
    m = cheque.monto
    if estado == "acreditado":
        lineas, desc = [(plan.BANCO, m, CERO), (plan.VALORES, CERO, m)], "Cheque acreditado"
    elif estado == "endosado":
        lineas, desc = [(plan.PROVEEDORES, m, CERO), (plan.VALORES, CERO, m)], "Cheque endosado a proveedor"
    elif estado == "rechazado" and anterior == "endosado":
        lineas, desc = [(plan.DEUDORES, m, CERO), (plan.PROVEEDORES, CERO, m)], "Cheque endosado rechazado"
    elif estado == "rechazado":
        lineas, desc = [(plan.DEUDORES, m, CERO), (plan.VALORES, CERO, m)], "Cheque rechazado"
    elif estado == "en_cartera" and anterior == "endosado":
        lineas, desc = [(plan.VALORES, m, CERO), (plan.PROVEEDORES, CERO, m)], "Endoso anulado"
    else:
        return  # depositar no cambia de cuenta: sigue en Valores a depositar hasta acreditarse
    asentar(db, f"{desc} N° {cheque.numero} ({cheque.banco})", lineas, "cheque_recibido", cheque.id)


# ── Gastos ──────────────────────────────────────────────────────

def _valor(v) -> str:
    return getattr(v, "value", v)


def asiento_gasto(db: Session, gasto) -> None:
    cuenta = plan.CUENTA_GASTO.get(_valor(gasto.categoria), "5.2.06")
    asentar(db, f"Gasto: {gasto.concepto}",
            [(cuenta, gasto.monto, CERO), (plan.PROVEEDORES, CERO, gasto.monto)],
            "gasto", gasto.id, fecha=gasto.fecha)


def asiento_pago_gasto(db: Session, gasto) -> None:
    cuenta = plan.CUENTA_PAGO_GASTO.get(_valor(gasto.forma_pago))
    if not cuenta:
        return  # cuenta corriente del proveedor: queda como deuda con el proveedor
    asentar(db, f"Pago de gasto: {gasto.concepto}",
            [(plan.PROVEEDORES, gasto.monto, CERO), (cuenta, CERO, gasto.monto)], "gasto", gasto.id)


def asiento_cheque_emitido_debitado(db: Session, cheque) -> None:
    asentar(db, f"Cheque emitido debitado N° {cheque.numero}",
            [(plan.CHEQUES_DIFERIDOS, cheque.monto, CERO), (plan.BANCO, CERO, cheque.monto)],
            "cheque_emitido", cheque.id)
