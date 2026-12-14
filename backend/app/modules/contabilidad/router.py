"""Plan de cuentas, libro diario y sumas y saldos (módulo contabilidad).

Los asientos se generan solos con cada venta, cobro, cheque y gasto. Acá se
consultan y se exportan para el estudio contable.
"""
import csv
import io
from collections import defaultdict
from datetime import date
from decimal import Decimal
from typing import List, Optional

from fastapi import APIRouter, Depends, HTTPException, Query
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy.orm import Session, joinedload

from app.core.auditoria import registrar_evento
from app.core.database import get_db
from app.core.dependencies import get_current_user
from app.modules.contabilidad.model import Asiento, AsientoLinea, CuentaContable
from app.modules.usuarios.model import Usuario

router = APIRouter(prefix="/contabilidad", tags=["Contabilidad"])


class CuentaOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    codigo: str
    nombre: str
    tipo: str
    imputable: bool


class CuentaCreate(BaseModel):
    codigo: str = Field(pattern=r"^\d+(\.\d+)*$")
    nombre: str = Field(min_length=2)
    tipo: str = Field(pattern=r"^(activo|pasivo|patrimonio|ingreso|egreso)$")


class LineaOut(BaseModel):
    cuenta_codigo: str
    cuenta_nombre: str
    debe: Decimal
    haber: Decimal


class AsientoOut(BaseModel):
    numero: int
    fecha: date
    descripcion: str
    origen_tipo: Optional[str]
    lineas: List[LineaOut]


@router.get("/plan", response_model=List[CuentaOut])
def plan_de_cuentas(db: Session = Depends(get_db), _: Usuario = Depends(get_current_user)):
    return db.query(CuentaContable).order_by(CuentaContable.codigo).all()


@router.post("/plan", response_model=CuentaOut, status_code=201)
def agregar_cuenta(data: CuentaCreate, db: Session = Depends(get_db), _: Usuario = Depends(get_current_user)):
    if db.query(CuentaContable).filter(CuentaContable.codigo == data.codigo).first():
        raise HTTPException(status_code=400, detail="Ya existe una cuenta con ese código")
    cuenta = CuentaContable(**data.model_dump(), imputable=True)
    db.add(cuenta)
    db.commit()
    return cuenta


def _asientos(db: Session, desde: Optional[date], hasta: Optional[date]):
    q = db.query(Asiento).options(joinedload(Asiento.lineas).joinedload(AsientoLinea.cuenta))
    if desde:
        q = q.filter(Asiento.fecha >= desde)
    if hasta:
        q = q.filter(Asiento.fecha <= hasta)
    return q.order_by(Asiento.numero).all()


@router.get("/diario", response_model=List[AsientoOut])
def libro_diario(
    desde: Optional[date] = Query(None), hasta: Optional[date] = Query(None),
    db: Session = Depends(get_db), _: Usuario = Depends(get_current_user),
):
    return [
        AsientoOut(
            numero=a.numero, fecha=a.fecha, descripcion=a.descripcion, origen_tipo=a.origen_tipo,
            lineas=[LineaOut(cuenta_codigo=l.cuenta_codigo, cuenta_nombre=l.cuenta.nombre,
                             debe=l.debe, haber=l.haber) for l in a.lineas],
        ) for a in _asientos(db, desde, hasta)
    ]


def _num(v) -> str:
    return f"{Decimal(str(v)):.2f}".replace(".", ",")


@router.get("/diario.csv")
def exportar_diario(
    desde: Optional[date] = Query(None), hasta: Optional[date] = Query(None),
    db: Session = Depends(get_db), _: Usuario = Depends(get_current_user),
):
    """Libro diario en CSV para Excel (separador ; y coma decimal, como lo abre Excel en español)."""
    buf = io.StringIO()
    buf.write("﻿")  # BOM: Excel reconoce los acentos
    w = csv.writer(buf, delimiter=";")
    w.writerow(["Asiento", "Fecha", "Descripción", "Cuenta", "Nombre de la cuenta", "Debe", "Haber"])
    for a in _asientos(db, desde, hasta):
        for l in a.lineas:
            w.writerow([a.numero, a.fecha.strftime("%d/%m/%Y"), a.descripcion, l.cuenta_codigo,
                        l.cuenta.nombre, _num(l.debe) if l.debe else "", _num(l.haber) if l.haber else ""])
    registrar_evento(db, "contabilidad.exportar_diario", "asientos", None,
                     "Exportación del libro diario", {"desde": desde, "hasta": hasta})
    db.commit()
    nombre = f"libro-diario-{desde or 'inicio'}-a-{hasta or date.today()}.csv"
    return StreamingResponse(iter([buf.getvalue()]), media_type="text/csv; charset=utf-8",
                             headers={"Content-Disposition": f'attachment; filename="{nombre}"'})


@router.get("/sumas-y-saldos")
def sumas_y_saldos(
    desde: Optional[date] = Query(None), hasta: Optional[date] = Query(None),
    db: Session = Depends(get_db), _: Usuario = Depends(get_current_user),
):
    tot = defaultdict(lambda: [Decimal("0"), Decimal("0")])
    for a in _asientos(db, desde, hasta):
        for l in a.lineas:
            tot[l.cuenta_codigo][0] += Decimal(str(l.debe))
            tot[l.cuenta_codigo][1] += Decimal(str(l.haber))
    nombres = {c.codigo: c for c in db.query(CuentaContable).all()}
    filas = []
    for codigo in sorted(tot):
        d, h = tot[codigo]
        filas.append({"codigo": codigo, "nombre": nombres[codigo].nombre, "tipo": nombres[codigo].tipo,
                      "debe": d, "haber": h, "saldo": d - h})
    return {"cuentas": filas,
            "total_debe": sum((f["debe"] for f in filas), Decimal("0")),
            "total_haber": sum((f["haber"] for f in filas), Decimal("0"))}
