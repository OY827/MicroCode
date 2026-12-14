import json
import re
from pathlib import Path

import pytest

from evaluation.latency import percentile_ms, run_latency, summarize_latency
from evaluation.recall import CASES, _DISTRACTORS, _NOTES, load_recall_store, run_comparison, score_recall
from microcode.memory.reranker import MemoryReranker
from microcode.memory.vector import DenseVectorStore, tokenize


def test_nearest_rank_p99_covers_the_high_end() -> None:
    samples = [10, 20, 30, 40, 100]
    assert percentile_ms(samples, 50) == 30
    assert percentile_ms(samples, 95) == 100
    assert percentile_ms(samples, 99) == 100
    report = summarize_latency(samples, warmup_ms=7, errors=1, mock=True)
    assert report.p50_ms == 30
    assert report.p99_ms == 100
    assert report.warmup_ms == 7
    assert report.errors == 1
    assert report.to_dict()["durations_ms"] == samples


def test_percentile_rejects_empty_samples() -> None:
    with pytest.raises(ValueError):
        percentile_ms([], 99)


def test_mock_turn_latency_records_each_sample(tmp_path: Path) -> None:
    report = run_latency(samples=3, warmup=1, mock=True)
    assert report.mock is True
    assert report.samples == 3
    assert report.errors == 0
    assert report.p50_ms <= report.p99_ms
    assert report.min_ms <= report.p50_ms <= report.max_ms
    assert all(sample >= 0 for sample in report.durations_ms)


def _bucket_encoder(text: str) -> list[float]:
    lowered = text.lower()
    groups = (
        ("pytest", "checker", "launched"),
        ("credentials", "passwords"),
        ("browser", "panes"),
        ("undo", "rewind", "wording"),
        ("sqlite", "database"),
        ("embeddings", "minilm", "require"),
        ("approval", "human yes"),
        ("campus", "egress", "university"),
        ("ruff", "speedy"),
        ("black", "formatter"),
        ("husky", "watchdog"),
        ("tox", "harness"),
        ("mypy", "verifier"),
        ("vite", "preview"),
        ("alembic", "advances"),
        ("redis", "payloads", "closet"),
        ("celery", "worker"),
        ("sentry", "alongside"),
        ("opentelemetry", "afar"),
        ("webpack", "lone"),
        ("nginx", "skyward"),
        ("postgres", "tuples"),
        ("kubernetes", "fleets"),
        ("grafana", "visualizes"),
        ("vault", "keystore"),
    )
    vector = [0.0] * len(groups)
    for index, words in enumerate(groups):
        if any(word in lowered for word in words):
            vector[index] = 1.0
    if any(vector):
        return vector
    return vector + [1.0]


def test_fifty_paraphrases_do_not_share_surface_tokens() -> None:
    assert len(_NOTES) == 25
    assert len(_DISTRACTORS) == 25
    assert len(CASES) == 50
    contents = [content.lower() for _tag, content in _NOTES] + [item.lower() for item in _DISTRACTORS]
    leaks: list[str] = []
    for case in CASES:
        if case.kind != "paraphrase":
            continue
        for token in tokenize(case.query, drop_stopwords=True):
            for content in contents:
                if token in content:
                    leaks.append(f"{case.gold_tag}:{token}")
                    break
    assert leaks == []


def test_sparse_recall_hits_lexical_queries_and_misses_paraphrases(tmp_path: Path) -> None:
    manager, gold_ids = load_recall_store(
        tmp_path / "workspace",
        tmp_path / "home",
        dense=DenseVectorStore(load_default=False),
    )
    report = score_recall(manager, gold_ids=gold_ids, top_k=8)
    assert report.dense is False
    assert report.queries == 50
    assert report.lexical_recall_at_k == 1.0
    assert report.paraphrase_recall_at_k == 0.0
    assert {miss.kind for miss in report.misses} == {"paraphrase"}
    assert report.hits_at_k == 25


def test_dense_encoder_lifts_paraphrase_recall(tmp_path: Path) -> None:
    manager, gold_ids = load_recall_store(
        tmp_path / "workspace",
        tmp_path / "home",
        dense=DenseVectorStore(encoder=_bucket_encoder),
    )
    report = score_recall(manager, gold_ids=gold_ids, top_k=8)
    assert report.dense is True
    assert report.notes == 50
    assert report.queries == len(CASES) == 50
    assert report.lexical_recall_at_k == 1.0
    assert report.paraphrase_recall_at_k == 1.0
    assert report.recall_at_k == 1.0
    assert report.recall_at_1 >= 0.75
    payload = json.loads(json.dumps(report.to_dict()))
    assert payload["hits_at_k"] == report.queries
    assert payload["misses"] == []


def _keep_distractors(prompt: str) -> str:
    selected: list[str] = []
    for line in prompt.splitlines():
        if "tags=distractor" not in line:
            continue
        match = re.search(r"\[([^\]]+)\]", line)
        if match:
            selected.append(match.group(1))
        if len(selected) == 5:
            break
    return json.dumps({"selected": selected, "rejected": [], "conflicts": [], "summary": "noise"})


def test_rerank_changes_recall_at_5(tmp_path: Path) -> None:
    reranker = MemoryReranker(complete=_keep_distractors)
    report = run_comparison(reranker=reranker, top_k=5, sparse=True)
    assert report.top_k == 5
    assert report.before.lexical_recall_at_k == 1.0
    assert report.after.lexical_recall_at_k < report.before.lexical_recall_at_k
    assert report.after.recall_at_k < report.before.recall_at_k
    assert report.rerank_calls > 0
    assert report.rerank_fallbacks == 0
    assert report.to_dict()["delta_at_k"] < 0
