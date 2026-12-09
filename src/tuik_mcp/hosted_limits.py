"""Admission limits for the public and institutional HTTP workers."""

import hashlib
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from time import monotonic

from tuik_mcp.hosted_quota import QuotaLedger, QuotaUnavailable


@dataclass
class Counter:
    window: object = None
    used: int = 0

    def available(self, window, cap: int) -> bool:
        if self.window != window:
            self.window = window
            self.used = 0
        return self.used < cap


@dataclass
class RequestBudget:
    minute: Counter = field(default_factory=Counter)
    day: Counter = field(default_factory=Counter)
    month: Counter = field(default_factory=Counter)


class Admission:
    def __init__(self, issuer: str):
        self.issuer = issuer
        self.ledger: QuotaLedger | None = None
        self.introspections = 0
        self.in_flight: set[str] = set()
        self.ips: dict[str, int] = {}
        self.ip_minute = None

    def failed_auth(self, ip: str) -> bool:
        minute = int(monotonic()) // 60
        if minute != self.ip_minute:
            self.ips.clear()
            self.ip_minute = minute
        if len(self.ips) >= 256 and ip not in self.ips:
            return False
        used = self.ips.get(ip, 0)
        if used >= 30:
            return False
        self.ips[ip] = used + 1
        return True

    def open(self, path: Path) -> None:
        self.ledger = QuotaLedger(path)

    def close(self) -> None:
        if self.ledger is not None:
            self.ledger.close()
            self.ledger = None

    def caller_key(self, caller: str) -> str:
        return hashlib.sha256(f"{self.issuer}\0{caller}".encode()).hexdigest()

    def charge(self, kind: str, limits: tuple[tuple[str, str, int, int], ...]) -> bool:
        if self.ledger is None:
            raise QuotaUnavailable
        return self.ledger.charge(kind, limits)

    def request(self, caller: str) -> bool:
        now = datetime.now(UTC)
        minute = int(now.timestamp()) // 60
        day = now.date().toordinal()
        month = now.year * 12 + now.month
        scope = self.caller_key(caller)
        return self.charge(
            "request",
            (
                (scope, "minute", minute, 10),
                (scope, "day", day, 60),
                ("", "minute", minute, 60),
                ("", "day", day, 500),
                ("", "month", month, 10_000),
            ),
        )

    def reserve_parse(self, caller: str) -> bool:
        # Charge the expanded 32 MiB bound when cache/expansion is unknown.
        today = datetime.now(UTC).date().toordinal()
        return self.charge(
            "parse", ((self.caller_key(caller), "day", today, 2), ("", "day", today, 8))
        )

    def start_call(self, caller: str) -> bool:
        if len(self.in_flight) >= 4 or caller in self.in_flight:
            return False
        self.in_flight.add(caller)
        return True
