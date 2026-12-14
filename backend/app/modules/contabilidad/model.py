"""Contabilidad básica: plan de cuentas y libro diario con asientos automáticos."""
import uuid
from sqlalchemy import Boolean, Column, String, Date, DateTime, Numeric, ForeignKey, Text, Integer, CheckConstraint
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import relationship
from sqlalchemy.sql import func

from app.core.database import Base


class CuentaContable(Base):
    __tablename__ = "cuentas_contables"

    codigo    = Column(String(20), primary_key=True)        # 1.1.01
    nombre    = Column(String(120), nullable=False)
    tipo      = Column(String(20), nullable=False)          # activo | pasivo | patrimonio | ingreso | egreso
    imputable = Column(Boolean, nullable=False, default=True)  # False = cuenta título (agrupa)

    __table_args__ = (
        CheckConstraint("tipo IN ('activo', 'pasivo', 'patrimonio', 'ingreso', 'egreso')", name="chk_cuentas_tipo"),
    )


class Asiento(Base):
    __tablename__ = "asientos"

    id          = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    numero      = Column(Integer, nullable=False, index=True)
    fecha       = Column(Date, nullable=False, server_default=func.current_date())
    descripcion = Column(Text, nullable=False)
    origen_tipo = Column(String(30), nullable=True)   # venta | cobro | cheque | gasto | ...
    origen_id   = Column(UUID(as_uuid=True), nullable=True, index=True)
    created_at  = Column(DateTime(timezone=True), server_default=func.now())

    lineas = relationship("AsientoLinea", back_populates="asiento", cascade="all, delete-orphan",
                          order_by="AsientoLinea.orden")


class AsientoLinea(Base):
    __tablename__ = "asiento_lineas"

    id            = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    asiento_id    = Column(UUID(as_uuid=True), ForeignKey("asientos.id", ondelete="CASCADE"), nullable=False, index=True)
    cuenta_codigo = Column(String(20), ForeignKey("cuentas_contables.codigo", ondelete="RESTRICT"), nullable=False)
    debe          = Column(Numeric(14, 2), nullable=False, default=0)
    haber         = Column(Numeric(14, 2), nullable=False, default=0)
    orden         = Column(Integer, nullable=False, default=0)

    asiento = relationship("Asiento", back_populates="lineas")
    cuenta  = relationship("CuentaContable")

    __table_args__ = (
        CheckConstraint("debe >= 0 AND haber >= 0 AND (debe > 0 OR haber > 0)", name="chk_linea_importe"),
    )
