import uuid
from sqlalchemy import CheckConstraint, Column, String, Boolean, DateTime, Integer
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.sql import func

from app.core.database import Base


class Usuario(Base):
    __tablename__ = "usuarios"

    id            = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    nombre        = Column(String(150), nullable=False)
    email         = Column(String(255), nullable=False, unique=True)
    password_hash = Column(String(255), nullable=False)
    rol           = Column(String(50), nullable=False, default="ventas")
    activo        = Column(Boolean, nullable=False, default=True)
    # Contraseña puesta por otro (alta, reseteo o ADMIN_PASSWORD): hay que cambiarla al entrar
    clave_temporal = Column(Boolean, nullable=False, default=False, server_default="false")
    # Va dentro del token; al subirla se cierran todas las sesiones abiertas del usuario
    sesion_version = Column(Integer, nullable=False, default=0, server_default="0")
    created_at    = Column(DateTime(timezone=True), server_default=func.now())
    updated_at    = Column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now())

    __table_args__ = (
        CheckConstraint("rol IN ('admin', 'administracion', 'ventas', 'consulta')", name="chk_usuarios_rol"),
    )


class IntentoLogin(Base):
    """Ingresos fallidos por email (exista o no el usuario), para frenar a quien prueba contraseñas."""
    __tablename__ = "intentos_login"

    email           = Column(String(255), primary_key=True)
    fallos          = Column(Integer, nullable=False, default=0)
    ultimo_fallo    = Column(DateTime(timezone=True), nullable=False, server_default=func.now())
    bloqueado_hasta = Column(DateTime(timezone=True), nullable=True)
