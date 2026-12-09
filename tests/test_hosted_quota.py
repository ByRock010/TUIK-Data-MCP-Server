import os
import sqlite3

import pytest

from tuik_mcp.hosted_quota import QuotaLedger


def test_reopen_keeps_shared_counters_and_failed_admission_is_atomic(tmp_path):
    path = tmp_path / "quota.sqlite3"
    ledger = QuotaLedger(path)
    try:
        assert ledger.charge("request", (("alice", "day", 1, 1), ("", "minute", 1, 1)))
    finally:
        ledger.close()

    ledger = QuotaLedger(path)
    try:
        assert not ledger.charge("request", (("bob", "day", 1, 1), ("", "minute", 1, 1)))
        assert ledger.charge("request", (("bob", "day", 1, 1), ("", "minute", 2, 1)))
        assert not ledger.charge("request", (("alice", "day", 1, 1),))
        assert ledger.charge("parse", (("alice", "day", 1, 1),))
        assert not ledger.charge("request", (("bob", "minute", 1, 1), ("", "minute", 1, 1)))
        assert ledger.charge("request", (("carol", "day", 2, 1),))
    finally:
        ledger.close()

    with sqlite3.connect(path) as reader:
        assert reader.execute(
            "SELECT count(*) FROM quota WHERE period='day' AND window=1"
        ).fetchone() == (0,)


@pytest.mark.skipif(os.name != "posix", reason="Unix file modes")
def test_quota_ledger_refuses_an_exposed_existing_file(tmp_path):
    path = tmp_path / "quota.sqlite3"
    path.touch(mode=0o644)
    with pytest.raises(OSError, match="private regular file"):
        QuotaLedger(path)
