"""Facts an edit changed without being asked, and old names it left behind. Warnings only."""
from decimal import Decimal
import re

from editing.models import ChangeWarning, Proposal
from extraction.number_style import separators_in

_EMAIL = re.compile(r"[\w.+-]+@[\w-]+(?:\.[\w-]+)+")
_NUMBER = re.compile(r"(?<![\w@.])[+-]?[A-Z]*\d[\w.,/%-]*")
_ENGLISH_NUMBER = re.compile(r"[+-]?(?:0|[1-9]\d*|[1-9]\d{0,2}(?:,\d{3})+)(?:\.\d+)?")
_CONTINENTAL_NUMBER = re.compile(r"[+-]?(?:0|[1-9]\d*|[1-9]\d{0,2}(?:\.\d{3})+)(?:,\d+)?")
# "30-day" and "1st" hold the same numbers as "30 days" and "1"; "45-thousand" does not.
_NUMBER_ENDING = re.compile(r"(?<=\d)(?:-(?:hour|day|week|month|year)s?|st|nd|rd|th)$", re.IGNORECASE)
_RANGE = re.compile(r"(\d+)-(\d+)")
_NAME = re.compile(r"[^\W\d_][\w'’&-]*(?:\s+[^\W\d_][\w'’&-]*)+")
# "2.5 million" starts with an amount, so a two-part label needs its closing mark.
# 2.500.000 is an amount, not a heading number.
_LIST_LABEL = re.compile(r"^\s*(?!\d{1,3}(?:\.\d{3})+(?!\d))(?:\d+(?:\.\d+)*[.)]|\d+(?:\.\d+){2,}|[A-Za-z][.)])\s+")
_STARTERS = frozenset("a an all and any at both by each either every for from if in no on or our "
                      "such that the their these this those to we when your".split())


def _facts(text: str) -> dict[str, set[str]]:
    text = _LIST_LABEL.sub("", text)
    emails = set(_EMAIL.findall(text))
    rest = _EMAIL.sub(" ", text)
    numbers = set()
    for found in _NUMBER.findall(re.sub(r"(?<=\d)\s+%", "%", rest)):
        number = _NUMBER_ENDING.sub("", found.rstrip(".,/-"))
        span = _RANGE.fullmatch(number)
        numbers |= set(span.groups()) if span else {number}
    return {"email": emails, "number": numbers, "name": _names(rest)}


def _names(text: str) -> set[str]:
    """Runs of two or more capitalized words, without a leading article or similar word."""
    names = set()
    for run in _NAME.findall(text):
        current: list[str] = []
        for word in [*run.split(), ""]:
            if word[:1].isupper() and not (not current and word.casefold() in _STARTERS):
                current.append(word)
                continue
            if len(current) > 1:
                names.add(" ".join(current))
            current = []
    return names


def _amount(number: str, decimal: str) -> Decimal | None:
    """The amount in one number style; None when the text is not a plain number in it."""
    if decimal == "," and _CONTINENTAL_NUMBER.fullmatch(number):
        return Decimal(number.replace(".", "").replace(",", "."))
    if decimal == "." and _ENGLISH_NUMBER.fullmatch(number):
        return Decimal(number.replace(",", ""))
    return None


def _among(fact: str, kind: str, facts: set[str], decimal: str) -> bool:
    """Whether the same email, name or amount is already in facts."""
    if fact.casefold() in {item.casefold() for item in facts}:
        return True
    amount = _amount(fact, decimal) if kind == "number" else None
    return amount is not None and any(_amount(item, decimal) == amount for item in facts)


def _asked(fact: str, kind: str, instruction: str, decimal: str) -> bool:
    if kind == "name":
        return fact.casefold() in instruction.casefold()
    return _among(fact, kind, _facts(instruction)[kind], decimal)


def check_change(originals: list[str], proposal: Proposal, instruction: str) -> tuple[ChangeWarning, ...]:
    """Warn about new emails or numbers nobody asked for, and replaced names still present.

    This compares text only. It cannot judge meaning and it never blocks a change.
    """
    outputs = [p.text for p in proposal.paragraphs]
    # One number style for the whole comparison, so 2.65 and 2,650 are never the same amount.
    _thousands, decimal = separators_in((*originals, *outputs, instruction))
    before = [_facts(text) for text in originals]
    after = [_facts(text) for text in outputs]
    known = {kind: set().union(*(f[kind] for f in before)) for kind in ("email", "number", "name")}
    kept = {kind: set().union(*(f[kind] for f in after)) for kind in ("email", "number", "name")}
    warnings, replaced_names = [], set()
    for paragraph, facts in zip(proposal.paragraphs, after):
        old = before[paragraph.source]
        for kind in ("email", "number"):
            added = sorted(f for f in facts[kind] if not _among(f, kind, known[kind], decimal))
            gone = sorted(f for f in old[kind] if not _among(f, kind, kept[kind], decimal))
            for fact in added:
                if not _asked(fact, kind, instruction, decimal):
                    warnings.append(ChangeWarning("unasked", fact,
                                                  gone[0] if len(gone) == len(added) == 1 else ""))
        for kind in ("name", "email"):
            if any(_asked(fact, kind, instruction, decimal) for fact in facts[kind] - old[kind]):
                replaced_names |= {fact for fact in old[kind] - facts[kind]
                                   if fact not in "\n".join(outputs[j] for j, p in
                                                            enumerate(proposal.paragraphs)
                                                            if p.source == paragraph.source)}
    for name in sorted(replaced_names):
        for number, text in enumerate(outputs, 1):
            if name in text:
                warnings.append(ChangeWarning("left_behind", name, paragraph=number,
                                              last=number == len(outputs)))
    return tuple(dict.fromkeys(warnings))
