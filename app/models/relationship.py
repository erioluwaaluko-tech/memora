from sqlalchemy import Float, ForeignKey, Integer, String
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base


class ConceptRelationship(Base):
    """
    A directed, typed edge between two concepts.

    `relation_type` is stored as a plain string matching one of the fixed
    values in app.core.enums.RelationType — never a new domain-specific
    value. Adding a new relation type is a schema/architecture decision, not
    something a seed file should be able to introduce on its own.
    """

    __tablename__ = "concept_relationships"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    source_concept_id: Mapped[str] = mapped_column(
        String, ForeignKey("concepts.id"), nullable=False
    )
    target_concept_id: Mapped[str] = mapped_column(
        String, ForeignKey("concepts.id"), nullable=False
    )
    relation_type: Mapped[str] = mapped_column(String, nullable=False)
    weight: Mapped[float] = mapped_column(Float, nullable=False, default=1.0)
