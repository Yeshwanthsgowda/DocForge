# Technical Approach Document

This document describes the architectural choices, database design, parsing algorithms, and system methodologies implemented in DocForge.

---

## Architecture

### Overall System Design
DocForge is built as a highly modular REST API using **FastAPI** and **SQLAlchemy 2.0**. It adopts a clean, layered architecture separating database access, domain data validation schemas, parsing utilities, and service orchestrations.

```mermaid
graph TD
    Client[Client / Swagger] -->|Multipart/Form-Data| API[FastAPI Endpoints]
    API -->|Raw Text| Parser[Markdown Parser]
    API -->|Pydantic Schemas| Validation[Validation Layer]
    API -->|Generate QA Requests| LLMService[LLM / Fallback Service]
    API -->|Session Transact| DB[(SQLite Database)]
```

### Folder Organization
- `/sample_data`: Holds versioned test files demonstrating Markdown diffing.
- `/services`: Core services like `llm.py` handling LLM integrations.
- `/database.py`: Configuration of engine, Declarative Base, and session generator.
- `/main.py`: Request router endpoints, logging hooks, and transaction bounds.
- `/models.py`: Declarative definitions of tables.
- `/schemas.py`: Pydantic validation and serializing schemas.
- `/parser.py`: Stack-based Markdown ingestion utility.
- `/test_main.py`: Unified pytest suite for API, parser, and edge cases.

### Data Flow
1. **Ingestion**: Client uploads a Markdown file. The parser reads lines, extracts tree nodes, computes hashes, and outputs structured in-memory nodes. The endpoints open a single transaction to persist `Document`, `DocumentVersion`, and recursive `DocumentNode` structures.
2. **Browsing & Comparison**: Requests fetch database records and construct parent-child nested dictionaries on the fly or perform set intersections/lookups on matching nodes across versions to return detailed diffs.
3. **Q&A Generation**: An selection of nodes is read, sent to the LLM (or fallback generator), parsed, validated against a Pydantic structure, and saved in `generated_qas` along with generation-time content hashes.

---

## Database Design

```mermaid
erDiagram
    documents ||--o{ document_versions : contains
    document_versions ||--o{ document_nodes : contains
    document_versions ||--o{ selections : snapshots
    document_nodes ||--o{ selection_nodes : references
    selections ||--o{ selection_nodes : contains
    selections ||--o{ generated_qas : yields
    document_nodes ||--o{ generated_qas : references
```

### Tables

1. **documents**
   - **Fields**: `id` (PK), `title` (string), `created_at` (timestamp)
   - **Why it exists**: Serves as the root entity of a document series.
   - **Relationships**: One-to-many relationship to `document_versions`.

2. **document_versions**
   - **Fields**: `id` (PK), `document_id` (FK), `version_number` (int), `created_at` (timestamp)
   - **Why it exists**: Groups nodes representing a document's content at a specific point in time. Keeps version counts isolated.
   - **Relationships**: Belongs to a `document`, holds many `document_nodes` and `selections`.

3. **document_nodes**
   - **Fields**: `id` (PK), `version_id` (FK), `parent_id` (FK, self-reference), `heading` (string), `heading_level` (int), `body` (text), `content_hash` (string)
   - **Why it exists**: Represents a single chunk of text under a heading (e.g., `#`, `##`, `###`). Self-references allow nested trees.
   - **Relationships**: Belongs to `document_versions`. Parent-child references model the hierarchy.

4. **selections**
   - **Fields**: `id` (PK), `version_id` (FK), `created_at` (timestamp)
   - **Why it exists**: Holds metadata of an immutable user selection snapshot.
   - **Relationships**: References a `document_version`. Connects to multiple nodes via the junction table.

5. **selection_nodes** (Association Table)
   - **Fields**: `selection_id` (PK, FK), `node_id` (PK, FK)
   - **Why it exists**: Models the many-to-many relationship between selections and document nodes.
   - **Relationships**: Joins `selections` and `document_nodes`.

6. **generated_qas**
   - **Fields**: `id` (PK), `selection_id` (FK), `node_id` (FK), `question` (text), `answer` (text), `node_hash_at_generation` (string), `created_at` (timestamp)
   - **Why it exists**: Stores Q&A pairs generated for a specific selection's nodes. Preserves the hash of the node at generation time.
   - **Relationships**: Belongs to a `selection` and references a `document_node`.

---

## Markdown Parsing

### Parser Algorithm & Stack Usage
We implement a **stack-based parsing algorithm** in `parser.py`.
- **Initialization**: A virtual `root` node at level 0 is pushed onto a list stack: `[root]`.
- **Line-by-line Processing**:
  - Code blocks are tracked (`in_code_block = True/False`). While in a code block, heading markers (`#`) are ignored and treated as body text.
  - Headings are extracted via a regex: `^(#{1,6})\s+(.*)$`.
  - When a heading of level `L` is matched, the stack is popped until the top element's level is less than `L`.
  - The new node is added as a child of that top stack node, and the new node is pushed onto the stack.
  - Body lines, lists, and blank lines are appended to the body of the current top-stack node.
- **Tree Construction**: Once processing is complete, SHA-256 hashes are recursively computed for all nodes. If there was introduction content before the first heading, it is stored as an introductory node.

### Parser Irregularities Handled
1. **Duplicate Headings**: Since we pop the stack based strictly on level comparisons (`stack[-1].heading_level >= level`), duplicate headings at the same level pop the previous heading node and attach to the parent. They are stored as sibling nodes with the same heading strings and level keys.
2. **Skipped Heading Levels**: If a document jumps from level 1 (`#`) to level 3 (`###`) without a level 2 heading, the level 3 heading is simply attached under the level 1 node since level 1 is the first node encountered with a level less than 3.
3. **Empty Sections**: A heading followed immediately by another heading is correctly stored with an empty string `""` as its body text.
4. **Nested Content**: Lists, paragraphs, and blank lines under a heading are preserved exactly as lines in the body of the node.
5. **Malformed Markdown**: Extraneous characters in headings or multiple consecutive spaces are stripped, while missing headings default to intro/title wrappers.

---

## Version Matching

### Matching Strategy
When comparing a current version against a previous version:
- We index both sets of nodes using a composite unique key: `(heading, heading_level)`.
- **Added**: Node exists in the current key map but not the previous key map.
- **Removed**: Node exists in the previous key map but not the current key map.
- **Modified**: Node exists in both, but `current_node.content_hash != previous_node.content_hash`.
- **Unchanged**: Node exists in both, and the hashes are identical.

### Why Chosen
Using the composite key `(heading, heading_level)` allows us to track sections when headings are repositioned or the body is edited. It does not rely on mutable database IDs.

### Limitations & Failure Cases
- **Duplicate Headings in One Version**: If a version contains multiple identical headings at the same level, the map index lookup will overwrite the entry. As a result, the diff will only compare one of the duplicates.
- **Heading Rename**: If a user renames a heading (e.g., `# Overview` -> `# System Overview`), the matching strategy detects this as a removal of `Overview` and an addition of `System Overview` rather than a modification.

---

## Hashing

### Hash Generation
We compute SHA-256 hashes of the combined string `heading + body`. The encoding is UTF-8:
```python
text = self.heading + self.body
self.content_hash = hashlib.sha256(text.encode('utf-8')).hexdigest()
```

### Usage
- Used in version comparison to quickly determine if a node's body content has changed.
- Stored as `node_hash_at_generation` in generated Q&As to track if the source content has been altered in subsequent document uploads.

---

## Selection Design

### Version-Pinned Selections
A selection is pinned to a specific `version_id`. This guarantees that the snapshot references document nodes at a fixed, historical point.

### Immutability
Once a selection is created, its association records in `selection_nodes` are immutable. Pining them guarantees that future version uploads of the parent document do not corrupt or modify the history of the selection or the generated Q&As, maintaining strict auditing compatibility.

---

## LLM Generation

### Prompt Design & JSON Output
We instruct the LLM model to acts as a structured Q&A generator:
- **System Prompt**: Enforces returning a valid JSON object with exactly two keys: `question` and `answer`.
- **User Prompt**: Supplies the heading and body texts to ensure high contextual accuracy.
- **JSON Mode**: Restricts OpenAI's model to output valid JSON by setting `"response_format": {"type": "json_object"}`.

### Validation & Error Handling
- The returned JSON is parsed and loaded into a Pydantic `QAPair` schema.
- **Malformed Response Handling**: If the JSON decoding fails, or if Pydantic validation fails, the service catches the exception, logs it, and falls back to generating a fallback placeholder Q&A using a deterministic local template. This ensures the application remains 100% functional and never crashes the ingestion/generation pipeline.

---

## Stale Detection

### Mechanics
1. Find the selection's parent document.
2. Locate the latest version number of the document.
3. Fetch all nodes in the latest version and map them by `(heading, heading_level)`.
4. For each Q&A, retrieve the original node's key. If that key is missing in the latest version, the Q&A is marked **stale** with status `"removed"`.
5. If the key exists, but the latest node's `content_hash != node_hash_at_generation`, the Q&A is marked **stale** with status `"modified"`.

### Limitations & False Positives
- **False Positives on Heading Changes**: If a heading is updated but the body content remains identical, it will be categorized as `"removed"` (due to key mismatch), reporting the Q&A as stale even though the body context didn't change.
- **Structure Changes**: Repositioning a sub-heading under a different parent does not change its `(heading, heading_level)` key, so it won't be flagged as stale, even though its parent context has shifted.

---

## Future Improvements

1. **Heading Path Keying**: Keying nodes by their full hierarchical path (e.g., `/Overview/Common Heart Diseases`) instead of `(heading, heading_level)`. This resolves collision issues with duplicate headings.
2. **Text Similarity Diffing**: Integrate Levenshtein distance or semantic vector comparisons during version differences to detect actual heading renames instead of reporting them as a deletion and insertion.
3. **OpenAI Retries & Exponential Backoff**: Implement retries with backoff for network/rate-limiting errors during API calls to OpenAI.
4. **Vector Embeddings Search**: Transition the case-insensitive SQL ILIKE search to a semantic vector search database (e.g., pgvector, ChromaDB) to return results based on intent rather than string matches.
