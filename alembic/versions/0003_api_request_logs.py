"""api request logs

Revision ID: 0003_api_request_logs
Revises: 0002_webhook_events_lease
Create Date: 2027-01-02 00:00:00
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "0003_api_request_logs"
down_revision = "0002_webhook_events_lease"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "api_request_logs",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column(
            "application_id",
            sa.Uuid(),
            sa.ForeignKey("applications.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column("method", sa.String(length=10), nullable=False),
        sa.Column("path", sa.String(length=500), nullable=False),
        sa.Column("status_code", sa.Integer(), nullable=False),
        sa.Column("latency_ms", sa.Float(), nullable=False),
        sa.Column("request_id", sa.String(length=64), nullable=True),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
    )
    op.create_index("ix_api_request_logs_application_id", "api_request_logs", ["application_id"])
    op.create_index("ix_api_request_logs_created_at", "api_request_logs", ["created_at"])
    op.create_index(
        "ix_api_request_logs_application_id_created_at",
        "api_request_logs",
        ["application_id", "created_at"],
    )


def downgrade() -> None:
    op.drop_index("ix_api_request_logs_application_id_created_at", table_name="api_request_logs")
    op.drop_index("ix_api_request_logs_created_at", table_name="api_request_logs")
    op.drop_index("ix_api_request_logs_application_id", table_name="api_request_logs")
    op.drop_table("api_request_logs")
