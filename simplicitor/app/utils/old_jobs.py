"""Delete work folders that the AI extraction of 2.0.0 to 2.5.1 may have left behind.

They can hold text from documents. Nothing creates them any more, so this only clears up
after an update.
"""
from datetime import datetime, timedelta, timezone
import json
from pathlib import Path
import re
import shutil

_ROOT = "extraction-jobs"
_MARKER = ".simplicitor-job.json"
_JOB_NAME = re.compile(r"job-[0-9a-f]{32}\Z")
_RETENTION = timedelta(hours=24)  # An older version can still be open and working in one.


def _created_at(job_dir: Path) -> datetime | None:
    """When the app made this folder, or None when it is not surely one of its own."""
    marker = job_dir / _MARKER
    if (not _JOB_NAME.fullmatch(job_dir.name) or job_dir.is_symlink() or not job_dir.is_dir()
            or marker.is_symlink()):
        return None
    try:
        data = json.loads(marker.read_text(encoding="utf-8"))
        created = datetime.fromisoformat(data["created_at"])
        return created if data["job_id"] == job_dir.name and created.tzinfo is not None else None
    except (OSError, ValueError, KeyError, TypeError):
        return None


def remove_old_jobs(app_data: Path, now: datetime | None = None) -> int:
    """Remove the app's own work folders older than a day; everything else stays."""
    root = Path(app_data) / _ROOT
    if not root.is_dir() or root.is_symlink():
        return 0
    cutoff = (now or datetime.now(timezone.utc)) - _RETENTION
    old = [job for job in root.iterdir() if (created := _created_at(job)) is not None and created < cutoff]
    for job in old:
        shutil.rmtree(job)
    return len(old)
