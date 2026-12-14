from counts import merge_counts


def test_adds_shared_keys() -> None:
    assert merge_counts({"a": 1, "b": 2}, {"b": 3, "c": 4}) == {"a": 1, "b": 5, "c": 4}


def test_does_not_mutate_inputs() -> None:
    left = {"a": 1}
    right = {"a": 2}
    merge_counts(left, right)
    assert left == {"a": 1}
    assert right == {"a": 2}


def test_empty_right() -> None:
    assert merge_counts({"a": 3}, {}) == {"a": 3}
