from pathlib import Path

import pytest

from evaluation.latency import percentile_ms, run_latency, summarize_latency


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
