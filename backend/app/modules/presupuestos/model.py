import uuid
from sqlalchemy import Column, String, DateTime, Date, Integer, Numeric, ForeignKey, Text, CheckConstraint, Computed
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import relationship
from sqlalchemy.sql import func

from app.core.database import Base


class Presupuesto(Base):
    __tablename__ = "presupuestos"

    id             = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    numero         = Column(Integer, nullable=False, index=True)
    # todas las versiones de un presupuesto comparten el número
    version        = Column(Integer, nullable=False, default=1, server_default="1")
    presupuesto_anterior_id = Column(UUID(as_uuid=True), ForeignKey("presupuestos.id", ondelete="SET NULL"), nullable=True)
    cliente_id     = Column(UUID(as_uuid=True), ForeignKey("clientes.id", ondelete="RESTRICT"), nullable=False)
    usuario_id     = Column(UUID(as_uuid=True), ForeignKey("usuarios.id", ondelete="SET NULL"), nullable=True)
    estado         = Column(String(30), nullable=False, default="borrador")
    # estados: borrador | enviado | aprobado | rechazado | reemplazado (hay una versión nueva)
    fecha          = Column(Date, nullable=False, server_default=func.current_date())
    valido_hasta   = Column(Date, nullable=True)
    forma_pago     = Column(String(50), nullable=False, default="cuenta_corriente")
    observaciones  = Column(Text, nullable=True)
    total          = Column(Numeric(12, 2), nullable=False, default=0)
    pedido_id      = Column(UUID(as_uuid=True), ForeignKey("pedidos.id", ondelete="SET NULL"), nullable=True)
    # pedido generado al aprobar
    created_at     = Column(DateTime(timezone=True), server_default=func.now())
    updated_at     = Column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now())

    cliente = relationship("Cliente")
    usuario = relationship("Usuario")

    @property
    def vencido(self) -> bool:
        """Pasó la fecha de validez sin aprobarse (se calcula, no se guarda)."""
        from datetime import date
        return (
            self.estado in ("borrador", "enviado")
            and self.valido_hasta is not None
            and self.valido_hasta < date.today()
        )
    pedido  = relationship("Pedido")
    items   = relationship("PresupuestoItem", back_populates="presupuesto", cascade="all, delete-orphan")

    __table_args__ = (
        CheckConstraint(
            "estado IN ('borrador', 'enviado', 'aprobado', 'rechazado', 'reemplazado')",
            name="chk_presupuestos_estado",
        ),
    )


class PresupuestoItem(Base):
    __tablename__ = "presupuesto_items"

    id              = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    presupuesto_id  = Column(UUID(as_uuid=True), ForeignKey("presupuestos.id", ondelete="CASCADE"), nullable=False)
    producto_id     = Column(UUID(as_uuid=True), ForeignKey("productos.id", ondelete="RESTRICT"), nullable=False)
    cantidad        = Column(Numeric(10, 3), nullable=False)
    precio_unitario = Column(Numeric(12, 2), nullable=False)
    subtotal        = Column(Numeric(12, 2), Computed("cantidad * precio_unitario", persisted=True))
    observacion     = Column(Text, nullable=True)

    presupuesto = relationship("Presupuesto", back_populates="items")
    producto    = relationship("Producto")

    __table_args__ = (
        CheckConstraint("cantidad > 0",         name="chk_presupuesto_cantidad_positiva"),
        CheckConstraint("precio_unitario >= 0", name="chk_presupuesto_precio_positivo"),
    )
