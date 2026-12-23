"""Edit warnings compare facts in the text; they never block or alter a change."""
import pytest

from editing.change_checks import check_change
from editing.models import ChangeWarning, Proposal, ProposedParagraph

SOURCE = ["Northwind Services Ltd will maintain the network.",
          "Notices go to Helen Marsh, helen.marsh@northwind.example, within 30 days.",
          "Signed for Northwind Services Ltd by Helen Marsh."]


def _check(outputs, instruction, source=SOURCE, sources=None):
    sources = sources or range(len(outputs))
    return check_change(source, Proposal(tuple(ProposedParagraph(s, t) for s, t in zip(sources, outputs))),
                        instruction)


def _swap(old, new, paragraphs=(0, 1, 2)):
    return [t.replace(old, new) if i in paragraphs else t for i, t in enumerate(SOURCE)]


def test_an_email_nobody_mentioned_is_reported_with_what_it_replaced():
    outputs = [t.replace("northwind", "harbour").replace("Northwind", "Harbour") for t in SOURCE]
    assert _check(outputs, "The supplier is now called Harbour Services Ltd.") == (
        ChangeWarning("unasked", "helen.marsh@harbour.example", "helen.marsh@northwind.example"),)


def test_a_replaced_name_left_in_another_paragraph_is_reported():
    outputs = _swap("Northwind", "Harbour", (0,))
    assert _check(outputs, "The supplier is now called Harbour Services Ltd.") == (
        ChangeWarning("left_behind", "Northwind Services Ltd", paragraph=3, last=True),)


def test_a_number_nobody_asked_for_is_reported():
    outputs = _swap("30 days", "45 days")
    assert _check(outputs, "Make the second paragraph friendlier.") == (
        ChangeWarning("unasked", "45", "30"),)


@pytest.mark.parametrize("value,instruction", [
    ("4500", "Change 30 days to 45 days."),
    ("4.5", "Change 30 days to 45 days."),
    ("-45", "Change 30 days to 45 days."),
    ("45", "Make paragraph 145 friendlier."),
])
def test_a_different_number_is_not_treated_as_requested(value, instruction):
    outputs = _swap("30 days", f"{value} days")
    assert _check(outputs, instruction) == (ChangeWarning("unasked", value, "30"),)


def test_a_partial_email_is_not_treated_as_requested():
    outputs = _swap("helen.marsh@northwind.example", "helen.marsh@harbour.example")
    assert _check(outputs, "Use helen.marsh@harbour.example.com.") == (
        ChangeWarning("unasked", "helen.marsh@harbour.example", "helen.marsh@northwind.example"),)


@pytest.mark.parametrize("outputs,instruction", [
    (_swap("Northwind", "Harbour"), "The supplier is now called Harbour Services Ltd."),
    (_swap("30 days", "45 days"), "Change 30 days to 45 days."),
    (_swap("Helen Marsh", "Priya Nolan"), "Replace Helen Marsh with Priya Nolan."),
    (_swap("within 30 days", "within one month"), "Say one month instead of 30 days."),
])
def test_requested_changes_give_no_warning(outputs, instruction):
    assert _check(outputs, instruction) == ()


def test_number_formatting_and_list_labels_are_not_reported():
    source = ["1. The fee is EUR 2,400.00.", "2. It is paid monthly."]
    assert _check(["1. The fee is EUR 2,650.00.", "2. It is paid monthly."],
                  "Raise the fee to 2650", source) == ()
    assert _check(["2. The fee is EUR 2,400.00.", "3. It is paid monthly."],
                  "Renumber the list", source) == ()


def test_text_moved_between_paragraphs_is_not_reported():
    assert _check([" ".join(SOURCE)], "Merge into one paragraph.", sources=[0]) == ()


@pytest.mark.parametrize("old,new,instruction", [
    ("Invoices are due within 30 days.", "There is a 30-day payment period.", "Make it shorter."),
    ("The term is 24 months.", "It is a 24-month term.", "Use plain words."),
    ("Due 1 March 2026.", "Due on 1st March 2026.", "Make it formal."),
    ("Uptime is 99.5 %.", "Uptime is 99.5%.", "Fix the spacing."),
    ("Clauses 3 and 5 apply.", "Clauses 3-5 apply.", "Make it shorter."),
    ("The fee is EUR 2,400.00.", "The fee is EUR 2,400.", "Make it shorter."),
    ("Taxa este 2.400 lei.", "Taxa este 2.650 lei.", "Raise the fee to 2650 lei"),
    ("Taxa este 2.400,00 lei.", "Taxa este 2400 lei.", "Make it shorter."),
])
def test_the_same_number_written_differently_is_not_reported(old, new, instruction):
    assert _check([new], instruction, [old]) == ()


@pytest.mark.parametrize("old,new,instruction,want", [
    ("Pay in 30 days.", "There is a 45-day period.", "Make it shorter.", "45"),
    ("Pay in 30 days.", "Pay in 4.5 days.", "Use 45 days.", "4.5"),
    ("Pay 45 lei.", "Pay 4.500 lei.", "Raise 45", "4.500"),
    ("Uptime is 99.5%.", "Uptime is 95%.", "Friendlier.", "95%"),
])
def test_a_really_different_number_is_still_reported(old, new, instruction, want):
    assert [w.text for w in _check([new], instruction, [old])] == [want]


@pytest.mark.parametrize("old,new,instruction,want", [
    ("The fee is USD 2.65.", "The fee is USD 2,650.", "Make it formal.", "2,650"),
    ("The fee is USD 30.", "The fee is USD 2,650.", "Set to 2.65 USD.", "2,650"),
    ("Taxa este 2,65 lei.", "Taxa este 2.650 lei.", "Mai formal.", "2.650"),
    ("The fee is USD 45.", "The fee is USD 45-thousand.", "Make it formal.", "45-thousand"),
    ("2.5 million lei is due.", "3.5 million lei is due.", "Make it formal.", "3.5"),
    ("2.500.000 lei sunt datorati.", "3.500.000 lei sunt datorati.", "Make it formal.", "3.500.000"),
])
def test_an_amount_that_only_looks_alike_is_reported(old, new, instruction, want):
    assert [w.text for w in _check([new], instruction, [old])] == [want]


@pytest.mark.parametrize("old,new", [
    ("2.1. Fees are monthly.", "2.2. Fees are monthly."), ("1.2.3 Fees are monthly.", "1.2.4 Fees are monthly."),
    ("Within 6 weeks.", "A 6-week period."), ("For 2 years.", "A 2-year term."),
])
def test_marked_list_labels_and_periods_stay_quiet(old, new):
    assert _check([new], "Make it shorter.", [old]) == ()
