import pytest

from seq import last_n


def test_returns_the_tail() -> None:
    assert last_n([1, 2, 3, 4], 2) == [3, 4]


def test_zero_is_empty() -> None:
    assert last_n([1, 2], 0) == []


def test_oversized_n_returns_all() -> None:
    assert last_n(["a"], 5) == ["a"]


def test_negative_n_raises() -> None:
    with pytest.raises(ValueError):
        last_n([1], -1)
