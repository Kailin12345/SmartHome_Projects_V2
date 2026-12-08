"""Add NFC bindings for warehouses and locations."""
from alembic import op
import sqlalchemy as sa

revision = "20261209_warehouse_location_nfc"
down_revision = "20261208_sync_device_fields"
branch_labels = None
depends_on = None


def upgrade() -> None:
    for table, column, foreign in (
        ("warehouse_nfc_tags", "warehouse_id", "warehouse.warehouses.id"),
        ("location_nfc_tags", "location_id", "warehouse.locations.id"),
    ):
        op.create_table(
            table,
            sa.Column("id", sa.Uuid(), nullable=False),
            sa.Column(column, sa.Uuid(), nullable=False),
            sa.Column("uid_fingerprint", sa.String(length=128), nullable=False),
            sa.Column("fingerprint_key_version", sa.String(length=32), nullable=False),
            sa.Column("status", sa.String(length=20), server_default="active", nullable=False),
            sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
            sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
            sa.CheckConstraint("status IN ('active', 'disabled', 'lost')", name=f"valid_status_{table}"),
            sa.ForeignKeyConstraint([column], [foreign], ondelete="CASCADE"),
            sa.PrimaryKeyConstraint("id"),
            sa.UniqueConstraint("uid_fingerprint"),
            schema="warehouse",
        )


def downgrade() -> None:
    op.drop_table("location_nfc_tags", schema="warehouse")
    op.drop_table("warehouse_nfc_tags", schema="warehouse")
