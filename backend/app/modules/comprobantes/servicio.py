"""Arma el HTML imprimible de presupuestos, pedidos y remitos con los datos y el logo del cliente."""
from datetime import date
from decimal import Decimal
from pathlib import Path

from fastapi import HTTPException
from jinja2 import Environment, FileSystemLoader, select_autoescape
from sqlalchemy.orm import Session

from app.core.cliente_config import ClienteConfig, ruta_logo
from app.modules.clientes.model import Cliente
from app.modules.pedidos.model import Pedido
from app.modules.productos.model import Producto

_env = Environment(
    loader=FileSystemLoader(Path(__file__).parent),
    autoescape=select_autoescape(["html"]),
)

FORMAS = {
    "cuenta_corriente": "Cuenta corriente", "contado": "Contado", "cheque": "Cheque",
    "transferencia": "Transferencia", "tarjeta": "Tarjeta",
}


def pesos(v) -> str:
    s = f"{Decimal(str(v)):,.2f}"
    return "$" + s.replace(",", "X").replace(".", ",").replace("X", ".")


def cantidad(v) -> str:
    d = Decimal(str(v)).normalize()
    return f"{d:f}".replace(".", ",")


def fecha(d) -> str:
    return d.strftime("%d/%m/%Y") if d else ""


def _items(db: Session, items):
    out = []
    for i in items:
        p = db.query(Producto).filter(Producto.id == i.producto_id).first()
        out.append({
            "nombre": p.nombre if p else "", "unidad": (p.unidad_medida if p else "") or "",
            "cantidad": cantidad(i.cantidad), "precio": pesos(i.precio_unitario),
            "subtotal": pesos(Decimal(str(i.cantidad)) * Decimal(str(i.precio_unitario))),
        })
    return out


def datos_comprobante(db: Session, tipo: str, objeto_id) -> dict:
    """Devuelve los datos del comprobante, incluido el teléfono del cliente final para WhatsApp."""
    if tipo == "presupuesto":
        from app.modules.presupuestos.model import Presupuesto
        p = db.query(Presupuesto).filter(Presupuesto.id == str(objeto_id)).first()
        if not p:
            raise HTTPException(status_code=404, detail="Presupuesto no encontrado")
        dias = (p.valido_hasta - p.fecha).days if p.valido_hasta else None
        return {
            "titulo": "Presupuesto",
            "numero": f"N° {p.numero:05d}" + (f" · versión {p.version}" if p.version > 1 else ""),
            "fecha": fecha(p.fecha), "cliente_id": p.cliente_id, "items": _items(db, p.items),
            "total": pesos(p.total), "forma_pago": FORMAS.get(p.forma_pago, p.forma_pago),
            "observaciones": p.observaciones,
            "pie": f"Validez de este presupuesto: {dias} días (hasta el {fecha(p.valido_hasta)})." if dias is not None else None,
        }
    if tipo == "pedido":
        p = db.query(Pedido).filter(Pedido.id == str(objeto_id)).first()
        if not p:
            raise HTTPException(status_code=404, detail="Pedido no encontrado")
        return {
            "titulo": "Pedido", "numero": f"N° {str(p.id)[:8].upper()}",
            "fecha": fecha(p.fecha_pedido), "fecha_entrega": fecha(p.fecha_entrega),
            "cliente_id": p.cliente_id, "items": _items(db, p.items), "total": pesos(p.total),
            "forma_pago": FORMAS.get(p.forma_pago, p.forma_pago), "observaciones": p.observaciones,
        }
    if tipo == "remito":
        from app.modules.remitos.model import Remito
        r = db.query(Remito).filter(Remito.id == str(objeto_id)).first()
        if not r:
            raise HTTPException(status_code=404, detail="Remito no encontrado")
        items, total, forma = [], Decimal("0"), "cuenta_corriente"
        for rp in r.remito_pedidos:
            ped = rp.pedido
            if ped:
                forma = ped.forma_pago
                items += list(ped.items)
                total += sum((Decimal(str(i.cantidad)) * Decimal(str(i.precio_unitario)) for i in ped.items), Decimal("0"))
        return {
            "titulo": "Remito", "numero": f"N° {r.numero}", "fecha": fecha(r.fecha),
            "cliente_id": r.cliente_id, "items": _items(db, items), "total": pesos(total),
            "forma_pago": FORMAS.get(forma, forma), "observaciones": r.observaciones,
            "anulado": r.estado == "anulado",
        }
    raise HTTPException(status_code=404, detail="Tipo de comprobante desconocido")


def render(db: Session, tipo: str, objeto_id, cfg: ClienteConfig, base_url: str, imprimir=False) -> str:
    datos = datos_comprobante(db, tipo, objeto_id)
    cliente = db.query(Cliente).filter(Cliente.id == datos.pop("cliente_id")).first()
    if datos.pop("anulado", False):
        datos["titulo"] = "Remito ANULADO"
    return _env.get_template("plantilla.html").render(
        tipo=tipo, imprimir=imprimir, cliente=cliente, emisor=cfg.emisor,
        emisor_nombre=cfg.emisor.razon_social or cfg.nombre,
        logo_url=f"{base_url.rstrip('/')}/api/v1/config-cliente/logo" if ruta_logo(cfg) else None,
        **datos,
    )
