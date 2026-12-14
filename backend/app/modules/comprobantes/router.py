"""Comprobantes imprimibles y links para compartirlos (núcleo).

- GET  /api/v1/comprobantes/{tipo}/{id}            HTML para imprimir o guardar en PDF (con login)
- POST /api/v1/comprobantes/{tipo}/{id}/compartir  crea un link público que vence y arma el WhatsApp
- GET  /c/{token}                                   el comprobante para el cliente final (sin login)
"""
import re
import secrets
from datetime import date, timedelta
from typing import Literal, Optional
from urllib.parse import quote

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import HTMLResponse
from pydantic import BaseModel
from sqlalchemy.orm import Session

from app.core.auditoria import registrar_evento
from app.core.cliente_config import ClienteConfig, get_cliente
from app.core.database import get_db
from app.core.dependencies import get_current_user
from app.modules.clientes.model import Cliente
from app.modules.comprobantes.model import EnlaceCompartido
from app.modules.comprobantes.servicio import datos_comprobante, render
from app.modules.usuarios.model import Usuario

Tipo = Literal["presupuesto", "pedido", "remito"]
DIAS_VIGENCIA_ENLACE = 30

router = APIRouter(prefix="/comprobantes", tags=["Comprobantes"])
publico = APIRouter(include_in_schema=False)


class EnlaceOut(BaseModel):
    url: str
    vence: date
    telefono: Optional[str] = None
    whatsapp_url: Optional[str] = None
    texto: str


def telefono_whatsapp(tel: Optional[str]) -> Optional[str]:
    """Normaliza un celular argentino al formato de wa.me (549 + área + número)."""
    if not tel:
        return None
    d = re.sub(r"\D", "", tel)
    if d.startswith("00"):
        d = d[2:]
    if d.startswith("54"):
        d = d[2:]
        if d.startswith("9"):
            d = d[1:]
    d = d.lstrip("0")
    d = re.sub(r"^(\d{2,4})15(\d{6,8})$", r"\1\2", d) if len(d) > 10 else d  # quita el 15 local
    return f"549{d}" if len(d) == 10 else None


@router.get("/{tipo}/{objeto_id}", response_class=HTMLResponse)
def ver(
    tipo: Tipo, objeto_id: str, request: Request, imprimir: bool = False,
    db: Session = Depends(get_db), _: Usuario = Depends(get_current_user),
    cfg: ClienteConfig = Depends(get_cliente),
):
    return render(db, tipo, objeto_id, cfg, str(request.base_url), imprimir=imprimir)


@router.post("/{tipo}/{objeto_id}/compartir", response_model=EnlaceOut)
def compartir(
    tipo: Tipo, objeto_id: str, request: Request,
    db: Session = Depends(get_db), current_user: Usuario = Depends(get_current_user),
    cfg: ClienteConfig = Depends(get_cliente),
):
    datos = datos_comprobante(db, tipo, objeto_id)  # valida que exista
    enlace = EnlaceCompartido(
        token=secrets.token_urlsafe(24), tipo=tipo, objeto_id=objeto_id,
        vence=date.today() + timedelta(days=DIAS_VIGENCIA_ENLACE), usuario_id=current_user.id,
    )
    db.add(enlace)
    db.flush()
    registrar_evento(db, "comprobante.compartir", "enlaces_compartidos", None,
                     f"Link para compartir {tipo} {datos['numero']}",
                     {"tipo": tipo, "objeto_id": objeto_id, "vence": enlace.vence})
    db.commit()

    url = f"{str(request.base_url).rstrip('/')}/c/{enlace.token}"
    cliente = db.query(Cliente).filter(Cliente.id == datos["cliente_id"]).first()
    negocio = cfg.emisor.razon_social or cfg.nombre
    texto = (f"Hola {cliente.razon_social if cliente else ''}! Te envío el {datos['titulo'].lower()} "
             f"{datos['numero']} de {negocio} por {datos['total']}. Lo podés ver acá: {url}")
    tel = telefono_whatsapp(cliente.telefono if cliente else None)
    return EnlaceOut(
        url=url, vence=enlace.vence, telefono=cliente.telefono if cliente else None, texto=texto,
        whatsapp_url=f"https://wa.me/{tel}?text={quote(texto)}" if tel else f"https://wa.me/?text={quote(texto)}",
    )


@publico.get("/c/{token}", response_class=HTMLResponse)
def ver_publico(
    token: str, request: Request,
    db: Session = Depends(get_db), cfg: ClienteConfig = Depends(get_cliente),
):
    enlace = db.query(EnlaceCompartido).filter(EnlaceCompartido.token == token).first()
    if not enlace or enlace.vence < date.today():
        return HTMLResponse("<h2 style='font-family:Arial;margin:40px'>Este link no existe o ya venció. "
                            "Pedile el comprobante de nuevo a quien te lo envió.</h2>", status_code=404)
    return render(db, enlace.tipo, enlace.objeto_id, cfg, str(request.base_url))
