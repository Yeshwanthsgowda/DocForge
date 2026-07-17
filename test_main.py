import os
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from database import Base, get_db
from main import app
import parser

# Create an in-memory SQLite database for testing with StaticPool
SQLALCHEMY_DATABASE_URL = "sqlite:///:memory:"
engine = create_engine(
    SQLALCHEMY_DATABASE_URL,
    connect_args={"check_same_thread": False},
    poolclass=StaticPool
)
TestingSessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)

def override_get_db():
    db = TestingSessionLocal()
    try:
        yield db
    finally:
        db.close()

app.dependency_overrides[get_db] = override_get_db

client = TestClient(app)

@pytest.fixture(autouse=True)
def setup_db():
    # Create the tables in the in-memory database
    Base.metadata.create_all(bind=engine)
    yield
    Base.metadata.drop_all(bind=engine)

def test_markdown_parser():
    markdown_content = """Some intro text before any headings.

# Section 1
This is the body of section 1.
- Item 1
- Item 2

## Section 1.1
This is section 1.1 body.

```python
def hello():
    print("world")
```

# Section 2
Hello world from Section 2.
"""
    nodes = parser.parse_markdown(markdown_content, document_title="My Title")

    assert len(nodes) == 3  # Intro, Section 1, Section 2
    assert nodes[0].heading == "My Title"
    assert "intro text" in nodes[0].body

    assert nodes[1].heading == "Section 1"
    assert len(nodes[1].children) == 1
    assert nodes[1].children[0].heading == "Section 1.1"
    assert "```python" in nodes[1].children[0].body

    assert nodes[2].heading == "Section 2"
    assert nodes[2].body == "Hello world from Section 2."

def test_upload_and_browse():
    markdown_content = """# Title 1
Body 1
## Subtitle 1
Body 1.1
"""
    # Test upload
    response = client.post(
        "/documents/upload",
        data={"title": "Test Document"},
        files={"markdown_file": ("test.md", markdown_content, "text/markdown")}
    )
    assert response.status_code == 201
    res_data = response.json()
    assert "document_id" in res_data
    assert "version_id" in res_data
    assert res_data["nodes_created"] == 2

    doc_id = res_data["document_id"]
    version_id = res_data["version_id"]

    # Test GET /documents
    response = client.get("/documents")
    assert response.status_code == 200
    docs = response.json()
    assert len(docs) == 1
    assert docs[0]["title"] == "Test Document"

    # Test GET /documents/{doc_id}
    response = client.get(f"/documents/{doc_id}")
    assert response.status_code == 200
    assert response.json()["title"] == "Test Document"

    # Test GET /documents/{doc_id}/versions
    response = client.get(f"/documents/{doc_id}/versions")
    assert response.status_code == 200
    versions = response.json()
    assert len(versions) == 1
    assert versions[0]["version_number"] == 1

    # Test GET /versions/{version_id}/tree
    response = client.get(f"/versions/{version_id}/tree")
    assert response.status_code == 200
    tree = response.json()
    assert len(tree) == 1
    assert tree[0]["heading"] == "Title 1"
    assert tree[0]["body"] == "Body 1"
    assert len(tree[0]["children"]) == 1
    assert tree[0]["children"][0]["heading"] == "Subtitle 1"
    assert tree[0]["children"][0]["body"] == "Body 1.1"

def test_versioning_and_diff():
    # 1. Upload initial version 1
    markdown_v1 = """# Section A
Original Body A
# Section B
Original Body B
"""
    resp1 = client.post(
        "/documents/upload",
        data={"title": "Doc for Diff"},
        files={"markdown_file": ("v1.md", markdown_v1, "text/markdown")}
    )
    assert resp1.status_code == 201
    doc_id = resp1.json()["document_id"]
    v1_id = resp1.json()["version_id"]

    # 2. Upload updated version 2 (Section A is modified, Section B is removed, Section C is added)
    markdown_v2 = """# Section A
Modified Body A
# Section C
New Section C
"""
    resp2 = client.post(
        f"/documents/{doc_id}/upload-version",
        files={"markdown_file": ("v2.md", markdown_v2, "text/markdown")}
    )
    assert resp2.status_code == 201
    v2_id = resp2.json()["version_id"]

    # 3. GET diff
    resp_diff = client.get(f"/versions/{v2_id}/diff/{v1_id}")
    assert resp_diff.status_code == 200
    diff_data = resp_diff.json()

    # Section C is added
    assert len(diff_data["added"]) == 1
    assert diff_data["added"][0]["heading"] == "Section C"

    # Section B is removed
    assert len(diff_data["removed"]) == 1
    assert diff_data["removed"][0]["heading"] == "Section B"

    # Section A is modified
    assert len(diff_data["modified"]) == 1
    assert diff_data["modified"][0]["heading"] == "Section A"

    # Nothing is unchanged
    assert len(diff_data["unchanged"]) == 0

def test_search_content():
    markdown_content = """# Fruit Section
Apples are red and sweet. Bananas are yellow.
# Vegetable Section
Carrots are orange. Broccoli is green.
"""
    client.post(
        "/documents/upload",
        data={"title": "Healthy Foods"},
        files={"markdown_file": ("foods.md", markdown_content, "text/markdown")}
    )

    # Search for case-insensitive keyword
    resp = client.get("/search?q=sweet")
    assert resp.status_code == 200
    results = resp.json()
    assert len(results) == 1
    assert results[0]["heading"] == "Fruit Section"
    assert "Apples" in results[0]["snippet"]

    # Search non-matching
    resp = client.get("/search?q=pizza")
    assert resp.status_code == 200
    assert len(resp.json()) == 0

def test_selections_qa_and_stale():
    # 1. Upload document
    markdown_v1 = """# Section X
This is section X content.
# Section Y
This is section Y content.
"""
    resp_upload = client.post(
        "/documents/upload",
        data={"title": "QA Test Doc"},
        files={"markdown_file": ("doc.md", markdown_v1, "text/markdown")}
    )
    assert resp_upload.status_code == 201
    doc_id = resp_upload.json()["document_id"]
    v1_id = resp_upload.json()["version_id"]

    # Retrieve nodes to get their IDs
    tree_resp = client.get(f"/versions/{v1_id}/tree")
    nodes = tree_resp.json()
    node_x_id = nodes[0]["id"]
    node_y_id = nodes[1]["id"]

    # 2. Create selection
    resp_sel = client.post(
        "/selections",
        json={"version_id": v1_id, "node_ids": [node_x_id, node_y_id]}
    )
    assert resp_sel.status_code == 201
    sel_id = resp_sel.json()["id"]

    # Get selection details
    resp_get_sel = client.get(f"/selections/{sel_id}")
    assert resp_get_sel.status_code == 200
    assert len(resp_get_sel.json()["nodes"]) == 2

    # 3. Generate QA (Mode 2 fallback will run because no OPENAI_API_KEY env is set in test environment)
    resp_qa = client.post(f"/generate-qa/{sel_id}")
    assert resp_qa.status_code == 200
    qa_list = resp_qa.json()
    assert len(qa_list) == 2
    assert "Section X" in qa_list[0]["question"] or "Section X" in qa_list[1]["question"]

    # Get generated QA list
    resp_get_qa = client.get(f"/generated-qa/{sel_id}")
    assert resp_get_qa.status_code == 200
    assert len(resp_get_qa.json()) == 2

    # 4. Check stale (should be false since no newer version exists)
    resp_stale = client.get(f"/generated-qa/{sel_id}/stale")
    assert resp_stale.status_code == 200
    assert resp_stale.json()["stale"] is False
    assert len(resp_stale.json()["changed_nodes"]) == 0

    # 5. Upload new version making Section X modified and Section Y removed
    markdown_v2 = """# Section X
This is section X modified content.
"""
    resp_v2 = client.post(
        f"/documents/{doc_id}/upload-version",
        files={"markdown_file": ("doc2.md", markdown_v2, "text/markdown")}
    )
    assert resp_v2.status_code == 201

    # 6. Check stale again (should be true, with Section X modified and Section Y removed)
    resp_stale_v2 = client.get(f"/generated-qa/{sel_id}/stale")
    assert resp_stale_v2.status_code == 200
    stale_data = resp_stale_v2.json()
    assert stale_data["stale"] is True
    assert len(stale_data["changed_nodes"]) == 2

    statuses = {item["heading"]: item["status"] for item in stale_data["changed_nodes"]}
    assert statuses["Section X"] == "modified"
    assert statuses["Section Y"] == "removed"

def test_upload_edge_cases():
    markdown_content = "# Test\nContent"

    # First upload
    response1 = client.post(
        "/documents/upload",
        data={"title": "Duplicate Doc"},
        files={"markdown_file": ("test.md", markdown_content, "text/markdown")}
    )
    assert response1.status_code == 201

    # Duplicate upload should fail with 400
    response2 = client.post(
        "/documents/upload",
        data={"title": "Duplicate Doc"},
        files={"markdown_file": ("test.md", markdown_content, "text/markdown")}
    )
    assert response2.status_code == 400
    assert "already exists" in response2.json()["detail"]

    # Empty file upload should fail with 400
    response3 = client.post(
        "/documents/upload",
        data={"title": "Empty Doc"},
        files={"markdown_file": ("test.md", "", "text/markdown")}
    )
    assert response3.status_code == 400
    assert "empty" in response3.json()["detail"]

def test_missing_resources():
    # Missing document detail
    response = client.get("/documents/99999")
    assert response.status_code == 404

    # Missing document versions
    response = client.get("/documents/99999/versions")
    assert response.status_code == 404

    # Missing tree version
    response = client.get("/versions/99999/tree")
    assert response.status_code == 404

    # Missing selection
    response = client.get("/selections/99999")
    assert response.status_code == 404

    # Generating QA for missing selection
    response = client.post("/generate-qa/99999")
    assert response.status_code == 404

    # Stale detection for missing selection
    response = client.get("/generated-qa/99999/stale")
    assert response.status_code == 404

def test_invalid_selections():
    # 1. Upload a valid document to get a valid version ID
    markdown_content = "# Section X\nContent"
    resp = client.post(
        "/documents/upload",
        data={"title": "Selection Validation Doc"},
        files={"markdown_file": ("test.md", markdown_content, "text/markdown")}
    )
    assert resp.status_code == 201
    version_id = resp.json()["version_id"]

    # Empty node IDs list should fail with 400
    response = client.post(
        "/selections",
        json={"version_id": version_id, "node_ids": []}
    )
    assert response.status_code == 400
    assert "empty" in response.json()["detail"]

    # Non-existing version ID should fail with 404
    response2 = client.post(
        "/selections",
        json={"version_id": 99999, "node_ids": [1]}
    )
    assert response2.status_code == 404

    # Non-existing node IDs for a valid version should fail with 400
    response3 = client.post(
        "/selections",
        json={"version_id": version_id, "node_ids": [99999]}
    )
    assert response3.status_code == 400

# ====================================================
# Irregular Markdown Parser Tests
# ====================================================

def test_parser_irregular_duplicate_headings():
    markdown_content = """# Section A
Body A
# Section A
Body A Duplicate
"""
    nodes = parser.parse_markdown(markdown_content, document_title="Test Duplicate")
    # Duplicate headings should be parsed as separate nodes with identical heading/level keys.
    # Introduction is empty, so it's not prepended.
    assert len(nodes) == 2  # Section A, Section A
    assert nodes[0].heading == "Section A"
    assert nodes[1].heading == "Section A"
    assert nodes[0].body == "Body A"
    assert nodes[1].body == "Body A Duplicate"

def test_parser_irregular_level_jumps():
    markdown_content = """# Section 1
Body 1
### Section 1.1.1
Body nested deep directly.
"""
    nodes = parser.parse_markdown(markdown_content, document_title="Test Level Jump")
    # The stack parser should push Section 1.1.1 as a child of Section 1 despite jumping from level 1 to 3.
    # Introduction is empty, so it's not prepended.
    assert len(nodes) == 1
    assert nodes[0].heading == "Section 1"
    assert len(nodes[0].children) == 1
    assert nodes[0].children[0].heading == "Section 1.1.1"
    assert nodes[0].children[0].heading_level == 3

def test_parser_irregular_empty_sections():
    markdown_content = """# Section 1
# Section 2
Body 2
"""
    nodes = parser.parse_markdown(markdown_content, document_title="Test Empty Sections")
    # Section 1 should have empty body string, Section 2 has body
    assert len(nodes) == 2
    assert nodes[0].heading == "Section 1"
    assert nodes[0].body == ""
    assert nodes[1].heading == "Section 2"
    assert nodes[1].body == "Body 2"
