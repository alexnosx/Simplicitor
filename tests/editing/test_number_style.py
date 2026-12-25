"""7.850,00 or 7,850.00: a text says which, and mixed or unclear texts keep the English reading."""
import pytest

from editing.number_style import separators_in


@pytest.mark.parametrize("texts,want", [
    (["Salariu: 7.850,00"], (".", ",")), (["Salariu: 7.850 lei"], (".", ",")), (["Total 45,50 RON"], (".", ",")),
    (["Total 7,850.00"], (",", ".")), (["Total 7,850"], (",", ".")), (["7.850,00", "7,850.00"], (",", ".")),
    (["Version 7.850"], (",", ".")), (["No numbers"], (",", ".")), ([], (",", ".")),
])
def test_separators(texts, want):
    assert separators_in(iter(texts)) == want
