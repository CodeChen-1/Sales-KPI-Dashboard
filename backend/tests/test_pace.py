import asyncio
import re
import sys
import types
from datetime import date, datetime, timezone
from decimal import Decimal
from pathlib import Path

if "asyncpg" not in sys.modules:
    try:
        import asyncpg  # noqa: F401
    except ImportError:
        asyncpg_stub = types.ModuleType("asyncpg")
        asyncpg_stub.Pool = object
        sys.modules["asyncpg"] = asyncpg_stub

BACKEND_DIR = Path(__file__).resolve().parents[1]
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

import db  # noqa: E402
from sales.routes import get_pace  # noqa: E402


class FakePaceConn:
    def __init__(self, sales_rows, targets=None):
        self.sales_rows = list(sales_rows)
        self.targets = dict(targets or {})

    async def fetch(self, query, *params):
        month = params[0]
        rows = [
            r
            for r in self.sales_rows
            if r["status"] == "completed" and r["sale_date"].strftime("%Y-%m") == month
        ]
        if "sale_date <= $2" in query:
            cutoff = params[1]
            rows = [r for r in rows if r["sale_date"] <= cutoff]
        return rows

    async def fetchval(self, query, *params):
        if "monthly_targets" in query:
            return self.targets.get(params[0])
        return None


def test_compute_pace_current_month_on_track_and_at_risk():
    on_track = db.compute_pace(
        mtd=Decimal("5000.00"),
        target=Decimal("10000.00"),
        year=2026,
        month=12,
        today=date(2026, 12, 11),
    )
    assert on_track == {
        "month": "2026-12",
        "period_status": "current",
        "mtd_revenue": 5000.0,
        "days_elapsed": 11,
        "days_in_month": 31,
        "projected_revenue": 14090.91,
        "target": 10000.0,
        "pace_diff_rm": 4090.91,
        "pace_pct": 140.9,
        "status": "on_track",
    }

    exact_boundary = db.compute_pace(
        mtd=Decimal("5000.00"),
        target=Decimal("10000.00"),
        year=2026,
        month=11,
        today=date(2026, 11, 15),
    )
    assert exact_boundary["projected_revenue"] == 10000.0
    assert exact_boundary["pace_diff_rm"] == 0.0
    assert exact_boundary["pace_pct"] == 100.0
    assert exact_boundary["status"] == "on_track"

    at_risk = db.compute_pace(
        mtd=Decimal("2585.00"),
        target=Decimal("10000.00"),
        year=2026,
        month=12,
        today=date(2026, 12, 11),
    )
    assert at_risk == {
        "month": "2026-12",
        "period_status": "current",
        "mtd_revenue": 2585.0,
        "days_elapsed": 11,
        "days_in_month": 31,
        "projected_revenue": 7285.0,
        "target": 10000.0,
        "pace_diff_rm": -2715.0,
        "pace_pct": 72.9,
        "status": "at_risk",
    }


def test_compute_pace_past_month_uses_actual_total():
    past_hit = db.compute_pace(
        mtd=Decimal("10250.50"),
        target=Decimal("10000.00"),
        year=2026,
        month=11,
        today=date(2026, 12, 11),
    )
    assert past_hit == {
        "month": "2026-11",
        "period_status": "past",
        "mtd_revenue": 10250.5,
        "days_elapsed": 30,
        "days_in_month": 30,
        "projected_revenue": 10250.5,
        "target": 10000.0,
        "pace_diff_rm": 250.5,
        "pace_pct": 102.5,
        "status": "on_track",
    }

    past_miss = db.compute_pace(
        mtd=Decimal("8400.00"),
        target=Decimal("10000.00"),
        year=2026,
        month=11,
        today=date(2026, 12, 11),
    )
    assert past_miss["period_status"] == "past"
    assert past_miss["projected_revenue"] == 8400.0
    assert past_miss["pace_diff_rm"] == -1600.0
    assert past_miss["pace_pct"] == 84.0
    assert past_miss["status"] == "at_risk"


def test_compute_pace_future_month_with_target_no_division_by_zero():
    future = db.compute_pace(
        mtd=Decimal("0.00"),
        target=Decimal("10000.00"),
        year=2027,
        month=1,
        today=date(2026, 12, 11),
    )
    assert future == {
        "month": "2027-01",
        "period_status": "future",
        "mtd_revenue": 0.0,
        "days_elapsed": 0,
        "days_in_month": 31,
        "projected_revenue": None,
        "target": 10000.0,
        "pace_diff_rm": None,
        "pace_pct": None,
        "status": "na",
    }


def test_compute_pace_month_lengths_and_leap_years():
    feb_non_leap = db.compute_pace(Decimal("1000"), Decimal("2000"), 2026, 2, date(2026, 2, 14))
    assert feb_non_leap["days_in_month"] == 28
    assert feb_non_leap["projected_revenue"] == 2000.0

    feb_leap = db.compute_pace(Decimal("1000"), Decimal("2000"), 2024, 2, date(2024, 2, 14))
    assert feb_leap["days_in_month"] == 29
    assert feb_leap["projected_revenue"] == 2071.43

    feb_century_non_leap = db.compute_pace(Decimal("0"), None, 2100, 2, date(2100, 2, 1))
    assert feb_century_non_leap["days_in_month"] == 28

    feb_400_leap = db.compute_pace(Decimal("0"), None, 2000, 2, date(2000, 2, 1))
    assert feb_400_leap["days_in_month"] == 29

    apr = db.compute_pace(Decimal("0"), None, 2026, 4, date(2026, 4, 1))
    assert apr["days_in_month"] == 30

    dec = db.compute_pace(Decimal("0"), None, 2026, 12, date(2026, 12, 1))
    assert dec["days_in_month"] == 31


def test_compute_pace_missing_or_zero_target_and_zero_sales():
    missing = db.compute_pace(Decimal("3000"), None, 2026, 12, date(2026, 12, 11))
    assert missing["projected_revenue"] == 8454.55
    assert missing["target"] is None
    assert missing["pace_diff_rm"] is None
    assert missing["pace_pct"] is None
    assert missing["status"] == "na"

    zero_target = db.compute_pace(Decimal("3000"), Decimal("0"), 2026, 12, date(2026, 12, 11))
    assert zero_target["target"] == 0.0
    assert zero_target["pace_diff_rm"] is None
    assert zero_target["pace_pct"] is None
    assert zero_target["status"] == "na"

    zero_sales = db.compute_pace(Decimal("0"), Decimal("10000"), 2026, 12, date(2026, 12, 11))
    assert zero_sales["mtd_revenue"] == 0.0
    assert zero_sales["projected_revenue"] == 0.0
    assert zero_sales["pace_diff_rm"] == -10000.0
    assert zero_sales["pace_pct"] == 0.0
    assert zero_sales["status"] == "at_risk"


def test_db_pace_whole_month_excludes_refunded_and_future_days_in_current_month():
    rows = [
        {
            "sale_date": date(2026, 12, 1),
            "category": "Cafe",
            "channel": "online",
            "quantity": 2,
            "unit_price": Decimal("50.00"),
            "discount_pct": Decimal("10.00"),
            "status": "completed",
        },
        {
            "sale_date": date(2026, 12, 11),
            "category": "Pro Shop",
            "channel": "in_store",
            "quantity": 1,
            "unit_price": Decimal("110.00"),
            "discount_pct": Decimal("0.00"),
            "status": "completed",
        },
        {
            "sale_date": date(2026, 12, 5),
            "category": "Cafe",
            "channel": "online",
            "quantity": 10,
            "unit_price": Decimal("100.00"),
            "discount_pct": Decimal("0.00"),
            "status": "refunded",
        },
        {
            "sale_date": date(2026, 12, 12),
            "category": "Coaching",
            "channel": "online",
            "quantity": 5,
            "unit_price": Decimal("100.00"),
            "discount_pct": Decimal("0.00"),
            "status": "completed",
        },
    ]
    conn = FakePaceConn(rows, targets={"2026-12": Decimal("1000.00")})
    res = asyncio.run(db.pace(conn, "2026-12", today=date(2026, 12, 11)))
    assert res["mtd_revenue"] == 200.0
    assert res["days_elapsed"] == 11
    assert res["projected_revenue"] == 563.64
    assert res["status"] == "at_risk"


def test_myt_timezone_offset_and_route_month_validation():
    assert db.MYT.utcoffset(datetime(2026, 12, 11, 0, 0, tzinfo=timezone.utc)).total_seconds() == 8 * 3600

    param = get_pace.__defaults__[0]
    pattern = param.metadata[0].pattern
    assert re.fullmatch(pattern, "2026-12")
    assert re.fullmatch(pattern, "2024-02")
    assert not re.fullmatch(pattern, "2026-13")
    assert not re.fullmatch(pattern, "2026-00")
    assert not re.fullmatch(pattern, "2026-1")
    assert not re.fullmatch(pattern, "invalid")
