"""Picked text as a number, a percentage or a date, only when that is certain. Else it is text."""
from dataclasses import dataclass
from datetime import date
from decimal import Decimal
import re
from typing import NamedTuple

_CODES = ("AED ALL AUD BAM BGN BRL CAD CHF CNY CZK DKK EGP EUR GBP HKD HUF ILS INR ISK JPY KRW MDL MKD "
          "MXN NOK NZD PLN RON RSD SAR SEK SGD THB TRY UAH USD ZAR").replace(" ", "|")
MONEY = rf"(?:[£$€¥]|{_CODES}|(?i:lei|leu|euro))"
_MONTHS = {name: number for names in (
    "january february march april may june july august september october november december",
    "jan feb mar apr may jun jul aug sep oct nov dec",
    "ianuarie februarie martie aprilie mai iunie iulie august septembrie octombrie noiembrie decembrie",
    "ian feb mar apr mai iun iul aug sep oct noi dec") for number, name in enumerate(names.split(), 1)}
_MONTHS["sept"] = 9
_DAY_FIRST = re.compile(r"(?:the )?(\d{1,2})(?:st|nd|rd|th)?(?: day of)?[ -]+([a-z]+)\.?,?[ -]+(\d{4})", re.IGNORECASE)
_MONTH_FIRST = re.compile(r"([a-z]+)\.? +(\d{1,2})(?:st|nd|rd|th)?,? +(\d{4})", re.IGNORECASE)
_NUMERIC_DATE = re.compile(r"(\d{1,2})([./-])(\d{1,2})\2(\d{4})")
_ISO = re.compile(r"(\d{4})-(\d{2})-(\d{2})")
_ID_DIGITS = 10  # A phone, personal or account number, never an amount written like this.
_FIXED = "\u00a0\u202f"  # Spaces that keep a number on one line.
_GROUPED = re.compile(rf"(\d{{1,3}})([., {_FIXED}])(\d{{3}}(?:\2\d{{3}})*)(?:([.,])(\d+))?")
_PLAIN = re.compile(r"(\d+)(?:([.,])(\d+))?")


class Separators(NamedTuple):
    """A file's thousands and decimal signs; an empty sign is not known.

    proof: 0 when only the file's language speaks for them, 1 when a number such as 32,50 proves
    the decimal sign, 2 when one such as 4.250,00 proves both.
    """
    thousands: str
    decimal: str
    proof: int = 0


@dataclass(frozen=True)
class Value:
    """kind is text, number, percent or date. shown is what the table on screen displays."""
    kind: str
    data: str | int | Decimal | date
    shown: str


def _parts(text: str, style: Separators, money: bool) -> tuple[str, str, str] | None:
    """The whole digits, the decimal sign and the decimals, when the text can only be one number."""
    if match := _PLAIN.fullmatch(text):
        whole, sign, decimals = match[1], match[2] or "", match[3] or ""
        if not sign:
            return (whole, "", "") if len(whole) < _ID_DIGITS else None
        if len(decimals) != 3 or len(whole) > 3 or whole == "0":
            return (whole, sign, decimals) if style.decimal in (sign, "") or whole == "0" else None
        if sign == style.thousands:  # 7.850 where the point parts thousands
            return whole + decimals, "", ""
        # 1,250 is one and a quarter beside 32,50. But 1.250 beside 32.50, and 1,250 lei, can be
        # a thousand all the same, unless the other sign parts the thousands.
        needed = 1 if sign == "," and not money else 2
        return (whole, sign, decimals) if sign == style.decimal and style.proof >= needed else None
    match = _GROUPED.fullmatch(text)
    if match is None or match[4] == match[2]:
        return None
    whole, mark, sign, decimals = match[1] + re.sub(r"\D", "", match[3]), match[2], match[4] or "", match[5] or ""
    if mark in ".,":  # 1.250.000 and 4.250,00 have one meaning in every file.
        return (whole, sign, decimals) if sign or mark == style.thousands or len(whole) < _ID_DIGITS else None
    if sign and style.decimal not in (sign, ""):
        return None
    # "30 365" may be two numbers. A fixed space, decimals or a currency make it one.
    return (whole, sign, decimals) if mark in _FIXED or sign or money else None


def _number(text: str, style: Separators) -> tuple[int | Decimal, str] | None:
    bare = re.sub(rf"^{MONEY}[ {_FIXED}]?|[ {_FIXED}]?{MONEY}$", "", text, count=1)
    minus = bare[:1] in ("-", "\u2212", "\u2013") and bare[:1] != ""
    parts = _parts(bare[1:] if minus else bare, style, bare != text)
    if parts is None:
        return None
    whole, sign, decimals = parts
    if len(whole) > 1 and whole[0] == "0" or len((whole + decimals).strip("0")) > 15:
        return None  # 00123 is a code, and Excel keeps 15 digits.
    minus = "-" if minus else ""
    number = Decimal(f"{minus}{whole}.{decimals}") if decimals else int(minus + whole)
    return number, minus + whole + sign + decimals


def _date(text: str, romanian: bool) -> date | None:
    found = _any_date(text, romanian)
    # Excel has no dates before 1900 and counts the first weeks of that year wrong.
    return found if found is not None and found >= date(1900, 3, 1) else None


def _any_date(text: str, romanian: bool) -> date | None:
    try:
        if match := _ISO.fullmatch(text):
            return date(*map(int, match.groups()))
        if match := _DAY_FIRST.fullmatch(text):
            return date(int(match[3]), _MONTHS[match[2].lower()], int(match[1]))
        if match := _MONTH_FIRST.fullmatch(text):
            return date(int(match[3]), _MONTHS[match[1].lower()], int(match[2]))
        if match := _NUMERIC_DATE.fullmatch(text):
            first, second, year = int(match[1]), int(match[3]), int(match[4])
            if match[2] == "." or romanian or first > 12 or first == second:
                return date(year, second, first)
            if second > 12:
                return date(year, first, second)
    except (KeyError, ValueError):
        pass
    return None


def read_value(text: str, separators: tuple) -> Value:
    """separators are the file's Separators, or only its thousands and decimal signs."""
    style, found = Separators(*separators), text.strip()
    text = "\n".join(" ".join(line.split()) for line in found.splitlines())
    if found.endswith("%"):
        number = _number(found[:-1].rstrip(), style)
        if number is not None:
            return Value("percent", Decimal(number[0]) / 100, number[1] + "%")
        return Value("text", text, text)
    if (number := _number(found, style)) is not None:
        return Value("number", *number)
    romanian = style.decimal == ","
    if (day := _date(text, romanian)) is not None:
        return Value("date", day, day.strftime("%d.%m.%Y") if romanian else day.isoformat())
    return Value("text", text, text)


def is_number(text: str) -> bool:
    """Whether a table cell holds a number, date or code rather than words."""
    text = text.strip()
    if re.fullmatch(r"[\W\d_]*\d[\W\d_]*", text):
        return True
    return any(read_value(text, style).kind != "text" for style in ((".", ","), (",", ".")))
