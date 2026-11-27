# System Architecture Specification

This document is the authoritative architectural reference for **Doc-Flow Automation**. All documentation updates and Pull Requests are validated against this specification via ChromaDB RAG.

## 1. High-Level Overview

Doc-Flow Automation is an event-driven AI documentation review system with two orchestration paths that converge on a unified JSON review contract (`DocReviewResult`):

1. **CI/CD Python Engine (`doc_process_flow_langchain.py`)** — runs inside GitHub Actions (`.github/workflows/doc-review.yml`) or locally via CLI. Uses LangChain Expression Language (LCEL), ChromaDB RAG, and Pydantic v2 structured outputs.
2. **Low-Code Webhook Engine (`Sample_Docs_Review_Flow_n8n.json`)** — runs in n8n for webhook-driven GitHub `pull_request` and `push` automation using OpenAI Chat Completions JSON mode.

## 2. Python Review Engine Components

The Python implementation is encapsulated in `DocumentationReviewPipeline` inside `doc_process_flow_langchain.py` (Python `3.11+`).

### 2.1 RAG Knowledge Base (`_build_knowledge_base`)

- **Document Loading:** `DirectoryLoader` with `TextLoader` (`encoding="utf-8"`) loads `**/*.md` files from `--docs-dir` (default: `./docs`).
- **Chunking:** `RecursiveCharacterTextSplitter` splits documents using `chunk_size=1000` and `chunk_overlap=200`.
- **Embeddings & Vector Store:** `OpenAIEmbeddings` (`text-embedding-3-small`) indexes chunks into `langchain_chroma.Chroma`. Supports optional persistence via `--persist-dir` and forced rebuild via `--reindex`.
- **Graceful Fallback:** If `./docs` is missing or contains no Markdown files, ChromaDB indexing is skipped and the review runs without RAG context.

### 2.2 Context Retrieval (`_retrieve_context`)

- Queries the ChromaDB retriever with `top_k=4` (input query capped at `4000` characters for embedding safety).
- Formats retrieved chunks with source file metadata before injecting them into the prompt.

### 2.3 LCEL Review Chain (`_build_chain`)

- **Prompt:** `ChatPromptTemplate` combining a strict system instruction with target content, `commit_context`, and retrieved RAG `context`.
- **LLM & Structured Output:** `ChatOpenAI` (default `gpt-4o-mini`, `temperature=0.0`) bound with `.with_structured_output(DocReviewResult, method="json_schema", strict=True)`.
- **Data Models (Pydantic v2):**
  - `DocReviewResult`: `verdict` (`"PASS" | "FAIL"`), `score` (`0–100`), `summary`, `terminology_consistent` (`bool`), `issues` (`list[ReviewIssue]`).
  - `ReviewIssue`: `severity` (`"critical" | "major" | "minor"`), `section`, `description`, `suggestion`.

### 2.4 CI/CD Interface & Exit Codes

- `extract_ci_commit_message()` parses `GITHUB_EVENT_PATH` for `pull_request` and `push` metadata.
- `extract_git_diff()` inspects changed `*.md` files against `--base-ref` (default `GITHUB_BASE_REF` or `origin/main`).
- `format_markdown_report()` renders PR/Issue reports and appends to `GITHUB_STEP_SUMMARY` when available.
- **Exit Codes:**
  - `0` — Review passed, or `--git-diff` detected no `*.md` changes.
  - `1` — CI gate failed (`--strict` enabled and `verdict == "FAIL"` or `score < min_score`).
  - `2` — Configuration or input error (missing `OPENAI_API_KEY`, missing file, or empty input).

## 3. n8n Low-Code Workflow Architecture

The n8n workflow (`Sample_Docs_Review_Flow_n8n.json`) consists of the following nodes:

1. `GitHub Webhook` (`POST /webhook/doc-review`)
2. `Event Router` (filters `pull_request` or `push` events with `*.md` changes)
3. `Has Docs Changes?` (IF gate)
4. `OpenAI Chat Review` (`POST https://api.openai.com/v1/chat/completions` with `response_format: { "type": "json_object" }`)
5. `Parse Review JSON` (parses JSON, clamps `score` to `0–100`, enforces `verdict`, generates `markdown_report`)
6. `CI Gate: PASS?` -> routes to `GitHub Status (PASS)` or `Create GitHub Issue (FAIL)`

## 4. Deprecated Patterns (Do Not Reintroduce)

Documentation and code must **not** reference or reintroduce legacy 2023 patterns:
- `langchain.chains.RetrievalQA` or `langchain.document_loaders` legacy imports
- Legacy `OpenAI()` completion models or `/v1/completions` HTTP endpoint
- Unstructured text parsing such as `.includes('PASS')`
