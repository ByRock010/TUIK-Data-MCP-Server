"""Durable admission counters for the institutional worker."""

import os
import sqlite3
import stat
from pathlib import Path


class QuotaUnavailable(Exception):
    """The worker cannot safely account for the request."""


class QuotaLedger:
    def __init__(self, path: Path):
        if path.is_symlink():
            raise OSError("Hosted quota storage must be a private regular file")
        fd = os.open(path, os.O_CREAT | os.O_RDWR | getattr(os, "O_NOFOLLOW", 0), 0o600)
        try:
            info = os.fstat(fd)
            if not stat.S_ISREG(info.st_mode) or (
                os.name == "posix"
                and (info.st_uid != os.getuid() or stat.S_IMODE(info.st_mode) & 0o077)
            ):
                raise OSError("Hosted quota storage must be a private regular file")
        finally:
            os.close(fd)

        self.db = sqlite3.connect(path, timeout=0.05)
        try:
            self.db.execute(
                """CREATE TABLE IF NOT EXISTS quota (
                    kind TEXT NOT NULL, scope TEXT NOT NULL, period TEXT NOT NULL,
                    window INTEGER NOT NULL, used INTEGER NOT NULL CHECK (used >= 0),
                    PRIMARY KEY (kind, scope, period)
                )"""
            )
        except sqlite3.Error:
            self.db.close()
            raise OSError("Could not initialize hosted quota storage") from None

    def close(self) -> None:
        self.db.close()

    def charge(self, kind: str, limits: tuple[tuple[str, str, int, int], ...]) -> bool:
        """Apply all matching limits in a single transaction or charge none."""
        try:
            with self.db:
                self.db.execute("BEGIN IMMEDIATE")
                for period, window in {(period, window) for _, period, window, _ in limits}:
                    self.db.execute(
                        "DELETE FROM quota WHERE period = ? AND window < ?", (period, window)
                    )
                for scope, period, window, cap in limits:
                    updated = self.db.execute(
                        """INSERT INTO quota (kind, scope, period, window, used)
                           VALUES (?, ?, ?, ?, 1)
                           ON CONFLICT (kind, scope, period) DO UPDATE SET
                               used = quota.used + 1
                           WHERE quota.window = excluded.window AND quota.used < ?""",
                        (kind, scope, period, window, cap),
                    )
                    if updated.rowcount != 1:
                        self.db.rollback()
                        return False
        except sqlite3.Error as exc:
            raise QuotaUnavailable from exc
        return True
