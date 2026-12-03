"""Extraction contract shared by every extractor. Extractor output is a PROPOSAL, never trusted state.

A proposal says which entities and relations a chunk appears to contain. The validator decides what is kept.
Tenant, caller, classification and role never come from an extractor.
"""

from typing import Protocol

from pydantic import BaseModel, ConfigDict, Field


class EntityProposal(BaseModel):
    model_config = ConfigDict(extra="ignore")
    name: str = Field(min_length=2, max_length=120, description="Canonical display name.")
    entity_type: str = Field(min_length=3, max_length=32)
    mention: str = Field(default="", max_length=120, description="Surface text that appears in the chunk.")
    description: str = Field(default="", max_length=240)


class RelationProposal(BaseModel):
    model_config = ConfigDict(extra="ignore")
    source: str = Field(min_length=2, max_length=120, description="Name of a proposed entity.")
    predicate: str = Field(min_length=3, max_length=32)
    target: str = Field(min_length=2, max_length=120, description="Name of a proposed entity.")
    evidence: str = Field(min_length=1, max_length=240, description="Quotation that must appear in the chunk.")


class ExtractionProposal(BaseModel):
    entities: list[EntityProposal] = Field(default_factory=list)
    relations: list[RelationProposal] = Field(default_factory=list)
    schema_rejections: list[str] = Field(
        default_factory=list, description="Reason codes for items that failed their own schema."
    )


class Extractor(Protocol):
    name: str

    async def extract(self, chunk_text: str) -> ExtractionProposal: ...
