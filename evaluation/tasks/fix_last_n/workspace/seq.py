def last_n(items: list, n: int) -> list:
    if n < 0:
        raise ValueError("n must be >= 0")
    return list(items[:n])
