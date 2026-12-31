"""webhook event identity and delivery lease

Revision ID: 0002_webhook_events_lease
Revises: 0001_initial_platform
Create Date: 2026-12-31 00:00:00
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "0002_webhook_events_lease"
down_revision = "0001_initial_platform"
branch_labels = None
depends_on = None


def upgrade() -> None:
    with op.batch_alter_table("webhook_deliveries") as batch:
        batch.add_column(sa.Column("event_id", sa.String(length=64), nullable=True))
        batch.add_column(
            sa.Column(
                "event_type",
                sa.String(length=40),
                nullable=False,
                server_default="ocr.request",
            )
        )
        batch.add_column(sa.Column("delivered_at", sa.DateTime(timezone=True), nullable=True))
        batch.add_column(sa.Column("last_status_code", sa.Integer(), nullable=True))
        batch.add_column(sa.Column("lease_owner", sa.String(length=200), nullable=True))
        batch.add_column(sa.Column("lease_expires_at", sa.DateTime(timezone=True), nullable=True))

    bind = op.get_bind()
    if bind.dialect.name == "postgresql":
        op.execute(
            "UPDATE webhook_deliveries SET event_id = 'evt_' || replace(id::text, '-', '') "
            "WHERE event_id IS NULL"
        )
    else:
        op.execute(
            "UPDATE webhook_deliveries SET event_id = 'evt_' || replace(id, '-', '') "
            "WHERE event_id IS NULL"
        )

    with op.batch_alter_table("webhook_deliveries") as batch:
        batch.alter_column("event_id", existing_type=sa.String(length=64), nullable=False)
        batch.alter_column(
            "event_type",
            existing_type=sa.String(length=40),
            server_default=None,
        )
        batch.create_unique_constraint("uq_webhook_delivery_job_event", ["job_id", "event_type"])

    op.create_index(
        "ix_webhook_deliveries_event_id", "webhook_deliveries", ["event_id"], unique=True
    )
    op.create_index("ix_webhook_deliveries_event_type", "webhook_deliveries", ["event_type"])
    op.create_index("ix_webhook_deliveries_lease_owner", "webhook_deliveries", ["lease_owner"])
    op.create_index(
        "ix_webhook_deliveries_lease_expires_at",
        "webhook_deliveries",
        ["lease_expires_at"],
    )


def downgrade() -> None:
    op.drop_index("ix_webhook_deliveries_lease_expires_at", table_name="webhook_deliveries")
    op.drop_index("ix_webhook_deliveries_lease_owner", table_name="webhook_deliveries")
    op.drop_index("ix_webhook_deliveries_event_type", table_name="webhook_deliveries")
    op.drop_index("ix_webhook_deliveries_event_id", table_name="webhook_deliveries")
    with op.batch_alter_table("webhook_deliveries") as batch:
        batch.drop_constraint("uq_webhook_delivery_job_event", type_="unique")
        batch.drop_column("lease_expires_at")
        batch.drop_column("lease_owner")
        batch.drop_column("last_status_code")
        batch.drop_column("delivered_at")
        batch.drop_column("event_type")
        batch.drop_column("event_id")
