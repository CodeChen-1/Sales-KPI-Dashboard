import asyncio
import sqlite3
import sys
import types
from datetime import date, timedelta
from decimal import Decimal
from pathlib import Path

# Allow running unit tests on hosts without asyncpg installed while keeping
# real asyncpg in Docker/CI environments.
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


class FakeConn:
    """In-memory asyncpg connection stub implementing SQL filtering for summary()."""

    def __init__(self, sales_rows, targets=None):
        self.sales_rows = list(sales_rows)
        self.targets = dict(targets or {})
        self.queries = []

    async def fetch(self, query, *params):
        self.queries.append((query, params))
        rows = self.sales_rows
        if "status = 'completed'" in query:
            rows = [r for r in rows if r["status"] == "completed"]

        idx = 0
        if "to_char(sale_date, 'YYYY-MM') = $" in query:
            month = params[idx]
            idx += 1
            rows = [r for r in rows if r["sale_date"].strftime("%Y-%m") == month]
        if "category = $" in query:
            category = params[idx]
            idx += 1
            rows = [r for r in rows if r["category"] == category]
        if "channel = $" in query:
            channel = params[idx]
            idx += 1
            rows = [r for r in rows if r["channel"] == channel]
        return rows

    async def fetchval(self, query, *params):
        self.queries.append((query, params))
        if "monthly_targets" in query:
            return self.targets.get(params[0])
        return None


def _row(
    *,
    sale_date=date(2026, 12, 10),
    product="Paddle",
    category="Pro Shop",
    channel="online",
    quantity=1,
    unit_price="100.00",
    discount_pct="0.00",
    status="completed",
):
    return {
        "sale_date": sale_date,
        "product": product,
        "category": category,
        "channel": channel,
        "quantity": quantity,
        "unit_price": Decimal(str(unit_price)),
        "discount_pct": Decimal(str(discount_pct)),
        "status": status,
    }


def _generate_deterministic_seed(today: date):
    categories = [
        ("Cafe", ["Latte", "Iced Tea", "Sandwich", "Protein Bar"]),
        ("Pro Shop", ["Paddle", "Grip Tape", "Ball Pack", "Cap"]),
        ("Coaching", ["Private Lesson", "Group Clinic"]),
        ("Court Booking", ["Peak Hour", "Off-Peak Hour"]),
    ]
    channels = ["online", "in_store"]
    prices = [15, 20, 28, 35, 45, 60, 85, 120]
    discounts = [0, 0, 0, 0, 10, 15, 20]

    rows = []
    for d in range(75):
        day = today - timedelta(days=d)
        count = 1 + ((d * 3 + 1) % 3)
        for i in range(count):
            k = d + i
            cat, products = categories[k % len(categories)]
            product = products[(k // 2) % len(products)]
            channel = channels[k % 2]
            quantity = 1 + (k % 4)
            unit_price = Decimal(prices[k % len(prices)])
            discount = Decimal(discounts[k % len(discounts)])
            status = "refunded" if (k % 13 == 0) else "completed"
            rows.append(
                {
                    "sale_date": day,
                    "product": product,
                    "category": cat,
                    "channel": channel,
                    "quantity": quantity,
                    "unit_price": unit_price,
                    "discount_pct": discount,
                    "status": status,
                }
            )

    targets = {db._month_str(today, back): Decimal("10000") for back in range(3)}
    return rows, targets


def test_line_net_percentage_discount():
    assert db._line_net(_row(quantity=2, unit_price="120.00", discount_pct="20")) == Decimal("192.00")
    assert db._line_net(_row(quantity=1, unit_price="15.00", discount_pct="20")) == Decimal("12.00")
    assert db._line_net(_row(quantity=3, unit_price="28.00", discount_pct="15")) == Decimal("71.40")
    assert db._line_net(_row(quantity=2, unit_price="35.00", discount_pct="10")) == Decimal("63.00")
    assert db._line_net(_row(quantity=2, unit_price="50.00", discount_pct="0")) == Decimal("100.00")
    assert db._line_net(_row(quantity=1, unit_price="45.00", discount_pct="100")) == Decimal("0.00")


def test_summary_excludes_refunded_accumulates_categories_and_splits_channels():
    rows = [
        _row(category="Cafe", channel="online", quantity=2, unit_price="15.00", discount_pct="10"),  # 27.00
        _row(category="Cafe", channel="in_store", quantity=1, unit_price="20.00", discount_pct="0"),  # 20.00
        _row(category="Pro Shop", channel="online", quantity=1, unit_price="100.00", discount_pct="20"),  # 80.00
        _row(category="Cafe", channel="online", quantity=5, unit_price="120.00", discount_pct="0", status="refunded"),
    ]
    conn = FakeConn(rows, targets={"2026-12": Decimal("500.00")})
    res = asyncio.run(db.summary(conn, month="2026-12"))

    assert "status = 'completed'" in conn.queries[0][0]
    assert res["total_revenue"] == 127.0
    assert res["order_count"] == 3
    assert res["avg_order_value"] == 42.33
    assert res["target"] == 500.0
    assert res["attainment_pct"] == 25.4
    assert res["by_category"] == [
        {"category": "Cafe", "revenue": 47.0},
        {"category": "Pro Shop", "revenue": 80.0},
    ]
    assert res["by_channel"] == [
        {"channel": "online", "revenue": 107.0},
        {"channel": "in_store", "revenue": 20.0},
    ]


def test_summary_attainment_edge_cases_and_json_types():
    rows = [
        _row(category="Coaching", channel="online", quantity=1, unit_price="250.00", discount_pct="0"),
    ]
    # No month selected -> target and attainment_pct are None
    res_no_month = asyncio.run(db.summary(FakeConn(rows, targets={"2026-12": Decimal("1000")})))
    assert res_no_month["target"] is None
    assert res_no_month["attainment_pct"] is None

    # Month without target row -> target and attainment_pct are None
    res_missing_target = asyncio.run(db.summary(FakeConn(rows, targets={}), month="2026-12"))
    assert res_missing_target["target"] is None
    assert res_missing_target["attainment_pct"] is None

    # Zero target -> no division by zero
    res_zero_target = asyncio.run(db.summary(FakeConn(rows, targets={"2026-12": Decimal("0")}), month="2026-12"))
    assert res_zero_target["target"] == 0.0
    assert res_zero_target["attainment_pct"] is None

    # Zero completed orders with positive target -> 0.0% attainment
    res_no_orders = asyncio.run(
        db.summary(FakeConn([], targets={"2026-12": Decimal("1000")}), month="2026-12")
    )
    assert res_no_orders["total_revenue"] == 0.0
    assert res_no_orders["order_count"] == 0
    assert res_no_orders["avg_order_value"] == 0.0
    assert res_no_orders["attainment_pct"] == 0.0

    # Month + category filter keeps attainment_pct against the month's target
    res_filtered = asyncio.run(
        db.summary(FakeConn(rows, targets={"2026-12": Decimal("1000")}), month="2026-12", category="Coaching")
    )
    assert res_filtered["attainment_pct"] == 25.0
    assert isinstance(res_filtered["total_revenue"], float)
    assert isinstance(res_filtered["avg_order_value"], float)
    assert isinstance(res_filtered["target"], float)
    assert isinstance(res_filtered["attainment_pct"], float)
    assert isinstance(res_filtered["order_count"], int)
    assert isinstance(res_filtered["by_category"][0]["revenue"], float)
    assert isinstance(res_filtered["by_channel"][0]["revenue"], float)


def test_summary_matches_independent_sql_ground_truth_on_seed_data():
    today = date(2026, 12, 11)
    rows, targets = _generate_deterministic_seed(today)
    assert len(rows) == 150

    sql_conn = sqlite3.connect(":memory:")
    sql_conn.execute(
        """
        CREATE TABLE sales (
            sale_date TEXT,
            product TEXT,
            category TEXT,
            channel TEXT,
            quantity INTEGER,
            unit_price REAL,
            discount_pct REAL,
            status TEXT
        )
        """
    )
    sql_conn.executemany(
        "INSERT INTO sales VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
        [
            (
                r["sale_date"].isoformat(),
                r["product"],
                r["category"],
                r["channel"],
                r["quantity"],
                float(r["unit_price"]),
                float(r["discount_pct"]),
                r["status"],
            )
            for r in rows
        ],
    )

    conn = FakeConn(rows, targets=targets)
    current_month = today.strftime("%Y-%m")

    for month_filter in (None, current_month):
        where = "WHERE status = 'completed'"
        params = []
        if month_filter:
            where += " AND strftime('%Y-%m', sale_date) = ?"
            params.append(month_filter)

        expected_rev, expected_cnt = sql_conn.execute(
            f"SELECT ROUND(SUM(quantity * unit_price * (100.0 - discount_pct) / 100.0), 2), COUNT(*) FROM sales {where}",
            params,
        ).fetchone()

        res = asyncio.run(db.summary(conn, month=month_filter))
        assert res["total_revenue"] == expected_rev
        assert res["order_count"] == expected_cnt
        assert res["avg_order_value"] == round(expected_rev / expected_cnt, 2)
        assert round(sum(c["revenue"] for c in res["by_category"]), 2) == expected_rev
        assert round(sum(c["revenue"] for c in res["by_channel"]), 2) == expected_rev
        assert all(c["revenue"] > 0 for c in res["by_channel"])

        if month_filter:
            assert res["target"] == 10000.0
            expected_att = float(
                round(Decimal(str(expected_rev)) / Decimal("10000") * Decimal("100"), 1)
            )
            assert res["attainment_pct"] == expected_att
        else:
            assert res["target"] is None
            assert res["attainment_pct"] is None
