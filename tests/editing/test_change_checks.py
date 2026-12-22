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
