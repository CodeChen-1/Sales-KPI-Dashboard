"""Database layer — connection pool, schema, seed data, and all queries.

Follows the app's convention of keeping schema + queries together with no
migration framework: `init_db()` creates the tables at startup and seeds
sample data the first time the database is empty.

The dashboard KPIs are computed in `summary()`.
"""

import calendar
import os
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal, ROUND_HALF_UP

import asyncpg

DATABASE_URL = os.getenv(
    "DATABASE_URL", "postgresql://sales:sales@localhost:5442/sales"
)

# Shared connection pool, set by init_db().
pool: asyncpg.Pool | None = None

SCHEMA_SQL = """
CREATE TABLE IF NOT EXISTS sales (
    id           SERIAL PRIMARY KEY,
    sale_date    DATE          NOT NULL,
    product      TEXT          NOT NULL,
    category     TEXT          NOT NULL,
    channel      TEXT          NOT NULL,          -- 'online' | 'in_store'
    quantity     INTEGER       NOT NULL,
    unit_price   NUMERIC(10,2) NOT NULL,
    discount_pct NUMERIC(5,2)  NOT NULL DEFAULT 0,
    status       TEXT          NOT NULL DEFAULT 'completed',  -- 'completed' | 'refunded'
    created_at   TIMESTAMPTZ   NOT NULL DEFAULT now()
);

CREATE TABLE IF NOT EXISTS monthly_targets (
    id            SERIAL PRIMARY KEY,
    month         TEXT          NOT NULL UNIQUE,   -- 'YYYY-MM'
    target_amount NUMERIC(12,2) NOT NULL
);
"""


async def init_db():
    global pool
    pool = await asyncpg.create_pool(DATABASE_URL, min_size=1, max_size=10)
    async with pool.acquire() as conn:
        await conn.execute(SCHEMA_SQL)
        await seed_if_empty(conn)


async def close_db():
    if pool is not None:
        await pool.close()


# --------------------------------------------------------------------------- #
# Revenue helper
# --------------------------------------------------------------------------- #

def _line_net(r) -> Decimal:
    """Net revenue for a single sale line."""
    gross = Decimal(r["quantity"]) * Decimal(str(r["unit_price"]))
    discount_pct = Decimal(str(r["discount_pct"]))
    return gross * (Decimal("100") - discount_pct) / Decimal("100")


# --------------------------------------------------------------------------- #
# Filters
# --------------------------------------------------------------------------- #

def _build_filters(month, category, channel):
    """Return (where_sql, params) for the shared sales filters."""
    clauses, params = [], []
    if month:
        params.append(month)
        clauses.append(f"to_char(sale_date, 'YYYY-MM') = ${len(params)}")
    if category:
        params.append(category)
        clauses.append(f"category = ${len(params)}")
    if channel:
        params.append(channel)
        clauses.append(f"channel = ${len(params)}")
    where = ("WHERE " + " AND ".join(clauses)) if clauses else ""
    return where, params


# --------------------------------------------------------------------------- #
# Summary KPIs
# --------------------------------------------------------------------------- #

async def summary(conn, month=None, category=None, channel=None):
    where, params = _build_filters(month, category, channel)
    status_clause = "AND status = 'completed'" if where else "WHERE status = 'completed'"
    rows = await conn.fetch(f"SELECT * FROM sales {where} {status_clause}", *params)

    # Totals
    total_revenue = Decimal("0")
    order_count = 0
    for r in rows:
        total_revenue += _line_net(r)
        order_count += 1

    aov = total_revenue / order_count if order_count else Decimal("0")

    # Revenue by category
    by_category = {}
    for r in rows:
        subtotal = by_category.get(r["category"], Decimal("0"))
        subtotal += _line_net(r)
        by_category[r["category"]] = subtotal

    # Revenue by channel
    by_channel = {"online": Decimal("0"), "in_store": Decimal("0")}
    for r in rows:
        ch = r["channel"]
        by_channel[ch] = by_channel.get(ch, Decimal("0")) + _line_net(r)

    # Target attainment for the selected month
    target = None
    if month:
        target = await conn.fetchval(
            "SELECT target_amount FROM monthly_targets WHERE month = $1", month
        )
    target_val = Decimal(str(target)) if target is not None else None
    attainment_pct = (
        float(round(total_revenue / target_val * Decimal("100"), 1))
        if target_val is not None and target_val > 0
        else None
    )

    return {
        "total_revenue": float(round(total_revenue, 2)),
        "order_count": order_count,
        "avg_order_value": float(round(aov, 2)),
        "target": float(target) if target is not None else None,
        "attainment_pct": attainment_pct,
        "by_category": [
            {"category": k, "revenue": float(round(v, 2))} for k, v in sorted(by_category.items())
        ],
        "by_channel": [
            {"channel": k, "revenue": float(round(v, 2))} for k, v in by_channel.items()
        ],
    }


def _q_rm(val: Decimal) -> float:
    return float(val.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP))


def _q_pct(val: Decimal) -> float:
    return float(val.quantize(Decimal("0.1"), rounding=ROUND_HALF_UP))


def compute_pace(
    mtd: Decimal,
    target: Decimal | None,
    year: int,
    month: int,
    today: date,
) -> dict:
    days_in_month = calendar.monthrange(year, month)[1]
    mtd_d = Decimal(str(mtd))
    target_d = Decimal(str(target)) if target is not None else None

    if (year, month) < (today.year, today.month):
        period_status = "past"
        days_elapsed = days_in_month
        projected = mtd_d
    elif (year, month) == (today.year, today.month):
        period_status = "current"
        days_elapsed = today.day
        projected = mtd_d * Decimal(days_in_month) / Decimal(days_elapsed)
    else:
        period_status = "future"
        days_elapsed = 0
        projected = None

    if projected is None or target_d is None or target_d <= 0:
        pace_diff_rm = None
        pace_pct = None
        status = "na"
    else:
        pace_diff_rm = _q_rm(projected - target_d)
        pace_pct = _q_pct(projected / target_d * Decimal("100"))
        status = "on_track" if projected >= target_d else "at_risk"

    return {
        "month": f"{year:04d}-{month:02d}",
        "period_status": period_status,
        "mtd_revenue": _q_rm(mtd_d),
        "days_elapsed": days_elapsed,
        "days_in_month": days_in_month,
        "projected_revenue": _q_rm(projected) if projected is not None else None,
        "target": _q_rm(target_d) if target_d is not None else None,
        "pace_diff_rm": pace_diff_rm,
        "pace_pct": pace_pct,
        "status": status,
    }


async def pace(conn, month: str, today: date | None = None) -> dict:
    ref_today = today or today_myt()
    year_num, month_num = (int(part) for part in month.split("-"))

    if (year_num, month_num) == (ref_today.year, ref_today.month):
        rows = await conn.fetch(
            "SELECT quantity, unit_price, discount_pct FROM sales"
            " WHERE status = 'completed' AND to_char(sale_date, 'YYYY-MM') = $1"
            " AND sale_date <= $2",
            month,
            ref_today,
        )
    else:
        rows = await conn.fetch(
            "SELECT quantity, unit_price, discount_pct FROM sales"
            " WHERE status = 'completed' AND to_char(sale_date, 'YYYY-MM') = $1",
            month,
        )

    mtd = sum((_line_net(r) for r in rows), Decimal("0"))
    target = await conn.fetchval(
        "SELECT target_amount FROM monthly_targets WHERE month = $1", month
    )
    return compute_pace(mtd, target, year_num, month_num, ref_today)


# --------------------------------------------------------------------------- #
# Sales CRUD
# --------------------------------------------------------------------------- #

async def list_sales(conn, month=None, category=None, channel=None):
    where, params = _build_filters(month, category, channel)
    rows = await conn.fetch(
        f"SELECT * FROM sales {where} ORDER BY sale_date DESC, id DESC", *params
    )
    return [dict(r) for r in rows]


async def create_sale(conn, s):
    row = await conn.fetchrow(
        "INSERT INTO sales (sale_date, product, category, channel, quantity,"
        " unit_price, discount_pct, status)"
        " VALUES ($1,$2,$3,$4,$5,$6,$7,$8) RETURNING *",
        s["sale_date"],
        s["product"],
        s["category"],
        s["channel"],
        int(s["quantity"]),
        Decimal(str(s["unit_price"])),
        Decimal(str(s.get("discount_pct") or 0)),
        s.get("status") or "completed",
    )
    return dict(row)


async def delete_sale(conn, sale_id) -> bool:
    deleted_id = await conn.fetchval(
        "DELETE FROM sales WHERE id = $1 RETURNING id", sale_id
    )
    return deleted_id is not None


async def filters(conn):
    cats = await conn.fetch("SELECT DISTINCT category FROM sales ORDER BY category")
    chans = await conn.fetch("SELECT DISTINCT channel FROM sales ORDER BY channel")
    months = await conn.fetch(
        "SELECT DISTINCT to_char(sale_date, 'YYYY-MM') AS m FROM sales ORDER BY m DESC"
    )
    return {
        "categories": [r["category"] for r in cats],
        "channels": [r["channel"] for r in chans],
        "months": [r["m"] for r in months],
    }


async def list_targets(conn):
    rows = await conn.fetch(
        "SELECT month, target_amount FROM monthly_targets ORDER BY month DESC"
    )
    return [{"month": r["month"], "target_amount": float(r["target_amount"])} for r in rows]


async def upsert_target(conn, month: str, target_amount: Decimal) -> dict:
    row = await conn.fetchrow(
        "INSERT INTO monthly_targets (month, target_amount) VALUES ($1, $2)"
        " ON CONFLICT (month) DO UPDATE SET target_amount = EXCLUDED.target_amount"
        " RETURNING month, target_amount",
        month,
        Decimal(str(target_amount)),
    )
    return {"month": row["month"], "target_amount": float(row["target_amount"])}


# --------------------------------------------------------------------------- #
# Seed data (first boot only) — dated relative to today so the current month is
# always partially elapsed and the pacing feature stays demonstrable.
# --------------------------------------------------------------------------- #

MYT = timezone(timedelta(hours=8))


def today_myt() -> date:
    return datetime.now(MYT).date()


def _month_str(d: date, back: int) -> str:
    y, m = d.year, d.month - back
    while m <= 0:
        m += 12
        y -= 1
    return f"{y}-{m:02d}"


async def seed_if_empty(conn):
    n = await conn.fetchval("SELECT COUNT(*) FROM sales")
    if n and n > 0:
        return

    today = today_myt()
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
    for d in range(75):  # today back to 74 days ago
        day = today - timedelta(days=d)
        count = 1 + ((d * 3 + 1) % 3)  # 1..3 sales per day
        for i in range(count):
            k = d + i
            cat, products = categories[k % len(categories)]
            product = products[(k // 2) % len(products)]
            channel = channels[k % 2]
            quantity = 1 + (k % 4)
            unit_price = prices[k % len(prices)]
            discount = discounts[k % len(discounts)]
            status = "refunded" if (k % 13 == 0) else "completed"
            rows.append(
                (day, product, cat, channel, quantity, Decimal(unit_price), Decimal(discount), status)
            )

    await conn.executemany(
        "INSERT INTO sales (sale_date, product, category, channel, quantity,"
        " unit_price, discount_pct, status) VALUES ($1,$2,$3,$4,$5,$6,$7,$8)",
        rows,
    )

    for back in range(3):
        await conn.execute(
            "INSERT INTO monthly_targets (month, target_amount) VALUES ($1, $2)"
            " ON CONFLICT (month) DO NOTHING",
            _month_str(today, back),
            Decimal(10000),
        )
