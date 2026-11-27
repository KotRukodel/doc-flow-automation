#!/usr/bin/env python3
"""
RAG-powered Documentation Review Engine (LCEL + Pydantic v2 + ChromaDB).
Designed for Event-Driven CI/CD (GitHub Actions / n8n webhooks) and local CLI usage.
"""

from __future__ import annotations

import argparse
import json
import logging
import os
import subprocess
import sys
from pathlib import Path
from typing import Literal

from langchain_chroma import Chroma
from langchain_community.document_loaders import DirectoryLoader, TextLoader
from langchain_core.prompts import ChatPromptTemplate
from langchain_core.runnables import Runnable, RunnableLambda
from langchain_openai import ChatOpenAI, OpenAIEmbeddings
from langchain_text_splitters import RecursiveCharacterTextSplitter
from pydantic import BaseModel, Field, field_validator

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s | %(levelname)s | %(name)s | %(message)s",
)
logger = logging.getLogger("doc-review-engine")


# ---------------------------------------------------------------------------
# Pydantic v2 Structured Output Schemas
# ---------------------------------------------------------------------------


class ReviewIssue(BaseModel):
    """Single defect or inconsistency found during documentation review."""

    severity: Literal["critical", "major", "minor"] = Field(
        description="Severity of the documentation issue."
    )
    section: str = Field(
        description="Heading, file section, or area where the issue occurs."
    )
    description: str = Field(
        description="Clear technical explanation of what is wrong or inconsistent."
    )
    suggestion: str = Field(
        description="Concrete actionable fix to resolve the issue."
    )


class DocReviewResult(BaseModel):
    """Strictly typed structured output returned by the LLM review chain."""

    verdict: Literal["PASS", "FAIL"] = Field(
        description="Final review gate decision: PASS if ready to merge, FAIL otherwise."
    )
    score: int = Field(
        description="Overall documentation quality score from 0 to 100."
    )
    summary: str = Field(
        description="Concise executive summary of the documentation review."
    )
    terminology_consistent: bool = Field(
        description="True if terminology and architecture match existing project docs."
    )
    issues: list[ReviewIssue] = Field(
        description="List of detected issues; empty list if none found."
    )

    @field_validator("score")
    @classmethod
    def clamp_score(cls, value: int) -> int:
        return max(0, min(100, value))


# ---------------------------------------------------------------------------
# Core OOP Pipeline
# ---------------------------------------------------------------------------


SYSTEM_PROMPT = 
"""
You are a Principal Technical Writer and Staff Software Architect reviewing documentation changes in a CI/CD pipeline.

Your task is to evaluate the submitted documentation content or git diff against:
1. Technical accuracy, clarity, completeness, and Markdown formatting.
2. Architectural and terminological consistency with the existing project documentation retrieved from the knowledge base.

Rules:
- Be strict about broken architecture claims, contradictory terminology, missing prerequisites, or misleading CLI/API examples.
- If reference context is empty, evaluate based on internal consistency and software engineering best practices.
- Return verdict="FAIL" if there is at least one "critical" issue, multiple "major" issues, or if the score is below 70.
- Otherwise return verdict="PASS".
"""

USER_PROMPT = 
"""
### Source / Target
{source_name}

### CI / Commit Context
{commit_context}

### Retrieved Project Documentation Context (RAG)
{context}

### Documentation Content / Diff to Review
{content}
"""


class DocumentationReviewPipeline:
    """Encapsulates ChromaDB RAG indexing, retrieval, and LCEL structured review."""

    def __init__(
        self,
        docs_dir: str | Path = "./docs",
        persist_directory: str | Path | None = None,
        collection_name: str = "project_docs",
        model_name: str = "gpt-4o-mini",
        embedding_model: str = "text-embedding-3-small",
        chunk_size: int = 1000,
        chunk_overlap: int = 200,
        top_k: int = 4,
        reindex: bool = False,
    ) -> None:
        self.docs_dir = Path(docs_dir)
        self.persist_directory = Path(persist_directory) if persist_directory else None
        self.collection_name = collection_name
        self.model_name = model_name
        self.embedding_model = embedding_model
        self.chunk_size = chunk_size
        self.chunk_overlap = chunk_overlap
        self.top_k = top_k
        self.reindex = reindex

        self.embeddings = OpenAIEmbeddings(model=self.embedding_model)
        self.llm = ChatOpenAI(model=self.model_name, temperature=0.0)
        self.vectorstore: Chroma | None = self._build_knowledge_base()
        self.chain: Runnable = self._build_chain()

    def _build_knowledge_base(self) -> Chroma | None:
        """Index existing Markdown docs into ChromaDB or load a persisted index."""
        if (
            self.persist_directory
            and self.persist_directory.exists()
            and any(self.persist_directory.iterdir())
            and not self.reindex
        ):
            logger.info("Loading existing ChromaDB index from %s", self.persist_directory)
            return Chroma(
                collection_name=self.collection_name,
                embedding_function=self.embeddings,
                persist_directory=str(self.persist_directory),
            )

        if not self.docs_dir.exists() or not self.docs_dir.is_dir():
            logger.warning(
                "Docs directory '%s' not found. Running review without RAG context.",
                self.docs_dir,
            )
            return None

        loader = DirectoryLoader(
            str(self.docs_dir),
            glob="**/*.md",
            loader_cls=TextLoader,
            loader_kwargs={"encoding": "utf-8"},
            show_progress=False,
        )
        documents = loader.load()

        if not documents:
            logger.warning(
                "No Markdown files found in '%s'. Running review without RAG context.",
                self.docs_dir,
            )
            return None

        splitter = RecursiveCharacterTextSplitter(
            chunk_size=self.chunk_size,
            chunk_overlap=self.chunk_overlap,
        )
        splits = splitter.split_documents(documents)
        logger.info(
            "Indexed %d document(s) into %d chunk(s) for ChromaDB.",
            len(documents),
            len(splits),
        )

        chroma_kwargs: dict = {
            "documents": splits,
            "embedding": self.embeddings,
            "collection_name": self.collection_name,
        }
        if self.persist_directory:
            self.persist_directory.mkdir(parents=True, exist_ok=True)
            chroma_kwargs["persist_directory"] = str(self.persist_directory)

        return Chroma.from_documents(**chroma_kwargs)

    def _retrieve_context(self, query: str) -> str:
        """Retrieve relevant existing documentation chunks for grounding."""
        if self.vectorstore is None:
            return "No existing reference documentation indexed."

        retriever = self.vectorstore.as_retriever(search_kwargs={"k": self.top_k})
        docs = retriever.invoke(query[:4000])  # Cap query length for embedding safety

        if not docs:
            return "No matching context found in existing documentation."

        formatted_chunks: list[str] = []
        for idx, doc in enumerate(docs, start=1):
            source = doc.metadata.get("source", "unknown")
            formatted_chunks.append(f"[{idx}] Source: {source}\n{doc.page_content}")
        return "\n\n---\n\n".join(formatted_chunks)

    def _build_chain(self) -> Runnable:
        """Build the LCEL review chain with guaranteed Pydantic structured output."""
        prompt = ChatPromptTemplate.from_messages(
            [
                ("system", SYSTEM_PROMPT),
                ("human", USER_PROMPT),
            ]
        )

        structured_llm = self.llm.with_structured_output(
            DocReviewResult,
            method="json_schema",
            strict=True,
        )

        return (
            {
                "context": RunnableLambda(lambda x: self._retrieve_context(x["content"])),
                "content": lambda x: x["content"],
                "commit_context": lambda x: x.get("commit_context", "N/A"),
                "source_name": lambda x: x.get("source_name", "CLI input"),
            }
            | prompt
            | structured_llm
        )

    def review(
        self,
        content: str,
        source_name: str = "CLI input",
        commit_context: str = "N/A",
    ) -> DocReviewResult:
        """Execute the LCEL pipeline and return a validated DocReviewResult."""
        if not content.strip():
            raise ValueError("Review content is empty.")

        return self.chain.invoke(
            {
                "content": content,
                "source_name": source_name,
                "commit_context": commit_context,
            }
        )


# ---------------------------------------------------------------------------
# CI/CD & CLI Helpers
# ---------------------------------------------------------------------------


def extract_ci_commit_message() -> str:
    """Extract PR or push metadata from GitHub Actions GITHUB_EVENT_PATH."""
    event_path = os.getenv("GITHUB_EVENT_PATH")
    if not event_path:
        return "Local run (GITHUB_EVENT_PATH not set)."

    path = Path(event_path)
    if not path.exists():
        logger.warning("GITHUB_EVENT_PATH points to missing file: %s", event_path)
        return "GITHUB_EVENT_PATH file not found."

    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        logger.warning("Failed to parse GITHUB_EVENT_PATH: %s", exc)
        return "Unable to parse GitHub event payload."

    # Pull Request event
    if "pull_request" in payload:
        pr = payload["pull_request"]
        title = pr.get("title", "")
        body = pr.get("body") or ""
        number = pr.get("number", "?")
        head_ref = pr.get("head", {}).get("ref", "unknown")
        base_ref = pr.get("base", {}).get("ref", "unknown")
        return (
            f"GitHub PR #{number} ({head_ref} -> {base_ref})\n"
            f"Title: {title}\n"
            f"Description: {body[:1000]}"
        )

    # Push event
    commits = payload.get("commits", [])
    if commits:
        messages = [
            f"- {c.get('id', '')[:7]}: {c.get('message', '').splitlines()[0]}"
            for c in commits
        ]
        return "GitHub Push Commits:\n" + "\n".join(messages)

    return f"GitHub Event: {os.getenv('GITHUB_EVENT_NAME', 'unknown')}"


def extract_git_diff(base_ref: str = "origin/main") -> str:
    """Collect Markdown git diff against base_ref or fallback to working tree diff."""
    commands = [
        ["git", "diff", f"{base_ref}...HEAD", "--", "*.md"],
        ["git", "diff", "HEAD~1", "HEAD", "--", "*.md"],
        ["git", "diff", "--", "*.md"],
    ]
    for cmd in commands:
        try:
            proc = subprocess.run(
                cmd,
                capture_output=True,
                text=True,
                check=False,
            )
            if proc.returncode == 0 and proc.stdout.strip():
                logger.info("Loaded diff via: %s", " ".join(cmd))
                return proc.stdout
        except OSError:
            break
    return ""


def format_markdown_report(result: DocReviewResult, source_name: str) -> str:
    """Render DocReviewResult into a GitHub Issue / PR comment Markdown report."""
    badge = "✅ PASS" if result.verdict == "PASS" else "❌ FAIL"
    consistency = "Yes" if result.terminology_consistent else "No"

    lines = [
        f"## AI Documentation Review: {badge}",
        "",
        f"- **Target:** `{source_name}`",
        f"- **Score:** `{result.score}/100`",
        f"- **Terminology & Architecture Consistent:** `{consistency}`",
        "",
        "### Summary",
        result.summary,
        "",
    ]

    if result.issues:
        lines.append("### Detected Issues")
        for idx, issue in enumerate(result.issues, start=1):
            lines.extend(
                [
                    f"{idx}. **[{issue.severity.upper()}] `{issue.section}`**",
                    f"   - **Problem:** {issue.description}",
                    f"   - **Suggestion:** {issue.suggestion}",
                ]
            )
    else:
        lines.append("### Detected Issues\nNo issues detected.")

    return "\n".join(lines)


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="RAG-grounded AI documentation reviewer for CI/CD pipelines."
    )
    input_group = parser.add_mutually_exclusive_group()
    input_group.add_argument(
        "--file",
        type=Path,
        help="Path to a Markdown file to review.",
    )
    input_group.add_argument(
        "--diff",
        type=Path,
        help="Path to a .diff/.patch file to review.",
    )
    input_group.add_argument(
        "--text",
        type=str,
        help="Inline documentation text or diff string to review.",
    )
    input_group.add_argument(
        "--git-diff",
        action="store_true",
        help="Automatically extract git diff for *.md files.",
    )

    parser.add_argument(
        "--base-ref",
        default=os.getenv("GITHUB_BASE_REF", "origin/main"),
        help="Base git ref for --git-diff (default: GITHUB_BASE_REF or origin/main).",
    )
    parser.add_argument(
        "--docs-dir",
        type=Path,
        default=Path("./docs"),
        help="Directory with reference Markdown docs for RAG (default: ./docs).",
    )
    parser.add_argument(
        "--persist-dir",
        type=Path,
        default=None,
        help="Optional directory to persist ChromaDB index.",
    )
    parser.add_argument(
        "--reindex",
        action="store_true",
        help="Force rebuild of ChromaDB index even if persist-dir exists.",
    )
    parser.add_argument(
        "--model",
        default=os.getenv("OPENAI_MODEL", "gpt-4o-mini"),
        help="OpenAI chat model (default: OPENAI_MODEL env or gpt-4o-mini).",
    )
    parser.add_argument(
        "--output",
        type=Path,
        default=Path("review_report.json"),
        help="Path to save structured JSON report (default: review_report.json).",
    )
    parser.add_argument(
        "--markdown-output",
        type=Path,
        default=None,
        help="Optional path to save Markdown report for PR/Issue comments.",
    )
    parser.add_argument(
        "--min-score",
        type=int,
        default=70,
        help="Minimum passing quality score when --strict is enabled (default: 70).",
    )
    parser.add_argument(
        "--strict",
        action="store_true",
        help="Exit with code 1 if verdict is FAIL or score < min-score (blocks CI/CD PR).",
    )
    return parser.parse_args()


def resolve_input_content(args: argparse.Namespace) -> tuple[str, str]:
    """Resolve input content and human-readable source name from CLI/CI inputs."""
    if args.file:
        if not args.file.exists():
            raise FileNotFoundError(f"Target file not found: {args.file}")
        return args.file.read_text(encoding="utf-8"), str(args.file)

    if args.diff:
        if not args.diff.exists():
            raise FileNotFoundError(f"Diff file not found: {args.diff}")
        return args.diff.read_text(encoding="utf-8"), str(args.diff)

    if args.text:
        return args.text, "inline-text"

    if args.git_diff:
        diff_content = extract_git_diff(args.base_ref)
        if diff_content:
            return diff_content, f"git-diff ({args.base_ref}..HEAD)"
        logger.info("No Markdown changes found in git diff.")
        return "", f"git-diff ({args.base_ref}..HEAD)"

    if not sys.stdin.isatty():
        stdin_text = sys.stdin.read()
        if stdin_text.strip():
            return stdin_text, "stdin"

    # Fallback: review commit/PR metadata itself if invoked purely from GitHub Actions
    ci_context = extract_ci_commit_message()
    if os.getenv("GITHUB_EVENT_PATH"):
        return ci_context, "github-event-payload"

    raise ValueError(
        "No input provided. Use --file, --diff, --text, --git-diff, or pipe via stdin."
    )


def main() -> int:
    if not os.getenv("OPENAI_API_KEY"):
        logger.error("OPENAI_API_KEY environment variable is not set.")
        return 2

    args = parse_args()

    try:
        content, source_name = resolve_input_content(args)
    except (FileNotFoundError, ValueError) as exc:
        logger.error("%s", exc)
        return 2

    if args.git_diff and not content.strip():
        logger.info("Skipping review: no Markdown diff detected.")
        return 0

    commit_context = extract_ci_commit_message()

    pipeline = DocumentationReviewPipeline(
        docs_dir=args.docs_dir,
        persist_directory=args.persist_dir,
        model_name=args.model,
        reindex=args.reindex,
    )

    result = pipeline.review(
        content=content,
        source_name=source_name,
        commit_context=commit_context,
    )

    # Save structured JSON report
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(result.model_dump_json(indent=2), encoding="utf-8")
    logger.info("Structured JSON report saved to %s", args.output)

    # Render and optionally save Markdown report
    md_report = format_markdown_report(result, source_name)
    if args.markdown_output:
        args.markdown_output.parent.mkdir(parents=True, exist_ok=True)
        args.markdown_output.write_text(md_report, encoding="utf-8")
        logger.info("Markdown report saved to %s", args.markdown_output)

    # Write to GitHub Actions Job Summary automatically if available
    step_summary = os.getenv("GITHUB_STEP_SUMMARY")
    if step_summary:
        with open(step_summary, "a", encoding="utf-8") as fh:
            fh.write(md_report + "\n")

    print(result.model_dump_json(indent=2))

    is_failed = result.verdict == "FAIL" or result.score < args.min_score
    if args.strict and is_failed:
        logger.error(
            "CI Gate failed: verdict=%s, score=%d (min_score=%d)",
            result.verdict,
            result.score,
            args.min_score,
        )
        return 1

    return 0


if __name__ == "__main__":
    sys.exit(main())
