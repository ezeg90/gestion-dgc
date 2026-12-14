"""Importador de datos iniciales: planilla modelo, vista previa y confirmación."""
from collections import Counter
from decimal import Decimal
from typing import Dict, List, Optional

from fastapi import APIRouter, Depends, File, HTTPException, Query, UploadFile
from fastapi.responses import Response
from pydantic import BaseModel
from sqlalchemy import func
from sqlalchemy.orm import Session

from app.core.auditoria import registrar_evento
from app.core.cliente_config import ClienteConfig, get_cliente
from app.core.database import get_db
from app.core.dependencies import require_admin
from app.modules.categorias.model import Categoria
from app.modules.clientes.model import Cliente
from app.modules.cobros.servicio import _movimiento
from app.modules.contabilidad import plan
from app.modules.contabilidad.servicio import CERO, asentar
from app.modules.cuentas_corrientes.model import MovimientoCuentaCorriente
from app.modules.importacion import planilla as P
from app.modules.precios.model import ListaPrecios, ListaPreciosItem
from app.modules.productos.model import Producto

router = APIRouter(prefix="/importacion", tags=["Importación"])

MAX_BYTES = 5 * 1024 * 1024


class FilaOut(BaseModel):
    fila: int
    accion: str
    datos: Dict[str, Optional[str]]
    errores: List[str]


class ResultadoOut(BaseModel):
    tipo: str
    confirmado: bool
    total: int
    a_crear: int
    a_actualizar: int
    con_errores: int
    filas: List[FilaOut]


@router.get("/planilla-modelo")
def planilla_modelo(_=Depends(require_admin)):
    return Response(
        P.plantilla_xlsx(),
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={"Content-Disposition": 'attachment; filename="planilla-modelo-SGI.xlsx"'},
    )


# ── Procesadores: validan cada fila y, si aplicar=True, la guardan ─────────

def _productos(db: Session, filas: List[P.Fila], aplicar: bool, cfg: ClienteConfig, usuario) -> None:
    existentes = {P.clave(p.nombre): p for p in db.query(Producto).all()}
    categorias = {P.clave(c.nombre): c for c in db.query(Categoria).filter(Categoria.padre_id.is_(None)).all()}
    vistos = set()
    for f in filas:
        d = f.datos
        nombre = str(d.get("nombre") or "").strip()
        if not nombre:
            f.errores.append("falta el nombre")
        elif P.clave(nombre) in vistos:
            f.errores.append("producto repetido en la planilla")
        vistos.add(P.clave(nombre))
        tipo = P.clave(d.get("tipo")) or "producto"
        if tipo not in ("producto", "servicio"):
            f.errores.append(f"tipo '{d.get('tipo')}' no válido (producto o servicio)")
        elif tipo not in cfg.tipos_permitidos:
            f.errores.append(f"este sistema vende solo {cfg.modo_venta}")
        try:
            unidad = P.unidad(d.get("unidad"))
        except ValueError as e:
            f.errores.append(str(e)); unidad = None
        costo = None
        if d.get("costo") not in (None, ""):
            try:
                costo = P.numero(d.get("costo"))
            except ValueError as e:
                f.errores.append(f"costo: {e}")
        if f.errores:
            f.accion = "omitir"
            continue
        prod = existentes.get(P.clave(nombre))
        f.accion = "actualizar" if prod else "crear"
        if not aplicar:
            continue
        cat = None
        if d.get("categoria"):
            cat = categorias.get(P.clave(d["categoria"]))
            if not cat:
                cat = Categoria(nombre=str(d["categoria"]).strip())
                db.add(cat); db.flush()
                categorias[P.clave(cat.nombre)] = cat
        if not prod:
            prod = Producto(nombre=nombre)
            db.add(prod)
            existentes[P.clave(nombre)] = prod
        prod.tipo, prod.unidad_medida = tipo, unidad
        if cat:
            prod.categoria_id = cat.id
        if costo is not None:
            prod.costo_unitario = costo
        if d.get("descripcion"):
            prod.descripcion = str(d["descripcion"])
    db.flush()


def _precios(db: Session, filas: List[P.Fila], aplicar: bool, cfg, usuario) -> None:
    productos = {P.clave(p.nombre): p for p in db.query(Producto).all()}
    listas = {P.clave(l.nombre): l for l in db.query(ListaPrecios).all()}
    vistos = set()
    for f in filas:
        d = f.datos
        lista_n = str(d.get("lista") or "").strip()
        prod = productos.get(P.clave(d.get("producto")))
        if not lista_n:
            f.errores.append("falta la lista")
        if not d.get("producto"):
            f.errores.append("falta el producto")
        elif not prod:
            f.errores.append(f"no existe el producto '{d.get('producto')}' (cargalo primero en Productos)")
        try:
            precio = P.numero(d.get("precio"))
            if precio <= 0:
                f.errores.append("el precio debe ser mayor a 0")
        except ValueError as e:
            f.errores.append(f"precio: {e}"); precio = None
        par = (P.clave(lista_n), P.clave(d.get("producto")))
        if par in vistos:
            f.errores.append("producto repetido en la misma lista")
        vistos.add(par)
        if f.errores:
            f.accion = "omitir"
            continue
        lista = listas.get(P.clave(lista_n))
        item = None
        if lista and lista.id:
            item = db.query(ListaPreciosItem).filter_by(lista_precios_id=lista.id, producto_id=prod.id).first()
        f.accion = "actualizar" if item else "crear"
        if not aplicar:
            continue
        if not lista:
            lista = ListaPrecios(nombre=lista_n)
            db.add(lista); db.flush()
            listas[P.clave(lista_n)] = lista
        if item:
            item.precio = precio
        else:
            db.add(ListaPreciosItem(lista_precios_id=lista.id, producto_id=prod.id, precio=precio))
            db.flush()


def _buscar_cliente(db: Session, texto) -> Optional[Cliente]:
    dig = P.solo_digitos(texto)
    if len(dig) == 11:
        for c in db.query(Cliente).filter(Cliente.cuit.isnot(None)).all():
            if P.solo_digitos(c.cuit) == dig:
                return c
    k = P.clave(texto)
    for c in db.query(Cliente).all():
        if P.clave(c.razon_social) == k:
            return c
    return None


def _clientes(db: Session, filas: List[P.Fila], aplicar: bool, cfg, usuario) -> None:
    listas = {P.clave(l.nombre): l for l in db.query(ListaPrecios).all()}
    vistos = set()
    for f in filas:
        d = f.datos
        razon = str(d.get("razon_social") or "").strip()
        if not razon:
            f.errores.append("falta la razón social")
        cuit = str(d.get("cuit") or "").strip() or None
        if cuit and len(P.solo_digitos(cuit)) != 11:
            f.errores.append("el CUIT debe tener 11 números")
        ident = P.solo_digitos(cuit) if cuit else P.clave(razon)
        if ident in vistos:
            f.errores.append("cliente repetido en la planilla")
        vistos.add(ident)
        try:
            cond = P.condicion_iva(d.get("condicion_iva"))
        except ValueError as e:
            f.errores.append(str(e)); cond = None
        lista = None
        if d.get("lista_precios"):
            lista = listas.get(P.clave(d["lista_precios"]))
            if not lista:
                f.errores.append(f"no existe la lista '{d['lista_precios']}' (cargala primero en Precios)")
        if f.errores:
            f.accion = "omitir"
            continue
        cli = (_buscar_cliente(db, cuit) if cuit else None) or _buscar_cliente(db, razon)
        f.accion = "actualizar" if cli else "crear"
        if not aplicar:
            continue
        if not cli:
            cli = Cliente(razon_social=razon, created_by=usuario.id)
            db.add(cli)
        cli.razon_social, cli.condicion_iva = razon, cond
        if cuit:
            dg = P.solo_digitos(cuit)
            cli.cuit = f"{dg[:2]}-{dg[2:10]}-{dg[10:]}"
        for campo in ("telefono", "email", "direccion", "localidad"):
            if d.get(campo) not in (None, ""):
                setattr(cli, campo, str(d[campo]))
        if lista:
            cli.lista_precios_id = lista.id
        db.flush()


def _saldos(db: Session, filas: List[P.Fila], aplicar: bool, cfg, usuario) -> None:
    vistos = set()
    for f in filas:
        d = f.datos
        cli = _buscar_cliente(db, d.get("cliente")) if d.get("cliente") else None
        if not d.get("cliente"):
            f.errores.append("falta el cliente")
        elif not cli:
            f.errores.append(f"no existe el cliente '{d.get('cliente')}' (cargalo primero en Clientes)")
        try:
            saldo = P.numero(d.get("saldo"))
            if saldo == 0:
                f.errores.append("saldo en cero: no hace falta cargarlo")
        except ValueError as e:
            f.errores.append(f"saldo: {e}"); saldo = None
        try:
            fch = P.fecha(d.get("fecha"))
        except ValueError as e:
            f.errores.append(str(e)); fch = None
        if cli:
            if cli.id in vistos:
                f.errores.append("cliente repetido en la planilla")
            vistos.add(cli.id)
            ya = db.query(MovimientoCuentaCorriente).join(MovimientoCuentaCorriente.cuenta).filter(
                MovimientoCuentaCorriente.referencia_tipo == "saldo_inicial",
            ).filter_by(cliente_id=cli.id).first()
            if ya:
                f.errores.append("este cliente ya tiene saldo inicial cargado")
        if f.errores:
            f.accion = "omitir"
            continue
        f.accion = "crear"
        if not aplicar:
            continue
        detalle = str(d.get("detalle") or "Saldo inicial")
        tipo = "debito" if saldo > 0 else "credito"
        _, mov = _movimiento(db, cli.id, tipo, abs(saldo), "saldo_inicial", None, detalle, usuario.id)
        if fch:
            mov.fecha = fch
        monto = abs(saldo)
        lineas = [(plan.DEUDORES, monto, CERO), (plan.RESULTADOS_ACUMULADOS, CERO, monto)]
        if saldo < 0:
            lineas = [(c, h, dd) for c, dd, h in lineas]
        asentar(db, f"Saldo inicial: {cli.razon_social}", lineas, "saldo_inicial", cli.id, fch)


PROCESADORES = {"productos": _productos, "precios": _precios, "clientes": _clientes, "saldos": _saldos}


@router.post("/{tipo}", response_model=ResultadoOut)
async def importar(
    tipo: str,
    archivo: UploadFile = File(...),
    confirmar: bool = Query(False, description="false = solo vista previa; true = guarda las filas sin errores"),
    db: Session = Depends(get_db),
    usuario=Depends(require_admin),
    cfg: ClienteConfig = Depends(get_cliente),
):
    if tipo not in PROCESADORES:
        raise HTTPException(404, f"Tipo desconocido. Usá: {', '.join(P.ORDEN)}")
    contenido = await archivo.read(MAX_BYTES + 1)
    if len(contenido) > MAX_BYTES:
        raise HTTPException(413, "El archivo supera los 5 MB")
    try:
        filas = P.leer_filas(contenido, archivo.filename or "", tipo)
    except ValueError as e:
        raise HTTPException(422, str(e))
    if not filas:
        raise HTTPException(422, "La hoja no tiene filas para cargar")

    PROCESADORES[tipo](db, filas, confirmar, cfg, usuario)
    cuenta = Counter(f.accion for f in filas)
    if confirmar:
        registrar_evento(db, f"importacion.{tipo}", "importacion", None,
                         f"Importación de {tipo}: {cuenta['crear']} nuevos, {cuenta['actualizar']} actualizados, "
                         f"{cuenta['omitir']} filas con errores omitidas",
                         datos={"archivo": archivo.filename, **cuenta})
        db.commit()
    else:
        db.rollback()
    return ResultadoOut(
        tipo=tipo, confirmado=confirmar, total=len(filas),
        a_crear=cuenta["crear"], a_actualizar=cuenta["actualizar"], con_errores=cuenta["omitir"],
        filas=[FilaOut(fila=f.numero, accion=f.accion, errores=f.errores,
                       datos={k: (None if v is None else str(v)) for k, v in f.datos.items()}) for f in filas],
    )
