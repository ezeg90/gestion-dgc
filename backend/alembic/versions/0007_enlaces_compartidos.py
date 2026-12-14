"""Links públicos con vencimiento para compartir comprobantes

Revision ID: 0007_enlaces_compartidos
Revises: 0006_cheques_recibidos
"""
from alembic import op
import sqlalchemy as sa

revision = "0007_enlaces_compartidos"
down_revision = "0006_cheques_recibidos"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "enlaces_compartidos",
        sa.Column("token", sa.String(64), primary_key=True),
        sa.Column("tipo", sa.String(20), nullable=False),
        sa.Column("objeto_id", sa.UUID(), nullable=False),
        sa.Column("vence", sa.Date(), nullable=False),
        sa.Column("usuario_id", sa.UUID(), sa.ForeignKey("usuarios.id", ondelete="SET NULL"), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=True),
        sa.CheckConstraint("tipo IN ('presupuesto', 'pedido', 'remito')", name="chk_enlaces_tipo"),
    )


def downgrade() -> None:
    op.drop_table("enlaces_compartidos")
