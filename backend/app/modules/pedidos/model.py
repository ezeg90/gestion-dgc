import uuid
from sqlalchemy import Boolean, Column, String, DateTime, Date, Numeric, ForeignKey, Text, CheckConstraint, Computed
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import relationship
from sqlalchemy.sql import func

from app.core.database import Base


class Pedido(Base):
    __tablename__ = "pedidos"

    id            = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    cliente_id    = Column(UUID(as_uuid=True), ForeignKey("clientes.id", ondelete="RESTRICT"), nullable=False)
    usuario_id    = Column(UUID(as_uuid=True), ForeignKey("usuarios.id", ondelete="SET NULL"), nullable=True)
    ruta_id       = Column(UUID(as_uuid=True), ForeignKey("rutas.id", ondelete="SET NULL"), nullable=True)
    estado        = Column(String(30), nullable=False, default="pendiente")
    forma_pago    = Column(String(50), nullable=False, default="cuenta_corriente")
    # valores: cuenta_corriente | contado | cheque | transferencia | tarjeta
    fecha_pedido  = Column(Date, nullable=False, server_default=func.current_date())
    fecha_entrega = Column(Date, nullable=True)
    observaciones = Column(Text, nullable=True)
    total         = Column(Numeric(12, 2), nullable=False, default=0)
    # True cuando el pedido ya generó su deuda en cuenta corriente (remito, entrega o cobro)
    deuda_registrada = Column(Boolean, nullable=False, default=False, server_default="false")
    created_at    = Column(DateTime(timezone=True), server_default=func.now())
    updated_at    = Column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now())

    cliente = relationship("Cliente", back_populates="pedidos")
    usuario = relationship("Usuario")
    ruta    = relationship("Ruta", back_populates="pedidos")
    items   = relationship("PedidoItem", back_populates="pedido", cascade="all, delete-orphan")
    cobros  = relationship("Cobro", back_populates="pedido")

    @property
    def cobrado(self):
        from decimal import Decimal
        return sum((Decimal(str(c.monto)) for c in self.cobros), Decimal("0"))


class PedidoItem(Base):
    __tablename__ = "pedido_items"

    id              = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    pedido_id       = Column(UUID(as_uuid=True), ForeignKey("pedidos.id", ondelete="CASCADE"), nullable=False)
    producto_id     = Column(UUID(as_uuid=True), ForeignKey("productos.id", ondelete="RESTRICT"), nullable=False)
    cantidad        = Column(Numeric(10, 3), nullable=False)
    precio_unitario = Column(Numeric(12, 2), nullable=False)
    subtotal        = Column(Numeric(12, 2), Computed("cantidad * precio_unitario", persisted=True))
    costo_unitario  = Column(Numeric(12, 2), nullable=False, default=0)
    subtotal_costo  = Column(Numeric(12, 2), Computed("cantidad * costo_unitario", persisted=True))
    # costo_unitario es una foto del costo del producto al momento de la venta
    # (mismo criterio que precio_unitario) — no se recalcula si el costo cambia después.
    observacion     = Column(Text, nullable=True)

    pedido   = relationship("Pedido", back_populates="items")
    producto = relationship("Producto")

    __table_args__ = (
        CheckConstraint("cantidad > 0",        name="chk_cantidad_positiva"),
        CheckConstraint("precio_unitario >= 0", name="chk_precio_positivo"),
        CheckConstraint("costo_unitario >= 0",  name="chk_costo_positivo"),
    )
