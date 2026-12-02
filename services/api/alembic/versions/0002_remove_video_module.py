"""remove video module

The product no longer includes video generation. Drops `video_jobs` and removes video data:
video jobs/assets, the `video:use` permission, the video config key and video model-registry rows.

Revision ID: 0002
Revises: 0001
Create Date: 2026-12-02
"""
import sqlalchemy as sa
from alembic import op

revision = "0002"
down_revision = "0001"
branch_labels = None
depends_on = None


def upgrade() -> None:
    conn = op.get_bind()
    # Data clean-up first: rows with job_type 'video' can no longer be loaded by the application.
    conn.execute(sa.text("DELETE FROM video_jobs"))
    conn.execute(sa.text("UPDATE generated_assets SET parent_image_id = NULL WHERE parent_image_id IN "
                         "(SELECT id FROM generated_assets WHERE kind = 'video')"))
    conn.execute(sa.text("DELETE FROM generated_assets WHERE kind = 'video'"))
    conn.execute(sa.text("DELETE FROM generation_parameters WHERE job_id IN "
                         "(SELECT id FROM generation_jobs WHERE job_type = 'video')"))
    conn.execute(sa.text("DELETE FROM generation_jobs WHERE job_type = 'video'"))
    conn.execute(sa.text("DELETE FROM role_permissions WHERE permission_id IN "
                         "(SELECT id FROM permissions WHERE code = 'video:use')"))
    conn.execute(sa.text("DELETE FROM permissions WHERE code = 'video:use'"))
    conn.execute(sa.text("DELETE FROM system_config WHERE key = 'video.max_duration_seconds'"))
    conn.execute(sa.text("DELETE FROM model_registry WHERE task = 'video'"))
    conn.execute(sa.text("DELETE FROM usage_quotas WHERE metric = 'monthly_video_seconds'"))

    with op.batch_alter_table("video_jobs") as batch_op:
        batch_op.drop_index("ix_video_jobs_created_at")
        batch_op.drop_index("ix_video_jobs_org_id")
        batch_op.drop_index("ix_video_jobs_owner_id")
    op.drop_table("video_jobs")


def downgrade() -> None:
    # Restores the (empty) table structure only; deleted video data is not recoverable.
    op.create_table(
        "video_jobs",
        sa.Column("generation_job_id", sa.Uuid(), nullable=True),
        sa.Column("source_image_id", sa.Uuid(), nullable=True),
        sa.Column("mode", sa.String(length=30), nullable=False),
        sa.Column("preset", sa.String(length=50), nullable=True),
        sa.Column("resolution", sa.String(length=20), nullable=False),
        sa.Column("duration_seconds", sa.Float(), nullable=False),
        sa.Column("fps", sa.Integer(), nullable=False),
        sa.Column("script_text", sa.Text(), nullable=True),
        sa.Column("audio_key", sa.String(length=500), nullable=True),
        sa.Column("output_key", sa.String(length=500), nullable=True),
        sa.Column("preview_key", sa.String(length=500), nullable=True),
        sa.Column("status", sa.String(length=9), nullable=False),
        sa.Column("owner_id", sa.Uuid(), nullable=False),
        sa.Column("org_id", sa.Uuid(), nullable=False),
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["generation_job_id"], ["generation_jobs.id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["org_id"], ["organizations.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["owner_id"], ["users.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["source_image_id"], ["generated_assets.id"], ondelete="SET NULL"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_video_jobs_owner_id", "video_jobs", ["owner_id"])
    op.create_index("ix_video_jobs_org_id", "video_jobs", ["org_id"])
    op.create_index("ix_video_jobs_created_at", "video_jobs", ["created_at"])
