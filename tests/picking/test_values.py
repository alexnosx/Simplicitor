"""A number or date only when that is certain; everything else stays as it is in the document."""
from datetime import date
from decimal import Decimal

import pytest

from picking.values import Value, is_number, read_value

RO, EN = (".", ","), (",", ".")


@pytest.mark.parametrize("text,style,data,shown", [
    ("7.850", RO, 7850, "7850"), ("7.850 lei", RO, 7850, "7850"), ("LEI 7.850", RO, 7850, "7850"),
    ("9.432,50 RON", RO, Decimal("9432.50"), "9432,50"), ("-45", RO, -45, "-45"),
    ("\u221245,5", RO, Decimal("-45.5"), "-45,5"), ("0", RO, 0, "0"), ("0,5", RO, Decimal("0.5"), "0,5"),
    ("0,125", RO, Decimal("0.125"), "0,125"), ("1 250,00", RO, Decimal("1250.00"), "1250,00"),
    ("1 250 lei", RO, 1250, "1250"), ("2.500.000", RO, 2500000, "2500000"), (" 168 ", RO, 168, "168"),
    ("7,850.00", EN, Decimal("7850.00"), "7850.00"), ("$1,200", EN, 1200, "1200"),
    ("12.50", EN, Decimal("12.50"), "12.50"), ("EUR 85", EN, 85, "85"), ("123456789", EN, 123456789, "123456789"),
])
def test_numbers(text, style, data, shown):
    value = read_value(text, style)
    assert value == Value("number", data, shown) and type(value.data) is type(data)


@pytest.mark.parametrize("text,style,data,shown", [
    ("15%", RO, Decimal("0.15"), "15%"), ("5,5 %", RO, Decimal("0.055"), "5,5%"),
    ("0,05%", RO, Decimal("0.0005"), "0,05%"), ("7.25%", EN, Decimal("0.0725"), "7.25%"),
])
def test_percentages(text, style, data, shown):
    assert read_value(text, style) == Value("percent", data, shown)


@pytest.mark.parametrize("text,style,shown", [
    ("1 martie 2026", RO, "01.03.2026"), ("01.03.2026", RO, "01.03.2026"), ("1.03.2026", RO, "01.03.2026"),
    ("01/03/2026", RO, "01.03.2026"), ("1 MARTIE 2026", RO, "01.03.2026"), ("March 1, 2026", EN, "2026-03-01"),
    ("1st March 2026", EN, "2026-03-01"), ("the 1st day of March 2026", EN, "2026-03-01"),
    ("1-Mar-2026", EN, "2026-03-01"), ("2026-03-01", EN, "2026-03-01"), ("01.03.2026", EN, "2026-03-01"),
])
def test_dates(text, style, shown):
    assert read_value(text, style) == Value("date", date(2026, 3, 1), shown)


def test_a_slash_date_is_read_only_when_it_has_one_meaning():
    assert read_value("25/03/2026", EN).data == date(2026, 3, 25)
    assert read_value("03/25/2026", EN).data == date(2026, 3, 25)
    assert read_value("04/04/2026", EN).data == date(2026, 4, 4)
    assert read_value("03/04/2026", EN) == Value("text", "03/04/2026", "03/04/2026")


@pytest.mark.parametrize("text,style", [
    ("7.850", EN), ("7,850", RO), ("00123", RO), ("0722 123 456", RO), ("722 123 456", RO), ("30 365", EN),
    ("1900515990021", RO), ("0722123456", RO), ("+40722123456", RO), ("40722123456", EN), ("30 zile", RO),
    ("5 mld lei", RO), ("=1+1", EN), ("31.02.2026", RO), ("(45)", EN), ("10-20", EN), ("1.2.3", EN),
    ("5 MLD", RO), ("12.50", RO), ("1,2345.6", EN), ("15 %%", EN), ("%", EN), ("mai", RO), ("01.03.26", RO),
    ("1234567,8901234567", RO), ("Exemplu Ana-Maria", RO), ("", RO), ("RO49AAAA1B31007593840000", RO),
])
def test_everything_else_stays_text(text, style):
    assert read_value(text, style) == Value("text", text, text)


def test_spaces_are_tidied_and_lines_are_kept():
    assert read_value("  Exemplu \t Ana\u00a0Maria \n  Operator ", RO).data == "Exemplu Ana Maria\nOperator"


@pytest.mark.parametrize("text,expected", [
    ("168", True), ("7.850 lei", True), ("01.03.2026", True), ("1900515990021", True), ("15%", True),
    ("8/2", True), ("Ore", False), ("Nr.", False), ("CO", False), ("", False), ("Ana 2", False), ("-", False),
])
def test_what_counts_as_a_number_in_a_table(text, expected):
    assert is_number(text) is expected
