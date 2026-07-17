from datetime import datetime
from typing import List, Optional
from sqlalchemy import ForeignKey, String, Text, DateTime, func
from sqlalchemy.orm import Mapped, mapped_column, relationship
from database import Base

class Document(Base):
    __tablename__ = "documents"

    id: Mapped[int] = mapped_column(primary_key=True, index=True)
    title: Mapped[str] = mapped_column(String(255), nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=func.now(), nullable=False)

    versions: Mapped[List["DocumentVersion"]] = relationship(
        "DocumentVersion", back_populates="document", cascade="all, delete-orphan"
    )

class DocumentVersion(Base):
    __tablename__ = "document_versions"

    id: Mapped[int] = mapped_column(primary_key=True, index=True)
    document_id: Mapped[int] = mapped_column(ForeignKey("documents.id", ondelete="CASCADE"), nullable=False)
    version_number: Mapped[int] = mapped_column(nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=func.now(), nullable=False)

    document: Mapped["Document"] = relationship("Document", back_populates="versions")
    nodes: Mapped[List["DocumentNode"]] = relationship(
        "DocumentNode", back_populates="version", cascade="all, delete-orphan"
    )

class DocumentNode(Base):
    __tablename__ = "document_nodes"

    id: Mapped[int] = mapped_column(primary_key=True, index=True)
    version_id: Mapped[int] = mapped_column(ForeignKey("document_versions.id", ondelete="CASCADE"), nullable=False)
    parent_id: Mapped[Optional[int]] = mapped_column(ForeignKey("document_nodes.id", ondelete="CASCADE"), nullable=True)
    heading: Mapped[str] = mapped_column(String(255), nullable=False)
    heading_level: Mapped[int] = mapped_column(nullable=False)
    body: Mapped[str] = mapped_column(Text, nullable=False)
    content_hash: Mapped[str] = mapped_column(String(64), nullable=False)

    version: Mapped["DocumentVersion"] = relationship("DocumentVersion", back_populates="nodes")
    parent: Mapped[Optional["DocumentNode"]] = relationship(
        "DocumentNode", remote_side=[id], back_populates="children"
    )
    children: Mapped[List["DocumentNode"]] = relationship(
        "DocumentNode", back_populates="parent", cascade="all, delete-orphan"
    )

class Selection(Base):
    __tablename__ = "selections"

    id: Mapped[int] = mapped_column(primary_key=True, index=True)
    version_id: Mapped[int] = mapped_column(ForeignKey("document_versions.id", ondelete="CASCADE"), nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=func.now(), nullable=False)

    version: Mapped["DocumentVersion"] = relationship("DocumentVersion")
    nodes: Mapped[List["DocumentNode"]] = relationship(
        "DocumentNode", secondary="selection_nodes"
    )

class SelectionNode(Base):
    __tablename__ = "selection_nodes"

    selection_id: Mapped[int] = mapped_column(ForeignKey("selections.id", ondelete="CASCADE"), primary_key=True)
    node_id: Mapped[int] = mapped_column(ForeignKey("document_nodes.id", ondelete="CASCADE"), primary_key=True)

class GeneratedQA(Base):
    __tablename__ = "generated_qas"

    id: Mapped[int] = mapped_column(primary_key=True, index=True)
    selection_id: Mapped[int] = mapped_column(ForeignKey("selections.id", ondelete="CASCADE"), nullable=False)
    node_id: Mapped[int] = mapped_column(ForeignKey("document_nodes.id", ondelete="CASCADE"), nullable=False)
    question: Mapped[str] = mapped_column(Text, nullable=False)
    answer: Mapped[str] = mapped_column(Text, nullable=False)
    node_hash_at_generation: Mapped[str] = mapped_column(String(64), nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=func.now(), nullable=False)

    selection: Mapped["Selection"] = relationship("Selection")
    node: Mapped["DocumentNode"] = relationship("DocumentNode")
