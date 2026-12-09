import uuid
from sqlalchemy import Column, String, DateTime, Text, Index
from sqlalchemy.dialects.postgresql import UUID, JSONB
from sqlalchemy.sql import func

from app.core.database import Base


class Auditoria(Base):
    """
    Log de auditoría append-only.

    tipo = "abm"     → alta / modificacion / baja de un registro (lo genera el
                       listener de SQLAlchemy en app/core/auditoria.py).
    tipo = "proceso" → evento de negocio con nombre propio (pedido.alta,
                       remito.anulacion, usuario.login_fallido, ...), generado
                       con registrar_evento().

    Las filas de un mismo request comparten request_id, así un proceso queda
    enlazado a todos los ABM que produjo.
    """
    __tablename__ = "auditoria"

    id            = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    fecha         = Column(DateTime(timezone=True), nullable=False, server_default=func.clock_timestamp())
    # Sin FK a usuarios: el log tiene que sobrevivir aunque se borre el usuario.
    usuario_id    = Column(UUID(as_uuid=True), nullable=True)
    usuario_email = Column(String(255), nullable=True)
    tipo          = Column(String(20), nullable=False)    # abm | proceso
    accion        = Column(String(60), nullable=False)    # alta | modificacion | baja | <codigo de proceso>
    entidad       = Column(String(80), nullable=False)    # nombre de tabla (pedidos, remitos, ...)
    entidad_id    = Column(String(64), nullable=True)
    descripcion   = Column(Text, nullable=True)
    cambios       = Column(JSONB, nullable=True)          # abm: {campo: {antes, despues}} · proceso: datos libres
    request_id    = Column(String(36), nullable=True)
    ip            = Column(String(64), nullable=True)
    metodo        = Column(String(10), nullable=True)
    ruta          = Column(String(255), nullable=True)

    __table_args__ = (
        Index("ix_auditoria_fecha", "fecha"),
        Index("ix_auditoria_entidad", "entidad", "entidad_id"),
        Index("ix_auditoria_usuario", "usuario_id"),
        Index("ix_auditoria_request", "request_id"),
    )
