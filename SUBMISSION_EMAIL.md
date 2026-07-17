Subject: Submission: DocForge Document Ingestion & Q&A Pipeline Backend

Dear Hiring Team,

I am pleased to submit my implementation of the DocForge backend assignment. The project is fully complete, tested, and ready for review.

### Deliverables

- **GitHub Repository**: [GitHub Repository Link Placeholder]
- **Technical Approach Document**: [Approach Document Link/Path Placeholder]

### Key Achievements

1. **Robust Markdown Parser**: Implemented a stack-based algorithm that parses irregular headers, code blocks, lists, and empty sections into a database-backed tree structure.
2. **Version Comparison**: Designed a hashing-based diffing engine that identifies added, modified, removed, and unchanged nodes between document versions.
3. **Q&A Pipeline & Stale Check**: Successfully built a selection snapshot engine, LLM generation with OpenAI integration (and automated offline template fallback), and stale status monitoring based on content hashes.
4. **Clean Code & Design**: Built modern SQLAlchemy 2.0 and FastAPI schemas with Swagger annotations, logging, clean error management, and 100% passing tests (11/11 cases).

### How to Run

1. Install dependencies:
   ```bash
   pip install -r requirements.txt
   ```
2. Start the dev server:
   ```bash
   uvicorn main:app --reload
   ```
3. Run tests:
   ```bash
   pytest test_main.py -vv
   ```

Thank you for your time and consideration. I look forward to your feedback.

Best regards,
[Your Name]
[Your Contact Information]
