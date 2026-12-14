def last_n(items: list, n: int) -> list:
    if n < 0:
        raise ValueError("n must be >= 0")
    if n == 0:
        return []
    return list(items[-n:])
