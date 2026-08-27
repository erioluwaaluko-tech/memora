from pydantic import BaseModel, Field

from app.core.enums import RelationType


class RelationshipIn(BaseModel):
    """A directed edge between two concept ids, as it appears in a seed file."""

    source: str
    target: str
    type: RelationType
    weight: float = Field(ge=0.0, le=1.0, default=1.0)


class RelationshipOut(RelationshipIn):
    pass
