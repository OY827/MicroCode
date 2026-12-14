from labels import normalize_label


def test_collapses_internal_space() -> None:
    assert normalize_label("  A   B  ") == "a b"


def test_already_clean() -> None:
    assert normalize_label("ok") == "ok"


def test_blank_becomes_empty() -> None:
    assert normalize_label("   ") == ""
