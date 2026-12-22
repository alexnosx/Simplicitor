"""One literal evidence rule for every type, followed by deterministic conversion."""
from dataclasses import replace
from datetime import date
from decimal import Decimal, InvalidOperation
import re
import json
from typing import Mapping

from extraction.models import ColumnSpec, FieldProposal, FieldResult, SourceDocument, SourceUnit

_MONTH_NAMES = (
    "january", "february", "march", "april", "may", "june",
    "july", "august", "september", "october", "november", "december",
)
_MONTHS = {name: i for i, name in enumerate(_MONTH_NAMES, 1)}
_MONTHS.update({name[:3]: i for i, name in enumerate(_MONTH_NAMES, 1)})
_MONTHS["sept"] = 9
_MONTHS.update({name: i for i, name in enumerate((
    "ianuarie", "februarie", "martie", "aprilie", "mai", "iunie",
    "iulie", "august", "septembrie", "octombrie", "noiembrie", "decembrie"), 1)})
_MONTHS.update({"ian": 1, "iun": 6, "iul": 7, "noi": 11})
_MONTH = "|".join(sorted(_MONTHS, key=len, reverse=True))
_DATE_IN_TEXT = re.compile(
    r"(?<!\w)(?:[0-9]{4}-[0-9]{1,2}-[0-9]{1,2}|[0-9]{1,2}([/.-])[0-9]{1,2}\1[0-9]{4}"
    rf"|(?:the )?[0-9]{{1,2}}(?:st|nd|rd|th)?(?: day of)?[ -]+(?:{_MONTH})[ -]+[0-9]{{4}}"
    rf"|(?:{_MONTH}) +[0-9]{{1,2}}(?:st|nd|rd|th)?,? +[0-9]{{4}})(?!\w)", re.IGNORECASE)
# Accept a number with a unit only when every word is known, so "5 mld" or "5 per cent" is
# never read as 5. Lists of words to refuse always have gaps.
_TIME_UNITS = {
    "hour": {"hour", "hours", "h", "hr", "hrs", "oră", "ora", "ore"},
    "day": {"day", "days", "zi", "zile"},
    "week": {"week", "weeks", "săptămână", "săptămâni", "saptamana", "saptamani"},
    "month": {"month", "months", "lună", "luna", "luni"},
    "year": {"year", "years", "an", "ani"},
}
# Words that let a column name its time unit. "an" is left out: it is also an English article.
_TIME_IN_COLUMN = {
    "hour": _TIME_UNITS["hour"] | {"hourly", "orar", "orară"},
    "day": _TIME_UNITS["day"] | {"daily", "zilnic", "zilnică"},
    "week": _TIME_UNITS["week"] | {"weekly", "săptămânal", "săptămânală"},
    "month": _TIME_UNITS["month"] | {"monthly", "lunar", "lunară"},
    "year": (_TIME_UNITS["year"] - {"an"}) | {"yearly", "annual", "anual", "anuală"},
}
_MONEY = frozenset("leu lei ron euro euros eur dollar dollars usd dolar dolari pound pounds gbp".split())
_NEUTRAL = frozenset(
    "de a per pe each fiecare working business calendar consecutive written notice leave "
    "lucrătoare lucratoare calendaristice preaviz concediu "
    "brut brută net netă gross".split())
# Words and signs that change the amount when they stand beside a number.
_SCALES = {
    "percent": {"%", "percent", "percentage", "pct", "cent", "procent", "procente", "procentual"},
    "per mille": {"‰", "promile", "permille"},
    "basis point": {"bp", "bps", "basis"},
    "subunit": {"cents", "pence", "ban", "bani"},
    "ten": {"tens", "zeci"},
    "dozen": {"dozen", "dozens", "duzină", "duzini"},
    "hundred": {"hundred", "hundreds", "sută", "sute"},
    "thousand": {"k", "tsd", "thousand", "thousands", "mie", "mii"},
    "million": {"m", "mm", "mn", "mln", "mio", "mil", "million", "millions", "milion", "milioane"},
    "billion": {"bn", "bln", "mld", "mrd", "billion", "billions", "miliard", "miliarde"},
    "trillion": {"tn", "trn", "trillion", "trillions", "trilion", "trilioane"},
    "lakh": {"lakh", "lakhs"}, "crore": {"crore", "crores"},
    "fraction": {"tenths", "hundredth", "hundredths", "thousandth", "thousandths"},
}
_METRES_OR_MILLIONS = {"m", "mm"}  # Millions only beside a currency.
# A qualifier in the value must not contradict the one the column names.
_OPPOSITES = (({"gross", "brut", "brută"}, {"net", "netă"}),
              ({"working", "business", "lucrătoare", "lucratoare"}, {"calendar", "calendaristice"}))
_CURRENCY = "|".join(
    "AED ALL AUD BAM BGN BRL CAD CHF CNY CZK DKK EGP EUR GBP HKD HUF ILS INR ISK JPY KRW MDL MKD "
    "MXN NOK NZD PLN RON RSD SAR SEK SGD THB TRY UAH USD ZAR".split())
_MONEY_BEFORE = re.compile(rf"(?:[£$€¥]|\b(?:{_CURRENCY}|lei|euro))\s?$")
_MINUS_BEFORE = re.compile(rf"[-−–](?:[£$€¥]|(?:{_CURRENCY})\s?)?$")
_MINUS_AFTER = re.compile(r"[-−–](?!\w)")
_WORD_BESIDE = re.compile(r"[\s()/'’-]*([^\W\d_]+|[%‰])")
_UNIT = re.compile(r"[^\W\d_]+(?:[\s/.,()'’-]+[^\W\d_]+)*[.)'’]*")
_MIN_QUOTE_TO_RELOCATE = 6
_WRONG_PLACE = ("unknown_anchor", "quote_not_in_source")


class _LeadingZeroError(ValueError):
    """The proposed number may be an identifier whose zeros must be preserved."""


class _AmbiguousNumberError(ValueError):
    """One separator before exactly three digits: 7.850 may be thousands or decimals."""


def validate_field(
    proposal: FieldProposal, column: ColumnSpec, units: Mapping[str, SourceUnit]
) -> FieldResult:
    """Check a proposal, then repair only what its own quote proves.

    A real quote with a wrong anchor moves to the one place that contains it. A date the
    model rewrote is replaced by the quote's only date when both mean the same day; the
    model's wording is kept in correction. Everything else stays flagged.
    """
    result = _check_in_its_place(proposal, column, units)
    if (result.flagged and column.kind == "date" and isinstance(proposal.value, str)
            and result.issues[0] in ("value_not_verbatim", *_WRONG_PLACE)):
        literal = _same_date_in_quote(proposal, column)
        if literal is not None:
            fixed = _check_in_its_place(replace(proposal, value=literal), column, units)
            if not fixed.flagged:
                return replace(fixed, correction=proposal.value)
    return result


def _check_in_its_place(
    proposal: FieldProposal, column: ColumnSpec, units: Mapping[str, SourceUnit]
) -> FieldResult:
    """Check a proposal, moving a real quote to the one place that contains it."""
    result = _check_field(proposal, column, units)
    if (result.flagged and isinstance(proposal.value, str)
            and result.issues[0] in _WRONG_PLACE):
        moved = _relocate(proposal, units)
        if moved is not None:
            return _check_field(moved, column, units)
    return result


def _relocate(proposal: FieldProposal, units: Mapping[str, SourceUnit]) -> FieldProposal | None:
    """The one unit, or one cell of one table row, that holds this exact quote."""
    quote = " ".join(proposal.quote.split())
    if len(quote) < _MIN_QUOTE_TO_RELOCATE:
        return None
    direct = [u for u in units.values() if quote in " ".join(u.text.split())]
    # Small models often quote a table label together with its value from the next cell.
    rows: dict[str, list[SourceUnit]] = {}
    for unit in units.values():
        if unit.kind == "cell":
            rows.setdefault(unit.structural_group, []).append(unit)
    matching = [cells for cells in rows.values()
                if not any(unit in cells for unit in direct)
                and quote in " ".join(" ".join(c.text.split()) for c in cells)]
    if len(direct) + len(matching) != 1:
        return None  # Absent, or in more than one place: the evidence would be a guess.
    if direct:
        return replace(proposal, anchor=direct[0].anchor)
    if proposal.value not in proposal.quote:
        return None
    cells = matching[0]
    texts = [" ".join(cell.text.split()) for cell in cells]
    row_text = " ".join(texts)
    value = " ".join(proposal.value.split())
    value_spans = []
    for quote_match in re.finditer(re.escape(quote), row_text):
        for value_match in re.finditer(re.escape(value), quote):
            start, end = value_match.span()
            row_start, row_end = quote_match.start() + start, quote_match.start() + end
            if (_at_token_boundaries(quote, start, end)
                    and _at_token_boundaries(row_text, row_start, row_end)):
                value_spans.append((row_start, row_end))
    holders = []
    offset = 0
    for cell, text in zip(cells, texts):
        end = offset + len(text)
        if any(offset <= start < stop <= end for start, stop in value_spans):
            holders.append(cell)
        offset = end + 1
    return (replace(proposal, quote=holders[0].text, anchor=holders[0].anchor)
            if len(holders) == 1 else None)


def _same_date_in_quote(proposal: FieldProposal, column: ColumnSpec) -> str | None:
    """The quote's only date, when the model's rewritten value can mean the same day."""
    quote = " ".join(proposal.quote.split())
    found = list(_DATE_IN_TEXT.finditer(quote))
    # A joined date is part of a range, such as 1-15 March 2026 or 1 March 2026-28 February.
    if (len(found) != 1 or quote[:found[0].start()].endswith(("/", ".", "-", "–", "—"))
            or re.match(r"\s*[/–—-]\s*\d", quote[found[0].end():])):
        return None
    literal = found[0].group(0)
    try:
        actual = _date(literal, column.date_order)
    except ValueError:
        return None
    for order in ("DMY", "MDY"):
        try:
            if _date(proposal.value, order) == actual:
                return literal
        except ValueError:
            continue
    return None


def _check_field(
    proposal: FieldProposal, column: ColumnSpec, units: Mapping[str, SourceUnit]
) -> FieldResult:
    """Check anchor, normalized quote, literal value span, then column conversion."""
    issue = ""
    unit = units.get(proposal.anchor)
    if proposal.value is None or proposal.value == "":
        issue = "missing_value"
    elif not isinstance(proposal.value, str):
        issue = "invalid_value_type"
    elif unit is None:
        issue = "unknown_anchor"
    elif not proposal.quote.strip() or " ".join(proposal.quote.split()) not in " ".join(unit.text.split()):
        issue = "quote_not_in_source"
    elif proposal.value not in proposal.quote or not _has_grounded_match(
        proposal.value, proposal.quote, unit.text
    ):
        issue = "value_not_verbatim"
    if issue:
        return FieldResult(proposal, None, True, (issue,))
    try:
        if column.kind == "text":
            value = proposal.value
        elif column.kind in ("integer", "decimal"):
            value = _number(proposal.value, column)
            if _changed_by_its_context(proposal, column, unit.text):
                return FieldResult(proposal, None, True, ("number_context",))
        elif column.kind == "date":
            value = _date(proposal.value, column.date_order)
        else:
            raise ValueError("unsupported_type")
        return FieldResult(proposal, value, False)
    except _LeadingZeroError:
        return FieldResult(proposal, None, True, ("leading_zero",))
    except _AmbiguousNumberError:
        return FieldResult(proposal, None, True, ("ambiguous_number",))
    except (ValueError, InvalidOperation, OverflowError):
        return FieldResult(proposal, None, True, ("conversion_failed",))


def _has_grounded_match(value: str, quote: str, source: str) -> bool:
    return bool(_grounded_spans(value, quote, source))


def _grounded_spans(value: str, quote: str, source: str) -> list[tuple[int, int]]:
    """Where the value stands as whole tokens, in the source with single spaces."""
    # Literal containment was checked first. Normalize whitespace only to locate
    # that same quote/value span in the reader's text and inspect its real edges.
    value, quote, source = (" ".join(text.split()) for text in (value, quote, source))
    if not value:
        return []
    spans = []
    for quote_match in re.finditer(re.escape(quote), source):
        for value_match in re.finditer(re.escape(value), quote):
            start, end = value_match.span()
            if (_at_token_boundaries(quote, start, end)
                    and _at_token_boundaries(source, quote_match.start() + start,
                                             quote_match.start() + end)):
                spans.append((quote_match.start() + start, quote_match.start() + end))
    return spans


def _column_words(column: ColumnSpec) -> set[str]:
    return set(re.findall(r"[^\W\d_]+|[%‰]", f"{column.label} {column.description}".casefold()))


def _changed_by_its_context(proposal: FieldProposal, column: ColumnSpec, source: str) -> bool:
    """Whether the source has a minus sign, scale or other time unit beside the number.

    Models often return the bare number from "5 mld lei" or "-45 lei". A scale or a time unit
    that the column itself names is expected, so it does not count.
    """
    text = " ".join(source.split())
    described = _column_words(column)
    return any(
        _MINUS_BEFORE.search(text[:start]) or _MINUS_AFTER.match(text[end:])
        or _unit_beside_differs(text, start, end, described)
        for start, end in _grounded_spans(proposal.value, proposal.quote, source))


def _unit_beside_differs(text: str, start: int, end: int, described: set[str]) -> bool:
    named = {name for name, forms in _TIME_IN_COLUMN.items() if forms & described}
    money = bool(_MONEY_BEFORE.search(text[:start]) or re.search(rf"[£$€¥]|{_CURRENCY}|lei", text[start:end]))
    timed = False
    at = end
    while (match := _WORD_BESIDE.match(text, at)) is not None:
        word, bracketed = match[1].casefold(), text.rfind("(", end, match.start(1)) > text.rfind(")", end, match.start(1))
        at = match.end()
        scale = next((name for name, forms in _SCALES.items() if word in forms), None)
        if word in _METRES_OR_MILLIONS and not money:
            following = _WORD_BESIDE.match(text, at)
            if following is None or following[1].casefold() not in _MONEY:
                scale = None
        if scale is not None:
            return not _SCALES[scale] & described
        unit = next((name for name, forms in _TIME_UNITS.items() if word in forms), None)
        if unit is not None:
            # After "8 ore", "pe zi" matters only to a column that names a rate.
            if named and unit not in named and (not timed or len(named) > 1):
                return True
            timed = True
        elif word in _MONEY:
            money = True
        elif word not in _NEUTRAL and word != "la" and not bracketed:
            return False
    return False


def _at_token_boundaries(text: str, start: int, end: int) -> bool:
    before = text[start - 1] if start else ""
    after = text[end] if end < len(text) else ""
    return not (
        before.isalnum() or after.isalnum()
        or (before in (",", ".") and start > 1 and text[start - 2].isdigit())
        or (after in (",", ".") and end + 1 < len(text) and text[end + 1].isdigit())
    )


def _number(value: str, column: ColumnSpec) -> Decimal | int:
    text = value.strip()
    marker = rf"(?:[£$€¥]|{_CURRENCY})"
    text = re.sub(rf"^{marker}\s*|\s*{marker}$", "", text, count=1)
    thousands, decimal = column.thousands_separator, column.decimal_separator
    if not decimal or len(decimal) != 1 or decimal == thousands or len(thousands) > 1:
        raise ValueError("invalid_separator")
    grouped = rf"[0-9]{{1,3}}(?:{re.escape(thousands)}[0-9]{{3}})+" if thousands else r"[0-9]+"
    pattern = rf"[+-]?(?:[0-9]+|{grouped})(?:{re.escape(decimal)}[0-9]+)?"
    if not re.fullmatch(pattern, text):
        text = _without_unit(text, column)
        if not re.fullmatch(pattern, text):
            raise ValueError("invalid_numeric_grammar")
    if re.fullmatch(rf"[+-]?[1-9][0-9]{{0,2}}{re.escape(decimal)}[0-9]{{3}}", text):
        raise _AmbiguousNumberError
    normalized = text.replace(thousands, "") if thousands else text
    if re.match(r"[+-]?0[0-9]", normalized):
        raise _LeadingZeroError
    number = Decimal(normalized.replace(decimal, "."))
    if not number.is_finite():
        raise ValueError("nonfinite")
    if column.kind == "integer":
        if number != number.to_integral_value():
            raise ValueError("not_integer")
        return int(number)
    return number


def _without_unit(text: str, column: ColumnSpec) -> str:
    """The number in "21 zile" or "7.850 lei", when the unit cannot change its meaning.

    Every word must be known, and every time unit must be one the column's name or
    description mentions. Anything else raises, so the value stays marked for review.
    """
    match = re.fullmatch(rf"([+-]?[0-9][0-9.,]*)\s+({_UNIT.pattern})", text)
    if not match:
        raise ValueError("invalid_numeric_grammar")
    words = set(re.findall(r"[^\W\d_]+", match[2].casefold()))
    units = {name for name, forms in _TIME_UNITS.items() if forms & words}
    if (words - _MONEY - _NEUTRAL - set().union(*_TIME_UNITS.values())
            or not (units or words & _MONEY)):
        raise ValueError("unknown_unit")
    described = _column_words(column)
    if any(not _TIME_IN_COLUMN[unit] & described for unit in units):
        raise ValueError("different_time_unit")
    for pair in _OPPOSITES:
        for own, other in (pair, pair[::-1]):
            if own & words and other & described and not own & described:
                raise ValueError("opposite_qualifier")
    return match[1]


def _date(value: str, order: str | None) -> date:
    text = value.strip()
    if re.fullmatch(r"[0-9]{4}-[0-9]{1,2}-[0-9]{1,2}", text):
        year, month, day = map(int, text.split("-"))
        return date(year, month, day)
    numeric = re.fullmatch(r"([0-9]{1,2})([/.-])([0-9]{1,2})\2([0-9]{4})", text)
    if numeric:
        a, b, year = int(numeric[1]), int(numeric[3]), int(numeric[4])
        if a == b or a > 12 or order == "DMY":
            return date(year, b, a)
        if b > 12 or order == "MDY":
            return date(year, a, b)
        raise ValueError("ambiguous_date")
    day_first = re.fullmatch(
        r"(?:the )?([0-9]{1,2})(?:st|nd|rd|th)?(?: day of)?[ -]+([A-Za-z]+)[ -]+([0-9]{4})",
        text, re.IGNORECASE,
    )
    month_first = re.fullmatch(
        r"([A-Za-z]+) +([0-9]{1,2})(?:st|nd|rd|th)?,? +([0-9]{4})", text, re.IGNORECASE,
    )
    if day_first:
        day, month_name, year = int(day_first[1]), day_first[2].lower(), int(day_first[3])
    elif month_first:
        day, month_name, year = int(month_first[2]), month_first[1].lower(), int(month_first[3])
    else:
        raise ValueError("invalid_date")
    if month_name not in _MONTHS:
        raise ValueError("invalid_month")
    return date(year, _MONTHS[month_name], day)


def failed_fields(columns: tuple[ColumnSpec, ...], issue: str) -> dict[str, FieldResult]:
    """Retain the complete requested column roster when no proposal can be mapped."""
    return {c.id: FieldResult(FieldProposal(None, "", ""), None, True, (issue,)) for c in columns}


def parse_fields(
    response: str, source: SourceDocument, columns: tuple[ColumnSpec, ...]
) -> dict[str, FieldResult]:
    """Keep every requested field, including failures and absent proposals."""
    try:
        payload = json.loads(response)
        if not isinstance(payload, dict):
            raise ValueError
        records = payload["records"]
        if not isinstance(records, list):
            raise ValueError
        matching = [r for r in records if isinstance(r, dict)
                    and r.get("record_id") == source.source_id]
        if len(matching) != 1:
            raise ValueError
        record = matching[0]
        if not isinstance(record["fields"], dict):
            raise ValueError
        fields = record["fields"]
        schema_issue = (len(records) != 1 or set(payload) != {"records"}
                        or set(record) != {"record_id", "fields"}
                        or bool(set(fields) - {c.id for c in columns}))
    except (ValueError, TypeError, KeyError):
        return failed_fields(columns, "invalid_response_schema")
    units = {u.anchor: u for u in source.units}
    results = {}
    for column in columns:
        value = fields.get(column.id)
        if (not isinstance(value, dict) or set(value) != {"value", "quote", "anchor"}
                or not isinstance(value["quote"], str) or not isinstance(value["anchor"], str)
                or (value["value"] is not None and not isinstance(value["value"], str))):
            raw = value.get("value") if isinstance(value, dict) else None
            if raw is not None and not isinstance(raw, str):
                raw = json.dumps(raw, ensure_ascii=False)
            proposal = FieldProposal(raw, "", "")
            results[column.id] = FieldResult(proposal, None, True, ("invalid_field_schema",))
        else:
            results[column.id] = validate_field(FieldProposal(**value), column, units)
        if schema_issue:
            previous = results[column.id]
            results[column.id] = FieldResult(previous.proposal, None, True,
                                             previous.issues + ("invalid_response_schema",))
    return results
