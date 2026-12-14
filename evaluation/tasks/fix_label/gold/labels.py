import re


def normalize_label(text: str) -> str:
    return re.sub(r"\s+", " ", text.strip()).lower()
