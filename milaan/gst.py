"""GST number helpers. A GSTIN is: 2-digit state, 10-character PAN, entity, 'Z', check character."""
CHARS = "0123456789ABCDEFGHIJKLMNOPQRSTUVWXYZ"


def check_character(first14: str) -> str:
    """The last character is worked out from the first 14, so a typing mistake usually breaks it."""
    total = 0
    for place, char in enumerate(reversed(first14)):
        value = CHARS.index(char) * (2 if place % 2 == 0 else 1)
        total += value // 36 + value % 36
    return CHARS[(36 - total % 36) % 36]


def is_valid(gstin: str | None) -> bool:
    if not gstin or len(gstin) != 15 or any(c not in CHARS for c in gstin):
        return False
    return check_character(gstin[:14]) == gstin[14]


def state(gstin: str) -> str:
    return gstin[:2]
