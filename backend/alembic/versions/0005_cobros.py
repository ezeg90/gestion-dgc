"""Cobros con forma de pago y deuda única por pedido

Revision ID: 0005_cobros
Revises: 0004_presupuestos_versiones

- Tabla cobros: cada pago de un cliente final con su forma de pago
  (efectivo, transferencia, cheque, tarjeta, otro), ligado o no a un pedido.
- pedidos.deuda_registrada: el pedido ya generó su deuda (por remito, por
  entrega sin remito o por cobro de contado). Evita deuda duplicada.
"""
from alembic import op
import sqlalchemy as sa

revision = "0005_cobros"
down_revision = "0004_presupuestos_versiones"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("pedidos", sa.Column(
        "deuda_registrada", sa.Boolean(), nullable=False, server_default=sa.text("false"),
    ))
    # Los pedidos que ya están en un remito vigente ya generaron su deuda
    op.execute("""
        UPDATE pedidos SET deuda_registrada = true
        WHERE id IN (
            SELECT rp.pedido_id FROM remito_pedidos rp
            JOIN remitos r ON r.id = rp.remito_id
            WHERE r.estado <> 'anulado'
        )
    """)
    op.create_table(
        "cobros",
        sa.Column("id", sa.UUID(), primary_key=True),
        sa.Column("cliente_id", sa.UUID(), sa.ForeignKey("clientes.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("pedido_id", sa.UUID(), sa.ForeignKey("pedidos.id", ondelete="SET NULL"), nullable=True),
        sa.Column("fecha", sa.Date(), server_default=sa.text("CURRENT_DATE"), nullable=False),
        sa.Column("monto", sa.Numeric(12, 2), nullable=False),
        sa.Column("forma_pago", sa.String(20), nullable=False),
        sa.Column("observaciones", sa.Text(), nullable=True),
        sa.Column("movimiento_id", sa.UUID(), sa.ForeignKey("movimientos_cta_cte.id", ondelete="SET NULL"), nullable=True),
        sa.Column("usuario_id", sa.UUID(), sa.ForeignKey("usuarios.id", ondelete="SET NULL"), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=True),
        sa.CheckConstraint("monto > 0", name="chk_cobros_monto_positivo"),
        sa.CheckConstraint(
            "forma_pago IN ('efectivo', 'transferencia', 'cheque', 'tarjeta', 'otro')",
            name="chk_cobros_forma_pago",
        ),
    )
    op.create_index("ix_cobros_cliente_id", "cobros", ["cliente_id"])
    op.create_index("ix_cobros_pedido_id", "cobros", ["pedido_id"])


def downgrade() -> None:
    op.drop_index("ix_cobros_pedido_id", table_name="cobros")
    op.drop_index("ix_cobros_cliente_id", table_name="cobros")
    op.drop_table("cobros")
    op.drop_column("pedidos", "deuda_registrada")
