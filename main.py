import logging
from contextlib import asynccontextmanager
from typing import List, Optional
from fastapi import FastAPI, Depends, HTTPException, UploadFile, File, Form, status
from sqlalchemy import func, or_
from sqlalchemy.orm import Session

import models
import schemas
from database import engine, Base, get_db
from parser import parse_markdown, MarkdownNode
from services.llm import generate_qa_for_node

# Configure logging
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s"
)
logger = logging.getLogger("DocForge")

# Context manager for startup database table initialization
@asynccontextmanager
async def lifespan(app: FastAPI):
    # Automatically create tables on startup
    logger.info("Initializing database tables...")
    try:
        Base.metadata.create_all(bind=engine)
        logger.info("Database tables initialized successfully.")
    except Exception as e:
        logger.critical(f"Failed to initialize database tables: {str(e)}")
        raise e
    yield

app = FastAPI(
    title="DocForge Ingestion & Q&A Generation API",
    description=(
        "Comprehensive MVP backend for document ingestion, versioning, diff, "
        "content searching, selections management, LLM Q&A generation, and stale detection."
    ),
    version="1.1.0",
    lifespan=lifespan
)

def save_node_recursive(db: Session, node: MarkdownNode, version_id: int, parent_id: Optional[int] = None) -> int:
    db_node = models.DocumentNode(
        version_id=version_id,
        parent_id=parent_id,
        heading=node.heading,
        heading_level=node.heading_level,
        body=node.body,
        content_hash=node.content_hash
    )
    db.add(db_node)
    db.flush()  # Populates db_node.id

    total_nodes = 1
    for child in node.children:
        total_nodes += save_node_recursive(db, child, version_id, parent_id=db_node.id)

    return total_nodes

@app.post(
    "/documents/upload",
    response_model=schemas.UploadResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Upload a new markdown document",
    responses={
        400: {"description": "Duplicate document title, empty markdown file, or malformed markdown"},
        500: {"description": "Database ingestion transaction failed"}
    }
)
async def upload_document(
    title: str = Form(..., description="The title of the new document"),
    markdown_file: UploadFile = File(..., description="The markdown file to parse and ingest"),
    db: Session = Depends(get_db)
):
    """
    Ingests a completely new document with version number 1.
    Parses its markdown structure and recursively saves all heading levels and body snippets.
    Checks for duplicate document titles and empty file uploads.
    """
    logger.info(f"Received request to upload new document: '{title}'")

    # Check for duplicate document title
    existing_doc = db.query(models.Document).filter(models.Document.title == title).first()
    if existing_doc:
        logger.warning(f"Upload rejected: Document with title '{title}' already exists.")
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"A document with the title '{title}' already exists. Please choose a different title."
        )

    try:
        content_bytes = await markdown_file.read()
        markdown_text = content_bytes.decode("utf-8")
    except Exception as e:
        logger.error(f"Failed to read upload file contents: {str(e)}")
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=f"Failed to read file: {str(e)}")

    if not markdown_text.strip():
        logger.warning("Upload rejected: Uploaded file is empty.")
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Uploaded markdown file is empty.")

    try:
        parsed_nodes = parse_markdown(markdown_text, document_title=title)
    except Exception as e:
        logger.error(f"Failed to parse markdown content: {str(e)}")
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=f"Failed to parse markdown: {str(e)}")

    try:
        db_doc = models.Document(title=title)
        db.add(db_doc)
        db.flush()

        db_version = models.DocumentVersion(document_id=db_doc.id, version_number=1)
        db.add(db_version)
        db.flush()

        total_nodes_created = 0
        for node in parsed_nodes:
            total_nodes_created += save_node_recursive(db, node, db_version.id)

        db.commit()
        logger.info(f"Successfully ingested document '{title}' (ID: {db_doc.id}, Version ID: {db_version.id}) with {total_nodes_created} nodes.")
    except Exception as e:
        db.rollback()
        logger.exception("Database transaction failed during document upload.")
        raise HTTPException(status_code=status.HTTP_500_INTERNAL_SERVER_ERROR, detail=f"Database transaction failed: {str(e)}")

    return schemas.UploadResponse(
        document_id=db_doc.id,
        version_id=db_version.id,
        nodes_created=total_nodes_created
    )

@app.post(
    "/documents/{document_id}/upload-version",
    response_model=schemas.UploadResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Upload a new version of an existing document",
    responses={
        404: {"description": "Document not found"},
        400: {"description": "Empty markdown file or malformed markdown"},
        500: {"description": "Database version ingestion transaction failed"}
    }
)
async def upload_version(
    document_id: int,
    markdown_file: UploadFile = File(..., description="The new markdown file representation"),
    db: Session = Depends(get_db)
):
    """
    Reads an uploaded markdown file, increments the version number for the given document,
    and ingests all document nodes under the new version.
    """
    logger.info(f"Received request to upload new version for document ID: {document_id}")

    # Verify document exists
    doc = db.query(models.Document).filter(models.Document.id == document_id).first()
    if not doc:
        logger.warning(f"Version upload rejected: Document ID {document_id} not found.")
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Document not found")

    try:
        content_bytes = await markdown_file.read()
        markdown_text = content_bytes.decode("utf-8")
    except Exception as e:
        logger.error(f"Failed to read version file contents: {str(e)}")
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=f"Failed to read file: {str(e)}")

    if not markdown_text.strip():
        logger.warning(f"Version upload rejected: Uploaded file is empty for document ID {document_id}.")
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Uploaded markdown file is empty.")

    try:
        parsed_nodes = parse_markdown(markdown_text, document_title=doc.title)
    except Exception as e:
        logger.error(f"Failed to parse markdown content for version: {str(e)}")
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=f"Failed to parse markdown: {str(e)}")

    # Get the next version number
    max_version = db.query(func.max(models.DocumentVersion.version_number)).filter(
        models.DocumentVersion.document_id == document_id
    ).scalar()
    next_version_num = (max_version or 0) + 1

    try:
        db_version = models.DocumentVersion(document_id=document_id, version_number=next_version_num)
        db.add(db_version)
        db.flush()

        total_nodes_created = 0
        for node in parsed_nodes:
            total_nodes_created += save_node_recursive(db, node, db_version.id)

        db.commit()
        logger.info(f"Successfully ingested version {next_version_num} for document ID {document_id} (Version ID: {db_version.id}) with {total_nodes_created} nodes.")
    except Exception as e:
        db.rollback()
        logger.exception("Database transaction failed during version upload.")
        raise HTTPException(status_code=status.HTTP_500_INTERNAL_SERVER_ERROR, detail=f"Database transaction failed: {str(e)}")

    return schemas.UploadResponse(
        document_id=document_id,
        version_id=db_version.id,
        nodes_created=total_nodes_created
    )

@app.get(
    "/documents",
    response_model=List[schemas.DocumentResponse],
    summary="List all documents"
)
def get_documents(db: Session = Depends(get_db)):
    """
    Returns lists of all ingested documents.
    """
    return db.query(models.Document).all()

@app.get(
    "/documents/{document_id}",
    response_model=schemas.DocumentResponse,
    summary="Get details of a document",
    responses={404: {"description": "Document not found"}}
)
def get_document(document_id: int, db: Session = Depends(get_db)):
    """
    Retrieves information on a specific document.
    """
    doc = db.query(models.Document).filter(models.Document.id == document_id).first()
    if not doc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Document not found")
    return doc

@app.get(
    "/documents/{document_id}/versions",
    response_model=List[schemas.DocumentVersionResponse],
    summary="List versions of a document",
    responses={404: {"description": "Document not found"}}
)
def get_document_versions(document_id: int, db: Session = Depends(get_db)):
    """
    Returns all versions associated with a given document ID.
    """
    doc = db.query(models.Document).filter(models.Document.id == document_id).first()
    if not doc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Document not found")

    return db.query(models.DocumentVersion).filter(models.DocumentVersion.document_id == document_id).all()

@app.get(
    "/versions/{version_id}/tree",
    response_model=List[schemas.DocumentNodeTree],
    summary="Get the document tree for a version",
    responses={404: {"description": "Document version not found"}}
)
def get_version_tree(version_id: int, db: Session = Depends(get_db)):
    """
    Returns the stored hierarchy of a specific document version as a nested JSON structure.
    """
    version = db.query(models.DocumentVersion).filter(models.DocumentVersion.id == version_id).first()
    if not version:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Document version not found")

    nodes = db.query(models.DocumentNode).filter(models.DocumentNode.version_id == version_id).all()

    node_map = {}
    roots = []

    for node in nodes:
        node_data = {
            "id": node.id,
            "version_id": node.version_id,
            "parent_id": node.parent_id,
            "heading": node.heading,
            "heading_level": node.heading_level,
            "body": node.body,
            "content_hash": node.content_hash,
            "children": []
        }
        node_map[node.id] = node_data

    for node in nodes:
        node_data = node_map[node.id]
        if node.parent_id is None:
            roots.append(node_data)
        else:
            parent_node = node_map.get(node.parent_id)
            if parent_node:
                parent_node["children"].append(node_data)
            else:
                roots.append(node_data)

    return roots

@app.get(
    "/versions/{version_id}/diff/{previous_version_id}",
    response_model=schemas.VersionDiffResponse,
    summary="Compare two document versions",
    responses={404: {"description": "One or both document versions not found"}}
)
def get_version_diff(version_id: int, previous_version_id: int, db: Session = Depends(get_db)):
    """
    Compares nodes between the current version and a previous version, categorizing nodes into
    added, removed, modified, or unchanged based on their heading + heading_level key and content_hash.
    """
    # Verify versions exist
    v_curr = db.query(models.DocumentVersion).filter(models.DocumentVersion.id == version_id).first()
    v_prev = db.query(models.DocumentVersion).filter(models.DocumentVersion.id == previous_version_id).first()
    if not v_curr or not v_prev:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="One or both document versions not found")

    curr_nodes = db.query(models.DocumentNode).filter(models.DocumentNode.version_id == version_id).all()
    prev_nodes = db.query(models.DocumentNode).filter(models.DocumentNode.version_id == previous_version_id).all()

    curr_map = {(n.heading, n.heading_level): n for n in curr_nodes}
    prev_map = {(n.heading, n.heading_level): n for n in prev_nodes}

    added = []
    removed = []
    modified = []
    unchanged = []

    for key, node in curr_map.items():
        prev_node = prev_map.get(key)
        if not prev_node:
            added.append(node)
        else:
            if node.content_hash != prev_node.content_hash:
                modified.append(node)
            else:
                unchanged.append(node)

    for key, node in prev_map.items():
        if key not in curr_map:
            removed.append(node)

    return schemas.VersionDiffResponse(
        added=added,
        removed=removed,
        modified=modified,
        unchanged=unchanged
    )

@app.get(
    "/search",
    response_model=List[schemas.SearchResultResponse],
    summary="Search headings and body snippets"
)
def search_content(q: str, db: Session = Depends(get_db)):
    """
    Performs a case-insensitive search over heading and body fields.
    Returns document and version details along with a context snippet containing the match.
    """
    logger.info(f"Received search query: '{q}'")
    if not q:
        return []

    results = (
        db.query(models.DocumentNode)
        .join(models.DocumentVersion, models.DocumentNode.version_id == models.DocumentVersion.id)
        .join(models.Document, models.DocumentVersion.document_id == models.Document.id)
        .filter(
            or_(
                models.DocumentNode.heading.ilike(f"%{q}%"),
                models.DocumentNode.body.ilike(f"%{q}%")
            )
        )
        .all()
    )

    search_responses = []
    for node in results:
        body_text = node.body
        idx = body_text.lower().find(q.lower())
        if idx != -1:
            start = max(0, idx - 40)
            end = min(len(body_text), idx + 80)
            snippet = ("..." if start > 0 else "") + body_text[start:end] + ("..." if end < len(body_text) else "")
        else:
            snippet = body_text[:120] + ("..." if len(body_text) > 120 else "")

        search_responses.append(
            schemas.SearchResultResponse(
                document_id=node.version.document_id,
                document_title=node.version.document.title,
                version_id=node.version_id,
                version_number=node.version.version_number,
                heading=node.heading,
                snippet=snippet
            )
        )

    return search_responses

@app.post(
    "/selections",
    response_model=schemas.SelectionResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Create a selection of nodes",
    responses={
        404: {"description": "Document version not found"},
        400: {"description": "One or more node IDs are invalid or do not belong to the selected version"},
        500: {"description": "Failed to create selection"}
    }
)
def create_selection(req: schemas.SelectionCreateRequest, db: Session = Depends(get_db)):
    """
    Creates an immutable selection of specific document nodes belonging to a single document version.
    """
    logger.info(f"Creating selection for version ID {req.version_id} with node IDs: {req.node_ids}")

    # Verify version exists
    version = db.query(models.DocumentVersion).filter(models.DocumentVersion.id == req.version_id).first()
    if not version:
        logger.warning(f"Selection creation failed: Version ID {req.version_id} not found.")
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Document version not found")

    if not req.node_ids:
        logger.warning("Selection creation failed: Node IDs list is empty.")
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Node IDs list cannot be empty.")

    # Verify all node IDs exist and belong to the specified version
    nodes = db.query(models.DocumentNode).filter(
        models.DocumentNode.id.in_(req.node_ids),
        models.DocumentNode.version_id == req.version_id
    ).all()

    if len(nodes) != len(req.node_ids):
        logger.warning("Selection creation failed: Invalid or mismatched node IDs.")
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="One or more node IDs are invalid or do not belong to the selected version"
        )

    try:
        db_selection = models.Selection(version_id=req.version_id)
        db.add(db_selection)
        db.flush()

        for node_id in req.node_ids:
            association = models.SelectionNode(selection_id=db_selection.id, node_id=node_id)
            db.add(association)

        db.commit()
        db.refresh(db_selection)
        logger.info(f"Successfully created selection snapshot ID {db_selection.id}.")
    except Exception as e:
        db.rollback()
        logger.exception("Database transaction failed during selection creation.")
        raise HTTPException(status_code=status.HTTP_500_INTERNAL_SERVER_ERROR, detail=f"Failed to create selection: {str(e)}")

    return db_selection

@app.get(
    "/selections/{selection_id}",
    response_model=schemas.SelectionResponse,
    summary="Get details of a selection",
    responses={404: {"description": "Selection not found"}}
)
def get_selection(selection_id: int, db: Session = Depends(get_db)):
    """
    Retrieves the selection metadata along with all selected nodes.
    """
    selection = db.query(models.Selection).filter(models.Selection.id == selection_id).first()
    if not selection:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Selection not found")
    return selection

@app.post(
    "/generate-qa/{selection_id}",
    response_model=List[schemas.GeneratedQAResponse],
    summary="Generate LLM Q&A for a selection",
    responses={
        404: {"description": "Selection not found"},
        500: {"description": "Failed to generate or save Q&A"}
    }
)
def generate_qa(selection_id: int, db: Session = Depends(get_db)):
    """
    Generates Q&A content for all nodes within the selection.
    Uses OpenAI Chat Completions API if OPENAI_API_KEY environment variable is defined.
    Otherwise, generates structured fallback placeholder questions and answers.
    Stores the hash of the node used at generation time to track staleness.
    """
    logger.info(f"Received request to generate Q&A for selection ID: {selection_id}")

    selection = db.query(models.Selection).filter(models.Selection.id == selection_id).first()
    if not selection:
        logger.warning(f"Q&A generation failed: Selection ID {selection_id} not found.")
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Selection not found")

    generated_records = []
    try:
        # Clear existing QA generated for this selection to support clean regeneration
        db.query(models.GeneratedQA).filter(models.GeneratedQA.selection_id == selection_id).delete()

        for node in selection.nodes:
            qa_pair = generate_qa_for_node(node.heading, node.body)

            db_qa = models.GeneratedQA(
                selection_id=selection_id,
                node_id=node.id,
                question=qa_pair.question,
                answer=qa_pair.answer,
                node_hash_at_generation=node.content_hash
            )
            db.add(db_qa)
            generated_records.append(db_qa)

        db.commit()

        for record in generated_records:
            db.refresh(record)

        logger.info(f"Successfully generated Q&A for {len(generated_records)} nodes in selection ID {selection_id}.")
    except Exception as e:
        db.rollback()
        logger.exception("Database transaction failed during Q&A generation storage.")
        raise HTTPException(status_code=status.HTTP_500_INTERNAL_SERVER_ERROR, detail=f"Failed to generate and save QA: {str(e)}")

    return generated_records

@app.get(
    "/generated-qa/{selection_id}",
    response_model=List[schemas.GeneratedQAResponse],
    summary="Get generated Q&As for a selection",
    responses={404: {"description": "Selection not found"}}
)
def get_generated_qa(selection_id: int, db: Session = Depends(get_db)):
    """
    Retrieves all generated Q&A pairs for the specified selection.
    """
    selection = db.query(models.Selection).filter(models.Selection.id == selection_id).first()
    if not selection:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Selection not found")

    return db.query(models.GeneratedQA).filter(models.GeneratedQA.selection_id == selection_id).all()

@app.get(
    "/generated-qa/{selection_id}/stale",
    response_model=schemas.StaleDetectionResponse,
    summary="Detect stale Q&As in a selection",
    responses={404: {"description": "Selection not found"}}
)
def detect_stale_qa(selection_id: int, db: Session = Depends(get_db)):
    """
    Compares the hash of each node stored when the Q&A was generated against the matching node's hash
    in the latest version of the parent document. Returns stale status and changed nodes.
    """
    logger.info(f"Checking stale status for selection ID: {selection_id}")

    selection = db.query(models.Selection).filter(models.Selection.id == selection_id).first()
    if not selection:
        logger.warning(f"Stale detection failed: Selection ID {selection_id} not found.")
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Selection not found")

    qas = db.query(models.GeneratedQA).filter(models.GeneratedQA.selection_id == selection_id).all()
    if not qas:
        return schemas.StaleDetectionResponse(stale=False, changed_nodes=[])

    # Find the latest version of the parent document
    doc_id = selection.version.document_id
    latest_version = db.query(models.DocumentVersion).filter(
        models.DocumentVersion.document_id == doc_id
    ).order_by(models.DocumentVersion.version_number.desc()).first()

    latest_nodes = db.query(models.DocumentNode).filter(models.DocumentNode.version_id == latest_version.id).all()
    latest_map = {(n.heading, n.heading_level): n for n in latest_nodes}

    stale = False
    changed_nodes = []

    for qa in qas:
        orig_node = db.query(models.DocumentNode).filter(models.DocumentNode.id == qa.node_id).first()
        if not orig_node:
            stale = True
            changed_nodes.append(
                schemas.ChangedNode(
                    node_id=qa.node_id,
                    heading="[Unknown Heading]",
                    status="removed",
                    node_hash_at_generation=qa.node_hash_at_generation,
                    current_hash=None
                )
            )
            continue

        key = (orig_node.heading, orig_node.heading_level)
        latest_node = latest_map.get(key)

        if not latest_node:
            stale = True
            changed_nodes.append(
                schemas.ChangedNode(
                    node_id=qa.node_id,
                    heading=orig_node.heading,
                    status="removed",
                    node_hash_at_generation=qa.node_hash_at_generation,
                    current_hash=None
                )
            )
        elif latest_node.content_hash != qa.node_hash_at_generation:
            stale = True
            changed_nodes.append(
                schemas.ChangedNode(
                    node_id=qa.node_id,
                    heading=orig_node.heading,
                    status="modified",
                    node_hash_at_generation=qa.node_hash_at_generation,
                    current_hash=latest_node.content_hash
                )
            )

    logger.info(f"Stale detection result for selection ID {selection_id}: stale={stale}, changed_nodes_count={len(changed_nodes)}")
    return schemas.StaleDetectionResponse(stale=stale, changed_nodes=changed_nodes)
