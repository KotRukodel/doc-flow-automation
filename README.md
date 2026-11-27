# Doc-Flow Automation (AI-Powered Documentation CI/CD Gate)

Event-driven AI pipeline for automated technical documentation review, RAG-based architectural consistency checks, and strict CI/CD quality gating. Supports both a **Python LangChain (LCEL) + ChromaDB engine** for GitHub Actions / CLI and a **low-code n8n webhook workflow** using OpenAI Chat Completions JSON mode.

## Architecture

> Visual diagram: [`doc_process_flow_diagram.mermaid`](./doc_process_flow_diagram.mermaid)

```
+-----------------------+       +-----------------------------------+
|  GitHub Push / PR     | ----> | Event Router                      |
|  (*.md changes)       |       | (GITHUB_EVENT_PATH / n8n Webhook) |
+-----------------------+       +-----------------+-----------------+
                                                  |
                        +-------------------------+-------------------------+
                        |                                                   |
                        v                                                   v
+---------------------------------------+                 +-----------------------------------+
| Python Engine (GitHub Actions / CLI)  |                 | n8n Low-Code Engine               |
| doc_process_flow_langchain.py         |                 | Sample_Docs_Review_Flow_n8n.json  |
+-------------------+-------------------+                 +-----------------+-----------------+
                    |                                                       |
                    v                                                       v
+---------------------------------------+                 +-----------------------------------+
| ChromaDB RAG (./docs/**/*.md)         |                 | POST /v1/chat/completions         |
| DirectoryLoader + TextLoader          |                 | response_format: json_object      |
| OpenAIEmbeddings -> Chroma retriever  |                 | -> Parse Review JSON              |
+-------------------+-------------------+                 +-----------------+-----------------+
                    |                                                       |
                    v                                                       |
+---------------------------------------+                                   |
| LCEL Chain: ChatPromptTemplate        |                                   |
| | ChatOpenAI.with_structured_output() |                                   |
+-------------------+-------------------+                                   |
                    |                                                       |
                    +-------------------------+-----------------------------+
                                              |
                                              v
                              +-------------------------------+
                              | DocReviewResult (Pydantic v2) |
                              | verdict: PASS | FAIL          |
                              | score: 0..100, issues[]       |
                              +---------------+---------------+
                                              |
                            +-----------------+-----------------+
                            |                                   |
                            v                                   v
               +-------------------------+         +-------------------------+
               | PASS (score >= 70)      |         | FAIL (--strict)         |
               | exit(0) / Commit Status |         | exit(1) Blocks PR       |
               | + PR Summary Report     |         | + GitHub Issue / Comment|
               +-------------------------+         +-------------------------+
```

## Repository Structure

| File | Purpose |
| :--- | :--- |
| `doc_process_flow_langchain.py` | Main OOP/LCEL review engine with ChromaDB RAG, Pydantic v2 structured output, and CI/CD CLI |
| `requirements.txt` | Python dependencies (LangChain `>=0.3`, OpenAI, ChromaDB, Pydantic v2) |
| `Sample_Docs_Review_Flow_n8n.json` | Importable n8n workflow using `/v1/chat/completions` and JSON mode |
| `doc_process_flow_diagram.mermaid` | Mermaid architecture flowchart for both Python CI and n8n paths |
| `llm_doc_prompts.md` | Standardized system/user prompts and `DocReviewResult` schema reference |
| `.github/workflows/doc-review.yml` | GitHub Actions workflow for PR gating, PR comments, and artifact uploads |
| `docs/` | *(Optional/Recommended)* Reference Markdown documentation indexed by ChromaDB for RAG |

## Key Features

- **Modern LangChain Stack (LCEL):** Built with `langchain_openai.ChatOpenAI`, `langchain_core`, `langchain_chroma`, and `langchain_text_splitters`.
- **Guaranteed Structured Outputs:** Enforces `DocReviewResult` and `ReviewIssue` via `.with_structured_output(DocReviewResult, method="json_schema", strict=True)` — eliminating brittle substring checks.
- **RAG Context Grounding:** Indexes `./docs/**/*.md` into ChromaDB (`text-embedding-3-small`) so documentation diffs are verified against existing architecture and terminology. Gracefully falls back if `./docs` is missing or empty.
- **Event-Driven CI/CD Integration:** Parses `GITHUB_EVENT_PATH` (`pull_request` and `push`), reads `git diff`, appends reports to `$GITHUB_STEP_SUMMARY`, exports JSON/Markdown files, and returns deterministic exit codes.

## Quick Start (CLI)

### 1. Prerequisites & Installation

- Python `3.11+`
- An OpenAI API key (`OPENAI_API_KEY`)

```bash
python -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
export OPENAI_API_KEY="sk-..."
```

### 2. Optional: Prepare RAG Knowledge Base

Place your baseline project documentation (architecture specs, style guides, `llm_doc_prompts.md`, etc.) inside `./docs`:

```bash
mkdir -p docs
cp llm_doc_prompts.md docs/
```

### 3. Run Documentation Review

Review a specific Markdown file against `./docs`:

```bash
python doc_process_flow_langchain.py \
  --file README.md \
  --docs-dir ./docs \
  --output review_report.json \
  --markdown-output review_report.md \
  --strict
```

Review changed `*.md` files in the current branch via `git diff`:

```bash
python doc_process_flow_langchain.py \
  --git-diff \
  --base-ref origin/main \
  --docs-dir ./docs \
  --persist-dir ./.chroma_db \
  --strict
```

Pipe content via `stdin`:

```bash
cat docs/architecture.md | python doc_process_flow_langchain.py --strict
```

## CLI Reference

### Options

| Flag | Default | Description |
| :--- | :--- | :--- |
| `--file` | — | Path to a Markdown file to review |
| `--diff` | — | Path to a `.diff` or `.patch` file to review |
| `--text` | — | Inline documentation text or diff string |
| `--git-diff` | `false` | Automatically extract `git diff` for `*.md` files |
| `--base-ref` | `GITHUB_BASE_REF` or `origin/main` | Base git ref used with `--git-diff` |
| `--docs-dir` | `./docs` | Directory containing reference `**/*.md` files for ChromaDB RAG |
| `--persist-dir` | `None` | Optional directory to persist/reuse the ChromaDB vector index |
| `--reindex` | `false` | Force rebuild of the ChromaDB index even if `--persist-dir` exists |
| `--model` | `OPENAI_MODEL` or `gpt-4o-mini` | OpenAI chat model name |
| `--output` | `review_report.json` | Output path for the structured JSON report |
| `--markdown-output` | `None` | Optional output path for the formatted Markdown report |
| `--min-score` | `70` | Minimum passing score (`0–100`) enforced when `--strict` is set |
| `--strict` | `false` | Exit with code `1` if `verdict == "FAIL"` or `score < min-score` |

> **Input Resolution Order:** `--file` / `--diff` / `--text` / `--git-diff` → `stdin` (if piped) → `GITHUB_EVENT_PATH` payload fallback.

### Environment Variables

| Variable | Required | Description |
| :--- | :--- | :--- |
| `OPENAI_API_KEY` | Yes | OpenAI API key used by `ChatOpenAI` and `OpenAIEmbeddings` |
| `OPENAI_MODEL` | No | Overrides default chat model (`gpt-4o-mini`) |
| `GITHUB_EVENT_PATH` | No | Automatically set by GitHub Actions to extract PR/commit metadata |
| `GITHUB_BASE_REF` | No | Automatically set on GitHub PRs; used as default `--base-ref` |
| `GITHUB_STEP_SUMMARY` | No | Automatically set by GitHub Actions; receives the Markdown report |

### Exit Codes

| Code | Meaning |
| :--- | :--- |
| `0` | Review passed (or `--git-diff` found no `*.md` changes to review) |
| `1` | CI gate failed (`--strict` enabled and `verdict == "FAIL"` or `score < min-score`) |
| `2` | Configuration or input error (missing `OPENAI_API_KEY`, missing file, or empty input) |

## Structured Output Contract (`DocReviewResult`)

Both the Python LCEL chain and the n8n workflow converge on the following JSON schema (see [`llm_doc_prompts.md`](./llm_doc_prompts.md)):

```json
{
  "verdict": "PASS",
  "score": 92,
  "summary": "Documentation matches existing architecture and accurately documents CLI flags.",
  "terminology_consistent": true,
  "issues": [
    {
      "severity": "minor",
      "section": "Quick Start",
      "description": "Python version requirement is not stated explicitly.",
      "suggestion": "Specify Python 3.11+ in the Prerequisites section."
    }
  ]
}
```

## GitHub Actions CI/CD Integration

The workflow in [`.github/workflows/doc-review.yml`](./.github/workflows/doc-review.yml) triggers on `pull_request` and `push` (to `main`) whenever `**/*.md` files change:

1. Checks out the repository with `fetch-depth: 0` so `git diff` can compare against the base branch.
2. Runs `doc_process_flow_langchain.py --git-diff --strict` using `secrets.OPENAI_API_KEY`.
3. Posts the generated `review_report.md` directly to the Pull Request as a comment (even if `--strict` fails the job, via `if: always()`).
4. Uploads `review_report.json` and `review_report.md` as build artifacts.

To enable it, add `OPENAI_API_KEY` to **Repository Settings → Secrets and variables → Actions**.

## n8n Low-Code Integration

Import [`Sample_Docs_Review_Flow_n8n.json`](./Sample_Docs_Review_Flow_n8n.json) into your n8n instance for webhook-driven orchestration:

1. **GitHub Webhook** (`POST /webhook/doc-review`) — receives GitHub `pull_request` or `push` events.
2. **Event Router** (`Code`) — normalizes PR/commit metadata and sets `should_review = true` only when `pull_request` or `*.md` changes are present.
3. **Has Docs Changes?** (`IF`) — skips non-documentation commits.
4. **OpenAI Chat Review** (`HTTP Request`) — calls `POST https://api.openai.com/v1/chat/completions` with `model: "gpt-4o-mini"`, `temperature: 0`, and `response_format: { "type": "json_object" }`.
5. **Parse Review JSON** (`Code`) — validates the JSON payload, clamps `score` (`0–100`), enforces `verdict` (`PASS` / `FAIL`), and renders `markdown_report`.
6. **CI Gate: PASS?** (`IF`) — routes `PASS` to **GitHub Status (PASS)** (`/statuses/{sha}`) and `FAIL` to **Create GitHub Issue (FAIL)** (`/issues` with labels `documentation`, `ai-review-failed`).

Required n8n environment variables (or switch HTTP nodes to n8n Credentials):
- `OPENAI_API_KEY`
- `GITHUB_TOKEN` (with `repo` / `statuses` / `issues` write permissions)
