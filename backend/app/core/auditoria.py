"""
Log de auditoría.

Tres piezas:

1. AuditoriaMiddleware: por cada request abre un contexto con request_id, IP,
   método y ruta. Devuelve el request_id en el header X-Request-ID.
2. set_usuario_actual(): lo llama get_current_user para que el contexto sepa
   quién está operando.
3. Listener after_flush de SQLAlchemy: cada alta, modificación o baja de
   cualquier modelo genera una fila tipo "abm" en la tabla auditoria, en la
   misma transacción (si la operación hace rollback, su log también).

Además, registrar_evento() marca un proceso de negocio con nombre propio
(pedido.alta, remito.anulacion, ...). Queda enlazado a sus ABM por request_id.
"""
import json
import logging
import uuid
from contextvars import ContextVar
from datetime import date, datetime
from decimal import Decimal
from enum import Enum
from typing import Any, Optional

from sqlalchemy import event, inspect
from sqlalchemy.orm import Session

logger = logging.getLogger("auditoria")

# Columnas que nunca se guardan en claro: se registra que cambiaron, no el valor.
_CLAVES_SENSIBLES = ("password", "token", "secret", "api_key")
OCULTO = "***"
# Columnas de mantenimiento que solo generan ruido.
_COLUMNAS_IGNORADAS = {"created_at", "updated_at"}

_contexto: ContextVar[Optional[dict]] = ContextVar("auditoria_contexto", default=None)


# ─── Contexto por request ──────────────────────────────────────────────────

def _nuevo_contexto(**valores) -> dict:
    ctx = {
        "request_id": None, "ip": None, "metodo": None, "ruta": None,
        "usuario_id": None, "usuario_email": None,
    }
    ctx.update(valores)
    return ctx


def contexto_actual() -> dict:
    ctx = _contexto.get()
    if ctx is None:
        # Fuera de un request (scripts, tareas): contexto propio vacío.
        ctx = _nuevo_contexto()
        _contexto.set(ctx)
    return ctx


def set_usuario_actual(usuario) -> None:
    """
    Registra el usuario autenticado en el contexto del request.

    Se muta el dict (no se hace ContextVar.set) a propósito: FastAPI corre las
    dependencias sync en un threadpool con una copia del contexto, así que un
    set() ahí no llegaría al endpoint; la mutación del objeto compartido sí.
    """
    ctx = contexto_actual()
    ctx["usuario_id"] = usuario.id if usuario is not None else None
    ctx["usuario_email"] = getattr(usuario, "email", None)


def ip_cliente(scope) -> Optional[str]:
    """IP de quien hace el pedido. Cloudflare (delante de Render) pisa cf-connecting-ip con
    la real; el primer valor de x-forwarded-for lo puede inventar quien hace el pedido."""
    headers = {k.lower(): v.decode("latin-1") for k, v in scope.get("headers", [])}
    forwarded = headers.get(b"x-forwarded-for")
    ip = headers.get(b"cf-connecting-ip") or (
        forwarded.split(",")[0].strip() if forwarded else (scope.get("client") or (None,))[0])
    return ip[:64] if ip else None


class AuditoriaMiddleware:
    """Middleware ASGI puro: abre el contexto de auditoría de cada request."""

    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        ip = ip_cliente(scope)
        request_id = str(uuid.uuid4())

        token = _contexto.set(_nuevo_contexto(
            request_id=request_id,
            ip=ip,
            metodo=scope.get("method"),
            ruta=(scope.get("path") or "")[:255],
        ))

        async def send_con_request_id(message):
            if message["type"] == "http.response.start":
                message.setdefault("headers", [])
                message["headers"] = list(message["headers"]) + [(b"x-request-id", request_id.encode())]
            await send(message)

        try:
            await self.app(scope, receive, send_con_request_id)
        finally:
            _contexto.reset(token)


# ─── Serialización ─────────────────────────────────────────────────────────

def _a_json(valor: Any) -> Any:
    if valor is None or isinstance(valor, (bool, int, float, str)):
        return valor
    if isinstance(valor, Decimal):
        return str(valor)
    if isinstance(valor, (datetime, date)):
        return valor.isoformat()
    if isinstance(valor, uuid.UUID):
        return str(valor)
    if isinstance(valor, Enum):
        return _a_json(valor.value)
    if isinstance(valor, dict):
        return {str(k): _a_json(v) for k, v in valor.items()}
    if isinstance(valor, (list, tuple, set)):
        return [_a_json(v) for v in valor]
    return str(valor)


def _es_sensible(campo: str) -> bool:
    campo = campo.lower()
    return any(c in campo for c in _CLAVES_SENSIBLES)


def _valor(campo: str, valor: Any) -> Any:
    if _es_sensible(campo):
        return OCULTO if valor is not None else None
    return _a_json(valor)


# ─── Captura automática de ABM ─────────────────────────────────────────────

def _columnas_auditables(mapper):
    for attr in mapper.column_attrs:
        if attr.key in _COLUMNAS_IGNORADAS:
            continue
        # Columnas generadas por la base (subtotal = cantidad * precio): se derivan.
        if any(getattr(col, "computed", None) is not None for col in attr.columns):
            continue
        yield attr.key


def _entidad_id(state, mapper) -> Optional[str]:
    if state.identity:
        valores = state.identity
    else:
        valores = [state.dict.get(mapper.get_property_by_column(c).key) for c in mapper.primary_key]
    if not valores or all(v is None for v in valores):
        return None
    return ",".join(str(v) for v in valores)[:64]


def _fila(tipo, accion, entidad, entidad_id=None, descripcion=None, cambios=None, ctx=None,
          usuario_email=None) -> dict:
    ctx = ctx or contexto_actual()
    return {
        "id": uuid.uuid4(),
        "usuario_id": ctx["usuario_id"],
        "usuario_email": usuario_email or ctx["usuario_email"],
        "tipo": tipo,
        "accion": accion,
        "entidad": entidad,
        "entidad_id": entidad_id,
        "descripcion": descripcion,
        "cambios": cambios,
        "request_id": ctx["request_id"],
        "ip": ctx["ip"],
        "metodo": ctx["metodo"],
        "ruta": ctx["ruta"],
    }


def _filas_abm(session: Session) -> list:
    from app.modules.auditoria.model import Auditoria

    ctx = contexto_actual()
    filas = []

    for obj in session.new:
        if isinstance(obj, Auditoria):
            continue
        state, mapper = inspect(obj), inspect(obj).mapper
        cambios = {k: _valor(k, state.dict[k]) for k in _columnas_auditables(mapper) if k in state.dict}
        filas.append(_fila("abm", "alta", mapper.local_table.name, _entidad_id(state, mapper), cambios=cambios, ctx=ctx))

    for obj in session.dirty:
        if isinstance(obj, Auditoria) or not session.is_modified(obj, include_collections=False):
            continue
        state, mapper = inspect(obj), inspect(obj).mapper
        cambios = {}
        for k in _columnas_auditables(mapper):
            hist = state.attrs[k].history
            if not hist.has_changes():
                continue
            antes = hist.deleted[0] if hist.deleted else None
            despues = hist.added[0] if hist.added else None
            if antes == despues:
                continue
            cambios[k] = {"antes": _valor(k, antes), "despues": _valor(k, despues)}
        if cambios:
            filas.append(_fila("abm", "modificacion", mapper.local_table.name, _entidad_id(state, mapper),
                               cambios=cambios, ctx=ctx))

    for obj in session.deleted:
        if isinstance(obj, Auditoria):
            continue
        state, mapper = inspect(obj), inspect(obj).mapper
        cambios = {k: _valor(k, state.dict[k]) for k in _columnas_auditables(mapper) if k in state.dict}
        filas.append(_fila("abm", "baja", mapper.local_table.name, _entidad_id(state, mapper), cambios=cambios, ctx=ctx))

    return filas


def _log(fila: dict) -> None:
    """Copia de cada evento en los logs de la app (visibles en Render)."""
    logger.info(json.dumps({
        "auditoria": fila["accion"], "tipo": fila["tipo"], "entidad": fila["entidad"],
        "entidad_id": fila["entidad_id"], "usuario": fila["usuario_email"],
        "request_id": fila["request_id"], "descripcion": fila["descripcion"],
    }, ensure_ascii=False))


@event.listens_for(Session, "after_flush")
def _auditar_flush(session: Session, flush_context) -> None:
    from app.modules.auditoria.model import Auditoria

    filas = _filas_abm(session)
    if not filas:
        return
    session.connection().execute(Auditoria.__table__.insert(), filas)
    for fila in filas:
        _log(fila)


# ─── Procesos de negocio ───────────────────────────────────────────────────

def registrar_evento(
    db: Session,
    accion: str,
    entidad: str,
    entidad_id: Any = None,
    descripcion: Optional[str] = None,
    datos: Optional[dict] = None,
    usuario_email: Optional[str] = None,
) -> None:
    """
    Registra un proceso de negocio (por ejemplo accion="remito.anulacion").
    Queda en la misma transacción que la operación: se guarda con el commit.
    usuario_email permite dejar constancia de quién intentó algo sin estar
    autenticado (login fallido).
    """
    from app.modules.auditoria.model import Auditoria

    fila = _fila(
        "proceso", accion, entidad,
        str(entidad_id) if entidad_id is not None else None,
        descripcion,
        {k: _valor(k, v) for k, v in (datos or {}).items()} or None,
        usuario_email=usuario_email,
    )
    db.add(Auditoria(**fila))
    _log(fila)
