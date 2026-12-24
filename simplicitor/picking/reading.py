"""Open the user's files for the pick screen. One bad file never stops the others."""
import logging
from pathlib import Path
import re
from typing import Callable, Iterable, Sequence

from app.config.defaults import EXTRACTION_MAX_FILE_BYTES
from picking.models import PickDocument, PickError, TableBlock, TextBlock
from picking.pdf_reader import read_pdf
from picking.values import MONEY, Separators
from picking.word_reader import read_word

logger = logging.getLogger(__name__)
SUFFIXES = {".docx": read_word, ".pdf": read_pdf}
_LETTERS, _LEI = re.compile(r"[ăâîșțşţ]", re.IGNORECASE), re.compile(r"\b(?:lei|ron)\b", re.IGNORECASE)
_BEFORE, _END = r"(?<![\d.,])", r"(?!\d|[.,]\d)"
_PAID = rf" ?(?:%|{MONEY}(?!\w))"
_ENGLISH = re.compile(rf"{_BEFORE}\d{{1,3}},\d{{3}}{_END}")


def _proofs(thousands: str, decimal: str) -> tuple[re.Pattern, re.Pattern, re.Pattern]:
    """Numbers that prove both signs, such as 4.250,00; or the decimal sign, such as 32,50 lei or
    1250,00; or the decimal sign when they fill a table cell, such as 7,5 or 7,5 kg."""
    t, d = re.escape(thousands), re.escape(decimal)
    return (re.compile(rf"{_BEFORE}\d{{1,3}}(?:(?:{t}\d{{3}})+{d}\d{{1,2}}|(?:{t}\d{{3}}){{2,}}){_END}"),
            re.compile(rf"{_BEFORE}\d{{3,}}{d}\d{{2}}{_END}|{_BEFORE}\d+{d}\d{{1,2}}{_PAID}"
                       rf"|{MONEY} ?\d+{d}\d{{1,2}}{_END}"),
            re.compile(rf"-?\d+{d}\d{{1,2}}(?: ?[^\W\d]{{1,4}}\.?)?"))


_COMMA, _POINT = _proofs(".", ","), _proofs(",", ".")


def number_style(blocks: Iterable[TextBlock | TableBlock]) -> Separators:
    """The file's thousands and decimal signs. Its own numbers decide, and only without them its language.

    A Romanian file writes 7.850 for 7850. When it writes 32.50 lei or 7.5 hours as well, 7.850
    has two meanings and stays text, unless a comma parts its thousands, as in 1,250.00.
    """
    blocks = tuple(blocks)
    cells = [cell.strip() for block in blocks if isinstance(block, TableBlock) for row in block.rows for cell in row]
    texts = [block.text for block in blocks if isinstance(block, TextBlock)] + cells
    # 12.05 in a cell can also be a date, an hour or a section, so only 7,5 proves something there.
    comma, point = (2 if any(map(both.search, texts)) else 1 if any(map(one.search, texts)) else 0
                    for both, one, _ in (_COMMA, _POINT))
    comma = comma or int(any(map(_COMMA[2].fullmatch, cells)))
    if comma or point:
        return Separators("", "") if comma and point else (
            Separators(".", ",", comma) if comma else Separators(",", ".", point))
    romanian = any(map(_LETTERS.search, texts)) or (
        any(map(_LEI.search, texts)) and not any(map(_ENGLISH.search, texts)))
    if any(map(_POINT[2].fullmatch, cells)):
        return Separators("" if romanian else ",", ".")
    return Separators(".", ",") if romanian else Separators(",", ".")


def read_document(path: Path) -> PickDocument:
    """Read one Word file or PDF. Raises PickError with a message for the user."""
    path = Path(path)
    read = SUFFIXES.get(path.suffix.lower())
    if path.suffix.lower() == ".doc":
        raise PickError("This is an older Word file. Open it in Word and save it as .docx first.")
    if read is None:
        raise PickError("Choose a Word file or a PDF (.docx or .pdf).")
    try:
        size = path.stat().st_size
    except OSError:
        raise PickError("This file cannot be found.") from None
    if not size:
        raise PickError("This file is empty.")
    if size > EXTRACTION_MAX_FILE_BYTES:
        raise PickError("This file is larger than 50 MB.")
    try:
        blocks, notes = read(path)
    except PickError:
        raise
    except Exception as error:
        logger.warning("Reading a file failed: %s", type(error).__name__)
        raise PickError("This file cannot be read.") from None
    return PickDocument(path.resolve(), blocks, number_style(blocks), notes)


def read_documents(paths: Sequence[Path], cancelled: Callable[[], bool] = lambda: False,
                   progress: Callable[[int, int], None] = lambda done, total: None,
                   ) -> tuple[tuple[PickDocument, ...], tuple[str, ...]]:
    """All files that open, and one sentence for each that does not."""
    documents, problems = [], []
    for done, path in enumerate(paths):
        progress(done, len(paths))
        if cancelled():
            break
        try:
            documents.append(read_document(path))
        except PickError as error:
            problems.append(f"{Path(path).name}: {error}")
    return tuple(documents), tuple(problems)
