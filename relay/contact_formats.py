"""Explicit spoken contact formatting; never guess domains, names or country codes."""
import re

EMAIL = re.compile(r"[A-Z0-9._%+-]+@(?:[A-Z0-9](?:[A-Z0-9-]{0,61}[A-Z0-9])?\.)+[A-Z]{2,63}\Z", re.I)
DIGITS = dict(zip("zero one two three four five six seven eight nine".split(), "0123456789"))
DIGITS["oh"] = "0"


def email_address(text):
    candidate = text.strip().rstrip(".,;!?")
    candidate = re.sub(r"^no,\s*", "", candidate, flags=re.I)
    candidate = re.sub(r"^(?:no[, ]+)?(?:(?:my\s+)?e-?mail(?:\s+address)?\s*(?:is|:)?\s*|it(?:'s| is)\s+)", "", candidate, flags=re.I)
    if EMAIL.fullmatch(candidate):
        return candidate
    # A sentence-ending period is not a spoken domain separator. Leave the
    # ordinary address extractor's exact match intact instead of joining prose.
    if re.search(r"(?<!\s)\.\s+\S", candidate):
        return None
    for pattern, symbol in [(r"\bat(?:\s+the\s+rate)?\b", "@"), (r"\bdot\b", "."),
                            (r"\bunderscore\b", "_"), (r"\b(?:dash|hyphen)\b", "-"), (r"\bplus\b", "+")]:
        candidate = re.sub(pattern, symbol, candidate, flags=re.I)
    # Remove spacing around explicit address symbols, never merge whole words
    # such as "com please call me" into an invented domain suffix.
    if re.search(r"[A-Za-z0-9]\s+[A-Za-z0-9]", candidate):
        return None
    candidate = re.sub(r"\s+", "", candidate)
    return candidate if EMAIL.fullmatch(candidate) else None


def phone_number(text):
    candidate = text.strip().rstrip(".,;!?")
    candidate = re.sub(r"^no,\s*", "", candidate, flags=re.I)
    candidate = re.sub(r"^(?:no[, ]+)?(?:(?:my\s+)?(?:phone(?:\s+number)?|mobile(?:\s+number)?|number)\s*(?:is|:)?\s*|it(?:'s| is)\s+)", "", candidate, flags=re.I)
    candidate = re.sub(r"\bplus\b", "+", candidate, flags=re.I)
    candidate = re.sub(r"[(),.-]", " ", candidate)
    tokens = re.findall(r"\+|\w+|[^\w\s]", candidate, re.UNICODE)
    parts = []
    for token in tokens:
        if token == "+" or token.isascii() and token.isdigit():
            parts.append(token)
        elif token.lower() in DIGITS:
            parts.append(DIGITS[token.lower()])
        else:
            return None
    normalized = "".join(parts)
    if re.fullmatch(r"[6-9]\d{9}", normalized) or re.fullmatch(r"\+[1-9]\d{7,14}", normalized):
        return normalized
    return None
