"""Whether the text beside a number is known to leave its amount unchanged.

Only familiar text passes. Anything unknown fails, so the value keeps its review mark. Never
turn this around into a list of words to refuse: such a list always has gaps.
"""
import re

from extraction.models import ColumnSpec

TIME_UNITS = {
    "hour": {"hour", "hours", "h", "hr", "hrs", "oră", "ora", "ore"},
    "day": {"day", "days", "zi", "zile"},
    "week": {"week", "weeks", "săptămână", "săptămâni", "saptamana", "saptamani"},
    "month": {"month", "months", "lună", "luna", "luni"},
    "year": {"year", "years", "an", "ani"},
}
_TIME_ADJECTIVES = {
    "hour": {"hourly", "orar", "orară"}, "day": {"daily", "zilnic", "zilnică"},
    "week": {"weekly", "săptămânal", "săptămânală"},
    "month": {"monthly", "pcm", "lunar", "lunară"},
    "year": {"yearly", "annual", "annually", "anual", "anuală"},
}
_TIME_BESIDE = {name: forms | _TIME_ADJECTIVES[name] for name, forms in TIME_UNITS.items()}
# "an" does not name a unit in a column, because it is also an English article.
TIME_IN_COLUMN = {name: forms - {"an"} for name, forms in _TIME_BESIDE.items()}
MONEY = frozenset(
    "leu lei ron euro euros eur dollar dollars usd dolar dolari pound pounds gbp".split())
NEUTRAL = frozenset(
    "de a per pe each fiecare working business calendar consecutive written notice leave "
    "lucrătoare lucratoare calendaristice preaviz concediu brut brută net netă gross".split())
CURRENCY = "|".join(
    "AED ALL AUD BAM BGN BRL CAD CHF CNY CZK DKK EGP EUR GBP HKD HUF ILS INR ISK JPY KRW MDL MKD "
    "MXN NOK NZD PLN RON RSD SAR SEK SGD THB TRY UAH USD ZAR".split())
_MONEY_WORDS = MONEY | set(CURRENCY.casefold().split("|"))
_PERCENT = {"%", "percent", "procent", "procente"}
# Ordinary words that end the phrase after an amount. Left out because they can continue it:
# "or", "to", "by" (10 to 20, 3 by 4), "in" (5 in), "la" (10 la sută). See _AND_MORE for "and".
_ENDS_PHRASE = frozenset(
    "achitat achitată achitați after agreed annexed applies are as at because before can confirmed "
    "due excluding exclusiv for from fără included including inclus inclusiv is may must now of on "
    "paid payable pentru plătibil plătit plătită reprezentând representing se shall subject sunt tax "
    "taxes today total tva upon va vat vor was were which will with within without este din cu care "
    "prin".split())
_AND = frozenset(("and", "plus", "și", "si"))
_AFTER_MONEY = frozenset(("in", "la", "în"))  # "3.500 EUR la semnare", but "5 in" and "10 la sută"
_JOINED_TO_A_NUMBER = re.compile(
    r"\d\s*(?:and|or|to|till|until|through|by|in|of|x|și|si|sau|la|până la|pana la|din)$", re.IGNORECASE)
_AND_MORE = re.compile(
    r"\s+(?:and|și|si|plus)\s+(?:\d|(?:(?:a|one|three|o|un|trei)\s+)?"
    r"(?:half|quarter|quarters|third|jumătate|jumatate|sfert|sferturi)\b)", re.IGNORECASE)
_SPELLED_NUMBER = re.compile(
    r"\s*\((?:[^()]*\b)?(?:one|two|three|four|five|six|seven|eight|nine|ten|eleven|twelve|thirteen|"
    r"fourteen|fifteen|sixteen|seventeen|eighteen|nineteen|twenty|thirty|forty|fifty|sixty|seventy|"
    r"eighty|ninety|un|unu|una|doi|două|doua|trei|patru|cinci|șase|sase|șapte|sapte|opt|nouă|noua|"
    r"zece|unsprezece)[^()]*\)", re.IGNORECASE)
_MONEY_BEFORE = re.compile(rf"(?:[£$€¥]|(?<![^\W\d_])(?:{CURRENCY}|lei|euro))\s?$", re.IGNORECASE)
# A hyphen belongs to the next word ("30-day") or stands alone ("45 - paid"); "45-" is a minus.
_WORD = re.compile(r"(?:[^\S\n]+[-–—][^\S\n]+|[^\S\n]*[()/'’\"”]*[^\S\n]*-?)([^\W\d_]+|%)")
_STOP = re.compile(r"[^\S\n]*[)\]'’\"”]*[^\S\n]*(?:$|[.,;:!?](?:\s|$|[)\]'’\"”]))")


def without_spelled_number(text: str) -> str:
    """Drop the words in "30 (thirty) days", which repeat the number beside them."""
    return _SPELLED_NUMBER.sub("", text, count=1)


def column_words(column: ColumnSpec) -> set[str]:
    return set(re.findall(r"[^\W\d_]+|%", f"{column.label} {column.description}".casefold()))


def is_harmless(text: str, start: int, end: int, column: ColumnSpec) -> bool:
    """Whether text[start:end] keeps its amount in place; line breaks are single newlines."""
    before, after = text[:start], text[end:]
    if not text[start] in "+-−" and not _harmless_before(before):
        return False
    if (before.rstrip().endswith("(") and after.lstrip().startswith(")")
            and re.search(r"[.,]", text[start:end])):
        return False  # Accounting writes negative amounts as (1,250.00).
    money = bool(_MONEY_BEFORE.search(before) or re.search(r"[£$€¥]|[^\W\d_]", text[start:end]))
    return _harmless_after(after, column_words(column), money)


def _harmless_before(before: str) -> bool:
    before = _MONEY_BEFORE.sub("", before)
    line = before.rsplit("\n", 1)[-1]
    if not line.strip():
        return True
    if not line[-1].isspace():
        return line[-1] in "([:=+#'\"„“”’" or bool(re.search(r"[^\W\d_]\.$", line))
    line = line.rstrip()
    if line[-1] in "-−–—":  # "Suma - 45" separates a label; "Sold: - 45" and "10 - 20" do not.
        return bool(re.search(r"[^\W\d_]\)?\s+[-−–—]$", line))
    if line[-1].isdigit() or _JOINED_TO_A_NUMBER.search(line):  # 7 850, or 10 to 20
        return False
    return re.search(r"\b(?:minus|negative|negativ|less)$", line, re.IGNORECASE) is None


def _harmless_after(after: str, described: set[str], started: bool) -> bool:
    """started: a currency already stands with the number, so "monthly" is its rate."""
    after = without_spelled_number(after)
    named = {name for name, forms in TIME_IN_COLUMN.items() if forms & described}
    # Nothing after its unit rescales a number: "30 days of receipt", "5% of the price". Money
    # is different: "5 EUR million".
    at, timed, settled = 0, False, False
    while True:
        rest = after[at:]
        if _STOP.match(rest):
            return True
        if (line := re.match(r"\s*\n\s*(\S)", rest)) is not None:
            # A capital, digit or symbol starts something new; a small letter continues.
            if not line[1].islower():
                return True
            rest = rest.lstrip()
            at = len(after) - len(rest)
        if _AND_MORE.match(after[at:]):
            return False
        match = _WORD.match(rest)
        if match is None:
            return settled
        word = match[1].casefold()
        at += match.end()
        unit = next((name for name, forms in _TIME_BESIDE.items() if word in forms), None)
        if unit is not None:
            if word not in TIME_UNITS[unit] and not started:
                return False  # "3 monthly salaries" counts salaries, not months.
            # After "8 ore", "pe zi" matters only to a column that names a rate.
            if named and unit not in named and (not timed or len(named) > 1):
                return False
            timed = settled = True
        elif word in _PERCENT:
            if not _PERCENT & described:
                return False
            settled = started = True
        elif word in _MONEY_WORDS:
            started = True
        elif word in NEUTRAL:
            continue
        elif word in described:
            settled = started = True
        else:
            return (settled or word in _ENDS_PHRASE or word in _AND
                    or (started and word in _AFTER_MONEY))
