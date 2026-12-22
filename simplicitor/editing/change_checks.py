"""Facts an edit changed without being asked, and old names it left behind. Warnings only."""
from decimal import Decimal
import re

from editing.models import ChangeWarning, Proposal

_EMAIL = re.compile(r"[\w.+-]+@[\w-]+(?:\.[\w-]+)+")
_NUMBER = re.compile(r"(?<![\w@.])[+-]?[A-Z]*\d[\w.,/%-]*")
_ENGLISH_NUMBER = re.compile(r"[+-]?(?:0|[1-9]\d*|[1-9]\d{0,2}(?:,\d{3})+)(?:\.\d+)?")
_CONTINENTAL_NUMBER = re.compile(r"[+-]?(?:0|[1-9]\d*|[1-9]\d{0,2}(?:\.\d{3})+)(?:,\d+)?")
# "30-day" and "1st" hold the same numbers as "30 days" and "1".
_NUMBER_ENDING = re.compile(r"(?<=\d)(?:-[^\W\d_][\w-]*|st|nd|rd|th)$", re.IGNORECASE)
_RANGE = re.compile(r"(\d+)-(\d+)")
_NAME = re.compile(r"[^\W\d_][\w'’&-]*(?:\s+[^\W\d_][\w'’&-]*)+")
_LIST_LABEL = re.compile(r"^\s*(?:\d+(?:\.\d+)*[.)]|\d+(?:\.\d+)+|[A-Za-z][.)])\s+")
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


def _amounts(number: str) -> set[Decimal]:
    """Every amount the text can mean: 2.650 is 2650 in Romanian style and 2.65 in English."""
    amounts = set()
    if _ENGLISH_NUMBER.fullmatch(number):
        amounts.add(Decimal(number.replace(",", "")))
    if _CONTINENTAL_NUMBER.fullmatch(number):
        amounts.add(Decimal(number.replace(".", "").replace(",", ".")))
    return amounts


def _among(fact: str, kind: str, facts: set[str]) -> bool:
    """Whether the same email, name or amount is already in facts, however it is written."""
    if fact.casefold() in {item.casefold() for item in facts}:
        return True
    return kind == "number" and any(_amounts(fact) & _amounts(item) for item in facts)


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


def _asked(fact: str, kind: str, instruction: str) -> bool:
    if kind == "name":
        return fact.casefold() in instruction.casefold()
    return _among(fact, kind, _facts(instruction)[kind])


def check_change(originals: list[str], proposal: Proposal, instruction: str) -> tuple[ChangeWarning, ...]:
    """Warn about new emails or numbers nobody asked for, and replaced names still present.

    This compares text only. It cannot judge meaning and it never blocks a change.
    """
    outputs = [p.text for p in proposal.paragraphs]
    before = [_facts(text) for text in originals]
    after = [_facts(text) for text in outputs]
    known = {kind: set().union(*(f[kind] for f in before)) for kind in ("email", "number", "name")}
    kept = {kind: set().union(*(f[kind] for f in after)) for kind in ("email", "number", "name")}
    warnings, replaced_names = [], set()
    for paragraph, facts in zip(proposal.paragraphs, after):
        old = before[paragraph.source]
        for kind in ("email", "number"):
            added = sorted(f for f in facts[kind] if not _among(f, kind, known[kind]))
            gone = sorted(f for f in old[kind] if not _among(f, kind, kept[kind]))
            for fact in added:
                if not _asked(fact, kind, instruction):
                    warnings.append(ChangeWarning("unasked", fact,
                                                  gone[0] if len(gone) == len(added) == 1 else ""))
        for kind in ("name", "email"):
            if any(_asked(fact, kind, instruction) for fact in facts[kind] - old[kind]):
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
