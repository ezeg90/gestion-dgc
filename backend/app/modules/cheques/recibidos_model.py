"""Cartera de cheques recibidos de clientes finales (módulo cheques)."""
import uuid
from datetime import timedelta

from sqlalchemy import Column, String, Date, DateTime, Numeric, ForeignKey, Text, CheckConstraint
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.sql import func

from app.core.database import Base

ESTADOS_CHEQUE_RECIBIDO = ("en_cartera", "depositado", "acreditado", "rechazado", "endosado")


class ChequeRecibido(Base):
    __tablename__ = "cheques_recibidos"

    id               = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    tipo             = Column(String(10), nullable=False, default="fisico")   # fisico | echeq
    banco            = Column(String(100), nullable=False)
    sucursal         = Column(String(100), nullable=True)
    numero           = Column(String(50), nullable=False)
    cuit_librador    = Column(String(20), nullable=True)
    librador         = Column(String(200), nullable=True)
    monto            = Column(Numeric(12, 2), nullable=False)
    fecha_emision    = Column(Date, nullable=True)
    fecha_pago       = Column(Date, nullable=False)
    cliente_id       = Column(UUID(as_uuid=True), ForeignKey("clientes.id", ondelete="RESTRICT"), nullable=False, index=True)
    cobro_id         = Column(UUID(as_uuid=True), ForeignKey("cobros.id", ondelete="SET NULL"), nullable=True)
    estado           = Column(String(20), nullable=False, default="en_cartera", server_default="en_cartera")
    fecha_deposito   = Column(Date, nullable=True)
    proveedor_id     = Column(UUID(as_uuid=True), ForeignKey("proveedores.id", ondelete="SET NULL"), nullable=True)
    # proveedor al que se endosó
    observaciones    = Column(Text, nullable=True)
    created_at       = Column(DateTime(timezone=True), server_default=func.now())
    updated_at       = Column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now())

    @property
    def fecha_limite_deposito(self):
        """En Argentina un cheque se puede depositar hasta 30 días después de su fecha de pago."""
        return self.fecha_pago + timedelta(days=30) if self.fecha_pago else None

    __table_args__ = (
        CheckConstraint("monto > 0", name="chk_cheques_recibidos_monto"),
        CheckConstraint("tipo IN ('fisico', 'echeq')", name="chk_cheques_recibidos_tipo"),
        CheckConstraint(
            "estado IN ('en_cartera', 'depositado', 'acreditado', 'rechazado', 'endosado')",
            name="chk_cheques_recibidos_estado",
        ),
    )
