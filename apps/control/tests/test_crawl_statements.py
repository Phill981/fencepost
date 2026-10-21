"""Pay-per-crawl stage 0: monthly statements per operator, receipts, CSV + PDF.

Covers: what is billable (charged + verified + Web Bot Auth signed, with a
receipt) and what is reported separately (unsigned, unverified/spoofed, 402
declined, monitor would-charge); the informational 15 % commission in integer
micro-dollars; month/operator validation; the live path against a fake
ClickHouse that applies the same filters (parameterized SQL, receipts paged
oldest first, the export keyset-paged); CSV header/rows/formula escaping; the
PDF (summary sentence, commission line, receipt digest equal to the CSV's);
503 instead of invented numbers when the configured store fails; the flagged
demo without ClickHouse; the admin revenue line per month.
"""

import csv
import hashlib
import io
import re
import zlib
from datetime import datetime
from urllib.parse import parse_qs

import httpx
import pytest

from fencepost_control.admin import kpis
from fencepost_control.db import utcnow
from fencepost_control.services import crawl_statements as st
from fencepost_control.services.clickhouse import ClickHouse
from fencepost_control.services.statement_pdf import fmt_usd

from . import test_crawl_ledger as ledger_tests
from .test_crawl_ledger import _with_ch

# The lab-mode app of the ledger tests (open dashboard, seeded demo site).
open_settings = pytest.fixture(ledger_tests.open_settings.__wrapped__)
open_app = pytest.fixture(ledger_tests.open_app.__wrapped__)
client = pytest.fixture(ledger_tests.client.__wrapped__)

NOW = datetime(2026, 10, 20, 12, 0)


def _rid(i: int) -> str:
    return "fpr_" + f"{i:024d}".replace("0", "a")


def _row(ts, family, outcome, *, verified=1, signed=0, price=2_000, receipt="", route="/a",
         site="@site", sample_rate=1):
    return {"ts": ts, "site_id": site, "family": family, "outcome": outcome, "verified": verified,
            "signed": signed, "price_micros": price, "receipt_id": receipt, "route": route,
            "currency": "USD", "sample_rate": sample_rate}


def _month() -> str:
    return st.month_key(utcnow())


def _ts(day: int, sec: int = 0) -> str:
    m = _month()
    return f"{m}-{day:02d} 10:{sec // 60:02d}:{sec % 60:02d}.000"


def ledger_rows() -> list[dict]:
    rows = [
        _row(_ts(1, i), "openai:chatgpt-user", "charged", signed=1, receipt=_rid(i),
             route="/=cmd" if i == 0 else f"/p/{i}")
        for i in range(5)
    ]
    rows += [
        _row(_ts(2, 0), "openai:chatgpt-user", "charged", signed=1, price=5_000,
             receipt=_rid(100)),
        _row(_ts(2, 1), "openai:gptbot", "charged", signed=0),  # IP-verified only
        _row(_ts(2, 2), "openai:gptbot", "payment_required"),
        _row(_ts(2, 3), "spoofed:openai:gptbot", "unverified", verified=0),
        _row(_ts(2, 4), "perplexity:perplexitybot", "would_charge", price=1_000),
        _row(_ts(3, 0), "openai:chatgpt-user", "charged", signed=1, receipt=_rid(7),
             site="site_other"),
        _row("2020-01-01 00:00:00.000", "openai:chatgpt-user", "charged", signed=1,
             receipt=_rid(8)),
    ]
    return rows


class FakeStatementCH:
    """Applies the statement queries' filters to raw ledger rows.

    Rows of site "@site" belong to whichever site is asked for (the seeded
    lab site's id is random); "site_other" never matches.
    """

    def __init__(self, rows=None, error: str | None = None):
        self.rows = ledger_rows() if rows is None else rows
        self.error = error
        self.requests: list[httpx.Request] = []

    def _params(self, request: httpx.Request) -> dict[str, str]:
        q = parse_qs(request.url.query.decode())
        return {k[len("param_"):]: v[0] for k, v in q.items() if k.startswith("param_")}

    def __call__(self, request: httpx.Request) -> httpx.Response:
        self.requests.append(request)
        if self.error:
            return httpx.Response(404, text=self.error)
        sql = request.content.decode()
        p = self._params(request)
        assert "FROM crawl_ledger" in sql
        assert p["site"] not in sql and "fpr_" not in sql  # parameterized
        rows = [r for r in self.rows if r["site_id"] in (p["site"], "@site")
                and p["from"] <= r["ts"][:19] < p["to"]]
        if "GROUP BY family, outcome, verified, signed, price_micros" in sql:
            groups: dict[tuple, dict] = {}
            for r in rows:
                key = (r["family"], r["outcome"], r["verified"], r["signed"], r["price_micros"])
                g = groups.setdefault(key, dict(zip(
                    ("family", "outcome", "verified", "signed", "price_micros"), key,
                    strict=True), requests=0))
                g["requests"] += r["sample_rate"]
            return httpx.Response(200, json={"data": list(groups.values())})
        assert st.BILLABLE in sql
        rows = [r for r in rows if r["outcome"] == "charged" and r["verified"] and r["signed"]
                and r["receipt_id"] and r["family"].startswith(p["op_prefix"])]
        rows.sort(key=lambda r: (r["ts"], r["receipt_id"]))
        if "after_ts" in p:
            rows = [r for r in rows if (r["ts"], r["receipt_id"]) > (p["after_ts"], p["after_id"])]
        limit = int(re.search(r"LIMIT (\d+)", sql)[1])
        off = re.search(r"OFFSET (\d+)", sql)
        start = int(off[1]) if off else 0
        return httpx.Response(200, json={"data": rows[start:start + limit]})


# --------------------------------------------------------------------------
# Pure builder
# --------------------------------------------------------------------------

def _summary(rows) -> list[dict]:
    groups: dict[tuple, dict] = {}
    for r in rows:
        key = (r["family"], r["outcome"], r["verified"], r["signed"], r["price_micros"])
        g = groups.setdefault(key, {"family": key[0], "outcome": key[1], "verified": key[2],
                                    "signed": key[3], "price_micros": key[4], "requests": 0})
        g["requests"] += r["sample_rate"]
    return list(groups.values())


def test_only_signed_verified_charges_are_billable():
    rows = [r for r in ledger_rows() if r["site_id"] == "@site" and r["ts"] > "2021"]
    view = st.build_statements(_summary(rows), {}, "2026-10", NOW)
    ops = {o["operator"]: o for o in view["operators"]}
    openai = ops["openai"]
    assert openai["requests"] == 6
    assert openai["gross"] == {"micros": 5 * 2_000 + 5_000, "usd": 0.015}
    # 15 % of 15,000 micros, rounded down to the micro-dollar.
    assert openai["commission"]["micros"] == 2_250 and openai["net"]["micros"] == 12_750
    assert [(li["priceMicros"], li["requests"]) for li in openai["lines"]] == [
        (2_000, 5), (5_000, 1)]
    assert openai["unsigned"] == {"requests": 1, "micros": 2_000, "usd": 0.002}
    assert openai["declined402"] == 1 and openai["unverified"] == 1
    assert ops["perplexity"]["requests"] == 0 and ops["perplexity"]["wouldCharge"] == 1
    nb = view["notBillable"]
    assert nb["unsigned"]["requests"] == 1 and nb["declined402"] == 1 and nb["wouldCharge"] == 1
    assert nb["unverified"] == [{"family": "spoofed:openai:gptbot", "name": "gptbot",
                                 "operator": "openai", "requests": 1}]
    assert view["totals"]["gross"]["micros"] == 15_000 and view["totals"]["operators"] == 1
    assert view["commissionPct"] == 15 and view["settlement"] == "not_live"
    assert view["inProgress"] is True  # the statement month is NOW's month
    assert st.build_statements([], {}, "2026-09", NOW)["inProgress"] is False


def test_example_from_the_design():
    rows = [{"family": "openai:chatgpt-user", "outcome": "charged", "verified": 1, "signed": 1,
             "price_micros": 2_000, "requests": 41_200}]
    op = st.build_statements(rows, {}, "2026-10", NOW)["operators"][0]
    assert op["gross"]["micros"] == 82_400_000 and fmt_usd(op["gross"]["micros"], "en") == "$82.40"
    assert fmt_usd(op["commission"]["micros"], "en") == "$12.36"
    assert fmt_usd(op["gross"]["micros"], "de") == "82,40 $"
    assert fmt_usd(6_000, "en") == "$0.006"  # sub-cent amounts are never rounded away


def test_months_and_validation():
    assert st.recent_months(datetime(2026, 2, 3), 3) == ["2026-02", "2026-01", "2025-12"]
    assert st.month_window("2026-02") == (datetime(2026, 2, 1), datetime(2026, 3, 1))
    assert st.month_window("2026-12")[1] == datetime(2027, 1, 1)
    for bad in ("2026-13", "26-10", "2026-10-01", "", "2025-10", "2026-11"):
        with pytest.raises(st.StatementParamError):
            st.check_month(bad, NOW)
    assert st.check_month("2025-11", NOW) == "2025-11"
    for bad in ("OpenAI", "../x", "", "a" * 65):
        with pytest.raises(st.StatementParamError):
            st.check_operator(bad)


def test_operator_of():
    assert st.operator_of("openai:gptbot") == "openai"
    assert st.operator_of("spoofed:openai:gptbot") == "openai"
    assert st.operator_of("unknown") == "unknown"


def test_demo_receipts_are_deterministic_and_ordered():
    a = st.demo_receipts("site_x", "2026-10", "anthropic")
    assert len(a) == 6_350 + 820
    assert a == st.demo_receipts("site_x", "2026-10", "anthropic")
    assert [r["ts"] for r in a] == sorted(r["ts"] for r in a)
    assert len({r["receipt_id"] for r in a}) == len(a)
    assert all(re.fullmatch(r"fpr_[a-z2-7]{24}", r["receipt_id"]) for r in a)
    assert st.demo_receipts("site_x", "2026-10", "anthropic", 10, 5) == a[10:15]


# --------------------------------------------------------------------------
# API, live (fake ClickHouse)
# --------------------------------------------------------------------------

async def test_statements_live(open_app, client):
    fake = FakeStatementCH()
    _with_ch(open_app, fake)
    resp = await client.get("/api/v1/monetize/statements")
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert "demo" not in body and body["month"] == _month() and body["inProgress"] is True
    assert body["months"][0] == _month() and len(body["months"]) == 12
    openai = next(o for o in body["operators"] if o["operator"] == "openai")
    assert openai["name"] == "OpenAI" and openai["requests"] == 6  # other site + 2020 excluded
    assert body["notBillable"]["unsigned"]["requests"] == 1
    assert "param_site=site_" in str(fake.requests[0].url)


async def test_statement_detail_pages_receipts(open_app, client):
    _with_ch(open_app, FakeStatementCH())
    url = f"/api/v1/monetize/statements/{_month()}/openai"
    page = (await client.get(url, params={"limit": 4})).json()
    assert page["receiptCount"] == 6 and page["statement"]["operator"] == "openai"
    assert [r["receipt"] for r in page["receipts"]] == [_rid(i) for i in range(4)]
    assert page["receipts"][0]["ts"].endswith("Z") and page["receipts"][0]["path"] == "/=cmd"
    rest = (await client.get(url, params={"limit": 4, "offset": 4})).json()
    assert [r["receipt"] for r in rest["receipts"]] == [_rid(4), _rid(100)]
    assert (await client.get(f"/api/v1/monetize/statements/{_month()}/acme")).status_code == 404
    assert (await client.get(f"/api/v1/monetize/statements/{_month()}/Bad!")).status_code == 404
    assert (await client.get("/api/v1/monetize/statements/2019-01/openai")).status_code == 422
    assert (await client.get(url, params={"limit": 501})).status_code == 422


async def test_csv_export_streams_every_receipt(open_app, client, monkeypatch):
    monkeypatch.setattr(st, "EXPORT_PAGE", 2)  # force several keyset pages
    fake = FakeStatementCH()
    _with_ch(open_app, fake)
    resp = await client.get(f"/api/v1/monetize/statements/{_month()}/openai/export",
                            params={"format": "csv"})
    assert resp.status_code == 200, resp.text
    assert resp.headers["content-type"].startswith("text/csv")
    assert re.search(rf'filename="fencepost-pay-per-crawl-site_\w+-{_month()}-openai\.csv"',
                     resp.headers["content-disposition"])
    assert "x-fencepost-demo" not in resp.headers
    rows = list(csv.reader(io.StringIO(resp.text)))
    assert tuple(rows[0]) == st.CSV_COLUMNS
    assert [r[0] for r in rows[1:]] == [_rid(i) for i in range(5)] + [_rid(100)]
    first = dict(zip(st.CSV_COLUMNS, rows[1], strict=True))
    assert first["path"] == "/=cmd"  # starts with "/", nothing for a spreadsheet to evaluate
    assert first["price"] == "0.002" and first["currency"] == "USD" and first["signed"] == "1"
    assert rows[-1][6] == "0.005"
    keyset = [r for r in fake.requests if b"after_ts" in r.url.query]
    assert keyset, "the export must page with a keyset, not OFFSET"


async def test_csv_neutralises_formula_cells():
    receipt = {"receipt": _rid(1), "ts": "t", "family": "f", "name": "n", "path": "=HYPERLINK()",
               "priceMicros": 2_000, "currency": "USD"}
    assert ",'=HYPERLINK()," in st.csv_line(receipt, "openai", "site_x")


def _pdf_text(pdf: bytes) -> str:
    out = []
    for m in re.finditer(rb"stream\r?\n(.*?)\r?\nendstream", pdf, re.S):
        try:
            out.append(zlib.decompress(m[1]).decode("latin-1"))
        except zlib.error:
            out.append(m[1].decode("latin-1"))
    return "\n".join(out)


async def test_pdf_export_matches_the_csv(open_app, client):
    _with_ch(open_app, FakeStatementCH())
    base = f"/api/v1/monetize/statements/{_month()}/openai/export"
    pdf = await client.get(base, params={"format": "pdf"})
    assert pdf.status_code == 200, pdf.text
    assert pdf.headers["content-type"] == "application/pdf" and pdf.content[:5] == b"%PDF-"
    text = _pdf_text(pdf.content)
    csv_body = (await client.get(base, params={"format": "csv"})).text
    ids = [r[0] for r in list(csv.reader(io.StringIO(csv_body)))[1:]]
    digest = hashlib.sha256("".join(i + "\n" for i in ids).encode()).hexdigest()
    assert digest in text
    assert "OpenAI requested 6 pages from you in" in text
    assert "would apply once settlement is live" in text and "$0.015" in text
    assert "DEMO" not in text
    de = _pdf_text((await client.get(base, params={"format": "pdf", "lang": "de"})).content)
    assert "Pay-per-Crawl-Aufstellung" in de and "Fencepost-Provision" in de


async def test_store_failure_is_503_not_demo(open_app, client):
    _with_ch(open_app, FakeStatementCH(error="Code: 210. connection refused"))
    for url in ("/api/v1/monetize/statements",
                f"/api/v1/monetize/statements/{_month()}/openai/export?format=csv"):
        resp = await client.get(url)
        assert resp.status_code == 503, (url, resp.text)


async def test_missing_receipt_columns_say_which_migration(open_app, client):
    _with_ch(open_app, FakeStatementCH(
        error="Code: 47. DB::Exception: Missing columns: 'signed' (UNKNOWN_IDENTIFIER)"))
    resp = await client.get("/api/v1/monetize/statements")
    assert resp.status_code == 503 and "007_crawl_receipts.sql" in resp.json()["detail"]


# --------------------------------------------------------------------------
# API, demo (no ClickHouse configured)
# --------------------------------------------------------------------------

async def test_demo_is_flagged_everywhere(client):
    body = (await client.get("/api/v1/monetize/statements")).json()
    assert body["demo"] is True
    openai = next(o for o in body["operators"] if o["operator"] == "openai")
    assert openai["requests"] == 41_200 and openai["gross"]["micros"] == 82_400_000
    base = f"/api/v1/monetize/statements/{_month()}/openai"
    detail = (await client.get(base)).json()
    assert detail["demo"] is True and len(detail["receipts"]) == st.DEFAULT_PAGE
    resp = await client.get(base + "/export", params={"format": "csv"})
    assert resp.headers["x-fencepost-demo"] == "1"
    assert "-openai-demo.csv" in resp.headers["content-disposition"]
    assert resp.text.count("\r\n") == 41_200 + 1
    pdf = await client.get(base + "/export", params={"format": "pdf"})
    assert "DEMO DATA" in _pdf_text(pdf.content)


# --------------------------------------------------------------------------
# Admin revenue
# --------------------------------------------------------------------------

async def test_admin_revenue_lists_pay_per_crawl_per_month():
    seen = []

    def handler(request: httpx.Request) -> httpx.Response:
        sql = request.content.decode()
        seen.append(sql)
        assert st.BILLABLE in sql and "toStartOfMonth" in sql
        return httpx.Response(200, json={"data": [
            {"month": "2026-10", "requests": "41200", "micros": "82400000", "sites": "2"},
            {"month": "2026-09", "requests": "10", "micros": "20000", "sites": "1"},
        ]})

    http = httpx.AsyncClient(transport=httpx.MockTransport(handler))
    chs = {"eu": ClickHouse("http://ch-eu:8123", client=http),
           "us": ClickHouse("http://ch-us:8123", client=http)}
    out = await kpis.pay_per_crawl_months(chs, NOW)
    assert out["available"] is True and out["settlement"] == "not_live"
    assert [m["month"] for m in out["months"]] == st.recent_months(NOW, kpis.PPC_MONTHS)
    oct_ = out["months"][0]
    # Summed over both regions.
    assert oct_["requests"] == 82_400 and oct_["gross_micros"] == 164_800_000
    assert oct_["commission_micros"] == 24_720_000 and oct_["sites"] == 4
    assert out["months"][2]["requests"] == 0 and len(seen) == 2
    assert (await kpis.pay_per_crawl_months({}, NOW))["available"] is False


def test_anchored_patterns_refuse_a_trailing_newline():
    from fencepost_control.services import crawl_statements, plans, radar, team, whitelabel
    from fencepost_control.services import signup as su
    from fencepost_control.services.alert_config import _EMAIL

    assert not crawl_statements.MONTH_RE.match("2026-10\n")
    assert not crawl_statements.OPERATOR_RE.match("openai\n")
    assert not team.valid_email("a@b.co\n") and not _EMAIL.match("a@b.co\n")
    assert not radar.DOMAIN_RE.match("example.com\n")
    assert not whitelabel._HEX.match("#fff\n")
    assert not plans._VAT_RE.match("ATU12345678\n")
    assert not su._DOMAIN.match("example.com\n")
    assert crawl_statements.MONTH_RE.match("2026-10") and team.valid_email("a@b.co")
