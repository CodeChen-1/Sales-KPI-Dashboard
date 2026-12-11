"""HTTP routes for the Sales KPI Dashboard.

Thin handlers — they acquire a connection and delegate to `db`. The KPI math
lives in `db.summary()`.
"""

from datetime import date
from decimal import Decimal

from fastapi import APIRouter, Path, Query
from pydantic import BaseModel, Field

import db

router = APIRouter()


class SaleIn(BaseModel):
    sale_date: date
    product: str
    category: str
    channel: str
    quantity: int
    unit_price: float
    discount_pct: float = 0
    status: str = "completed"


class TargetIn(BaseModel):
    target_amount: Decimal = Field(..., gt=0, le=Decimal("9999999999.99"))


@router.get("/summary")
async def get_summary(month: str | None = None, category: str | None = None, channel: str | None = None):
    async with db.pool.acquire() as conn:
        return await db.summary(conn, month, category, channel)


@router.get("/pace")
async def get_pace(month: str = Query(..., pattern=r"^\d{4}-(0[1-9]|1[0-2])$")):
    async with db.pool.acquire() as conn:
        return await db.pace(conn, month)


@router.get("/sales")
async def get_sales(month: str | None = None, category: str | None = None, channel: str | None = None):
    async with db.pool.acquire() as conn:
        return await db.list_sales(conn, month, category, channel)


@router.post("/sales")
async def post_sale(sale: SaleIn):
    async with db.pool.acquire() as conn:
        return await db.create_sale(conn, sale.model_dump())


@router.delete("/sales/{sale_id}")
async def remove_sale(sale_id: int):
    async with db.pool.acquire() as conn:
        await db.delete_sale(conn, sale_id)
    return {"ok": True}


@router.get("/filters")
async def get_filters():
    async with db.pool.acquire() as conn:
        return await db.filters(conn)


@router.get("/targets")
async def get_targets():
    async with db.pool.acquire() as conn:
        return await db.list_targets(conn)


@router.put("/targets/{month}")
async def put_target(
    body: TargetIn,
    month: str = Path(..., pattern=r"^\d{4}-(0[1-9]|1[0-2])$"),
):
    async with db.pool.acquire() as conn:
        return await db.upsert_target(conn, month, body.target_amount)
