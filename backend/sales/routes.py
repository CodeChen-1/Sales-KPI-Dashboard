"""HTTP routes for the Sales KPI Dashboard.

Thin handlers — they acquire a connection and delegate to `db`. The KPI math
lives in `db.summary()`.
"""

from datetime import date
from decimal import Decimal
from typing import Annotated, Literal

from fastapi import APIRouter, HTTPException, Path, Query
from pydantic import BaseModel, Field, StringConstraints

import db

router = APIRouter()


NonEmptyStr = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1)]


class SaleIn(BaseModel):
    sale_date: date
    product: NonEmptyStr
    category: NonEmptyStr
    channel: Literal["online", "in_store"]
    quantity: int = Field(..., gt=0, le=100_000)
    unit_price: Decimal = Field(..., ge=0, le=Decimal("99999999.99"))
    discount_pct: Decimal = Field(Decimal("0"), ge=0, le=100)
    status: Literal["completed", "refunded"] = "completed"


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
        deleted = await db.delete_sale(conn, sale_id)
    if not deleted:
        raise HTTPException(status_code=404, detail="Sale not found")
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
