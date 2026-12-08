"""Create isolated PostgreSQL namespaces for the domain modules.

Revision ID: 0001_module_schemas
Revises:
"""
from alembic import op
from sqlalchemy.engine import Connection


revision = "0001_module_schemas"
down_revision = None
branch_labels = None
depends_on = None


def upgrade() -> None:
    connection: Connection = op.get_bind()
    if connection.dialect.name == "postgresql":
        for schema in ("auth", "warehouse", "smart_home", "audit"):
            op.execute(f'CREATE SCHEMA IF NOT EXISTS "{schema}"')


def downgrade() -> None:
    connection: Connection = op.get_bind()
    if connection.dialect.name == "postgresql":
        # No CASCADE: fail safely if a later migration still owns objects here.
        for schema in ("audit", "smart_home", "warehouse", "auth"):
            op.execute(f'DROP SCHEMA IF EXISTS "{schema}"')
