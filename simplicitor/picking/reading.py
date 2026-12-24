"""Open the user's files for the pick screen. One bad file never stops the others."""
import logging
from pathlib import Path
import re
from typing import Callable, Iterable, Sequence

from app.config.defaults import EXTRACTION_MAX_FILE_BYTES
from extraction.number_style import has_english_numbers, separators_in
from picking.models import PickDocument, PickError, TableBlock, TextBlock
from picking.pdf_reader import read_pdf
from picking.word_reader import read_word

logger = logging.getLogger(__name__)
SUFFIXES = {".docx": read_word, ".pdf": read_pdf}
_ROMANIAN = re.compile(r"[ăâîșțşţ]|\b(?:lei|ron)\b", re.IGNORECASE)
_WITH_POINT, _WITH_COMMA = re.compile(r"\d+\.\d{1,2}"), re.compile(r"\d+,\d{1,2}")  # 7.5 and 7,5


def number_style(blocks: Iterable[TextBlock | TableBlock]) -> tuple[str, str]:
    """The file's thousands and decimal signs. A Romanian file writes 7.850 for 7850.

    Unless its tables hold hours like 7.5: Excel with English settings prints them that way.
    """
    blocks = tuple(blocks)
    cells = [cell.strip() for block in blocks if isinstance(block, TableBlock) for row in block.rows for cell in row]
    texts = [block.text for block in blocks if isinstance(block, TextBlock)] + cells
    if separators_in(texts) == (",", ".") and not has_english_numbers(texts) and any(map(_ROMANIAN.search, texts)):
        point = any(map(_WITH_POINT.fullmatch, cells)) and not any(map(_WITH_COMMA.fullmatch, cells))
        return (",", ".") if point else (".", ",")
    return separators_in(texts)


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
