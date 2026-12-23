"""Code may correct a value only when the model's own quote proves the correction."""
from datetime import date
from decimal import Decimal

import pytest

from extraction.grounding import validate_field
from extraction.models import ColumnSpec, FieldProposal, SourceUnit
from extraction.pipeline import number_separators
from extraction.models import SourceDocument


def _unit(text, anchor="one#p:0", kind="paragraph", group=""):
    return SourceUnit(anchor, text, kind, 0, group or anchor)


def _check(value, quote, column, *units, anchor=None):
    units = units or (_unit(quote),)
    return validate_field(FieldProposal(value, quote, anchor or units[0].anchor), column,
                          {u.anchor: u for u in units})


DATE = ColumnSpec("start", "Start date", "", "date", date_order="DMY")


@pytest.mark.parametrize("value,quote,want", [
    ("01.03.2026", "la data de 1 martie 2026.", date(2026, 3, 1)),
    ("15-03-2026", "15th day of March 2026", date(2026, 3, 15)),
    ("2026-05-02", "issued on May 2nd, 2026.", date(2026, 5, 2)),
    ("15th March 2026", "takes effect on the 15th day of March 2026.", date(2026, 3, 15)),
])
def test_a_rewritten_date_is_taken_from_the_quote(value, quote, want):
    result = _check(value, quote, DATE)
    assert not result.flagged and result.typed_value == want
    assert result.proposal.value in quote and result.correction == value


@pytest.mark.parametrize("value,quote", [
    ("02.03.2026", "la data de 1 martie 2026."),                     # another day
    ("01.03.2026", "from 1 March 2026 to 28 February 2027"),         # two dates
    ("01.03.2026", "la începutul lunii martie 2026"),                # no full date
])
def test_an_unproven_date_stays_flagged_with_the_models_value(value, quote):
    result = _check(value, quote, DATE)
    assert result.flagged and result.data_value == value and result.correction is None


def test_an_ambiguous_quoted_date_is_not_used_without_a_confirmed_order():
    column = ColumnSpec("start", "Start date", "", "date")
    assert _check("2026-04-03", "Start: 03/04/2026", column).flagged
    assert _check("2026-04-03", "Start: 03/04/2026", DATE).typed_value == date(2026, 4, 3)


def test_a_shortened_quote_cannot_hide_part_of_a_date():
    unit = _unit("Starts on 15 March 2026.")
    assert _check("05.03.2026", "5 March 2026", DATE, unit).flagged


def test_literal_values_are_never_marked_as_corrected():
    result = _check("1 March 2026", "Start: 1 March 2026", DATE)
    assert not result.flagged and result.correction is None


NAME = ColumnSpec("name", "Supplier", "", "text")


def test_a_real_quote_with_a_wrong_place_moves_to_its_only_place():
    units = (_unit("Client: Oak Road Ltd", "one#p:0"), _unit("Supplier: Cedar LLP", "one#p:1"))
    for anchor in ("one#p:0", "missing#p:9"):
        result = _check("Cedar LLP", "Supplier: Cedar LLP", NAME, *units, anchor=anchor)
        assert not result.flagged and result.proposal.anchor == "one#p:1"


def test_a_repeated_missing_or_tiny_quote_is_not_relocated():
    twice = (_unit("Cedar LLP signs.", "one#p:1"), _unit("Cedar LLP signs.", "one#p:2"))
    assert _check("Cedar LLP", "Cedar LLP signs.", NAME, *twice, anchor="one#p:9").flagged
    assert _check("Cedar LLP", "Cedar LLP pays.", NAME, *twice, anchor="one#p:9").flagged
    assert _check("AB", "AB", NAME, _unit("AB"), anchor="one#p:9").flagged


def test_a_label_quoted_with_the_next_cell_resolves_to_the_value_cell():
    cells = (_unit("Supplier", "one#t:0:r:1:c:0", "cell", "row1"),
             _unit("Granite Office Ltd", "one#t:0:r:1:c:1", "cell", "row1"),
             _unit("Customer", "one#t:0:r:2:c:0", "cell", "row2"))
    result = _check("Granite Office Ltd", "Supplier\nGranite Office Ltd", NAME, *cells,
                    anchor="one#t:0:r:1:c:1")
    assert not result.flagged and result.proposal.anchor == "one#t:0:r:1:c:1"
    assert result.proposal.quote == "Granite Office Ltd"


@pytest.mark.parametrize("value,quote", [
    ("90", "Total 45"),
    ("Oak Road", "Start Oak Road End"),
])
def test_a_row_repair_cannot_borrow_a_value_outside_the_quote(value, quote):
    texts = ("Customer 90", "Total", "45", "Supplier Oak Road", "Start Oak", "Road End")
    cells = tuple(_unit(text, f"one#t:0:r:1:c:{index}", "cell", "row1")
                  for index, text in enumerate(texts))
    result = _check(value, quote, NAME, *cells, anchor="missing#p:9")
    assert result.flagged and result.proposal.quote == quote


@pytest.mark.parametrize("value,want", [
    ("1 martie 2026", date(2026, 3, 1)), ("15 mai 2026", date(2026, 5, 15)),
    ("31 DECEMBRIE 2026", date(2026, 12, 31)),
])
def test_romanian_month_names_are_dates(value, want):
    assert _check(value, value, DATE).typed_value == want


def _number(label="Amount", kind="decimal", thousands=".", decimal=","):
    return ColumnSpec("n", label, "", kind, thousands, decimal)


@pytest.mark.parametrize("value,column,want", [
    ("7.850 lei", _number(), Decimal("7850")),
    ("9.432,50 lei", _number(), Decimal("9432.50")),
    ("21 zile lucrătoare", _number("Zile concediu", "integer"), 21),
    ("40 ore/săptămână", _number("Ore pe săptămână", "integer"), 40),
    ("90 days", _number("Notice days", "integer"), 90),
    ("21 de zile lucrătoare", _number("Zile concediu", "integer"), 21),
    ("10 working days", _number("Notice days", "integer"), 10),
    ("30 zile calendaristice", _number("Zile preaviz", "integer"), 30),
    ("1 an", _number("Ani garanție", "integer"), 1),
    ("7.850 lei brut", _number("Salariu"), Decimal("7850")),
    ("7.850 lei/lună", _number("Salariu lunar"), Decimal("7850")),
    ("2.400 euro", _number(), Decimal("2400")),
])
def test_one_number_with_a_unit_is_that_number(value, column, want):
    result = _check(value, value, column)
    assert not result.flagged and result.typed_value == want and result.proposal.value == value


@pytest.mark.parametrize("value,column", [
    ("5 mii lei", _number()), ("1,2 milioane lei", _number()), ("5 million", _number()),
    ("10 la sută", _number()), ("10 percent", _number()),
    ("3 luni", _number("Zile preaviz", "integer")), ("2 years", _number("Notice days", "integer")),
    ("2 ani și 6 luni", _number("Durata", "integer")), ("TOTAL 40", _number()),
    ("5 mld lei", _number()), ("5 mio EUR", _number()), ("5 mrd", _number()),
    ("5 trillion", _number()), ("5 EUR million", _number()), ("5 lei (mii)", _number()),
    ("3 dozen", _number()), ("5 per cent", _number()), ("5 pct", _number()),
    ("5 bps", _number()), ("5 basis points", _number()), ("5 thousandths", _number()),
    ("1 an", _number("Zile preaviz", "integer")), ("1 trimestru", _number("Zile preaviz", "integer")),
    ("2 quarters", _number("Notice days", "integer")), ("1 fortnight", _number("Notice days", "integer")),
    ("20 zile", _number("Preaviz", "integer")), ("1 lună", _number("Preaviz", "integer")),
    ("8 ore/zi", _number("Ore pe săptămână", "integer")), ("50 lei/oră", _number("Salariu lunar")),
    ("2 săptămâni și jumătate", _number("Săptămâni", "integer")), ("5 bucăți", _number("Cantitate")),
])
def test_scaled_mixed_or_differently_measured_numbers_stay_flagged(value, column):
    result = _check(value, value, column)
    assert result.flagged and result.issues == ("conversion_failed",) and result.data_value == value


@pytest.mark.parametrize("value,column", [
    ("7.850 lei", _number(thousands=",", decimal=".")), ("7.850", _number(thousands=",", decimal=".")),
    ("7.000", _number(kind="integer", thousands=",", decimal=".")), ("7,850", _number()),
])
def test_one_separator_before_three_digits_is_never_guessed(value, column):
    result = _check(value, value, column)
    assert result.flagged and result.issues == ("ambiguous_number",) and result.data_value == value


@pytest.mark.parametrize("value,want", [("0.125", Decimal("0.125")), ("1,250.00", Decimal("1250.00")),
                                        ("12.50", Decimal("12.50")), ("7,850", Decimal("7850"))])
def test_ordinary_english_numbers_are_unchanged(value, want):
    assert _check(value, value, _number(thousands=",", decimal=".")).typed_value == want


@pytest.mark.parametrize("texts,want", [
    (["Salariu: 7.850 lei"], (".", ",")), (["Total 1.234,56"], (".", ",")),
    (["Total: 432,50 RON"], (".", ",")), (["Total: USD 12,500.00"], (",", ".")),
    (["Salariu: 7.850 lei", "Total: USD 12,500.00"], (",", ".")),
    (["Version 7.850, dated 01.03.2026"], (",", ".")), (["No numbers"], (",", ".")),
])
def test_separators_follow_the_files_only_when_they_agree(tmp_path, texts, want):
    documents = tuple(SourceDocument(f"s{i}", tmp_path, "x", (_unit(text),), 1)
                      for i, text in enumerate(texts))
    assert number_separators(documents) == want


def _date_row():
    return (_unit("Start date", "one#t:0:r:1:c:0", "cell", "row1"),
            _unit("1 March 2026", "one#t:0:r:1:c:1", "cell", "row1"),
            _unit("End date", "one#t:0:r:2:c:0", "cell", "row2"),
            _unit("28 February 2027", "one#t:0:r:2:c:1", "cell", "row2"))


def test_a_rewritten_date_quoted_with_its_table_label_is_repaired():
    result = _check("01.03.2026", "Start date\n1 March 2026", DATE, *_date_row(),
                    anchor="one#t:0:r:1:c:1")
    assert not result.flagged and result.typed_value == date(2026, 3, 1)
    assert result.correction == "01.03.2026" and result.proposal.anchor == "one#t:0:r:1:c:1"
    assert result.proposal.value == result.proposal.quote == "1 March 2026"


@pytest.mark.parametrize("value,quote", [
    ("02.03.2026", "Start date 1 March 2026"),            # another day
    ("01.03.2026", "End date 1 March 2026"),              # no such row
    ("01.03.2026", "Start date 1 March 2026 End date 28 February 2027"),  # two dates
])
def test_a_table_date_the_row_does_not_prove_stays_flagged(value, quote):
    result = _check(value, quote, DATE, *_date_row(), anchor="one#t:0:r:1:c:1")
    assert result.flagged and result.data_value == value and result.correction is None


@pytest.mark.parametrize("value", [
    "5 MLD", "5 MIO", "5 BPS", "5 PCT", "MIO 5", "5 TSD", "MLD 5 EUR", "5 lei %", "5 lei ‰",
    "5 lei + TVA", "5 lei/m²", "5K EUR", "€5 k",
])
def test_no_marker_or_symbol_gets_around_the_known_units(value):
    result = _check(value, value, _number())
    assert result.flagged and result.data_value == value


@pytest.mark.parametrize("value,want", [
    ("5 RON", 5), ("EUR 5", 5), ("5 CHF", 5), ("HUF 5.000", 5000), ("€5", 5), ("5 lei.", 5),
    ("5 lei (net)", 5), ("5 EUR/lună", 5),
])
def test_real_currencies_still_convert(value, want):
    assert _check(value, value, _number("Salariu lunar")).typed_value == Decimal(want)


@pytest.mark.parametrize("value,label", [
    ("5 lei net", "Gross salary"), ("5 lei brut", "Salariu net"), ("30 business days", "Notice calendar days"),
    ("30 zile calendaristice", "Zile lucrătoare de preaviz"),
])
def test_a_qualifier_opposite_to_the_column_stays_flagged(value, label):
    assert _check(value, value, _number(label)).flagged


@pytest.mark.parametrize("quote", [
    "Period: 1 March 2026-28 February 2027", "Period: 2026-03-01-2027-02-28",
    "Period: 01.03.2026-28.02.2027", "Period: 1 March 2026/28 February 2027",
    "Period: 1 March 2026-28 February", "Period: 1 March 2026 \u2013 28 February 2027",
])
def test_a_compact_date_range_is_never_repaired_to_one_date(quote):
    for value in ("01-03-2026", "28-02-2027"):
        assert _check(value, quote, DATE).flagged


def test_a_range_of_days_is_not_read_as_its_last_day():
    assert _check("15.03.2026", "Period: 1-15 March 2026", DATE).flagged


@pytest.mark.parametrize("value", ["01.03.2026", "1 March 2026"])
def test_a_quote_found_in_a_cell_and_across_another_row_is_not_relocated(value):
    rows = (_unit("Start date", "one#t:0:r:1:c:0", "cell", "row1"),
            _unit("1 March 2026", "one#t:0:r:1:c:1", "cell", "row1"),
            _unit("Start date 1 March 2026", "one#t:0:r:2:c:0", "cell", "row2"))
    result = _check(value, "Start date 1 March 2026", DATE, *rows, anchor="one#t:0:r:1:c:1")
    assert result.flagged and result.data_value == value


@pytest.mark.parametrize("value,source,label", [
    ("5", "Valoarea este de 5 mld lei.", "Valoare"), ("5", "It is worth 5 million USD.", "Value"),
    ("5 EUR", "It is worth 5 EUR million.", "Value"), ("USD 5", "It is worth USD 5 bn.", "Value"),
    ("5", "It is worth £5 m today.", "Value"), ("5", "Valoarea: 5 (mii lei)", "Valoare"),
    ("5", "Sunt 5 zeci de mii.", "Valoare"), ("5", "It costs 5 k.", "Value"),
    ("5", "The rate is 5 % per year.", "Amount"), ("5", "The rate is 5% per year.", "Amount"),
    ("5", "The rate is 5 per cent.", "Amount"), ("10", "Penalitate de 10 la sută.", "Suma"),
    ("25", "A margin of 25 basis points.", "Margin"), ("50", "Costă 50 bani.", "Preț în lei"),
    ("45", "Rest de plată: -45 lei.", "Suma"), ("45", "Balance: -USD 45.", "Amount"),
    ("45", "Balance: \u221245.", "Amount"), ("45", "Balance: 45- in credit.", "Amount"),
    ("1", "Preaviz de 1 lună.", "Zile preaviz"), ("2", "Notice of 2 (two) months.", "Notice days"),
    ("8", "Program de 8 ore/zi.", "Ore pe săptămână"), ("8", "Program de 8 ore pe zi.", "Ore pe săptămână"),
    ("50 lei", "Tariful este de 50 lei/oră.", "Salariu lunar"),
])
def test_text_beside_a_number_that_changes_it_keeps_the_mark(value, source, label):
    result = _check(value, source, _number(label))
    assert result.flagged and result.issues == ("number_context",) and result.data_value == value


def test_the_source_decides_even_when_the_quote_is_cut_short():
    unit = _unit("Valoarea contractului este de 5 mld lei.")
    assert _check("5", "contractului este de 5", _number("Valoare"), unit).issues == ("number_context",)


@pytest.mark.parametrize("value,source,label,want", [
    ("30", "Notice of 30 (thirty) days applies.", "Notice days", 30),
    ("30", "A 30-day notice period.", "Notice days", 30),
    ("20", "Preaviz de 20 de zile lucrătoare.", "Zile preaviz", 20),
    ("20", "Preaviz de 20 zile.", "Preaviz", 20),
    ("40", "Program de 8 ore/zi, 40 ore/săptămână.", "Ore pe săptămână", 40),
    ("21", "Concediu de 21 zile lucrătoare pe an.", "Zile concediu", 21),
    ("7.850", "Salariul este de 7.850 lei pe lună.", "Salariu lunar", 7850),
    ("7.850 lei", "Salariul: 7.850 lei. Data plății este 10 a lunii.", "Salariu", 7850),
    ("45", "Suma - 45 lei.", "Suma", 45), ("45", "Total: 45, din care 5% TVA.", "Suma", 45),
    ("5", "Dobânda este de 5 % pe an.", "Dobândă (%)", 5), ("5", "Interest of 5 percent.", "Interest percent", 5),
    ("5", "Venituri de 5 mii lei.", "Venituri (mii lei)", 5),
    ("-45", "Rest de plată: -45 lei.", "Suma", -45),
])
def test_ordinary_text_beside_a_number_adds_no_mark(value, source, label, want):
    result = _check(value, source, _number(label))
    assert not result.flagged and result.typed_value == Decimal(want)


@pytest.mark.parametrize("value,source,label", [
    ("5", "Interest is 5% per month.", "Annual interest (%)"), ("5", "Interest at 5% monthly.", "Annual interest (%)"),
    ("5", "Revenue of 5 mii lei per month.", "Annual revenue (mii lei)"),
    ("2", "The notice period is 2 quarters.", "Notice days"), ("2", "Notice of 2 fortnights.", "Notice days"),
    ("45", "Credit: -$ 45.", "Amount"), ("45", "Credit: -\u20ac 45.", "Amount"), ("45", "Credit: -usd 45.", "Amount"),
    ("5", "Value: usd 5 m.", "Value"), ("45", "Sold: - 45 lei.", "Suma"), ("45", "Balance of minus 45 lei.", "Amount"),
    ("1,250.00", "Balance (1,250.00)", "Amount"), ("20", "Between 10 - 20 days.", "Notice days"),
    ("850", "Salariul este de 7 850 lei.", "Salariu"), ("7", "Salariul este de 7 850 lei.", "Salariu"),
    ("3", "A term of 3 1/2 years.", "Years"), ("2", "Durata: 2 ani și 6 luni.", "Ani"),
    ("2", "A term of 2 years and a half.", "Years"),
    # Wordings on no list: unfamiliar text beside a number is never waved through.
    ("5", "Valoarea: 5 gogoasoane lei.", "Valoare"), ("5", "It costs 5 grand.", "Amount"),
    ("5", "Worth 5 EUR gazillion.", "Amount"), ("5", "Weight 5* tonnes.", "Weight"),
    ("5", "Length: 5 m.", "Length"), ("5", "Circa ~5 lei.", "Valoare"),
])
def test_unfamiliar_text_beside_a_number_keeps_the_mark(value, source, label):
    column = _number(label, thousands=",", decimal=".") if "," in value else _number(label)
    result = _check(value, source, column)
    assert result.flagged and result.issues == ("number_context",) and result.data_value == value


@pytest.mark.parametrize("value,source,label,want", [
    ("30", "Delivery in 30 (thirty) calendar days.", "Delivery calendar days", 30),
    ("30", "Payable within 30 days of invoice date.", "Payment days", 30),
    ("45", "Fee: 45 lei (gross), VAT separately.", "Amount", 45),
    ("500", "USD 500 due by 30 March 2026.", "Amount", 500), ("500", "The fee is 500 EUR payable monthly.", "Amount", 500),
    ("5", "Interest of 5% per year.", "Annual interest (%)", 5), ("40", "40 ore/saptamana", "Ore pe saptamana", 40),
    ("5", "Length: 5 m.", "Length (m)", 5), ("1250", "Total: 1250\nPayment terms: net 30", "Total", 1250),
    ("30", "thirty (30) days", "Notice days", 30), ("7.850", "Salariul: 7.850 (șaptemiioptsutecincizeci) lei.", "Salariu", 7850),
    ("30 (treizeci) de zile", "Termen de 30 (treizeci) de zile.", "Zile plată", 30),
])
def test_familiar_text_beside_a_number_adds_no_mark(value, source, label, want):
    result = _check(value, source, _number(label))
    assert not result.flagged and result.typed_value == Decimal(want)


def test_a_number_wrapped_onto_the_next_line_is_still_read_with_its_unit():
    assert _check("5", "The contract is worth 5\nmillion EUR", _number()).issues == ("number_context",)


@pytest.mark.parametrize("quote", [
    "Period: 1 - 15 March 2026", "Period: 1 \u2013 15 March 2026", "Period: 1 March to 15 March 2026",
    "Period: 15 March 2026 to 20 March", "Period: 1 and 15 March 2026", "Între 1 și 15 martie 2026",
    "De la 1 la 15 martie 2026", "15 March 2026 - 20", "15.03.2026 (from 01.03)", "15 March 2026 until 2028",
    "March 1 to 15 March 2026",
])
def test_a_date_that_is_not_clearly_the_only_one_is_never_repaired(quote):
    assert _check("2026-03-15", quote, DATE).flagged


@pytest.mark.parametrize("quote", [
    "Date - 15 March 2026", "Valid until 15 March 2026.", "The Supplier may start on 15 March 2026",
    "cel mai târziu la 15 martie 2026", "Contract nr. 112/2026 din 15 martie 2026.",
])
def test_a_single_date_in_ordinary_wording_is_still_repaired(quote):
    result = _check("2026-03-15", quote, DATE)
    assert result.typed_value == date(2026, 3, 15) and result.correction == "2026-03-15"


@pytest.mark.parametrize("value,source", [
    ("10", "Between 10 to 20 lei."), ("10", "Pay 10 or 20 lei."), ("10", "10 până la 20 lei"),
    ("10", "10 - 20 lei"), ("10", "10-20 lei"), ("3", "3 by 4"), ("5", "5 in"), ("2", "2 and a half"),
])
def test_a_number_that_continues_into_another_keeps_the_mark(value, source):
    assert _check(value, source, _number()).issues == ("number_context",)


ENGLISH_SENTENCES = [
    ("12,500.00", "The total price is EUR 12,500.00, payable in two instalments.", "Total"),
    ("12,500.00", "The Client shall pay USD 12,500.00 upon signature.", "Fee"),
    ("1,200.00", "A monthly fee of GBP 1,200.00 applies.", "Monthly fee"),
    ("48,000.00", "The amount payable is EUR 48,000.00 and the payment date is 16 June.", "Total"),
    ("30", "Either party may terminate with 30 days' prior written notice.", "Notice days"),
    ("24", "The Agreement runs for 24 months from the Effective Date.", "Term months"),
    ("85.00", "Extra work is charged at EUR 85.00 per hour.", "Hourly rate"),
    ("19", "VAT 19% 2,375.00", "VAT (%)"), ("2,375.00", "VAT 19% 2,375.00", "VAT amount"),
    ("10,000.00", "Subtotal 10,000.00\nVAT 1,900.00\nTotal 11,900.00", "Subtotal"),
    ("1,900.00", "Subtotal 10,000.00 VAT 1,900.00 Total 11,900.00", "VAT"),
    ("5", "5 units delivered", "Units"),
]
ROMANIAN_SENTENCES = [
    ("7.850", "Salariul brut lunar: 7.850 lei, la care se adaugă tichete.", "Salariu brut"),
    ("12.500,00", "Prețul de 12.500,00 lei se achită în 30 de zile.", "Preț"),
    ("21", "Concediul de odihnă este de 21 de zile lucrătoare pe an.", "Zile concediu"),
    ("40", "8 ore pe zi, 40 de ore pe săptămână.", "Ore pe săptămână"),
    ("12", "Contractul se încheie pe 12 luni, cu posibilitate de prelungire.", "Durata luni"),
    ("1.500", "Garanția este de 1.500 EUR și se restituie la final.", "Garanție"),
    ("0,05", "Penalități de 0,05% pe zi de întârziere.", "Penalități (%)"),
    ("3.200", "Avans 3.200 lei achitat la semnare.", "Avans"),
    ("45", "Termen: 45 zile de la data facturii.", "Zile termen"),
]


@pytest.mark.parametrize("value,source,label", ENGLISH_SENTENCES)
def test_ordinary_english_sentences_add_no_mark(value, source, label):
    assert not _check(value, source, _number(label, thousands=",", decimal=".")).flagged


@pytest.mark.parametrize("value,source,label", ROMANIAN_SENTENCES)
def test_ordinary_romanian_sentences_add_no_mark(value, source, label):
    assert not _check(value, source, _number(label)).flagged


@pytest.mark.parametrize("value,source,label", [
    ("2", "Un avans de 2 salarii.", "Avans"), ("5", "Worth 5 EUR million.", "Value (EUR)"),
    ("2", "A term of 2 years and three quarters.", "Years"), ("5", "5 EUR and a half", "Value"),
    ("5", "Interest is 5% and is charged per month.", "Rate"),
])
def test_teaching_ordinary_words_did_not_open_a_gap(value, source, label):
    assert _check(value, source, _number(label)).issues == ("number_context",)


@pytest.mark.parametrize("value,source,label", [
    ("3", "Severance of 3 monthly salaries.", "Severance"), ("20", "între 10 și 20 de zile", "Zile"),
    ("20", "from 10 to 20 lei", "Suma"), ("20", "10 sau 20 lei", "Suma"), ("20", "10 până la 20 lei", "Suma"),
    ("4", "one part 1 in 4", "Parts"),
])
def test_the_end_of_a_joined_pair_and_an_adjective_keep_the_mark(value, source, label):
    assert _check(value, source, _number(label)).issues == ("number_context",)


@pytest.mark.parametrize("value,source,label", [
    ("750", "The deposit of EUR 750 plus VAT is refundable.", "Deposit"),
    ("2.000", "Rent: £2.000 pcm", "Rent"), ("5", "Interest of 5% monthly.", "Monthly interest (%)"),
    ("100", "Art. 7. Prețul este de 100 lei.", "Preț"), ("3.500", "Avans 3.500 EUR la semnare.", "Avans"),
    ("50.000", "Capped at EUR 50.000 in aggregate.", "Cap"),
])
def test_added_tax_and_money_rates_add_no_mark(value, source, label):
    assert not _check(value, source, _number(label)).flagged
