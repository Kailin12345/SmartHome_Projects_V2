"""Add barcode and low stock threshold to warehouse products."""
from alembic import op
import sqlalchemy as sa

revision = "20261207_product_catalog_fields"
down_revision = "20261207_auth_sessions"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("products", sa.Column("barcode", sa.String(length=80), nullable=True), schema="warehouse")
    op.add_column("products", sa.Column("low_stock_threshold", sa.Numeric(14, 3), server_default="0", nullable=False), schema="warehouse")
    op.create_unique_constraint("uq_products_warehouse_barcode", "products", ["warehouse_id", "barcode"], schema="warehouse")


def downgrade() -> None:
    op.drop_constraint("uq_products_warehouse_barcode", "products", schema="warehouse", type_="unique")
    op.drop_column("products", "low_stock_threshold", schema="warehouse")
    op.drop_column("products", "barcode", schema="warehouse")
