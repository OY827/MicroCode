def discounted_total(prices: list[float], percent: float) -> float:
    return sum(prices) * (1 - percent / 100)
