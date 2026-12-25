# tests/test_file_utils.py
import os
from pathlib import Path
import pytest
from app.utils.file_utils import sanitize_filename, ensure_dir, same_path


@pytest.mark.parametrize("folder", ["installed", "portable"])
def test_nuitka_resources_resolve_inside_payload_from_unrelated_cwd(tmp_path, monkeypatch, folder):
    from types import SimpleNamespace
    from app.utils import file_utils
    payload = tmp_path / folder / "Simplicitor"
    icon = payload / "assets" / "icons" / "simplicitor.ico"
    icon.parent.mkdir(parents=True)
    icon.write_bytes(b"icon")
    # Nuitka 4.2.2 standalone sets containing_dir to the parent of the binary directory.
    monkeypatch.setattr(file_utils, "__compiled__", SimpleNamespace(containing_dir=str(payload.parent)),
                        raising=False)
    monkeypatch.setattr(file_utils.sys, "executable", str(payload / "Simplicitor.exe"))
    monkeypatch.setattr(file_utils.sys, "frozen", False, raising=False)
    monkeypatch.setattr(file_utils, "__file__", str(payload / "app/utils/file_utils.py"))
    monkeypatch.chdir(tmp_path)
    assert file_utils.resource_path("assets/icons/simplicitor.ico") == icon
    assert file_utils.resource_path("assets/icons/simplicitor.ico").read_bytes() == b"icon"


def test_same_path_sees_dots_letter_case_and_links(tmp_path: Path) -> None:
    original, other = tmp_path / "one.docx", tmp_path / "two.docx"
    original.write_bytes(b"same bytes")
    other.write_bytes(b"same bytes")
    assert same_path(original, tmp_path / "sub" / ".." / "one.docx")
    assert same_path(original, Path(str(original).upper()))
    os.link(original, tmp_path / "alias.docx")
    assert same_path(tmp_path / "alias.docx", original)
    assert not same_path(original, other) and not same_path(original, tmp_path / "absent.docx")


def test_sanitize_removes_special_chars() -> None:
    assert sanitize_filename("Hello, World!") == "Hello_World"


def test_sanitize_replaces_spaces_with_underscores() -> None:
    assert sanitize_filename("my document name") == "my_document_name"


def test_sanitize_truncates_to_max_length() -> None:
    result = sanitize_filename("a" * 100, max_length=40)
    assert len(result) <= 40


def test_sanitize_empty_string_returns_document() -> None:
    assert sanitize_filename("") == "document"


def test_sanitize_only_special_chars_returns_document() -> None:
    assert sanitize_filename("!@#$%^&*()") == "document"


def test_sanitize_preserves_alphanumeric() -> None:
    result = sanitize_filename("report2024")
    assert result == "report2024"


def test_ensure_dir_creates_nested_dirs(tmp_path: Path) -> None:
    target = tmp_path / "a" / "b" / "c"
    result = ensure_dir(target)
    assert result.is_dir()
    assert result == target


def test_ensure_dir_accepts_string(tmp_path: Path) -> None:
    target = str(tmp_path / "new_dir")
    result = ensure_dir(target)
    assert result.is_dir()


def test_ensure_dir_idempotent(tmp_path: Path) -> None:
    ensure_dir(tmp_path / "existing")
    ensure_dir(tmp_path / "existing")  # must not raise
