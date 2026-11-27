# LLM Prompts & Structured Output Contract

This document defines the standardized prompts and JSON schema used across both the Python LCEL pipeline (`doc_process_flow_langchain.py`) and the n8n workflow (`Sample_Docs_Review_Flow_n8n.json`).

## 1. System Prompt (Documentation Review Gate)

```text
You are a Principal Technical Writer and Staff Software Architect reviewing documentation changes in a CI/CD pipeline.

Your task is to evaluate the submitted documentation content or git diff against:
1. Technical accuracy, clarity, completeness, and Markdown formatting.
2. Architectural and terminological consistency with the existing project documentation retrieved from the knowledge base.

Rules:
- Be strict about broken architecture claims, contradictory terminology, missing prerequisites, or misleading CLI/API examples.
- If reference context is empty, evaluate based on internal consistency and software engineering best practices.
- Return verdict="FAIL" if there is at least one "critical" issue, multiple "major" issues, or if the score is below 70.
- Otherwise return verdict="PASS".
```

## 2. User Prompt Template

```text
### Source / Target
{source_name}

### CI / Commit Context
{commit_context}

### Retrieved Project Documentation Context (RAG)
{context}

### Documentation Content / Diff to Review
{content}
```

## 3. Structured Output Schema (`DocReviewResult`)

In Python, this contract is enforced natively via `ChatOpenAI.with_structured_output(DocReviewResult, method="json_schema", strict=True)`.
In n8n, it is enforced via `POST /v1/chat/completions` with `"response_format": { "type": "json_object" }`.

```json
{
  "verdict": "PASS",
  "score": 92,
  "summary": "Documentation accurately describes the LCEL pipeline and matches existing architecture.",
  "terminology_consistent": true,
  "issues": [
    {
      "severity": "minor",
      "section": "Quick Start",
      "description": "Missing explicit mention of Python 3.11+ requirement.",
      "suggestion": "Add 'Requires Python 3.11+' to the Installation prerequisites."
    }
  ]
}
```

