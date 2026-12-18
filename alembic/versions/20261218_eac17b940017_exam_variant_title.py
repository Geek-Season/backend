"""Подпись готового варианта в истории пробников."""
import sqlalchemy as sa
from alembic import op

revision = "eac17b940017"
down_revision = "d7f2027a0016"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column("exam_sessions", sa.Column("variant_title", sa.String(100), nullable=True))


def downgrade():
    op.drop_column("exam_sessions", "variant_title")
