"""Validation gate. Every proposal passes here before anything reaches the graph writer.

Rules, in order:
1. Closed vocabularies: entity types and predicates come from contracts.ENTITY_TYPES and PREDICATES.
2. Grounding: an entity's mention and a relation's evidence must appear verbatim (after Unicode and whitespace
   normalisation, case-insensitive) inside the chunk the model was given. Invented facts are dropped.
3. Referential integrity: a relation may only connect entities that were accepted for the same chunk.
4. Bounds: a chunk contributes at most MAX_ENTITIES entities and MAX_RELATIONS relations; duplicates collapse.

Rejections carry reason codes, which are counted and exposed as metrics. They never echo chunk text.
"""

import re
import unicodedata
from dataclasses import dataclass, field

from ..contracts import ENTITY_TYPES, PREDICATES
from .base import ExtractionProposal

MAX_ENTITIES = 50
MAX_RELATIONS = 100
_CONTROL = re.compile(r"[\x00-\x1f\x7f]")
_EDGE_PUNCTUATION = " .,;:!?\"'()[]"


def squash(text: str) -> str:
    """Unicode-normalise, casefold and collapse whitespace. Used for grounding comparisons."""
    return re.sub(r"\s+", " ", unicodedata.normalize("NFKC", text).casefold()).strip()


def canonical_key(name: str) -> str:
    return squash(name).strip(_EDGE_PUNCTUATION)


@dataclass(frozen=True)
class ValidatedNode:
    key: str
    name: str
    entity_type: str
    description: str


@dataclass(frozen=True)
class ValidatedEdge:
    source_key: str
    predicate: str
    target_key: str
    evidence: str


@dataclass
class ValidatedExtraction:
    nodes: list[ValidatedNode] = field(default_factory=list)
    edges: list[ValidatedEdge] = field(default_factory=list)
    rejections: dict[str, int] = field(default_factory=dict)

    @property
    def rejected_count(self) -> int:
        return sum(self.rejections.values())

    def reject(self, reason: str) -> None:
        self.rejections[reason] = self.rejections.get(reason, 0) + 1


class ProposalValidator:
    def __init__(self, max_entities: int = MAX_ENTITIES, max_relations: int = MAX_RELATIONS) -> None:
        self.max_entities = max_entities
        self.max_relations = max_relations

    def validate(self, proposal: ExtractionProposal, chunk_text: str) -> ValidatedExtraction:
        result = ValidatedExtraction()
        for reason in proposal.schema_rejections:
            result.reject(reason)
        haystack = squash(chunk_text)

        accepted: dict[str, ValidatedNode] = {}
        for entity in proposal.entities:
            name = entity.name.strip()
            if _CONTROL.search(name) or not name:
                result.reject("entity_name_invalid")
                continue
            if entity.entity_type not in ENTITY_TYPES:
                result.reject("entity_type_unknown")
                continue
            probe = squash(entity.mention or name)
            if not probe or probe not in haystack:
                result.reject("entity_ungrounded")
                continue
            key = canonical_key(name)
            if not key:
                result.reject("entity_name_invalid")
                continue
            if key in accepted:
                result.reject("entity_duplicate")
                continue
            if len(accepted) >= self.max_entities:
                result.reject("entity_limit")
                continue
            accepted[key] = ValidatedNode(key, name, entity.entity_type, _CONTROL.sub(" ", entity.description))
        result.nodes = list(accepted.values())

        seen: set[tuple[str, str, str]] = set()
        for relation in proposal.relations:
            source, target = canonical_key(relation.source), canonical_key(relation.target)
            if relation.predicate not in PREDICATES:
                result.reject("relation_predicate_unknown")
                continue
            if source not in accepted or target not in accepted:
                result.reject("relation_endpoint_unknown")
                continue
            if source == target:
                result.reject("relation_self_loop")
                continue
            if squash(relation.evidence) not in haystack:
                result.reject("relation_ungrounded")
                continue
            triple = (source, relation.predicate, target)
            if triple in seen:
                result.reject("relation_duplicate")
                continue
            if len(result.edges) >= self.max_relations:
                result.reject("relation_limit")
                continue
            seen.add(triple)
            result.edges.append(
                ValidatedEdge(source, relation.predicate, target, _CONTROL.sub(" ", relation.evidence).strip())
            )
        return result
