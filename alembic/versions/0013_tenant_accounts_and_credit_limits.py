"""
0013_tenant_accounts_and_credit_limits

Revision ID: 0013
Revises: 0012
Create Date: 2026-11-25 23:15:00.000000
"""

from __future__ import annotations

from alembic import op
import sqlalchemy as sa

revision = "0013"
down_revision = "0012"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("tenants", sa.Column("telebirr_account", sa.String(64), nullable=True))
    op.add_column("tenants", sa.Column("cbe_account", sa.String(64), nullable=True))
    op.add_column("tenants", sa.Column("merchant_legal_name", sa.Text(), nullable=True))
    op.add_column("retailers", sa.Column("credit_limit_santim", sa.BigInteger(), nullable=True))


def downgrade() -> None:
    op.drop_column("retailers", "credit_limit_santim")
    op.drop_column("tenants", "merchant_legal_name")
    op.drop_column("tenants", "cbe_account")
    op.drop_column("tenants", "telebirr_account")
