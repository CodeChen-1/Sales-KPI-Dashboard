import asyncio
import re
import sys
import types
from contextlib import asynccontextmanager
from decimal import Decimal
from pathlib import Path

import pytest
from fastapi import HTTPException
from pydantic import ValidationError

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
from sales.routes import (  # noqa: E402
    SaleIn,
    TargetIn,
    get_sales,
    get_summary,
    put_target,
    remove_sale,
)


class FakeWriteConn:
    def __init__(self, sale_ids=None, targets=None):
        self.sale_ids = set(sale_ids or [])
        self.targets = dict(targets or {})

    async def fetchrow(self, query, *params):
        if "INSERT INTO monthly_targets" in query:
            month, amount = params[0], params[1]
            self.targets[month] = amount
            return {"month": month, "target_amount": amount}
        return None

    async def fetchval(self, query, *params):
        if "DELETE FROM sales" in query:
            sale_id = params[0]
            if sale_id in self.sale_ids:
                self.sale_ids.remove(sale_id)
                return sale_id
            return None
        return None


class FakePool:
    def __init__(self, conn):
        self._conn = conn

    @asynccontextmanager
    async def acquire(self):
        yield self._conn


def test_target_in_validation():
    valid = TargetIn(target_amount=Decimal("15000.50"))
    assert valid.target_amount == Decimal("15000.50")

    for bad in (0, -100, "NaN", "Infinity", Decimal("10000000000.00")):
        with pytest.raises(ValidationError):
            TargetIn(target_amount=bad)


def test_put_target_upserts_and_validates_month(monkeypatch):
    conn = FakeWriteConn()
    monkeypatch.setattr(db, "pool", FakePool(conn))

    first = asyncio.run(put_target(TargetIn(target_amount=Decimal("12000")), month="2027-01"))
    assert first == {"month": "2027-01", "target_amount": 12000.0}

    updated = asyncio.run(put_target(TargetIn(target_amount=Decimal("15500.50")), month="2027-01"))
    assert updated == {"month": "2027-01", "target_amount": 15500.5}
    assert conn.targets["2027-01"] == Decimal("15500.50")

    month_param = put_target.__defaults__[0]
    pattern = month_param.metadata[0].pattern
    assert re.fullmatch(pattern, "2026-12")
    assert not re.fullmatch(pattern, "0000-01")
    assert not re.fullmatch(pattern, "2026-13")
    assert not re.fullmatch(pattern, "2026-00")
    assert not re.fullmatch(pattern, "invalid")

    for route_fn in (get_summary, get_sales):
        q_param = route_fn.__defaults__[0]
        assert q_param.default is None
        q_pattern = q_param.metadata[0].pattern
        assert re.fullmatch(q_pattern, "2026-12")
        assert not re.fullmatch(q_pattern, "abc")
        assert not re.fullmatch(q_pattern, "0000-01")


def test_sale_in_validation_trims_and_enforces_bounds():
    sale = SaleIn(
        sale_date="2026-12-11",
        product="  Paddle  ",
        category=" Pro Shop ",
        channel="online",
        quantity=100_000,
        unit_price="0.00",
        discount_pct="100",
    )
    assert sale.product == "Paddle"
    assert sale.category == "Pro Shop"
    assert sale.status == "completed"

    invalid_cases = [
        {"product": "   "},
        {"category": ""},
        {"channel": "phone"},
        {"status": "pending"},
        {"quantity": 0},
        {"quantity": -2},
        {"quantity": 100_001},
        {"unit_price": -1},
        {"discount_pct": -0.5},
        {"discount_pct": 100.1},
    ]
    base = {
        "sale_date": "2026-12-11",
        "product": "Latte",
        "category": "Cafe",
        "channel": "in_store",
        "quantity": 1,
        "unit_price": 15,
        "discount_pct": 0,
        "status": "completed",
    }
    for overrides in invalid_cases:
        with pytest.raises(ValidationError):
            SaleIn(**{**base, **overrides})


def test_remove_sale_returns_ok_or_404(monkeypatch):
    conn = FakeWriteConn(sale_ids={42})
    monkeypatch.setattr(db, "pool", FakePool(conn))

    res = asyncio.run(remove_sale(42))
    assert res == {"ok": True}
    assert 42 not in conn.sale_ids

    with pytest.raises(HTTPException) as exc_info:
        asyncio.run(remove_sale(42))
    assert exc_info.value.status_code == 404
    assert exc_info.value.detail == "Sale not found"

    id_param = remove_sale.__defaults__[0]
    assert any(getattr(m, "ge", None) == 1 for m in id_param.metadata)
    assert any(getattr(m, "le", None) == 2_147_483_647 for m in id_param.metadata)
