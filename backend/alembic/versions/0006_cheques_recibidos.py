"""Cartera de cheques recibidos de clientes

Revision ID: 0006_cheques_recibidos
Revises: 0005_cobros
"""
from alembic import op
import sqlalchemy as sa

revision = "0006_cheques_recibidos"
down_revision = "0005_cobros"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "cheques_recibidos",
        sa.Column("id", sa.UUID(), primary_key=True),
        sa.Column("tipo", sa.String(10), nullable=False),
        sa.Column("banco", sa.String(100), nullable=False),
        sa.Column("sucursal", sa.String(100), nullable=True),
        sa.Column("numero", sa.String(50), nullable=False),
        sa.Column("cuit_librador", sa.String(20), nullable=True),
        sa.Column("librador", sa.String(200), nullable=True),
        sa.Column("monto", sa.Numeric(12, 2), nullable=False),
        sa.Column("fecha_emision", sa.Date(), nullable=True),
        sa.Column("fecha_pago", sa.Date(), nullable=False),
        sa.Column("cliente_id", sa.UUID(), sa.ForeignKey("clientes.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("cobro_id", sa.UUID(), sa.ForeignKey("cobros.id", ondelete="SET NULL"), nullable=True),
        sa.Column("estado", sa.String(20), nullable=False, server_default="en_cartera"),
        sa.Column("fecha_deposito", sa.Date(), nullable=True),
        sa.Column("proveedor_id", sa.UUID(), sa.ForeignKey("proveedores.id", ondelete="SET NULL"), nullable=True),
        sa.Column("observaciones", sa.Text(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=True),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=True),
        sa.CheckConstraint("monto > 0", name="chk_cheques_recibidos_monto"),
        sa.CheckConstraint("tipo IN ('fisico', 'echeq')", name="chk_cheques_recibidos_tipo"),
        sa.CheckConstraint(
            "estado IN ('en_cartera', 'depositado', 'acreditado', 'rechazado', 'endosado')",
            name="chk_cheques_recibidos_estado",
        ),
    )
    op.create_index("ix_cheques_recibidos_cliente_id", "cheques_recibidos", ["cliente_id"])


def downgrade() -> None:
    op.drop_index("ix_cheques_recibidos_cliente_id", table_name="cheques_recibidos")
    op.drop_table("cheques_recibidos")
