"""Work folders of the removed AI extraction go after a day; nothing else in there is touched."""
from datetime import datetime, timedelta, timezone
import json

import pytest

from app.utils.old_jobs import remove_old_jobs

NOW = datetime(2026, 12, 25, 12, tzinfo=timezone.utc)


def job(app_data, number, age, marker=None):
    """A folder as versions 2.0.0 to 2.5.1 made it, with a candidate workbook inside."""
    folder = app_data / "extraction-jobs" / f"job-{number:032x}"
    folder.mkdir(parents=True)
    (folder / "candidate.xlsx").write_bytes(b"text of a document")
    (folder / ".simplicitor-job.json").write_text(marker or json.dumps(
        {"job_id": folder.name, "created_at": (NOW - age).isoformat()}), encoding="utf-8")
    return folder


def test_only_folders_older_than_a_day_go(tmp_path):
    old, boundary, fresh = (job(tmp_path, i, age) for i, age in enumerate(
        (timedelta(hours=24, seconds=1), timedelta(hours=24), timedelta(hours=23))))
    assert remove_old_jobs(tmp_path, NOW) == 1
    assert not old.exists() and boundary.exists() and fresh.exists()


@pytest.mark.parametrize("marker", ["not json", "[]", '{"job_id": "wrong", "created_at": "2020-01-01T00:00:00+00:00"}',
                                    '{"job_id": "job-00000000000000000000000000000001", "created_at": "2020-01-01"}'])
def test_a_folder_that_is_not_surely_ours_stays(tmp_path, marker):
    folder = job(tmp_path, 1, timedelta(days=90), marker)
    assert remove_old_jobs(tmp_path, NOW) == 0 and folder.exists()


def test_other_files_and_folders_stay(tmp_path):
    root = tmp_path / "extraction-jobs"
    for name in ("job-other", "job-" + "0" * 32):
        (root / name).mkdir(parents=True)
        (root / name / "keep.txt").write_text("keep")
    # Even a marker that fits does not make a folder with another name ours.
    (root / "job-other" / ".simplicitor-job.json").write_text(
        '{"job_id": "job-other", "created_at": "2020-01-01T00:00:00+00:00"}')
    (root / "notes.txt").write_text("keep")
    (tmp_path / "settings.json").write_text("{}")
    assert remove_old_jobs(tmp_path) == 0
    assert len(list(root.iterdir())) == 3 and (tmp_path / "settings.json").exists()


def test_nothing_to_do_without_the_folder(tmp_path):
    assert remove_old_jobs(tmp_path) == 0 and not list(tmp_path.iterdir())


def test_the_window_clears_them_at_the_start(qtbot, isolated_profile, monkeypatch):
    from app import main_window
    seen = []
    monkeypatch.setattr(main_window, "remove_old_jobs", seen.append)
    window = main_window.MainWindow(isolated_profile)
    qtbot.addWidget(window)
    assert seen == [main_window.get_app_data_dir()]


def test_a_folder_that_cannot_go_is_reported(qtbot, isolated_profile, monkeypatch):
    from app import main_window

    def refuse(_folder):
        raise PermissionError("in use")
    monkeypatch.setattr(main_window, "remove_old_jobs", refuse)
    window = main_window.MainWindow(isolated_profile)
    qtbot.addWidget(window)
    assert "temporary jobs could not be removed" in window._create_screen._status.text()
