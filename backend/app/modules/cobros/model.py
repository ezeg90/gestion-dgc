import uuid
from sqlalchemy import Column, String, Date, DateTime, Numeric, ForeignKey, Text, CheckConstraint
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import relationship
from sqlalchemy.sql import func

from app.core.database import Base

FORMAS_DE_COBRO = ("efectivo", "transferencia", "cheque", "tarjeta", "otro")


class Cobro(Base):
    """Un pago recibido de un cliente final, con su forma de pago.

    Baja la deuda del cliente (crédito en movimientos_cta_cte). Puede estar
    ligado a un pedido (venta de contado o cobro de ese pedido) o ser a cuenta.
    """
    __tablename__ = "cobros"

    id            = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    cliente_id    = Column(UUID(as_uuid=True), ForeignKey("clientes.id", ondelete="RESTRICT"), nullable=False, index=True)
    pedido_id     = Column(UUID(as_uuid=True), ForeignKey("pedidos.id", ondelete="SET NULL"), nullable=True, index=True)
    fecha         = Column(Date, nullable=False, server_default=func.current_date())
    monto         = Column(Numeric(12, 2), nullable=False)
    forma_pago    = Column(String(20), nullable=False)
    observaciones = Column(Text, nullable=True)
    movimiento_id = Column(UUID(as_uuid=True), ForeignKey("movimientos_cta_cte.id", ondelete="SET NULL"), nullable=True)
    usuario_id    = Column(UUID(as_uuid=True), ForeignKey("usuarios.id", ondelete="SET NULL"), nullable=True)
    created_at    = Column(DateTime(timezone=True), server_default=func.now())

    pedido = relationship("Pedido", back_populates="cobros")

    __table_args__ = (
        CheckConstraint("monto > 0", name="chk_cobros_monto_positivo"),
        CheckConstraint(
            "forma_pago IN ('efectivo', 'transferencia', 'cheque', 'tarjeta', 'otro')",
            name="chk_cobros_forma_pago",
        ),
    )
