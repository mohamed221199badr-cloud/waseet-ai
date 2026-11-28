"""m015: optional emoji and photo link per menu item (dashboard menu redesign).

Additive and nullable: the live bot never reads these columns, so the old and new code
both run fine against either schema. No image bytes are stored, only a short emoji and
an http(s) link.
"""

from alembic import op
import sqlalchemy as sa

revision = "m015_item_emoji_photo_url"
down_revision = "m014_category_photos"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("menu_items", sa.Column("emoji", sa.String(length=16), nullable=True))
    op.add_column("menu_items", sa.Column("photo_url", sa.String(length=500), nullable=True))


def downgrade() -> None:
    op.drop_column("menu_items", "photo_url")
    op.drop_column("menu_items", "emoji")
