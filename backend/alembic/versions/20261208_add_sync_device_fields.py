"""Store offline sync device and client timestamps."""
from alembic import op
import sqlalchemy as sa

revision = "20261208_sync_device_fields"
down_revision = "20261207_product_catalog_fields"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("sync_logs", sa.Column("device_id", sa.String(length=160), server_default="unknown", nullable=False), schema="warehouse")
    op.add_column("sync_logs", sa.Column("client_created_at", sa.DateTime(timezone=True), nullable=True), schema="warehouse")


def downgrade() -> None:
    op.drop_column("sync_logs", "client_created_at", schema="warehouse")
    op.drop_column("sync_logs", "device_id", schema="warehouse")
