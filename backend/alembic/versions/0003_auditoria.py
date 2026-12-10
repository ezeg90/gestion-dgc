"""Log de auditoría (tabla append-only)

Revision ID: 0003_auditoria
Revises: 0002_presupuestos
"""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision = "0003_auditoria"
down_revision = "0002_presupuestos"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "auditoria",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("fecha", sa.DateTime(timezone=True), nullable=False,
                  server_default=sa.text("clock_timestamp()")),
        sa.Column("usuario_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("usuario_email", sa.String(255), nullable=True),
        sa.Column("tipo", sa.String(20), nullable=False),
        sa.Column("accion", sa.String(60), nullable=False),
        sa.Column("entidad", sa.String(80), nullable=False),
        sa.Column("entidad_id", sa.String(64), nullable=True),
        sa.Column("descripcion", sa.Text(), nullable=True),
        sa.Column("cambios", postgresql.JSONB(), nullable=True),
        sa.Column("request_id", sa.String(36), nullable=True),
        sa.Column("ip", sa.String(64), nullable=True),
        sa.Column("metodo", sa.String(10), nullable=True),
        sa.Column("ruta", sa.String(255), nullable=True),
    )
    op.create_index("ix_auditoria_fecha", "auditoria", ["fecha"])
    op.create_index("ix_auditoria_entidad", "auditoria", ["entidad", "entidad_id"])
    op.create_index("ix_auditoria_usuario", "auditoria", ["usuario_id"])
    op.create_index("ix_auditoria_request", "auditoria", ["request_id"])

    # Append-only: la base rechaza UPDATE y DELETE sobre el log, aunque
    # alguien lo intente por fuera de la app. Una depuración futura tendrá
    # que hacerse con una migración que desactive el trigger a propósito.
    op.execute("""
        CREATE OR REPLACE FUNCTION auditoria_solo_insert() RETURNS trigger AS $$
        BEGIN
            RAISE EXCEPTION 'La tabla auditoria es de solo inserción';
        END;
        $$ LANGUAGE plpgsql;
    """)
    op.execute("""
        CREATE TRIGGER trg_auditoria_solo_insert
        BEFORE UPDATE OR DELETE ON auditoria
        FOR EACH ROW EXECUTE FUNCTION auditoria_solo_insert();
    """)


def downgrade() -> None:
    op.execute("DROP TRIGGER IF EXISTS trg_auditoria_solo_insert ON auditoria")
    op.execute("DROP FUNCTION IF EXISTS auditoria_solo_insert()")
    op.drop_index("ix_auditoria_request", table_name="auditoria")
    op.drop_index("ix_auditoria_usuario", table_name="auditoria")
    op.drop_index("ix_auditoria_entidad", table_name="auditoria")
    op.drop_index("ix_auditoria_fecha", table_name="auditoria")
    op.drop_table("auditoria")
