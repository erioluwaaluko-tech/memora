from sqlalchemy import Float, String
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base


class Concept(Base):
    """
    A single learnable concept.

    IMPORTANT (domain-generality constraint): this schema must stay generic.
    Do NOT add domain-flavored columns (e.g. `port_number`, `subnet_mask`).
    Anything domain-specific belongs inside `definition` (free text) or
    `metadata_json` (opaque JSON blob), never as a typed column. The loop
    logic that reads Concept rows must work identically regardless of what
    domain populated them.
    """

    __tablename__ = "concepts"

    id: Mapped[str] = mapped_column(String, primary_key=True)
    name: Mapped[str] = mapped_column(String, nullable=False)
    definition: Mapped[str] = mapped_column(String, nullable=False)
    importance: Mapped[float] = mapped_column(Float, nullable=False)
    difficulty: Mapped[float] = mapped_column(Float, nullable=False)
    # Opaque, domain-owned extensibility point. Never read by core loop logic.
    metadata_json: Mapped[str | None] = mapped_column(String, nullable=True)
