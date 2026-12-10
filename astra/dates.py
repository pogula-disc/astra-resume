"""Group exports by the submitting computer's local calendar date, preserving batch identity."""
from datetime import date
import re
import time

LEGACY = re.compile(r"(\d{4}-\d{2}-\d{2})_(\d{6}_[0-9a-f]{8})")


def new_folder(created, key):
    return time.strftime("%Y-%m-%d/%H%M%S", time.localtime(created)) + "_" + key[:8]


def organize(db, exports):
    """Move only known legacy directories. Never merge, overwrite or delete contents."""
    skipped = []
    for key, folder in db.execute("SELECT id,folder FROM batches").fetchall():
        match = LEGACY.fullmatch(folder)
        if not match:
            continue
        day, label = match.groups()
        old, parent = exports / folder, exports / day
        target = parent / label
        try:
            date.fromisoformat(day)
            if old.is_symlink() or parent.is_symlink() or target.is_symlink():
                raise ValueError("Symlink")
            parent.mkdir(mode=0o700, exist_ok=True)
            if old.exists():
                if target.exists() or not old.is_dir():
                    raise ValueError("Conflicting folder")
                old.rename(target)
            elif target.exists() and not target.is_dir():
                raise ValueError("Conflicting file")
            # Also repairs a restart after the rename but before the database update.
            with db:
                db.execute("UPDATE batches SET folder=? WHERE id=?", (day+"/"+label, key))
        except (ValueError, OSError):
            skipped.append(folder)
    return skipped
