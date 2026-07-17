from datetime import datetime
from typing import List, Optional
from pydantic import BaseModel, ConfigDict, Field

class DocumentNodeResponse(BaseModel):
    id: int
    version_id: int
    parent_id: Optional[int]
    heading: str
    heading_level: int
    body: str
    content_hash: str

    model_config = ConfigDict(from_attributes=True)

class DocumentNodeTree(BaseModel):
    id: int
    version_id: int
    parent_id: Optional[int]
    heading: str
    heading_level: int
    body: str
    content_hash: str
    children: List['DocumentNodeTree'] = []

    model_config = ConfigDict(from_attributes=True)

class DocumentVersionResponse(BaseModel):
    id: int
    document_id: int
    version_number: int
    created_at: datetime

    model_config = ConfigDict(from_attributes=True)

class DocumentResponse(BaseModel):
    id: int
    title: str
    created_at: datetime

    model_config = ConfigDict(from_attributes=True)

class UploadResponse(BaseModel):
    document_id: int
    version_id: int
    nodes_created: int

# ====================================================
# New Schemas for remaining MVP features
# ====================================================

class VersionDiffResponse(BaseModel):
    added: List[DocumentNodeResponse] = Field(..., description="Nodes present in the current version but not in the previous version.")
    removed: List[DocumentNodeResponse] = Field(..., description="Nodes present in the previous version but not in the current version.")
    modified: List[DocumentNodeResponse] = Field(..., description="Nodes modified between the versions (hash mismatched).")
    unchanged: List[DocumentNodeResponse] = Field(..., description="Nodes that remain identical (hash matched).")

class SearchResultResponse(BaseModel):
    document_id: int
    document_title: str
    version_id: int
    version_number: int
    heading: str
    snippet: str

class SelectionCreateRequest(BaseModel):
    version_id: int = Field(..., description="The ID of the document version to create a selection from.")
    node_ids: List[int] = Field(..., description="List of document node IDs to include in the selection.")

class SelectionResponse(BaseModel):
    id: int
    version_id: int
    created_at: datetime
    nodes: List[DocumentNodeResponse]

    model_config = ConfigDict(from_attributes=True)

class GeneratedQAResponse(BaseModel):
    id: int
    selection_id: int
    node_id: int
    question: str
    answer: str
    node_hash_at_generation: str
    created_at: datetime

    model_config = ConfigDict(from_attributes=True)

class ChangedNode(BaseModel):
    node_id: int = Field(..., description="The ID of the node that has changed.")
    heading: str = Field(..., description="The heading of the changed node.")
    status: str = Field(..., description="The change status: 'modified' or 'removed'.")
    node_hash_at_generation: str = Field(..., description="The hash of the node when Q&A was generated.")
    current_hash: Optional[str] = Field(None, description="The current hash of the node in the latest version (None if removed).")

class StaleDetectionResponse(BaseModel):
    stale: bool = Field(..., description="True if any selected node content hash has changed or been removed in the latest version.")
    changed_nodes: List[ChangedNode] = Field(..., description="List of nodes that are stale or removed.")

# Rebuild model to resolve self-referencing 'children' List['DocumentNodeTree']
DocumentNodeTree.model_rebuild()
