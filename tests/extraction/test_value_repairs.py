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
    ("7.850 lei", _number()), ("7.850 lei net", _number("Salariu brut")),
    ("21 zile lucrătoare", _number("Zile concediu", "integer")),
    ("30 (treizeci) de zile", _number("Zile plată", "integer")),
    ("30 (thirty-five) days", _number("Notice days", "integer")), ("5 (five million) lei", _number()),
])
def test_a_number_answered_together_with_words_stays_flagged(value, column):
    result = _check(value, value, column)
    assert result.flagged and result.issues == ("conversion_failed",) and result.data_value == value


@pytest.mark.parametrize("value,column", [
    ("7.850", _number(thousands=",", decimal=".")), ("7.850 RON", _number(thousands=",", decimal=".")),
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
def test_no_marker_or_symbol_is_taken_for_a_currency(value):
    result = _check(value, value, _number())
    assert result.flagged and result.data_value == value


@pytest.mark.parametrize("value,want", [
    ("5 RON", 5), ("EUR 5", 5), ("5 CHF", 5), ("HUF 5.000", 5000), ("€5", 5),
])
def test_real_currencies_still_convert(value, want):
    assert _check(value, value, _number("Salariu lunar")).typed_value == Decimal(want)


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
    # Both required models dropped "milioane" when they read an ordinary annual report.
    ("458.750,40", "Cifra de afaceri a fost de 458.750,40 milioane RON.", "Cifra de afaceri"),
    ("5", "Valoarea este de 5 mld lei.", "Valoare"), ("5", "Valoarea este de 5 mii lei.", "Valoare"),
    ("5", "It is worth 5 million USD.", "Value"), ("USD 5", "It is worth USD 5 bn.", "Value"),
    ("5 EUR", "It is worth 5 EUR million.", "Value"), ("5", "It is worth 5\nmillion EUR", "Value"),
    ("45", "Rest de plată: -45 lei.", "Suma"), ("45", "Balance: \u221245.", "Amount"),
    ("USD 45", "Balance: -USD 45.", "Amount"), ("45", "Credit: -$ 45.", "Amount"),
    ("45", "Credit: -\u20ac45.", "Amount"), ("45", "Credit: \u20ac-45.", "Amount"), ("45", "Credit: EUR-45.", "Amount"),
    ("45", "Credit: -usd 45.", "Amount"), ("45", "Sold: \u201345 lei.", "Suma"),
])
def test_a_minus_or_a_word_like_million_beside_a_number_keeps_the_mark(value, source, label):
    result = _check(value, source, _number(label))
    assert result.flagged and result.issues == ("number_context",) and result.data_value == value


def test_the_document_decides_even_when_the_quote_is_cut_short():
    unit = _unit("Valoarea contractului este de 5 mld lei.")
    assert _check("5", "contractului este de 5", _number("Valoare"), unit).issues == ("number_context",)


@pytest.mark.parametrize("value,source,label,want", [
    ("5", "Venituri de 5 mii lei.", "Venituri (mii lei)", "5"),
    ("14.560,45", "Revenue of 14.560,45 million.", "Revenue in millions", "14560.45"),
    ("-45", "Rest de plată: -45 lei.", "Suma", "-45"), ("45", "Suma - 45 lei.", "Suma", "45"),
    ("20", "Între 10-20 de zile.", "Zile", "20"), ("30", "A 30-day notice period.", "Notice days", "30"),
    ("4.250,50", "Chiria este de 4.250,50 EUR (patru mii două sute cincizeci euro și cincizeci "
     "cenți).", "Chirie lunară", "4250.50"),
    ("6.850,50", "Salariul va fi de 6.850,50 lei începând cu data de 1 iunie 2024.", "Salariu", "6850.50"),
])
def test_a_named_scale_a_kept_sign_and_ordinary_wording_add_no_mark(value, source, label, want):
    result = _check(value, source, _number(label))
    assert not result.flagged and result.typed_value == Decimal(want)


@pytest.mark.parametrize("value,source,label,want", [
    ("30", "Notice of 30 (thirty-five) days.", "Notice days", 30),
    ("7.850", "Salariu: 7.850 lei net.", "Salariu brut", 7850),
    ("2", "Preavizul este de 2 luni.", "Zile preaviz", 2),
    ("20", "Between 10 and 20 days.", "Notice days", 20), ("45", "Balance (45)", "Amount", 45),
])
def test_the_meaning_of_other_words_is_an_accepted_limit(value, source, label, want):
    """The number is in the document. Whether it is the right one is for the user, as in 2.5.1."""
    assert _check(value, source, _number(label)).typed_value == want
