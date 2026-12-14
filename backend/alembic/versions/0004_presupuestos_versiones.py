"""Presupuestos: número, versiones y validez configurable

Revision ID: 0004_presupuestos_versiones
Revises: 0003_auditoria

- presupuestos.numero: número correlativo que comparten todas las versiones.
- presupuestos.version / presupuesto_anterior_id: cada cambio después de
  enviado genera una versión nueva; la anterior queda como "reemplazado".
- config_negocio.validez_presupuesto_dias: días de validez que se imprimen al
  pie (15 por defecto), configurable por cliente.
"""
from alembic import op
import sqlalchemy as sa

revision = "0004_presupuestos_versiones"
down_revision = "0003_auditoria"
branch_labels = None
depends_on = None

ESTADOS_VIEJOS = "estado IN ('borrador', 'enviado', 'aprobado', 'rechazado')"
ESTADOS_NUEVOS = "estado IN ('borrador', 'enviado', 'aprobado', 'rechazado', 'reemplazado')"


def upgrade() -> None:
    op.add_column("presupuestos", sa.Column("numero", sa.Integer(), nullable=True))
    op.add_column("presupuestos", sa.Column("version", sa.Integer(), nullable=False, server_default="1"))
    op.add_column("presupuestos", sa.Column("presupuesto_anterior_id", sa.UUID(), nullable=True))
    op.create_foreign_key(
        "fk_presupuestos_anterior", "presupuestos", "presupuestos",
        ["presupuesto_anterior_id"], ["id"], ondelete="SET NULL",
    )
    # Numerar los presupuestos que ya existan, por orden de creación
    op.execute("""
        UPDATE presupuestos p SET numero = n.rn
        FROM (SELECT id, row_number() OVER (ORDER BY created_at, id) AS rn FROM presupuestos) n
        WHERE p.id = n.id
    """)
    op.alter_column("presupuestos", "numero", nullable=False)
    op.create_index("ix_presupuestos_numero", "presupuestos", ["numero"])
    op.drop_constraint("chk_presupuestos_estado", "presupuestos", type_="check")
    op.create_check_constraint("chk_presupuestos_estado", "presupuestos", ESTADOS_NUEVOS)

    op.add_column("config_negocio", sa.Column(
        "validez_presupuesto_dias", sa.SmallInteger(), nullable=False, server_default="15",
    ))


def downgrade() -> None:
    op.drop_column("config_negocio", "validez_presupuesto_dias")
    op.execute("UPDATE presupuestos SET estado = 'rechazado' WHERE estado = 'reemplazado'")
    op.drop_constraint("chk_presupuestos_estado", "presupuestos", type_="check")
    op.create_check_constraint("chk_presupuestos_estado", "presupuestos", ESTADOS_VIEJOS)
    op.drop_index("ix_presupuestos_numero", table_name="presupuestos")
    op.drop_constraint("fk_presupuestos_anterior", "presupuestos", type_="foreignkey")
    op.drop_column("presupuestos", "presupuesto_anterior_id")
    op.drop_column("presupuestos", "version")
    op.drop_column("presupuestos", "numero")
