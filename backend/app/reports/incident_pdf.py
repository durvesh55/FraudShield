"""Investigation report (PDF)."""

from __future__ import annotations

import io
from datetime import datetime
from typing import Any
from xml.sax.saxutils import escape
from zoneinfo import ZoneInfo

from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle
from reportlab.lib.units import mm
from reportlab.pdfgen.canvas import Canvas
from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

from app.detection.rules.catalog import SPECS, format_money
from app.schemas.cases import IncidentDetail, LinkedEvent, TimelineEntry
from app.schemas.identity import OrganizationOut

INK, MUTED, LINE = colors.HexColor("#0F172A"), colors.HexColor("#475569"), colors.HexColor("#E2E8F0")
ACCENT, TINT = colors.HexColor("#0E7490"), colors.HexColor("#F1F5F9")
SEVERITY = {"CRITICAL": "#DC2626", "HIGH": "#C2410C", "MEDIUM": "#B45309", "LOW": "#047857"}
WIDTH = A4[0] - 36 * mm

BODY = ParagraphStyle("body", fontName="Helvetica", fontSize=9, leading=13, textColor=INK, splitLongWords=1)
SMALL = ParagraphStyle("small", parent=BODY, fontSize=7.5, leading=10)
MONO = ParagraphStyle("mono", parent=SMALL, fontName="Courier", fontSize=6.5, wordWrap="CJK")
HEAD = ParagraphStyle("head", parent=SMALL, fontName="Helvetica-Bold", textColor=MUTED)
H1 = ParagraphStyle("h1", parent=BODY, fontName="Helvetica-Bold", fontSize=17, leading=22)
H2 = ParagraphStyle("h2", parent=BODY, fontName="Helvetica-Bold", fontSize=11, leading=15, spaceBefore=12,
                    spaceAfter=5, textColor=ACCENT, keepWithNext=1)


def _p(text: Any, style: ParagraphStyle = SMALL) -> Paragraph:
    """User text is escaped, so markup in a note or filename can never alter the report."""
    clean = "—" if text in (None, "") else str(text)
    clean = clean.replace("→", "to").replace("₹", "INR ")
    clean = clean.encode("cp1252", "replace").decode("cp1252")  # the built-in fonts cover Latin text only
    return Paragraph(escape(clean).replace("\n", "<br/>"), style)


def _label(value: str | None) -> str:
    return (value or "—").replace("_", " ").capitalize()


def _table(header: list[str], rows: list[list[Any]], widths: list[float]) -> Table:
    scale = WIDTH / sum(widths)
    data = [[_p(h, HEAD) for h in header]] + [[c if isinstance(c, Paragraph) else _p(c) for c in r] for r in rows]
    t = Table(data, colWidths=[w * scale for w in widths], repeatRows=1)
    t.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (-1, 0), TINT), ("LINEBELOW", (0, 0), (-1, -1), 0.4, LINE),
        ("VALIGN", (0, 0), (-1, -1), "TOP"), ("TOPPADDING", (0, 0), (-1, -1), 4),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 4), ("LEFTPADDING", (0, 0), (-1, -1), 5),
        ("RIGHTPADDING", (0, 0), (-1, -1), 5)]))
    return t


def _facts(pairs: list[tuple[str, Any]]) -> Table:
    cells = [[_p(k, HEAD), _p(v, BODY)] for k, v in pairs]
    if len(cells) % 2:
        cells.append(["", ""])
    rows = [cells[i] + cells[i + 1] for i in range(0, len(cells), 2)]
    t = Table(rows, colWidths=[WIDTH * w for w in (0.16, 0.34, 0.16, 0.34)])
    t.setStyle(TableStyle([("VALIGN", (0, 0), (-1, -1), "TOP"), ("LINEBELOW", (0, 0), (-1, -1), 0.4, LINE),
                           ("LEFTPADDING", (0, 0), (-1, -1), 0), ("TOPPADDING", (0, 0), (-1, -1), 4),
                           ("BOTTOMPADDING", (0, 0), (-1, -1), 4)]))
    return t


class _NumberedCanvas(Canvas):
    """Adds 'Page x of y', which needs the total page count."""

    footer = ""

    def __init__(self, *args, **kwargs) -> None:
        super().__init__(*args, **kwargs)
        self._pages: list[dict[str, Any]] = []

    def showPage(self) -> None:
        self._pages.append(dict(self.__dict__))
        self._startPage()

    def save(self) -> None:
        total = len(self._pages)
        for n, state in enumerate(self._pages, 1):
            self.__dict__.update(state)
            self.setFont("Helvetica", 7)
            self.setFillColor(MUTED)
            self.drawString(18 * mm, 10 * mm, self.footer)
            self.drawRightString(A4[0] - 18 * mm, 10 * mm, f"Page {n} of {total}")
            super().showPage()
        super().save()


def render(org: OrganizationOut, i: IncidentDetail, events: list[LinkedEvent], timeline: list[TimelineEntry],
           generated_by: str, now: datetime) -> bytes:
    zone = ZoneInfo(org.timezone)

    def when(t: datetime | None) -> str:
        return t.astimezone(zone).strftime("%d %b %Y, %H:%M:%S") if t else "—"

    top = max(i.alerts, key=lambda a: a.risk_score, default=None)
    story: list[Any] = [
        _p("FRAUDSHIELD  |  INVESTIGATION REPORT", ParagraphStyle("k", parent=HEAD, textColor=ACCENT)),
        _p(f"{i.reference}: {i.title}", H1), Spacer(1, 6),
        _facts([("Organization", org.name), ("Status", _label(i.status)),
                ("Priority", _label(i.priority)), ("Assigned to", i.assignee.full_name if i.assignee else None),
                ("Highest severity", _label(top.severity.lower()) if top else None),
                ("Highest risk score", f"{top.risk_score} / 100" if top else None),
                ("Opened", when(i.created_at)), ("Resolved", when(i.resolved_at)),
                ("Report generated", f"{when(now)} ({org.timezone})"), ("Generated by", generated_by)])]
    if any(a.is_simulated for a in i.alerts):
        story += [Spacer(1, 6), _p("SIMULATED DATA: the banking events in this report were generated by the "
                                   "FraudShield simulator and do not describe real customers or transactions.",
                                   ParagraphStyle("sim", parent=SMALL, textColor=colors.HexColor("#B45309")))]
    if i.description:
        story += [_p("Description", H2), _p(i.description, BODY)]
    story.append(_p("Resolution", H2))
    if i.resolution:
        story += [_p(_label(i.resolution), ParagraphStyle("b", parent=BODY, fontName="Helvetica-Bold")),
                  _p(i.resolution_summary, BODY)]
    else:
        story.append(_p("This investigation has not been resolved.", BODY))

    story.append(_p("Alerts", H2))
    if i.alerts:
        story.append(_table(["Alert", "Severity", "Score", "Account", "Triggered rules"], [
            [f"{a.reference}: {a.title}",
             _p(_label(a.severity.lower()), ParagraphStyle("s", parent=SMALL, fontName="Helvetica-Bold",
                                                           textColor=colors.HexColor(SEVERITY[a.severity]))),
             a.risk_score, f"{a.holder_name} ({a.account_ref})",
             ", ".join(f"{c} {SPECS[c].name}" for c in a.triggered_rules)] for a in i.alerts], [28, 12, 8, 24, 40]))
        story.append(_p("Risk scores are triage indicators from detection rules. They are not probabilities of fraud.",
                        ParagraphStyle("n", parent=SMALL, textColor=MUTED, spaceBefore=4)))
    else:
        story.append(_p("No alerts are linked.", BODY))

    txns = [e for e in events if e.transaction]
    if txns:
        story += [_p("Transactions", H2), _table(
            ["Time", "Amount", "Beneficiary", "Channel", "Score", "Why it was flagged"], [
                [when(e.occurred_at), format_money(float(e.transaction.amount), e.transaction.currency),
                 e.transaction.beneficiary_name, e.transaction.channel, e.transaction.risk_score,
                 "\n".join(f"{h.rule_code} (+{h.contribution:g}): {h.explanation}" for h in e.assessment.hits)
                 if e.assessment else None] for e in txns], [19, 17, 17, 10, 7, 45])]
    auths = [e for e in events if e.auth_event]
    if auths:
        story += [_p("Authentication history", H2), _table(
            ["Time", "Event", "Outcome", "IP address", "Device"], [
                [when(e.occurred_at), _label(e.auth_event.event_type), _label(e.auth_event.outcome),
                 e.auth_event.ip_address, e.auth_event.device_id] for e in auths], [22, 20, 12, 18, 22])]
    if i.notes:
        story += [_p("Analyst notes", H2), _table(["Time", "Analyst", "Note"], [
            [when(n.created_at), n.author.full_name if n.author else None, n.body] for n in i.notes], [18, 16, 66])]
    if i.evidence:
        story += [_p("Evidence", H2), _table(["File", "Size", "Uploaded", "By", "Integrity", "SHA-256"], [
            [e.original_filename, f"{e.size_bytes / 1024:,.1f} KB", when(e.created_at),
             e.uploader.full_name if e.uploader else None, _label(e.verification_status), _p(e.sha256, MONO)]
            for e in i.evidence], [24, 10, 17, 14, 11, 36])]
    story += [_p("Timeline", H2), _table(["Time", "Event", "Detail", "Who"], [
        [when(t.at), t.title, t.detail, t.actor] for t in timeline], [18, 28, 38, 20])]

    footer = f"{i.reference}  |  Confidential  |  {org.name}".encode("cp1252", "replace").decode("cp1252")
    canvas_type = type("ReportCanvas", (_NumberedCanvas,), {"footer": footer})
    buf = io.BytesIO()
    SimpleDocTemplate(buf, pagesize=A4, leftMargin=18 * mm, rightMargin=18 * mm, topMargin=16 * mm,
                      bottomMargin=18 * mm, title=f"{i.reference} investigation report", author="FraudShield"
                      ).build(story, canvasmaker=canvas_type)
    return buf.getvalue()
