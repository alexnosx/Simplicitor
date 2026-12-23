"""Picked text as a number, a percentage or a date, only when that is certain. Else it is text."""
from dataclasses import dataclass
from datetime import date
from decimal import Decimal
import re

_CODES = ("AED ALL AUD BAM BGN BRL CAD CHF CNY CZK DKK EGP EUR GBP HKD HUF ILS INR ISK JPY KRW MDL MKD "
          "MXN NOK NZD PLN RON RSD SAR SEK SGD THB TRY UAH USD ZAR").replace(" ", "|")
_MONEY = rf"(?:[£$€¥]|{_CODES}|(?i:lei|leu|euro))"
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


@dataclass(frozen=True)
class Value:
    """kind is text, number, percent or date. shown is what the table on screen displays."""
    kind: str
    data: str | int | Decimal | date
    shown: str


def _number(text: str, separators: tuple[str, str]) -> tuple[int | Decimal, str] | None:
    thousands, point = map(re.escape, separators)
    money = re.sub(rf"^{_MONEY} ?| ?{_MONEY}$", "", text, count=1)
    match = re.fullmatch(rf"([-\u2212\u2013]?)(\d+|\d{{1,3}}(?:{thousands}\d{{3}})+|\d{{1,3}}(?: \d{{3}})+)"
                         rf"(?:{point}(\d+))?", money)
    if match is None:
        return None
    sign, whole, decimals = "-" if match[1] else "", match[2], match[3] or ""
    digits = re.sub(r"\D", "", whole)
    if (len(digits) > 1 and digits[0] == "0"  # 00123 is a code.
            or whole.isdigit() and len(digits) >= _ID_DIGITS
            or " " in whole and not decimals and money == text  # "30 365" may be two numbers.
            or whole.isdigit() and len(whole) <= 3 and len(decimals) == 3 and whole != "0"  # 7.850
            or len((digits + decimals).strip("0")) > 15):
        return None
    shown = sign + digits + (separators[1] + decimals if decimals else "")
    return (Decimal(f"{sign}{digits}.{decimals}") if decimals else int(sign + digits)), shown


def _date(text: str, romanian: bool) -> date | None:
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


def read_value(text: str, separators: tuple[str, str]) -> Value:
    """separators are the file's thousands and decimal signs, as in 7.850,00."""
    text = "\n".join(" ".join(line.split()) for line in text.strip().splitlines())
    if text.endswith("%"):
        found = _number(text[:-1].rstrip(), separators)
        if found is not None:
            return Value("percent", Decimal(found[0]) / 100, found[1] + "%")
        return Value("text", text, text)
    if (found := _number(text, separators)) is not None:
        return Value("number", *found)
    romanian = separators == (".", ",")
    if (day := _date(text, romanian)) is not None:
        return Value("date", day, day.strftime("%d.%m.%Y") if romanian else day.isoformat())
    return Value("text", text, text)


def is_number(text: str) -> bool:
    """Whether a table cell holds a number, date or code rather than words."""
    text = text.strip()
    if re.fullmatch(r"[\W\d_]*\d[\W\d_]*", text):
        return True
    return any(read_value(text, style).kind != "text" for style in ((".", ","), (",", ".")))
