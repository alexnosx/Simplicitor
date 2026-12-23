"""One rule for telling 7.850,00 from 7,850.00, shared by extraction and edit warnings."""
import re
from typing import Iterable

_CONTINENTAL = re.compile(
    r"(?<![\d.,])\d{1,3}(?:\.\d{3})+,\d{1,2}(?!\d)"
    r"|(?<![\d.,])(?:\d{1,3}(?:\.\d{3})+|\d+,\d{2})(?=\s*(?:de\s+)?(?:lei|RON)\b)")
_ENGLISH = re.compile(r"(?<![\d.,])\d{1,3}(?:,\d{3})+(?:\.\d{1,2})?(?![\d,])")


def separators_in(texts: Iterable[str]) -> tuple[str, str]:
    """Thousands and decimal separators: 7.850,00 only when no text uses 7,850.00."""
    texts = tuple(texts)
    continental = any(_CONTINENTAL.search(text) for text in texts)
    english = any(_ENGLISH.search(text) for text in texts)
    return (".", ",") if continental and not english else (",", ".")


def has_english_numbers(texts: Iterable[str]) -> bool:
    """Whether any text writes thousands as 7,850."""
    return any(_ENGLISH.search(text) for text in texts)
