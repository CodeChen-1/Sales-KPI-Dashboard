# Sales KPI Dashboard — Technical Assessment Report

**Repository:** `https://github.com/CodeChen-1/Sales-KPI-Dashboard`  
**Main Branch HEAD:** `5a14cb6` (`docs: update Part D slides and add PDF export`)  
**Date:** 2026-12-12 (MYT, UTC+08:00)  
**Stack:** React 18 + Vite · Python 3.12 FastAPI + `asyncpg` · PostgreSQL 16 · Docker Compose · GitHub Actions

---

## 1. Executive Summary

All four parts of the technical exercise were completed across **4 scoped Pull Requests** (`#1`–`#4`) merged into `main`, with **GitHub Actions CI green** (`backend` unit tests + `frontend` Vite production build) and **15/15 unit tests passing in < 1s** with zero database dependencies in CI.

| PR | Branch | Scope | Key Outcome |
|---|---|---|---|
| **#1** | `fix/kpi-bugs` | Part A — Fix 5 KPI bugs | Exact `Decimal` math, SQL-verified totals (`RM 18,905.80` / `139` orders) |
| **#2** | `feat/pace-to-target` | Part B — Pace to Target | MYT `UTC+8`, pure `compute_pace()`, 5 edge cases, 2-row `PaceToTarget` panel |
| **#3** | `feat/target-management-and-validation` | Part C — Innovation & Hardening | Inline target editor (`PUT /api/targets/{month}`), `SaleIn` validation, `404` delete, inline `.error` banners |
| **#4** | `fix/api-and-tz-edge-cases` | Final Audit Hardening | `sale_id` int32 bounds (`422`), shared `MONTH_PATTERN`, `AddSaleForm` MYT date default |

---

## 2. Part A — KPI Bug Audit & Fixes (PR #1, `3ac3ae7`)

The 5 KPI calculation bugs identified and fixed in `backend/db.py` (`_line_net()` and `summary()`):

1. **Discount percentage subtracted as flat RM (`_line_net`):**
   - *Bug:* `float(r["quantity"] * r["unit_price"] - r["discount_pct"])` deducted `discount_pct` as ringgit, overstating high-value orders and producing negative totals on small ones (e.g., `1 × RM 15` at `20%` off → `-RM 5`).
   - *Fix:* `Decimal` percentage math: `gross * (Decimal("100") - discount_pct) / Decimal("100")`, converting rounded outputs to `float` in `summary()`.
2. **Refunded sales included in KPIs (`summary`):**
   - *Bug:* `SELECT * FROM sales {where}` had no status filter, inflating `total_revenue`, `order_count`, breakdowns, and AOV.
   - *Fix:* Filtered `status = 'completed'` in `summary()` while keeping `list_sales()` unchanged so refunded rows remain visible (struck through) in `SalesTable`.
3. **Category breakdown overwrote instead of summing (`summary`):**
   - *Bug:* `subtotal = _line_net(r)` replaced the running total on every row, showing only the last sale per category.
   - *Fix:* Changed to `subtotal += _line_net(r)` so `sum(by_category) == total_revenue`.
4. **Channel breakdown routed `"online"` into `"in_store"` (`summary`):**
   - *Bug:* `if "in" in ch:` matched `"online"` (because `"online"` contains `"in"`), leaving `online` at `RM 0.00`.
   - *Fix:* Replaced substring checks with exact dictionary key lookup (`by_channel[ch]`).
5. **Target attainment divided by `order_count` (`summary`):**
   - *Bug:* `round(total_revenue / order_count * 100, 1)` computed `AOV × 100` (e.g., `12,095.5%`), ignoring `monthly_targets.target_amount`.
   - *Fix:* Computed `total_revenue / target_val * 100` when `target_val is not None and target_val > 0`, returning `None` otherwise.

### SQL Ground-Truth Verification (Live Postgres `sales_kpi_db`)
- **All months:** `139` completed orders (down from `150`), `total_revenue = RM 18,905.80` (down from `RM 20,690.00`), `avg_order_value = RM 136.01`, `online = RM 6,616.80`, `in_store = RM 12,289.00`.
- **`2026-12` Before → After (matches Postgres SQL exactly):**

| Metric | Before | After |
|---|---|---|
| Total Net Revenue | `RM 2,661.00` | **`RM 2,585.00`** |
| Completed Orders | `22` | **`21`** |
| Avg Order Value | `RM 120.95` | **`RM 123.10`** |
| Target Attainment (`RM 10,000.00`) | `12,095.5%` | **`25.8%`** |
| Category: `Cafe` | `RM 15.00` | **`RM 111.00`** |
| Category: `Coaching` | `RM 84.00` | **`RM 744.00`** |
| Category: `Court Booking` | `RM 130.00` | **`RM 1,366.00`** |
| Category: `Pro Shop` | `RM 40.00` | **`RM 364.00`** |
| Channel: `online` | `RM 0.00` | **`RM 855.00`** |
| Channel: `in_store` | `RM 2,661.00` | **`RM 1,730.00`** |

---

## 3. Part B — Pace to Target (PR #2, `d9b8c5d`)

- **Malaysia Timezone (`UTC+8` / `Asia/Kuala_Lumpur`):**
  - Added `MYT = timezone(timedelta(hours=8))` and `today_myt()` in `backend/db.py` (used by `seed_if_empty()` and `pace()`). Using a fixed `+8h` offset avoids `tzdata` dependency failures on minimal Linux containers while remaining exact since Malaysia has no DST.
  - Updated `App.jsx` (`currentMonth()`) and `AddSaleForm.jsx` (`today()`, PR #4) to format dates in `Asia/Kuala_Lumpur`.
- **Pure Calculation (`compute_pace` in `backend/db.py`):**
  - Multiplies before dividing (`mtd_d * Decimal(days_in_month) / Decimal(days_elapsed)`) to prevent repeating-decimal truncation at exact boundaries (e.g., `5000 * 30 / 15 = 10000.00` instead of `9999.999...`).
  - Quantizes with `ROUND_HALF_UP` (`0.01` for RM, `0.1` for `%`).
  - Status rule: `projected >= target` (`>= 100.0%`) → `"on_track"`, else `"at_risk"`.
- **5 Edge Cases Handled:**
  1. **Past months:** `days_elapsed = days_in_month`, `projected_revenue = mtd_revenue` (actual total, no extrapolation).
  2. **Future months (`2027-01`):** `days_elapsed = 0`, skips division by zero → `projected_revenue = None`, `pace_diff_rm = None`, `pace_pct = None`, `status = "na"`.
  3. **28 / 29 / 30 / 31-day months:** `calendar.monthrange(year, month)[1]` handles leap-year February and century rules.
  4. **Missing or zero target:** Returns `None` variance/`%` and `"na"` status without dividing by zero.
  5. **Frontend `NaN` / `Infinity` guards:** `rm()` and `pct()` in `frontend/src/format.js` validate with `Number.isFinite(Number(n))`.
- **API & UI:**
  - `GET /api/pace?month=YYYY-MM` validates `month` with `MONTH_PATTERN = r"^[1-9]\d{3}-(0[1-9]|1[0-2])$"` (`HTTP 422` on malformed months like `2026-13`, `0000-01`, or `abc`).
  - `PaceToTarget.jsx` renders a 2-row panel with inline `%` next to the progress bar, whole-month scope (with a subtle `"Whole-month pace — ignores category/channel filters"` note when category/channel filters are active), and a clean prompt when `(All months)` is selected.

---

## 4. Part C — Inline Target Editor & Write-Path Hardening (PR #3 & PR #4)

- **Self-Serve Monthly Target Editor:**
  - Backend: `db.upsert_target()` + `PUT /api/targets/{month}` (`INSERT ... ON CONFLICT (month) DO UPDATE`) with `TargetIn(target_amount > 0, le=9999999999.99)` and `MONTH_PATTERN` validation.
  - Frontend: Inline `Edit` / `Set` trigger next to the `TARGET` label inside `PaceToTarget.jsx` (preserving 2-row alignment) with `Enter`/`Escape` keyboard support, refreshing both `KpiCards` Attainment and `PaceToTarget` on save.
- **Write-Path Hardening & Error UX:**
  - `SaleIn` Pydantic validation: `NonEmptyStr` (`StringConstraints(strip_whitespace=True, min_length=1)`), `Literal["online", "in_store"]`, `Literal["completed", "refunded"]`, `0 < quantity <= 100_000` (prevents Postgres `INTEGER` overflow 500s), bounded `unit_price` and `discount_pct` (`0..100`).
  - `DELETE /api/sales/{sale_id}`: `sale_id` bounded to Postgres `INT4` (`1..2_147_483_647` → `422`), `DELETE ... RETURNING id`, returning `HTTP 404` when missing.
  - `MONTH_PATTERN` applied consistently to `GET /api/summary` and `GET /api/sales` (`None` still allowed for `"All months"`).
  - `frontend/src/api.js` parses FastAPI validation errors into readable strings; `AddSaleForm.jsx`, `SalesTable.jsx`, and `PaceToTarget.jsx` display inline `.error` banners instead of `alert()`.
- **Concurrency Safety:** All three write paths execute as single atomic Postgres statements (`INSERT`, `DELETE ... RETURNING`, `INSERT ... ON CONFLICT DO UPDATE`), and frontend submit buttons lock (`busy` / `saving`) while requests are in flight.

---

## 5. Verification & CI

- **GitHub Actions CI (`.github/workflows/ci.yml`):** Runs on `push` and `pull_request` to `main` (`backend`: Python 3.12 `pytest backend/tests -v`; `frontend`: Node 20 `npm install` / `npm ci` + `npm run build`).
- **Backend Unit Tests (`python -m pytest backend/tests -v`):** **15/15 passed** with zero DB dependencies (using `FakeConn` / `FakePaceConn` / `FakeWriteConn` and in-memory `sqlite3`):
  - `backend/tests/test_summary.py` (4 tests)
  - `backend/tests/test_pace.py` (7 tests)
  - `backend/tests/test_write_path.py` (4 tests)
- **Live Docker Verification:** Verified `GET /api/summary`, `GET /api/pace` (`2026-12`, `2026-11`, `2027-01`, `2026-13` → `422`), `PUT /api/targets/2099-01` insert + update (cleaned up afterward so only `2026-12`, `2026-11`, `2026-10` remain), `DELETE /api/sales/999999` → `404`, `DELETE /api/sales/9999999999999` → `422`, and `GET /api/summary?month=abc` → `422`.

---

## 6. AI Workflow & Review Catches

- **Workflow:** Plan-first before editing, small atomic commits across 4 focused PRs, and pure functions + fake connection stubs for fast, deterministic CI.
- **Key Human-in-the-Loop Catches:**
  1. Enforced `Decimal.quantize(ROUND_HALF_UP)` and multiply-before-divide in `compute_pace()` after catching repeating-decimal truncation (`5000 / 15 * 30 = 9999.999...`).
  2. Added `quantity <= 100_000` and `sale_id <= 2_147_483_647` bounds against Postgres `INT4` overflow 500s, and replaced regex look-ahead `(?!0000)` with Rust-safe `^[1-9]\d{3}` for `pydantic_core`.
  3. Removed duplicate unused edit handlers left inside `if (!month)` in `PaceToTarget.jsx` before merging PR #3, and aligned `AddSaleForm.jsx` to `Asia/Kuala_Lumpur` during final audit.

---

## 7. Deliverables

- **Slides in Repo:** `docs/Sales-KPI-Dashboard-PartD.pdf` & `docs/Sales-KPI-Dashboard-PartD.pptx` (8 slides with speaker notes, Before/After screenshots, Pace UI preview, CI & pytest evidence).
- **Documentation:** Updated `README.md` with the new endpoints, test command, and slide links.
