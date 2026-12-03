"""Deterministic extractor for offline runs and tests. No model, no network, no cost.

It finds lexicon mentions (known names and aliases) in each sentence. Two mentions joined by a relation phrase
such as "depends on" or "is part of" become a relation whose evidence is the sentence itself. It is a
reference point for regression tests, not a model of language: unknown entities are simply not found.
"""

import re
from dataclasses import dataclass

from .base import EntityProposal, ExtractionProposal, RelationProposal

EXTRACTOR_NAME = "fixture-lexicon-v1"

# canonical name -> (entity type, aliases)
LEXICON: dict[str, tuple[str, tuple[str, ...]]] = {
    "Northwind Logistics": ("Organization", ("Northwind",)),
    "Blue Harbor Tools": ("Organization", ()),
    "Operations Team": ("Organization", ()),
    "Order Ledger": ("Product", ()),
    "Route Planner": ("Product", ()),
    "Warehouse Console": ("Product", ()),
    "Customs Broker API": ("Product", ()),
    "Azure OpenAI": ("Product", ()),
    "Azure Container Apps": ("Product", ()),
    "PostgreSQL": ("Technology", ("Postgres",)),
    "pgvector": ("Technology", ()),
    "FastAPI": ("Technology", ()),
    "LangGraph": ("Technology", ()),
    "Finance Policy": ("Policy", ("Finance Policy Handbook",)),
    "Data Retention Policy": ("Policy", ()),
    "Maria Chen": ("Person", ()),
    "Rotterdam Hub": ("Location", ("Rotterdam",)),
    "Lyon Depot": ("Location", ("Lyon",)),
    "Knowledge Graph": ("Concept", ()),
    "Provenance": ("Concept", ()),
}

# surface phrase -> predicate
RELATION_PHRASES: tuple[tuple[str, str], ...] = (
    ("depends on", "depends_on"),
    ("is part of", "part_of"),
    ("works for", "works_for"),
    ("located in", "located_in"),
    ("integrates with", "related_to"),
    ("governs", "governs"),
    ("owns", "owns"),
    ("uses", "uses"),
)

_SENTENCE = re.compile(r"[^\n.!?]+[.!?]?")
_MAX_EVIDENCE = 240


@dataclass(frozen=True)
class _Mention:
    start: int
    end: int
    canonical: str
    entity_type: str
    surface: str


def _lexicon_pattern() -> re.Pattern[str]:
    surfaces: list[tuple[str, str]] = []
    for canonical, (_, aliases) in LEXICON.items():
        surfaces.append((canonical, canonical))
        surfaces.extend((alias, canonical) for alias in aliases)
    surfaces.sort(key=lambda pair: len(pair[0]), reverse=True)  # longest match wins
    alternatives = "|".join(re.escape(surface) for surface, _ in surfaces)
    return re.compile(rf"(?<!\w)(?:{alternatives})(?!\w)", re.IGNORECASE)


_PATTERN = _lexicon_pattern()
_CANONICAL_OF = {
    surface.casefold(): canonical for canonical, (_, aliases) in LEXICON.items() for surface in (canonical, *aliases)
}


def _mentions(text: str, start: int, end: int) -> list[_Mention]:
    found = []
    for match in _PATTERN.finditer(text, start, end):
        canonical = _CANONICAL_OF[match.group(0).casefold()]
        found.append(_Mention(match.start(), match.end(), canonical, LEXICON[canonical][0], match.group(0)))
    return found


def _evidence(text: str, first: _Mention, second: _Mention, sentence_start: int, sentence_end: int) -> str:
    if sentence_end - sentence_start <= _MAX_EVIDENCE:
        return text[sentence_start:sentence_end].strip()
    window_start = max(sentence_start, first.start - 40)
    window_end = min(sentence_end, second.end + 40, window_start + _MAX_EVIDENCE)
    return text[window_start:window_end].strip()


class FixtureExtractor:
    name = EXTRACTOR_NAME

    async def extract(self, chunk_text: str) -> ExtractionProposal:
        entities: dict[str, EntityProposal] = {}
        relations: list[RelationProposal] = []
        for sentence in _SENTENCE.finditer(chunk_text):
            s_start, s_end = sentence.start(), sentence.end()
            mentions = _mentions(chunk_text, s_start, s_end)
            if not mentions:
                continue
            description = chunk_text[s_start:s_end].strip()[:240]
            for mention in mentions:
                entities.setdefault(
                    mention.canonical,
                    EntityProposal(
                        name=mention.canonical,
                        entity_type=mention.entity_type,
                        mention=mention.surface,
                        description=description,
                    ),
                )
            for first, second in zip(mentions, mentions[1:], strict=False):
                between = chunk_text[first.end : second.start].casefold()
                for phrase, predicate in RELATION_PHRASES:
                    if phrase in between and len(between) <= 60:
                        relations.append(
                            RelationProposal(
                                source=first.canonical,
                                predicate=predicate,
                                target=second.canonical,
                                evidence=_evidence(chunk_text, first, second, s_start, s_end),
                            )
                        )
                        break
        return ExtractionProposal(entities=list(entities.values()), relations=relations)
