"""Recall of MemoryManager.search on a fixed labeled note set.

Each query has one gold note. Recall@k is the fraction of queries whose gold
note appears in the top k hits. The comparison uses k=5, which is also how many
notes the reranker keeps. ``before`` is fused retrieval. ``after`` also shows
the reranker the raw dense top 15, including notes under the 0.3 cosine floor.
Lexical queries share distinctive
words with the gold note. Paraphrase queries do not.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import tempfile
from dataclasses import dataclass
from pathlib import Path

from microcode.memory.reranker import MemoryReranker
from microcode.memory.store import MemoryManager
from microcode.memory.vector import DenseVectorStore, reset_default_dense_encoder

ROOT = Path(__file__).resolve().parent
RESULTS_DIR = ROOT / "results"
RECALL_K = 5

# (tag, content). Tags are opaque so they do not leak into the query tokens.
_NOTES: tuple[tuple[str, str], ...] = (
    ("q01", "Invoke pytest before opening a pull request."),
    ("q02", "Credentials belong in the local environment file and must never be committed."),
    ("q03", "The browser layout keeps the file tree on the left and the editor in the center."),
    ("q04", "Undo restores file bytes and leaves the conversation untouched."),
    ("q05", "LangGraph checkpoints live in graph.sqlite beside the session json."),
    ("q06", "Sentence embeddings download through the local proxy."),
    ("q07", "Writing a file still waits for an approval click."),
    ("q08", "The chat model is reached through the campus gateway and skips the proxy."),
    ("q09", "Ruff lints this package quicker than flake8."),
    ("q10", "Black wraps sources at a fixed column width."),
    ("q11", "Husky executes hooks before creating a snapshot."),
    ("q12", "Tox builds an isolated virtualenv per factor."),
    ("q13", "Mypy checks annotations without executing the program."),
    ("q14", "Vite serves the frontend bundle during development."),
    ("q15", "Alembic migrates the relational schema forward."),
    ("q16", "Redis caches session blobs with a short ttl."),
    ("q17", "Celery pushes background jobs onto a broker queue."),
    ("q18", "Sentry captures exceptions and groups them into issues."),
    ("q19", "OpenTelemetry exports spans to a collector endpoint."),
    ("q20", "Webpack bundles modules into a single artifact."),
    ("q21", "Nginx terminates tls and forwards traffic upstream."),
    ("q22", "Postgres stores rows with transactional durability."),
    ("q23", "Kubernetes schedules pods across cluster nodes."),
    ("q24", "Grafana draws dashboards from collected metrics."),
    ("q25", "Vault seals secrets behind an authentication policy."),
)

_DISTRACTORS: tuple[str, ...] = (
    "The bakery opens at sunrise on weekdays.",
    "Dolphins navigate coastal water with sound.",
    "Copper conducts electricity along the wire.",
    "Oak trees shed leaves during autumn.",
    "A violin string vibrates at concert pitch.",
    "Glaciers carve valleys over centuries.",
    "Honeybees dance to indicate flower direction.",
    "Marble statues weather under acid rain.",
    "The lighthouse beam rotates every night.",
    "Quinoa grows well in high altitude soil.",
    "Silk fabric feels cool against skin.",
    "Volcanoes release ash into the stratosphere.",
    "A compass needle points toward magnetic north.",
    "Penguins huddle together against antarctic wind.",
    "Clay pottery hardens within a kiln.",
    "The piano hammer strikes a tuned string.",
    "Coral reefs shelter small tropical fish.",
    "Sand dunes migrate when desert winds blow.",
    "A telescope gathers faint starlight.",
    "Bamboo stalks grow several inches daily.",
    "The kettle whistles when water boils.",
    "Owls hunt rodents after dusk.",
    "Linen wrinkles less after a cold wash.",
    "Cinnamon bark flavors baked apples.",
    "The river delta spreads silt outward.",
)


@dataclass(frozen=True)
class RecallCase:
    query: str
    gold_tag: str
    kind: str


CASES: tuple[RecallCase, ...] = (
    RecallCase("When should I invoke pytest", "q01", "lexical"),
    RecallCase("Where do credentials belong", "q02", "lexical"),
    RecallCase("browser layout file tree", "q03", "lexical"),
    RecallCase("undo restores bytes", "q04", "lexical"),
    RecallCase("graph.sqlite", "q05", "lexical"),
    RecallCase("sentence embeddings", "q06", "lexical"),
    RecallCase("approval click", "q07", "lexical"),
    RecallCase("campus gateway", "q08", "lexical"),
    RecallCase("how should the checker launch prior to review", "q01", "paraphrase"),
    RecallCase("stash passwords outside the repository", "q02", "paraphrase"),
    RecallCase("where panes sit inside the display interface", "q03", "paraphrase"),
    RecallCase("rewind merely returns the prior wording", "q04", "paraphrase"),
    RecallCase("where is the agent state database stored", "q05", "paraphrase"),
    RecallCase("minilm weights require the forwarder", "q06", "paraphrase"),
    RecallCase("saving needs a human yes", "q07", "paraphrase"),
    RecallCase("which egress reaches the university API", "q08", "paraphrase"),
    RecallCase("Ruff lints", "q09", "lexical"),
    RecallCase("column width", "q10", "lexical"),
    RecallCase("Husky executes", "q11", "lexical"),
    RecallCase("Tox builds", "q12", "lexical"),
    RecallCase("Mypy checks", "q13", "lexical"),
    RecallCase("Vite serves", "q14", "lexical"),
    RecallCase("Alembic migrates", "q15", "lexical"),
    RecallCase("Redis caches", "q16", "lexical"),
    RecallCase("Celery pushes", "q17", "lexical"),
    RecallCase("Sentry captures", "q18", "lexical"),
    RecallCase("OpenTelemetry exports", "q19", "lexical"),
    RecallCase("Webpack bundles", "q20", "lexical"),
    RecallCase("Nginx terminates", "q21", "lexical"),
    RecallCase("Postgres stores", "q22", "lexical"),
    RecallCase("Kubernetes schedules", "q23", "lexical"),
    RecallCase("Grafana draws", "q24", "lexical"),
    RecallCase("Vault seals", "q25", "lexical"),
    RecallCase("which speedy analyzer replaced the former python style tool", "q09", "paraphrase"),
    RecallCase("which formatter locks that measure", "q10", "paraphrase"),
    RecallCase("which watchdog fires prior to recording a revision", "q11", "paraphrase"),
    RecallCase("which harness spawns a sealed workspace covering the matrix cell", "q12", "paraphrase"),
    RecallCase("which static verifier inspects type hints offline", "q13", "paraphrase"),
    RecallCase("which preview server publishes the client archive locally", "q14", "paraphrase"),
    RecallCase("which utility advances the table definitions", "q15", "paraphrase"),
    RecallCase("which memory closet holds login payloads briefly", "q16", "paraphrase"),
    RecallCase("which worker defers tasks via a message bus", "q17", "paraphrase"),
    RecallCase("which monitor clusters crashes alongside tickets", "q18", "paraphrase"),
    RecallCase("which tracer ships timing ranges afar", "q19", "paraphrase"),
    RecallCase("which packer merges input files producing a lone deliverable", "q20", "paraphrase"),
    RecallCase("which edge ends encryption afterwards sending uplink skyward", "q21", "paraphrase"),
    RecallCase("which engine persists tuples safely", "q22", "paraphrase"),
    RecallCase("which orchestrator places containers upon machine fleets", "q23", "paraphrase"),
    RecallCase("which panel studio visualizes gathered numbers", "q24", "paraphrase"),
    RecallCase("which keystore guards confidential material using an access rule", "q25", "paraphrase"),
)


@dataclass(frozen=True)
class RecallMiss:
    query: str
    gold_tag: str
    kind: str

    def to_dict(self) -> dict:
        return {"query": self.query, "gold_tag": self.gold_tag, "kind": self.kind}


@dataclass(frozen=True)
class RecallReport:
    notes: int
    queries: int
    top_k: int
    dense: bool
    recall_at_1: float
    recall_at_k: float
    lexical_recall_at_k: float
    paraphrase_recall_at_k: float
    hits_at_1: int
    hits_at_k: int
    misses: tuple[RecallMiss, ...]

    def to_dict(self) -> dict:
        return {
            "notes": self.notes,
            "queries": self.queries,
            "top_k": self.top_k,
            "dense": self.dense,
            "recall_at_1": self.recall_at_1,
            "recall_at_k": self.recall_at_k,
            "lexical_recall_at_k": self.lexical_recall_at_k,
            "paraphrase_recall_at_k": self.paraphrase_recall_at_k,
            "hits_at_1": self.hits_at_1,
            "hits_at_k": self.hits_at_k,
            "misses": [miss.to_dict() for miss in self.misses],
        }

    def format(self) -> str:
        mode = "dense" if self.dense else "sparse"
        return (
            f"memory recall ({mode}, n={self.queries}, k={self.top_k}): "
            f"recall@1={self.hits_at_1}/{self.queries} = {self.recall_at_1:.0%}  "
            f"recall@{self.top_k}={self.hits_at_k}/{self.queries} = {self.recall_at_k:.0%}  "
            f"lexical@{self.top_k}={self.lexical_recall_at_k:.0%}  "
            f"paraphrase@{self.top_k}={self.paraphrase_recall_at_k:.0%}"
        )


def _rate(hits: int, total: int) -> float:
    if total == 0:
        return 0.0
    return hits / total


def score_recall(
    manager: MemoryManager,
    cases: tuple[RecallCase, ...] = CASES,
    *,
    gold_ids: dict[str, str],
    top_k: int = RECALL_K,
    rerank: bool = False,
) -> RecallReport:
    """Search each case. One gold id per query."""

    if top_k < 1:
        raise ValueError("top_k must be >= 1")
    hits_at_1 = 0
    hits_at_k = 0
    lexical_hits = 0
    lexical_total = 0
    paraphrase_hits = 0
    paraphrase_total = 0
    misses: list[RecallMiss] = []
    for case in cases:
        gold = gold_ids[case.gold_tag]
        ranked = [entry.id for entry, _score in manager.search(case.query, top_k=top_k, rerank=rerank)]
        at_1 = gold in ranked[:1]
        at_k = gold in ranked
        hits_at_1 += int(at_1)
        hits_at_k += int(at_k)
        if case.kind == "lexical":
            lexical_total += 1
            lexical_hits += int(at_k)
        elif case.kind == "paraphrase":
            paraphrase_total += 1
            paraphrase_hits += int(at_k)
        if not at_k:
            misses.append(RecallMiss(case.query, case.gold_tag, case.kind))
    notes = len(manager.all_entries())
    dense = bool(manager._dense.enabled)
    return RecallReport(
        notes=notes,
        queries=len(cases),
        top_k=top_k,
        dense=dense,
        recall_at_1=_rate(hits_at_1, len(cases)),
        recall_at_k=_rate(hits_at_k, len(cases)),
        lexical_recall_at_k=_rate(lexical_hits, lexical_total),
        paraphrase_recall_at_k=_rate(paraphrase_hits, paraphrase_total),
        hits_at_1=hits_at_1,
        hits_at_k=hits_at_k,
        misses=tuple(misses),
    )


def load_recall_store(
    workspace: Path,
    home: Path,
    *,
    dense: DenseVectorStore | None = None,
    reranker: MemoryReranker | None = None,
) -> tuple[MemoryManager, dict[str, str]]:
    manager = MemoryManager(workspace, home=home, dense=dense, reranker=reranker)
    gold_ids: dict[str, str] = {}
    for tag, content in _NOTES:
        entry = manager.add(content, category="general", tags=[tag])
        gold_ids[tag] = entry.id
    for content in _DISTRACTORS:
        manager.add(content, category="general", tags=["distractor"])
    return manager, gold_ids


@dataclass(frozen=True)
class RecallComparison:
    top_k: int
    before: RecallReport
    after: RecallReport
    rerank_calls: int
    rerank_fallbacks: int

    def to_dict(self) -> dict:
        return {
            "top_k": self.top_k,
            "rerank_calls": self.rerank_calls,
            "rerank_fallbacks": self.rerank_fallbacks,
            "delta_at_k": self.after.recall_at_k - self.before.recall_at_k,
            "before": self.before.to_dict(),
            "after": self.after.to_dict(),
        }

    def format(self) -> str:
        k = self.top_k
        return "\n".join(
            [
                (
                    f"recall@{k} before rerank: "
                    f"{self.before.hits_at_k}/{self.before.queries} = {self.before.recall_at_k:.0%}  "
                    f"lexical={self.before.lexical_recall_at_k:.0%}  "
                    f"paraphrase={self.before.paraphrase_recall_at_k:.0%}"
                ),
                (
                    f"recall@{k} after rerank: "
                    f"{self.after.hits_at_k}/{self.after.queries} = {self.after.recall_at_k:.0%}  "
                    f"lexical={self.after.lexical_recall_at_k:.0%}  "
                    f"paraphrase={self.after.paraphrase_recall_at_k:.0%}"
                ),
                f"rerank calls={self.rerank_calls} fallbacks={self.rerank_fallbacks}",
            ]
        )


def _make_dense(*, sparse: bool, encoder) -> DenseVectorStore | None:
    if sparse:
        return DenseVectorStore(load_default=False)
    if encoder is not None:
        return DenseVectorStore(encoder=encoder)
    return None


def run_comparison(
    *,
    reranker: MemoryReranker,
    top_k: int = RECALL_K,
    sparse: bool = False,
    encoder=None,
) -> RecallComparison:
    """Score the same notes twice. The second store is the one that reranks."""

    with tempfile.TemporaryDirectory(prefix="microcode-recall-") as temporary:
        root = Path(temporary)
        before_manager, before_ids = load_recall_store(
            root / "before",
            root / "home-before",
            dense=_make_dense(sparse=sparse, encoder=encoder),
        )
        before = score_recall(before_manager, gold_ids=before_ids, top_k=top_k, rerank=False)
        after_manager, after_ids = load_recall_store(
            root / "after",
            root / "home-after",
            dense=_make_dense(sparse=sparse, encoder=encoder),
            reranker=reranker,
        )
        after = score_recall(after_manager, gold_ids=after_ids, top_k=top_k, rerank=True)
    return RecallComparison(
        top_k=top_k,
        before=before,
        after=after,
        rerank_calls=reranker.call_count,
        rerank_fallbacks=reranker.fallback_count,
    )


def write_recall(report: RecallReport | RecallComparison, path: Path | None = None) -> Path:
    destination = Path(path) if path is not None else RESULTS_DIR / "recall.json"
    destination.parent.mkdir(parents=True, exist_ok=True)
    destination.write_text(json.dumps(report.to_dict(), ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return destination


def _live_reranker() -> MemoryReranker:
    from microcode.memory.reranker import complete_from_adapter
    from microcode.model.config import load_dotenv, load_model_config
    from microcode.model.factory import create_model_adapter
    from microcode.tools import create_default_tool_registry

    os.environ["MICROCODE_MEMORY_RERANK"] = "1"
    load_dotenv()
    config = load_model_config()
    if not config.is_configured:
        raise RuntimeError("no API key; fill .env before scoring the reranker")
    model = create_model_adapter(config, create_default_tool_registry(), stream=False)
    return MemoryReranker(complete=lambda prompt: complete_from_adapter(model, prompt))


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Compare memory recall@5 before and after reranking.")
    parser.add_argument("--sparse", action="store_true", help="Disable the MiniLM encoder.")
    parser.add_argument("--top-k", dest="top_k", type=int, default=RECALL_K)
    parser.add_argument("--output", default="")
    args = parser.parse_args(argv)
    if not args.sparse:
        os.environ["MICROCODE_DENSE_MEMORY"] = "1"
        reset_default_dense_encoder()
    try:
        report = run_comparison(reranker=_live_reranker(), top_k=args.top_k, sparse=args.sparse)
    except (RuntimeError, ValueError, OSError) as error:
        print(error, file=sys.stderr)
        return 1
    destination = write_recall(report, Path(args.output) if args.output else None)
    print(report.format())
    print("misses before:")
    for miss in report.before.misses:
        print(f"  {miss.kind} {miss.gold_tag}: {miss.query}")
    print("misses after:")
    for miss in report.after.misses:
        print(f"  {miss.kind} {miss.gold_tag}: {miss.query}")
    print(f"wrote {destination}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
