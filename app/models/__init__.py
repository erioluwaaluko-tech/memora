"""
Importing this package registers every ORM model on Base.metadata, which is
required before calling Base.metadata.create_all(). Keep this list in sync
whenever a new model file is added.
"""
from app.models.base import Base  # noqa: F401
from app.models.learner import Learner  # noqa: F401
from app.models.concept import Concept  # noqa: F401
from app.models.relationship import ConceptRelationship  # noqa: F401
from app.models.learner_state import LearnerConceptState  # noqa: F401
from app.models.session import LearningSession  # noqa: F401
from app.models.question import Question  # noqa: F401
from app.models.assessment import Assessment  # noqa: F401
from app.models.intervention import Intervention  # noqa: F401
from app.models.recall_event import RecallEvent  # noqa: F401
from app.models.knowledge_health import KnowledgeHealthSnapshot  # noqa: F401
from app.models.why_now import WhyNowExplanationRecord  # noqa: F401

__all__ = [
    "Base",
    "Learner",
    "Concept",
    "ConceptRelationship",
    "LearnerConceptState",
    "LearningSession",
    "Question",
    "Assessment",
    "Intervention",
    "RecallEvent",
    "KnowledgeHealthSnapshot",
    "WhyNowExplanationRecord",
]
