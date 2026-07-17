# DocForge

DocForge is a high-performance, modular FastAPI backend designed for document ingestion, hierarchical markdown parsing, version tracking, content diffing, fuzzy search, selection snapshotting, LLM-based Q&A generation, and stale Q&A detection.

---

## Project Overview

DocForge provides a robust workspace pipeline that ingests Markdown documentation, parses it into an in-memory tree hierarchy, and stores it in a relational database. It enables users to upload new document versions, browse the hierarchical tree of any version, identify content changes (additions, modifications, removals), search for content, group nodes into immutable selections, generate Q&A datasets, and automatically track whether Q&As have become stale due to document modifications or deletions.

---

## Features Implemented

- **Hierarchical Markdown Parsing**: Converts complex Markdown files with nested headings, code blocks, lists, and body paragraphs into a tree structure.
- **SHA-256 Hashing**: Generates stable SHA-256 content hashes for nodes (`heading + body`) to track modifications.
- **Document Versioning**: Supports uploading consecutive versions of documents.
- **Version Comparison (Diffing)**: Compares nodes between two versions and categorizes them into `added`, `removed`, `modified`, or `unchanged`.
- **Fuzzy Search API**: Fully case-insensitive keyword searches across headings and body snippets.
- **Immutable Selections**: Snapshots a selection of document nodes at a specific version.
- **LLM Q&A Generator**: Integrates with the OpenAI Chat Completions API with structured JSON responses, and falls back to a local template generator when no API key is configured.
- **Validation**: Enforces generated question and answer schemas using Pydantic.
- **Stale Detection**: Identifies whether the generated Q&As reference nodes that have been modified or deleted in the latest document version.
- **API Documentation**: Interactive Swagger UI with response schemas and status codes.
- **High-Coverage Test Suite**: Over 11 automated pytest cases verifying code stability.

---

## Technology Stack

- **Core**: Python 3.9+
- **Framework**: FastAPI (Asynchronous Web Framework)
- **Database ORM**: SQLAlchemy 2.0 (Modern declarative mapping)
- **Data Validation**: Pydantic v2 (Validation schemas)
- **Database Engine**: SQLite (Default local relational database)
- **API Client**: HTTPX (Asynchronous HTTP client for LLM integration)
- **Testing**: pytest (Test suite runner)
- **Dev Server**: Uvicorn (ASGI server implementation)

---

## Folder Structure

```
DocForge/
├── sample_data/           # Markdown samples for testing
│   ├── ct200_manual.md    # Base manual version
│   ├── ct200_manual_v2.md # Updated manual version
│   ├── health_v1.md
│   ├── health_v2.md
│   └── health_v3.md
├── services/
│   └── llm.py             # OpenAI & fallback Q&A generation service
├── .env.example           # Example environment variables template
├── database.py            # SQLite connection session & base configuration
├── main.py                # FastAPI endpoints, logging, and error handling
├── models.py              # SQLAlchemy DB model classes
├── parser.py              # Stack-based Markdown parser
├── requirements.txt       # Python project dependencies
├── schemas.py             # Pydantic schemas for requests/responses
└── test_main.py           # Comprehensive pytest suite
```

---

## Installation

1. **Clone the repository**:
   ```bash
   cd DocForge/
   ```

2. **Create and activate a virtual environment**:
   ```bash
   python -m venv venv
   # On Windows:
   venv\Scripts\activate
   # On macOS/Linux:
   source venv/bin/activate
   ```

3. **Install dependencies**:
   ```bash
   pip install -r requirements.txt
   ```

---

## Environment Variables

Copy the environment template file:
```bash
cp .env.example .env
```

`.env` configuration details:
```ini
# Provide your OpenAI API Key to generate real Q&As.
# If empty, the app will run in fallback placeholder generator mode automatically.
OPENAI_API_KEY=your_openai_api_key_here
```

---

## Running Locally

To run the development server:
```bash
uvicorn main:app --reload
```
Access the endpoints and interactive API documentation:
- **Interactive Swagger UI**: [http://127.0.0.1:8000/docs](http://127.0.0.1:8000/docs)
- **Alternative ReDoc UI**: [http://127.0.0.1:8000/redoc](http://127.0.0.1:8000/redoc)

To run the test suite:
```bash
pytest test_main.py -vv
```

---

## Running with Docker (if available)

To run DocForge in a containerized environment:

1. **Build the Docker Image**:
   ```bash
   docker build -t docforge:latest .
   ```

2. **Run the Container**:
   ```bash
   docker run -p 8000:8000 --env-file .env docforge:latest
   ```

---

## API Documentation & Example Requests/Responses

### 1. Ingesting `ct200_manual.md` (Base Version 1)
**Request**:
- Endpoint: `POST /documents/upload`
- Form Parameters:
  - `title`: `Lexus CT200h Manual`
  - `markdown_file`: *(upload `sample_data/ct200_manual.md`)*

**Response** (Status Code `201 Created`):
```json
{
  "document_id": 1,
  "version_id": 1,
  "nodes_created": 4
}
```

### 2. Ingesting `ct200_manual_v2.md` (Version 2)
**Request**:
- Endpoint: `POST /documents/1/upload-version`
- Form Parameters:
  - `markdown_file`: *(upload `sample_data/ct200_manual_v2.md`)*

**Response** (Status Code `201 Created`):
```json
{
  "document_id": 1,
  "version_id": 2,
  "nodes_created": 4
}
```

### 3. Comparing Document Versions (Diffing)
**Request**:
- Endpoint: `GET /versions/2/diff/1`

**Response** (Status Code `200 OK`):
```json
{
  "added": [
    {
      "id": 11,
      "version_id": 2,
      "parent_id": null,
      "heading": "Section 7: Fuel Pump Reset Procedure",
      "heading_level": 2,
      "body": "Explains how to manually reset the fuel pump in the event of an automatic safety shutoff.",
      "content_hash": "b4a50da8202d0cfbc4398bc68df21b068df9f2ab68411b068df9f2ab68411b06"
    }
  ],
  "removed": [
    {
      "id": 5,
      "version_id": 1,
      "parent_id": null,
      "heading": "Section 5: Audio System",
      "heading_level": 2,
      "body": "Includes high-definition radio controls, media player connections, and Bluetooth audio interface.",
      "content_hash": "5f8b8a8b...01e3"
    }
  ],
  "modified": [
    {
      "id": 8,
      "version_id": 2,
      "parent_id": null,
      "heading": "Section 2: Hybrid System Indicator",
      "heading_level": 2,
      "body": "The Hybrid System Indicator displays the state of eco-friendly driving and energy regeneration. The battery status meter has been added.",
      "content_hash": "a4d38cb88f...f201"
    },
    {
      "id": 10,
      "version_id": 2,
      "parent_id": null,
      "heading": "Section 4: Steering Wheel Switches",
      "heading_level": 2,
      "body": "Features switches for audio controls, telephone operations, trip meter adjustments, and voice commands control.",
      "content_hash": "4a3b8cb9c...8b01"
    }
  ],
  "unchanged": [
    {
      "id": 7,
      "version_id": 2,
      "parent_id": null,
      "heading": "Section 1: Instrument Panel",
      "heading_level": 2,
      "body": "The Lexus CT200h instrument panel features a customizable multi-information display showing fuel efficiency, energy flow, and odometer settings.",
      "content_hash": "fa5b8ca8c...b201"
    },
    {
      "id": 9,
      "version_id": 2,
      "parent_id": null,
      "heading": "Section 3: Multi-Information Display",
      "heading_level": 2,
      "body": "This display shows driving range, energy flow diagrams, and fuel consumption statistics.",
      "content_hash": "ba5b8ca8c...c201"
    },
    {
      "id": 12,
      "version_id": 2,
      "parent_id": null,
      "heading": "Section 6: Air Conditioning System",
      "heading_level": 2,
      "body": "Equipped with dual-zone automatic climate controls and air filtration options.",
      "content_hash": "da5b8ca8c...d201"
    }
  ]
}
```

### 4. Fuzzy Searching Contents
**Request**:
- Endpoint: `GET /search?q=horsepower`

**Response** (Status Code `200 OK`):
```json
[
  {
    "document_id": 1,
    "document_title": "Lexus CT200h Manual",
    "version_id": 2,
    "version_number": 2,
    "heading": "Section 2: Engine Specifications",
    "snippet": "...high-output electric motor. Power output is 134 horsepower combined."
  }
]
```

### 5. Creating Selection Snapshot
**Request**:
- Endpoint: `POST /selections`
- Body:
  ```json
  {
    "version_id": 1,
    "node_ids": [2, 3]
  }
  ```

**Response** (Status Code `201 Created`):
```json
{
  "id": 1,
  "version_id": 1,
  "created_at": "2026-07-17T22:15:00",
  "nodes": [
    {
      "id": 2,
      "version_id": 1,
      "parent_id": 1,
      "heading": "Section 1.1: Eco Indicator",
      "heading_level": 3,
      "body": "The Eco Driving Indicator Zone Display shows the state of eco-friendly driving.",
      "content_hash": "e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855"
    },
    {
      "id": 3,
      "version_id": 1,
      "parent_id": null,
      "heading": "Section 2: Engine Specifications",
      "heading_level": 1,
      "body": "The CT200h is powered by a 1.8-liter 4-cylinder gas engine paired with a high-output electric motor.",
      "content_hash": "c4d38cb88f...f201"
    }
  ]
}
```

### 6. Generating Q&As
**Request**:
- Endpoint: `POST /generate-qa/1`

**Response** (Status Code `200 OK`):
```json
[
  {
    "id": 1,
    "selection_id": 1,
    "node_id": 2,
    "question": "What key information is discussed under the heading 'Section 1.1: Eco Indicator'?",
    "answer": "Under 'Section 1.1: Eco Indicator', the document outlines: 'The Eco Driving Indicator Zone Display shows the state of eco-friendly driving.'",
    "node_hash_at_generation": "e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855",
    "created_at": "2026-07-17T22:15:30"
  },
  {
    "id": 2,
    "selection_id": 1,
    "node_id": 3,
    "question": "What key information is discussed under the heading 'Section 2: Engine Specifications'?",
    "answer": "Under 'Section 2: Engine Specifications', the document outlines: 'The CT200h is powered by a 1.8-liter 4-cylinder gas engine paired with a high-output electric motor.'",
    "node_hash_at_generation": "c4d38cb88f...f201",
    "created_at": "2026-07-17T22:15:30"
  }
]
```

### 7. Running Stale Detection
**Request**:
- Endpoint: `GET /generated-qa/1/stale`

**Response** (Status Code `200 OK`):
```json
{
  "stale": true,
  "changed_nodes": [
    {
      "node_id": 2,
      "heading": "Section 1.1: Eco Indicator",
      "status": "modified",
      "node_hash_at_generation": "e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855",
      "current_hash": "a4d38cb88f...f201"
    }
  ]
}
```
*(Node ID 3 remains unchanged in the latest version, whereas Node ID 2 was modified in v2, making the generated QA stale).*
