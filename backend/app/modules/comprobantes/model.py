import uuid
from sqlalchemy import Column, String, Date, DateTime, ForeignKey, CheckConstraint
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.sql import func

from app.core.database import Base


class EnlaceCompartido(Base):
    """Link público, difícil de adivinar y con vencimiento, para ver un comprobante."""
    __tablename__ = "enlaces_compartidos"

    token      = Column(String(64), primary_key=True)
    tipo       = Column(String(20), nullable=False)   # presupuesto | pedido | remito
    objeto_id  = Column(UUID(as_uuid=True), nullable=False)
    vence      = Column(Date, nullable=False)
    usuario_id = Column(UUID(as_uuid=True), ForeignKey("usuarios.id", ondelete="SET NULL"), nullable=True)
    created_at = Column(DateTime(timezone=True), server_default=func.now())

    __table_args__ = (
        CheckConstraint("tipo IN ('presupuesto', 'pedido', 'remito')", name="chk_enlaces_tipo"),
    )
