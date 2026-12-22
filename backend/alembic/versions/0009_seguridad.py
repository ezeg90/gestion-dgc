"""Seguridad: roles definidos, contraseñas temporales, cierre de sesiones y freno al login

Revision ID: 0009_seguridad
Revises: 0008_contabilidad

Los usuarios que no son admin pasan al rol "administracion", que conserva lo
que ya podían hacer salvo cambiar la configuración del negocio. El admin
después baja a "ventas" o "consulta" a quien corresponda.
"""
from alembic import op
import sqlalchemy as sa

revision = "0009_seguridad"
down_revision = "0008_contabilidad"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("usuarios", sa.Column("clave_temporal", sa.Boolean(), nullable=False, server_default=sa.text("false")))
    op.add_column("usuarios", sa.Column("sesion_version", sa.Integer(), nullable=False, server_default="0"))
    op.execute("UPDATE usuarios SET rol = 'administracion' WHERE rol NOT IN ('admin', 'ventas', 'consulta')")
    op.create_check_constraint("chk_usuarios_rol", "usuarios",
                               "rol IN ('admin', 'administracion', 'ventas', 'consulta')")
    op.create_table(
        "intentos_login",
        sa.Column("email", sa.String(255), primary_key=True),
        sa.Column("fallos", sa.Integer(), nullable=False),
        sa.Column("ultimo_fallo", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("bloqueado_hasta", sa.DateTime(timezone=True), nullable=True),
    )


def downgrade() -> None:
    op.drop_table("intentos_login")
    op.drop_constraint("chk_usuarios_rol", "usuarios", type_="check")
    op.drop_column("usuarios", "sesion_version")
    op.drop_column("usuarios", "clave_temporal")
