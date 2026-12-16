"""Deterministic, evidence-backed sentences in Turkish and English (#91).

A template writes the sentence and its claim bindings together; the report
service then runs the same claim checks as on host narrative, so a template can
never state more than its evidence.
"""

from datetime import UTC, datetime
from decimal import Decimal

from tuik_mcp.models.report import ClaimBinding, Evidence

from .numbers import display

TEXT = {
    "tr": {
        "headings": {
            "summary": "Özet",
            "findings": "Bulgular",
            "table": "Tablo",
            "chart": "Grafik",
            "methods": "Yöntem",
            "limitations": "Sınırlılıklar",
            "sources": "Kaynaklar",
        },
        "columns": ["Gösterge", "Dönem", "Değer", "Durum", "Kanıt"],
        "unknown": "bilinmiyor",
        "derived": (
            "Türetilmiş değerler tuik-mcp tarafından listelenen gözlemlerden hesaplanmıştır; "
            "TÜİK tarafından yayımlanmamıştır."
        ),
        "rounding": (
            "Bölmeler yarıya-çift kuralıyla 10 ondalık basamağa, gösterilen değerler "
            "belirtilen basamağa yuvarlanır."
        ),
        "normalized": (
            "Değerler incelenmiş TÜİK kaynak tariflerinin normalize gözlemlerinden "
            "(tuik.observation/1) okunur; eksik dönemler doldurulmaz."
        ),
        "unverified": "DOĞRULANMAMIŞ TASLAK",
        "missing": "değer yok",
    },
    "en": {
        "headings": {
            "summary": "Summary",
            "findings": "Findings",
            "table": "Table",
            "chart": "Chart",
            "methods": "Methods",
            "limitations": "Limitations",
            "sources": "Sources",
        },
        "columns": ["Indicator", "Period", "Value", "Status", "Evidence"],
        "unknown": "unknown",
        "derived": (
            "Derived values are computed by tuik-mcp from the listed observations; TÜİK did "
            "not publish them."
        ),
        "rounding": (
            "Divisions round half-to-even to 10 decimal places; displayed values round to "
            "the stated decimals."
        ),
        "normalized": (
            "Values are normalized observations (tuik.observation/1) of reviewed TÜİK "
            "source recipes; missing periods are never filled."
        ),
        "unverified": "UNVERIFIED DRAFT",
        "missing": "no value",
    },
}


STATUS = {
    "tr": {"valid": "geçerli", "missing": "eksik", "undefined": "tanımsız"},
    "en": {"valid": "valid", "missing": "missing", "undefined": "undefined"},
}


def status_label(status: str, language: str) -> str:
    """Reader-facing evidence status; report.json keeps the machine value."""
    return STATUS[language].get(status, status)


def short_id(value: str | None, limit: int = 24) -> str:
    """An evidence ID short enough for a table cell; the full ID stays in the data files.

    Long IDs keep their start and their distinguishing end (record number, period or
    extremum); only the middle of the digest is elided."""
    if not value or len(value) <= limit:
        return value or ""
    head = limit * 2 // 3
    return value[:head] + "…" + value[-(limit - head - 1) :]


def moment(value: datetime) -> str:
    """A retrieval time for readers: minutes in UTC, never microseconds."""
    return value.astimezone(UTC).strftime("%Y-%m-%d %H:%M UTC")


def span(first: datetime, last: datetime) -> str:
    """A retrieval window in minutes, with seconds only when they tell the ends apart."""
    if first == last:
        return moment(first)
    start, end = moment(first), moment(last)
    if start != end:
        return f"{start} – {end}"
    first, last = first.astimezone(UTC), last.astimezone(UTC)
    return f"{first:%Y-%m-%d %H:%M:%S} – {last:%H:%M:%S} UTC"


def release(value: str | None) -> str | None:
    """A published release time as TÜİK states it (local time), without seconds."""
    if not value:
        return value
    day, _, time = value.partition("T")
    time = time[:5]
    return day if time in ("", "00:00") else f"{day} {time}"


def shown(evidence: Evidence, value: Decimal, language: str) -> str:
    return display(value, evidence.decimals, evidence.unit, language)


def sentence(evidence: Evidence, language: str) -> tuple[str, list[ClaimBinding]]:
    """One sentence and its bindings for a valid evidence value."""
    value = Decimal(evidence.value)
    label = evidence.label
    period = evidence.period
    tr = language == "tr"
    if evidence.kind == "calculation" and evidence.measure.type == "change":
        magnitude = shown(evidence, abs(value), language)
        reference = evidence.reference_period
        if value == 0:
            quote = shown(evidence, value, language)
            text = (
                f"{label}, {period} döneminde {reference} dönemine göre değişmedi ({quote})."
                if tr
                else f"{label} was unchanged in {period} compared with {reference} ({quote})."
            )
        elif tr:
            verb = "arttı" if value > 0 else "azaldı"
            quote = magnitude
            text = f"{label}, {period} döneminde {reference} dönemine göre {quote} {verb}."
        else:
            verb = "increased" if value > 0 else "decreased"
            quote = magnitude
            text = f"{label} {verb} by {quote} in {period} compared with {reference}."
        return text, [ClaimBinding(evidence=evidence.key, quote=quote)]
    quote = shown(evidence, value, language)
    if evidence.kind == "calculation" and evidence.periods:
        listed = ", ".join(evidence.periods[:3])
        more = (
            (" ve diğer dönemlerde" if tr else " and other periods")
            if len(evidence.periods) > 3
            else ""
        )
        if tr:
            extreme = "en yüksek" if evidence.id.endswith(":max") else "en düşük"
            text = (
                f"{evidence.period_from} ile {evidence.period_to} arasında {label} "
                f"{extreme} değeri {quote} ile {listed}{more} döneminde aldı."
            )
        else:
            extreme = "highest" if evidence.id.endswith(":max") else "lowest"
            text = (
                f"Between {evidence.period_from} and {evidence.period_to}, {label} was "
                f"{extreme} at {quote} in {listed}{more}."
            )
        return text, [ClaimBinding(evidence=evidence.key, quote=quote)]
    text = (
        f"{label}, {period} döneminde {quote} oldu." if tr else f"{label} was {quote} in {period}."
    )
    return text, [ClaimBinding(evidence=evidence.key, quote=quote)]


def finding_text(items: list[Evidence], language: str) -> tuple[str, list[ClaimBinding]]:
    """Sentences for every entry; one without a value says so, and the reason is a limitation."""
    parts, claims = [], []
    for evidence in items:
        if evidence.status != "valid":
            when = evidence.period or f"{evidence.period_from}–{evidence.period_to}"
            parts.append(f"{evidence.label}: {when}, {TEXT[language]['missing']}.")
            continue
        text, bound = sentence(evidence, language)
        parts.append(text)
        claims.extend(bound)
    return " ".join(parts), claims
