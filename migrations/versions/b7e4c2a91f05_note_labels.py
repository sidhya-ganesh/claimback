"""saved note labels on shipments

Revision ID: b7e4c2a91f05
Revises: 603135603838
Create Date: 2027-01-01 11:40:00

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

revision: str = "b7e4c2a91f05"
down_revision: Union[str, Sequence[str], None] = "603135603838"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Each note is labeled once, at upload, and the label is kept here."""
    op.add_column("shipments", sa.Column("note_label", sa.String(length=32), nullable=True))
    op.add_column("shipments", sa.Column("note_confidence", sa.Float(), nullable=True))
    op.add_column("shipments", sa.Column("note_source", sa.String(length=16), nullable=True))


def downgrade() -> None:
    op.drop_column("shipments", "note_source")
    op.drop_column("shipments", "note_confidence")
    op.drop_column("shipments", "note_label")
