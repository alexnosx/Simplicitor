"""Facts an edit changed without being asked, and old names it left behind. Warnings only."""
from decimal import Decimal
import re

from editing.models import ChangeWarning, Proposal

_EMAIL = re.compile(r"[\w.+-]+@[\w-]+(?:\.[\w-]+)+")
_NUMBER = re.compile(r"(?<![\w@.])[+-]?[A-Z]*\d[\w.,/%-]*")
_PLAIN_NUMBER = re.compile(r"[+-]?(?:0|[1-9]\d*|[1-9]\d{0,2}(?:,\d{3})+)(?:\.\d+)?")
_NAME = re.compile(r"[^\W\d_][\w'’&-]*(?:\s+[^\W\d_][\w'’&-]*)+")
_LIST_LABEL = re.compile(r"^\s*(?:\d+(?:\.\d+)*[.)]|\d+(?:\.\d+)+|[A-Za-z][.)])\s+")
_STARTERS = frozenset("a an all and any at both by each either every for from if in no on or our "
                      "such that the their these this those to we when your".split())


def _facts(text: str) -> dict[str, set[str]]:
    text = _LIST_LABEL.sub("", text)
    emails = set(_EMAIL.findall(text))
    rest = _EMAIL.sub(" ", text)
    numbers = {found.rstrip(".,/-") for found in _NUMBER.findall(rest)}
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


def _asked(fact: str, kind: str, instruction: str) -> bool:
    if kind == "name":
        return fact.casefold() in instruction.casefold()
    requested = _facts(instruction)[kind]
    if fact.casefold() in {item.casefold() for item in requested}:
        return True
    if kind != "number" or not _PLAIN_NUMBER.fullmatch(fact):
        return False
    number = Decimal(fact.replace(",", ""))
    return any(_PLAIN_NUMBER.fullmatch(item) and Decimal(item.replace(",", "")) == number
               for item in requested)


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
            added = sorted(facts[kind] - known[kind])
            gone = sorted(old[kind] - kept[kind])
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
