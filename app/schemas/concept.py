from pydantic import BaseModel, Field


class ConceptIn(BaseModel):
    """
    A concept as it appears in a seed file or extraction output.

    Domain-generality constraint: this is the ENTIRE shape a concept is
    allowed to have. `metadata` is a free-form escape hatch for anything
    domain-specific — it is never read by core loop logic (SCAN, CHALLENGE,
    EVALUATE, etc.), only optionally surfaced for display.
    """

    id: str
    name: str
    definition: str
    importance: float = Field(ge=0.0, le=1.0)
    difficulty: float = Field(ge=0.0, le=1.0)
    metadata: dict | None = None


class ConceptOut(ConceptIn):
    """Concept as returned by the API. Identical to ConceptIn for now;
    kept as a separate type since read/write shapes commonly diverge later
    (e.g. adding computed fields) without that being a breaking change."""

    pass
