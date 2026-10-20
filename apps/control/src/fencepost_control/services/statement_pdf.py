"""The PDF of one pay-per-crawl statement (operator × month), rendered server-side.

fpdf2 (pure Python, no system libraries) with the PDF core font Helvetica, so
the file renders identically everywhere and needs no font files. Core fonts
are Latin-1: every dynamic string goes through :func:`_latin1` (paths and
crawler-sent values may hold anything).

The PDF prints the summary, the line items, the informational commission,
what was not billable and the first :data:`~crawl_statements.PDF_RECEIPTS`
receipts; the CSV export carries every receipt. Both name the same SHA-256
digest over the receipt ids, so the PDF attests to the CSV it belongs to.
"""

from datetime import datetime
from typing import Any

from fpdf import FPDF

TEXTS: dict[str, dict[str, str]] = {
    "en": {
        "title": "Pay-per-crawl statement",
        "beta": "Beta - settlement is not live. No money has moved. This statement records "
        "what would be billed under your pay-per-crawl prices; it is not an invoice.",
        "demo": "DEMO DATA - no ClickHouse is configured; these are not real requests.",
        "site": "Site",
        "operator": "Crawler operator",
        "period": "Period (UTC)",
        "generated": "Generated",
        "inProgress": "month in progress - figures will still change",
        "summary": "{operator} requested {n} pages from you in {month} at {price} = {amount}.",
        "summaryMulti": "{operator} requested {n} pages from you in {month} for {amount} in total.",
        "summaryNone": "{operator} made no billable requests to you in {month}.",
        "crawler": "Crawler",
        "price": "Price / request",
        "requests": "Requests",
        "amount": "Amount",
        "gross": "Gross amount",
        "commission": "Fencepost commission ({pct} %) - would apply once settlement is live",
        "net": "Net to you",
        "notBillable": "Not billable (reported separately)",
        "unsigned": "Charged but not signed with Web Bot Auth (verified by IP range only)",
        "unverified": "Claimed this operator but could not be verified",
        "declined": "Answered with HTTP 402, price not accepted",
        "monitor": "Would have been charged (monitor mode)",
        "receipts": "Receipts",
        "receiptCount": "Billable receipts: {n}",
        "digest": "SHA-256 over the receipt_id column of the CSV export (one id per line, "
        "in file order, each followed by a newline):",
        "receiptsShown": "First {shown} of {n} receipts. The CSV export lists all of them.",
        "time": "Time (UTC)",
        "receipt": "Receipt",
        "path": "Path",
        "page": "Page {n}",
        "none": "No billable receipts in this period.",
    },
    "de": {
        "title": "Pay-per-Crawl-Aufstellung",
        "beta": "Beta - die Abrechnung ist noch nicht live. Es ist kein Geld geflossen. Diese "
        "Aufstellung zeigt, was nach Ihren Pay-per-Crawl-Preisen abgerechnet würde; sie "
        "ist keine Rechnung.",
        "demo": "DEMO-DATEN - kein ClickHouse konfiguriert; das sind keine echten Anfragen.",
        "site": "Website",
        "operator": "Crawler-Betreiber",
        "period": "Zeitraum (UTC)",
        "generated": "Erstellt",
        "inProgress": "laufender Monat - die Zahlen ändern sich noch",
        "summary": "{operator} hat im {month} {n} Seiten bei Ihnen abgerufen, zu je {price} "
        "= {amount}.",
        "summaryMulti": "{operator} hat im {month} {n} Seiten bei Ihnen abgerufen, insgesamt "
        "{amount}.",
        "summaryNone": "{operator} hat im {month} keine abrechenbaren Anfragen gestellt.",
        "crawler": "Crawler",
        "price": "Preis / Anfrage",
        "requests": "Anfragen",
        "amount": "Betrag",
        "gross": "Bruttobetrag",
        "commission": "Fencepost-Provision ({pct} %) - fällt erst mit Live-Abrechnung an",
        "net": "Netto für Sie",
        "notBillable": "Nicht abrechenbar (separat ausgewiesen)",
        "unsigned": "Berechnet, aber nicht per Web Bot Auth signiert (nur per IP-Bereich "
        "verifiziert)",
        "unverified": "Gab sich als dieser Betreiber aus, nicht verifizierbar",
        "declined": "Mit HTTP 402 beantwortet, Preis nicht akzeptiert",
        "monitor": "Wäre berechnet worden (Monitor-Modus)",
        "receipts": "Belege",
        "receiptCount": "Abrechenbare Belege: {n}",
        "digest": "SHA-256 über die Spalte receipt_id des CSV-Exports (eine ID pro Zeile, in "
        "Dateireihenfolge, jeweils mit Zeilenumbruch):",
        "receiptsShown": "Die ersten {shown} von {n} Belegen. Der CSV-Export enthält alle.",
        "time": "Zeit (UTC)",
        "receipt": "Beleg",
        "path": "Pfad",
        "page": "Seite {n}",
        "none": "Keine abrechenbaren Belege in diesem Zeitraum.",
    },
}

MONTHS = {
    "en": ["January", "February", "March", "April", "May", "June", "July", "August",
           "September", "October", "November", "December"],
    "de": ["Januar", "Februar", "März", "April", "Mai", "Juni", "Juli", "August",
           "September", "Oktober", "November", "Dezember"],
}


def _latin1(value: Any) -> str:
    return str(value).encode("latin-1", "replace").decode("latin-1")


def fmt_int(n: int, lang: str) -> str:
    s = f"{n:,}"
    return s.replace(",", ".") if lang == "de" else s


def fmt_usd(micros: int, lang: str) -> str:
    """Exact amounts: "$82.40", "$0.006" — never rounded away below a cent."""
    neg = micros < 0
    whole, frac = divmod(abs(micros), 1_000_000)
    digits = f"{frac:06d}".rstrip("0").ljust(2, "0")
    if lang == "de":
        out = f"{fmt_int(whole, lang)},{digits} $"
    else:
        out = f"${fmt_int(whole, lang)}.{digits}"
    return "-" + out if neg else out


def month_label(month: str, lang: str) -> str:
    return f"{MONTHS[lang][int(month[5:7]) - 1]} {month[:4]}"


class _Doc(FPDF):
    def __init__(self, texts: dict[str, str], footer_note: str):
        super().__init__(format="A4", unit="mm")
        self._t = texts
        self._note = footer_note
        self.set_auto_page_break(auto=True, margin=18)
        self.set_margins(18, 16, 18)

    def footer(self):
        self.set_y(-14)
        self.set_font("Helvetica", size=7)
        self.set_text_color(110, 110, 110)
        self.cell(0, 4, _latin1(self._note), align="L")
        self.set_x(self.l_margin)
        self.cell(0, 4, _latin1(self._t["page"].format(n=self.page_no())), align="R")


def render_statement_pdf(
    *,
    statements: dict[str, Any],
    operator: dict[str, Any],
    receipts: list[dict[str, Any]],
    receipt_count: int,
    digest: str,
    site_name: str,
    site_id: str,
    generated_at: datetime,
    lang: str = "en",
) -> bytes:
    lang = lang if lang in TEXTS else "en"
    t = TEXTS[lang]
    month = month_label(statements["month"], lang)
    demo = bool(statements.get("demo"))
    pdf = _Doc(t, f"Fencepost - {t['title']} - {operator['name']} - {month}")
    pdf.set_title(_latin1(f"{t['title']} - {operator['name']} - {month}"))
    pdf.set_author("Fencepost")
    pdf.set_creator("Fencepost control plane")
    pdf.add_page()
    width = pdf.w - pdf.l_margin - pdf.r_margin

    def text(s: str, size: float = 9, style: str = "", color=(20, 20, 20), h: float = 4.6):
        pdf.set_font("Helvetica", style=style, size=size)
        pdf.set_text_color(*color)
        pdf.multi_cell(width, h, _latin1(s), new_x="LMARGIN", new_y="NEXT")

    def row(cells: list[tuple[str, float, str]], style: str = "", size: float = 8.5,
            fill: bool = False):
        pdf.set_font("Helvetica", style=style, size=size)
        pdf.set_text_color(20, 20, 20)
        if fill:
            pdf.set_fill_color(238, 238, 238)
        for value, w, align in cells:
            pdf.cell(w * width, 5.6, _latin1(value), align=align, fill=fill)
        pdf.ln(5.6)

    text(t["title"], size=16, style="B", h=8)
    if demo:
        text(t["demo"], size=10, style="B", color=(176, 40, 40), h=5.5)
    pdf.ln(1)
    start = statements["from"][:10]
    end_excl = statements["to"][:10]
    period = f"{month} ({start} - <{end_excl})"
    if statements.get("inProgress"):
        period += f", {t['inProgress']}"
    for label, value in (
        (t["site"], f"{site_name} ({site_id})"),
        (t["operator"], operator["name"]),
        (t["period"], period),
        (t["generated"], generated_at.strftime("%Y-%m-%d %H:%M UTC")),
    ):
        row([(label, 0.25, "L"), (value, 0.75, "L")])
    pdf.ln(2)

    lines = operator["lines"]
    n = fmt_int(operator["requests"], lang)
    amount = fmt_usd(operator["gross"]["micros"], lang)
    if not lines:
        summary = t["summaryNone"].format(operator=operator["name"], month=month)
    elif len({li["priceMicros"] for li in lines}) == 1:
        summary = t["summary"].format(operator=operator["name"], n=n, month=month,
                                      price=fmt_usd(lines[0]["priceMicros"], lang), amount=amount)
    else:
        summary = t["summaryMulti"].format(operator=operator["name"], n=n, month=month,
                                           amount=amount)
    text(summary, size=11, style="B", h=6)
    pdf.ln(2)

    cols = (0.46, 0.18, 0.16, 0.20)
    row([(t["crawler"], cols[0], "L"), (t["price"], cols[1], "R"),
         (t["requests"], cols[2], "R"), (t["amount"], cols[3], "R")], style="B", fill=True)
    for li in lines:
        row([(f"{li['name']} ({li['family']})", cols[0], "L"),
             (fmt_usd(li["priceMicros"], lang), cols[1], "R"),
             (fmt_int(li["requests"], lang), cols[2], "R"),
             (fmt_usd(li["amount"]["micros"], lang), cols[3], "R")])
    pdf.ln(1)
    commission = t["commission"].format(pct=statements["commissionPct"])
    row([(t["gross"], 0.8, "L"), (fmt_usd(operator["gross"]["micros"], lang), 0.2, "R")],
        style="B")
    row([(commission, 0.8, "L"), (fmt_usd(-operator["commission"]["micros"], lang), 0.2, "R")])
    row([(t["net"], 0.8, "L"), (fmt_usd(operator["net"]["micros"], lang), 0.2, "R")], style="B")
    pdf.ln(3)

    text(t["notBillable"], size=10, style="B", h=6)
    unsigned = operator["unsigned"]
    unsigned_value = (
        f"{fmt_int(unsigned['requests'], lang)}  ({fmt_usd(unsigned['micros'], lang)})"
    )
    for label, value in (
        (t["unsigned"], unsigned_value),
        (t["unverified"], fmt_int(operator["unverified"], lang)),
        (t["declined"], fmt_int(operator["declined402"], lang)),
        (t["monitor"], fmt_int(operator["wouldCharge"], lang)),
    ):
        row([(label, 0.8, "L"), (value, 0.2, "R")])
    pdf.ln(3)

    text(t["receipts"], size=10, style="B", h=6)
    text(t["receiptCount"].format(n=fmt_int(receipt_count, lang)))
    text(t["digest"], size=8, color=(80, 80, 80), h=4)
    pdf.set_font("Courier", size=8)
    pdf.set_text_color(20, 20, 20)
    pdf.multi_cell(width, 4.2, digest, new_x="LMARGIN", new_y="NEXT")
    pdf.ln(2)
    if not receipts:
        text(t["none"])
    else:
        if receipt_count > len(receipts):
            text(t["receiptsShown"].format(shown=fmt_int(len(receipts), lang),
                                           n=fmt_int(receipt_count, lang)), size=8)
        rc = (0.22, 0.26, 0.16, 0.24, 0.12)
        row([(t["time"], rc[0], "L"), (t["receipt"], rc[1], "L"), (t["crawler"], rc[2], "L"),
             (t["path"], rc[3], "L"), (t["price"], rc[4], "R")], style="B", size=7.5, fill=True)
        for r in receipts:
            path = r["path"] if len(r["path"]) <= 40 else r["path"][:39] + "..."
            row([(r["ts"].replace("T", " ").removesuffix("Z"), rc[0], "L"),
                 (r["receipt"], rc[1], "L"), (r["name"], rc[2], "L"), (path, rc[3], "L"),
                 (fmt_usd(r["priceMicros"], lang), rc[4], "R")], size=7)
    pdf.ln(4)
    text(t["beta"], size=8, color=(80, 80, 80), h=4)
    return bytes(pdf.output())
