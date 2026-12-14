"""Contabilidad básica: plan de cuentas, asientos y líneas

Revision ID: 0008_contabilidad
Revises: 0007_enlaces_compartidos

Carga el plan de cuentas estándar. Los asientos se generan solos desde esta
versión en adelante (las operaciones anteriores no se contabilizan).
"""
from alembic import op
import sqlalchemy as sa

revision = "0008_contabilidad"
down_revision = "0007_enlaces_compartidos"
branch_labels = None
depends_on = None


def upgrade() -> None:
    cuentas = op.create_table(
        "cuentas_contables",
        sa.Column("codigo", sa.String(20), primary_key=True),
        sa.Column("nombre", sa.String(120), nullable=False),
        sa.Column("tipo", sa.String(20), nullable=False),
        sa.Column("imputable", sa.Boolean(), nullable=False, server_default=sa.text("true")),
        sa.CheckConstraint("tipo IN ('activo', 'pasivo', 'patrimonio', 'ingreso', 'egreso')", name="chk_cuentas_tipo"),
    )
    op.create_table(
        "asientos",
        sa.Column("id", sa.UUID(), primary_key=True),
        sa.Column("numero", sa.Integer(), nullable=False),
        sa.Column("fecha", sa.Date(), server_default=sa.text("CURRENT_DATE"), nullable=False),
        sa.Column("descripcion", sa.Text(), nullable=False),
        sa.Column("origen_tipo", sa.String(30), nullable=True),
        sa.Column("origen_id", sa.UUID(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=True),
    )
    op.create_index("ix_asientos_numero", "asientos", ["numero"])
    op.create_index("ix_asientos_origen_id", "asientos", ["origen_id"])
    op.create_table(
        "asiento_lineas",
        sa.Column("id", sa.UUID(), primary_key=True),
        sa.Column("asiento_id", sa.UUID(), sa.ForeignKey("asientos.id", ondelete="CASCADE"), nullable=False),
        sa.Column("cuenta_codigo", sa.String(20), sa.ForeignKey("cuentas_contables.codigo", ondelete="RESTRICT"), nullable=False),
        sa.Column("debe", sa.Numeric(14, 2), nullable=False, server_default="0"),
        sa.Column("haber", sa.Numeric(14, 2), nullable=False, server_default="0"),
        sa.Column("orden", sa.Integer(), nullable=False, server_default="0"),
        sa.CheckConstraint("debe >= 0 AND haber >= 0 AND (debe > 0 OR haber > 0)", name="chk_linea_importe"),
    )
    op.create_index("ix_asiento_lineas_asiento_id", "asiento_lineas", ["asiento_id"])

    from app.modules.contabilidad.plan import PLAN_BASICO
    op.bulk_insert(cuentas, [
        {"codigo": c, "nombre": n, "tipo": t, "imputable": i} for c, n, t, i in PLAN_BASICO
    ])


def downgrade() -> None:
    op.drop_table("asiento_lineas")
    op.drop_index("ix_asientos_origen_id", table_name="asientos")
    op.drop_index("ix_asientos_numero", table_name="asientos")
    op.drop_table("asientos")
    op.drop_table("cuentas_contables")
