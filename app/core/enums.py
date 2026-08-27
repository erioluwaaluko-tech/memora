"""
Shared vocabulary for the Memora Learning Loop.

These enums are the ENTIRE fixed vocabulary of the system. They are
intentionally generic and domain-blind: nothing here mentions networking,
cybersecurity, or any other seeded subject matter. New domains must be
expressible using only these categories — if a new domain seems to need a
new relationship type or a new status, that's a signal to reconsider the
domain's data (put it in a concept's `definition`/`metadata`) rather than
extend this file.

Both the SQLAlchemy models (app/models) and the Pydantic schemas
(app/schemas) import from here, so there is exactly one definition of each
category in the codebase.
"""
from enum import Enum


class RelationType(str, Enum):
    """Fixed set of relationship types between concepts in the knowledge graph."""

    PREREQUISITE_OF = "PREREQUISITE_OF"
    DEPENDS_ON = "DEPENDS_ON"
    RELATED_TO = "RELATED_TO"
    PART_OF = "PART_OF"
    APPLIED_IN = "APPLIED_IN"


class KnowledgeStatus(str, Enum):
    """Knowledge Health status for a single learner/concept pair."""

    UNKNOWN = "UNKNOWN"
    LEARNING = "LEARNING"
    STRONG = "STRONG"
    STABLE = "STABLE"
    FADING = "FADING"
    WEAK = "WEAK"


class QuestionType(str, Enum):
    MCQ = "MCQ"
    SHORT_ANSWER = "SHORT_ANSWER"


class ContextDistance(str, Enum):
    """
    How far a generated question's framing sits from how the concept was
    originally taught. Decided at CHALLENGE generation time by construction
    (which relationship edge / how many hops), not inferred afterward from
    the answer. This is what makes Transfer Analysis deterministic.
    """

    SAME = "SAME"
    APPLIED = "APPLIED"
    NOVEL = "NOVEL"


class OutcomeLabel(str, Enum):
    """Result of EVALUATE, combining correctness with context_distance."""

    RECALL_SUCCESS = "RECALL_SUCCESS"
    RECALL_FAILURE = "RECALL_FAILURE"
    APPLICATION_SUCCESS = "APPLICATION_SUCCESS"
    APPLICATION_FAILURE = "APPLICATION_FAILURE"
    TRANSFER_SUCCESS = "TRANSFER_SUCCESS"
    TRANSFER_FAILURE = "TRANSFER_FAILURE"
    MISCONCEPTION = "MISCONCEPTION"


class LoopStatus(str, Enum):
    """Where a given recall_event currently sits in the Learning Loop."""

    SCANNED = "SCANNED"
    SURFACED = "SURFACED"
    CHALLENGED = "CHALLENGED"
    EVALUATED = "EVALUATED"
    INTERVENED = "INTERVENED"
    RESOLVED = "RESOLVED"


class TransferRung(str, Enum):
    """Current standing on the recall -> application -> transfer ladder."""

    NONE = "NONE"
    RECALL = "RECALL"
    APPLICATION = "APPLICATION"
    TRANSFER = "TRANSFER"


class RecallReasonCode(str, Enum):
    """
    Fixed vocabulary explaining what happened to a concept during SCAN.
    Every concept in the graph ends up tagged with exactly one of these —
    nothing is silently dropped. This is what makes the Recall Engine's
    decision fully inspectable and is the direct input to the future
    "Why Now?" explanation (Phase 4).
    """

    SURFACED = "SURFACED"
    BELOW_THRESHOLD = "BELOW_THRESHOLD"
    IS_CURRENT_TOPIC = "IS_CURRENT_TOPIC"
    NOT_GRAPH_RELEVANT = "NOT_GRAPH_RELEVANT"
    NO_RECALL_HISTORY = "NO_RECALL_HISTORY"
