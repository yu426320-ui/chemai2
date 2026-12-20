import re
from decimal import Decimal, ROUND_HALF_UP


def blank_text(value):
    return "".join(chr(ord(c) - 0xFEE0) if "！" <= c <= "～" else c
                   for c in value if c not in " 　")


def correct(kind, key, answer):
    if not answer.strip():
        return False
    if kind == "single":
        return answer.strip() == key.strip()
    if kind == "multiple":
        letters = re.sub(r"[\s,，]", "", answer)
        return letters.isascii() and set(letters.upper()) == set(key)
    if kind == "blank":
        return blank_text(answer) == blank_text(key)
    raise ValueError("未知题型")


def score(count, total):
    percent = Decimal(count * 100) / total
    return float(percent.quantize(Decimal("0.1"), rounding=ROUND_HALF_UP))
