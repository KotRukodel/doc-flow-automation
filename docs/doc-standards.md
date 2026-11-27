# Documentation Quality & Review Standards

This guide defines the quality bar, terminology rules, and CI/CD review criteria enforced by the AI Documentation Review Gate (`doc_process_flow_langchain.py`).

## 1. Core Review Criteria

Every Markdown change (`**/*.md`) is evaluated across four dimensions:

1. **Technical Accuracy:** All CLI flags, Python classes, environment variables, API endpoints, and file paths must match the actual codebase.
2. **Architectural & Terminological Consistency:** New documentation must align with `docs/architecture.md` and use canonical component names (`DocumentationReviewPipeline`, `DocReviewResult`, `ReviewIssue`, `ChromaDB`, `LCEL`).
3. **Completeness & Reproducibility:** Setup guides and examples must state prerequisites (e.g., Python `3.11+`, `OPENAI_API_KEY`, `pip install -r requirements.txt`) and contain valid, runnable commands.
4. **Clarity & Markdown Structure:** Use clear headings, concise tables for options/configs, and properly fenced code blocks with language tags (`bash`, `python`, `yaml`, `json`).

## 2. Canonical Terminology

Always use the exact canonical names below across all project documentation:

| Canonical Term | Do Not Use |
| :--- | :--- |
| `doc_process_flow_langchain.py` | `review.py`, `main.py` |
| `DocumentationReviewPipeline` | `RetrievalQA`, `QAChain` |
| `ChatOpenAI` / `/v1/chat/completions` | `OpenAI()`, `/v1/completions` |
| `DocReviewResult` (Pydantic v2) | raw text `'PASS'` check |
| `ChromaDB` / `langchain_chroma` | legacy `langchain.vectorstores.Chroma` |
| `--docs-dir ./docs` | hardcoded undocumented paths |
| `OPENAI_API_KEY` | `OPENAI_KEY`, `API_KEY` |

## 3. Issue Severity & Gate Thresholds

### Severity Definitions

- **`critical`:** Incorrect architecture claims, broken security advice, wrong CLI flags or exit codes that break CI/CD, or reintroduction of deprecated legacy APIs (`RetrievalQA`, `/v1/completions`).
- **`major`:** Missing required prerequisites/environment variables, incomplete workflow instructions, or terminology contradictions with `./docs`.
- **`minor`:** Formatting issues, missing code block language identifiers, unclear phrasing, or non-blocking stylistic improvements.

### CI/CD Pass/Fail Policy (`--strict`)

- **Minimum Passing Score:** `70 / 100` (configurable via `--min-score`).
- **`PASS`:** `score >= 70`, zero `critical` issues, and consistent architecture/terminology.
- **`FAIL`:** One or more `critical` issues, multiple `major` issues compromising accuracy, or `score < 70`. Under `--strict`, `doc_process_flow_langchain.py` exits with code `1` to block PR merging.

## 4. Pull Request Documentation Checklist

Before opening a Pull Request that modifies `**/*.md` files, verify:

- [ ] New CLI flags or environment variables are reflected in `README.md`.
- [ ] Workflow changes remain synchronized with `.github/workflows/doc-review.yml` and `Sample_Docs_Review_Flow_n8n.json`.
- [ ] All relative links (e.g., `./doc_process_flow_diagram.mermaid`, `./llm_doc_prompts.md`) point to existing repository files.
- [ ] Examples use `gpt-4o-mini` (or `OPENAI_MODEL`) and `text-embedding-3-small` unless explicitly justified.
