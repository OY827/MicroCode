from discount import discounted_total


def test_ten_percent_off() -> None:
    assert discounted_total([100, 50], 10) == 135


def test_full_price_when_percent_is_zero() -> None:
    assert discounted_total([20, 5], 0) == 25


def test_free_when_percent_is_one_hundred() -> None:
    assert discounted_total([8, 2], 100) == 0


def test_empty_prices() -> None:
    assert discounted_total([], 15) == 0
